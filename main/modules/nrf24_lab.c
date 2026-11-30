#include "modules/nrf24_lab.h"
#include "hardware/board_config.h"
#include "driver/spi_master.h"
#include "driver/gpio.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "core/serial_manager.h"
#include "core/glog.h"
#include "managers/display_manager.h"
#include "lvgl.h"
#include <string.h>
#include <stdio.h>

static const char *TAG = "NRF24Lab";
static spi_device_handle_t s_spi_dev = NULL;
static bool s_initialized = false;

/* NRF24 Command definitions */
#define NRF_CMD_R_REGISTER       0x00
#define NRF_CMD_W_REGISTER       0x20
#define NRF_CMD_R_RX_PAYLOAD     0x61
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
#define REG_RX_PW_P0             0x11
#define REG_RX_PW_P1             0x12
#define REG_FIFO_STATUS          0x17
#define REG_DYNPD                0x1C
#define REG_FEATURE              0x1D

static TaskHandle_t s_sniff_task = NULL;
static volatile bool s_sniff_running = false;
static uint8_t s_sniff_ch = 2;
static uint32_t s_sniff_rate_kbps = 1000;
static uint8_t s_hop_mode = 0; /* 0=fixed, 1=BLE(2,26,80), 2=ALL(0..125) */

static TaskHandle_t s_screen_task = NULL;
static volatile bool s_screen_running = false;
static lv_obj_t *s_spec_overlay = NULL;
static lv_obj_t *s_spec_chart = NULL;
static lv_obj_t *s_spec_bars[42];
static lv_obj_t *s_spec_lbl = NULL;
static uint8_t s_screen_bins[42];
static uint8_t s_screen_peak_ch = 0;
static uint8_t s_screen_peak_pct = 0;

static uint8_t spi_read_reg(uint8_t reg) {
    if (!s_spi_dev) return 0xFF;

    uint8_t tx[2] = { (uint8_t)(NRF_CMD_R_REGISTER | (reg & 0x1F)), 0xFF };
    uint8_t rx[2] = { 0, 0 };

    spi_transaction_t t = {
        .length = 16,
        .tx_buffer = tx,
        .rx_buffer = rx,
    };
    esp_err_t err = spi_device_polling_transmit(s_spi_dev, &t);
    if (err != ESP_OK) return 0xFF;

    return rx[1];
}

static void spi_write_reg(uint8_t reg, uint8_t val) {
    if (!s_spi_dev) return;

    uint8_t tx[2] = { (uint8_t)(NRF_CMD_W_REGISTER | (reg & 0x1F)), val };
    spi_transaction_t t = {
        .length = 16,
        .tx_buffer = tx,
    };
    spi_device_polling_transmit(s_spi_dev, &t);
}

static void spi_send_cmd(uint8_t cmd) {
    if (!s_spi_dev) return;
    spi_transaction_t t = {
        .length = 8,
        .tx_buffer = &cmd,
    };
    spi_device_polling_transmit(s_spi_dev, &t);
}

static void spi_write_buf(uint8_t reg, const uint8_t *buf, size_t len) {
    if (!s_spi_dev || len == 0 || len > 32) return;
    uint8_t tx[33];
    tx[0] = (uint8_t)(NRF_CMD_W_REGISTER | (reg & 0x1F));
    memcpy(&tx[1], buf, len);
    spi_transaction_t t = {
        .length = (len + 1) * 8,
        .tx_buffer = tx,
    };
    spi_device_polling_transmit(s_spi_dev, &t);
}

static void spi_read_payload(uint8_t *buf, size_t len) {
    if (!s_spi_dev || len == 0 || len > 32) return;
    uint8_t tx[33];
    uint8_t rx[33];
    tx[0] = NRF_CMD_R_RX_PAYLOAD;
    memset(&tx[1], NRF_CMD_NOP, len);
    spi_transaction_t t = {
        .length = (len + 1) * 8,
        .tx_buffer = tx,
        .rx_buffer = rx,
    };
    if (spi_device_polling_transmit(s_spi_dev, &t) == ESP_OK) {
        memcpy(buf, &rx[1], len);
    }
}

esp_err_t nrf24_lab_init(void) {
    if (s_initialized) return ESP_OK;

    /* Verify CE and CS GPIOs */
    static bool s_ce_configured = false;
    if (!s_ce_configured) {
        gpio_config_t ce_cfg = {
            .pin_bit_mask = (1ULL << BOARD_PIN_RF_CE),
            .mode = GPIO_MODE_OUTPUT,
            .pull_up_en = GPIO_PULLUP_DISABLE,
            .pull_down_en = GPIO_PULLDOWN_DISABLE,
            .intr_type = GPIO_INTR_DISABLE,
        };
        gpio_config(&ce_cfg);
        s_ce_configured = true;
    }
    gpio_set_level(BOARD_PIN_RF_CE, 0);

    /* Check if SPI2 bus is already initialized by board HAL */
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
        return err;
    }

    spi_device_interface_config_t dev_cfg = {
        .command_bits = 0,
        .address_bits = 0,
        .clock_speed_hz = BOARD_RF_SPI_CLOCK_HZ,
        .mode = 0,
        .spics_io_num = BOARD_PIN_RF_SPI_CS,
        .queue_size = 1,
    };
    err = spi_bus_add_device(BOARD_RF_SPI_HOST, &dev_cfg, &s_spi_dev);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "spi_bus_add_device failed on SPI2: %s", esp_err_to_name(err));
        return err;
    }

    s_initialized = true;
    ESP_LOGI(TAG, "NRF24 Lab initialized on SPI2 (MOSI=11, MISO=13, SCK=12, CS=10, CE=14)");
    return ESP_OK;
}

void nrf24_lab_deinit(void) {
    gpio_set_level(BOARD_PIN_RF_CE, 0);
    if (s_spi_dev) {
        spi_bus_remove_device(s_spi_dev);
        s_spi_dev = NULL;
    }
    s_initialized = false;
}

esp_err_t nrf24_lab_read_registers(nrf24_registers_t *regs) {
    if (!regs) return ESP_ERR_INVALID_ARG;
    if (!s_initialized) {
        esp_err_t err = nrf24_lab_init();
        if (err != ESP_OK) return err;
    }

    regs->config      = spi_read_reg(REG_CONFIG);
    regs->en_aa       = spi_read_reg(REG_EN_AA);
    regs->en_rxaddr   = spi_read_reg(REG_EN_RXADDR);
    regs->setup_aw    = spi_read_reg(REG_SETUP_AW);
    regs->setup_retr  = spi_read_reg(REG_SETUP_RETR);
    regs->rf_ch       = spi_read_reg(REG_RF_CH);
    regs->rf_setup    = spi_read_reg(REG_RF_SETUP);
    regs->status      = spi_read_reg(REG_STATUS);
    regs->rpd         = spi_read_reg(REG_RPD);
    regs->fifo_status = spi_read_reg(REG_FIFO_STATUS);
    regs->dynpd       = spi_read_reg(REG_DYNPD);
    regs->feature     = spi_read_reg(REG_FEATURE);

    /* Verification: If all 0x00 or all 0xFF, chip is unpowered or disconnected */
    regs->is_responsive = (regs->config != 0x00 && regs->config != 0xFF &&
                           regs->status != 0x00 && regs->status != 0xFF);
    board_set_periph_presence(PERIPH_ID_SPI2_NRF24,
                              regs->is_responsive ? HW_PRESENCE_AVAILABLE : HW_PRESENCE_DISCONNECTED,
                              ESP_OK);
    if (!regs->is_responsive) {
        nrf24_lab_deinit();
    }
    return ESP_OK;
}

void nrf24_lab_dump_registers(void) {
    nrf24_registers_t r;
    esp_err_t err = nrf24_lab_read_registers(&r);

    glog("\n=================================================================================\n");
    glog("                NRF24L01+ REGISTER INSPECTOR & HARDWARE DIAGNOSTICS              \n");
    glog("=================================================================================\n");
    glog(" Target Host: SPI2_HOST (FSPI) | Pins: CS=10, MOSI=11, SCK=12, MISO=13, CE=14   \n");
    glog("---------------------------------------------------------------------------------\n");

    if (err != ESP_OK || !r.is_responsive) {
        glog(" [!] HARDWARE UNRESPONSIVE: SPI readback returned 0x%02X / 0x%02X.\n", r.config, r.status);
        glog("     Troubleshooting Checklist:\n");
        glog("     1. Verify 8-pin adapter VCC is wired to 5V (VIN), NOT 3.3V.\n");
        glog("     2. Check SPI wiring: MOSI=GPIO11, MISO=GPIO13, SCK=GPIO12, CSN=GPIO10, CE=GPIO14.\n");
        glog("     3. Ensure GND pin is firmly grounded.\n");
        glog("=================================================================================\n\n");
        return;
    }

    glog(" Status: MODULE CONNECTED & RESPONSIVE\n\n");
    glog(" Register        | Raw Hex | Decoded Bitfield Values\n");
    glog("-----------------+---------+-----------------------------------------------------\n");

    /* CONFIG */
    bool pwr_up = (r.config & 0x02) != 0;
    bool prim_rx = (r.config & 0x01) != 0;
    bool en_crc = (r.config & 0x08) != 0;
    glog(" 0x00 CONFIG     |  0x%02X   | PWR_UP=%d, PRIM_RX=%d (%s), EN_CRC=%d\n",
         r.config, pwr_up, prim_rx, prim_rx ? "PRX" : "PTX", en_crc);

    /* EN_AA */
    glog(" 0x01 EN_AA      |  0x%02X   | Auto-Ack: P0=%d P1=%d P2=%d P3=%d P4=%d P5=%d\n",
         r.en_aa,
         (r.en_aa & 1), (r.en_aa >> 1) & 1, (r.en_aa >> 2) & 1,
         (r.en_aa >> 3) & 1, (r.en_aa >> 4) & 1, (r.en_aa >> 5) & 1);

    /* SETUP_AW */
    uint8_t aw = (r.setup_aw & 0x03) + 2;
    glog(" 0x03 SETUP_AW   |  0x%02X   | Address Width: %d Bytes\n", r.setup_aw, aw);

    /* SETUP_RETR */
    uint16_t ard_us = (((r.setup_retr >> 4) & 0x0F) + 1) * 250;
    uint8_t arc = r.setup_retr & 0x0F;
    glog(" 0x04 SETUP_RETR |  0x%02X   | Retransmit Delay: %u us, Retries: %d\n", r.setup_retr, ard_us, arc);

    /* RF_CH */
    glog(" 0x05 RF_CH      |  0x%02X   | Channel: %d (Frequency: %d MHz)\n", r.rf_ch, r.rf_ch, 2400 + r.rf_ch);

    /* RF_SETUP */
    const char *dr_str = "1 Mbps";
    if (r.rf_setup & (1 << 5)) dr_str = "250 kbps";
    else if (r.rf_setup & (1 << 3)) dr_str = "2 Mbps";

    const char *pwr_str = "0 dBm";
    uint8_t rf_pwr = (r.rf_setup >> 1) & 0x03;
    if (rf_pwr == 0) pwr_str = "-18 dBm";
    else if (rf_pwr == 1) pwr_str = "-12 dBm";
    else if (rf_pwr == 2) pwr_str = "-6 dBm";

    glog(" 0x06 RF_SETUP   |  0x%02X   | Data Rate: %s, Power: %s\n", r.rf_setup, dr_str, pwr_str);

    /* STATUS */
    glog(" 0x07 STATUS     |  0x%02X   | RX_DR=%d, TX_DS=%d, MAX_RT=%d, RX_P_NO=%d\n",
         r.status, (r.status >> 6) & 1, (r.status >> 5) & 1, (r.status >> 4) & 1, (r.status >> 1) & 7);

    /* FIFO_STATUS */
    glog(" 0x17 FIFO_STAT  |  0x%02X   | TX_FULL=%d, TX_EMPTY=%d, RX_FULL=%d, RX_EMPTY=%d\n",
         r.fifo_status, (r.fifo_status >> 5) & 1, (r.fifo_status >> 4) & 1,
         (r.fifo_status >> 1) & 1, r.fifo_status & 1);

    glog("=================================================================================\n\n");
}

void nrf24_lab_run_channel_sweep(uint32_t samples_per_channel) {
    nrf24_lab_stop_sniff();
    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot run 2.4GHz channel sweep (NRF24 CONFIG=0x%02X STATUS=0x%02X).\n",
             r.config, r.status);
        glog("    Connect powered NRF24L01+ module on SPI2 (CS=10, MOSI=11, SCK=12, MISO=13, CE=14) first.\n\n");
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 10;
    if (samples_per_channel > 100) samples_per_channel = 100;

    glog("\nStarting 126-Channel RF Activity Sweep (2.400 - 2.525 GHz, %lu samples/ch)...\n",
         (unsigned long)samples_per_channel);

    uint8_t prev_config = r.config;
    uint8_t prev_ch = r.rf_ch;
    /* Put NRF24 in Standby-I (CE=0) to configure RX mode cleanly */
    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_write_reg(REG_CONFIG, 0x03); /* PWR_UP=1, PRIM_RX=1 */
    vTaskDelay(pdMS_TO_TICKS(5));

    glog(" CH  | Freq (GHz) | Activity Histogram (%% of samples Carrier Detected)\n");
    glog("-----+------------+------------------------------------------------------\n");

    for (uint8_t ch = 0; ch < 126; ch++) {
        gpio_set_level(BOARD_PIN_RF_CE, 0);
        spi_write_reg(REG_RF_CH, ch);
        gpio_set_level(BOARD_PIN_RF_CE, 1);
        uint32_t hits = 0;

        for (uint32_t s = 0; s < samples_per_channel; s++) {
            esp_rom_delay_us(170); /* Dwell time for PLL lock & RPD latch */
            uint8_t rpd = spi_read_reg(REG_RPD);
            if (rpd & 0x01) hits++;
        }

        uint32_t pct = (hits * 100) / samples_per_channel;
        char bar[26];
        int bar_len = (pct * 25) / 100;
        if (bar_len > 25) bar_len = 25;
        for (int b = 0; b < bar_len; b++) bar[b] = '#';
        bar[bar_len] = '\0';

        if (pct > 0 || (ch % 10 == 0)) {
            glog(" %3d | 2.%03d GHz | %3lu%% | %-25s\n", ch, 400 + ch, (unsigned long)pct, bar);
        }
    }

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_write_reg(REG_RF_CH, prev_ch);
    spi_write_reg(REG_CONFIG, prev_config);
    glog("Sweep complete (126/126 channels scanned).\n\n");
}

void nrf24_lab_run_fast_sweep(uint32_t samples_per_channel) {
    nrf24_lab_stop_sniff();
    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot run 2.4GHz fast sweep (CONFIG=0x%02X STATUS=0x%02X).\n\n",
             r.config, r.status);
        return;
    }
    if (samples_per_channel == 0) samples_per_channel = 25;
    if (samples_per_channel > 200) samples_per_channel = 200;

    uint8_t prev_config = r.config;
    uint8_t prev_ch = r.rf_ch;
    uint8_t prev_rf_setup = r.rf_setup;

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_write_reg(REG_CONFIG, 0x03); /* PWR_UP=1, PRIM_RX=1 */
    spi_write_reg(REG_RF_SETUP, (prev_rf_setup | 0x01)); /* Ensure LNA_HCURR=1 */
    vTaskDelay(pdMS_TO_TICKS(3));

    uint8_t pcts[126];
    for (uint8_t ch = 0; ch < 126; ch++) {
        gpio_set_level(BOARD_PIN_RF_CE, 0);
        spi_write_reg(REG_RF_CH, ch);
        gpio_set_level(BOARD_PIN_RF_CE, 1);
        uint32_t hits = 0;
        for (uint32_t s = 0; s < samples_per_channel; s++) {
            esp_rom_delay_us(150);
            if (spi_read_reg(REG_RPD) & 0x01) hits++;
        }
        pcts[ch] = (uint8_t)((hits * 100U) / samples_per_channel);
    }

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_write_reg(REG_RF_CH, prev_ch);
    spi_write_reg(REG_RF_SETUP, prev_rf_setup);
    spi_write_reg(REG_CONFIG, prev_config);

    char line[560];
    int pos = snprintf(line, sizeof(line), "[NRF24_SWEEP] ");
    for (int ch = 0; ch < 126 && pos < (int)sizeof(line) - 6; ch++) {
        pos += snprintf(&line[pos], sizeof(line) - pos, "%u%s", pcts[ch], (ch < 125) ? "," : "\n");
    }
    glog("%s", line);
    glog("Sweep complete (126/126 channels scanned).\n");
}

void nrf24_lab_run_benchmark(uint32_t iterations) {
    nrf24_lab_stop_sniff();
    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot run SPI2 register benchmark (CONFIG=0x%02X STATUS=0x%02X).\n\n",
             r.config, r.status);
        return;
    }
    if (iterations == 0) iterations = 100;
    if (iterations > 5000) iterations = 5000;

    glog("\nExecuting NRF24 SPI2 Register Echo & PLL Switch Diagnostic (%lu cycles)...\n",
         (unsigned long)iterations);
    glog(" [Note: Tests real SPI2 register readback integrity & RF_CH write/verify; does not transmit OTA frames]\n");

    uint8_t orig_ch = r.rf_ch;
    uint32_t passed = 0;
    uint64_t start_us = (uint64_t)esp_timer_get_time();

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    for (uint32_t i = 0; i < iterations; i++) {
        uint8_t test_ch = (uint8_t)(i % 126);
        spi_write_reg(REG_RF_CH, test_ch);
        uint8_t readback = spi_read_reg(REG_RF_CH);
        uint8_t status = spi_read_reg(REG_STATUS);
        if (readback == test_ch && status != 0xFF && status != 0x00) {
            passed++;
        }
    }
    spi_write_reg(REG_RF_CH, orig_ch);

    uint32_t duration_ms = (uint32_t)(((uint64_t)esp_timer_get_time() - start_us) / 1000ULL);
    float pass_pct = (float)passed * 100.0f / (float)iterations;

    glog(" Diagnostic Results:\n");
    glog("  SPI Cycles   : %lu\n", (unsigned long)iterations);
    glog("  Verified OK  : %lu (%.1f%%)\n", (unsigned long)passed, pass_pct);
    glog("  Elapsed Time : %lu ms\n\n", (unsigned long)duration_ms);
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

static void nrf24_sniff_task(void *arg) {
    (void)arg;
    const char *rate_str = (s_sniff_rate_kbps == 250) ? "250kbps"
                         : (s_sniff_rate_kbps == 2000) ? "2Mbps"
                         : "1Mbps";

    uint8_t prev_config = spi_read_reg(REG_CONFIG);
    uint8_t prev_en_aa = spi_read_reg(REG_EN_AA);
    uint8_t prev_en_rx = spi_read_reg(REG_EN_RXADDR);
    uint8_t prev_aw = spi_read_reg(REG_SETUP_AW);
    uint8_t prev_ch = spi_read_reg(REG_RF_CH);
    uint8_t prev_rf_setup = spi_read_reg(REG_RF_SETUP);

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_write_reg(REG_CONFIG, 0x03);      /* PWR_UP=1, PRIM_RX=1, EN_CRC=0 */
    spi_write_reg(REG_EN_AA, 0x00);       /* Disable Auto-Ack */
    spi_write_reg(REG_EN_RXADDR, 0x03);   /* Enable Pipe 0 (0xAA) and Pipe 1 (0x55) */
    spi_write_reg(REG_SETUP_AW, 0x00);    /* 2-byte address width for promiscuous preamble match */
    uint8_t promisc_p0[2] = { 0xAA, 0x00 };
    uint8_t promisc_p1[2] = { 0x55, 0x00 };
    spi_write_buf(REG_RX_ADDR_P0, promisc_p0, 2);
    spi_write_buf(REG_RX_ADDR_P1, promisc_p1, 2);
    spi_write_reg(REG_RX_PW_P0, 32);
    spi_write_reg(REG_RX_PW_P1, 32);
    spi_write_reg(REG_RF_CH, s_sniff_ch);

    uint8_t rf_setup = 0x07; /* 1 Mbps, 0 dBm, LNA_HCURR=1 */
    if (s_sniff_rate_kbps == 250) rf_setup = 0x27;
    else if (s_sniff_rate_kbps == 2000) rf_setup = 0x0F;
    spi_write_reg(REG_RF_SETUP, rf_setup);

    spi_send_cmd(NRF_CMD_FLUSH_RX);
    spi_write_reg(REG_STATUS, 0x70);
    gpio_set_level(BOARD_PIN_RF_CE, 1);

    glog("[NRF24_SNIFF] STARTED ch=%u freq=%uMHz rate=%s hop=%u pipes=P0(AA)+P1(55)\n",
         s_sniff_ch, (unsigned int)(2400 + s_sniff_ch), rate_str, s_hop_mode);

    uint8_t payload[32];
    char hex_str[65];
    static const uint8_t ble_chs[3] = { 2, 26, 80 };
    uint8_t hop_idx = 0;
    uint32_t last_hop_ms = (uint32_t)(esp_timer_get_time() / 1000ULL);
    uint8_t cur_ch = s_sniff_ch;

    while (s_sniff_running) {
        if (s_hop_mode > 0) {
            uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000ULL);
            uint32_t hop_period = (s_hop_mode == 1) ? 120U : 40U;
            if ((now_ms - last_hop_ms) >= hop_period) {
                last_hop_ms = now_ms;
                if (s_hop_mode == 1) {
                    hop_idx = (hop_idx + 1) % 3;
                    cur_ch = ble_chs[hop_idx];
                } else {
                    cur_ch = (cur_ch + 1) % 126;
                }
                gpio_set_level(BOARD_PIN_RF_CE, 0);
                spi_write_reg(REG_RF_CH, cur_ch);
                gpio_set_level(BOARD_PIN_RF_CE, 1);
            }
        }

        uint8_t status = spi_read_reg(REG_STATUS);
        uint8_t fifo = spi_read_reg(REG_FIFO_STATUS);
        if ((status & 0x40) || !(fifo & 0x01)) {
            uint8_t pipe = (status >> 1) & 0x07;
            uint8_t rpd = spi_read_reg(REG_RPD) & 0x01;
            spi_read_payload(payload, 32);
            spi_write_reg(REG_STATUS, 0x40);

            if (!is_noise_frame(payload, 32)) {
                for (int i = 0; i < 32; i++) {
                    snprintf(&hex_str[i * 2], 3, "%02X", payload[i]);
                }
                hex_str[64] = '\0';
                glog("[NRF24_PKT] ch=%u pipe=%u rate=%s rpd=%u hex=%s\n",
                     cur_ch, pipe, rate_str, rpd, hex_str);
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }

    gpio_set_level(BOARD_PIN_RF_CE, 0);
    spi_send_cmd(NRF_CMD_FLUSH_RX);
    spi_write_reg(REG_CONFIG, prev_config);
    spi_write_reg(REG_EN_AA, prev_en_aa);
    spi_write_reg(REG_EN_RXADDR, prev_en_rx);
    spi_write_reg(REG_SETUP_AW, prev_aw);
    spi_write_reg(REG_RF_CH, prev_ch);
    spi_write_reg(REG_RF_SETUP, prev_rf_setup);
    spi_write_reg(REG_STATUS, 0x70);

    glog("[NRF24_SNIFF] STOPPED\n");
    s_sniff_task = NULL;
    vTaskDelete(NULL);
}

void nrf24_lab_start_sniff(uint8_t channel, uint32_t rate_kbps) {
    nrf24_lab_stop_sniff();

    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start NRF24 sniffer (CONFIG=0x%02X STATUS=0x%02X).\n\n",
             r.config, r.status);
        return;
    }

    if (channel > 125) channel = 125;
    if (rate_kbps != 250 && rate_kbps != 1000 && rate_kbps != 2000) {
        rate_kbps = 1000;
    }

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

void nrf24_lab_start_sniff_hop(uint8_t hop_mode, uint32_t rate_kbps) {
    nrf24_lab_stop_sniff();

    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start NRF24 hop sniffer.\n\n");
        return;
    }

    if (rate_kbps != 250 && rate_kbps != 1000 && rate_kbps != 2000) {
        rate_kbps = 1000;
    }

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

void nrf24_lab_stop_sniff(void) {
    if (!s_sniff_running && !s_sniff_task) return;
    s_sniff_running = false;
    for (int i = 0; i < 30 && s_sniff_task != NULL; i++) {
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

static void screen_close_cb(lv_event_t *e) {
    (void)e;
    s_screen_running = false;
    if (s_spec_overlay) {
        lv_obj_del(s_spec_overlay);
        s_spec_overlay = NULL;
        s_spec_chart = NULL;
        memset(s_spec_bars, 0, sizeof(s_spec_bars));
        s_spec_lbl = NULL;
    }
}

static void screen_create_async(void *arg) {
    (void)arg;
    if (s_spec_overlay) return;

    lv_obj_t *scr = lv_scr_act();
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
    (void)arg;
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
    (void)arg;
    if (s_spec_overlay) {
        lv_obj_del(s_spec_overlay);
        s_spec_overlay = NULL;
        s_spec_chart = NULL;
        memset(s_spec_bars, 0, sizeof(s_spec_bars));
        s_spec_lbl = NULL;
    }
}

static void nrf24_screen_task(void *arg) {
    (void)arg;
    display_manager_lvgl_async_call(screen_create_async, NULL);
    vTaskDelay(pdMS_TO_TICKS(100));

    while (s_screen_running) {
        nrf24_registers_t r;
        if (nrf24_lab_read_registers(&r) == ESP_OK && r.is_responsive) {
            uint8_t prev_cfg = r.config;
            uint8_t prev_ch = r.rf_ch;
            gpio_set_level(BOARD_PIN_RF_CE, 0);
            spi_write_reg(REG_CONFIG, 0x03);
            vTaskDelay(pdMS_TO_TICKS(2));

            uint8_t pk_ch = 0, pk_pct = 0;
            for (int b = 0; b < 42; b++) {
                uint8_t max_bin = 0;
                for (int sub = 0; sub < 3; sub++) {
                    uint8_t ch = (uint8_t)(b * 3 + sub);
                    gpio_set_level(BOARD_PIN_RF_CE, 0);
                    spi_write_reg(REG_RF_CH, ch);
                    gpio_set_level(BOARD_PIN_RF_CE, 1);
                    uint32_t hits = 0;
                    for (int s = 0; s < 5; s++) {
                        esp_rom_delay_us(150);
                        if (spi_read_reg(REG_RPD) & 0x01) hits++;
                    }
                    uint8_t pct = (uint8_t)((hits * 100U) / 5U);
                    if (pct > max_bin) max_bin = pct;
                    if (pct > pk_pct) { pk_pct = pct; pk_ch = ch; }
                }
                s_screen_bins[b] = max_bin;
            }
            s_screen_peak_ch = pk_ch;
            s_screen_peak_pct = pk_pct;
            gpio_set_level(BOARD_PIN_RF_CE, 0);
            spi_write_reg(REG_RF_CH, prev_ch);
            spi_write_reg(REG_CONFIG, prev_cfg);
            display_manager_lvgl_async_call(screen_update_async, NULL);
        }
        for (int i = 0; i < 10 && s_screen_running; i++) {
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }

    display_manager_lvgl_async_call(screen_destroy_async, NULL);
    s_screen_task = NULL;
    vTaskDelete(NULL);
}

void nrf24_lab_set_screen_overlay(bool enable) {
    if (!enable) {
        s_screen_running = false;
        glog("[NRF24_SCREEN] OFF\n");
        return;
    }
    if (s_screen_running) return;
    nrf24_lab_stop_sniff();
    nrf24_registers_t r;
    if (nrf24_lab_read_registers(&r) != ESP_OK || !r.is_responsive) {
        glog("\n[!] HARDWARE UNRESPONSIVE: Cannot start on-screen NRF24 spectrum.\n\n");
        return;
    }
    s_screen_running = true;
    xTaskCreate(nrf24_screen_task, "nrf24_scr", 4096, NULL, 3, &s_screen_task);
    glog("[NRF24_SCREEN] ON\n");
}
