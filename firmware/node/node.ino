// FloodFront sensor node (ESP32 + ultrasonic + DS18B20 + LoRa SX127x).
//
// Every interval it measures and sends one §6.1 CSV line on LoRa:
//   v1,<node_id>,<boot_count>,<seq>,<echo_us>,<temp_c>,<rain_tips>,<float>,<batt_mv>,<ph_mv>,<turb_mv>
// An empty field means "no value" and becomes null on the server, never 0.
//
// The node sends raw measurements only. Depth, rise rate and alerts are worked out on the
// server from the node's calibration (mount height etc.), so nothing here needs re-flashing
// when the node is moved or recalibrated.
//
// Libraries (Arduino IDE -> Library Manager): "LoRa" by Sandeep Mistry, "OneWire" by
// Paul Stoffregen, "DallasTemperature" by Miles Burton. Board: "ESP32 Dev Module".

#include <Arduino.h>
#include <Preferences.h>
#include <SPI.h>
#include <LoRa.h>
#include <WiFi.h>
#include "config.h"

#if FF_HAS_DS18B20
#include <OneWire.h>
#include <DallasTemperature.h>
OneWire oneWire(FF_PIN_DS18B20);
DallasTemperature ds18b20(&oneWire);
#endif

static const char *FW_VERSION = "0.1.0";

static uint32_t bootCount = 0;
static uint32_t seq = 0;
static bool loraReady = false;

// ---- Rain gauge: interrupt counter with debounce -------------------------------------------
#if FF_HAS_RAIN
static volatile uint32_t rainTips = 0;
static volatile uint32_t lastTipMs = 0;

void IRAM_ATTR onRainTip() {
  uint32_t now = millis();
  if (now - lastTipMs >= FF_RAIN_DEBOUNCE_MS) {
    rainTips = rainTips + 1;  // (not ++: deprecated on volatile in C++20)
    lastTipMs = now;
  }
}
#endif

// ---- "Rising" interval (QUESTIONS.md Q26 example rule) -------------------------------------
static float recentCm[FF_RISING_WINDOW];
static uint8_t recentCount = 0;
static uint16_t risingLeft = 0;

// ---- Helpers --------------------------------------------------------------------------------
static void sortUL(unsigned long *a, int n) {
  for (int i = 1; i < n; i++) {
    unsigned long v = a[i];
    int j = i - 1;
    while (j >= 0 && a[j] > v) {
      a[j + 1] = a[j];
      j--;
    }
    a[j + 1] = v;
  }
}

/** Median echo time of FF_US_PINGS pings in µs, or 0 when too few pings came back. */
static unsigned long measureEchoUs() {
  unsigned long echoes[FF_US_PINGS];
  int valid = 0;
  for (int i = 0; i < FF_US_PINGS; i++) {
    digitalWrite(FF_PIN_US_TRIG, LOW);
    delayMicroseconds(4);
    digitalWrite(FF_PIN_US_TRIG, HIGH);
    delayMicroseconds(FF_US_TRIG_PULSE_US);
    digitalWrite(FF_PIN_US_TRIG, LOW);
    unsigned long us = pulseIn(FF_PIN_US_ECHO, HIGH, FF_US_TIMEOUT_US);
    if (us > 0) echoes[valid++] = us;  // 0 = timed out, no echo
    delay(FF_US_PING_GAP_MS);
  }
  if (valid < FF_US_MIN_VALID) return 0;
  sortUL(echoes, valid);
  return (valid % 2) ? echoes[valid / 2] : (echoes[valid / 2 - 1] + echoes[valid / 2]) / 2;
}

/** Average of 8 readings in millivolts at the pin (ESP32 factory ADC calibration). */
static uint32_t pinMilliVolts(uint8_t pin) {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogReadMilliVolts(pin);
  return sum / 8;
}

/** Appends ",<value>" or "," when the value is missing. */
static void field(String &line, bool present, const String &value) {
  line += ',';
  if (present) line += value;
}

static void startLoRa() {
  SPI.begin(FF_PIN_LORA_SCK, FF_PIN_LORA_MISO, FF_PIN_LORA_MOSI, FF_PIN_LORA_NSS);
  LoRa.setPins(FF_PIN_LORA_NSS, FF_PIN_LORA_RST, FF_PIN_LORA_DIO0);
  loraReady = LoRa.begin(FF_LORA_FREQ_HZ);
  if (!loraReady) {
    Serial.println("# LoRa module not found: check wiring (NSS/RST/DIO0) and the WROOM/WROVER switch in config.h");
    return;
  }
  LoRa.setSpreadingFactor(FF_LORA_SF);
  LoRa.setSignalBandwidth(FF_LORA_BW_HZ);
  LoRa.setSyncWord(FF_LORA_SYNC_WORD);
  LoRa.setTxPower(FF_LORA_TX_POWER_DBM);
  LoRa.enableCrc();
  Serial.printf("# LoRa ready at %.1f MHz, SF%d\n", FF_LORA_FREQ_HZ / 1e6, FF_LORA_SF);
}

static unsigned long currentInterval() {
  if (FF_STAGE_MODE) return FF_INTERVAL_STAGE_MS;
  return risingLeft > 0 ? FF_INTERVAL_RISING_MS : FF_INTERVAL_NORMAL_MS;
}

/** Feeds the rising rule with this reading's approximate distance (343 m/s or temperature-corrected). */
static void updateRising(unsigned long echoUs, bool haveTemp, float tempC) {
  if (risingLeft > 0) risingLeft--;
  if (echoUs == 0) return;
  float c = haveTemp ? 331.3f + 0.606f * tempC : 343.0f;
  float cm = c * echoUs / 20000.0f;
  if (recentCount < FF_RISING_WINDOW) {
    recentCm[recentCount++] = cm;
  } else {
    for (int i = 1; i < FF_RISING_WINDOW; i++) recentCm[i - 1] = recentCm[i];
    recentCm[FF_RISING_WINDOW - 1] = cm;
  }
  // Water rising = the sensor-to-water distance getting shorter.
  if (recentCount == FF_RISING_WINDOW && recentCm[0] - recentCm[FF_RISING_WINDOW - 1] >= FF_RISING_DROP_CM) {
    if (risingLeft == 0) Serial.println("# water rising: switching to the rising interval");
    risingLeft = FF_RISING_HOLD;
  }
}

// ---- Arduino entry points ------------------------------------------------------------------
void setup() {
  Serial.begin(FF_SERIAL_BAUD);
  delay(200);
  WiFi.mode(WIFI_OFF);  // the node only uses LoRa

  Preferences prefs;
  prefs.begin("floodfront", false);
  bootCount = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", bootCount);
  prefs.end();
  Serial.printf("# FloodFront node %s fw %s, boot %lu\n", FF_NODE_ID, FW_VERSION, (unsigned long)bootCount);

  pinMode(FF_PIN_US_TRIG, OUTPUT);
  digitalWrite(FF_PIN_US_TRIG, LOW);
  pinMode(FF_PIN_US_ECHO, INPUT);
#if FF_HAS_DS18B20
  ds18b20.begin();
  ds18b20.setResolution(11);  // 0.125 °C, 375 ms per reading
#endif
#if FF_HAS_RAIN
  pinMode(FF_PIN_RAIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(FF_PIN_RAIN), onRainTip, FALLING);
#endif
#if FF_HAS_FLOAT
  pinMode(FF_PIN_FLOAT, INPUT_PULLUP);
#endif

  startLoRa();
}

void loop() {
  static unsigned long lastSend = 0;
  static bool first = true;
  static unsigned long lastRetry = 0;

  if (!loraReady) {
    if (millis() - lastRetry > 5000) {
      lastRetry = millis();
      startLoRa();
    }
    return;
  }
  if (!first && millis() - lastSend < currentInterval()) {
    delay(5);
    return;
  }
  first = false;
  lastSend = millis();

  // Temperature first: the DS18B20 conversion takes 375 ms.
  bool haveTemp = false;
  float tempC = 0;
#if FF_HAS_DS18B20
  ds18b20.requestTemperatures();
  tempC = ds18b20.getTempCByIndex(0);
  // -127 = disconnected; 85.0 = the power-on value before any conversion. Neither is a reading.
  haveTemp = tempC > -55.0f && tempC < 85.0f;
#endif

  unsigned long echoUs = measureEchoUs();
  updateRising(echoUs, haveTemp, tempC);

  String line = "v1,";
  line += FF_NODE_ID;
  line += ',';
  line += String((unsigned long)bootCount);
  line += ',';
  line += String((unsigned long)seq);
  field(line, echoUs > 0, String(echoUs));
  field(line, haveTemp, String(tempC, 2));
#if FF_HAS_RAIN
  field(line, true, String((unsigned long)rainTips));
#else
  field(line, false, "");
#endif
#if FF_HAS_FLOAT
  field(line, true, digitalRead(FF_PIN_FLOAT) == FF_FLOAT_WET_LEVEL ? "1" : "0");
#else
  field(line, false, "");
#endif
#if FF_HAS_BATTERY
  field(line, true, String((unsigned long)(pinMilliVolts(FF_PIN_BATTERY) * FF_BATTERY_DIVIDER + 0.5f)));
#else
  field(line, false, "");
#endif
#if FF_HAS_PH
  field(line, true, String((unsigned long)pinMilliVolts(FF_PIN_PH)));
#else
  field(line, false, "");
#endif
#if FF_HAS_TURBIDITY
  field(line, true, String((unsigned long)pinMilliVolts(FF_PIN_TURBIDITY)));
#else
  field(line, false, "");
#endif

  LoRa.beginPacket();
  LoRa.print(line);
  bool sent = LoRa.endPacket() == 1;
  Serial.printf("%s %s\n", sent ? "sent" : "# send failed:", line.c_str());
  seq++;
}
