# FloodFront hardware code

Two Arduino sketches for the ESP32, opened and flashed with the Arduino IDE:

| Folder | Board | What it does |
|---|---|---|
| `node/` | ESP32 DevKit V1 at the flood spot | Measures water depth, temperature, turbidity and pH, warns people on the spot (LEDs, buzzer, barrier arm, OLED) and sends every reading over LoRa. |
| `gateway/` | Second ESP32 with the second LoRa module | Receives the node's LoRa packets and posts them to the FloodFront server over WiFi. |

## Setup

1. Arduino IDE → Boards Manager → install **esp32 by Espressif** (3.x or 4.x). Board: **ESP32 Dev Module**.
2. Library Manager → install **LoRa** (Sandeep Mistry), **OneWire**, **DallasTemperature**, **Adafruit SSD1306** and **Adafruit GFX**.
3. Node: set `FF_NODE_ID` and `FF_MOUNT_HEIGHT_CM` in `node/config.h` to match the node registered in Settings.
4. Gateway: copy `gateway/secrets.example.h` to `gateway/secrets.h` and fill in the WiFi details, server URL and gateway key. `secrets.h` is git-ignored and must never be committed.

Both sketches compile against ESP32 core 4.0.0 (node 77% of flash, gateway 25%).

## Node wiring

| Part | ESP32 pin | Notes |
|---|---|---|
| JSN-SR04T ultrasonic | TRIG GPIO32, ECHO GPIO33 | ECHO is 5 V: 1 kΩ in series, 2 kΩ to GND, junction to GPIO33 |
| DS18B20 temperature | GPIO4 | 4.7 kΩ pull-up to 3.3 V. Mounted beside the ultrasonic: it corrects the speed of sound |
| SEN0189 turbidity | GPIO35 | 5 V output: 1 kΩ / 2 kΩ divider (ratio 1.5) |
| PH-4502C pH | GPIO34 | 5 V output: 1 kΩ / 2 kΩ divider (ratio 1.5). Calibrate in the pH 7.0 and 4.0 buffer sachets |
| SSD1306 OLED | SDA GPIO21, SCL GPIO22 | I²C address 0x3C |
| LEDs green / amber / red | GPIO14 / GPIO13 / GPIO25 | Each through 220 Ω to GND |
| Buzzer (5 V active) | GPIO26 | 1 kΩ to the BC547 base; buzzer between 5 V and the collector |
| MG995 servo (barrier arm) | GPIO27 | Signal only. Power the servo from the 5 V adapter with a 1000 µF capacitor across it; share GND |
| LoRa SX1278 (Ra-02) | SCK 18, MISO 19, MOSI 23, NSS 5, RST 17, DIO0 16 | 3.3 V only. 433 MHz spring antenna |

On a WROVER module GPIO16/17 belong to PSRAM: uncomment `FF_BOARD_WROVER` in `config.h` and LoRa moves to RST 27 / DIO0 26, the buzzer to GPIO2 and the servo to GPIO15.

## What the node does

- Every interval it measures and sends one CSV line on LoRa:
  `v1,<node_id>,<boot>,<seq>,<echo_us>,<temp_c>,<rain_tips>,<float>,<batt_mv>,<ph_mv>,<turb_mv>`.
  An empty field means "not fitted" and is stored as missing, never as 0. The kit has no rain gauge, float switch or battery, so those fields stay empty.
- It sends raw measurements only. Depth, rise rate, pH and alerts are worked out on the server from the node's calibration, so moving or recalibrating a node needs no re-flash.
- Local warning, its own backup if the radio or server is down: green below 15 cm, amber from 15 cm (unsafe for people), red from 30 cm (unsafe for small cars) with the buzzer beeping and the barrier arm lowered. It steps back down only after the water falls 2 cm below a level.
