#include <Arduino.h>
static constexpr int BRIDGE_RX = 4;
static constexpr int BRIDGE_TX = 5;
void setup() {
  Serial.begin(115200);
  Serial1.begin(115200, SERIAL_8N1, BRIDGE_RX, BRIDGE_TX);
  delay(100);
  Serial.println();
  Serial.println("# BRIDGE TEST");
}
void loop() {
  while (Serial.available()) {
    int c = Serial.read();
    Serial.write(c);       // eco local para probar COM4
    Serial1.write(static_cast<uint8_t>(c));
  }
  while (Serial1.available()) {
    Serial.write(static_cast<uint8_t>(Serial1.read()));
  }
  static uint32_t last = 0;
  if (millis() - last > 2000) {
    Serial.write('.');
    last = millis();
  }
  delay(1);
}
