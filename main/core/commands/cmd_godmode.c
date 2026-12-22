#include "modules/rogue_detector.h"
#include "modules/deauth_monitor.h"
#include "modules/nrf24_lab.h"
#include "modules/profile_manager.h"
#include "modules/self_test.h"
#include "modules/ghost_eastereggs.h"
#include "modules/temp_monitor.h"
#include "core/serial_manager.h"
#include "core/glog.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include <stdio.h>
#include <errno.h>

static bool parse_long_strict(const char *s, long *out) {
    if (!s || *s == '\0' || !out) {
        return false;
    }
    errno = 0;
    char *endptr = NULL;
    long val = strtol(s, &endptr, 10);
    if (errno == ERANGE || endptr == s || *endptr != '\0') {
        return false;
    }
    *out = val;
    return true;
}

static uint32_t parse_clamped_u32(const char *s, uint32_t def_val, uint32_t min_val, uint32_t max_val) {
    long val = 0;
    if (!parse_long_strict(s, &val)) {
        return def_val;
    }
    if (val < (long)min_val) return min_val;
    if (val > (long)max_val) return max_val;
    return (uint32_t)val;
}

static int parse_radio_target(const char *s) {
    if (!s) return -1;
    if (strcmp(s, "1") == 0 || strcmp(s, "r1") == 0 || strcmp(s, "R1") == 0) {
        return 0;
    }
    if (strcmp(s, "2") == 0 || strcmp(s, "r2") == 0 || strcmp(s, "R2") == 0) {
        return 1;
    }
    return -1;
}

static bool parse_nrf24_rate(const char *s, bool allow_bare_2, uint32_t *rate_out) {
    if (!s || !rate_out) return false;
    if (strcasecmp(s, "250") == 0 || strcasecmp(s, "250k") == 0 || strcasecmp(s, "250kbps") == 0) {
        *rate_out = 250;
        return true;
    }
    if (strcasecmp(s, "1m") == 0 || strcasecmp(s, "1000") == 0 || strcasecmp(s, "1mbps") == 0) {
        *rate_out = 1000;
        return true;
    }
    if (strcasecmp(s, "2m") == 0 || strcasecmp(s, "2000") == 0 || strcasecmp(s, "2mbps") == 0 ||
        (allow_bare_2 && strcasecmp(s, "2") == 0)) {
        *rate_out = 2000;
        return true;
    }
    return false;
}

void handle_rogue_cmd(int argc, char **argv) {
    if (argc < 2 || strcmp(argv[1], "status") == 0) {
        rogue_detector_dump_status();
        return;
    }
    if (strcmp(argv[1], "start") == 0) {
        rogue_detector_start();
        glog("[+] Passive Rogue AP & Evil Twin Detection STARTED\n");
    } else if (strcmp(argv[1], "stop") == 0) {
        rogue_detector_stop();
        glog("[+] Passive Rogue AP & Evil Twin Detection STOPPED\n");
    } else if (strcmp(argv[1], "clear") == 0) {
        rogue_detector_clear();
        glog("[+] Rogue AP candidate database CLEARED\n");
    } else {
        glog("Usage: roguedetect [start|stop|status|clear]\n");
    }
}

void handle_deauthmon_cmd(int argc, char **argv) {
    if (argc < 2 || strcmp(argv[1], "status") == 0) {
        deauth_monitor_dump_status();
        return;
    }
    if (strcmp(argv[1], "start") == 0) {
        deauth_monitor_start();
        glog("[+] Passive Deauthentication Activity Monitor STARTED\n");
    } else if (strcmp(argv[1], "stop") == 0) {
        deauth_monitor_stop();
        glog("[+] Passive Deauthentication Activity Monitor STOPPED\n");
    } else if (strcmp(argv[1], "clear") == 0) {
        deauth_monitor_clear();
        glog("[+] Deauth statistics and history CLEARED\n");
    } else {
        glog("Usage: deauthmon [start|stop|status|clear]\n");
    }
}

void handle_nrf24lab_cmd(int argc, char **argv) {
    if (argc < 2 || strcmp(argv[1], "diag") == 0 || strcmp(argv[1], "regs") == 0) {
        int target = (argc >= 3) ? parse_radio_target(argv[2]) : -1;
        nrf24_lab_dump_registers_ex(target);
        return;
    }
    if (strcmp(argv[1], "sweep") == 0) {
        uint32_t samples = 10;
        const char *mode = NULL;
        if (argc >= 3) {
            long parsed = 0;
            if (parse_long_strict(argv[2], &parsed)) {
                samples = parse_clamped_u32(argv[2], 10, 1, 200);
                if (argc >= 4) {
                    mode = argv[3];
                }
            } else if (strcmp(argv[2], "dual") == 0 || strcmp(argv[2], "fast") == 0) {
                mode = argv[2];
            }
        }
        if (mode && strcmp(mode, "dual") == 0) {
            nrf24_lab_run_dual_sweep(samples);
        } else if (mode && strcmp(mode, "fast") == 0) {
            nrf24_lab_run_fast_sweep(samples);
        } else {
            nrf24_lab_run_channel_sweep(samples);
        }
    } else if (strcmp(argv[1], "dualsweep") == 0) {
        uint32_t samples = (argc >= 3) ? parse_clamped_u32(argv[2], 10, 1, 200) : 10;
        nrf24_lab_run_dual_sweep(samples);
    } else if (strcmp(argv[1], "scan") == 0) {
        uint32_t samples = (argc >= 3) ? parse_clamped_u32(argv[2], 15, 1, 200) : 15;
        nrf24_lab_run_passive_scan(samples);
    } else if (strcmp(argv[1], "monitor") == 0) {
        uint32_t samples = (argc >= 3) ? parse_clamped_u32(argv[2], 15, 1, 200) : 15;
        nrf24_lab_start_monitor(samples);
    } else if (strcmp(argv[1], "benchmark") == 0) {
        uint32_t cycles = 100;
        int target = -1;
        if (argc >= 3) {
            long parsed = 0;
            if (parse_long_strict(argv[2], &parsed)) {
                cycles = parse_clamped_u32(argv[2], 100, 1, 10000);
                if (argc >= 4) {
                    target = parse_radio_target(argv[3]);
                }
            } else {
                target = parse_radio_target(argv[2]);
                if (argc >= 4) {
                    cycles = parse_clamped_u32(argv[3], 100, 1, 10000);
                }
            }
        }
        nrf24_lab_run_benchmark_ex(cycles, target);
    } else if (strcmp(argv[1], "sniff") == 0) {
        nrf24_radio_id_t rid = NRF24_RADIO_1;
        uint32_t rate_kbps = 1000;
        bool is_hop = false;
        uint8_t hop_mode = 1;
        bool has_ch = false;
        int ch = 2;

        for (int i = 2; i < argc; i++) {
            const char *tok = argv[i];
            if (strcmp(tok, "r1") == 0 || strcmp(tok, "R1") == 0) {
                rid = NRF24_RADIO_1;
            } else if (strcmp(tok, "r2") == 0 || strcmp(tok, "R2") == 0) {
                rid = NRF24_RADIO_2;
            } else if (strcmp(tok, "hop") == 0) {
                is_hop = true;
                if (i + 1 < argc) {
                    if (strcmp(argv[i + 1], "all") == 0) {
                        hop_mode = 2;
                        i++;
                    } else if (strcmp(argv[i + 1], "ble") == 0) {
                        hop_mode = 1;
                        i++;
                    }
                }
            } else if (parse_nrf24_rate(tok, (is_hop || has_ch), &rate_kbps)) {
                /* rate_kbps updated */
            } else {
                long parsed_ch = 0;
                if (parse_long_strict(tok, &parsed_ch)) {
                    if (parsed_ch < 0) parsed_ch = 0;
                    if (parsed_ch > 125) parsed_ch = 125;
                    ch = (int)parsed_ch;
                    has_ch = true;
                } else {
                    glog("[-] Invalid sniff option '%s'. Usage: nrf24lab sniff [<ch>|hop <ble|all>] [250k|1m|2m] [r1|r2]\n", tok);
                    return;
                }
            }
        }

        if (is_hop) {
            nrf24_lab_start_sniff_hop_radio(rid, hop_mode, rate_kbps);
        } else {
            nrf24_lab_start_sniff_radio(rid, (uint8_t)ch, rate_kbps);
        }
    } else if (strcmp(argv[1], "dualsniff") == 0) {
        int ch1 = 2;
        int ch2 = 80;
        uint32_t rate_kbps = 1000;
        int ch_idx = 0;

        for (int i = 2; i < argc; i++) {
            const char *tok = argv[i];
            if (parse_nrf24_rate(tok, (ch_idx >= 2), &rate_kbps)) {
                /* rate_kbps updated */
            } else {
                long parsed_ch = 0;
                if (parse_long_strict(tok, &parsed_ch)) {
                    if (parsed_ch < 0) parsed_ch = 0;
                    if (parsed_ch > 125) parsed_ch = 125;
                    if (ch_idx == 0) {
                        ch1 = (int)parsed_ch;
                    } else if (ch_idx == 1) {
                        ch2 = (int)parsed_ch;
                    }
                    ch_idx++;
                } else {
                    glog("[-] Invalid dualsniff option '%s'. Usage: nrf24lab dualsniff [<ch1>] [<ch2>] [250k|1m|2m]\n", tok);
                    return;
                }
            }
        }
        nrf24_lab_start_dual_sniff((uint8_t)ch1, (uint8_t)ch2, rate_kbps);
    } else if (strcmp(argv[1], "linktest") == 0) {
        uint32_t ch = (argc >= 3) ? parse_clamped_u32(argv[2], 76, 0, 125) : 76;
        uint32_t pkts = (argc >= 4) ? parse_clamped_u32(argv[3], 10, 1, 200) : 10;
        nrf24_lab_run_linktest((uint8_t)ch, pkts);
    } else if (strcmp(argv[1], "screen") == 0) {
        bool on = !(argc >= 3 && strcmp(argv[2], "off") == 0);
        nrf24_lab_set_screen_overlay(on);
    } else if (strcmp(argv[1], "stop") == 0) {
        nrf24_lab_stop_sniff();
        nrf24_lab_stop_monitor();
        nrf24_lab_set_screen_overlay(false);
    } else {
        glog("Usage: nrf24lab [diag [1|2|all]|regs [1|2|all]|sweep <samples> [fast|dual]|dualsweep [samples]|scan [samples]|monitor [samples]|benchmark [cycles] [1|2|all]|sniff [<ch>|hop <ble|all>] [250k|1m|2m] [r1|r2]|dualsniff [<ch1>] [<ch2>] [250k|1m|2m]|linktest [ch] [pkts]|screen [on|off]|stop]\n");
    }
}

void handle_profile_cmd(int argc, char **argv) {
    if (argc < 2 || strcmp(argv[1], "list") == 0) {
        profile_manager_dump();
        return;
    }
    if (strcmp(argv[1], "apply") == 0 || strcmp(argv[1], "set") == 0) {
        if (argc < 3) {
            glog("Error: Profile ID required. Usage: profile apply <0-%d>\n", PROFILE_ID_MAX - 1);
            return;
        }
        errno = 0;
        char *endptr = NULL;
        long id = strtol(argv[2], &endptr, 10);
        if (errno == ERANGE || endptr == argv[2] || *endptr != '\0' || id < 0 || id >= PROFILE_ID_MAX) {
            glog("Invalid profile ID '%s' (Valid range: 0 to %d)\n", argv[2], PROFILE_ID_MAX - 1);
            return;
        }
        profile_manager_apply((profile_id_t)id);
    } else {
        glog("Usage: profile [list|apply <id>]\n");
    }
}

void handle_selftest_cmd(int argc, char **argv) {
    (void)argc;
    (void)argv;
    self_test_run_all();
    ghost_unlock_achievement(ACH_FIRST_SELFTEST);
}

void handle_ghost_cmd(int argc, char **argv) {
    ghost_handle_developer_command(argc, argv);
}

void handle_temp_cmd(int argc, char **argv) {
    if (argc < 2) {
        temp_monitor_print_report(false);
        return;
    }
    const char *sub = argv[1];
    if (strcmp(sub, "c") == 0 || strcmp(sub, "C") == 0) {
        temp_monitor_set_unit(TEMP_UNIT_CELSIUS);
        temp_monitor_print_report(false);
    } else if (strcmp(sub, "f") == 0 || strcmp(sub, "F") == 0) {
        temp_monitor_set_unit(TEMP_UNIT_FAHRENHEIT);
        temp_monitor_print_report(false);
    } else if (strcmp(sub, "json") == 0) {
        temp_monitor_print_report(true);
    } else if (strcmp(sub, "status") == 0) {
        temp_monitor_print_report(false);
    } else if (strcmp(sub, "history") == 0) {
        temp_monitor_print_history();
    } else if (strcmp(sub, "reset") == 0) {
        temp_monitor_reset_stats();
        glog("[+] Temperature monitor statistics & history reset.\n");
    } else if (strcmp(sub, "interval") == 0) {
        if (argc < 3) {
            glog("Usage: temp interval <ms> (500 - 60000)\n");
            return;
        }
        uint32_t ms = (uint32_t)strtoul(argv[2], NULL, 10);
        esp_err_t err = temp_monitor_set_interval_ms(ms);
        if (err != ESP_OK) {
            glog("[-] Invalid interval %lu ms (allowed: 500 - 60000 ms)\n", (unsigned long)ms);
        } else {
            glog("[+] Temperature monitor sampling interval set to %lu ms\n", (unsigned long)ms);
        }
    } else {
        glog("Usage: temp [status|c|f|interval <ms>|history|reset|json]\n");
    }
}

void handle_sdrboot_cmd(int argc, char **argv) {
    const esp_partition_t *running = esp_ota_get_running_partition();
    const esp_partition_t *boot_part = esp_ota_get_boot_partition();
    const esp_partition_t *sdr_part = esp_partition_find_first(
        ESP_PARTITION_TYPE_APP, ESP_PARTITION_SUBTYPE_APP_OTA_1, NULL);

    if (argc >= 2 && strcmp(argv[1], "status") == 0) {
        glog("[SDRBOOT] running=%s@0x%06lx boot=%s@0x%06lx espsdr=%s@0x%06lx\n",
             running ? running->label : "none",
             running ? (unsigned long)running->address : 0UL,
             boot_part ? boot_part->label : "none",
             boot_part ? (unsigned long)boot_part->address : 0UL,
             sdr_part ? sdr_part->label : "missing",
             sdr_part ? (unsigned long)sdr_part->address : 0UL);
        return;
    }

    if (argc >= 2 && strcmp(argv[1], "enter") != 0 && strcmp(argv[1], "sdr") != 0) {
        glog("Usage: sdrboot [enter|status]\n");
        return;
    }

    if (!sdr_part) {
        glog("[-] ESP-SDR partition (ota_1) not found. Flash 16MB dual-boot partition table first.\n");
        return;
    }

    esp_err_t err = esp_ota_set_boot_partition(sdr_part);
    if (err != ESP_OK) {
        glog("[-] esp_ota_set_boot_partition(ota_1) failed: %s\n", esp_err_to_name(err));
        return;
    }

    glog("[+] Switching boot partition to ESP-SDR (%s @ 0x%06lx) and rebooting...\n",
         sdr_part->label, (unsigned long)sdr_part->address);
    glog("[+] Hold BOOT (GPIO 0) on reset or send 'GHOST' over USB to return to GhostESP.\n");
    vTaskDelay(pdMS_TO_TICKS(150));
    esp_restart();
}
