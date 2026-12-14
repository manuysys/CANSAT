/*
 * Heltec WiFi LoRa 32 V3 / ESP8266 — emisor UART del contrato LB135 v2.
 *
 * Emite por USB-serie (115200 8N1) una línea por segundo con el mismo
 * formato que parsea uart_listener.py y emite mission_pipeline.py:
 *   $LB135,2,<pkt>,<t_s>,<alt_m>,<p_hPa>,<temp_C>,<veg>,<bui>,<wat>,<bare>,
 *   <oth>,<dom>,<usi>,<gvi>,<vcode>,<personas>,<vehiculos>,<alert>,
 *   <danado_pct>,<lat>,<lon>,<hum_pct>,<gx>,<gy>,<gz>,<roll>,<pitch>,<yaw>*HH
 * (checksum XOR estilo NMEA; ver cansat/protocol.py::format_packet).
 *
 * SENSORES (2026-09-26):
 *  · BME280 por I2C (Heltec V3: SDA=GPIO41, SCL=GPIO42; NodeMCU: D2/D1):
 *    si responde, p_hPa/temp_C/hum_pct son REALES y la altitud sale de la
 *    presión (atmósfera estándar). Si no, cae al perfil SIMULADO declarado.
 *  · MPU6050 en el mismo bus: se chequea (scan + acelerómetro) y se imprime
 *    por serial, pero NO viaja en el contrato v2 (el IMU es dominio del
 *    firmware de vuelo del equipo; ver decisiones `mpu-fuera-contrato`).
 *  · GPS (2026-10-05): soporta el ATGM336H real por UART2 (RX=GPIO6,
 *    TX=GPIO5 @9600, NMEA RMC). Con fix fresco (<5 s) el contrato lleva
 *    lat/lon REALES; sin fix cae al perfil simulado DECLARADO (como antes).
 *
 * ENERGÍA Y FASES (2026-11-11): el pin Ve/Vext (GPIO36, activo BAJO) queda
 * apagado al arrancar. "PREPARAR" enciende sólo el switch de 5 V de la Pi para
 * bootearla y abrir la cámara; GPS/BME/MPU cuelgan de Ve y se encienden e
 * inicializan recién con "ARMAR". "MODO TEST" enciende todo para banco.
 * El MPU6050 se muestrea en un bucle rápido para detectar el despegue; en
 * LANZAMIENTO el apogeo sale del BME280 (subida >=10 m y caída >=2 m) con el
 * MPU como respaldo, y el aterrizaje del MPU6050 (|a|≈1g durante 15 s en
 * descenso). Todo va por líneas debug "# EVENTO/# FASE/# MODO/# POWER",
 * fuera del contrato.
 *
 * ENLACE LoRa (2026-10-05): el radio del CanSat. `LORA_MODO`:
 *   0 = solo UART por cable (default; ESP8266 sin radio),
 *   1 = TX de VUELO: emite la misma línea LB135 por LoRa a 1 Hz (además del
 *       UART para la Pi),
 *   2 = RX de ESTACIÓN: recibe por LoRa y la re-emite por USB al PC (el
 *       listener y la estación leen el mismo protocolo, sin cambios).
 * Pines SX1262 de la Heltec V3: NSS=8, SCK=9, MOSI=10, MISO=11, RST=12,
 * BUSY=13, DIO1=14. Frecuencia 915 MHz (AU915), SF9, BW125, sync 0x12.
 *
 * Flasheo (PlatformIO):
 *   vuelo : pio run -e heltec_wifi_lora_32_V3 -t upload
 *   estación: pio run -e heltec_lora_rx -t upload
 * Prueba en PC:  python uart_listener.py --port COMx --out outputs/uart_log.jsonl
 * Prueba en la Pi: python uart_listener.py --port /dev/serial0   (GPIO15)
 */
#include <Arduino.h>
#if defined(ARDUINO_ARCH_ESP32)
#include <esp_sleep.h>
#endif
#include <Wire.h>

#include <Adafruit_BME280.h>
#include <Adafruit_MPU6050.h>
#include <Adafruit_Sensor.h>

// ── Enlace LoRa: modo por env de PlatformIO (ver platformio.ini) ────────
#ifndef LORA_MODO
#define LORA_MODO 0
#endif
#ifndef LORA_FREC_MHZ
#define LORA_FREC_MHZ 915.0f
#endif
#ifndef LORA_POT_DBM
#define LORA_POT_DBM 14
#endif

// ── Energía conmutada (2026-11-11) ─────────────────────────────────────
// La Heltec queda siempre alimentada; el pin Ve/Vext del header J2 es una
// salida conmutada de 3.3 V / ~350 mA para la OLED y sensores externos. NO es
// un riel de 5 V: la Raspberry Pi debe alimentarse del step-up de 5 V.
// En la V3 ese control es GPIO36 y es activo BAJO (P-MOS). Todo es
// configurable por build flag para las distintas variantes de placa.
//
// PI_POWER_PIN sólo describe un switch de 5 V separado; nunca debe usarse VE_PIN
// como fuente de alimentación de la Pi ni un GPIO directamente como 5 V.
//
// MPU6050, BME280 y GPS cuelgan de Ve: se encienden y reinicializan recién
// con ARMAR (o MODO TEST para banco); PREPARAR no energiza Ve.
//
// La lógica autónoma aplica a LORA_MODO==1 (TX de vuelo). En banco
// (LORA_MODO==0) y estación RX (LORA_MODO==2) no se toca la energía.
#ifndef VE_PIN
#if defined(ARDUINO_ARCH_ESP32)
#define VE_PIN 36
#else
#define VE_PIN -1                 // en ESP8266 no existe este control
#endif
#endif
#ifndef VE_ACTIVO_BAJO
#define VE_ACTIVO_BAJO 1
#endif
#ifndef PI_POWER_PIN
// No es una fuente: la Pi va al 5 V del step-up. Si hay un switch de 5 V
// controlado por GPIO, definirlo acá; si no, el firmware no controla la Pi.
#define PI_POWER_PIN -1
#endif
#ifndef PI_POWER_AT_APOGEE
#define PI_POWER_AT_APOGEE 0      // 1 = encender Pi recién en apogeo
#endif
#ifndef PI_POWER_ACTIVO_ALTO
#define PI_POWER_ACTIVO_ALTO 1    // sólo aplica si PI_POWER_PIN != VE_PIN
#endif
// 0 = nunca apagar la Pi (default). Si es >0 y la Pi tiene pin propio, se
// corta su alimentación ese tiempo después del aterrizaje (asegurar que no
// esté escribiendo en la SD); si comparte Ve no se apaga.
#ifndef PI_OFF_AFTER_LANDING_MS
#define PI_OFF_AFTER_LANDING_MS 15000
#endif
#ifndef USB_DETECT_PIN
#define USB_DETECT_PIN 0          // 0 = sin detección de VBUS
#endif
#ifndef USB_DETECT_ACTIVO_ALTO
#define USB_DETECT_ACTIVO_ALTO 1
#endif
#ifndef APOGEE_MIN_CLIMB_M
#define APOGEE_MIN_CLIMB_M 10.0f  // subida mínima para creer que hubo apogeo
#endif
#ifndef APOGEE_DROP_M
#define APOGEE_DROP_M 2.0f        // caída desde el máximo que declara apogeo
#endif
// Dato de referencia del vector (CONAE): apogeo simulado a 7,72 s. No hay
// .ork para recalcularlo; se usa como valor real de trabajo. El apogeo normal
// sigue siendo BME (con MPU de respaldo), pero si ambos fallan, a los 12 s se
// fuerza el evento para que la cámara no se quede esperando para siempre.
#ifndef APOGEO_ESPERADO_S
#define APOGEO_ESPERADO_S 7.72f
#endif
#ifndef APOGEO_FALLBACK_S
#define APOGEO_FALLBACK_S 8.0f
#endif
// Apagado: sólo el comando ABORTAR corta la energía. No hay timeout
// automático en PREPARAR/ARMAR ni después del aterrizaje. MODO TEST tampoco
// tiene timeout. Los valores quedan definidos para poder habilitar el corte
// automático en el futuro con -DAUTO_OFF_PRELAUNCH=1.
#ifndef AUTO_OFF_PRELAUNCH
#define AUTO_OFF_PRELAUNCH 0
#endif
#ifndef AUTO_OFF_AFTER_LANDING
#define AUTO_OFF_AFTER_LANDING 0
#endif
#ifndef PRELAUNCH_ARM_TIMEOUT_MS
#define PRELAUNCH_ARM_TIMEOUT_MS 120000UL
#endif
#ifndef PRELAUNCH_POWER_TIMEOUT_MS
#define PRELAUNCH_POWER_TIMEOUT_MS 180000UL
#endif
// Precalentamiento de la Pi/cámara antes del lanzamiento. La Pi tarda
// aproximadamente un minuto en bootear y abrir la cámara; por eso este tiempo
// se cumple en el pad, nunca después del despegue. GPS/BME/MPU recién se
// energizan en ARMAR.
#ifndef PREHEAT_MS
// Medido en la Pi Zero W: basic.target ~88 s + warmup/cámara ~25 s. 120 s
// deja margen para bootear, abrir la cámara y tener el GPS intentando fix.
#define PREHEAT_MS 120000UL
#endif
// Umbrales de despegue del modo LANZAMIENTO. El cohete tiene un máximo de
// ~100 m/s² y sale de la guía a ~23,7 m/s; 20 m/s² sostenidos discriminan una
// sacudida de mano. El modo TEST sigue usando UMBRAL_MOV/GYRO_DESPEGUE_RAD_S.
#ifndef LAUNCH_ACCEL_MPS2
#define LAUNCH_ACCEL_MPS2 20.0f
#endif
#ifndef LAUNCH_GYRO_RAD_S
#define LAUNCH_GYRO_RAD_S 5.0f
#endif
// Modo DEMO DE MESA: en vez de exigir metros de BME, detecta el apogeo como el
// punto más quieto después de un ascenso por MPU. No usar en vuelo real.
#ifndef DEMO_MPU_APOGEE
#define DEMO_MPU_APOGEE 0
#endif
#ifndef DEMO_APOGEE_MIN_MS
#define DEMO_APOGEE_MIN_MS 1500    // no declarar apogeo antes de 1.5 s del despegue
#endif
#ifndef DEMO_APOGEE_QUIET_SAMPLES
#define DEMO_APOGEE_QUIET_SAMPLES 2  // 2 s quieto; antes tardaba demasiado
#endif
#ifndef DEMO_APOGEE_QUIET_MPS2
#define DEMO_APOGEE_QUIET_MPS2 1.0f  // |a-1g| para considerar "quieto"
#endif
#ifndef DEMO_APOGEE_QUIET_GYRO
#define DEMO_APOGEE_QUIET_GYRO 3.0f  // permite rotar en el apogeo
#endif
#ifndef DEMO_APOGEE_MIN_MOTION
#define DEMO_APOGEE_MIN_MOTION 1.5f  // exige que se haya movido antes
#endif
#ifndef DEMO_LANDING_QUIET_SAMPLES
#define DEMO_LANDING_QUIET_SAMPLES 10 // 10 s quieto en la mesa
#endif
#ifndef DEMO_LANDING_MIN_MS
#define DEMO_LANDING_MIN_MS 15000     // no declarar aterrizaje antes de 15 s
#endif
#ifndef DEMO_QUIETO_MPS2
#define DEMO_QUIETO_MPS2 1.0f         // umbral de quietud más tolerante en mesa
#endif
#ifndef LANDING_GYRO_MAX_RAD_S
#define LANDING_GYRO_MAX_RAD_S 0.7f   // si gira, no es aterrizaje
#endif
// En vuelo real, además del MPU quieto, la altitud del BME debe dejar de
// cambiar. Un descenso suave a 1g ya no se confunde con aterrizaje.
#ifndef LANDING_ALT_STABLE_MPS
#define LANDING_ALT_STABLE_MPS 1.0f
#endif
#ifndef LANDING_ALT_STABLE_SAMPLES
#define LANDING_ALT_STABLE_SAMPLES 3
#endif
#ifndef LANDING_CUT_VE
#define LANDING_CUT_VE 1              // al aterrizar, apagar Ve/sensores
#endif
#ifndef LANDING_DEEP_SLEEP_MS
#define LANDING_DEEP_SLEEP_MS 0       // >0: deep sleep de la Heltec tras aterrizar
#endif
#ifndef MISION_AUTONOMA
#define MISION_AUTONOMA (LORA_MODO == 1)
#endif
#if LORA_MODO == 2
// La estación RX no controla energía ni fases: se mantiene intacta aunque
// se fuerce MISION_AUTONOMA por build flag.
#undef MISION_AUTONOMA
#define MISION_AUTONOMA 0
#endif
#ifndef PRE_LOOP_MS
#define PRE_LOOP_MS 25            // cadencia del bucle rápido pre-despegue
#endif
#ifndef DESPEGUE_MS
#define DESPEGUE_MS 200           // movimiento sostenido para declarar despegue
#endif
#ifndef GYRO_DESPEGUE_RAD_S
#define GYRO_DESPEGUE_RAD_S 1.2f  // sacudida/rotación fuerte
#endif
#ifndef TELEMETRIA_PRE_DEFAULT
#define TELEMETRIA_PRE_DEFAULT 0  // 1 = demo/banco: manda LB135 antes de despegar
#endif
#ifndef AUTO_START
#define AUTO_START 0               // 1 = enciende Pi y emite; sensores al ARMAR
#endif

// Capacidades efectivas (evitan repetir condiciones largas en #if).
#if MISION_AUTONOMA && defined(ARDUINO_ARCH_ESP32) && VE_PIN >= 0
#define TIENE_VE 1
#else
#define TIENE_VE 0
#endif
#if MISION_AUTONOMA && defined(ARDUINO_ARCH_ESP32) && \
    PI_POWER_PIN >= 0 && PI_POWER_PIN != VE_PIN
#define TIENE_PI_PIN 1
#else
#define TIENE_PI_PIN 0
#endif
#if MISION_AUTONOMA && USB_DETECT_PIN > 0
#define TIENE_USB_DETECT 1
#else
#define TIENE_USB_DETECT 0
#endif
// La Pi comparte el pin Ve: cortar Ve al aterrizar también apaga la Pi en
// plena escritura de la SD. En ese montaje NO se corta automáticamente.
#define PI_COMPARTE_VE (TIENE_VE && (PI_POWER_PIN == VE_PIN))

#if LORA_MODO != 0 && defined(ARDUINO_ARCH_ESP32)
#include <RadioLib.h>
#if LORA_MODO == 2
#include <Adafruit_SSD1306.h>
#endif
static const int LORA_NSS = 8, LORA_DIO1 = 14, LORA_RST = 12, LORA_BUSY = 13;
static SX1262 lora = new Module(LORA_NSS, LORA_DIO1, LORA_RST, LORA_BUSY);
static bool lora_ok = false;
static uint32_t lora_tx_n = 0, lora_rx_n = 0;

static void lora_iniciar() {
  Serial.print("# LoRa: ");
  Serial.print(LORA_MODO == 1 ? "TX" : "RX");
  Serial.print(" @ ");
  Serial.print(LORA_FREC_MHZ, 1);
  Serial.print(" MHz ... ");
  int st = lora.begin(LORA_FREC_MHZ, 125.0f, 9, 5, 0x12, LORA_POT_DBM, 8);
  if (st == RADIOLIB_ERR_NONE) {
    lora_ok = true;
    Serial.print("OK SF9 BW125 ");
    Serial.print(LORA_POT_DBM);
    Serial.println(" dBm");
  } else {
    Serial.print("init FALLO, codigo ");
    Serial.println(st);
  }
}
#endif

#if LORA_MODO == 2
// ── Estación RX con OLED y puente de comandos ────────────────────────────
// La pantalla interna de la Heltec V3 usa I2C 17/18 y Vext GPIO36 (activo
// bajo). Se usa software I2C para no compartir el bus 41/42 de los sensores.
static Adafruit_SSD1306 oled_adafruit(128, 64, &Wire, -1);
static bool oled_ok = false;
static uint8_t oled_addr = 0x3C;
static bool rx_receive_started = false;
static String rx_fase = "PRE";
static String rx_modo = "?";
static bool rx_prep = false;
static bool rx_heat = false;
static bool rx_listo = false;
static bool rx_gps_ok = false;
static uint8_t rx_sats = 0;
static float rx_alt = 0.0f, rx_alt_prev = 0.0f;
static float rx_t_s = 0.0f, rx_t_prev = 0.0f;
static float rx_vs = 0.0f;
static float rx_vbat = 0.0f;
static bool rx_have_alt = false;
static uint32_t rx_last_rx_ms = 0;
static uint32_t rx_last_pkt_ms = 0;
static uint32_t rx_packets = 0;
static int rx_rssi = 0;
static float rx_snr = 0.0f;
static float rx_hist[64];
static uint8_t rx_hist_n = 0;
static bool rx_btn_last = true;
static uint32_t rx_btn_down_ms = 0;
static uint32_t rx_last_render_ms = 0;
static uint32_t rx_last_heartbeat_ms = 0;
static uint32_t rx_last_rearm_ms = 0;

static void rx_rearm() {
  if (!lora_ok) return;
  int st = lora.startReceive();
  rx_receive_started = (st == RADIOLIB_ERR_NONE);
  if (st != RADIOLIB_ERR_NONE) {
    Serial.print("# LORA startReceive error: ");
    Serial.println(st);
  }
}

static bool oled_ack(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

static bool raw_ack(TwoWire &bus, uint8_t addr) {
  bus.beginTransmission(addr);
  return bus.endTransmission() == 0;
}

// Prueba un par SDA/SCL y una polaridad de Vext. La OLED interna de la V3
// debería responder en 0x3C (algunas variantes usan 0x3D). No se declara
// "lista" si no hay ACK real.
static bool oled_probe_bus(uint8_t sda, uint8_t scl, bool vext_low,
                           const char *tag) {
  digitalWrite(36, vext_low ? LOW : HIGH);
  delay(120);
  Wire.end();
  delay(10);
  if (!Wire.begin(sda, scl, 100000)) {
    Serial.print("# OLED: no pude iniciar I2C ");
    Serial.println(tag);
    return false;
  }
  Wire.setTimeOut(50);
  delay(30);
  bool ack3c = oled_ack(0x3C);
  bool ack3d = oled_ack(0x3D);
  Serial.print("# OLED: ");
  Serial.print(tag);
  Serial.print(" ACK 0x3C=");
  Serial.print(ack3c ? 1 : 0);
  Serial.print(" 0x3D=");
  Serial.println(ack3d ? 1 : 0);
  if (ack3c) {
    oled_addr = 0x3C;
    return true;
  }
  if (ack3d) {
    oled_addr = 0x3D;
    return true;
  }
  return false;
}

static bool oled_try_combo(uint8_t power_pin, bool power_low, int reset_pin,
                           uint8_t sda, uint8_t scl, uint8_t addr) {
  pinMode(36, INPUT);
  pinMode(21, INPUT);
  pinMode(power_pin, OUTPUT);
  digitalWrite(power_pin, power_low ? LOW : HIGH);
  delay(150);
  if (reset_pin >= 0 && reset_pin != power_pin) {
    pinMode(reset_pin, OUTPUT);
    digitalWrite(reset_pin, LOW);
    delay(50);
    digitalWrite(reset_pin, HIGH);
    delay(100);
  }
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, INPUT_PULLUP);
  Wire.end();
  delay(10);
  if (!Wire.begin(sda, scl, 100000)) return false;
  Wire.setTimeOut(50);
  delay(30);
  bool ack = oled_ack(addr);
  Serial.print("# OLED: P");
  Serial.print(power_pin);
  Serial.print(power_low ? "=LOW" : "=HIGH");
  Serial.print(" R");
  Serial.print(reset_pin);
  Serial.print(" SDA");
  Serial.print(sda);
  Serial.print("/SCL");
  Serial.print(scl);
  Serial.print(" 0x");
  Serial.print(addr, HEX);
  Serial.print(" ACK=");
  Serial.println(ack ? 1 : 0);
  return ack;
}

// Diagnóstico exhaustivo bajo demanda (comando OLED). Prueba las variantes
// conocidas de Vext/reset y los dos órdenes de pines. No se ejecuta al boot.
static void rx_oled_diag() {
  const uint8_t powers[] = {36, 21};
  const int resets[] = {21, -1};
  const uint8_t buses[][2] = {
      {17, 18}, {18, 17}, {41, 42}, {42, 41},
      {4, 15},  {15, 4},  {21, 22}, {22, 21},
      {47, 48}, {48, 47}};
  for (uint8_t p = 0; p < 2; p++) {
    for (bool low : {true, false}) {
      for (uint8_t r = 0; r < 2; r++) {
        for (uint8_t b = 0; b < 10; b++) {
          for (uint8_t addr : {0x3C, 0x3D}) {
            if (oled_try_combo(powers[p], low, resets[r],
                               buses[b][0], buses[b][1], addr)) {
              Serial.print("# OLED: ENCONTRADA addr=0x");
              Serial.println(addr, HEX);
              oled_addr = addr;
              oled_ok = oled_adafruit.begin(
                  SSD1306_SWITCHCAPVCC, oled_addr, true, false);
              if (oled_ok) {
                oled_adafruit.clearDisplay();
                oled_adafruit.setTextSize(1);
                oled_adafruit.setTextColor(SSD1306_WHITE);
                oled_adafruit.setCursor(0, 0);
                oled_adafruit.println("CANSAT RX");
                oled_adafruit.println("OLED OK");
                oled_adafruit.display();
              }
              return;
            }
          }
        }
      }
    }
  }
  oled_ok = false;
  Serial.println("# OLED: ninguna combinacion dio ACK");
}

static void bb_sda(uint8_t pin, bool high) {
  if (high) {
    pinMode(pin, INPUT_PULLUP);
  } else {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
}

static void bb_scl(uint8_t pin, bool high) {
  if (high) {
    pinMode(pin, INPUT_PULLUP);
  } else {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
}

static bool bb_probe(uint8_t sda, uint8_t scl, uint8_t addr) {
  pinMode(sda, INPUT_PULLUP);
  pinMode(scl, INPUT_PULLUP);
  delayMicroseconds(20);
  if (digitalRead(sda) == LOW || digitalRead(scl) == LOW) {
    return false;  // bus trabado
  }
  // START
  bb_sda(sda, true);
  bb_scl(scl, true);
  delayMicroseconds(5);
  bb_sda(sda, false);
  delayMicroseconds(5);
  bb_scl(scl, false);
  // dirección + write
  uint8_t byte = (uint8_t)(addr << 1);
  for (int i = 7; i >= 0; i--) {
    bb_sda(sda, ((byte >> i) & 1) != 0);
    delayMicroseconds(5);
    bb_scl(scl, true);
    delayMicroseconds(5);
    bb_scl(scl, false);
  }
  // ACK
  bb_sda(sda, true);
  delayMicroseconds(5);
  bb_scl(scl, true);
  delayMicroseconds(5);
  bool ack = digitalRead(sda) == LOW;
  bb_scl(scl, false);
  // STOP
  bb_sda(sda, false);
  delayMicroseconds(5);
  bb_scl(scl, true);
  delayMicroseconds(5);
  bb_sda(sda, true);
  delayMicroseconds(5);
  return ack;
}

static void oled_bitbang_scan() {
  pinMode(36, OUTPUT);
  digitalWrite(36, LOW);
  delay(800);
  pinMode(21, OUTPUT);
  digitalWrite(21, LOW);
  delay(60);
  digitalWrite(21, HIGH);
  delay(200);
  const uint8_t buses[][2] = {{17, 18}, {18, 17}, {41, 42},
                              {42, 41}, {4, 15},  {15, 4}};
  for (uint8_t b = 0; b < 6; b++) {
    Serial.print("# BIT: SDA=");
    Serial.print(buses[b][0]);
    Serial.print(" SCL=");
    Serial.print(buses[b][1]);
    Serial.print(" SDA_low=");
    Serial.print(digitalRead(buses[b][0]) == LOW ? 1 : 0);
    Serial.print(" SCL_low=");
    Serial.println(digitalRead(buses[b][1]) == LOW ? 1 : 0);
    for (uint8_t addr = 0x08; addr < 0x78; addr++) {
      if (bb_probe(buses[b][0], buses[b][1], addr)) {
        Serial.print("# BIT: ACK 0x");
        Serial.println(addr, HEX);
      }
    }
  }
  Serial.println("# BIT: fin");
}

static void oled_raw_scan() {
  pinMode(36, OUTPUT);
  digitalWrite(36, LOW);
  delay(800);
  pinMode(21, OUTPUT);
  digitalWrite(21, LOW);
  delay(60);
  digitalWrite(21, HIGH);
  delay(200);
  const uint8_t buses[][2] = {{17, 18}, {41, 42}, {4, 15}};
  for (uint8_t b = 0; b < 3; b++) {
    bool begun = Wire.begin(buses[b][0], buses[b][1], 100000);
    Wire.setTimeOut(100);
    Serial.print("# RAW: SDA=");
    Serial.print(buses[b][0]);
    Serial.print(" SCL=");
    Serial.print(buses[b][1]);
    Serial.print(" begin=");
    Serial.println(begun ? 1 : 0);
    delay(50);
    for (uint8_t addr = 0x08; addr < 0x78; addr++) {
      if (oled_ack(addr)) {
        Serial.print("# RAW: ACK 0x");
        Serial.println(addr, HEX);
      }
    }
    Wire.end();
    delay(20);
  }
  // Segundo controlador I2C del ESP32-S3. Si la OLED está en I2C1, esto
  // debería verla aunque Wire (I2C0) esté sano.
  for (uint8_t b = 0; b < 3; b++) {
    bool begun = Wire1.begin(buses[b][0], buses[b][1], 100000);
    Wire1.setTimeOut(100);
    Serial.print("# RAW1: SDA=");
    Serial.print(buses[b][0]);
    Serial.print(" SCL=");
    Serial.print(buses[b][1]);
    Serial.print(" begin=");
    Serial.println(begun ? 1 : 0);
    delay(50);
    for (uint8_t addr = 0x08; addr < 0x78; addr++) {
      if (raw_ack(Wire1, addr)) {
        Serial.print("# RAW1: ACK 0x");
        Serial.println(addr, HEX);
      }
    }
    Wire1.end();
    delay(20);
  }
  Serial.println("# RAW: fin");
}

static void rx_oled_init() {
  pinMode(36, OUTPUT);       // Vext de la OLED en la Heltec V3
  digitalWrite(36, LOW);     // activo bajo (pinout oficial de la V3)
  delay(200);
  // Reset manual de la OLED (GPIO21).
  pinMode(21, OUTPUT);
  digitalWrite(21, LOW);
  delay(60);
  digitalWrite(21, HIGH);
  delay(100);

  // Orden de prueba: pines oficiales 17/18, luego Vext alternativo y por
  // último los pines invertidos. El escaneo real decide; no se asume ACK.
  bool found = oled_probe_bus(17, 18, true, "17/18 Vext=LOW");
  if (!found) found = oled_probe_bus(17, 18, false, "17/18 Vext=HIGH");
  if (!found) found = oled_probe_bus(18, 17, true, "18/17 Vext=LOW");
  if (!found) found = oled_probe_bus(41, 42, true, "41/42 Vext=LOW");
  if (!found) {
    digitalWrite(36, LOW);
    oled_ok = false;
    Serial.println("# OLED: SIN ACK en 0x3C/0x3D; revisar pantalla/Vext");
    return;
  }

  Serial.print("# OLED: ACK en 0x");
  Serial.println(oled_addr, HEX);
  oled_ok = oled_adafruit.begin(
      SSD1306_SWITCHCAPVCC, oled_addr, /*reset=*/true, /*periphBegin=*/false);
  if (!oled_ok) {
    Serial.println("# OLED: begin() falló");
    return;
  }
  Serial.println("# OLED: pantalla inicializada");
  oled_adafruit.clearDisplay();
  oled_adafruit.setTextSize(1);
  oled_adafruit.setTextColor(SSD1306_WHITE);
  oled_adafruit.setCursor(0, 0);
  oled_adafruit.println("CANSAT RX");
  oled_adafruit.println("OLED OK");
  oled_adafruit.display();
}

static void rx_hist_push(float alt) {
  rx_hist[rx_hist_n % 64] = alt;
  rx_hist_n++;
}

static void rx_parse_line(String line) {
  line.trim();
  if (line.length() == 0) return;
  rx_last_rx_ms = millis();

  if (line.startsWith("$LB135")) {
    int star = line.indexOf('*');
    if (star > 0) line = line.substring(0, star);
    String tok[40];
    int idx = 0, start = 0;
    for (int i = 0; i <= (int)line.length() && idx < 40; i++) {
      if (i == (int)line.length() || line[i] == ',') {
        tok[idx++] = line.substring(start, i);
        start = i + 1;
      }
    }
    if (idx >= 5) {
      float nueva_alt = tok[4].toFloat();
      float nuevo_t = tok[3].toFloat();
      if (rx_have_alt && nuevo_t > rx_t_prev) {
        rx_vs = (nueva_alt - rx_alt_prev) / (nuevo_t - rx_t_prev);
      }
      rx_alt_prev = nueva_alt;
      rx_t_prev = nuevo_t;
      rx_alt = nueva_alt;
      rx_t_s = nuevo_t;
      rx_have_alt = true;
      rx_hist_push(rx_alt);
      // El firmware actual manda euler expandido + vbat + gps_fix:
      // ... gx,gy,gz,roll,pitch,yaw,vbat,gps_fix. Si no está, no inventar.
      if (idx >= 31) {
        rx_vbat = tok[29].toFloat();
        rx_gps_ok = (tok[30].toInt() != 0);
      }
      rx_last_pkt_ms = millis();
      rx_packets++;
      rx_rssi = (int)lroundf(lora.getRSSI());
      rx_snr = lora.getSNR();
    }
  } else if (line.startsWith("# FASE")) {
    rx_fase = line.substring(6);
    rx_fase.trim();
  } else if (line.startsWith("# MODO")) {
    rx_modo = (line.indexOf("LANZAMIENTO") >= 0) ? "LANZ" : "TEST";
    rx_prep = (line.indexOf("prep=1") >= 0);
    rx_heat = (line.indexOf("heat=1") >= 0);
    rx_listo = (line.indexOf("listo=1") >= 0);
  } else if (line.startsWith("# GPS")) {
    rx_gps_ok = (line.indexOf("fix=1") >= 0);
    int p = line.indexOf("sats=");
    if (p >= 0) rx_sats = (uint8_t)line.substring(p + 5).toInt();
  } else if (line.startsWith("# ACK")) {
    // El próximo # MODO confirmará el estado real; no pisotear el modo actual.
    Serial.print("# OLED ACK: ");
    Serial.println(line.substring(5));
  }
}

static void rx_enviar_cmd(const String &cmd) {
  if (!lora_ok) return;
  // Códigos cortos: el TX escucha una ventana breve en PRE. Un paquete de
  // 1 byte tarda mucho menos que "CMD:MODO LANZAMIENTO" y no baja la
  // telemetría de 1 Hz. El TX traduce T/P/A/L al comando completo.
  String wire = cmd;
  if (cmd == "MODO TEST") wire = "T";
  else if (cmd == "PREPARAR") wire = "P";
  else if (cmd == "ABORTAR") wire = "A";
  else if (cmd == "MODO LANZAMIENTO") wire = "L";
  String msg = "CMD:";
  msg += wire;
  Serial.print("# CMD -> TX: ");
  Serial.print(cmd);
  Serial.print(" (");
  Serial.print(msg);
  Serial.println(")");
  // Repetir: el TX escucha una ventana corta en PRE y puede estar
  // transmitiendo su paquete de 1 Hz.
  for (int i = 0; i < 3; i++) {
    int st = lora.transmit(msg);
    if (st != RADIOLIB_ERR_NONE) {
      Serial.print("# LORA CMD tx error: ");
      Serial.println(st);
    }
    delay(80);
  }
  rx_rearm();
}

static void rx_procesar_serial() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.length() == 0) return;
  String up = cmd;
  up.toUpperCase();
  if (up == "STATUS") {
    Serial.print("# RX fase=");
    Serial.print(rx_fase);
    Serial.print(" modo=");
    Serial.print(rx_modo);
    Serial.print(" pkt=");
    Serial.print(rx_packets);
    Serial.print(" rssi=");
    Serial.print(rx_rssi);
    Serial.print(" snr=");
    Serial.println(rx_snr, 1);
    Serial.print("# RX OLED=");
    Serial.print(oled_ok ? "ON" : "OFF");
    Serial.print(" addr=0x");
    Serial.println(oled_addr, HEX);
    return;
  }
  if (up == "BIT") {
    oled_bitbang_scan();
    return;
  }
  if (up == "RAW") {
    oled_raw_scan();
    return;
  }
  if (up == "OLED") {
    rx_oled_diag();
    return;
  }
  if (up.startsWith("CMD:")) cmd = cmd.substring(4);
  rx_enviar_cmd(cmd);
}

static void rx_boton() {
  bool nivel = digitalRead(0);
  if (nivel == LOW && rx_btn_last == HIGH) {
    rx_btn_down_ms = millis();
  } else if (nivel == HIGH && rx_btn_last == LOW) {
    uint32_t dur = millis() - rx_btn_down_ms;
    // Pulsación corta: modo TEST (seguro). Mantener 1,5 s: PREPARAR
    // LANZAMIENTO (precalentamiento). Mantener 3 s: ABORTAR.
    if (dur >= 3000) {
      rx_enviar_cmd("ABORTAR");
    } else if (dur >= 1500) {
      rx_enviar_cmd("PREPARAR");
    } else {
      rx_enviar_cmd("MODO TEST");
    }
  }
  rx_btn_last = nivel;
}

static void rx_oled_render() {
  if (!oled_ok) return;
  uint32_t ahora = millis();
  if (ahora - rx_last_render_ms < 200) return;
  rx_last_render_ms = ahora;

  // Adafruit usa fuente 5x7/6x8 y coordenadas de píxel. Cada línea ocupa 8 px.
  char linea[32];
  bool enlace = (rx_last_rx_ms != 0) && (ahora - rx_last_rx_ms < 5000);
  oled_adafruit.clearDisplay();
  oled_adafruit.setTextSize(1);
  oled_adafruit.setTextColor(SSD1306_WHITE);

  oled_adafruit.setCursor(0, 0);
  snprintf(linea, sizeof(linea), "CANSAT RX  %s", rx_modo.c_str());
  oled_adafruit.print(linea);

  if (!enlace) {
    oled_adafruit.setCursor(0, 10);
    oled_adafruit.print("SIN ENLACE");
    if (rx_last_rx_ms != 0) {
      oled_adafruit.setCursor(0, 20);
      snprintf(linea, sizeof(linea), "hace %lus",
               (unsigned long)((ahora - rx_last_rx_ms) / 1000));
      oled_adafruit.print(linea);
    }
  } else {
    oled_adafruit.setCursor(0, 10);
    snprintf(linea, sizeof(linea), "FASE %s", rx_fase.c_str());
    oled_adafruit.print(linea);
    if (rx_heat) {
      oled_adafruit.setCursor(94, 10);
      oled_adafruit.print("CALENT");
    } else if (rx_prep) {
      oled_adafruit.setCursor(94, 10);
      oled_adafruit.print("LISTO");
    }

    oled_adafruit.setCursor(0, 20);
    snprintf(linea, sizeof(linea), "ALT %8.1f m", rx_alt);
    oled_adafruit.print(linea);
    oled_adafruit.setCursor(0, 30);
    snprintf(linea, sizeof(linea), "VS  %+6.1f m/s", rx_vs);
    oled_adafruit.print(linea);

    char bat[10];
    if (rx_vbat >= 2.0f) snprintf(bat, sizeof(bat), "%.2fV", rx_vbat);
    else snprintf(bat, sizeof(bat), "--");
    oled_adafruit.setCursor(0, 40);
    if (rx_gps_ok) snprintf(linea, sizeof(linea), "GPS FIX%u BAT %s",
                            (unsigned)rx_sats, bat);
    else snprintf(linea, sizeof(linea), "GPS --- BAT %s", bat);
    oled_adafruit.print(linea);

    oled_adafruit.setCursor(0, 50);
    snprintf(linea, sizeof(linea), "RSSI %d SNR %.0f P%lu",
             rx_rssi, rx_snr, (unsigned long)rx_packets);
    oled_adafruit.print(linea);
  }
  oled_adafruit.display();
}
#endif

#if defined(ARDUINO_ARCH_ESP32)
// Heltec WiFi LoRa 32 V3: pines rotulados SDA/SCL del header (GPIO41/42).
// OJO: 17/18 son el I2C interno del OLED y NO están en el header.
static const int PIN_SDA = 41;
static const int PIN_SCL = 42;
#else
// NodeMCU/Wemos ESP8266: D2 = GPIO4 (SDA), D1 = GPIO5 (SCL).
static const int PIN_SDA = 4;
static const int PIN_SCL = 5;
#endif

// Perfil simulado (solo si no hay BME280): descenso 800 m a ~8 m/s.
static const float ALT_INICIAL_M = 800.0f;
static const float TASA_DESCENSO_M_S = 8.0f;
static const float LAT_BASE = -34.60372f;   // simulado (se declara)
static const float LON_BASE = -58.38159f;
static const float DERIVA_LAT_M_S = 0.6f;
static const float DERIVA_LON_M_S = 0.4f;

// ── GPS ATGM336H real (2026-10-05) ──────────────────────────────────────
// UART2 de la Heltec: RX=GPIO6 (desde el TX del GPS), TX=GPIO5, 9600 8N1.
// Si hay fix (RMC con status A y <5 s de antigüedad) el contrato lleva
// lat/lon REALES; si no, cae al perfil simulado DECLARADO (como antes).
#if defined(ARDUINO_ARCH_ESP32)
#define GPS_MODO 1
#else
#define GPS_MODO 0
#endif
#if GPS_MODO
static const int GPS_RX_PIN = 6, GPS_TX_PIN = 5;
static float gps_lat = 0.0f, gps_lon = 0.0f;
static bool gps_ok = false;
static bool gps_uart_ok = false;
static uint32_t gps_ms = 0, gps_fix_n = 0;
static uint32_t gps_ultimo_byte_ms = 0;
static uint32_t gps_ultimo_reintento_ms = 0;
static uint8_t gps_sats = 0;

static void gps_iniciar() {
  Serial2.begin(9600, SERIAL_8N1, GPS_RX_PIN, GPS_TX_PIN);
  gps_uart_ok = true;
  gps_ultimo_byte_ms = millis();
  gps_ultimo_reintento_ms = millis();
  Serial.println("# GPS: UART2 9600 listo (ATGM336H; fix real si llega)");
}

// ddmm.mmmm + hemisferio → grados decimales.
static float nmea_grados(const char *campo, char hemi) {
  float v = atof(campo);
  int grados = (int)(v / 100.0f);
  float minutos = v - (float)grados * 100.0f;
  float dec = (float)grados + minutos / 60.0f;
  if (hemi == 'S' || hemi == 'W') dec = -dec;
  return dec;
}

static void gps_leer() {
  static String buf;
  // Limitar bytes por llamada: el GPS a 9600 bps puede entregar varios bytes
  // por loop y no queremos que el parser monopolice el lazo de vuelo.
  int leidos = 0;
  while (Serial2.available() && leidos < 256) {
    char c = (char)Serial2.read();
    leidos++;
    gps_ultimo_byte_ms = millis();
    if (c == '\n') {
      buf.trim();
      if (buf.startsWith("$GPRMC") || buf.startsWith("$GNRMC")) {
        String tok[13];
        int idx = 0, start = 0;
        for (int i = 0; i <= (int)buf.length() && idx < 13; i++) {
          if (i == (int)buf.length() || buf[i] == ',') {
            tok[idx++] = buf.substring(start, i);
            start = i + 1;
          }
        }
        if (idx >= 7 && tok[2] == "A" && tok[3].length() && tok[5].length()) {
          gps_lat = nmea_grados(tok[3].c_str(), tok[4].length() ? tok[4][0] : 'N');
          gps_lon = nmea_grados(tok[5].c_str(), tok[6].length() ? tok[6][0] : 'E');
          gps_ok = true;
          gps_ms = millis();
          gps_fix_n++;
        }
      } else if (buf.startsWith("$GPGGA") || buf.startsWith("$GNGGA")) {
        // GGA trae cantidad de satélites en el campo 7 (0-based).
        String tok[15];
        int idx = 0, start = 0;
        for (int i = 0; i <= (int)buf.length() && idx < 15; i++) {
          if (i == (int)buf.length() || buf[i] == ',') {
            tok[idx++] = buf.substring(start, i);
            start = i + 1;
          }
        }
        if (idx >= 8 && tok[7].length()) gps_sats = (uint8_t)tok[7].toInt();
      }
      buf = "";
    } else if (c != '\r') {
      buf += c;
      if (buf.length() > 120) buf = "";
    }
  }
}

// Mantiene vivo el GPS: si no llega NMEA durante 10 s, cierra y reabre UART2.
// No bloquea esperando fix; el fix se informa por separado en la telemetría.
static void gps_mantener() {
  if (!gps_uart_ok) {
    if (millis() - gps_ultimo_reintento_ms >= 5000) {
      gps_iniciar();
    }
    return;
  }
  gps_leer();
  if (millis() - gps_ultimo_byte_ms > 10000) {
    Serial.println("# GPS: sin NMEA 10 s; reinicio UART2");
    Serial2.end();
    gps_uart_ok = false;
    gps_ok = false;
    gps_ultimo_reintento_ms = millis();
  }
}
#endif

// ── Batería (2026-10-05): GPIO1 (VBAT_READ) vía divisor 390K/100K, habilitado
// por GPIO37. ⚠ La polaridad del control se invirtió en la V3.2 (HIGH) vs
// V3/V3.1 (LOW): se prueban AMBAS al arrancar y se elige la que da un valor
// sano (2.5-4.5 V) con batería. Fuera del contrato de radio (como el MPU):
// viaja por líneas debug "# VBAT ..." que el listener propaga al estado.
#if defined(ARDUINO_ARCH_ESP32)
#define VBAT_MODO 1
#else
#define VBAT_MODO 0
#endif
// El campo vbat del contrato existe en todas las placas; en las que no hay
// medición real queda en 0 (el parser/UI lo interpretan como "sin batería").
static float vbat_pkt = 0.0f;
#if VBAT_MODO
static const int VBAT_PIN = 1, VBAT_CTRL = 37;
static bool vbat_ok = false;
static bool vbat_ctrl_high = false;
static float vbat_v = 0.0f;

static float vbat_leer(bool ctrl_high) {
  digitalWrite(VBAT_CTRL, ctrl_high ? HIGH : LOW);
  delay(10);
  uint32_t mv = 0;
  for (int i = 0; i < 16; i++) mv += analogReadMilliVolts(VBAT_PIN);
  return (mv / 16.0f) * 4.9f / 1000.0f;   // divisor 390K/100K = x4.9
}

static void vbat_iniciar() {
  pinMode(VBAT_CTRL, OUTPUT);
  analogReadResolution(12);
  float v_low = vbat_leer(false);
  float v_high = vbat_leer(true);
  Serial.print("# VBAT: ctrl=0 -> ");
  Serial.print(v_low, 2);
  Serial.print(" V | ctrl=1 -> ");
  Serial.print(v_high, 2);
  Serial.println(" V");
  bool low_ok = (v_low >= 2.5f && v_low <= 4.5f);
  bool high_ok = (v_high >= 2.5f && v_high <= 4.5f);
  // Si AMBOS controles dan un valor "de bateria", no hay una bateria real:
  // es la tension de USB colándose por el divisor. Antes elegiamos el primero
  // y la estacion mostraba 4.07 V sin bateria conectada.
  if (low_ok && high_ok) {
    vbat_ok = false;
    vbat_v = 0.0f;
  } else if (high_ok) {
    vbat_ok = true; vbat_ctrl_high = true; vbat_v = v_high;
  } else if (low_ok) {
    vbat_ok = true; vbat_ctrl_high = false; vbat_v = v_low;
  } else {
    vbat_ok = false;
    vbat_v = 0.0f;
  }
  Serial.print("# VBAT: ");
  Serial.println(vbat_ok ? "bateria detectada" : "sin bateria (USB)");
}
#endif

static Adafruit_BME280 bme;
static Adafruit_MPU6050 mpu;
static bool bme_ok = false;
static bool mpu_ok = false;
static uint8_t bme_addr = 0;
static uint8_t mpu_addr = 0;
static uint32_t pkt = 0;
static uint32_t ultimo_bme_reintento_ms = 0;
static uint32_t ultimo_mpu_reintento_ms = 0;

// Actitud: sesgo del giroscopio calibrado en reposo y filtro de Euler.
static float gyro_bias_x = 0.0f, gyro_bias_y = 0.0f, gyro_bias_z = 0.0f;
static float roll_filt = 0.0f, pitch_filt = 0.0f, yaw_accum = 0.0f;
static bool att_init = false;
static uint32_t last_att_ms = 0;

// XOR de los bytes del cuerpo (entre `$` y `*`), hex de 2 dígitos.
static void checksum_hex(const char *body, char *out) {
  uint8_t x = 0;
  for (const char *p = body; *p; p++) x ^= (uint8_t)(*p);
  const char *hex = "0123456789ABCDEF";
  out[0] = hex[(x >> 4) & 0xF];
  out[1] = hex[x & 0xF];
  out[2] = '\0';
}

static void escanear_i2c() {
  Serial.println("# scan I2C:");
  int n = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print("#   dispositivo en 0x");
      Serial.println(addr, HEX);
      n++;
    }
  }
  if (n == 0) Serial.println("#   (ninguno: sensores no detectados)");
}

static void mpu_calibrar_gyro() {
  // Promedio en reposo: el MPU6050 tiene offsets de varios grados/s que, si
  // se integran, hacen que el yaw se vaya a cualquier lado.
  const int N = 120;
  float sx = 0, sy = 0, sz = 0;
  for (int i = 0; i < N; i++) {
    sensors_event_t a, g, t;
    mpu.getEvent(&a, &g, &t);
    sx += g.gyro.x; sy += g.gyro.y; sz += g.gyro.z;
    delay(4);
  }
  gyro_bias_x = sx / N;
  gyro_bias_y = sy / N;
  gyro_bias_z = sz / N;
  Serial.print("# MPU6050 bias (rad/s): ");
  Serial.print(gyro_bias_x, 4); Serial.print(", ");
  Serial.print(gyro_bias_y, 4); Serial.print(", ");
  Serial.println(gyro_bias_z, 4);
}

// ── Energía conmutada y máquina de fases (2026-11-11) ──────────────────
// Umbrales compartidos por el detector de banco (U3) y el autónomo.
static const float UMBRAL_MOV = 2.0f;    // m/s² de desvío de 1g
static const float UMBRAL_QUIETO = 0.6f;
static const int N_MOV = 3;              // 3 s de movimiento → despegue (banco)
static const int N_QUIETO = 15;          // 15 s quieto → aterrizaje

#if MISION_AUTONOMA
enum FaseVuelo { FASE_PRE, FASE_ASCENSO, FASE_DESCENSO, FASE_ATERRIZADO };
enum ModoOperacion { MODO_TEST, MODO_LAUNCH };
static FaseVuelo fase = FASE_PRE;
static ModoOperacion modo = MODO_TEST;
static bool preparado = false;           // requiere MODO TEST o PREPARAR explícito
// BME280/MPU6050/GPS no se inicializan hasta ARMAR; PREPARAR sólo enciende
// la Pi/cámara. En TEST se inicializan todos para banco.
static bool sensores_armados = false;
static bool preheat_activo = false;
static uint32_t preheat_inicio_ms = 0;
static uint32_t last_power_ms = 0;
static uint32_t t_aterrizaje_ms = 0;
static bool carga_on = false;            // Ve encendido (sensores externos/GPS; NO la Pi)
static bool pi_switch_on = false;        // GPIO del switch de 5 V de la Pi
static bool telemetria_pre = (TELEMETRIA_PRE_DEFAULT != 0);  // demo/banco
// Temporizadores de seguridad pre-despegue. t_power_on_ms cuenta desde que se
// energiza la carga; t_armed_ms desde que el detector de despegue queda armado.
static uint32_t t_power_on_ms = 0;
static uint32_t t_armed_ms = 0;
static uint32_t ultimo_pre_pkt_ms = 0;
static uint32_t ultimo_estado_ms = 0;
static float alt_max = -10000.0f;
static float alt_despegue = 0.0f;
static bool alt_base_ok = false;
static bool alt_bme_valida = false;      // BME válido en el paquete actual
static bool aviso_sin_bme = false;
static bool aviso_sin_mpu_desc = false;
static int n_quieto_desc = 0;
static float alt_prev_land = 0.0f;
static uint32_t t_prev_land_ms = 0;
static int n_alt_quieta = 0;
static uint32_t t_mov_ms = 0;
static bool moviendo = false;
// El apogeo por MPU se usa en TEST. Estas variables se compilan siempre para
// poder cambiar de modo en caliente sin reflashear el TX.
static uint32_t t_despegue_demo_ms = 0;
static uint32_t t_apogeo_demo_ms = 0;
static uint32_t t_quieto_apogeo_ms = 0;
static int n_quieto_apogeo = 0;
static float demo_motion_max = 0.0f;

static const char *fase_nombre(FaseVuelo f) {
  switch (f) {
    case FASE_PRE: return "PRE";
    case FASE_ASCENSO: return "ASCENSO";
    case FASE_DESCENSO: return "DESCENSO";
    case FASE_ATERRIZADO: return "ATERRIZADO";
  }
  return "PRE";
}

static const char *modo_nombre(ModoOperacion m) {
  return (m == MODO_LAUNCH) ? "LANZAMIENTO" : "TEST";
}

// "sens=1" significa que los sensores necesarios quedaron inicializados.
// sensores_armados sigue habilitando los reintentos aunque el BME/MPU tarde.
static bool sensores_listos() {
  return sensores_armados && mpu_ok && bme_ok;
}

static void emitir_modo() {
  bool power_on = carga_on || pi_switch_on;
  Serial.print("# MODO ");
  Serial.print(modo_nombre(modo));
  Serial.print(" preparado=");
  Serial.print(preparado ? 1 : 0);
  Serial.print(" preheat=");
  Serial.print(preheat_activo ? 1 : 0);
  Serial.print(" listo=");
  Serial.print(preparado ? 1 : 0);
  Serial.print(" sens=");
  Serial.print(sensores_listos() ? 1 : 0);
  Serial.print(" power=");
  Serial.print(power_on ? 1 : 0);
  Serial.print(" pi=");
  Serial.println(pi_switch_on ? 1 : 0);
}

static void emitir_evento(const char *nombre) {
  Serial.print("# EVENTO ");
  Serial.print(nombre);
  Serial.print(" t_ms=");
  Serial.println(millis());
}

static void emitir_fase() {
  Serial.print("# FASE ");
  Serial.println(fase_nombre(fase));
}

#if LORA_MODO == 1
// Aviso inmediato de cambio de fase por radio; el bucle además lo repite cada
// 5 paquetes para tolerar una recepción perdida.
static void emitir_fase_lora() {
  if (!lora_ok) return;
  char fase_line[24];
  snprintf(fase_line, sizeof(fase_line), "# FASE %s", fase_nombre(fase));
  lora.transmit(fase_line);
}

static void emitir_modo_lora() {
  if (!lora_ok) return;
  char linea[96];
  snprintf(linea, sizeof(linea),
           "# MODO %s prep=%d heat=%d listo=%d sens=%d power=%d pi=%d",
           modo_nombre(modo), preparado ? 1 : 0, preheat_activo ? 1 : 0,
           preparado ? 1 : 0, sensores_listos() ? 1 : 0,
           (carga_on || pi_switch_on) ? 1 : 0, pi_switch_on ? 1 : 0);
  lora.transmit(linea);
}
#else
static void emitir_fase_lora() {}
static void emitir_modo_lora() {}
#endif

static void cambiar_fase(FaseVuelo nueva) {
  if (fase == nueva) return;
  fase = nueva;
  emitir_fase();
  emitir_fase_lora();
}

#if TIENE_VE
static void ve_power(bool on) {
#if VE_ACTIVO_BAJO
  digitalWrite(VE_PIN, on ? LOW : HIGH);
#else
  digitalWrite(VE_PIN, on ? HIGH : LOW);
#endif
}
#endif

#if TIENE_PI_PIN
static void pi_power(bool on) {
  pi_switch_on = on;
#if PI_POWER_ACTIVO_ALTO
  digitalWrite(PI_POWER_PIN, on ? HIGH : LOW);
#else
  digitalWrite(PI_POWER_PIN, on ? LOW : HIGH);
#endif
}
#endif

// Deja Ve y la Pi apagados. Los sensores se energizan e inicializan recién
// con ARMAR; MODO TEST los enciende para banco.
static void energia_iniciar() {
  pi_switch_on = false;
#if TIENE_VE
  pinMode(VE_PIN, OUTPUT);
  ve_power(false);
  Serial.print("# POWER Ve GPIO");
  Serial.print(VE_PIN);
  Serial.print(" OFF al arranque (activo ");
  Serial.print(VE_ACTIVO_BAJO ? "BAJO" : "ALTO");
  Serial.println(")");
#endif
#if TIENE_PI_PIN
  pinMode(PI_POWER_PIN, OUTPUT);
  pi_power(false);
  Serial.print("# POWER Pi GPIO");
  Serial.print(PI_POWER_PIN);
  Serial.print(" OFF hasta ");
  Serial.println(PI_POWER_AT_APOGEE ? "apogeo" : "PREPARAR/ARMAR");
#elif TIENE_VE
  Serial.println("# POWER Pi: 5V externo; Ve solo sensores/OLED");
#endif
#if TIENE_USB_DETECT
#if USB_DETECT_ACTIVO_ALTO
  pinMode(USB_DETECT_PIN, INPUT_PULLDOWN);
#else
  pinMode(USB_DETECT_PIN, INPUT_PULLUP);
#endif
  Serial.print("# POWER USB detect GPIO");
  Serial.println(USB_DETECT_PIN);
#endif
}

static void carga_on_despegue() {
  if (!carga_on) {
#if TIENE_VE
    ve_power(true);
    Serial.println("# POWER Ve ON (carga)");
#endif
    carga_on = true;
  }
#if TIENE_PI_PIN && !PI_POWER_AT_APOGEE
  if (!pi_switch_on) {
    pi_power(true);
    Serial.println("# POWER Pi ON (carga)");
  }
#endif
}

static bool bme_estabilizar() {
  if (!bme_ok) return false;
  int buenas = 0;
  float p = 0.0f, t = 0.0f;
  for (int i = 0; i < 12; i++) {
    p = bme.readPressure() / 100.0f;
    t = bme.readTemperature();
    bool ok = (p > 300.0f && p < 1100.0f && t > -40.0f && t < 85.0f);
    buenas = ok ? buenas + 1 : 0;
    delay(50);
    if (buenas >= 3) {
      Serial.print("# BME280 estable: p=");
      Serial.print(p, 1);
      Serial.print(" hPa t=");
      Serial.print(t, 1);
      Serial.println(" C");
      return true;
    }
  }
  Serial.print("# BME280: no estabilizó (p=");
  Serial.print(p, 1);
  Serial.print(" hPa t=");
  Serial.print(t, 1);
  Serial.println(" C)");
  return false;
}

static void bme_reintentar() {
  if (bme_ok) return;
  if (bme.begin(0x76, &Wire)) {
    bme_ok = true;
    bme_addr = 0x76;
  } else if (bme.begin(0x77, &Wire)) {
    bme_ok = true;
    bme_addr = 0x77;
  }
  if (bme_ok) {
    Serial.print("# BME280: reinit OK en 0x");
    Serial.println(bme_addr, HEX);
  } else {
    Serial.println("# BME280: sigue sin responder tras encender Ve");
  }
}

static void mpu_reintentar() {
  if (mpu_ok) return;
  if (mpu.begin(0x68, &Wire)) {
    mpu_ok = true;
    mpu_addr = 0x68;
  } else if (mpu.begin(0x69, &Wire)) {
    mpu_ok = true;
    mpu_addr = 0x69;
  }
  if (mpu_ok) {
    Serial.print("# MPU6050: reinit OK en 0x");
    Serial.println(mpu_addr, HEX);
    mpu_calibrar_gyro();
  }
}

// Si el MPU6050 también cuelga de Ve (no estaba alimentado al arrancar), hay
// que reintentarlo después de encender la carga. Se hace cada 5 s hasta que
// aparezca; no bloquea la telemetría.
static void mpu_mantener() {
  if (mpu_ok) return;
  if (millis() - ultimo_mpu_reintento_ms < 5000) return;
  ultimo_mpu_reintento_ms = millis();
  mpu_reintentar();
}

static void bme_mantener() {
  if (bme_ok) return;
  if (millis() - ultimo_bme_reintento_ms < 10000) return;
  ultimo_bme_reintento_ms = millis();
  bme_reintentar();
}

// PREPARAR sólo enciende la Pi/cámara; TEST y ARMAR encienden Ve y además
// inicializan GPS/BME280/MPU6050. No implica despegar.
static void preparar_carga_para_modo(bool iniciar_sensores) {
  if (!iniciar_sensores) {
    // PREPARAR: sólo 5 V de la Pi. Forzamos Ve OFF incluso si el flag quedó
    // inconsistente por un TEST/ARMAR anterior.
#if TIENE_PI_PIN
    if (!pi_switch_on) pi_power(true);
#endif
#if TIENE_VE
    ve_power(false);
    carga_on = false;
    Serial.println("# POWER Ve OFF (PREPARAR: sólo Pi)");
#endif
  } else if (!carga_on) {
    carga_on_despegue();
    delay(250);
  }
  // Cada MODO TEST / PREPARAR vuelve a dar una ventana completa. Si el usuario
  // había dejado el CanSat encendido por error, no queda un timer viejo.
  t_power_on_ms = millis();
  t_armed_ms = 0;
  sensores_armados = iniciar_sensores;
  if (iniciar_sensores) {
    bme_reintentar();
    if (bme_ok) bme_estabilizar();
    if (!mpu_ok) mpu_reintentar();
    #if GPS_MODO
    if (!gps_uart_ok) gps_iniciar();
    #endif
  } else {
    // Las banderas se limpian para que los reintentos de PRE no inicialicen
    // BME/MPU antes de ARMAR. El GPS también queda para ARMAR (cuelga de Ve).
    bme_ok = false;
    mpu_ok = false;
    att_init = false;
#if GPS_MODO
    gps_uart_ok = false;
#endif
  }
}

static void entrar_modo_test() {
  if (fase != FASE_PRE) {
    Serial.println("# MODO TEST ignorado: la misión ya salió de PRE");
    return;
  }
  modo = MODO_TEST;
  preparado = true;
  preheat_activo = false;
  telemetria_pre = true;
  ultimo_pre_pkt_ms = 0;
  preparar_carga_para_modo(true);
  t_power_on_ms = millis();
  t_armed_ms = millis();
  Serial.print("# MODO TEST: Pi/Ve/GPS/sensores ON; detector sensible por MPU");
  Serial.println();
  emitir_modo();
  emitir_modo_lora();
}

static void preparar_lanzamiento() {
  if (fase != FASE_PRE) {
    Serial.println("# PREPARAR ignorado: la misión ya salió de PRE");
    return;
  }
  modo = MODO_LAUNCH;
  preparado = false;
  preheat_activo = true;
  preheat_inicio_ms = millis();
  telemetria_pre = true;
  ultimo_pre_pkt_ms = 0;
  // PREPARAR sólo arranca Pi/cámara; GPS/MPU/BME quedan para ARMAR.
  preparar_carga_para_modo(false);
  t_power_on_ms = millis();
  t_armed_ms = 0;
  Serial.print("# PREHEAT LANZAMIENTO ");
  Serial.print(PREHEAT_MS / 1000UL);
  Serial.println(" s: sólo Pi/camara encendidas; GPS/MPU/BME al ARMAR");
  emitir_modo();
  emitir_modo_lora();
}

// Armado rápido para una cuenta regresiva corta (p. ej. 10 s de CONAE).
// No espera el preheat: exige que la Pi ya esté encendida y con la cámara
// lista de antes. Si la carga está apagada, la enciende, pero no hay tiempo
// para que bootee; el operador debe haberla energizado con antelación.
static void armar_lanzamiento_rapido() {
  if (fase != FASE_PRE) {
    Serial.println("# ARMAR ignorado: la misión ya salió de PRE");
    return;
  }
  modo = MODO_LAUNCH;
  preparado = true;
  preheat_activo = false;
  telemetria_pre = true;
  ultimo_pre_pkt_ms = 0;
  preparar_carga_para_modo(true);
  t_power_on_ms = millis();
  t_armed_ms = millis();
  Serial.println("# ARMADO RAPIDO: sin preheat; Ve/GPS/BME/MPU ON; Pi ya encendida");
  emitir_modo();
  emitir_modo_lora();
}

static void apagar_carga_prelanzamiento(const char *motivo);

static void abortar_preparacion() {
  // ABORTAR es una acción explícita de seguridad/banco: se acepta en cualquier
  // fase, vuelve a PRE, corta Pi/sensores y deja el TX listo para otro TEST.
  // En vuelo real esto permite recuperar el banco; no cambia el hecho de que
  // los demás comandos (TEST/PREPARAR/ARMAR) sigan bloqueados fuera de PRE.
  bool estaba_en_vuelo = (fase != FASE_PRE);
  if (estaba_en_vuelo) {
    cambiar_fase(FASE_PRE);
    t_aterrizaje_ms = 0;
    t_despegue_demo_ms = 0;
    t_apogeo_demo_ms = 0;
    n_quieto_desc = 0;
    n_quieto_apogeo = 0;
    t_quieto_apogeo_ms = 0;
    aviso_sin_bme = false;
    aviso_sin_mpu_desc = false;
  }
  modo = MODO_TEST;
  preparado = false;
  preheat_activo = false;
  apagar_carga_prelanzamiento(estaba_en_vuelo
                              ? "ABORT/RESET de misión"
                              : "ABORT");
  if (estaba_en_vuelo) {
    Serial.println("# RESET: fase PRE; listo para MODO TEST");
  }
  Serial.println("# ABORT: preparacion cancelada; cargas OFF");
}

static void actualizar_preheat() {
  if (!preheat_activo) return;
  if (millis() - preheat_inicio_ms < PREHEAT_MS) return;
  preheat_activo = false;
  preparado = true;
  t_armed_ms = millis();
  Serial.println("# PREPARADO: Pi/camara con preheat cumplido; ARMAR para sensores");
  emitir_modo();
  emitir_modo_lora();
  emitir_fase_lora();
}

// Apagado de seguridad: se encendió la carga pero no hubo despegue. Deja Ve,
// Pi y sensores apagados y vuelve a habilitar todo con el próximo MODO TEST o
// PREPARAR (que reinician los temporizadores y los reintentos de I2C).
static void apagar_carga_prelanzamiento(const char *motivo) {
#if TIENE_VE
  ve_power(false);
#endif
#if TIENE_PI_PIN
  pi_power(false);
#endif
  carga_on = false;
  preparado = false;
  preheat_activo = false;
  telemetria_pre = false;
  sensores_armados = false;
  bme_ok = false;
  mpu_ok = false;
  att_init = false;
  roll_filt = 0.0f;
  pitch_filt = 0.0f;
  yaw_accum = 0.0f;
  last_att_ms = 0;
#if GPS_MODO
  gps_uart_ok = false;
#endif
  t_power_on_ms = 0;
  t_armed_ms = 0;
  preheat_inicio_ms = 0;
  ultimo_bme_reintento_ms = 0;
  ultimo_mpu_reintento_ms = 0;
  ultimo_pre_pkt_ms = 0;
  moviendo = false;
  t_mov_ms = 0;
  Serial.print("# POWER OFF: ");
  Serial.print(motivo);
  Serial.println("; Ve/Pi/sensores OFF");
  emitir_modo();
  emitir_modo_lora();
}

// Se evalúa sólo en PRE. No toca una misión que ya despegó (ASCENSO/DESCENSO).
static bool chequear_auto_off_prelaunch() {
#if !AUTO_OFF_PRELAUNCH
  // El operador decide: sólo ABORTAR corta la energía.
  return false;
#else
  // En PREPARAR sólo está encendida la Pi hasta el ARMAR.
  if (fase != FASE_PRE || (!carga_on && !pi_switch_on)) return false;
  if (modo == MODO_TEST) return false;
  uint32_t ahora = millis();
  if (preparado) {
    if (t_armed_ms == 0) {
      t_armed_ms = ahora;
      return false;
    }
    if ((ahora - t_armed_ms) < PRELAUNCH_ARM_TIMEOUT_MS) return false;
    apagar_carga_prelanzamiento("sin despegue tras LISTO");
    return true;
  }
  if (t_power_on_ms == 0) return false;
  if ((ahora - t_power_on_ms) < PRELAUNCH_POWER_TIMEOUT_MS) return false;
  apagar_carga_prelanzamiento("preparacion sin despegue");
  return true;
#endif
}

static void iniciar_ascenso() {
  emitir_evento("DESPEGUE");
  cambiar_fase(FASE_ASCENSO);
  carga_on_despegue();       // Ve (y Pi si comparte el pin)
  delay(20);                 // t_startup del BME280
  bme_reintentar();
  #if MISION_AUTONOMA
  if (bme_ok) bme_estabilizar();
#endif
#if GPS_MODO
  if (!gps_uart_ok) gps_iniciar();
#endif
  alt_base_ok = false;
  alt_bme_valida = false;
  alt_max = -10000.0f;
  n_quieto_desc = 0;
  alt_prev_land = 0.0f;
  t_prev_land_ms = 0;
  n_alt_quieta = 0;
  aviso_sin_bme = false;
  t_despegue_demo_ms = millis();
  t_quieto_apogeo_ms = 0;
  n_quieto_apogeo = 0;
  demo_motion_max = 0.0f;
}

// Apogeo sólo con altitud barométrica real. Sin BME no se inventa por tiempo:
// se deja constancia una vez y la fase queda en ASCENSO.
static void actualizar_apogeo(float alt, bool alt_valida) {
  if (fase != FASE_ASCENSO) return;
  if (!alt_valida) {
    if (!aviso_sin_bme) {
      aviso_sin_bme = true;
      Serial.println("# APOGEO: sin BME280 valido; no se detecta (no se inventa por tiempo)");
    }
    return;
  }
  if (!alt_base_ok) {
    alt_despegue = alt;
    alt_max = alt;
    alt_base_ok = true;
    return;
  }
  if (alt > alt_max) alt_max = alt;
  float subida = alt_max - alt_despegue;
  float caida = alt_max - alt;
  if (subida >= APOGEE_MIN_CLIMB_M && caida >= APOGEE_DROP_M) {
    Serial.print("# APOGEO alt_max=");
    Serial.print(alt_max, 1);
    Serial.print(" m caida=");
    Serial.print(caida, 1);
    Serial.println(" m");
    emitir_evento("APOGEO");
    cambiar_fase(FASE_DESCENSO);
    n_quieto_desc = 0;
#if TIENE_PI_PIN && PI_POWER_AT_APOGEE
    pi_power(true);
    Serial.println("# POWER Pi ON (apogeo)");
#endif
  }
}

// Apogeo de TEST: después del despegue, el punto más quieto del MPU
// (poca aceleración lineal y poco giro) se toma como apogeo. No usa metros.
static void actualizar_apogeo_mpu(float amag, float gmag) {
  if (fase != FASE_ASCENSO) return;
  if (millis() - t_despegue_demo_ms < DEMO_APOGEE_MIN_MS) return;

  float desvio = fabsf(amag - 9.81f);
  float movimiento = desvio + 1.5f * gmag;
  if (movimiento > demo_motion_max) demo_motion_max = movimiento;

  bool quieto = (desvio < DEMO_APOGEE_QUIET_MPS2) &&
                (gmag < DEMO_APOGEE_QUIET_GYRO);
  if (quieto) {
    n_quieto_apogeo++;
    if (t_quieto_apogeo_ms == 0) t_quieto_apogeo_ms = millis();
  } else {
    n_quieto_apogeo = 0;
    t_quieto_apogeo_ms = 0;
  }

  if (n_quieto_apogeo >= DEMO_APOGEE_QUIET_SAMPLES &&
      demo_motion_max >= DEMO_APOGEE_MIN_MOTION) {
    Serial.print("# APOGEO MPU demo motion_max=");
    Serial.print(demo_motion_max, 2);
    Serial.print(" quieto=");
    Serial.println(n_quieto_apogeo);
    emitir_evento("APOGEO");
    cambiar_fase(FASE_DESCENSO);
    n_quieto_desc = 0;
    n_quieto_apogeo = 0;
    t_quieto_apogeo_ms = 0;
    t_apogeo_demo_ms = millis();
  }
}

static void chequear_apogeo_por_tiempo() {
  if (modo != MODO_LAUNCH || fase != FASE_ASCENSO) return;
  if (t_despegue_demo_ms == 0) return;
  uint32_t transcurrido = millis() - t_despegue_demo_ms;
  if (transcurrido < (uint32_t)(APOGEO_FALLBACK_S * 1000.0f)) return;
  Serial.print("# APOGEO FALLBACK tiempo=");
  Serial.print(transcurrido / 1000.0f, 2);
  Serial.print(" s (esperado ");
  Serial.print(APOGEO_ESPERADO_S, 2);
  Serial.println(" s; BME/MPU no declararon apogeo)");
  emitir_evento("APOGEO");
  cambiar_fase(FASE_DESCENSO);
  n_quieto_desc = 0;
  t_apogeo_demo_ms = millis();
}

static void apagar_carga_aterrizaje() {
#if TIENE_VE && LANDING_CUT_VE
  // No cortar en el instante del ATERRIZAJE: la Pi puede estar cerrando la
  // última foto en la SD. El corte real se hace en apagar_post_aterrizaje().
  telemetria_pre = false;
  if (modo == MODO_TEST) {
    // En banco el TEST debe quedar vivo para revisar fotos/telemetría y para
    // poder apagarlo explícitamente con ABORTAR. No cortar por tiempo.
    Serial.println("# ATERRIZAJE TEST: cargas siguen ON; usar ABORTAR");
    return;
  }
  Serial.print("# ATERRIZAJE: apagado diferido ");
  Serial.print(PI_OFF_AFTER_LANDING_MS / 1000UL);
  Serial.println(" s");
#endif
}

// ⚠ Durante el descenso bajo paracaídas |a| también ronda 1g: este criterio es
// el pedido para el POC. Si aparecen falsos aterrizajes, subir N_QUIETO o
// combinarlo con el giroscopio.
static void chequear_aterrizaje(float amag, float alt, bool alt_valida,
                                float gmag) {
  if (fase != FASE_DESCENSO) return;
  int objetivo;
  float umbral;
  if (modo == MODO_TEST) {
    // En la mesa, dar tiempo a que la Pi arranque/reciba y a que el descenso no
    // se corte por una quietud momentánea.
    if (t_apogeo_demo_ms != 0 &&
        (millis() - t_apogeo_demo_ms) < DEMO_LANDING_MIN_MS) {
      n_quieto_desc = 0;
      return;
    }
    objetivo = DEMO_LANDING_QUIET_SAMPLES;
    umbral = DEMO_QUIETO_MPS2;
  } else {
    objetivo = N_QUIETO;
    umbral = UMBRAL_QUIETO;
  }

  // En vuelo real, el MPU quieto no alcanza: durante el descenso suave
  // también marca ~1g. Exigir además que la altitud del BME se estabilice.
  bool alt_quieta = true;
  // Usar también el BME en TEST cuando está disponible: si el CanSat se
  // mueve verticalmente, la altitud no está quieta y no debe declarar
  // aterrizaje. Si no hay BME válido, queda el MPU + giroscopio.
  if (alt_valida) {
    uint32_t ahora = millis();
    if (t_prev_land_ms != 0 && ahora > t_prev_land_ms) {
      float dt = (ahora - t_prev_land_ms) / 1000.0f;
      float vs = fabsf(alt - alt_prev_land) / dt;
      n_alt_quieta = (vs <= LANDING_ALT_STABLE_MPS)
                         ? n_alt_quieta + 1 : 0;
    }
    alt_prev_land = alt;
    t_prev_land_ms = ahora;
    alt_quieta = n_alt_quieta >= LANDING_ALT_STABLE_SAMPLES;
  }

  float desvio = fabsf(amag - 9.81f);
  // Un movimiento suave puede mantener |a| ~ 1g; si hay giro, no es quietud.
  bool mpu_quieto = (desvio < umbral) && (gmag < LANDING_GYRO_MAX_RAD_S);
  n_quieto_desc = (mpu_quieto && alt_quieta)
                      ? n_quieto_desc + 1 : 0;
  if (n_quieto_desc >= objetivo) {
    emitir_evento("ATERRIZAJE");
    cambiar_fase(FASE_ATERRIZADO);
    t_aterrizaje_ms = millis();
    n_quieto_desc = 0;
    apagar_carga_aterrizaje();
  }
}

static void apagar_post_aterrizaje() {
#if !AUTO_OFF_AFTER_LANDING
  // Sin corte automático: se apaga con ABORTAR.
  return;
#elif TIENE_VE && LANDING_CUT_VE
  if (fase != FASE_ATERRIZADO || t_aterrizaje_ms == 0) return;
  // El TEST es de banco: no apagar solo después de un aterrizaje simulado.
  // El operador decide cuándo cortar con ABORTAR.
  if (modo == MODO_TEST) return;
  if ((millis() - t_aterrizaje_ms) < PI_OFF_AFTER_LANDING_MS) return;
  ve_power(false);
#if TIENE_PI_PIN
  pi_power(false);
#endif
  carga_on = false;
  sensores_armados = false;
  bme_ok = false;
  mpu_ok = false;
  telemetria_pre = false;
#if GPS_MODO
  gps_uart_ok = false;
#endif
  t_aterrizaje_ms = 0;
  Serial.println("# POWER Ve/Pi OFF (post-aterrizaje)");
#endif
}

// Fuente de energía: pin de VBUS si existe; si no, USB CDC (Serial) y, como
// último recurso, el código de VBAT (vbat_ok). Así la UI no muestra batería
// falsa conectada por USB.
static bool usb_conectado() {
#if TIENE_USB_DETECT
  int nivel = digitalRead(USB_DETECT_PIN);
#if USB_DETECT_ACTIVO_ALTO
  return nivel == HIGH;
#else
  return nivel == LOW;
#endif
#elif defined(ARDUINO_USB_CDC_ON_BOOT) && ARDUINO_USB_CDC_ON_BOOT
  // Heltec V3 con USB nativo: el CDC sólo está "conectado" si hay host USB.
  return (bool)Serial;
#else
  return false;
#endif
}

static void emitir_power() {
#if VBAT_MODO
  vbat_v = vbat_leer(vbat_ctrl_high);
  bool bat_ok = vbat_ok;
  float v = vbat_v;
#else
  bool bat_ok = false;
  float v = 0.0f;
#endif
  const char *src;
  bool usb = usb_conectado();
  // Sin detección de VBUS, el ADC no distingue una batería llena (~4.1 V) de
  // los ~4.07 V que se cuelan desde USB. Para no mostrar una batería falsa,
  // una meseta alta se declara "unknown" y no se publica en el paquete. Si se
  // necesita leer una batería llena, cablear USB_DETECT_PIN o compilar con
  // -DUSB_DETECT_PIN=<gpio>.
  bool bat_plausible = bat_ok && v >= 3.0f && v < 4.0f;
  if (usb) src = "usb";
  else if (bat_plausible) src = "battery";
  else src = "unknown";
  // El paquete LB135 no lleva una fuente: si es USB/unknown, se manda 0 para
  // que el parser/UI no inventen una batería.
  vbat_pkt = (src[0] == 'b' && bat_ok) ? v : 0.0f;
  Serial.print("# POWER source=");
  Serial.print(src);
  Serial.print(" vbat=");
  Serial.println(v, 2);
}

static void power_cada_10s() {
  uint32_t ahora = millis();
  if ((ahora - last_power_ms) < 10000) return;
  last_power_ms = ahora;
  emitir_power();
}

// Comandos de banco por USB-serial y por LoRa desde la estación.
//   MODO TEST | MODO LANZAMIENTO | PREPARAR | ARMAR | ABORTAR | VE ON |
//   VE OFF | BME ON | BME OFF | MPU | SCAN | STATUS | GPS RESET
static void procesar_comando(String cmd) {
  cmd.trim();
  cmd.toUpperCase();
  if (cmd == "VE ON" || cmd == "BME ON") {
    Serial.println("# CMD: Ve/BME ON");
    carga_on_despegue();
    delay(250);
    bme_reintentar();
    #if MISION_AUTONOMA
  if (bme_ok) bme_estabilizar();
#endif
    escanear_i2c();
    emitir_power();
  } else if (cmd == "VE OFF" || cmd == "BME OFF") {
    Serial.println("# CMD: Ve/BME OFF");
    ve_power(false);
    carga_on = false;
    bme_ok = false;
#if GPS_MODO
    gps_uart_ok = false;
#endif
    emitir_power();
  } else if (cmd == "MPU") {
    if (!mpu_ok) {
      Serial.println("# MPU6050: no detectado");
    } else {
      sensors_event_t a, g, t;
      mpu.getEvent(&a, &g, &t);
      Serial.print("# MPU accel: ");
      Serial.print(a.acceleration.x, 2); Serial.print(", ");
      Serial.print(a.acceleration.y, 2); Serial.print(", ");
      Serial.println(a.acceleration.z, 2);
    }
  } else if (cmd == "MODO TEST" || cmd == "TEST") {
    entrar_modo_test();
  } else if (cmd == "MODO LANZAMIENTO" || cmd == "MODO LAUNCH" ||
             cmd == "LANZAMIENTO" || cmd == "LAUNCH") {
    preparar_lanzamiento();
  } else if (cmd == "PREPARAR" || cmd == "PREPARAR LANZAMIENTO") {
    preparar_lanzamiento();
  } else if (cmd == "ARMAR" || cmd == "PREPARAR RAPIDO") {
    armar_lanzamiento_rapido();
  } else if (cmd == "ABORTAR" || cmd == "ABORT") {
    abortar_preparacion();
  } else if (cmd == "GPS RESET") {
#if GPS_MODO
    Serial2.end();
    gps_uart_ok = false;
    gps_ok = false;
    gps_iniciar();
    Serial.println("# CMD: GPS UART reiniciado");
#else
    Serial.println("# CMD: GPS no disponible");
#endif
  } else if (cmd == "PRE ON") {
    telemetria_pre = true;
    ultimo_pre_pkt_ms = 0;
    Serial.println("# CMD: telemetria PRE ON");
  } else if (cmd == "PRE OFF") {
    telemetria_pre = false;
    Serial.println("# CMD: telemetria PRE OFF");
  } else if (cmd == "DESPEGUE") {
    Serial.println("# CMD: forzar despegue");
    iniciar_ascenso();
  } else if (cmd == "APOGEO") {
    if (fase == FASE_ASCENSO) {
      Serial.println("# CMD: forzar apogeo");
      emitir_evento("APOGEO");
      cambiar_fase(FASE_DESCENSO);
      n_quieto_desc = 0;
      t_apogeo_demo_ms = millis();
    } else {
      Serial.println("# CMD: APOGEO ignorado (fase != ASCENSO)");
    }
  } else if (cmd == "ATERRIZAJE") {
    if (fase == FASE_DESCENSO) {
      Serial.println("# CMD: forzar aterrizaje");
      emitir_evento("ATERRIZAJE");
      cambiar_fase(FASE_ATERRIZADO);
      t_aterrizaje_ms = millis();
      n_quieto_desc = 0;
      apagar_carga_aterrizaje();
    } else {
      Serial.println("# CMD: ATERRIZAJE ignorado (fase != DESCENSO)");
    }
  } else if (cmd == "SCAN") {
    escanear_i2c();
  } else if (cmd == "STATUS") {
    Serial.print("# STATUS fase=");
    Serial.print(fase_nombre(fase));
    Serial.print(" mpu=");
    Serial.print(mpu_ok ? 1 : 0);
    Serial.print(" bme=");
    Serial.print(bme_ok ? 1 : 0);
    Serial.print(" ve=");
    Serial.print(carga_on ? 1 : 0);
    Serial.print(" modo=");
    Serial.print(modo_nombre(modo));
    Serial.print(" preparado=");
    Serial.print(preparado ? 1 : 0);
    Serial.print(" preheat=");
    Serial.print(preheat_activo ? 1 : 0);
#if GPS_MODO
    Serial.print(" gps_uart=");
    Serial.print(gps_uart_ok ? 1 : 0);
    Serial.print(" gps_fix=");
    Serial.print(gps_ok ? 1 : 0);
    Serial.print(" sats=");
    Serial.print(gps_sats);
#endif
    Serial.println();
  } else {
    Serial.print("# CMD desconocido: ");
    Serial.println(cmd);
  }
}

static void procesar_comando_serial() {
  if (!Serial.available()) return;
  String cmd = Serial.readStringUntil('\n');
  cmd.trim();
  if (cmd.length() == 0) return;
  procesar_comando(cmd);
  // ACK por USB: permite usar la página con la TX conectada directo, sin RX.
  // El camino LoRa ya manda su propio # ACK desde procesar_comando_lora().
  Serial.print("# ACK ");
  Serial.println(cmd);
}

// Comandos desde la estación: el RX manda "CMD:<comando>" por LoRa. El TX
// escucha una ventana corta sólo antes del despegue; después no se permite
// cambiar de modo en vuelo.
#if LORA_MODO == 1
static String ultimo_cmd_lora;
static uint32_t ultimo_cmd_lora_ms = 0;

static void procesar_comando_lora() {
  if (!lora_ok) return;
  // Escuchar SIEMPRE: ABORTAR debe funcionar en cualquier fase, aunque los
  // comandos de modo (TEST/PREPARAR/ARMAR) sigan restringidos a PRE/ATERRIZADO.
  String cmd;
  // 400 ms cubre el comando corto T/P/A/L del RX. A diferencia de un comando
  // largo, no baja la cadencia de telemetría en PRE.
  int st = lora.receive(cmd, 0, 400);
  if (st == RADIOLIB_ERR_NONE) {
    cmd.trim();
    if (cmd.startsWith("CMD:")) cmd = cmd.substring(4);
    cmd.trim();
    if (cmd == "T") cmd = "MODO TEST";
    else if (cmd == "P") cmd = "PREPARAR";
    else if (cmd == "A") cmd = "ABORTAR";
    else if (cmd == "L") cmd = "MODO LANZAMIENTO";
    if (cmd.length() > 0) {
      bool fase_permite_modo = (fase == FASE_PRE || fase == FASE_ATERRIZADO);
      bool permitido = fase_permite_modo || cmd == "ABORTAR";
      if (!permitido) {
        // Se confirma igual para que la página no quede reintentando sin fin.
        Serial.print("# LORA CMD ignorado en fase ");
        Serial.print(fase_nombre(fase));
        Serial.print(": ");
        Serial.println(cmd);
      } else if (cmd == ultimo_cmd_lora &&
                 (millis() - ultimo_cmd_lora_ms) < 5000) {
        // El RX repite el comando para vencer pérdidas; no reiniciar el
        // precalentamiento tres veces por el mismo botón. La ventana de 5 s
        // cubre los reintentos de la página (espera ACK ~2,5 s + pausa) y el
        // ACK se manda igualmente abajo, aunque el comando se ignore.
        Serial.print("# LORA CMD duplicado ignorado: ");
        Serial.println(cmd);
      } else {
        ultimo_cmd_lora = cmd;
        ultimo_cmd_lora_ms = millis();
        Serial.print("# LORA CMD recibido: ");
        Serial.println(cmd);
        procesar_comando(cmd);
      }
      if (lora_ok) {
        String ack = "# ACK ";
        ack += cmd;
        lora.transmit(ack);
      }
    }
  } else if (st != RADIOLIB_ERR_RX_TIMEOUT) {
    Serial.print("# LORA CMD rx error: ");
    Serial.println(st);
  }
}
#else
static void procesar_comando_lora() {}
#endif

// Bucle rápido pre-despegue: exige UMBRAL_MOV sostenido DESPEGUE_MS para no
// disparar por manipuleo. Se llama sólo mientras la fase es PRE y hay MPU.
static bool chequear_despegue_rapido() {
  if (!mpu_ok) return false;
  sensors_event_t a, g, t;
  // Si la lectura falla, NO interpretar el cero como caída libre: sería un
  // falso despegue. Se ignora la muestra.
  if (!mpu.getEvent(&a, &g, &t)) return false;
  float amag = sqrtf(a.acceleration.x * a.acceleration.x +
                     a.acceleration.y * a.acceleration.y +
                     a.acceleration.z * a.acceleration.z);
  float desvio = fabsf(amag - 9.81f);
  float gmag = sqrtf(g.gyro.x * g.gyro.x +
                     g.gyro.y * g.gyro.y +
                     g.gyro.z * g.gyro.z);
  // TEST: umbral sensible de banco/mano. LANZAMIENTO: aceleración fuerte y
  // giro alto, para no confundir el traslado al pad con el despegue.
  float umbral_acc = (modo == MODO_LAUNCH) ? LAUNCH_ACCEL_MPS2 : UMBRAL_MOV;
  float umbral_gyro = (modo == MODO_LAUNCH) ? LAUNCH_GYRO_RAD_S : GYRO_DESPEGUE_RAD_S;
  bool movimiento = (desvio > umbral_acc) || (gmag > umbral_gyro);
  if (movimiento) {
    if (!moviendo) {
      moviendo = true;
      t_mov_ms = millis();
    }
    if (millis() - t_mov_ms >= DESPEGUE_MS) return true;
  } else {
    moviendo = false;
  }
  return false;
}
#endif  // MISION_AUTONOMA

#if !MISION_AUTONOMA
static bool usb_conectado() { return false; }
#endif

void setup() {
  Serial.begin(115200);
  uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

#if MISION_AUTONOMA
  // Ve/Pi OFF antes de tocar I2C: BME280 y GPS pueden colgar de Ve.
  energia_iniciar();
#endif

  // La RX no tiene BME/MPU: no inicializar Wire en 41/42 antes de la OLED.
  // En ESP32, un segundo Wire.begin() puede no reconfigurar el bus y dejaba
  // la pantalla interna (17/18) sin responder.
#if LORA_MODO != 2
  Wire.begin(PIN_SDA, PIN_SCL);
#if defined(ARDUINO_ARCH_ESP32)
  Wire.setTimeOut(50);   // no dejar que un bus I2C sin respuesta cuelgue el loop
#endif
#if LORA_MODO == 1
  // En la TX los sensores pueden colgar de Ve y estar apagados al arrancar.
  // Escanear 41/42 ahora puede colgarse si el bus está sin alimentar; el
  // parser de comandos tiene que arrancar sí o sí. Se inicializan en
  // preparar_carga_para_modo() y en los reintentos de mpu_mantener().
  Serial.println("# I2C sensores: se inicializan al energizar Ve");
#else
  escanear_i2c();
  if (bme.begin(0x76, &Wire)) {
    bme_ok = true;
    bme_addr = 0x76;
  } else if (bme.begin(0x77, &Wire)) {
    bme_ok = true;
    bme_addr = 0x77;
  }
  #if MISION_AUTONOMA
  if (bme_ok) bme_estabilizar();
#endif

  if (mpu.begin(0x68, &Wire)) {
    mpu_ok = true;
    mpu_addr = 0x68;
  } else if (mpu.begin(0x69, &Wire)) {
    mpu_ok = true;
    mpu_addr = 0x69;
  }

  if (mpu_ok) mpu_calibrar_gyro();
#endif
#endif

#if LORA_MODO != 0 && defined(ARDUINO_ARCH_ESP32)
  lora_iniciar();
#if LORA_MODO == 2
  pinMode(0, INPUT_PULLUP);   // botón PRG/BOOT de la Heltec como botón de modo
  rx_oled_init();
  rx_rearm();
#endif
#endif

#if MISION_AUTONOMA
#if AUTO_START
  // Arranque autónomo: enciende sólo la Pi y deja la telemetría PRE activa.
  // Los sensores cuelgan de Ve y quedan para ARMAR. En TEST no hay auto-apagado;
  // el corte se hace explícitamente con ABORTAR.
  modo = MODO_TEST;
  preparado = false;
  preheat_activo = false;
  telemetria_pre = true;
  // Arranque autónomo deja la Pi/cámara lista; sensores, al ARMAR.
  preparar_carga_para_modo(false);
  t_power_on_ms = millis();
  t_armed_ms = 0;
  ultimo_pre_pkt_ms = 0;
  Serial.println("# AUTO START: Pi/camara ON; sensores al ARMAR");
#endif
  // Sin MPU no hay detección de despegue. MODO TEST / ARMAR encienden Ve y
  // los reintentos periódicos (mpu_mantener/bme_mantener) los detectan.
  if (!mpu_ok) {
    Serial.println("# MPU6050 no disponible al arranque; Ve queda OFF");
    Serial.println("# Usá MODO TEST o ARMAR para energizar y reintentar");
  }
#endif

  Serial.println("# heltec_lb135_uart: emisor v2 listo");
  Serial.print("# BME280: ");
  if (bme_ok) {
    Serial.print("OK en 0x");
    Serial.print(bme_addr, HEX);
    Serial.println(" (p/t/hum REALES, alt desde presion)");
  } else {
#if MISION_AUTONOMA
    if (!carga_on) {
      Serial.println("apagado con Ve hasta el despegue (se reintenta)");
    } else {
      Serial.println("no detectado tras encender Ve -> perfil SIMULADO");
    }
#else
    Serial.println("no detectado -> perfil SIMULADO");
#endif
  }
  Serial.print("# MPU6050: ");
  if (mpu_ok) {
    Serial.print("OK en 0x");
    Serial.print(mpu_addr, HEX);
    Serial.println(" (solo debug por serial, fuera del contrato)");
  } else {
#if MISION_AUTONOMA
    Serial.println("no detectado (sin deteccion de despegue)");
#else
    Serial.println("no detectado");
#endif
  }
#if GPS_MODO
#if MISION_AUTONOMA
  if (!carga_on) {
    Serial.println("# GPS: apagado con Ve hasta el despegue");
  } else if (!gps_uart_ok) {
    gps_iniciar();
  }
#else
  gps_iniciar();
#endif
#else
  Serial.println("# GPS: no hay -> lat/lon SIMULADOS (declarado)");
#endif

#if VBAT_MODO
  vbat_iniciar();
#endif

#if MISION_AUTONOMA
  // Estado inicial visible para el listener/UI aunque todavía no haya paquete.
  emitir_fase();
  emitir_modo();
  emitir_power();
  last_power_ms = millis();
#endif
}

// ── U3: eventos de vuelo con el MPU6050 (modo banco/legacy) ─────────────
// En modo autónomo la máquina de fases de arriba reemplaza a este detector;
// acá se conserva el comportamiento histórico de LORA_MODO==0.
// Máquina de estados con histéresis, evaluada 1×/s (el loop ya es 1 Hz):
//   EN_TIERRA → |a| se aparta de 1g N_MOV muestras seguidas → DESPEGUE
//   EN_VUELO  → |a| vuelve a ~1g N_QUIETO muestras seguidas → ATERRIZAJE
// Los eventos van por líneas debug "# EVENTO ..." (FUERA del contrato de
// radio: ver decisión `mpu-fuera-contrato`); el listener de la Pi las parsea
// y las propaga por uart_state.json → JSONL (`evento_vuelo`).
#if !MISION_AUTONOMA
static bool en_vuelo = false;
static int n_mov = 0, n_quieto = 0;

void chequear_evento_vuelo() {
  if (!mpu_ok) return;
  sensors_event_t a, g, t;
  mpu.getEvent(&a, &g, &t);
  float amag = sqrtf(a.acceleration.x * a.acceleration.x +
                     a.acceleration.y * a.acceleration.y +
                     a.acceleration.z * a.acceleration.z);
  float desvio = fabsf(amag - 9.81f);
  if (!en_vuelo) {
    n_mov = (desvio > UMBRAL_MOV) ? n_mov + 1 : 0;
    if (n_mov >= N_MOV) {
      en_vuelo = true;
      n_quieto = 0;
      Serial.print("# EVENTO DESPEGUE t_ms=");
      Serial.println(millis());
    }
  } else {
    n_quieto = (desvio < UMBRAL_QUIETO) ? n_quieto + 1 : 0;
    if (n_quieto >= N_QUIETO) {
      en_vuelo = false;
      n_mov = 0;
      Serial.print("# EVENTO ATERRIZAJE t_ms=");
      Serial.println(millis());
    }
  }
}
#endif  // !MISION_AUTONOMA

void loop() {
#if LORA_MODO == 2
  // RX de ESTACIÓN: recepción no bloqueante para poder refrescar la OLED y
  // atender el botón/serial. RadioLib deja DIO1 en alto cuando hay un paquete.
  if (!lora_ok) {
    rx_oled_render();
    delay(1000);
    return;
  }
  if (!rx_receive_started) rx_rearm();
  // Si el radio quedó con DIO1 trabado o sin rearmar, reintentar la escucha.
  // No toca la radio si no hay reloj de último paquete todavía.
  uint32_t rx_now = millis();
  if (rx_last_pkt_ms != 0 &&
      (rx_now - rx_last_pkt_ms) > 15000 &&
      (rx_now - rx_last_rearm_ms) > 2000) {
    rx_last_rearm_ms = rx_now;
    rx_rearm();
    Serial.println("# RX rearm watchdog");
  }
  if (digitalRead(LORA_DIO1) == HIGH) {
    String str;
    int st = lora.readData(str);
    rx_receive_started = false;
    if (st == RADIOLIB_ERR_NONE) {
      lora_rx_n++;
      Serial.println(str);               // el PC lo lee como al emisor cableado
      rx_parse_line(str);
      if (lora_rx_n % 10 == 1) {
        Serial.print("# LORA rx=");
        Serial.print(lora_rx_n);
        Serial.print(" rssi=");
        Serial.print(lora.getRSSI());
        Serial.print(" snr=");
        Serial.println(lora.getSNR());
      }
    } else if (st != RADIOLIB_ERR_RX_TIMEOUT) {
      Serial.print("# LORA rx error: ");
      Serial.println(st);
    }
    rx_rearm();
  }
  rx_procesar_serial();
  rx_boton();
  rx_oled_render();
  // Heartbeat de la RX: sirve para comprobar que el puente USB está vivo
  // aunque la TX esté apagada o fuera de alcance.
  if (rx_last_heartbeat_ms == 0 ||
      millis() - rx_last_heartbeat_ms >= 5000) {
    rx_last_heartbeat_ms = millis();
    Serial.print("# RX ALIVE uptime=");
    Serial.print(millis() / 1000UL);
    Serial.print("s pkt=");
    Serial.print(rx_packets);
    Serial.print(" recv=");
    Serial.print(rx_receive_started ? 1 : 0);
    Serial.print(" rssi=");
    Serial.print(rx_rssi);
    Serial.print(" snr=");
    Serial.println(rx_snr, 1);
  }
#else
#if MISION_AUTONOMA
  // Post-aterrizaje: no transmitir más y no seguir leyendo sensores.
  if (fase == FASE_ATERRIZADO) {
    // Escuchar un ABORT/RESET explícito para recuperar el banco sin reiniciar
    // la Heltec. El resto de comandos sigue bloqueado fuera de PRE.
    procesar_comando_serial();
    procesar_comando_lora();
    if (fase != FASE_ATERRIZADO) {
      delay(PRE_LOOP_MS);
      return;
    }
    // Al aterrizar, esperar a que la Pi cierre la última foto y resetear todo
    // como si el operador hubiera presionado ABORTAR: fase PRE, modo TEST,
    // Ve/Pi/sensores OFF y página en APAGADO.
    if (t_aterrizaje_ms != 0 &&
        (millis() - t_aterrizaje_ms) >= PI_OFF_AFTER_LANDING_MS) {
      Serial.println("# ATERRIZAJE: reset automático tipo ABORTAR");
      abortar_preparacion();
      delay(1000);
      return;
    }
    // Si se deshabilita el reset, no cortar la energía automáticamente.
    apagar_post_aterrizaje();
#if LANDING_DEEP_SLEEP_MS > 0
    if (t_aterrizaje_ms != 0 &&
        (millis() - t_aterrizaje_ms) >= LANDING_DEEP_SLEEP_MS) {
      Serial.println("# POWER Heltec deep sleep");
      Serial.flush();
      esp_deep_sleep_start();
    }
#endif
    delay(1000);
    return;
  }
  // Los comandos de banco (DESPEGUE/APOGEO/ATERRIZAJE/STATUS/...) se atienden
  // en todas las fases para poder ensayar la secuencia completa en la mesa.
  procesar_comando_serial();
  // Pre-despegue: bucle rápido (PRE_LOOP_MS). En TEST la carga ya está
  // encendida y el detector es sensible; en LANZAMIENTO no se arma el detector
  // hasta cumplir el precalentamiento. Sin MPU no hay detector: se sigue en PRE
  // con telemetría, sin inventar un despegue.
  if (fase == FASE_PRE) {
    // Seguridad de banco: si la carga quedó encendida por error y no hubo
    // despegue, apagar antes de seguir leyendo sensores o transmitiendo.
    if (chequear_auto_off_prelaunch()) {
      delay(PRE_LOOP_MS);
      return;
    }
    actualizar_preheat();
    // No tocar el I2C de sensores mientras Ve está apagado: un bus sin
    // alimentación puede dejar SDA/SCL en bajo y colgar el escaneo.
    if (carga_on && sensores_armados) mpu_mantener();
    if (carga_on && sensores_armados) bme_mantener();
#if GPS_MODO
    if (carga_on) gps_mantener();
#endif
    bool despego = false;
    if (mpu_ok && preparado) despego = chequear_despegue_rapido();
    if (despego) {
      iniciar_ascenso();
    } else {
      procesar_comando_lora();
      power_cada_10s();
      if (millis() - ultimo_estado_ms >= 5000) {
        ultimo_estado_ms = millis();
        Serial.print("# ESTADO fase=");
        Serial.print(fase_nombre(fase));
        Serial.print(" modo=");
        Serial.print(modo_nombre(modo));
        Serial.print(" preparado=");
        Serial.print(preparado ? 1 : 0);
        Serial.print(" preheat=");
        Serial.print(preheat_activo ? 1 : 0);
        Serial.print(" power=");
        Serial.println((carga_on || pi_switch_on) ? 1 : 0);
        // Repetir el estado completo permite que la página se conecte o se
        // recargue después del boot sin quedarse en "SIN ENLACE".
        emitir_modo();
        emitir_modo_lora();
      }
      if (!telemetria_pre ||
          (millis() - ultimo_pre_pkt_ms) < 1000) {
        delay(PRE_LOOP_MS);
        return;
      }
      // Demo/banco: un paquete por segundo aunque todavía esté en PRE.
      ultimo_pre_pkt_ms = millis();
    }
  }
#endif

  // Cadencia objetivo: 1 paquete/s. Abajo se descuenta lo que tardó el lazo
  // (con LoRa TX `transmit()` bloquea ~0.7 s y un delay fijo de 1 s bajaba el
  // lazo a ~0.5 Hz: medido 2.016 s/paquete el 2026-10-09).
  uint32_t t_loop_ms = millis();
  float t_s = (float)pkt;  // 1 Hz
  float alt, p, temp, hum;

#if GPS_MODO
  gps_mantener();
#endif

  if (bme_ok) {
    p = bme.readPressure() / 100.0f;          // Pa -> hPa
    temp = bme.readTemperature();
    hum = bme.readHumidity();
    // Atmósfera estándar: altitud a partir de la presión real.
    alt = 44330.0f * (1.0f - powf(p / 1013.25f, 0.1903f));
  } else {
    alt = ALT_INICIAL_M - TASA_DESCENSO_M_S * t_s;
    if (alt < 0) {  // fin del descenso simulado: reinicia el perfil
      pkt = 0;
      Serial.println("# perfil reiniciado");
      delay(1000);
      return;
    }
    p = 1013.25f * powf(1.0f - 2.25577e-5f * alt, 5.25588f);
    temp = 20.0f - 0.0065f * alt;
    hum = 55.0f;
  }

#if MISION_AUTONOMA
  if (modo == MODO_LAUNCH) {
    // Vuelo real: apogeo con altitud barométrica real. Si el BME no está
    // disponible, el bloque del MPU más abajo usa el apogeo por quietud como
    // respaldo para no quedarse sin disparar la cámara.
    alt_bme_valida = bme_ok && isfinite(p) && p > 300.0f && p < 1100.0f;
    actualizar_apogeo(alt, alt_bme_valida);
  }
#endif

  // Mezcla de terreno: con sensor real queda estática (altitud de escritorio);
  // sin sensor sigue el descenso simulado.
  float f = 1.0f - alt / ALT_INICIAL_M;
  if (f < 0.0f) f = 0.0f;
  if (f > 1.0f) f = 1.0f;
  float veg = 78.0f - 66.0f * f;
  float bui = 1.0f + 54.0f * f;
  float wat = 6.0f - 4.0f * f;
  float bare = 12.0f + 8.0f * f;
  float oth = 3.0f + 8.0f * f;
  int dom = 0;
  float mx = veg;
  const float vals[5] = {veg, bui, wat, bare, oth};
  for (int i = 1; i < 5; i++) {
    if (vals[i] > mx) {
      mx = vals[i];
      dom = i;
    }
  }
  float usi = bui / (veg > 0.1f ? veg : 0.1f);
  float gvi = (veg - bare) / (veg + bare > 1.0f ? veg + bare : 1.0f);

  float lat, lon;
  int gps_fix_flag = 0;
#if GPS_MODO
  // Fix real si es fresco (<5 s); si no, perfil simulado declarado.
  bool gps_fresco = gps_ok && (millis() - gps_ms) < 5000;
  gps_fix_flag = gps_fresco ? 1 : 0;
  if (gps_fresco) {
    lat = gps_lat;
    lon = gps_lon;
  } else {
    lat = LAT_BASE - (DERIVA_LAT_M_S * t_s) / 111320.0f;
    lon = LON_BASE + (DERIVA_LON_M_S * t_s) / (111320.0f * 0.82f);
  }
  if (pkt % 30 == 0) {
    Serial.print("# GPS fix=");
    Serial.print(gps_fresco ? 1 : 0);
    Serial.print(" sats=");
    Serial.print(gps_sats);
    Serial.print(" n=");
    Serial.print(gps_fix_n);
    if (gps_fresco) {
      Serial.print(" lat=");
      Serial.print(lat, 5);
      Serial.print(" lon=");
      Serial.print(lon, 5);
    }
    Serial.println();
  }
#else
  lat = LAT_BASE - (DERIVA_LAT_M_S * t_s) / 111320.0f;
  lon = LON_BASE + (DERIVA_LON_M_S * t_s) / (111320.0f * 0.82f);
#endif
#if VBAT_MODO
  // Cada 10 s (no 30): el pre-vuelo escucha ~12 s y así siempre la captura.
  if (pkt % 10 == 0) {
    vbat_v = vbat_leer(vbat_ctrl_high);
    vbat_pkt = (vbat_ok && !usb_conectado()
                && vbat_v >= 3.0f && vbat_v < 4.0f) ? vbat_v : 0.0f;
    Serial.print("# VBAT ");
    Serial.print(vbat_v, 2);
    Serial.println(" V");
  }
#endif

  char euler_s[32] = "0.0,0.0,0.0";  // roll,pitch,yaw default
  
  // Leer MPU6050 si está disponible (gyro + acelerómetro)
  float gx_local = 0.0f, gy_local = 0.0f, gz_local = 0.0f;
  float roll = 0.0f, pitch = 0.0f, yaw = 0.0f;
#if MISION_AUTONOMA
  if (!mpu_ok && fase == FASE_DESCENSO && !aviso_sin_mpu_desc) {
    aviso_sin_mpu_desc = true;
    Serial.println("# ATERRIZAJE: sin MPU6050, no se puede detectar");
  }
#endif
  if (mpu_ok) {
    sensors_event_t a, g, t;
    mpu.getEvent(&a, &g, &t);
    // Adafruit_MPU6050 entrega el giroscopio en rad/s; el contrato LB135 lo
    // documenta en deg/s. Convertir aca evita que la estacion y el yaw
    // interpreten un valor 57.3 veces menor.
    gx_local = (g.gyro.x - gyro_bias_x) * 180.0f / PI;
    gy_local = (g.gyro.y - gyro_bias_y) * 180.0f / PI;
    gz_local = (g.gyro.z - gyro_bias_z) * 180.0f / PI;
    // Euler desde acelerómetro (pitch/roll cuando hay poca aceleración lineal)
    float amag = sqrtf(a.acceleration.x * a.acceleration.x +
                       a.acceleration.y * a.acceleration.y +
                       a.acceleration.z * a.acceleration.z);
#if MISION_AUTONOMA
    float gmag = sqrtf(g.gyro.x * g.gyro.x +
                       g.gyro.y * g.gyro.y +
                       g.gyro.z * g.gyro.z);
    if (modo == MODO_TEST || (modo == MODO_LAUNCH && !alt_bme_valida)) {
      actualizar_apogeo_mpu(amag, gmag);
    }
    if (fase == FASE_DESCENSO) {
      chequear_aterrizaje(amag, alt, alt_bme_valida, gmag);
    }
#endif
    if (fabsf(amag - 9.81f) < 2.0f) { // poca aceleración lineal
      // Normalizar por |a| (no por 9.81 fijo) y filtrar: si el CanSat se
      // mueve, el acelerometro deja de ser una referencia de actitud valida.
      float den = sqrtf(a.acceleration.y * a.acceleration.y +
                        a.acceleration.z * a.acceleration.z);
      float pitch_acc = atan2f(-a.acceleration.x, den) * 180.0f / PI;
      float roll_acc = atan2f(a.acceleration.y, a.acceleration.z) * 180.0f / PI;
      if (!att_init) {
        roll_filt = roll_acc;
        pitch_filt = pitch_acc;
        att_init = true;
      } else {
        roll_filt = 0.85f * roll_filt + 0.15f * roll_acc;
        pitch_filt = 0.85f * pitch_filt + 0.15f * pitch_acc;
      }
    }
    roll = roll_filt;
    pitch = pitch_filt;
    // Yaw desde gyro Z: integrar velocidad angular a lo del tiempo.
    // El loop corre ~1 Hz, así que dt ≈ 1.0s. Para precisión real se
    // requiere medir delta_ms = millis() - last_loop_ms en cada iteración.
    if (last_att_ms) {
      float dt = (millis() - last_att_ms) / 1000.0f;
      if (fabsf(gz_local) >= 0.4f && dt > 0.0f && dt < 5.0f) {
        yaw_accum += gz_local * dt;
      } // gyro en °/s
    }
    last_att_ms = millis();
    // Envolver a [-180, 180): antes quedaba en (-360, 360) y la estacion
    // mostraba yaw=-300, que no es un angulo fisico.
    yaw_accum = fmodf(yaw_accum + 180.0f, 360.0f) - 180.0f;
    yaw = yaw_accum;
    snprintf(euler_s, sizeof(euler_s), "%.1f,%.1f,%.1f", roll, pitch, yaw);
  }

#if MISION_AUTONOMA
  // Seguridad: si BME y MPU no detectaron el apogeo, usar el tiempo de
  // referencia del vector (7,72 s) y forzar el descenso a los 8 s.
  chequear_apogeo_por_tiempo();
  // Fase vigente en cada paquete (1 Hz) + fuente de energía cada ~10 s.
  emitir_fase();
  power_cada_10s();
#endif

  char body[220];
  snprintf(body, sizeof(body),
           "LB135,2,%lu,%07.1f,%06.1f,%06.1f,%05.1f,"
           "%5.1f,%5.1f,%5.1f,%5.1f,%5.1f,"
           "%d,%6.2f,%+6.3f,%d,%d,%d,%d,"
           "%5.1f,%.5f,%.5f,%4.1f,%+.2f,%+.2f,%+.2f,%s,%.2f,%d",
           (unsigned long)pkt, t_s, alt, p, temp, veg, bui, wat, bare, oth,
           dom, usi, gvi, 0, 0, 0, 0, 0.0f, lat, lon, hum,
           gx_local, gy_local, gz_local, euler_s, vbat_pkt, gps_fix_flag);
  char cs[4];
  checksum_hex(body, cs);
  Serial.print('$');
  Serial.print(body);
  Serial.print('*');
  Serial.println(cs);

#if LORA_MODO == 1
  // TX de vuelo: la MISMA línea LB135 viaja por LoRa (el contrato no cambia).
  if (lora_ok) {
    char linea[220];
    snprintf(linea, sizeof(linea), "$%s*%s", body, cs);
    int st = lora.transmit(linea);
    if (st == RADIOLIB_ERR_NONE) {
      lora_tx_n++;
      if (pkt % 10 == 0) {
        Serial.print("# LORA tx=");
        Serial.print(lora_tx_n);
        Serial.print(" rssi=");
        Serial.println(lora.getRSSI());
      }
    } else {
      Serial.print("# LORA tx error: ");
      Serial.println(st);
    }
#if MISION_AUTONOMA
    // La fase también viaja por LoRa (fuera del contrato LB135) para que la
    // estación no tenga que adivinarla desde la última misión guardada.
    // Cada 5 paquetes: suficiente para la guía visual y poco tiempo de aire.
    if (lora_ok && (pkt % 5) == 0) {
      char fase_line[24];
      snprintf(fase_line, sizeof(fase_line), "# FASE %s", fase_nombre(fase));
      lora.transmit(fase_line);
    }
#if GPS_MODO
    // Diagnóstico GPS para la OLED del RX (fix + satélites), cada 10 s.
    if (lora_ok && (pkt % 10) == 0) {
      char gps_line[40];
      snprintf(gps_line, sizeof(gps_line), "# GPS fix=%d sats=%u",
               gps_fix_flag, (unsigned)gps_sats);
      lora.transmit(gps_line);
    }
#endif
#endif
  }
#endif

  // MPU6050: eventos de vuelo (U3) cada segundo + debug cada 5 paquetes.
  // Todo por serial, fuera del contrato de radio.
#if !MISION_AUTONOMA
  chequear_evento_vuelo();
#endif
  if (mpu_ok && (pkt % 5) == 0) {
    sensors_event_t a, g, t;
    mpu.getEvent(&a, &g, &t);
    Serial.print("# MPU6050 accel (m/s2): ");
    Serial.print(a.acceleration.x, 2);
    Serial.print(", ");
    Serial.print(a.acceleration.y, 2);
    Serial.print(", ");
    Serial.print(a.acceleration.z, 2);
#if MISION_AUTONOMA
    Serial.print(" | fase=");
    Serial.println(fase_nombre(fase));
#else
    Serial.print(" | en_vuelo=");
    Serial.println(en_vuelo ? 1 : 0);
#endif
  }

  pkt++;
  // Delay compensado: sólo duerme lo que falta para el segundo; si el lazo ya
  // tardó ≥1 s (p. ej. transmit lento), no agrega espera.
  uint32_t ciclo_ms = millis() - t_loop_ms;
  delay(ciclo_ms < 1000 ? 1000 - ciclo_ms : 0);
#endif  // LORA_MODO != 2
}
