/*
 * Control manual GPIO4 -> BC547 -> IRF9540N -> 5 V Raspberry.
 *
 * Arranca SIEMPRE con GPIO4 en LOW. No se activa nada hasta que el operador
 * toca "ENCENDER" en la interfaz web.
 *
 * La Heltec crea una red WiFi propia:
 *   SSID:     CANSAT-POWER
 *   Password: cansat1234
 *   URL:      http://192.168.4.1
 *
 * La Raspberry debe estar desconectada durante el flasheo. Se puede conectar
 * después, con el MOSFET apagado.
 */
#include <Arduino.h>
#include <WiFi.h>
#include <WebServer.h>

constexpr uint8_t POWER_GPIO = 4;
constexpr char AP_SSID[] = "CANSAT-POWER";
constexpr char AP_PASS[] = "cansat1234";

WebServer server(80);
bool powerOn = false;

const char PAGE[] PROGMEM = R"HTML(
<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CANSAT · Encendido Pi</title>
<style>
  :root { color-scheme: dark; --bg:#071116; --panel:#0d1a21; --line:#263a40;
          --ink:#edf7f4; --muted:#91a9aa; --on:#70e4b0; --off:#ff6b76; }
  * { box-sizing:border-box; }
  body { margin:0; min-height:100vh; display:grid; place-items:center;
         font-family:ui-sans-serif,system-ui,sans-serif; color:var(--ink);
         background:radial-gradient(80% 60% at 50% 0%,#102a28,var(--bg)); }
  main { width:min(92vw,520px); padding:28px; border:1px solid var(--line);
         border-radius:20px; background:rgba(13,26,33,.94);
         box-shadow:0 24px 70px -35px #000; }
  h1 { margin:0 0 6px; font-size:24px; letter-spacing:-.03em; }
  p { color:var(--muted); margin:0 0 24px; line-height:1.5; }
  .estado { display:flex; align-items:center; gap:12px; padding:18px;
            border:1px solid var(--line); border-radius:14px; background:#08151a; }
  .dot { width:12px; height:12px; border-radius:50%; background:var(--off);
         box-shadow:0 0 16px var(--off); }
  .dot.on { background:var(--on); box-shadow:0 0 16px var(--on); }
  .estado strong { font-size:22px; letter-spacing:.02em; }
  .acciones { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:18px; }
  button { border:1px solid var(--line); border-radius:12px; padding:16px;
           font:700 15px/1 ui-sans-serif,system-ui,sans-serif; cursor:pointer;
           color:var(--ink); background:#13252b; }
  button.on { background:var(--on); color:#06110b; border-color:var(--on); }
  button.off { background:#2a151a; color:#ffb3ba; border-color:#6b2c35; }
  button:disabled { opacity:.45; cursor:wait; }
  code { color:var(--on); }
  footer { margin-top:18px; color:var(--muted); font-size:11px; line-height:1.5; }
</style>
</head>
<body>
<main>
  <h1>Control de Raspberry</h1>
  <p>GPIO4 controla el MOSFET. La Pi debe estar conectada del lado de 5 V y
     con GND común. No conectes el USB de la PC al mismo tiempo.</p>
  <div class="estado">
    <span id="dot" class="dot"></span>
    <span>Estado: <strong id="estado">LOW / APAGADA</strong></span>
  </div>
  <div class="acciones">
    <button id="btnOn" class="on" type="button">ENCENDER</button>
    <button id="btnOff" class="off" type="button">APAGAR</button>
  </div>
  <footer>
    Red: <code>CANSAT-POWER</code> · clave <code>cansat1234</code><br>
    Esta interfaz es de banco. No usar en vuelo.
  </footer>
</main>
<script>
  const estado = document.getElementById('estado');
  const dot = document.getElementById('dot');
  const btnOn = document.getElementById('btnOn');
  const btnOff = document.getElementById('btnOff');

  function pintar(on) {
    estado.textContent = on ? 'HIGH / ENCENDIDA' : 'LOW / APAGADA';
    dot.classList.toggle('on', on);
    btnOn.disabled = on;
    btnOff.disabled = !on;
  }

  async function actualizar() {
    try {
      const r = await fetch('/status', {cache:'no-store'});
      const j = await r.json();
      pintar(!!j.on);
    } catch (e) {
      estado.textContent = 'SIN CONEXIÓN';
    }
  }

  async function cambiar(on) {
    btnOn.disabled = true;
    btnOff.disabled = true;
    try {
      await fetch(on ? '/on' : '/off', {method:'POST'});
    } finally {
      await actualizar();
    }
  }

  btnOn.addEventListener('click', () => cambiar(true));
  btnOff.addEventListener('click', () => cambiar(false));
  actualizar();
  setInterval(actualizar, 2000);
</script>
</body>
</html>
)HTML";

void setPower(bool on, const char *origen) {
  powerOn = on;
  digitalWrite(POWER_GPIO, on ? HIGH : LOW);
  Serial.print("[POWER] GPIO4=");
  Serial.print(on ? "HIGH" : "LOW");
  Serial.print(" | Pi=");
  Serial.print(on ? "ON" : "OFF");
  Serial.print(" | origen=");
  Serial.println(origen);
}

void sendJson() {
  String body = "{\"ok\":true,\"on\":";
  body += powerOn ? "true" : "false";
  body += ",\"gpio4\":\"";
  body += powerOn ? "HIGH" : "LOW";
  body += "\"}";
  server.send(200, "application/json", body);
}

void setup() {
  // Seguridad: LOW antes de cualquier otra cosa.
  pinMode(POWER_GPIO, OUTPUT);
  digitalWrite(POWER_GPIO, LOW);
  powerOn = false;

  Serial.begin(115200);
  delay(150);

  Serial.println();
  Serial.println("=== CANSAT GPIO4 WEB TEST ===");
  Serial.println("GPIO4 arranca en LOW (Raspberry apagada).");
  Serial.println("No conectar USB de PC y MOSFET al mismo tiempo.");
  Serial.println("Raspberry Pi debe estar desconectada hasta la prueba.");

  WiFi.mode(WIFI_AP);
  WiFi.softAP(AP_SSID, AP_PASS);
  Serial.print("[WIFI] SSID=");
  Serial.print(AP_SSID);
  Serial.print(" IP=");
  Serial.println(WiFi.softAPIP());

  server.on("/", HTTP_GET, []() {
    server.send_P(200, "text/html; charset=utf-8", PAGE);
  });
  server.on("/status", HTTP_GET, sendJson);
  server.on("/on", HTTP_POST, []() {
    setPower(true, "web");
    sendJson();
  });
  server.on("/off", HTTP_POST, []() {
    setPower(false, "web");
    sendJson();
  });
  server.onNotFound([]() {
    server.send(404, "text/plain", "No encontrado");
  });
  server.begin();

  Serial.println("[WEB] http://192.168.4.1");
  Serial.println("[WEB] Botones ENCENDER / APAGAR activos.");
  setPower(false, "boot");
}

void loop() {
  server.handleClient();

  // Fallback por monitor serial: ON / OFF.
  if (Serial.available()) {
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    cmd.toUpperCase();
    if (cmd == "ON" || cmd == "ENCENDER") {
      setPower(true, "serial");
    } else if (cmd == "OFF" || cmd == "APAGAR") {
      setPower(false, "serial");
    } else if (cmd == "STATUS") {
      Serial.print("[STATUS] GPIO4=");
      Serial.println(powerOn ? "HIGH" : "LOW");
    }
  }
}
