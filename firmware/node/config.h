// FloodFront sensor node: settings (BUILD_PROMPT §1, §6.1, §12).
// Pins, radio and intervals live here. The node has no secrets: it only transmits on LoRa.
#pragma once

// ---------------------------------------------------------------------------
// Identity
// ---------------------------------------------------------------------------
// Must match the node registered in Settings -> Nodes (letters, digits, "-" and "_", max 32).
#define FF_NODE_ID "FF-N01"

// ---------------------------------------------------------------------------
// Board: ESP32-WROOM-32 by default. On a WROVER, GPIO16/17 belong to PSRAM, so LoRa RST/DIO0 move.
// Uncomment the next line for a WROVER module (QUESTIONS.md Q2).
// ---------------------------------------------------------------------------
// #define FF_BOARD_WROVER

// ---------------------------------------------------------------------------
// Pins (§1 table)
// ---------------------------------------------------------------------------
#define FF_PIN_US_TRIG 32
#define FF_PIN_US_ECHO 33   // 5 V sensor: 1 kΩ from ECHO + 2 kΩ to GND, junction to GPIO33
#define FF_PIN_DS18B20 4    // 4.7 kΩ pull-up to 3.3 V
#define FF_PIN_RAIN 25      // reed switch to GND, internal pull-up, interrupt
#define FF_PIN_FLOAT 13     // float switch to GND, internal pull-up
#define FF_PIN_BATTERY 36   // 100 kΩ / 100 kΩ divider (ADC1)
#define FF_PIN_PH 34        // via divider (ADC1)
#define FF_PIN_TURBIDITY 35 // via divider (ADC1)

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
// Which sensors are fitted. A sensor set to 0 sends an empty CSV field, which the
// server stores as null ("No sensor"), never as 0.
// ---------------------------------------------------------------------------
#define FF_HAS_DS18B20 1
#define FF_HAS_RAIN 0
#define FF_HAS_FLOAT 0
#define FF_HAS_BATTERY 0
#define FF_HAS_PH 0
#define FF_HAS_TURBIDITY 0

// Float switch: the pin level that means "wet". With the switch wired to GND and the
// internal pull-up, a closed (wet) switch reads LOW.
#define FF_FLOAT_WET_LEVEL LOW

// Battery divider: battery voltage = pin voltage x this ratio (100 kΩ / 100 kΩ = 2.0).
// The battery is the one value the node scales itself: the contract field is the battery's mV.
// pH and turbidity are sent as millivolts at the pin; the server applies their divider ratios.
#define FF_BATTERY_DIVIDER 2.0f

// Rain gauge: ignore tips closer together than this (reed switch bounce).
#define FF_RAIN_DEBOUNCE_MS 200

// ---------------------------------------------------------------------------
// Ultrasonic (JSN-SR04T / AJ-SR04M / HC-SR04)
// ---------------------------------------------------------------------------
#define FF_US_PINGS 5             // median of this many pings (§6.2: at least 5)
#define FF_US_MIN_VALID 3         // fewer valid echoes than this -> send "no echo" (empty field)
#define FF_US_TIMEOUT_US 30000UL  // pulseIn timeout (~5 m round trip)
#define FF_US_PING_GAP_MS 60      // JSN-SR04T needs >= 50 ms between pings
#define FF_US_TRIG_PULSE_US 15    // HC-SR04 needs 10 µs, JSN-SR04T 10-20 µs

// ---------------------------------------------------------------------------
// LoRa: plain point-to-point inside the 865-867 MHz licence-exempt band (India).
// Node and gateway must use the same frequency, spreading factor, bandwidth and sync word.
// ---------------------------------------------------------------------------
#define FF_LORA_FREQ_HZ 866000000L
#define FF_LORA_SF 9
#define FF_LORA_BW_HZ 125000L
#define FF_LORA_SYNC_WORD 0x46    // private network; not the LoRaWAN 0x34
#define FF_LORA_TX_POWER_DBM 14

// ---------------------------------------------------------------------------
// Send interval (§12): stage 2 s, normal 60 s, rising 10 s.
// ---------------------------------------------------------------------------
#define FF_STAGE_MODE 1           // 1 = always send every FF_INTERVAL_STAGE_MS (demo bench)
#define FF_INTERVAL_STAGE_MS 2000UL
#define FF_INTERVAL_NORMAL_MS 60000UL
#define FF_INTERVAL_RISING_MS 10000UL

// "Rising" rule, used when FF_STAGE_MODE is 0. The node knows no thresholds, so this is the
// example rule from QUESTIONS.md Q26, waiting for the hardware team's answer: switch to the
// rising interval when the median distance has shortened by at least FF_RISING_DROP_CM over
// the last FF_RISING_WINDOW readings, and stay there for FF_RISING_HOLD readings.
#define FF_RISING_DROP_CM 2.0f
#define FF_RISING_WINDOW 3
#define FF_RISING_HOLD 30

// Serial log speed (USB debugging only; the node sends nothing over serial that the server reads).
#define FF_SERIAL_BAUD 115200
