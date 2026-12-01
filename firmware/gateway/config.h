// FloodFront gateway: settings (BUILD_PROMPT §1, §6.2, §12).
// Wi-Fi password and the gateway key never go here: they live in secrets.h (git-ignored).
#pragma once

// Must match the gateway registered in Settings -> Gateways.
#define FF_GATEWAY_ID "FF-GW01"

// ---------------------------------------------------------------------------
// Output
//   FF_OUTPUT_SERIAL: one JSON line per packet on USB serial; tools/serial_bridge.py posts it (stage).
//   FF_OUTPUT_WIFI:   POST each packet to the backend with X-Gateway-Key, plus a heartbeat (real).
// ---------------------------------------------------------------------------
#define FF_OUTPUT_SERIAL 1
#define FF_OUTPUT_WIFI 2
#define FF_OUTPUT FF_OUTPUT_SERIAL

#define FF_SERIAL_BAUD 115200   // serial_bridge.py --baud must match

// ---------------------------------------------------------------------------
// Board: uncomment for an ESP32-WROVER (GPIO16/17 belong to PSRAM there).
// ---------------------------------------------------------------------------
// #define FF_BOARD_WROVER

#define FF_PIN_LORA_SCK 18
#define FF_PIN_LORA_MISO 19
#define FF_PIN_LORA_MOSI 23
#define FF_PIN_LORA_NSS 5
#ifdef FF_BOARD_WROVER
#define FF_PIN_LORA_RST 27
#define FF_PIN_LORA_DIO0 26
#else
#define FF_PIN_LORA_RST 17
#define FF_PIN_LORA_DIO0 16
#endif

// ---------------------------------------------------------------------------
// LoRa: must match every node (firmware/node/config.h).
// ---------------------------------------------------------------------------
#define FF_LORA_FREQ_HZ 433775000L  // the kit's Ra-02 (SX1278) is a 433 MHz module: match the node
#define FF_LORA_SF 9
#define FF_LORA_BW_HZ 125000L
#define FF_LORA_SYNC_WORD 0x46

// ---------------------------------------------------------------------------
// Wi-Fi mode only
// ---------------------------------------------------------------------------
// The gateway stamps gateway_received_at only once NTP has set its clock; until then it sends
// null and the server uses its own receive time (§6.2).
#define FF_NTP_SERVER_1 "pool.ntp.org"
#define FF_NTP_SERVER_2 "time.google.com"
#define FF_HEARTBEAT_EVERY_MS 5000UL   // the dashboard shows the gateway as lost after 10 s without one
#define FF_RETRY_EVERY_MS 2000UL
#define FF_QUEUE_SIZE 32               // packets kept while the backend is unreachable
#define FF_HTTP_TIMEOUT_MS 4000
