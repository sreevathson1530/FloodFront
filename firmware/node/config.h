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
#define FF_PIN_PH 34        // PH-4502C Po: 1 kΩ in series, 2 kΩ to GND, junction to GPIO34 (ADC1)
#define FF_PIN_TURBIDITY 35 // SEN0189 A: 1 kΩ in series, 2 kΩ to GND, junction to GPIO35 (ADC1)

// Warning outputs at the site (the node kit): OLED, three LEDs, buzzer and barrier servo.
#define FF_PIN_OLED_SDA 21  // SSD1306 0.96" I²C, address 0x3C
#define FF_PIN_OLED_SCL 22
#define FF_PIN_LED_GREEN 14 // each LED through a 220 Ω resistor to GND
#define FF_PIN_LED_AMBER 13 // shared with the float switch pin: fit one or the other
#define FF_PIN_LED_RED 25   // shared with the rain gauge pin: fit one or the other
#ifdef FF_BOARD_WROVER
#define FF_PIN_BUZZER 2     // WROVER: GPIO26/27 carry LoRa, so the buzzer and servo move
#define FF_PIN_SERVO 15
#else
#define FF_PIN_BUZZER 26    // 1 kΩ to the BC547 base; buzzer between 5 V and the collector
#define FF_PIN_SERVO 27     // MG995 signal; servo power from the 5 V adapter, 1000 µF across it
#endif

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
#define FF_HAS_PH 1
#define FF_HAS_TURBIDITY 1
// The warning outputs: 0 leaves the pin untouched (and frees it for something else).
#define FF_HAS_OLED 1
#define FF_HAS_LEDS 1
#define FF_HAS_BUZZER 1
#define FF_HAS_BARRIER 1

#if FF_HAS_LEDS && FF_HAS_FLOAT
#error "The amber LED and the float switch share GPIO13: fit one, or move one in config.h"
#endif
#if FF_HAS_LEDS && FF_HAS_RAIN
#error "The red LED and the rain gauge share GPIO25: fit one, or move one in config.h"
#endif

// Float switch: the pin level that means "wet". With the switch wired to GND and the
// internal pull-up, a closed (wet) switch reads LOW.
#define FF_FLOAT_WET_LEVEL LOW

// Battery divider: battery voltage = pin voltage x this ratio (100 kΩ / 100 kΩ = 2.0).
// The battery is the one value the node scales itself: the contract field is the battery's mV.
// pH and turbidity are sent as millivolts at the pin; the server applies their divider ratios.
#define FF_BATTERY_DIVIDER 2.0f

// ---------------------------------------------------------------------------
// Local warning (LEDs, buzzer, barrier, OLED). The server decides alerts; this is the node's own
// backup so the site still warns people if the radio or the server is down. Use the same mount
// height as the node's calibration in Settings, and the same depths as the dashboard's rules.
// ---------------------------------------------------------------------------
#define FF_MOUNT_HEIGHT_CM 200.0f  // sensor face to the dry road, as entered in Settings
#define FF_WARN_AMBER_CM 15.0f     // unsafe for people: amber LED
#define FF_WARN_RED_CM 30.0f       // unsafe for small cars: red LED, buzzer, barrier down
#define FF_WARN_HYSTERESIS_CM 2.0f // the water must fall this far below a level to step back down
#define FF_SERVO_OPEN_DEG 0        // barrier arm up (road open)
#define FF_SERVO_CLOSED_DEG 90     // barrier arm across the road
#define FF_BUZZER_ON_MS 300        // beep pattern while red: on, then off
#define FF_BUZZER_OFF_MS 700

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
// LoRa: plain point-to-point, node to gateway.
// Node and gateway must use the same frequency, spreading factor, bandwidth and sync word.
// ---------------------------------------------------------------------------
// The kit's Ra-02 (SX1278) and spring antennas are 433 MHz parts; 433.05-434.79 MHz is also
// licence-exempt for low-power devices in India. Use 866 MHz only with SX1276 (868 MHz) modules.
#define FF_LORA_FREQ_HZ 433775000L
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
