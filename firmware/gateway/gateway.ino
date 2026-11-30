// FloodFront gateway (ESP32 + LoRa SX127x).
//
// Receives the nodes' §6.1 CSV lines on LoRa, adds RSSI/SNR, and turns each into one §6.2 JSON
// object. Stage (FF_OUTPUT_SERIAL): prints it as one line on USB serial for tools/serial_bridge.py.
// Real (FF_OUTPUT_WIFI): POSTs it to /api/v1/ingest/sensor with X-Gateway-Key, and sends a heartbeat.
//
// Lines that are not packets start with "#": the bridge echoes them as logs and never posts them.
// A malformed LoRa line is reported with the reason and dropped: the gateway never guesses a value.
//
// Libraries: "LoRa" by Sandeep Mistry. Board: "ESP32 Dev Module".

#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>
#include <time.h>
#include "config.h"

#if FF_OUTPUT == FF_OUTPUT_WIFI
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Wi-Fi mode needs secrets.h: copy secrets.example.h to secrets.h and fill it in."
#endif
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#endif

// Sent as "fw": the gateway's firmware version (the CSV carries no node version; QUESTIONS.md Q25).
static const char *FW_VERSION = "0.1.0";
static const int CSV_FIELDS = 11;

static bool loraReady = false;

// ---- Field checks ---------------------------------------------------------------------------
static bool isUnsignedInt(const String &s) {
  if (s.length() == 0 || s.length() > 10) return false;
  for (size_t i = 0; i < s.length(); i++)
    if (!isDigit(s[i])) return false;
  return true;
}

/** Optional sign, digits, optional fraction: "27.6", "-3", "0.125". */
static bool isDecimal(const String &s) {
  if (s.length() == 0 || s.length() > 12) return false;
  size_t i = (s[0] == '-') ? 1 : 0;
  bool digits = false, dot = false;
  for (; i < s.length(); i++) {
    if (isDigit(s[i])) digits = true;
    else if (s[i] == '.' && !dot) dot = true;
    else return false;
  }
  return digits;
}

static bool isNodeId(const String &s) {
  if (s.length() == 0 || s.length() > 32) return false;
  for (size_t i = 0; i < s.length(); i++)
    if (!(isAlphaNumeric(s[i]) || s[i] == '-' || s[i] == '_')) return false;
  return true;
}

/** Printable copy of untrusted radio bytes for the log. */
static String printable(const String &s) {
  String out;
  for (size_t i = 0; i < s.length() && i < 120; i++) out += (s[i] >= 32 && s[i] < 127) ? s[i] : '?';
  return out;
}

// JSON values: re-printed from the parsed number, so the output is always valid JSON
// (no leading zeros, no stray characters), or null when the field was empty.
static String jsonUInt(const String &s) { return s.length() ? String(strtoul(s.c_str(), nullptr, 10)) : "null"; }
static String jsonDec(const String &s, int digits) { return s.length() ? String(strtod(s.c_str(), nullptr), digits) : "null"; }

static String nowIsoOrNull() {
  time_t now = time(nullptr);
  if (now < 1700000000) return "null";  // clock not set by NTP: let the server use its own time
  struct tm utc;
  gmtime_r(&now, &utc);
  char buf[32];
  strftime(buf, sizeof buf, "\"%Y-%m-%dT%H:%M:%SZ\"", &utc);
  return buf;
}

/**
 * Converts one §6.1 CSV line into the §6.2 JSON object.
 * Returns false and sets `why` when the line breaks the contract.
 */
static bool csvToJson(const String &line, int rssi, float snr, String &json, String &why) {
  String f[CSV_FIELDS];
  int n = 0, start = 0;
  for (int i = 0; i <= (int)line.length(); i++) {
    if (i == (int)line.length() || line[i] == ',') {
      if (n >= CSV_FIELDS) { why = "more than 11 fields"; return false; }
      f[n++] = line.substring(start, i);
      start = i + 1;
    }
  }
  if (n != CSV_FIELDS) { why = String("expected 11 fields, got ") + n; return false; }
  if (f[0] != "v1") { why = "not a FloodFront v1 packet"; return false; }
  if (!isNodeId(f[1])) { why = "node_id must be 1-32 letters, digits, - or _"; return false; }
  if (!isUnsignedInt(f[2])) { why = "boot_count must be a whole number"; return false; }
  if (!isUnsignedInt(f[3])) { why = "seq must be a whole number"; return false; }
  if (f[4].length() && !isUnsignedInt(f[4])) { why = "echo_us must be a whole number or empty"; return false; }
  if (f[5].length() && !isDecimal(f[5])) { why = "temp_c must be a number or empty"; return false; }
  if (f[6].length() && !isUnsignedInt(f[6])) { why = "rain_tips must be a whole number or empty"; return false; }
  if (f[7].length() && f[7] != "0" && f[7] != "1") { why = "float must be 0, 1 or empty"; return false; }
  for (int i = 8; i <= 10; i++)
    if (f[i].length() && !isDecimal(f[i])) { why = String("field ") + (i + 1) + " must be millivolts or empty"; return false; }

  // An echo time of 0 means "no echo", which the contract sends as null.
  String echo = (f[4].length() && strtoul(f[4].c_str(), nullptr, 10) > 0) ? jsonUInt(f[4]) : "null";

  json = "{\"schema\":\"floodfront.sensor.v1\"";
  json += ",\"node_id\":\"" + f[1] + "\"";
  json += ",\"boot_count\":" + jsonUInt(f[2]);
  json += ",\"seq\":" + jsonUInt(f[3]);
  json += ",\"fw\":\"" + String(FW_VERSION) + "\"";
  json += ",\"readings\":{";
  json += "\"us_echo_us\":" + echo;
  json += ",\"us_distance_cm\":null";
  json += ",\"temp_c\":" + jsonDec(f[5], 2);
  json += ",\"rain_tips_total\":" + jsonUInt(f[6]);
  json += ",\"float_wet\":" + String(f[7].length() ? (f[7] == "1" ? "true" : "false") : "null");
  json += ",\"battery_mv\":" + (f[8].length() ? String((unsigned long)(strtod(f[8].c_str(), nullptr) + 0.5)) : String("null"));
  json += ",\"ph_pin_mv\":" + jsonDec(f[9], 1);
  json += ",\"turbidity_pin_mv\":" + jsonDec(f[10], 1);
  json += "},\"link\":{\"rssi_dbm\":" + String(rssi);
  json += ",\"snr_db\":" + String(snr, 1);
  json += ",\"gateway_id\":\"" FF_GATEWAY_ID "\"}";
  json += ",\"gateway_received_at\":" + nowIsoOrNull();
  json += "}";
  return true;
}

// ---- Wi-Fi output ---------------------------------------------------------------------------
#if FF_OUTPUT == FF_OUTPUT_WIFI
static String queue[FF_QUEUE_SIZE];
static int qHead = 0, qLen = 0;

static void enqueue(const String &json) {
  if (qLen == FF_QUEUE_SIZE) {
    Serial.println("# queue full: dropping the oldest packet");
    qHead = (qHead + 1) % FF_QUEUE_SIZE;
    qLen--;
  }
  queue[(qHead + qLen) % FF_QUEUE_SIZE] = json;
  qLen++;
}

/** POSTs one body. Returns the HTTP status, or a negative number when the backend was not reached. */
static int post(const char *path, const String &body, String &response) {
  if (WiFi.status() != WL_CONNECTED) return -1;
  String url = String(FF_BACKEND_URL) + path;
  HTTPClient http;
  http.setTimeout(FF_HTTP_TIMEOUT_MS);
#ifdef FF_ROOT_CA
  WiFiClientSecure tls;
  tls.setCACert(FF_ROOT_CA);
  bool ok = url.startsWith("https://") ? http.begin(tls, url) : http.begin(url);
#else
  if (url.startsWith("https://")) {
    Serial.println("# https backend needs FF_ROOT_CA in secrets.h");
    return -2;
  }
  bool ok = http.begin(url);
#endif
  if (!ok) return -3;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Gateway-Key", FF_GATEWAY_KEY);
  int status = http.POST(body);
  response = status > 0 ? http.getString() : http.errorToString(status);
  http.end();
  return status;
}

/** Sends queued packets in order. 4xx = the packet is wrong: log the reason and drop it. */
static void flushQueue() {
  while (qLen > 0) {
    String response;
    int status = post("/api/v1/ingest/sensor", queue[qHead], response);
    if (status < 0 || status >= 500) {
      Serial.printf("# backend not reachable (%d): %d packet(s) waiting\n", status, qLen);
      return;  // keep it and try again later
    }
    if (status >= 400) Serial.printf("# backend rejected a packet (%d): %s\n", status, printable(response).c_str());
    queue[qHead] = String();
    qHead = (qHead + 1) % FF_QUEUE_SIZE;
    qLen--;
  }
}

static void sendHeartbeat() {
  String body = String("{\"schema\":\"floodfront.heartbeat.v1\",\"gateway_id\":\"") + FF_GATEWAY_ID +
                "\",\"sender\":\"gateway\",\"version\":\"" + FW_VERSION + "\"}";
  String response;
  int status = post("/api/v1/ingest/heartbeat", body, response);
  if (status != 200) Serial.printf("# heartbeat failed (%d): %s\n", status, printable(response).c_str());
}

static void startWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(FF_WIFI_SSID, FF_WIFI_PASSWORD);
  configTime(0, 0, FF_NTP_SERVER_1, FF_NTP_SERVER_2);
  Serial.printf("# joining Wi-Fi \"%s\"\n", FF_WIFI_SSID);
}
#endif

// ---- LoRa -------------------------------------------------------------------------------------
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
  LoRa.enableCrc();
  Serial.printf("# LoRa listening at %.1f MHz, SF%d\n", FF_LORA_FREQ_HZ / 1e6, FF_LORA_SF);
}

void setup() {
  Serial.begin(FF_SERIAL_BAUD);
  delay(200);
  Serial.printf("# FloodFront gateway %s fw %s\n", FF_GATEWAY_ID, FW_VERSION);
#if FF_OUTPUT == FF_OUTPUT_WIFI
  startWiFi();
#endif
  startLoRa();
}

void loop() {
  static unsigned long lastLoRaRetry = 0;
  if (!loraReady) {
    if (millis() - lastLoRaRetry > 5000) {
      lastLoRaRetry = millis();
      startLoRa();
    }
  } else if (LoRa.parsePacket() > 0) {
    String line;
    while (LoRa.available() && line.length() < 255) line += (char)LoRa.read();
    while (LoRa.available()) LoRa.read();
    line.trim();
    int rssi = LoRa.packetRssi();
    float snr = LoRa.packetSnr();

    String json, why;
    if (!csvToJson(line, rssi, snr, json, why)) {
      Serial.printf("# dropped LoRa packet (%s): %s\n", why.c_str(), printable(line).c_str());
    } else {
#if FF_OUTPUT == FF_OUTPUT_WIFI
      enqueue(json);
      flushQueue();
#else
      Serial.println(json);  // exactly one JSON object per line for serial_bridge.py
#endif
    }
  }

#if FF_OUTPUT == FF_OUTPUT_WIFI
  static unsigned long lastHeartbeat = 0, lastRetry = 0;
  if (millis() - lastHeartbeat >= FF_HEARTBEAT_EVERY_MS) {
    lastHeartbeat = millis();
    sendHeartbeat();
  }
  if (qLen > 0 && millis() - lastRetry >= FF_RETRY_EVERY_MS) {
    lastRetry = millis();
    flushQueue();
  }
#endif
}
