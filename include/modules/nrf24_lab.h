#ifndef MODULES_NRF24_LAB_H
#define MODULES_NRF24_LAB_H

#ifdef __cplusplus
extern "C" {
#endif

#include "esp_err.h"
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    NRF24_RADIO_1 = 0,
    NRF24_RADIO_2 = 1,
    NRF24_RADIO_MAX = 2
} nrf24_radio_id_t;

typedef struct {
    uint8_t config;
    uint8_t en_aa;
    uint8_t en_rxaddr;
    uint8_t setup_aw;
    uint8_t setup_retr;
    uint8_t rf_ch;
    uint8_t rf_setup;
    uint8_t status;
    uint8_t rpd;
    uint8_t fifo_status;
    uint8_t dynpd;
    uint8_t feature;
    bool    is_responsive;
} nrf24_registers_t;

/**
 * @brief Initialize the NRF24 Lab & Research Subsystem on SPI2_HOST.
 */
esp_err_t nrf24_lab_init(void);

/**
 * @brief Deinitialize NRF24 SPI device handles to release SPI2 CS cleanly.
 */
void nrf24_lab_deinit(void);

/**
 * @brief Acquire the shared SPI2 NRF24 coordination mutex.
 */
bool nrf24_lab_bus_lock(uint32_t timeout_ms);

/**
 * @brief Release the shared SPI2 NRF24 coordination mutex.
 */
void nrf24_lab_bus_unlock(void);

/**
 * @brief Non-destructive unified hardware presence probe for a specific radio.
 *
 * Shares s_nrf_mutex and persistent SPI2 device handles with nrf24_lab so
 * active tasks or CS GPIO matrix routing are never disrupted.
 *
 * @param id Radio index (NRF24_RADIO_1 or NRF24_RADIO_2).
 * @param cfg_out Optional CONFIG register readback.
 * @param st_out Optional STATUS register readback.
 * @return ESP_OK if responsive, ESP_ERR_NOT_FOUND if disconnected,
 *         ESP_ERR_INVALID_STATE if an external SPI2 owner is active.
 */
esp_err_t nrf24_lab_probe_presence(nrf24_radio_id_t id, uint8_t *cfg_out, uint8_t *st_out);

/**
 * @brief Read back and decode all primary NRF24 registers for Radio #1 over SPI2.
 */
esp_err_t nrf24_lab_read_registers(nrf24_registers_t *regs);

/**
 * @brief Read back and decode all primary NRF24 registers for a given radio over SPI2.
 */
esp_err_t nrf24_lab_read_registers_radio(nrf24_radio_id_t id, nrf24_registers_t *regs);

/**
 * @brief Dump human-readable register bitfield analysis to serial console (both radios).
 */
void nrf24_lab_dump_registers(void);

/**
 * @brief Dump register bitfield analysis for target radio (0=R1, 1=R2, -1=all).
 */
void nrf24_lab_dump_registers_ex(int target);

/**
 * @brief Perform a comprehensive 126-channel spectrum activity scan.
 */
void nrf24_lab_run_channel_sweep(uint32_t samples_per_channel);

/**
 * @brief Perform a high-speed 126-channel sweep emitting a single compact [NRF24_SWEEP] telemetry line.
 */
void nrf24_lab_run_fast_sweep(uint32_t samples_per_channel);

/**
 * @brief Perform a split-band dual-radio 126-channel sweep (R1: 0..62, R2: 63..125) with graceful fallback.
 */
void nrf24_lab_run_dual_sweep(uint32_t samples_per_channel);

/**
 * @brief Run passive 126-channel activity & interference scan (nRFBox safe/defensive mode).
 */
void nrf24_lab_run_passive_scan(uint32_t samples_per_channel);

/**
 * @brief Start non-blocking continuous 2.4 GHz monitor task with peak-hold & interference classification.
 */
void nrf24_lab_start_monitor(uint32_t samples_per_channel);

/**
 * @brief Stop active continuous 2.4 GHz monitor task if running.
 */
void nrf24_lab_stop_monitor(void);

/**
 * @brief Run a controlled SPI2 register benchmark on Radio #1.
 */
void nrf24_lab_run_benchmark(uint32_t packets_to_send);

/**
 * @brief Run SPI2 register echo benchmark on target radio (0=R1, 1=R2, -1=all interleaved).
 */
void nrf24_lab_run_benchmark_ex(uint32_t iterations, int target);

/**
 * @brief Start non-blocking pseudo-promiscuous 2.4 GHz packet capture on Radio #1.
 */
void nrf24_lab_start_sniff(uint8_t channel, uint32_t rate_kbps);

/**
 * @brief Start non-blocking pseudo-promiscuous 2.4 GHz packet capture on a specific radio.
 */
void nrf24_lab_start_sniff_radio(nrf24_radio_id_t id, uint8_t channel, uint32_t rate_kbps);

/**
 * @brief Start channel-hopping promiscuous capture on Radio #1.
 */
void nrf24_lab_start_sniff_hop(uint8_t hop_mode, uint32_t rate_kbps);

/**
 * @brief Start channel-hopping promiscuous capture on a specific radio.
 */
void nrf24_lab_start_sniff_hop_radio(nrf24_radio_id_t id, uint8_t hop_mode, uint32_t rate_kbps);

/**
 * @brief Start simultaneous dual-radio packet capture (R1 on ch1, R2 on ch2) with fallback.
 */
void nrf24_lab_start_dual_sniff(uint8_t ch1, uint8_t ch2, uint32_t rate_kbps);

/**
 * @brief Run an OTA Enhanced ShockBurst link test from Radio #1 (PTX) to Radio #2 (PRX).
 */
void nrf24_lab_run_linktest(uint8_t ch, uint32_t pkts);

/**
 * @brief Stop active NRF24 packet capture task if running.
 */
void nrf24_lab_stop_sniff(void);

/**
 * @brief Show or hide the on-screen ST7789 LVGL mini 2.4 GHz spectrum overlay.
 */
void nrf24_lab_set_screen_overlay(bool enable);

/**
 * @brief Stop all active nrf24_lab tasks and release SPI2 handles cleanly.
 */
void nrf24_lab_stop_all(void);

/**
 * @brief Return true if nrf24_lab currently has an active sniff or screen task.
 */
bool nrf24_lab_is_active(void);

#ifdef __cplusplus
}
#endif

#endif /* MODULES_NRF24_LAB_H */
