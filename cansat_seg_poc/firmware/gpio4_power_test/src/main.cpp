/*
 * Prueba aislada: GPIO4 -> BC547 -> gate de IRF9540N -> 5 V de la Raspberry.
 *
 * SEGURIDAD:
 *  - La Raspberry Pi debe estar DESCONECTADA.
 *  - No se inicializa WiFi, BLE, LoRa ni ningún otro periférico.
 *  - GPIO4 arranca en LOW antes de abrir el monitor serial.
 *  - La medición que vale es la tensión en Drain, no sólo el LED/serial.
 *
 * El IRF9540N es un P-MOSFET cuyo VGS de -5 V puede no llevarlo a la región
 * óhmica en todas las unidades. Si Drain no llega cerca de 5 V en HIGH,
 * revisar el MOSFET/alternativa logic-level antes de conectar la Pi.
 */
#include <Arduino.h>

namespace {
constexpr uint8_t POWER_GPIO = 4;
constexpr uint32_t STEP_MS = 5000;

bool outputHigh = false;
uint32_t testStartMs = 0;
uint32_t lastChangeMs = 0;

void printState(bool high) {
  const uint32_t elapsedMs = millis() - testStartMs;
  Serial.print("[GPIO4 TEST] t=");
  Serial.print(elapsedMs / 1000.0f, 1);
  Serial.print(" s | GPIO4=");
  Serial.print(high ? "HIGH" : "LOW");
  Serial.print(" | Drain esperado ~");
  Serial.println(high ? "5 V" : "0 V");
}
}  // namespace

void setup() {
  // Primero dejamos el control inactivo, antes de Serial.
  pinMode(POWER_GPIO, OUTPUT);
  digitalWrite(POWER_GPIO, LOW);

  Serial.begin(115200);
  delay(100);  // sólo para que el monitor alcance a enganchar el primer mensaje

  Serial.println();
  Serial.println("=== PRUEBA GPIO4 / IRF9540N ===");
  Serial.println("Raspberry Pi DESCONECTADA.");
  Serial.println("Ciclo: LOW 5 s -> HIGH 5 s -> LOW 5 s -> HIGH 5 s ...");
  Serial.println("Medir Drain a GND: LOW ~0 V; HIGH ~5 V.");
  Serial.println("Medir GPIO4 a GND: LOW ~0 V; HIGH ~3,3 V.");
  Serial.println("Medir Source a GND: ~5 V en ambos estados.");
  Serial.println("Si HIGH no llega a ~5 V en Drain, NO conectar la Pi.");
  Serial.println("================================");

  testStartMs = millis();
  lastChangeMs = testStartMs;
  outputHigh = false;
  digitalWrite(POWER_GPIO, LOW);
  printState(false);
}

void loop() {
  const uint32_t now = millis();
  if (now - lastChangeMs < STEP_MS) return;

  lastChangeMs = now;
  outputHigh = !outputHigh;
  digitalWrite(POWER_GPIO, outputHigh ? HIGH : LOW);

  Serial.print("# CAMBIO -> ");
  printState(outputHigh);
}
