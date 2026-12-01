# FloodFront: hardware integration

How to wire a sensor node and a gateway, flash them, connect them to FloodFront, and calibrate a
node. The contracts live in `BUILD_PROMPT.md` §1 (pins) and §6 (packets). This guide follows them.
If anything here disagrees with them, the contract wins and this file is wrong.

```
 sensor node (ESP32)  --LoRa 866 MHz-->  gateway (ESP32)  --USB serial-->  serial_bridge.py  --HTTP-->  backend
   §6.1 CSV line                           §6.2 JSON line     (stage)         + heartbeat
                                           --Wi-Fi HTTP POST + heartbeat-->  backend           (real)
```

---

## 1. Parts

| Part | Notes |
|---|---|
| 2 × ESP32-WROOM-32 dev boards | One node, one gateway. A WROVER works too: flip the switch in `config.h` (§3). |
| 2 × SX1276/SX1278 LoRa modules (868 MHz version) | Ra-02 is 433 MHz only: it won't work at 866 MHz. Antenna on before powering up. |
| Ultrasonic: JSN-SR04T or AJ-SR04M (waterproof) | HC-SR04 is fine on the bench. |
| DS18B20 + 4.7 kΩ resistor | In air, next to the ultrasonic: the server uses it to correct the speed of sound. |
| Optional | Tipping-bucket rain gauge (reed switch), float switch, battery divider, pH and turbidity modules. |

---

## 2. Wiring (node)

| Function | GPIO (WROOM) | GPIO (WROVER) | Notes |
|---|---|---|---|
| Ultrasonic TRIG | 32 | 32 | |
| Ultrasonic ECHO | 33 | 33 | **5 V sensor:** 1 kΩ from ECHO, 2 kΩ to GND, junction to GPIO33. The ESP32 is not 5 V tolerant. |
| DS18B20 data | 4 | 4 | 4.7 kΩ pull-up from data to 3.3 V |
| Rain gauge reed switch | 25 | 25 | Switch between GPIO25 and GND (internal pull-up, interrupt, 200 ms debounce) |
| Float switch | 13 | 13 | Switch between GPIO13 and GND. Closed = wet (change `FF_FLOAT_WET_LEVEL` if yours is the other way round). |
| Battery | 36 | 36 | 100 kΩ / 100 kΩ divider. The node doubles the reading and sends the battery's mV. |
| pH | 34 | 34 | Through a divider. The node sends mV at the pin; the server applies the divider ratio. |
| Turbidity | 35 | 35 | Same as pH. See §7. |
| LoRa SCK / MISO / MOSI | 18 / 19 / 23 | same | |
| LoRa NSS / RST / DIO0 | 5 / 17 / 16 | 5 / 27 / 26 | On a WROVER, GPIO16/17 belong to PSRAM. |

The gateway only needs the LoRa module, on the same pins.

GPIO 34, 35 and 36 are input-only ADC1 pins. That is why the analog sensors sit there: ADC2 stops
working while Wi-Fi is on.

---

## 3. Flashing

1. **Arduino IDE:**
   - Install the board package **esp32 by Espressif** (tested with 4.0.0).
   - Pick the board **ESP32 Dev Module**.
2. **Libraries** (Library Manager):
   - **LoRa** by Sandeep Mistry;
   - **OneWire** by Paul Stoffregen;
   - **DallasTemperature** by Miles Burton.
3. **Node:**
   - Open `firmware/node/node.ino` and edit `firmware/node/config.h`:
     - `FF_NODE_ID`: must match the node you register in Settings → Nodes.
     - `FF_BOARD_WROVER`: uncomment on a WROVER.
     - `FF_HAS_*`: set to `1` only for the sensors that are wired. A sensor that isn't fitted sends an empty field, which shows as "No sensor", never as 0.
     - `FF_STAGE_MODE`: `1` sends every 2 s (bench and stage). `0` sends every 60 s, or every 10 s while the water is rising.
   - Flash it. At 115200 baud, the serial monitor shows each line as it is sent: `sent v1,FF-N01,3,17,1712,26.94,,,,,`.
4. **Gateway:**
   - Open `firmware/gateway/gateway.ino` and edit `firmware/gateway/config.h`:
     - `FF_GATEWAY_ID`: must match Settings → Gateways.
     - `FF_OUTPUT`: `FF_OUTPUT_SERIAL` for the stage (USB + bridge), or `FF_OUTPUT_WIFI` for a real install.
   - For Wi-Fi only: copy `secrets.example.h` to `secrets.h` and fill in the Wi-Fi network, the gateway key and the backend URL. `secrets.h` is git-ignored. **Never commit it**: the repository is public.
5. **Radio settings** (`FF_LORA_*`) must be identical on the node and the gateway:
   - frequency: 866.0 MHz, inside the 865–867 MHz licence-exempt band;
   - SF9;
   - 125 kHz bandwidth;
   - sync word 0x46.

`firmware/**/secrets.h` is in `.gitignore`, and CI compiles both sketches on every push.

---

## 4. Connecting to FloodFront

### Register the gateway and the node
1. Sign in as an admin and open **Settings → Gateways → Add**.
   - The gateway key is shown **once**. Copy it into the bridge's environment (stage) or `secrets.h` (Wi-Fi).
2. Open **Settings → Nodes → Add**. Use the same `node_id` as `FF_NODE_ID`. Nothing is pre-filled, and a node without calibration shows "Node not calibrated" instead of a depth.

The backend rejects packets from unknown gateway keys and unknown node IDs. It lists them on
**System Health** so you can see what is knocking.

### Stage: gateway on USB, serial bridge on the laptop
```powershell
# PowerShell, from the repo root. The key goes in the environment, never on the command line.
$env:FLOODFRONT_GATEWAY_KEY = "ffgw_..."
backend\.venv\Scripts\python tools\serial_bridge.py --list-ports
backend\.venv\Scripts\python tools\serial_bridge.py --port COM5 --gateway-id FF-GW01
```
- The bridge posts each JSON line and stamps `bridge_received_at`.
- It sends a heartbeat every 2 s, so the dashboard shows "disconnected" within 10 s when the cable is pulled.
- It keeps up to 1,000 packets while the backend is down.
- Lines starting with `#` are gateway logs. The bridge only echoes them.

With Docker, use `--url http://localhost:8080`. Natively, the default `http://127.0.0.1:8000` is right.

### Real install: gateway on Wi-Fi
- The gateway POSTs each packet to `/api/v1/ingest/sensor` with `X-Gateway-Key`, and a heartbeat every 5 s.
- It keeps 32 packets while the backend is unreachable.
- It drops a packet the backend rejects (4xx), printing the reason on serial.
- It stamps `gateway_received_at` once NTP has set its clock. Until then it sends `null`, and the server uses its own receive time.
- Use `https://` with `FF_ROOT_CA` set outside a trusted local network. Plain `http://` sends the gateway key in the clear.

Known gap: LoRa frames are not authenticated, so anyone on 866 MHz who knows the CSV format can
inject a line. That is acceptable for the stage and needs fixing before a real deployment.

---

## 5. Calibrating a node

All depth maths runs on the server (§6.4), so calibration is done in **Settings → Nodes**. The node never needs re-flashing.

| Field | How to get it |
|---|---|
| `mount_height_cm` | Tape-measure from the sensor's face straight down to the **dry** ground. Without it, depth stays "Node not calibrated". |
| `sensor_offset_cm` | With the ground dry, compare the node's reported distance with `mount_height_cm` and enter the difference. Usually 0 to 2 cm (QUESTIONS.md Q24). |
| `min_range_cm` / `max_range_cm` | From the sensor's datasheet. The JSN-SR04T has a blind zone of about 20 cm, so water closer than that shows "Water at the sensor ceiling: depth unknown" and raises a Critical alert instead of showing a wrong depth. |
| `rain_mm_per_tip` | Pour a known volume V (mL) slowly into the funnel and count the tips N. mm per tip = V ÷ (funnel area in cm² × N) × 10. Rain stays empty until this is set. |
| `float_height_cm` | Height of the float switch above the dry ground. Used to flag "sensors disagree". |
| Divider ratios | (R1 + R2) ÷ R2 of each analog divider, e.g. 1.5 for 10 kΩ / 20 kΩ. |
| `expected_interval_s` | 2 on stage, 60 in the field. A node is **stale** after 3 missed intervals and **offline** after 10. |

After calibrating, pour water under the sensor. The sensor page's live graph should show the depth
climbing within 2 s of each packet, with the change since the start of the range above it.

---

## 6. Checking it with curl (no hardware)

A packet in the §6.2 format, saved as `packet.json`:
```json
{
  "schema": "floodfront.sensor.v1",
  "node_id": "FF-N01",
  "boot_count": 12,
  "seq": 1042,
  "fw": "0.1.0",
  "readings": {
    "us_echo_us": 10612, "us_distance_cm": null, "temp_c": 27.6, "rain_tips_total": 3,
    "float_wet": false, "battery_mv": 3920, "ph_pin_mv": null, "turbidity_pin_mv": null
  },
  "link": { "rssi_dbm": -97, "snr_db": 7.5, "gateway_id": "FF-GW01" },
  "gateway_received_at": null
}
```
```powershell
curl.exe -i -X POST http://127.0.0.1:8000/api/v1/ingest/sensor `
  -H "Content-Type: application/json" -H "X-Gateway-Key: $env:FLOODFRONT_GATEWAY_KEY" `
  --data-binary "@packet.json"
```
- `201` = stored.
- `200` with `"duplicate": true` = the same `(node_id, boot_count, seq)` was already stored.
- Errors explain themselves:
  - `401 missing_gateway_key` / `unknown_gateway_key`
  - `400 invalid_json`
  - `422 invalid_packet`, with one line per bad field
  - `422 unknown_node`

**Only post test packets to a throwaway install** (the acceptance check below), never to the
database the dashboard shows. A hand-typed packet in the real database is a fake reading (rule 1).

### The Phase 1 acceptance check
`tests/acceptance/live_check.py` runs in a throwaway schema and drops it afterwards:
1. It sets up an empty install and checks every headline shows a reason, not a number.
2. It registers a test gateway and node.
3. It times a curl POST until the WebSocket push reaches the screen (the target is ≤ 2 s; measured 128 ms on the dev laptop).
4. It checks the error messages.

The steps are in the file's docstring:
```powershell
backend\.venv\Scripts\python tests\acceptance\live_check.py setup --out <a folder outside the repo>
# start the second server it prints, then:
backend\.venv\Scripts\python tests\acceptance\live_check.py check --out <same folder>
backend\.venv\Scripts\python tests\acceptance\live_check.py stream --out <same folder> --count 90   # optional: scripted rising water for the graph
backend\.venv\Scripts\python tests\acceptance\live_check.py teardown --out <same folder>
```
The output folder holds the one-off admin password and gateway key, which is why it stays outside the repository.

---

## 7. Turbidity

- The node sends `turbidity_pin_mv`, the millivolts at the ESP32 pin.
- Every reading is kept.
- The sensor page graphs it beside depth and temperature:
  - as the **sensor output voltage** when the node's turbidity divider ratio is set (pin mV × ratio);
  - otherwise as the **pin voltage**, labelled as such.
- On most analog turbidity modules the voltage **falls** as the water gets muddier.
- FloodFront does not convert to NTU yet. The contract has no calibration format, and a guessed curve would be a number without a source. That is QUESTIONS.md Q32.

---

## 8. When something is wrong

| Symptom | Likely cause |
|---|---|
| `# LoRa module not found` | NSS/RST/DIO0 wiring, or a WROVER without `FF_BOARD_WROVER` |
| Node sends, gateway hears nothing | Frequency, SF, bandwidth or sync word differ; antenna missing; a 433 MHz module |
| `# dropped LoRa packet (expected 11 fields, got 9)` | Node and gateway firmware from different versions |
| Depth shows "No sensor" while the node is online | No echo came back (fewer than 3 of 5 pings): water inside the blind zone, a soft or sloping surface, or the ECHO divider missing on a 5 V sensor |
| Temperature shows "No sensor" | Missing 4.7 kΩ pull-up, or `FF_HAS_DS18B20` is 0 |
| Gateway Wi-Fi: `heartbeat failed (401)` | Wrong `FF_GATEWAY_KEY`, or the gateway was re-registered (new key) |
| Bridge: `unknown_node` | The node ID isn't registered, or has a typo; System Health lists the ID it saw |
