#include <WiFi.h>
#include <MQTT.h>
#include <math.h>

// -------- Update Wi-Fi credentials for your lab --------
const char* WIFI_SSID    = "Maha";
const char* WIFI_PASS    = "BadaMeme";
const char* MQTT_BROKER  = "192.168.1.5"; // Laptop Wi-Fi IPv4 running Mosquitto
const int   MQTT_PORT    = 1883;
const char* STUDENT_ID   = "23P0297";      // Smaller ID (A = 7, N = 12, T = 28)
const int   LED_PIN      = 2;            // Built-in LED on most ESP32 boards
// -------------------------------------------------------

WiFiClient net;
MQTTClient mqtt(256);

String topicReading;
String topicCmd;
String topicReply;

int           keepaliveSec = 60;
int           publishQos   = 1;      // 0 or 1 for outgoing reading publishes
unsigned long rateMs       = 1000;   // Default 1000 ms; RATE 200 -> 200 ms
unsigned long lastPub      = 0;
uint32_t      seqNum       = 0;
String        serialBuf    = "";

void onMqttMessage(String &topic, String &payload) {
  payload.trim();
  if (topic == topicCmd) {
    if (payload.equalsIgnoreCase("LED ON")) {
      digitalWrite(LED_PIN, HIGH);
      mqtt.publish(topicReply, "led on", false, 1);
      Serial.println("[CMD] LED ON -> replied 'led on' (QoS 1)");
    } else if (payload.equalsIgnoreCase("LED OFF")) {
      digitalWrite(LED_PIN, LOW);
      mqtt.publish(topicReply, "led off", false, 1);
      Serial.println("[CMD] LED OFF -> replied 'led off' (QoS 1)");
    }
  }
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connecting WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(300);
    Serial.print(".");
  }
  Serial.printf("\nWiFi OK: %s\n", WiFi.localIP().toString().c_str());
}

void connectMqtt() {
  mqtt.begin(MQTT_BROKER, MQTT_PORT, net);
  mqtt.setKeepAlive(keepaliveSec);
  mqtt.onMessage(onMqttMessage);

  String clientId = String("esp32-") + STUDENT_ID;
  while (!mqtt.connected()) {
    Serial.printf("Connecting MQTT (keepalive=%d, cleanSession=false)...\n", keepaliveSec);
    if (mqtt.connect(clientId.c_str(), false)) {
      mqtt.subscribe(topicCmd, 1);
      Serial.printf("MQTT OK, subscribed to %s (QoS 1)\n", topicCmd.c_str());
    } else {
      Serial.printf("MQTT fail err=%d lastError=%d, retry in 2s\n", mqtt.returnCode(), mqtt.lastError());
      delay(2000);
    }
  }
}

void handleSerialCommand(String line) {
  line.trim();
  line.toUpperCase();
  if (line.length() == 0) return;

  if (line.startsWith("KEEPALIVE ")) {
    keepaliveSec = line.substring(10).toInt();
    mqtt.setKeepAlive(keepaliveSec);
    Serial.printf("[CFG] KEEPALIVE=%d (reconnecting)\n", keepaliveSec);
    mqtt.disconnect();
  } else if (line == "QOS 0") {
    publishQos = 0;
    Serial.println("[CFG] QOS=0");
  } else if (line == "QOS 1") {
    publishQos = 1;
    Serial.println("[CFG] QOS=1");
  } else if (line.startsWith("HANG ")) {
    int sec = line.substring(5).toInt();
    Serial.printf("[TEST] HANG %d s...\n", sec);
    delay((unsigned long)sec * 1000UL);
    Serial.println("[TEST] HANG done");
  } else if (line.startsWith("RATE ")) {
    int ms = line.substring(5).toInt();
    if (ms >= 50) {
      rateMs = (unsigned long)ms;
      Serial.printf("[CFG] RATE=%lu ms\n", rateMs);
    }
  } else {
    Serial.printf("[WARN] Unknown cmd: %s\n", line.c_str());
  }
}

void pollSerial() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (serialBuf.length() > 0) {
        handleSerialCommand(serialBuf);
        serialBuf = "";
      }
    } else {
      serialBuf += c;
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  topicReading = String("mct431/") + STUDENT_ID + "/reading";
  topicCmd     = String("mct431/") + STUDENT_ID + "/cmd";
  topicReply   = String("mct431/") + STUDENT_ID + "/reply";

  connectWifi();
  connectMqtt();
}

void loop() {
  pollSerial();
  connectWifi();
  if (!mqtt.connected()) {
    connectMqtt();
  }
  mqtt.loop();

  unsigned long now = millis();
  if (now - lastPub >= rateMs) {
    lastPub = now;
    seqNum++;

    float value = 27.5f + 2.5f * sinf(seqNum * 0.2f);
    char payload[128];
    snprintf(
      payload, sizeof(payload),
      "{\"time\":\"%lu\",\"seq\":%lu,\"value\":%.2f}",
      now / 1000UL, (unsigned long)seqNum, value
    );

    bool ok = mqtt.publish(topicReading, payload, false, publishQos);
    Serial.printf("[PUB qos=%d ok=%d] %s\n", publishQos, ok ? 1 : 0, payload);
  }
}