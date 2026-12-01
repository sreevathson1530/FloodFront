// FloodFront sensor node: the FloodFront node kit.
//   ESP32 DevKit V1, JSN-SR04T ultrasonic, DS18B20 temperature, SEN0189 turbidity, PH-4502C pH,
//   LoRa SX1278 (Ra-02, 433 MHz), SSD1306 OLED, green/amber/red LEDs, buzzer (BC547), MG995 barrier.
//
// Every interval it measures and sends one §6.1 CSV line on LoRa:
//   v1,<node_id>,<boot_count>,<seq>,<echo_us>,<temp_c>,<rain_tips>,<float>,<batt_mv>,<ph_mv>,<turb_mv>
// An empty field means "no value" and becomes null on the server, never 0.
//
// The node sends raw measurements only. Depth, rise rate and alerts are worked out on the
// server from the node's calibration (mount height etc.), so nothing here needs re-flashing
// when the node is moved or recalibrated.
//
// It also warns people at the site on its own: LEDs, buzzer, barrier arm and the OLED follow the
// water depth worked out from FF_MOUNT_HEIGHT_CM, so the site still warns if the link is down.
//
// Libraries (Arduino IDE -> Library Manager): "LoRa" by Sandeep Mistry, "OneWire" by
// Paul Stoffregen, "DallasTemperature" by Miles Burton, "Adafruit SSD1306" and "Adafruit GFX".
// The servo uses the ESP32's own PWM (no servo library). Board: "ESP32 Dev Module", core 3.x or 4.x.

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

#if FF_HAS_OLED
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
static bool oledReady = false;
#endif

static const char *FW_VERSION = "0.2.0";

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

// ---- Local warning: LEDs, buzzer, barrier, OLED ---------------------------------------------
// 0 = safe (green), 1 = take care (amber), 2 = unsafe (red, buzzer, barrier down). -1 = no reading yet.
static int warnLevel = -1;
static float lastDepthCm = NAN;

/** Water depth in cm from an echo, or NAN without one. Never below 0 (a dry road). */
static float depthFromEcho(unsigned long echoUs, bool haveTemp, float tempC) {
  if (echoUs == 0) return NAN;
  float c = haveTemp ? 331.3f + 0.606f * tempC : 343.0f;  // speed of sound, m/s
  float distanceCm = c * echoUs / 20000.0f;
  float depth = FF_MOUNT_HEIGHT_CM - distanceCm;
  return depth > 0 ? depth : 0.0f;
}

/** Steps up at once, steps down only after the water falls FF_WARN_HYSTERESIS_CM below the level. */
static int nextLevel(int level, float depth) {
  if (isnan(depth)) return level;  // no echo: keep what the site shows now
  int up = depth >= FF_WARN_RED_CM ? 2 : depth >= FF_WARN_AMBER_CM ? 1 : 0;
  if (up >= level) return up;
  if (level == 2 && depth < FF_WARN_RED_CM - FF_WARN_HYSTERESIS_CM) level = 1;
  if (level == 1 && depth < FF_WARN_AMBER_CM - FF_WARN_HYSTERESIS_CM) level = 0;
  return level;
}

#if FF_HAS_BARRIER
static void barrierTo(int deg) {
  // 50 Hz, 16-bit: 0° = 0.5 ms pulse, 180° = 2.5 ms pulse.
  uint32_t pulseUs = 500 + (uint32_t)deg * 2000 / 180;
  ledcWrite(FF_PIN_SERVO, pulseUs * 65535UL / 20000UL);
}
#endif

static void showLevel() {
#if FF_HAS_LEDS
  digitalWrite(FF_PIN_LED_GREEN, warnLevel == 0 ? HIGH : LOW);
  digitalWrite(FF_PIN_LED_AMBER, warnLevel == 1 || warnLevel < 0 ? HIGH : LOW);
  digitalWrite(FF_PIN_LED_RED, warnLevel == 2 ? HIGH : LOW);
#endif
#if FF_HAS_BARRIER
  barrierTo(warnLevel == 2 ? FF_SERVO_CLOSED_DEG : FF_SERVO_OPEN_DEG);
#endif
}

/** Beeps while the level is red; called every loop so the pattern keeps time. */
static void runBuzzer() {
#if FF_HAS_BUZZER
  if (warnLevel != 2) {
    digitalWrite(FF_PIN_BUZZER, LOW);
    return;
  }
  unsigned long phase = millis() % (FF_BUZZER_ON_MS + FF_BUZZER_OFF_MS);
  digitalWrite(FF_PIN_BUZZER, phase < FF_BUZZER_ON_MS ? HIGH : LOW);
#endif
}

static void showOled(bool haveTemp, float tempC, bool sent) {
#if FF_HAS_OLED
  if (!oledReady) return;
  static const char *words[] = {"SAFE", "TAKE CARE", "DANGER"};
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(1);
  oled.setCursor(0, 0);
  oled.printf("%s  #%lu", FF_NODE_ID, (unsigned long)seq);
  oled.setTextSize(2);
  oled.setCursor(0, 14);
  if (isnan(lastDepthCm)) oled.print("-- cm");
  else oled.printf("%.1f cm", lastDepthCm);
  oled.setCursor(0, 34);
  oled.print(warnLevel < 0 ? "NO ECHO" : words[warnLevel]);
  oled.setTextSize(1);
  oled.setCursor(0, 56);
  if (haveTemp) oled.printf("%.1fC  ", tempC);
  oled.print(!loraReady ? "LoRa: none" : sent ? "LoRa: sent" : "LoRa: fail");
  oled.display();
#endif
}

static void startOutputs() {
#if FF_HAS_LEDS
  pinMode(FF_PIN_LED_GREEN, OUTPUT);
  pinMode(FF_PIN_LED_AMBER, OUTPUT);
  pinMode(FF_PIN_LED_RED, OUTPUT);
#endif
#if FF_HAS_BUZZER
  pinMode(FF_PIN_BUZZER, OUTPUT);
  digitalWrite(FF_PIN_BUZZER, LOW);
#endif
#if FF_HAS_BARRIER
  ledcAttach(FF_PIN_SERVO, 50, 16);
#endif
#if FF_HAS_OLED
  Wire.begin(FF_PIN_OLED_SDA, FF_PIN_OLED_SCL);
  oledReady = oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (!oledReady) Serial.println("# OLED not found at 0x3C: check SDA/SCL");
#endif
  showLevel();  // amber until the first reading, barrier up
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

  startOutputs();
  startLoRa();
}

void loop() {
  static unsigned long lastSend = 0;
  static bool first = true;
  static unsigned long lastRetry = 0;

  runBuzzer();
  // Without LoRa the node keeps measuring and warning locally; it retries the radio every 5 s.
  if (!loraReady && millis() - lastRetry > 5000) {
    lastRetry = millis();
    startLoRa();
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
  lastDepthCm = depthFromEcho(echoUs, haveTemp, tempC);
  int level = nextLevel(warnLevel, lastDepthCm);
  if (level != warnLevel) {
    Serial.printf("# local warning: %d -> %d\n", warnLevel, level);
    warnLevel = level;
    showLevel();
  }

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

  bool sent = false;
  if (loraReady) {
    LoRa.beginPacket();
    LoRa.print(line);
    sent = LoRa.endPacket() == 1;
  }
  Serial.printf("%s %s\n", sent ? "sent" : "# not sent:", line.c_str());
  showOled(haveTemp, tempC, sent);
  seq++;
}
