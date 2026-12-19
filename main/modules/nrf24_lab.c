#include "modules/nrf24_lab.h"
#include "hardware/board_config.h"
#include "managers/nrf24_remote_manager.h"
#include "managers/views/nrf24_analyzer_view.h"
#include "managers/display_manager.h"
#include "core/serial_manager.h"
#include "core/glog.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "lvgl.h"
#include "sdkconfig.h"
#include <string.h>
#include <stdio.h>

static const char *TAG = "NRF24Lab";

/* NRF24 Command definitions */
#define NRF_CMD_R_REGISTER       0x00
#define NRF_CMD_W_REGISTER       0x20
#define NRF_CMD_R_RX_PAYLOAD     0x61
#define NRF_CMD_W_TX_PAYLOAD     0xA0
#define NRF_CMD_FLUSH_TX         0xE1
#define NRF_CMD_FLUSH_RX         0xE2
#define NRF_CMD_NOP              0xFF

/* Register addresses */
#define REG_CONFIG               0x00
#define REG_EN_AA                0x01
#define REG_EN_RXADDR            0x02
#define REG_SETUP_AW             0x03
#define REG_SETUP_RETR           0x04
#define REG_RF_CH                0x05
#define REG_RF_SETUP             0x06
#define REG_STATUS               0x07
#define REG_OBSERVE_TX           0x08
#define REG_RPD                  0x09
#define REG_RX_ADDR_P0           0x0A
#define REG_RX_ADDR_P1           0x0B
#define REG_TX_ADDR              0x10
#define REG_RX_PW_P0             0x11
#define REG_RX_PW_P1             0x12
#define REG_FIFO_STATUS          0x17
#define REG_DYNPD                0x1C
#define REG_FEATURE              0x1D

static SemaphoreHandle_t s_nrf_mutex = NULL;
static spi_device_handle_t s_spi_devs[NRF24_RADIO_MAX] = { NULL, NULL };
static bool s_initialized = false;

static TaskHandle_t s_sniff_task = NULL;
static volatile bool s_sniff_running = false;
static nrf24_radio_id_t s_sniff_radio = NRF24_RADIO_1;
static bool s_sniff_dual = false;
static uint8_t s_sniff_ch = 2;
static uint8_t s_sniff_ch2 = 80;
static uint32_t s_sniff_rate_kbps = 1000;
static uint8_t s_hop_mode = 0; /* 0=fixed, 1=BLE(2,26,80), 2=ALL(0..125) */

static TaskHandle_t s_mon_task = NULL;
static volatile bool s_mon_running = false;
static uint32_t s_mon_samples = 15;
static uint8_t s_mon_peak_hold[126];

static TaskHandle_t s_screen_task = NULL;
static volatile bool s_screen_running = false;
static volatile uint32_t s_screen_gen = 0;
static lv_obj_t *s_spec_overlay = NULL;
static lv_obj_t *s_spec_chart = NULL;
static lv_obj_t *s_spec_bars[42];
static lv_obj_t *s_spec_lbl = NULL;
static uint8_t s_screen_bins[42];
static uint8_t s_screen_peak_ch = 0;
static uint8_t s_screen_peak_pct = 0;

/* ========================================================================= */
/* RADIO PIN, MUTEX & SPI2 BUS HELPERS                                       */
/* ========================================================================= */

static inline bool radio_is_enabled(nrf24_radio_id_t id) {
    if (id == NRF24_RADIO_1) return true;
#ifdef CONFIG_HAS_NRF24_2
    if (id == NRF24_RADIO_2) return true;
#endif
    return false;
}

static inline gpio_num_t radio_cs_pin(nrf24_radio_id_t id) {
    return (id == NRF24_RADIO_2) ? BOARD_PIN_RF2_SPI_CS : BOARD_PIN_RF_SPI_CS;
}

static inline gpio_num_t radio_ce_pin(nrf24_radio_id_t id) {
    return (id == NRF24_RADIO_2) ? BOARD_PIN_RF2_CE : BOARD_PIN_RF_CE;
}

static inline periph_id_t radio_periph_id(nrf24_radio_id_t id) {
    return (id == NRF24_RADIO_2) ? PERIPH_ID_SPI2_NRF24_2 : PERIPH_ID_SPI2_NRF24;
}

static inline bool external_spi2_owner_active(void) {
    return nrf24_remote_manager_is_running() || nrf24_analyzer_view_is_running();
}

static inline bool is_floating_or_shorted_bus(uint8_t cfg, uint8_t st) {
    return (cfg == 0x00 && st == 0x00) || (cfg == 0xFF) || (st == 0xFF);
}

static void ensure_nrf_mutex(void) {
    if (!s_nrf_mutex) {
        static portMUX_TYPE s_init_mux = portMUX_INITIALIZER_UNLOCKED;
        SemaphoreHandle_t m = xSemaphoreCreateRecursiveMutex();
        portENTER_CRITICAL(&s_init_mux);
        if (!s_nrf_mutex) {
            s_nrf_mutex = m;
            m = NULL;
        }
        portEXIT_CRITICAL(&s_init_mux);
        if (m) {
            vSemaphoreDelete(m);
        }
    }
}

bool nrf24_lab_bus_lock(uint32_t timeout_ms) {
    ensure_nrf_mutex();
    if (!s_nrf_mutex) return false;
    TickType_t ticks = (timeout_ms == UINT32_MAX) ? portMAX_DELAY : pdMS_TO_TICKS(timeout_ms);
    return xSemaphoreTakeRecursive(s_nrf_mutex, ticks) == pdTRUE;
}

void nrf24_lab_bus_unlock(void) {
    if (s_nrf_mutex) {
        xSemaphoreGiveRecursive(s_nrf_mutex);
    }
}

static void idle_nrf24_pins(void) {
    uint64_t cs_mask = (1ULL << BOARD_PIN_RF_SPI_CS);
    uint64_t ce_mask = (1ULL << BOARD_PIN_RF_CE);
#ifdef CONFIG_HAS_NRF24_2
    cs_mask |= (1ULL << BOARD_PIN_RF2_SPI_CS);
    ce_mask |= (1ULL << BOARD_PIN_RF2_CE);
#endif

    gpio_config_t cs_cfg = {
        .pin_bit_mask = cs_mask,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&cs_cfg);
    gpio_set_level(BOARD_PIN_RF_SPI_CS, 1);
#ifdef CONFIG_HAS_NRF24_2
    gpio_set_level(BOARD_PIN_RF2_SPI_CS, 1);
#endif

    gpio_config_t ce_cfg = {
        .pin_bit_mask = ce_mask,
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&ce_cfg);
    gpio_set_level(BOARD_PIN_RF_CE, 0);
#ifdef CONFIG_HAS_NRF24_2
    gpio_set_level(BOARD_PIN_RF2_CE, 0);
#endif
}

static inline void radio_select(nrf24_radio_id_t id) {
    gpio_set_level(radio_cs_pin(id), 0);
}

static inline void radio_deselect(nrf24_radio_id_t id) {
    gpio_set_level(radio_cs_pin(id), 1);
}

static uint8_t spi_read_reg_radio(nrf24_radio_id_t id, uint8_t reg) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id]) return 0xFF;

    uint8_t tx[2] = { (uint8_t)(NRF_CMD_R_REGISTER | (reg & 0x1F)), NRF_CMD_NOP };
    uint8_t rx[2] = { 0, 0 };

    spi_transaction_t t = {
        .length = 16,
        .tx_buffer = tx,
        .rx_buffer = rx,
    };
    radio_select(id);
    esp_err_t err = spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
    if (err != ESP_OK) return 0xFF;
    return rx[1];
}

static void spi_write_reg_radio(nrf24_radio_id_t id, uint8_t reg, uint8_t val) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id]) return;

    uint8_t tx[2] = { (uint8_t)(NRF_CMD_W_REGISTER | (reg & 0x1F)), val };
    spi_transaction_t t = {
        .length = 16,
        .tx_buffer = tx,
    };
    radio_select(id);
    spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
}

static void spi_send_cmd_radio(nrf24_radio_id_t id, uint8_t cmd) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id]) return;

    spi_transaction_t t = {
        .length = 8,
        .tx_buffer = &cmd,
    };
    radio_select(id);
    spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
}

static void spi_read_buf_radio(nrf24_radio_id_t id, uint8_t reg, uint8_t *buf, size_t len) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id] || !buf || len == 0 || len > 32) return;
    uint8_t tx[33];
    uint8_t rx[33];
    tx[0] = (uint8_t)(NRF_CMD_R_REGISTER | (reg & 0x1F));
    memset(&tx[1], NRF_CMD_NOP, len);
    spi_transaction_t t = {
        .length = (uint32_t)((len + 1) * 8),
        .tx_buffer = tx,
        .rx_buffer = rx,
    };
    radio_select(id);
    esp_err_t err = spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
    if (err == ESP_OK) {
        memcpy(buf, &rx[1], len);
    }
}

static void spi_write_buf_radio(nrf24_radio_id_t id, uint8_t reg, const uint8_t *buf, size_t len) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id] || !buf || len == 0 || len > 32) return;
    uint8_t tx[33];
    tx[0] = (uint8_t)(NRF_CMD_W_REGISTER | (reg & 0x1F));
    memcpy(&tx[1], buf, len);
    spi_transaction_t t = {
        .length = (uint32_t)((len + 1) * 8),
        .tx_buffer = tx,
    };
    radio_select(id);
    spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
}

static void spi_read_payload_radio(nrf24_radio_id_t id, uint8_t *buf, size_t len) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id] || !buf || len == 0 || len > 32) return;
    uint8_t tx[33];
    uint8_t rx[33];
    tx[0] = NRF_CMD_R_RX_PAYLOAD;
    memset(&tx[1], NRF_CMD_NOP, len);
    spi_transaction_t t = {
        .length = (uint32_t)((len + 1) * 8),
        .tx_buffer = tx,
        .rx_buffer = rx,
    };
    radio_select(id);
    esp_err_t err = spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
    if (err == ESP_OK) {
        memcpy(buf, &rx[1], len);
    }
}

static void spi_write_payload_radio(nrf24_radio_id_t id, const uint8_t *buf, size_t len) {
    if (id >= NRF24_RADIO_MAX || !s_spi_devs[id] || !buf || len == 0 || len > 32) return;
    uint8_t tx[33];
    tx[0] = NRF_CMD_W_TX_PAYLOAD;
    memcpy(&tx[1], buf, len);
    spi_transaction_t t = {
        .length = (uint32_t)((len + 1) * 8),
        .tx_buffer = tx,
    };
    radio_select(id);
    spi_device_polling_transmit(s_spi_devs[id], &t);
    radio_deselect(id);
}

/* ========================================================================= */
/* INITIALIZATION & DEINITIALIZATION                                         */
/* ========================================================================= */

esp_err_t nrf24_lab_init(void) {
    if (!nrf24_lab_bus_lock(500)) {
        return ESP_ERR_TIMEOUT;
    }

    if (s_initialized && s_spi_devs[NRF24_RADIO_1] != NULL) {
        nrf24_lab_bus_unlock();
        return ESP_OK;
    }

    idle_nrf24_pins();

    spi_bus_config_t bus_cfg = {
        .mosi_io_num = BOARD_PIN_RF_SPI_MOSI,
        .miso_io_num = BOARD_PIN_RF_SPI_MISO,
        .sclk_io_num = BOARD_PIN_RF_SPI_SCK,
        .quadwp_io_num = -1,
        .quadhd_io_num = -1,
        .max_transfer_sz = 32,
    };
    esp_err_t err = spi_bus_initialize(BOARD_RF_SPI_HOST, &bus_cfg, SPI_DMA_CH_AUTO);
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "Failed to initialize SPI2 bus for NRF24 Lab: %s", esp_err_to_name(err));
        nrf24_lab_bus_unlock();
        return err;
    }

    for (int i = 0; i < NRF24_RADIO_MAX; i++) {
        nrf24_radio_id_t id = (nrf24_radio_id_t)i;
        if (!radio_is_enabled(id) || s_spi_devs[id] != NULL) {
            continue;
        }
        spi_device_interface_config_t dev_cfg = {
            .command_bits = 0,
            .address_bits = 0,
            .clock_speed_hz = BOARD_RF_SPI_CLOCK_HZ,
            .mode = 0,
            .spics_io_num = -1,
            .queue_size = 1,
        };
        err = spi_bus_add_device(BOARD_RF_SPI_HOST, &dev_cfg, &s_spi_devs[id]);
        if (err != ESP_OK) {
            ESP_LOGE(TAG, "spi_bus_add_device failed for R%d (CS=%d): %s",
                     i + 1, (int)radio_cs_pin(id), esp_err_to_name(err));
            if (i == NRF24_RADIO_1) {
                nrf24_lab_bus_unlock();
                return err;
            }
            s_spi_devs[id] = NULL;
        }
    }

    s_initialized = true;
    ESP_LOGI(TAG, "NRF24 Lab initialized on SPI2 (R1 CS=%d/CE=%d, R2 CS=%d/CE=%d)",
             (int)BOARD_PIN_RF_SPI_CS, (int)BOARD_PIN_RF_CE,
             (int)BOARD_PIN_RF2_SPI_CS, (int)BOARD_PIN_RF2_CE);
    nrf24_lab_bus_unlock();
    return ESP_OK;
}

void nrf24_lab_deinit(void) {
    if (!nrf24_lab_bus_lock(500)) {
        idle_nrf24_pins();
        return;
    }

    gpio_set_level(BOARD_PIN_RF_CE, 0);
#ifdef CONFIG_HAS_NRF24_2
    gpio_set_level(BOARD_PIN_RF2_CE, 0);
#endif

    for (int i = 0; i < NRF24_RADIO_MAX; i++) {
        if (s_spi_devs[i]) {
            spi_bus_remove_device(s_spi_devs[i]);
            s_spi_devs[i] = NULL;
        }
    }
    idle_nrf24_pins();
    s_initialized = false;
    nrf24_lab_bus_unlock();
}

/* ========================================================================= */
/* PRESENCE PROBE & REGISTER INSPECTION                                      */
/* ========================================================================= */

esp_err_t nrf24_lab_probe_presence(nrf24_radio_id_t id, uint8_t *cfg_out, uint8_t *st_out) {
    if (id >= NRF24_RADIO_MAX) return ESP_ERR_INVALID_ARG;
    if (!radio_is_enabled(id)) return ESP_ERR_NOT_SUPPORTED;
    if (external_spi2_owner_active()) return ESP_ERR_INVALID_STATE;

    if (!nrf24_lab_bus_lock(200)) {
        return ESP_ERR_INVALID_STATE;
    }

    esp_err_t err = nrf24_lab_init();
    if (err != ESP_OK || !s_spi_devs[id]) {
        if (cfg_out) *cfg_out = 0xFF;
        if (st_out) *st_out = 0xFF;
        nrf24_lab_bus_unlock();
        return (err != ESP_OK) ? err : ESP_ERR_NOT_FOUND;
    }

    uint8_t cfg = spi_read_reg_radio(id, REG_CONFIG);
    uint8_t st = spi_read_reg_radio(id, REG_STATUS);
    if (cfg_out) *cfg_out = cfg;
    if (st_out) *st_out = st;

    bool ok = !is_floating_or_shorted_bus(cfg, st);
    nrf24_lab_bus_unlock();
    return ok ? ESP_OK : ESP_ERR_NOT_FOUND;
}

esp_err_t nrf24_lab_read_registers_radio(nrf24_radio_id_t id, nrf24_registers_t *regs) {
    if (!regs || id >= NRF24_RADIO_MAX) return ESP_ERR_INVALID_ARG;
    memset(regs, 0, sizeof(*regs));
    regs->config = 0xFF;
    regs->status = 0xFF;

    if (!radio_is_enabled(id)) {
        board_set_periph_presence(radio_periph_id(id), HW_PRESENCE_DISABLED, ESP_ERR_NOT_SUPPORTED);
        return ESP_ERR_NOT_SUPPORTED;
    }
    if (external_spi2_owner_active()) {
        return ESP_ERR_INVALID_STATE;
    }

    if (!nrf24_lab_bus_lock(200)) {
        return ESP_ERR_TIMEOUT;
    }

    esp_err_t err = nrf24_lab_init();
    if (err != ESP_OK || !s_spi_devs[id]) {
        nrf24_lab_bus_unlock();
        return (err != ESP_OK) ? err : ESP_ERR_NOT_FOUND;
    }

    regs->config      = spi_read_reg_radio(id, REG_CONFIG);
    regs->en_aa       = spi_read_reg_radio(id, REG_EN_AA);
    regs->en_rxaddr   = spi_read_reg_radio(id, REG_EN_RXADDR);
    regs->setup_aw    = spi_read_reg_radio(id, REG_SETUP_AW);
    regs->setup_retr  = spi_read_reg_radio(id, REG_SETUP_RETR);
    regs->rf_ch       = spi_read_reg_radio(id, REG_RF_CH);
    regs->rf_setup    = spi_read_reg_radio(id, REG_RF_SETUP);
    regs->status      = spi_read_reg_radio(id, REG_STATUS);
    regs->rpd         = spi_read_reg_radio(id, REG_RPD);
    regs->fifo_status = spi_read_reg_radio(id, REG_FIFO_STATUS);
    regs->dynpd       = spi_read_reg_radio(id, REG_DYNPD);
    regs->feature     = spi_read_reg_radio(id, REG_FEATURE);

    regs->is_responsive = !is_floating_or_shorted_bus(regs->config, regs->status);
    board_set_periph_presence(radio_periph_id(id),
                              regs->is_responsive ? HW_PRESENCE_AVAILABLE : HW_PRESENCE_DISCONNECTED,
                              regs->is_responsive ? ESP_OK : ESP_ERR_NOT_FOUND);
    nrf24_lab_bus_unlock();
    return ESP_OK;
}

esp_err_t nrf24_lab_read_registers(nrf24_registers_t *regs) {
    return nrf24_lab_read_registers_radio(NRF24_RADIO_1, regs);
}

static void dump_single_radio_regs(nrf24_radio_id_t id, const nrf24_registers_t *r) {
    int num = (id == NRF24_RADIO_2) ? 2 : 1;
    int cs = (int)radio_cs_pin(id);
    int ce = (int)radio_ce_pin(id);

    glog("---------------------------------------------------------------------------------\n");
    glog(" [RADIO %d] Target Host: SPI2_HOST (FSPI) | CS=%d, CE=%d, MOSI=%d, SCK=%d, MISO=%d\n",
         num, cs, ce, (int)BOARD_PIN_RF_SPI_MOSI, (int)BOARD_PIN_RF_SPI_SCK, (int)BOARD_PIN_RF_SPI_MISO);
    glog("---------------------------------------------------------------------------------\n");

    if (!r->is_responsive) {
        glog(" [!] HARDWARE UNRESPONSIVE (R%d): SPI readback returned 0x%02X / 0x%02X.\n",
             num, r->config, r->status);
        glog("     Troubleshooting Checklist:\n");
        glog("     1. Verify 8-pin adapter VCC is wired to 5V (VIN), NOT 3.3V.\n");
        glog("     2. Check SPI wiring: MOSI=GPIO%d, MISO=GPIO%d, SCK=GPIO%d, CSN=GPIO%d, CE=GPIO%d.\n",
             (int)BOARD_PIN_RF_SPI_MOSI, (int)BOARD_PIN_RF_SPI_MISO, (int)BOARD_PIN_RF_SPI_SCK, cs, ce);
        glog("     3. Ensure GND pin is firmly grounded.\n");
        return;
    }

    glog(" Status: MODULE CONNECTED & RESPONSIVE (Radio #%d)\n\n", num);
    glog(" Register        | Raw Hex | Decoded Bitfield Values\n");
    glog("-----------------+---------+-----------------------------------------------------\n");

    bool pwr_up = (r->config & 0x02) != 0;
    bool prim_rx = (r->config & 0x01) != 0;
    bool en_crc = (r->config & 0x08) != 0;
    bool crco = (r->config & 0x04) != 0;
    glog(" 0x00 CONFIG     |  0x%02X   | PWR_UP=%d, PRIM_RX=%d (%s), EN_CRC=%d, CRCO=%dB\n",
         r->config, pwr_up, prim_rx, prim_rx ? "PRX" : "PTX", en_crc, crco ? 2 : 1);

    glog(" 0x01 EN_AA      |  0x%02X   | Auto-Ack: P0=%d P1=%d P2=%d P3=%d P4=%d P5=%d\n",
         r->en_aa,
         (r->en_aa & 1), (r->en_aa >> 1) & 1, (r->en_aa >> 2) & 1,
         (r->en_aa >> 3) & 1, (r->en_aa >> 4) & 1, (r->en_aa >> 5) & 1);

    glog(" 0x02 EN_RXADDR  |  0x%02X   | Pipes: P0=%d P1=%d P2=%d P3=%d P4=%d P5=%d\n",
         r->en_rxaddr,
         (r->en_rxaddr & 1), (r->en_rxaddr >> 1) & 1, (r->en_rxaddr >> 2) & 1,
         (r->en_rxaddr >> 3) & 1, (r->en_rxaddr >> 4) & 1, (r->en_rxaddr >> 5) & 1);

    uint8_t aw = (uint8_t)((r->setup_aw & 0x03) + 2);
    glog(" 0x03 SETUP_AW   |  0x%02X   | Address Width: %u Bytes\n", r->setup_aw, aw);

    uint16_t ard_us = (uint16_t)((((r->setup_retr >> 4) & 0x0F) + 1) * 250);
    uint8_t arc = r->setup_retr & 0x0F;
    glog(" 0x04 SETUP_RETR |  0x%02X   | Retransmit Delay: %u us, Retries: %u\n", r->setup_retr, ard_us, arc);

    glog(" 0x05 RF_CH      |  0x%02X   | Channel: %u (Frequency: %u MHz)\n",
         r->rf_ch, r->rf_ch, (unsigned int)(2400U + r->rf_ch));

    const char *dr_str = "1 Mbps";
    if (r->rf_setup & (1 << 5)) dr_str = "250 kbps";
    else if (r->rf_setup & (1 << 3)) dr_str = "2 Mbps";

    const char *pwr_str = "0 dBm";
    uint8_t rf_pwr = (r->rf_setup >> 1) & 0x03;
    if (rf_pwr == 0) pwr_str = "-18 dBm";
    else if (rf_pwr == 1) pwr_str = "-12 dBm";
    else if (rf_pwr == 2) pwr_str = "-6 dBm";

    glog(" 0x06 RF_SETUP   |  0x%02X   | Data Rate: %s, Power: %s, LNA_HCURR=%d\n",
         r->rf_setup, dr_str, pwr_str, r->rf_setup & 1);

    glog(" 0x07 STATUS     |  0x%02X   | RX_DR=%d, TX_DS=%d, MAX_RT=%d, RX_P_NO=%d, TX_FULL=%d\n",
         r->status, (r->status >> 6) & 1, (r->status >> 5) & 1, (r->status >> 4) & 1,
         (r->status >> 1) & 7, r->status & 1);

    glog(" 0x09 RPD        |  0x%02X   | Carrier Detect (> -64 dBm): %s\n",
         r->rpd, (r->rpd & 1) ? "ACTIVE" : "IDLE");

    glog(" 0x17 FIFO_STAT  |  0x%02X   | TX_FULL=%d, TX_EMPTY=%d, RX_FULL=%d, RX_EMPTY=%d\n",
         r->fifo_status, (r->fifo_status >> 5) & 1, (r->fifo_status >> 4) & 1,
         (r->fifo_status >> 1) & 1, r->fifo_status & 1);

    glog(" 0x1C DYNPD      |  0x%02X   | Dynamic Payload Mask\n", r->dynpd);
    glog(" 0x1D FEATURE    |  0x%02X   | EN_DPL=%d, EN_ACK_PAY=%d, EN_DYN_ACK=%d\n",
         r->feature, (r->feature >> 2) & 1, (r->feature >> 1) & 1, r->feature & 1);
}

void nrf24_lab_dump_registers_ex(int target) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream before inspecting registers.\n");
        return;
    }

    nrf24_registers_t r1 = {0};
    nrf24_registers_t r2 = {0};
    r1.config = 0xFF;
    r1.status = 0xFF;
    r2.config = 0xFF;
    r2.status = 0xFF;

    (void)nrf24_lab_read_registers_radio(NRF24_RADIO_1, &r1);
    if (radio_is_enabled(NRF24_RADIO_2)) {
        (void)nrf24_lab_read_registers_radio(NRF24_RADIO_2, &r2);
    }

    glog("\n=================================================================================\n");
    glog("             DUAL-NRF24L01+ REGISTER INSPECTOR & HARDWARE DIAGNOSTICS            \n");
    glog("=================================================================================\n");
    glog("[NRF24_STATUS] r1=%d r2=%d r1_cfg=0x%02X r1_st=0x%02X r2_cfg=0x%02X r2_st=0x%02X\n",
         r1.is_responsive ? 1 : 0, r2.is_responsive ? 1 : 0,
         r1.config, r1.status, r2.config, r2.status);

    if (target == 0 || target < 0) {
        dump_single_radio_regs(NRF24_RADIO_1, &r1);
    }
    if ((target == 1 || target < 0) && radio_is_enabled(NRF24_RADIO_2)) {
        dump_single_radio_regs(NRF24_RADIO_2, &r2);
    }
    glog("=================================================================================\n\n");
}

void nrf24_lab_dump_registers(void) {
    nrf24_lab_dump_registers_ex(-1);
}

/* ========================================================================= */
/* SWEEP & PASSIVE SPECTRUM / INTERFERENCE DETECTION ENGINE (R6)             */
/* ========================================================================= */

static void stop_background_tasks_only(void) {
    nrf24_lab_stop_sniff();
    nrf24_lab_stop_monitor();
    if (s_screen_running || s_screen_task != NULL) {
        nrf24_lab_set_screen_overlay(false);
    }
}

static bool pick_sweep_radios(nrf24_radio_id_t *primary, bool *r1_ok, bool *r2_ok) {
    nrf24_registers_t r1, r2;
    bool ok1 = (nrf24_lab_read_registers_radio(NRF24_RADIO_1, &r1) == ESP_OK && r1.is_responsive);
    bool ok2 = (radio_is_enabled(NRF24_RADIO_2) &&
                nrf24_lab_read_registers_radio(NRF24_RADIO_2, &r2) == ESP_OK && r2.is_responsive);
    if (r1_ok) *r1_ok = ok1;
    if (r2_ok) *r2_ok = ok2;
    if (primary) {
        *primary = ok1 ? NRF24_RADIO_1 : NRF24_RADIO_2;
    }
    return ok1 || ok2;
}

static uint32_t execute_126ch_sweep_locked(bool prefer_dual, uint32_t samples_per_channel,
                                           uint8_t pcts_out[126], bool r1_ok, bool r2_ok,
                                           const char **mode_out) {
    uint64_t t0_us = (uint64_t)esp_timer_get_time();

    if (prefer_dual && r1_ok && r2_ok) {
        uint8_t prev_cfg1 = spi_read_reg_radio(NRF24_RADIO_1, REG_CONFIG);
        uint8_t prev_ch1  = spi_read_reg_radio(NRF24_RADIO_1, REG_RF_CH);
        uint8_t prev_rf1  = spi_read_reg_radio(NRF24_RADIO_1, REG_RF_SETUP);

        uint8_t prev_cfg2 = spi_read_reg_radio(NRF24_RADIO_2, REG_CONFIG);
        uint8_t prev_ch2  = spi_read_reg_radio(NRF24_RADIO_2, REG_RF_CH);
        uint8_t prev_rf2  = spi_read_reg_radio(NRF24_RADIO_2, REG_RF_SETUP);

        gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
        gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);
        spi_write_reg_radio(NRF24_RADIO_1, REG_CONFIG, 0x03);
        spi_write_reg_radio(NRF24_RADIO_2, REG_CONFIG, 0x03);
        spi_write_reg_radio(NRF24_RADIO_1, REG_RF_SETUP, (uint8_t)(prev_rf1 | 0x01));
        spi_write_reg_radio(NRF24_RADIO_2, REG_RF_SETUP, (uint8_t)(prev_rf2 | 0x01));
        vTaskDelay(pdMS_TO_TICKS(3));

        for (uint8_t i = 0; i < 63; i++) {
            uint8_t ch1 = i;
            uint8_t ch2 = (uint8_t)(63U + i);

            gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
            gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);
            spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, ch1);
            spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, ch2);
            gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 1);
            gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 1);

            uint32_t hits1 = 0;
            uint32_t hits2 = 0;
            for (uint32_t s = 0; s < samples_per_channel; s++) {
                esp_rom_delay_us(150);
                if (spi_read_reg_radio(NRF24_RADIO_1, REG_RPD) & 0x01) hits1++;
                if (spi_read_reg_radio(NRF24_RADIO_2, REG_RPD) & 0x01) hits2++;
            }
            pcts_out[ch1] = (uint8_t)((hits1 * 100U) / samples_per_channel);
            pcts_out[ch2] = (uint8_t)((hits2 * 100U) / samples_per_channel);

            if ((i & 0x0F) == 0x0F) {
                vTaskDelay(1);
            }
        }

        gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
        gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);
        spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, prev_ch1);
        spi_write_reg_radio(NRF24_RADIO_1, REG_RF_SETUP, prev_rf1);
        spi_write_reg_radio(NRF24_RADIO_1, REG_CONFIG, prev_cfg1);
        spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, prev_ch2);
        spi_write_reg_radio(NRF24_RADIO_2, REG_RF_SETUP, prev_rf2);
        spi_write_reg_radio(NRF24_RADIO_2, REG_CONFIG, prev_cfg2);

        if (mode_out) *mode_out = "split";
    } else {
        nrf24_radio_id_t rid = r1_ok ? NRF24_RADIO_1 : NRF24_RADIO_2;
        uint8_t prev_cfg = spi_read_reg_radio(rid, REG_CONFIG);
        uint8_t prev_ch  = spi_read_reg_radio(rid, REG_RF_CH);
        uint8_t prev_rf  = spi_read_reg_radio(rid, REG_RF_SETUP);

        gpio_set_level(radio_ce_pin(rid), 0);
        spi_write_reg_radio(rid, REG_CONFIG, 0x03);
        spi_write_reg_radio(rid, REG_RF_SETUP, (uint8_t)(prev_rf | 0x01));
        vTaskDelay(pdMS_TO_TICKS(3));

        for (uint8_t ch = 0; ch < 126; ch++) {
            gpio_set_level(radio_ce_pin(rid), 0);
            spi_write_reg_radio(rid, REG_RF_CH, ch);
            gpio_set_level(radio_ce_pin(rid), 1);

            uint32_t hits = 0;
            for (uint32_t s = 0; s < samples_per_channel; s++) {
                esp_rom_delay_us(150);
                if (spi_read_reg_radio(rid, REG_RPD) & 0x01) hits++;
            }
            pcts_out[ch] = (uint8_t)((hits * 100U) / samples_per_channel);

            if ((ch & 0x1F) == 0x1F) {
                vTaskDelay(1);
            }
        }

        gpio_set_level(radio_ce_pin(rid), 0);
        spi_write_reg_radio(rid, REG_RF_CH, prev_ch);
        spi_write_reg_radio(rid, REG_RF_SETUP, prev_rf);
        spi_write_reg_radio(rid, REG_CONFIG, prev_cfg);

        if (mode_out) *mode_out = prefer_dual ? "fallback_single" : "single";
    }

    return (uint32_t)(((uint64_t)esp_timer_get_time() - t0_us) / 1000ULL);
}

static void emit_sweep_line(const uint8_t pcts[126]) {
    char line[560];
    int pos = snprintf(line, sizeof(line), "[NRF24_SWEEP] ");
    for (int ch = 0; ch < 126 && pos < (int)sizeof(line) - 6; ch++) {
        pos += snprintf(&line[pos], sizeof(line) - (size_t)pos, "%u%s", pcts[ch], (ch < 125) ? "," : "\n");
    }
    glog("%s", line);
}

static const char *classify_and_emit_detect(const uint8_t pcts[126]) {
    uint32_t active = 0;
    uint8_t peak_ch = 0;
    uint8_t peak_pct = 0;
    uint32_t cur_run_50 = 0, max_run_50 = 0;
    uint32_t cur_run_25 = 0, max_run_25 = 0;
    uint32_t wifi_band_active = 0;

    for (int ch = 0; ch < 126; ch++) {
        uint8_t v = pcts[ch];
        if (v >= 25) {
            active++;
            cur_run_25++;
            if (cur_run_25 > max_run_25) max_run_25 = cur_run_25;
            if (ch <= 83) wifi_band_active++;
        } else {
            cur_run_25 = 0;
        }
        if (v >= 50) {
            cur_run_50++;
            if (cur_run_50 > max_run_50) max_run_50 = cur_run_50;
        } else {
            cur_run_50 = 0;
        }
        if (v > peak_pct) {
            peak_pct = v;
            peak_ch = (uint8_t)ch;
        }
    }

    uint32_t occ_pct = (active * 100U) / 126U;
    uint8_t ble37 = pcts[2];
    uint8_t ble38 = pcts[26];
    uint8_t ble39 = pcts[80];

    /* Best Wi-Fi non-overlapping channel among 1 (ch12), 6 (ch37), 11 (ch62) */
    static const uint8_t wifi_chs[3] = { 1, 6, 11 };
    static const int wifi_centers[3] = { 12, 37, 62 };
    uint8_t best_wifi = 1;
    uint32_t best_wifi_sum = UINT32_MAX;
    for (int i = 0; i < 3; i++) {
        uint32_t sum = 0;
        for (int c = wifi_centers[i] - 10; c <= wifi_centers[i] + 10; c++) {
            sum += pcts[c];
        }
        if (sum < best_wifi_sum) {
            best_wifi_sum = sum;
            best_wifi = wifi_chs[i];
        }
    }

    const char *cls = "CLEAN";
    if (occ_pct >= 45 || max_run_50 >= 25) {
        cls = "BROADBAND_INTERFERENCE";
    } else if (peak_pct >= 60 && max_run_25 <= 3 && active <= 5 &&
               peak_ch != 2 && peak_ch != 26 && peak_ch != 80) {
        cls = "NARROWBAND_CARRIER";
    } else if ((ble37 >= 25 || ble38 >= 25 || ble39 >= 25) && active <= 12 &&
               ((uint32_t)ble37 + ble38 + ble39 >= 50 ||
                peak_ch == 2 || peak_ch == 26 || peak_ch == 80)) {
        cls = "BLE_BURST";
    } else if (wifi_band_active >= 3 || active >= 3 || peak_pct >= 25) {
        cls = (wifi_band_active > 0) ? "WIFI_CONGESTION" : "NARROWBAND_CARRIER";
    }

    glog("[NRF24_DETECT] active=%lu occ_pct=%lu peak_ch=%u peak_pct=%u ble37=%u ble38=%u ble39=%u best_wifi=%u class=%s\n",
         (unsigned long)active, (unsigned long)occ_pct,
         peak_ch, peak_pct, ble37, ble38, ble39, best_wifi, cls);
    return cls;
}

void nrf24_lab_run_channel_sweep(uint32_t samples_per_channel) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded on SPI2.\n");
        glog("    Connect powered NRF24L01+ module on SPI2 (CS=10 or CS=41) first.\n\n");
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 10;
    if (samples_per_channel > 100) samples_per_channel = 100;

    glog("\nStarting 126-Channel RF Activity Sweep (2.400 - 2.525 GHz, %lu samples/ch, Radio #%d)...\n",
         (unsigned long)samples_per_channel, (rid == NRF24_RADIO_2) ? 2 : 1);

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }

    uint8_t prev_config = spi_read_reg_radio(rid, REG_CONFIG);
    uint8_t prev_ch = spi_read_reg_radio(rid, REG_RF_CH);
    gpio_set_level(radio_ce_pin(rid), 0);
    spi_write_reg_radio(rid, REG_CONFIG, 0x03);
    vTaskDelay(pdMS_TO_TICKS(5));

    glog(" CH  | Freq (GHz) | Activity Histogram (%% of samples Carrier Detected)\n");
    glog("-----+------------+------------------------------------------------------\n");

    for (uint8_t ch = 0; ch < 126; ch++) {
        gpio_set_level(radio_ce_pin(rid), 0);
        spi_write_reg_radio(rid, REG_RF_CH, ch);
        gpio_set_level(radio_ce_pin(rid), 1);
        uint32_t hits = 0;

        for (uint32_t s = 0; s < samples_per_channel; s++) {
            esp_rom_delay_us(170);
            if (spi_read_reg_radio(rid, REG_RPD) & 0x01) hits++;
        }

        uint32_t pct = (hits * 100U) / samples_per_channel;
        char bar[26];
        int bar_len = (int)((pct * 25U) / 100U);
        if (bar_len > 25) bar_len = 25;
        for (int b = 0; b < bar_len; b++) bar[b] = '#';
        bar[bar_len] = '\0';

        if (pct > 0 || (ch % 10 == 0)) {
            glog(" %3u | 2.%03u GHz | %3lu%% | %-25s\n", ch, 400U + ch, (unsigned long)pct, bar);
        }

        if ((ch & 0x1F) == 0x1F) {
            vTaskDelay(1);
        }
    }

    gpio_set_level(radio_ce_pin(rid), 0);
    spi_write_reg_radio(rid, REG_RF_CH, prev_ch);
    spi_write_reg_radio(rid, REG_CONFIG, prev_config);
    nrf24_lab_bus_unlock();
    glog("Sweep complete (126/126 channels scanned).\n\n");
}

void nrf24_lab_run_fast_sweep(uint32_t samples_per_channel) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded on SPI2.\n\n");
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 25;
    if (samples_per_channel > 200) samples_per_channel = 200;

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }
    uint8_t pcts[126];
    const char *mode_str = "single";
    uint32_t elapsed_ms = execute_126ch_sweep_locked(false, samples_per_channel, pcts, r1_ok, r2_ok, &mode_str);
    nrf24_lab_bus_unlock();

    emit_sweep_line(pcts);
    glog("[NRF24_DUAL_SWEEP] mode=%s elapsed_ms=%lu r1=%d r2=%d\n",
         mode_str, (unsigned long)elapsed_ms, r1_ok ? 1 : 0, r2_ok ? 1 : 0);
    glog("Sweep complete (126/126 channels scanned).\n");
}

void nrf24_lab_run_dual_sweep(uint32_t samples_per_channel) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded on SPI2.\n\n");
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 25;
    if (samples_per_channel > 200) samples_per_channel = 200;

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }
    uint8_t pcts[126];
    const char *mode_str = "fallback_single";
    uint32_t elapsed_ms = execute_126ch_sweep_locked(true, samples_per_channel, pcts, r1_ok, r2_ok, &mode_str);
    nrf24_lab_bus_unlock();

    emit_sweep_line(pcts);
    glog("[NRF24_DUAL_SWEEP] mode=%s elapsed_ms=%lu r1=%d r2=%d\n",
         mode_str, (unsigned long)elapsed_ms, r1_ok ? 1 : 0, r2_ok ? 1 : 0);
    glog("Sweep complete (126/126 channels scanned, %s).\n", mode_str);
}

void nrf24_lab_run_passive_scan(uint32_t samples_per_channel) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded on SPI2.\n\n");
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 25;
    if (samples_per_channel > 200) samples_per_channel = 200;

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }
    uint8_t pcts[126];
    const char *mode_str = "fallback_single";
    uint32_t elapsed_ms = execute_126ch_sweep_locked(true, samples_per_channel, pcts, r1_ok, r2_ok, &mode_str);
    nrf24_lab_bus_unlock();

    emit_sweep_line(pcts);
    glog("[NRF24_DUAL_SWEEP] mode=%s elapsed_ms=%lu r1=%d r2=%d\n",
         mode_str, (unsigned long)elapsed_ms, r1_ok ? 1 : 0, r2_ok ? 1 : 0);
    const char *cls = classify_and_emit_detect(pcts);
    glog("Sweep complete (126/126 channels scanned, class=%s).\n", cls);
}

/* ========================================================================= */
/* CONTINUOUS MONITOR TASK (R6 SAFE NRFBOX ENGINE)                           */
/* ========================================================================= */

static void nrf24_mon_task(void *arg) {
    (void)arg;
    memset(s_mon_peak_hold, 0, sizeof(s_mon_peak_hold));
    glog("[NRF24_MON] STARTED samples=%lu\n", (unsigned long)s_mon_samples);

    while (s_mon_running) {
        if (external_spi2_owner_active()) {
            glog("[!] NRF24 monitor paused/stopped: external SPI2 owner active.\n");
            break;
        }

        bool r1_ok = false, r2_ok = false;
        nrf24_radio_id_t rid = NRF24_RADIO_1;
        if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
            glog("[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded during monitor.\n");
            break;
        }

        if (nrf24_lab_bus_lock(200)) {
            uint8_t pcts[126];
            const char *mode_str = "fallback_single";
            uint32_t elapsed_ms = execute_126ch_sweep_locked(true, s_mon_samples, pcts, r1_ok, r2_ok, &mode_str);
            nrf24_lab_bus_unlock();

            for (int ch = 0; ch < 126; ch++) {
                if (pcts[ch] > s_mon_peak_hold[ch]) {
                    s_mon_peak_hold[ch] = pcts[ch];
                }
            }

            emit_sweep_line(pcts);
            glog("[NRF24_DUAL_SWEEP] mode=%s elapsed_ms=%lu r1=%d r2=%d\n",
                 mode_str, (unsigned long)elapsed_ms, r1_ok ? 1 : 0, r2_ok ? 1 : 0);
            (void)classify_and_emit_detect(pcts);
            glog("Sweep complete (126/126 channels scanned, monitor).\n");
        }

        for (int i = 0; i < 4 && s_mon_running; i++) {
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }

    glog("[NRF24_MON] STOPPED\n");
    s_mon_running = false;
    s_mon_task = NULL;
    vTaskDelete(NULL);
}

void nrf24_lab_start_monitor(uint32_t samples_per_channel) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded on SPI2.\n\n");
        return;
    }

    if (samples_per_channel == 0) samples_per_channel = 15;
    if (samples_per_channel > 100) samples_per_channel = 100;
    s_mon_samples = samples_per_channel;
    s_mon_running = true;

    BaseType_t ok = xTaskCreate(nrf24_mon_task, "nrf24_mon", 4096, NULL, 3, &s_mon_task);
    if (ok != pdPASS) {
        s_mon_running = false;
        s_mon_task = NULL;
        glog("[-] Failed to create NRF24 monitor task.\n");
    }
}

void nrf24_lab_stop_monitor(void) {
    if (!s_mon_running && !s_mon_task) return;
    s_mon_running = false;
    for (int i = 0; i < 50 && s_mon_task != NULL; i++) {
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

/* ========================================================================= */
/* BENCHMARK & OTA LINK TEST                                                 */
/* ========================================================================= */

void nrf24_lab_run_benchmark_ex(uint32_t iterations, int target) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    nrf24_registers_t r1 = {0}, r2 = {0};
    bool ok1 = (target == 0 || target < 0) &&
               (nrf24_lab_read_registers_radio(NRF24_RADIO_1, &r1) == ESP_OK && r1.is_responsive);
    bool ok2 = (target == 1 || target < 0) && radio_is_enabled(NRF24_RADIO_2) &&
               (nrf24_lab_read_registers_radio(NRF24_RADIO_2, &r2) == ESP_OK && r2.is_responsive);

    if (!ok1 && !ok2) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded for benchmark.\n\n");
        return;
    }
    if (iterations == 0) iterations = 100;
    if (iterations > 5000) iterations = 5000;

    glog("\nExecuting NRF24 SPI2 Register Echo & PLL Switch Diagnostic (%lu cycles, R1=%d, R2=%d)...\n",
         (unsigned long)iterations, ok1 ? 1 : 0, ok2 ? 1 : 0);
    glog(" [Note: Tests real SPI2 register readback integrity & RF_CH write/verify; does not transmit OTA frames]\n");

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }

    uint32_t passed1 = 0, passed2 = 0;
    uint64_t start_us = (uint64_t)esp_timer_get_time();

    if (ok1) gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
    if (ok2) gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);

    for (uint32_t i = 0; i < iterations; i++) {
        uint8_t test_ch = (uint8_t)(i % 126);
        if (ok1) {
            spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, test_ch);
            uint8_t rb = spi_read_reg_radio(NRF24_RADIO_1, REG_RF_CH);
            uint8_t st = spi_read_reg_radio(NRF24_RADIO_1, REG_STATUS);
            if (rb == test_ch && st != 0xFF && st != 0x00) passed1++;
        }
        if (ok2) {
            uint8_t test_ch2 = (uint8_t)((125U - test_ch) % 126U);
            spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, test_ch2);
            uint8_t rb = spi_read_reg_radio(NRF24_RADIO_2, REG_RF_CH);
            uint8_t st = spi_read_reg_radio(NRF24_RADIO_2, REG_STATUS);
            if (rb == test_ch2 && st != 0xFF && st != 0x00) passed2++;
        }
        if ((i & 0xFF) == 0xFF) {
            vTaskDelay(1);
        }
    }

    if (ok1) spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, r1.rf_ch);
    if (ok2) spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, r2.rf_ch);
    nrf24_lab_bus_unlock();

    uint32_t duration_ms = (uint32_t)(((uint64_t)esp_timer_get_time() - start_us) / 1000ULL);
    glog(" Diagnostic Results (%lu ms):\n", (unsigned long)duration_ms);
    if (ok1) {
        glog("  Radio #1 (CS10): %lu / %lu verified (%.1f%%)\n",
             (unsigned long)passed1, (unsigned long)iterations,
             (float)passed1 * 100.0f / (float)iterations);
    }
    if (ok2) {
        glog("  Radio #2 (CS41): %lu / %lu verified (%.1f%%)\n",
             (unsigned long)passed2, (unsigned long)iterations,
             (float)passed2 * 100.0f / (float)iterations);
    }
    glog("\n");
}

void nrf24_lab_run_benchmark(uint32_t packets_to_send) {
    nrf24_lab_run_benchmark_ex(packets_to_send, 0);
}

void nrf24_lab_run_linktest(uint8_t ch, uint32_t pkts) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    if (!radio_is_enabled(NRF24_RADIO_2)) {
        glog("[!] DUAL RADIO REQUIRED: NRF24 #2 support is disabled in build.\n");
        return;
    }

    nrf24_registers_t r1 = {0}, r2 = {0};
    bool ok1 = (nrf24_lab_read_registers_radio(NRF24_RADIO_1, &r1) == ESP_OK && r1.is_responsive);
    bool ok2 = (nrf24_lab_read_registers_radio(NRF24_RADIO_2, &r2) == ESP_OK && r2.is_responsive);
    if (!ok1 || !ok2) {
        glog("[!] DUAL RADIO REQUIRED: Link test needs both Radio #1 (CS=10, ok=%d) and Radio #2 (CS=41, ok=%d).\n",
             ok1 ? 1 : 0, ok2 ? 1 : 0);
        return;
    }

    if (ch > 125) ch = 76;
    if (pkts == 0) pkts = 20;
    if (pkts > 100) pkts = 100;

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] SPI2 bus lock timeout.\n");
        return;
    }

    /* Save full radio configurations including 5-byte pipe/TX addresses */
    uint8_t r1_rx_p0[5], r1_tx_addr[5], r2_rx_p0[5], r2_tx_addr[5];
    spi_read_buf_radio(NRF24_RADIO_1, REG_RX_ADDR_P0, r1_rx_p0, 5);
    spi_read_buf_radio(NRF24_RADIO_1, REG_TX_ADDR, r1_tx_addr, 5);
    spi_read_buf_radio(NRF24_RADIO_2, REG_RX_ADDR_P0, r2_rx_p0, 5);
    spi_read_buf_radio(NRF24_RADIO_2, REG_TX_ADDR, r2_tx_addr, 5);
    uint8_t r1_pw_p0 = spi_read_reg_radio(NRF24_RADIO_1, REG_RX_PW_P0);
    uint8_t r2_pw_p0 = spi_read_reg_radio(NRF24_RADIO_2, REG_RX_PW_P0);

    static const uint8_t link_addr[5] = { 0x01, 0xE7, 0xE7, 0xE7, 0xE7 };

    /* Configure Radio #2 as PRX */
    gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
    gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);

    spi_write_reg_radio(NRF24_RADIO_2, REG_EN_AA, 0x01);
    spi_write_reg_radio(NRF24_RADIO_2, REG_EN_RXADDR, 0x01);
    spi_write_reg_radio(NRF24_RADIO_2, REG_SETUP_AW, 0x03);
    spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, ch);
    spi_write_reg_radio(NRF24_RADIO_2, REG_RF_SETUP, 0x07); /* 1 Mbps, 0 dBm, LNA_HCURR=1 */
    spi_write_reg_radio(NRF24_RADIO_2, REG_RX_PW_P0, 8);
    spi_write_reg_radio(NRF24_RADIO_2, REG_DYNPD, 0x00);
    spi_write_reg_radio(NRF24_RADIO_2, REG_FEATURE, 0x00);
    spi_write_buf_radio(NRF24_RADIO_2, REG_RX_ADDR_P0, link_addr, 5);
    spi_send_cmd_radio(NRF24_RADIO_2, NRF_CMD_FLUSH_RX);
    spi_write_reg_radio(NRF24_RADIO_2, REG_STATUS, 0x70);
    spi_write_reg_radio(NRF24_RADIO_2, REG_CONFIG, 0x0F); /* PWR_UP=1, PRIM_RX=1, 2B CRC */

    /* Configure Radio #1 as PTX */
    spi_write_reg_radio(NRF24_RADIO_1, REG_EN_AA, 0x01);
    spi_write_reg_radio(NRF24_RADIO_1, REG_EN_RXADDR, 0x01);
    spi_write_reg_radio(NRF24_RADIO_1, REG_SETUP_AW, 0x03);
    spi_write_reg_radio(NRF24_RADIO_1, REG_SETUP_RETR, 0x25); /* 750us ARD, 5 retries */
    spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, ch);
    spi_write_reg_radio(NRF24_RADIO_1, REG_RF_SETUP, 0x07);
    spi_write_reg_radio(NRF24_RADIO_1, REG_DYNPD, 0x00);
    spi_write_reg_radio(NRF24_RADIO_1, REG_FEATURE, 0x00);
    spi_write_buf_radio(NRF24_RADIO_1, REG_TX_ADDR, link_addr, 5);
    spi_write_buf_radio(NRF24_RADIO_1, REG_RX_ADDR_P0, link_addr, 5);
    spi_send_cmd_radio(NRF24_RADIO_1, NRF_CMD_FLUSH_TX);
    spi_write_reg_radio(NRF24_RADIO_1, REG_STATUS, 0x70);
    spi_write_reg_radio(NRF24_RADIO_1, REG_CONFIG, 0x0E); /* PWR_UP=1, PRIM_RX=0, 2B CRC */

    vTaskDelay(pdMS_TO_TICKS(3));
    gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 1);
    esp_rom_delay_us(150);

    uint32_t rx_ok = 0;
    for (uint32_t i = 0; i < pkts; i++) {
        uint8_t tx_pkt[8] = {
            'G', 'H', 'S', 'T',
            (uint8_t)((i >> 8) & 0xFF), (uint8_t)(i & 0xFF),
            ch, (uint8_t)(0xA5U ^ (i & 0xFF))
        };

        spi_send_cmd_radio(NRF24_RADIO_1, NRF_CMD_FLUSH_TX);
        spi_write_reg_radio(NRF24_RADIO_1, REG_STATUS, 0x70);
        spi_write_payload_radio(NRF24_RADIO_1, tx_pkt, sizeof(tx_pkt));

        gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 1);
        esp_rom_delay_us(20);
        gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);

        bool tx_done = false;
        for (int t = 0; t < 40; t++) {
            esp_rom_delay_us(100);
            uint8_t st1 = spi_read_reg_radio(NRF24_RADIO_1, REG_STATUS);
            if (st1 & 0x30) { /* TX_DS or MAX_RT */
                tx_done = (st1 & 0x20) != 0;
                break;
            }
        }
        (void)tx_done;

        uint8_t st2 = spi_read_reg_radio(NRF24_RADIO_2, REG_STATUS);
        uint8_t fifo2 = spi_read_reg_radio(NRF24_RADIO_2, REG_FIFO_STATUS);
        if ((st2 & 0x40) || !(fifo2 & 0x01)) {
            uint8_t rx_pkt[8] = {0};
            spi_read_payload_radio(NRF24_RADIO_2, rx_pkt, sizeof(rx_pkt));
            if (memcmp(rx_pkt, tx_pkt, sizeof(tx_pkt)) == 0) {
                rx_ok++;
            }
        }
        spi_write_reg_radio(NRF24_RADIO_1, REG_STATUS, 0x70);
        spi_write_reg_radio(NRF24_RADIO_2, REG_STATUS, 0x70);

        if ((i % 10U) == 9U) {
            vTaskDelay(1);
        }
    }

    /* Restore all saved registers on both radios */
    gpio_set_level(radio_ce_pin(NRF24_RADIO_1), 0);
    gpio_set_level(radio_ce_pin(NRF24_RADIO_2), 0);
    spi_send_cmd_radio(NRF24_RADIO_1, NRF_CMD_FLUSH_TX);
    spi_send_cmd_radio(NRF24_RADIO_1, NRF_CMD_FLUSH_RX);
    spi_send_cmd_radio(NRF24_RADIO_2, NRF_CMD_FLUSH_TX);
    spi_send_cmd_radio(NRF24_RADIO_2, NRF_CMD_FLUSH_RX);

    spi_write_reg_radio(NRF24_RADIO_1, REG_EN_AA, r1.en_aa);
    spi_write_reg_radio(NRF24_RADIO_1, REG_EN_RXADDR, r1.en_rxaddr);
    spi_write_reg_radio(NRF24_RADIO_1, REG_SETUP_AW, r1.setup_aw);
    spi_write_reg_radio(NRF24_RADIO_1, REG_SETUP_RETR, r1.setup_retr);
    spi_write_reg_radio(NRF24_RADIO_1, REG_RF_CH, r1.rf_ch);
    spi_write_reg_radio(NRF24_RADIO_1, REG_RF_SETUP, r1.rf_setup);
    spi_write_reg_radio(NRF24_RADIO_1, REG_RX_PW_P0, r1_pw_p0);
    spi_write_reg_radio(NRF24_RADIO_1, REG_DYNPD, r1.dynpd);
    spi_write_reg_radio(NRF24_RADIO_1, REG_FEATURE, r1.feature);
    spi_write_buf_radio(NRF24_RADIO_1, REG_RX_ADDR_P0, r1_rx_p0, 5);
    spi_write_buf_radio(NRF24_RADIO_1, REG_TX_ADDR, r1_tx_addr, 5);
    spi_write_reg_radio(NRF24_RADIO_1, REG_STATUS, 0x70);
    spi_write_reg_radio(NRF24_RADIO_1, REG_CONFIG, r1.config);

    spi_write_reg_radio(NRF24_RADIO_2, REG_EN_AA, r2.en_aa);
    spi_write_reg_radio(NRF24_RADIO_2, REG_EN_RXADDR, r2.en_rxaddr);
    spi_write_reg_radio(NRF24_RADIO_2, REG_SETUP_AW, r2.setup_aw);
    spi_write_reg_radio(NRF24_RADIO_2, REG_SETUP_RETR, r2.setup_retr);
    spi_write_reg_radio(NRF24_RADIO_2, REG_RF_CH, r2.rf_ch);
    spi_write_reg_radio(NRF24_RADIO_2, REG_RF_SETUP, r2.rf_setup);
    spi_write_reg_radio(NRF24_RADIO_2, REG_RX_PW_P0, r2_pw_p0);
    spi_write_reg_radio(NRF24_RADIO_2, REG_DYNPD, r2.dynpd);
    spi_write_reg_radio(NRF24_RADIO_2, REG_FEATURE, r2.feature);
    spi_write_buf_radio(NRF24_RADIO_2, REG_RX_ADDR_P0, r2_rx_p0, 5);
    spi_write_buf_radio(NRF24_RADIO_2, REG_TX_ADDR, r2_tx_addr, 5);
    spi_write_reg_radio(NRF24_RADIO_2, REG_STATUS, 0x70);
    spi_write_reg_radio(NRF24_RADIO_2, REG_CONFIG, r2.config);

    nrf24_lab_bus_unlock();

    float ok_pct = (float)rx_ok * 100.0f / (float)pkts;
    glog("[NRF24_LINK] ch=%u sent=%lu rx=%lu ok_pct=%.1f\n",
         ch, (unsigned long)pkts, (unsigned long)rx_ok, ok_pct);
}

/* ========================================================================= */
/* PROMISCUOUS PACKET CAPTURE (SINGLE & DUAL RADIO)                          */
/* ========================================================================= */

typedef struct {
    uint8_t config;
    uint8_t en_aa;
    uint8_t en_rxaddr;
    uint8_t setup_aw;
    uint8_t rf_ch;
    uint8_t rf_setup;
    uint8_t rx_pw_p0;
    uint8_t rx_pw_p1;
    uint8_t rx_addr_p0[2];
    uint8_t rx_addr_p1[2];
} sniff_saved_regs_t;

static void configure_sniff_radio_locked(nrf24_radio_id_t id, uint8_t ch, uint8_t rf_setup,
                                         sniff_saved_regs_t *saved) {
    saved->config    = spi_read_reg_radio(id, REG_CONFIG);
    saved->en_aa     = spi_read_reg_radio(id, REG_EN_AA);
    saved->en_rxaddr = spi_read_reg_radio(id, REG_EN_RXADDR);
    saved->setup_aw  = spi_read_reg_radio(id, REG_SETUP_AW);
    saved->rf_ch     = spi_read_reg_radio(id, REG_RF_CH);
    saved->rf_setup  = spi_read_reg_radio(id, REG_RF_SETUP);
    saved->rx_pw_p0  = spi_read_reg_radio(id, REG_RX_PW_P0);
    saved->rx_pw_p1  = spi_read_reg_radio(id, REG_RX_PW_P1);
    spi_read_buf_radio(id, REG_RX_ADDR_P0, saved->rx_addr_p0, 2);
    spi_read_buf_radio(id, REG_RX_ADDR_P1, saved->rx_addr_p1, 2);

    gpio_set_level(radio_ce_pin(id), 0);
    spi_write_reg_radio(id, REG_CONFIG, 0x03);      /* PWR_UP=1, PRIM_RX=1, EN_CRC=0 */
    spi_write_reg_radio(id, REG_EN_AA, 0x00);
    spi_write_reg_radio(id, REG_EN_RXADDR, 0x03);   /* Pipe 0 (0xAA) + Pipe 1 (0x55) */
    spi_write_reg_radio(id, REG_SETUP_AW, 0x00);    /* 2-byte promiscuous preamble match */
    static const uint8_t p0[2] = { 0xAA, 0x00 };
    static const uint8_t p1[2] = { 0x55, 0x00 };
    spi_write_buf_radio(id, REG_RX_ADDR_P0, p0, 2);
    spi_write_buf_radio(id, REG_RX_ADDR_P1, p1, 2);
    spi_write_reg_radio(id, REG_RX_PW_P0, 32);
    spi_write_reg_radio(id, REG_RX_PW_P1, 32);
    spi_write_reg_radio(id, REG_RF_CH, ch);
    spi_write_reg_radio(id, REG_RF_SETUP, rf_setup);
    spi_send_cmd_radio(id, NRF_CMD_FLUSH_RX);
    spi_write_reg_radio(id, REG_STATUS, 0x70);
    gpio_set_level(radio_ce_pin(id), 1);
}

static void restore_sniff_radio_locked(nrf24_radio_id_t id, const sniff_saved_regs_t *saved) {
    gpio_set_level(radio_ce_pin(id), 0);
    spi_send_cmd_radio(id, NRF_CMD_FLUSH_RX);
    spi_write_reg_radio(id, REG_CONFIG, saved->config);
    spi_write_reg_radio(id, REG_EN_AA, saved->en_aa);
    spi_write_reg_radio(id, REG_EN_RXADDR, saved->en_rxaddr);
    spi_write_reg_radio(id, REG_SETUP_AW, saved->setup_aw);
    spi_write_reg_radio(id, REG_RF_CH, saved->rf_ch);
    spi_write_reg_radio(id, REG_RF_SETUP, saved->rf_setup);
    spi_write_reg_radio(id, REG_RX_PW_P0, saved->rx_pw_p0);
    spi_write_reg_radio(id, REG_RX_PW_P1, saved->rx_pw_p1);
    spi_write_buf_radio(id, REG_RX_ADDR_P0, saved->rx_addr_p0, 2);
    spi_write_buf_radio(id, REG_RX_ADDR_P1, saved->rx_addr_p1, 2);
    spi_write_reg_radio(id, REG_STATUS, 0x70);
}

static bool is_noise_frame(const uint8_t *buf, size_t len) {
    uint8_t first = buf[0];
    size_t same_as_first = 0;
    size_t aa55_count = 0;
    for (size_t i = 0; i < len; i++) {
        if (buf[i] == first) same_as_first++;
        if (buf[i] == 0xAA || buf[i] == 0x55 || buf[i] == 0x00 || buf[i] == 0xFF) {
            aa55_count++;
        }
    }
    if (same_as_first >= len - 2) return true;
    if (aa55_count >= len - 1) return true;
    return false;
}

static void poll_sniff_radio_locked(nrf24_radio_id_t id, uint8_t ch, const char *rate_str,
                                    uint8_t payload[32], char hex_str[65]) {
    uint8_t status = spi_read_reg_radio(id, REG_STATUS);
    uint8_t fifo = spi_read_reg_radio(id, REG_FIFO_STATUS);
    if ((status & 0x40) || !(fifo & 0x01)) {
        uint8_t pipe = (status >> 1) & 0x07;
        uint8_t rpd = spi_read_reg_radio(id, REG_RPD) & 0x01;
        spi_read_payload_radio(id, payload, 32);
        spi_write_reg_radio(id, REG_STATUS, 0x40);

        if (!is_noise_frame(payload, 32)) {
            for (int i = 0; i < 32; i++) {
                snprintf(&hex_str[i * 2], 3, "%02X", payload[i]);
            }
            hex_str[64] = '\0';
            glog("[NRF24_PKT] radio=%u ch=%u pipe=%u rate=%s rpd=%u hex=%s\n",
                 (id == NRF24_RADIO_2) ? 2U : 1U, ch, pipe, rate_str, rpd, hex_str);
        }
    }
}

static void nrf24_sniff_task(void *arg) {
    (void)arg;
    const char *rate_str = (s_sniff_rate_kbps == 250) ? "250kbps"
                         : (s_sniff_rate_kbps == 2000) ? "2Mbps"
                         : "1Mbps";

    uint8_t rf_setup = 0x07;
    if (s_sniff_rate_kbps == 250) rf_setup = 0x27;
    else if (s_sniff_rate_kbps == 2000) rf_setup = 0x0F;

    bool dual = s_sniff_dual;
    nrf24_radio_id_t rid = s_sniff_radio;
    sniff_saved_regs_t saved1 = {0}, saved2 = {0};

    if (!nrf24_lab_bus_lock(500)) {
        glog("[!] NRF24 sniffer failed to acquire SPI2 bus lock.\n");
        s_sniff_running = false;
        s_sniff_task = NULL;
        vTaskDelete(NULL);
        return;
    }

    if (dual) {
        configure_sniff_radio_locked(NRF24_RADIO_1, s_sniff_ch, rf_setup, &saved1);
        configure_sniff_radio_locked(NRF24_RADIO_2, s_sniff_ch2, rf_setup, &saved2);
        nrf24_lab_bus_unlock();
        glog("[NRF24_SNIFF] STARTED dual ch1=%u ch2=%u rate=%s pipes=P0(AA)+P1(55)\n",
             s_sniff_ch, s_sniff_ch2, rate_str);
    } else {
        configure_sniff_radio_locked(rid, s_sniff_ch, rf_setup, &saved1);
        nrf24_lab_bus_unlock();
        glog("[NRF24_SNIFF] STARTED radio=%u ch=%u freq=%uMHz rate=%s hop=%u pipes=P0(AA)+P1(55)\n",
             (rid == NRF24_RADIO_2) ? 2U : 1U, s_sniff_ch, (unsigned int)(2400U + s_sniff_ch),
             rate_str, s_hop_mode);
    }

    uint8_t payload[32];
    char hex_str[65];
    static const uint8_t ble_chs[3] = { 2, 26, 80 };
    uint8_t hop_idx = 0;
    uint32_t last_hop_ms = (uint32_t)(esp_timer_get_time() / 1000ULL);
    uint8_t cur_ch = s_sniff_ch;

    while (s_sniff_running) {
        if (external_spi2_owner_active()) {
            break;
        }
        if (nrf24_lab_bus_lock(50)) {
            if (!dual && s_hop_mode > 0) {
                uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000ULL);
                uint32_t hop_period = (s_hop_mode == 1) ? 120U : 40U;
                if ((now_ms - last_hop_ms) >= hop_period) {
                    last_hop_ms = now_ms;
                    if (s_hop_mode == 1) {
                        hop_idx = (uint8_t)((hop_idx + 1U) % 3U);
                        cur_ch = ble_chs[hop_idx];
                    } else {
                        cur_ch = (uint8_t)((cur_ch + 1U) % 126U);
                    }
                    gpio_set_level(radio_ce_pin(rid), 0);
                    spi_write_reg_radio(rid, REG_RF_CH, cur_ch);
                    gpio_set_level(radio_ce_pin(rid), 1);
                }
            }

            if (dual) {
                poll_sniff_radio_locked(NRF24_RADIO_1, s_sniff_ch, rate_str, payload, hex_str);
                poll_sniff_radio_locked(NRF24_RADIO_2, s_sniff_ch2, rate_str, payload, hex_str);
            } else {
                poll_sniff_radio_locked(rid, cur_ch, rate_str, payload, hex_str);
            }
            nrf24_lab_bus_unlock();
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    if (nrf24_lab_bus_lock(500)) {
        if (dual) {
            restore_sniff_radio_locked(NRF24_RADIO_1, &saved1);
            restore_sniff_radio_locked(NRF24_RADIO_2, &saved2);
        } else {
            restore_sniff_radio_locked(rid, &saved1);
        }
        nrf24_lab_bus_unlock();
    }

    glog("[NRF24_SNIFF] STOPPED\n");
    s_sniff_running = false;
    s_sniff_task = NULL;
    vTaskDelete(NULL);
}

void nrf24_lab_start_sniff_radio(nrf24_radio_id_t id, uint8_t channel, uint32_t rate_kbps) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    nrf24_registers_t r;
    if (nrf24_lab_read_registers_radio(id, &r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start NRF24 sniffer on Radio #%d (CONFIG=0x%02X STATUS=0x%02X).\n\n",
             (id == NRF24_RADIO_2) ? 2 : 1, r.config, r.status);
        return;
    }

    if (channel > 125) channel = 125;
    if (rate_kbps != 250 && rate_kbps != 1000 && rate_kbps != 2000) {
        rate_kbps = 1000;
    }

    s_sniff_radio = id;
    s_sniff_dual = false;
    s_sniff_ch = channel;
    s_sniff_rate_kbps = rate_kbps;
    s_hop_mode = 0;
    s_sniff_running = true;

    BaseType_t ok = xTaskCreate(nrf24_sniff_task, "nrf24_sniff", 4096, NULL, 4, &s_sniff_task);
    if (ok != pdPASS) {
        s_sniff_running = false;
        s_sniff_task = NULL;
        glog("[-] Failed to create NRF24 sniffer task.\n");
    }
}

void nrf24_lab_start_sniff(uint8_t channel, uint32_t rate_kbps) {
    nrf24_lab_start_sniff_radio(NRF24_RADIO_1, channel, rate_kbps);
}

void nrf24_lab_start_sniff_hop_radio(nrf24_radio_id_t id, uint8_t hop_mode, uint32_t rate_kbps) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    nrf24_registers_t r;
    if (nrf24_lab_read_registers_radio(id, &r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start NRF24 hop sniffer on Radio #%d.\n\n",
             (id == NRF24_RADIO_2) ? 2 : 1);
        return;
    }

    if (rate_kbps != 250 && rate_kbps != 1000 && rate_kbps != 2000) {
        rate_kbps = 1000;
    }

    s_sniff_radio = id;
    s_sniff_dual = false;
    s_sniff_ch = (hop_mode == 1) ? 2 : 0;
    s_sniff_rate_kbps = rate_kbps;
    s_hop_mode = (hop_mode == 2) ? 2 : 1;
    s_sniff_running = true;

    BaseType_t ok = xTaskCreate(nrf24_sniff_task, "nrf24_sniff", 4096, NULL, 4, &s_sniff_task);
    if (ok != pdPASS) {
        s_sniff_running = false;
        s_sniff_task = NULL;
        glog("[-] Failed to create NRF24 hop sniffer task.\n");
    }
}

void nrf24_lab_start_sniff_hop(uint8_t hop_mode, uint32_t rate_kbps) {
    nrf24_lab_start_sniff_hop_radio(NRF24_RADIO_1, hop_mode, rate_kbps);
}

void nrf24_lab_start_dual_sniff(uint8_t ch1, uint8_t ch2, uint32_t rate_kbps) {
    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }
    stop_background_tasks_only();

    if (ch1 > 125) ch1 = 125;
    if (ch2 > 125) ch2 = 125;
    if (rate_kbps != 250 && rate_kbps != 1000 && rate_kbps != 2000) {
        rate_kbps = 1000;
    }

    nrf24_registers_t r1 = {0}, r2 = {0};
    bool ok1 = (nrf24_lab_read_registers_radio(NRF24_RADIO_1, &r1) == ESP_OK && r1.is_responsive);
    bool ok2 = radio_is_enabled(NRF24_RADIO_2) &&
               (nrf24_lab_read_registers_radio(NRF24_RADIO_2, &r2) == ESP_OK && r2.is_responsive);

    if (!ok1 && !ok2) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Neither Radio #1 nor Radio #2 responded for dualsniff.\n\n");
        return;
    }

    if (ok1 && !ok2) {
        glog("[!] Radio 2 unresponsive on CS=41; falling back to single-radio sniff on Radio #1 (ch=%u).\n", ch1);
        nrf24_lab_start_sniff_radio(NRF24_RADIO_1, ch1, rate_kbps);
        return;
    }
    if (!ok1 && ok2) {
        glog("[!] Radio 1 unresponsive on CS=10; falling back to single-radio sniff on Radio #2 (ch=%u).\n", ch2);
        nrf24_lab_start_sniff_radio(NRF24_RADIO_2, ch2, rate_kbps);
        return;
    }

    s_sniff_radio = NRF24_RADIO_1;
    s_sniff_dual = true;
    s_sniff_ch = ch1;
    s_sniff_ch2 = ch2;
    s_sniff_rate_kbps = rate_kbps;
    s_hop_mode = 0;
    s_sniff_running = true;

    BaseType_t ok = xTaskCreate(nrf24_sniff_task, "nrf24_sniff", 4096, NULL, 4, &s_sniff_task);
    if (ok != pdPASS) {
        s_sniff_running = false;
        s_sniff_dual = false;
        s_sniff_task = NULL;
        glog("[-] Failed to create dual NRF24 sniffer task.\n");
    }
}

void nrf24_lab_stop_sniff(void) {
    if (!s_sniff_running && !s_sniff_task) return;
    s_sniff_running = false;
    for (int i = 0; i < 50 && s_sniff_task != NULL; i++) {
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

/* ========================================================================= */
/* ON-SCREEN ST7789 LVGL MINI SPECTRUM OVERLAY (LOW-02 GENERATION GUARD)     */
/* ========================================================================= */

static void screen_close_cb(lv_event_t *e) {
    (void)e;
    s_screen_running = false;
    s_screen_gen++;
    if (s_spec_overlay) {
        lv_obj_del(s_spec_overlay);
        s_spec_overlay = NULL;
        s_spec_chart = NULL;
        memset(s_spec_bars, 0, sizeof(s_spec_bars));
        s_spec_lbl = NULL;
    }
}

static void screen_create_async(void *arg) {
    uint32_t gen = (uint32_t)(uintptr_t)arg;
    if (gen != s_screen_gen || !s_screen_running) return;
    if (s_spec_overlay) return;

    lv_obj_t *scr = lv_scr_act();
    if (!scr) return;

    s_spec_overlay = lv_obj_create(scr);
    lv_obj_set_size(s_spec_overlay, 228, 200);
    lv_obj_center(s_spec_overlay);
    lv_obj_set_style_bg_color(s_spec_overlay, lv_color_hex(0x0B0F19), 0);
    lv_obj_set_style_border_color(s_spec_overlay, lv_color_hex(0x00D2FF), 0);
    lv_obj_set_style_border_width(s_spec_overlay, 2, 0);
    lv_obj_set_style_radius(s_spec_overlay, 8, 0);
    lv_obj_set_style_pad_all(s_spec_overlay, 6, 0);
    lv_obj_clear_flag(s_spec_overlay, LV_OBJ_FLAG_SCROLLABLE);

    s_spec_lbl = lv_label_create(s_spec_overlay);
    lv_label_set_text(s_spec_lbl, "NRF24 2.4GHz Sweep...");
    lv_obj_set_style_text_color(s_spec_lbl, lv_color_hex(0x00E5FF), 0);
    lv_obj_align(s_spec_lbl, LV_ALIGN_TOP_LEFT, 2, 2);

    lv_obj_t *close_btn = lv_btn_create(s_spec_overlay);
    lv_obj_set_size(close_btn, 26, 22);
    lv_obj_align(close_btn, LV_ALIGN_TOP_RIGHT, 0, 0);
    lv_obj_set_style_bg_color(close_btn, lv_color_hex(0xDC2626), 0);
    lv_obj_add_event_cb(close_btn, screen_close_cb, LV_EVENT_CLICKED, NULL);
    lv_obj_t *xlbl = lv_label_create(close_btn);
    lv_label_set_text(xlbl, "X");
    lv_obj_center(xlbl);

    s_spec_chart = lv_obj_create(s_spec_overlay);
    lv_obj_set_size(s_spec_chart, 212, 152);
    lv_obj_align(s_spec_chart, LV_ALIGN_BOTTOM_MID, 0, 0);
    lv_obj_set_style_bg_color(s_spec_chart, lv_color_hex(0x0F172A), 0);
    lv_obj_set_style_border_width(s_spec_chart, 0, 0);
    lv_obj_set_style_pad_all(s_spec_chart, 2, 0);
    lv_obj_clear_flag(s_spec_chart, LV_OBJ_FLAG_SCROLLABLE);

    for (int i = 0; i < 42; i++) {
        lv_obj_t *bar = lv_obj_create(s_spec_chart);
        lv_obj_set_style_border_width(bar, 0, 0);
        lv_obj_set_style_radius(bar, 1, 0);
        lv_obj_set_style_bg_color(bar, lv_color_hex(0x10B981), 0);
        lv_obj_set_size(bar, 4, 2);
        lv_obj_align(bar, LV_ALIGN_BOTTOM_LEFT, i * 5, 0);
        s_spec_bars[i] = bar;
    }
}

static void screen_update_async(void *arg) {
    uint32_t gen = (uint32_t)(uintptr_t)arg;
    if (gen != s_screen_gen || !s_screen_running) return;
    if (!s_spec_overlay || !s_spec_chart) return;

    for (int i = 0; i < 42; i++) {
        if (!s_spec_bars[i]) continue;
        lv_coord_t h = (lv_coord_t)((s_screen_bins[i] * 144) / 100);
        if (h < 2) h = 2;
        lv_obj_set_height(s_spec_bars[i], h);
        lv_obj_set_style_bg_color(
            s_spec_bars[i],
            s_screen_bins[i] >= 60 ? lv_color_hex(0xF59E0B) : lv_color_hex(0x10B981),
            0
        );
    }
    if (s_spec_lbl) {
        lv_label_set_text_fmt(s_spec_lbl, "2.4GHz PK:CH%u (%u%%)",
                              s_screen_peak_ch, s_screen_peak_pct);
    }
}

static void screen_destroy_async(void *arg) {
    uint32_t gen = (uint32_t)(uintptr_t)arg;
    if (gen != s_screen_gen && s_screen_running) return;
    if (s_spec_overlay) {
        lv_obj_del(s_spec_overlay);
        s_spec_overlay = NULL;
        s_spec_chart = NULL;
        memset(s_spec_bars, 0, sizeof(s_spec_bars));
        s_spec_lbl = NULL;
    }
}

static void nrf24_screen_task(void *arg) {
    uint32_t my_gen = (uint32_t)(uintptr_t)arg;
    display_manager_lvgl_async_call(screen_create_async, (void *)(uintptr_t)my_gen);
    vTaskDelay(pdMS_TO_TICKS(100));

    while (s_screen_running && my_gen == s_screen_gen) {
        if (external_spi2_owner_active()) {
            break;
        }
        bool r1_ok = false, r2_ok = false;
        nrf24_radio_id_t rid = NRF24_RADIO_1;
        if (pick_sweep_radios(&rid, &r1_ok, &r2_ok) && nrf24_lab_bus_lock(200)) {
            uint8_t pcts[126];
            const char *mode_str = "single";
            (void)execute_126ch_sweep_locked(true, 5, pcts, r1_ok, r2_ok, &mode_str);
            nrf24_lab_bus_unlock();

            uint8_t pk_ch = 0, pk_pct = 0;
            for (int b = 0; b < 42; b++) {
                uint8_t max_bin = 0;
                for (int sub = 0; sub < 3; sub++) {
                    uint8_t ch = (uint8_t)(b * 3 + sub);
                    uint8_t pct = pcts[ch];
                    if (pct > max_bin) max_bin = pct;
                    if (pct > pk_pct) { pk_pct = pct; pk_ch = ch; }
                }
                s_screen_bins[b] = max_bin;
            }
            s_screen_peak_ch = pk_ch;
            s_screen_peak_pct = pk_pct;
            display_manager_lvgl_async_call(screen_update_async, (void *)(uintptr_t)my_gen);
        }
        for (int i = 0; i < 10 && s_screen_running && my_gen == s_screen_gen; i++) {
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }

    display_manager_lvgl_async_call(screen_destroy_async, (void *)(uintptr_t)my_gen);
    s_screen_task = NULL;
    vTaskDelete(NULL);
}

void nrf24_lab_set_screen_overlay(bool enable) {
    if (!enable) {
        bool was_active = (s_screen_running || s_screen_task != NULL);
        s_screen_running = false;
        s_screen_gen++;
        for (int i = 0; i < 50 && s_screen_task != NULL; i++) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        display_manager_lvgl_async_call(screen_destroy_async, (void *)(uintptr_t)s_screen_gen);
        if (was_active) {
            glog("[NRF24_SCREEN] OFF\n");
        }
        return;
    }

    if (external_spi2_owner_active()) {
        glog("[!] SPI2 busy: stop LVGL NRF24 analyzer or remote stream first.\n");
        return;
    }

    if (s_screen_running && s_screen_task != NULL) {
        return;
    }

    /* LOW-02: ensure any prior screen task finishes exiting before launching a new one */
    if (s_screen_task != NULL) {
        s_screen_running = false;
        s_screen_gen++;
        for (int i = 0; i < 50 && s_screen_task != NULL; i++) {
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        if (s_screen_task != NULL) {
            glog("[-] Previous NRF24 screen overlay still shutting down; try again.\n");
            return;
        }
    }

    nrf24_lab_stop_sniff();
    nrf24_lab_stop_monitor();

    bool r1_ok = false, r2_ok = false;
    nrf24_radio_id_t rid = NRF24_RADIO_1;
    if (!pick_sweep_radios(&rid, &r1_ok, &r2_ok)) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start on-screen NRF24 spectrum.\n\n");
        return;
    }

    uint32_t gen = ++s_screen_gen;
    s_screen_running = true;
    BaseType_t ok = xTaskCreate(nrf24_screen_task, "nrf24_scr", 4096,
                                (void *)(uintptr_t)gen, 3, &s_screen_task);
    if (ok != pdPASS) {
        s_screen_running = false;
        s_screen_task = NULL;
        glog("[-] Failed to create NRF24 screen overlay task.\n");
        return;
    }
    glog("[NRF24_SCREEN] ON\n");
}

/* ========================================================================= */
/* LIFECYCLE COORDINATION                                                    */
/* ========================================================================= */

void nrf24_lab_stop_all(void) {
    stop_background_tasks_only();
    nrf24_lab_deinit();
}

bool nrf24_lab_is_active(void) {
    return s_sniff_running || (s_sniff_task != NULL) ||
           s_screen_running || (s_screen_task != NULL) ||
           s_mon_running || (s_mon_task != NULL);
}
