"""Visor web de telemetria LoRa en vivo para la expo (solo stdlib).

Lee del puerto USB de la RX Heltec las lineas que re-emite el receptor:

  ``$LB135,2,...``                 paquete de mision (contrato v2)
  ``# LORA rx=12 rssi=-61 snr=7``  enlace de radio
  ``# VBAT 3.87 V``                bateria de la estacion
  ``# EVENTO DESPEGUE t_ms=...``   eventos del MPU6050

El parseo NO se duplica: usa :mod:`cansat.protocol`, la fuente unica del
contrato LB135. El dashboard hace polling JSON cada segundo (sin Flask, sin
WebSocket) y sirve en ``http://localhost:8765``.

Uso (en la PC de la estacion, con la RX por USB)::

    python pi/web_telemetry.py --com auto
    python pi/web_telemetry.py --com COM5 --port 9000
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# El script vive en pi/: agregar la raiz del repo para importar `cansat`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cansat import protocol as PROTO  # noqa: E402

MAX_HISTORIAL = 2000


class Estado:
    """Estado compartido entre el lector serial y los handlers HTTP."""

    def __init__(self, puerto: str, baud: int) -> None:
        self.puerto = puerto
        self.baud = baud
        self.lock = threading.Lock()
        self.ultimo: dict | None = None
        self.ultimo_mono = 0.0
        self.historial: list[dict] = []
        self.vbat: float | None = None
        self.vbat_src: str | None = None
        self.fase: str | None = None
        self.lora: dict | None = None
        self.evento: dict | None = None
        self.conectado = False
        self.error: str | None = None
        self.lineas = 0
        self.n = 0
        # Modo/preparación que el TX manda por LoRa (# MODO ...).
        self.modo: str | None = None
        self.preparado: int | None = None
        self.preheat: int | None = None
        self.listo: int | None = None
        # 1 = GPS/BME/MPU inicializados y detector armado; 0 = sólo Pi o apagado.
        self.sensores: int | None = None
        # 1 = switch de 5 V de la Pi encendido según el TX.
        self.pi_power: int | None = None
        # 1 = Pi o Ve energizados, 0 = apagado por comando o por timeout.
        self.power: int | None = None
        # Último ACK de comando que devolvió la TX por LoRa. Se usa para
        # medir la latencia real y no confundir un estado viejo con una
        # confirmación.
        self.ack: str | None = None
        self.ack_n = 0
        self.ack_mono = 0.0
        # Puerto abierto por serial_reader; lo usa POST /command para hablarle
        # al RX (que a su vez lo repite por LoRa al TX).
        self.serial = None
        self.serial_lock = threading.Lock()

    # -- Lector serial -------------------------------------------------
    def agregar(self, linea: str) -> bool:
        """Procesa una linea cruda. Devuelve True si era un paquete LB135."""
        linea = linea.strip()
        if not linea:
            return False

        with self.lock:
            self.lineas += 1

        if linea.startswith("# MODO"):
            # # MODO LANZAMIENTO prep=0 heat=1 listo=0 sens=0 power=1 pi=1
            with self.lock:
                self.modo = "LANZAMIENTO" if "LANZAMIENTO" in linea else "TEST"
                # La TX por USB usa nombres largos (preparado/preheat); la RX
                # re-emite el formato corto (prep/heat). Aceptar ambos.
                self.preparado = 1 if ("prep=1" in linea or
                                       "preparado=1" in linea) else 0
                self.preheat = 1 if ("heat=1" in linea or
                                     "preheat=1" in linea) else 0
                self.listo = 1 if "listo=1" in linea else 0
                if "sens=1" in linea or "sensores=1" in linea:
                    self.sensores = 1
                elif "sens=0" in linea or "sensores=0" in linea:
                    self.sensores = 0
                else:
                    self.sensores = None
                if "power=1" in linea:
                    self.power = 1
                elif "power=0" in linea:
                    self.power = 0
                else:
                    self.power = None
                if "pi=1" in linea:
                    self.pi_power = 1
                elif "pi=0" in linea:
                    self.pi_power = 0
                else:
                    self.pi_power = None
            return False

        if linea.startswith("# ACK"):
            with self.lock:
                self.ack = linea[5:].strip()
                self.ack_n += 1
                self.ack_mono = time.monotonic()
            return False

        fase = PROTO.parse_fase(linea)
        if fase is not None:
            with self.lock:
                self.fase = fase
            return False

        power = PROTO.parse_power(linea)
        if power is not None:
            with self.lock:
                self.vbat_src = power.get("source")
                if self.vbat_src == "usb":
                    self.vbat = None
                elif power.get("vbat") is not None:
                    self.vbat = power["vbat"]
            return False

        vbat = PROTO.parse_vbat(linea)
        if vbat is not None:
            with self.lock:
                self.vbat = vbat["v"]
            return False

        lora = PROTO.parse_lora_dbg(linea)
        if lora is not None:
            with self.lock:
                self.lora = lora
            return False

        evento = PROTO.parse_event(linea)
        if evento is not None:
            evento["rx_wall"] = time.strftime("%H:%M:%S")
            with self.lock:
                self.evento = evento
            return False

        pkt = PROTO.parse(linea)
        if pkt is None or pkt.checksum_ok is False:
            return False

        datos = {k: v for k, v in vars(pkt).items() if k != "raw"}
        with self.lock:
            self.n += 1
            datos["n"] = self.n
            datos["vbat"] = self.vbat
            datos["rssi"] = (self.lora or {}).get("rssi")
            datos["snr"] = (self.lora or {}).get("snr")
            datos["rx_wall"] = time.strftime("%H:%M:%S")
            self.ultimo = datos
            self.ultimo_mono = time.monotonic()
            self.historial.append(datos)
            if len(self.historial) > MAX_HISTORIAL:
                del self.historial[:-MAX_HISTORIAL]
        return True

    # -- Consultas para HTTP -------------------------------------------
    def snapshot(self) -> dict | None:
        with self.lock:
            if not self.ultimo:
                return None
            datos = dict(self.ultimo)
            # RSSI/SNR y VBAT son lineas debug que pueden llegar despues del
            # paquete: el panel muestra siempre el ultimo valor conocido.
            if self.lora:
                for clave in ("rssi", "snr"):
                    if clave in self.lora:
                        datos[clave] = self.lora[clave]
            # Preferir el VBAT que viene en el paquete (firmware nuevo); si no
            # vino, usar la ultima linea debug "# VBAT ...". Si el firmware
            # declara USB, no mostrar una batería que no existe.
            if self.vbat_src in ("usb", "unknown"):
                datos["vbat"] = None
            # No usar el "# VBAT" del RX como si fuera la batería del TX: en
            # el enlace LoRa ese debug es de la placa receptora. El voltaje de
            # vuelo sólo vale si viene dentro del paquete LB135.
            datos["vbat_src"] = self.vbat_src
            datos["fase"] = self.fase
            datos["modo"] = self.modo
            datos["preparado"] = self.preparado
            datos["preheat"] = self.preheat
            datos["listo"] = self.listo
            datos["sensores"] = self.sensores
            datos["power"] = self.power
            datos["pi_power"] = self.pi_power
            datos["age_s"] = max(0.0, time.monotonic() - self.ultimo_mono)
            return datos

    def desde(self, n: int, limite: int = 100) -> list[dict]:
        with self.lock:
            return [dict(p) for p in self.historial if p["n"] > n][-limite:]

    def status(self) -> dict:
        with self.lock:
            ult = self.ultimo
            return {
                "ok": True,
                "port": self.puerto,
                "baud": self.baud,
                "connected": self.conectado,
                "error": self.error,
                "has_data": ult is not None,
                "pkt": ult["pkt"] if ult else None,
                "gps_fix": ult.get("gps_fix") if ult else None,
                "rssi": (self.lora or {}).get("rssi", ult["rssi"] if ult else None),
                "snr": (self.lora or {}).get("snr", ult["snr"] if ult else None),
                "vbat": (None if self.vbat_src in ("usb", "unknown")
                         else (ult.get("vbat") if ult else None)),
                "vbat_src": self.vbat_src,
                "fase": self.fase,
                "modo": self.modo,
                "preparado": self.preparado,
                "preheat": self.preheat,
                "listo": self.listo,
                "sensores": self.sensores,
                "power": self.power,
                "pi_power": self.pi_power,
                "ack": self.ack,
                "ack_n": self.ack_n,
                "ack_age_s": (max(0.0, time.monotonic() - self.ack_mono)
                              if self.ack_mono else None),
                "age_s": (max(0.0, time.monotonic() - self.ultimo_mono)
                          if ult is not None else None),
                "count": len(self.historial),
                "lineas": self.lineas,
                "evento": self.evento,
            }

    def marcar_conexion(self, conectado: bool, error: str | None = None) -> None:
        with self.lock:
            self.conectado = conectado
            self.error = error

    def enviar_comando(self, cmd: str) -> tuple[bool, str]:
        """Escribe un comando al RX por USB; el RX lo repite por LoRa al TX."""
        with self.serial_lock:
            ser = self.serial
            if ser is None:
                return False, "puerto serie no abierto"
            try:
                ser.write((cmd.strip() + "\n").encode("utf-8"))
                ser.flush()
                return True, "enviado"
            except Exception as exc:  # puerto desconectado a mitad de escritura
                return False, str(exc)


def _elegir_puerto(preferido: str) -> str:
    """Devuelve el COM explicito o autodetecta el que emite LB135."""
    if preferido and preferido.lower() != "auto":
        return preferido
    import serial
    from serial.tools import list_ports

    puertos = list(list_ports.comports())
    if not puertos:
        raise RuntimeError("no hay puertos serie; conecta la RX Heltec por USB")

    # Preferir CP210x, pero probar brevemente cada uno: hay varias placas
    # Heltec con el mismo chip y no queremos engancharnos al COM equivocado.
    def score(p) -> int:
        txt = f"{p.description} {p.manufacturer} {p.hwid}".lower()
        return 2 if ("cp210" in txt or "silicon labs" in txt) else 1
    candidatos = sorted(puertos, key=score, reverse=True)
    for p in candidatos:
        try:
            with serial.Serial(p.device, PROTO.BAUD, timeout=0.25,
                               dsrdtr=False, rtscts=False) as ser:
                try:
                    ser.dtr = False
                    ser.rts = False
                except (AttributeError, OSError):
                    pass
                fin = time.time() + 1.5
                while time.time() < fin:
                    linea = ser.readline().decode("utf-8", "replace")
                    if "$LB135" in linea or "# LORA" in linea:
                        return p.device
        except Exception:
            continue
    return candidatos[0].device


def serial_reader(estado: Estado) -> None:
    """Lee el puerto de la RX y reconecta solo si se desconecta."""
    try:
        import serial
    except ImportError:
        estado.marcar_conexion(False, "pyserial no instalado (pip install pyserial)")
        print("[SERIAL] pyserial no instalado: pip install pyserial")
        return

    auto = estado.puerto.lower() == "auto"
    while True:
        try:
            puerto = _elegir_puerto("auto" if auto else estado.puerto)
            estado.puerto = puerto
            with serial.Serial(puerto, estado.baud, timeout=1,
                               dsrdtr=False, rtscts=False) as ser:
                # CP210x: DTR/RTS también están cableados al auto-reset del
                # ESP32. En esta RX, DTR=True la deja retenida en reset y no
                # sale ninguna línea; dejarlos en False permite leer el UART.
                try:
                    ser.dtr = False
                    ser.rts = False
                except (AttributeError, OSError):
                    pass
                with estado.serial_lock:
                    estado.serial = ser
                estado.marcar_conexion(True)
                print(f"[SERIAL] {puerto} @ {estado.baud} abierto")
                ultimo_dato = time.time()
                while True:
                    crudo = ser.readline()
                    if not crudo:
                        # Si el puerto desaparece o la RX se queda muda, cerrar
                        # y reescanear. Sin esto, "auto" quedaba pegado a un
                        # COM viejo aunque la RX se reconectara en otro.
                        if time.time() - ultimo_dato > 10.0:
                            raise TimeoutError("sin datos durante 10 s; reescaneando")
                        continue
                    ultimo_dato = time.time()
                    estado.agregar(crudo.decode("utf-8", "replace"))
        except Exception as exc:  # puerto ausente/desconectado: reintentar
            with estado.serial_lock:
                estado.serial = None
            estado.marcar_conexion(False, str(exc))
            print(f"[SERIAL] {estado.puerto}: {exc} (reintento en 2 s)")
            time.sleep(2)


class TelemetryHandler(BaseHTTPRequestHandler):
    """Sirve el dashboard y la API JSON."""

    estado: Estado  # lo asigna main()

    def log_message(self, fmt, *args) -> None:
        pass  # silencio: la consola muestra solo lo del serial

    def _send(self, codigo: int, cuerpo: bytes, ctype: str) -> None:
        self.send_response(codigo)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, datos: dict, codigo: int = 200) -> None:
        cuerpo = json.dumps(datos, ensure_ascii=False, default=str).encode("utf-8")
        self._send(codigo, cuerpo, "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 (API de BaseHTTPRequestHandler)
        url = urlsplit(self.path)
        ruta = url.path
        query = parse_qs(url.query)

        if ruta in ("/", "/index.html"):
            self._send(200, HTML.encode("utf-8"), "text/html; charset=utf-8")
            return

        if ruta == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return

        if ruta == "/telemetry":
            self._json({"ok": True, "data": self.estado.snapshot()})
            return

        if ruta == "/history":
            try:
                desde = int(query.get("from", ["0"])[0])
            except (ValueError, TypeError):
                desde = 0
            historia = self.estado.desde(desde)
            self._json({"ok": True, "history": historia, "count": len(historia)})
            return

        if ruta == "/status":
            self._json(self.estado.status())
            return

        if ruta == "/gps-map":
            ult = self.estado.snapshot()
            if ult and (ult.get("lat") or ult.get("lon")):
                self._json({
                    "type": "Feature",
                    "geometry": {
                        "type": "Point",
                        "coordinates": [ult["lon"], ult["lat"]],
                    },
                    "properties": {
                        "pkt": ult["pkt"],
                        "alt": ult.get("alt_m"),
                        "rssi": ult.get("rssi"),
                        "vbat": ult.get("vbat"),
                        "time": ult.get("rx_wall"),
                    },
                })
            else:
                self._json({"error": "sin fix GPS"}, 404)
            return

        self._send(404, b'{"ok": false, "error": "ruta desconocida"}',
                   "application/json; charset=utf-8")

    def do_POST(self) -> None:  # noqa: N802
        """POST /command: puente hacia el RX (y de allí por LoRa al TX)."""
        ruta = urlsplit(self.path).path
        if ruta != "/command":
            self._json({"ok": False, "error": "ruta desconocida"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            length = 0
        crudo = self.rfile.read(length) if length > 0 else b""
        cmd = ""
        if crudo:
            try:
                data = json.loads(crudo.decode("utf-8", "replace"))
                if isinstance(data, dict):
                    cmd = str(data.get("command") or data.get("cmd") or "")
            except (ValueError, TypeError):
                cmd = crudo.decode("utf-8", "replace")
        cmd = " ".join(cmd.strip().upper().split())
        permitidos = {
            "MODO TEST",
            "MODO LANZAMIENTO",
            "PREPARAR",
            "PREPARAR LANZAMIENTO",
            "ARMAR",
            "PREPARAR RAPIDO",
            "ABORTAR",
            "STATUS",
            "GPS RESET",
        }
        if cmd not in permitidos:
            self._json({
                "ok": False,
                "error": f"comando no permitido: {cmd!r}",
                "permitidos": sorted(permitidos),
            }, 400)
            return
        ok, detalle = self.estado.enviar_comando(cmd)
        self._json({
            "ok": ok,
            "command": cmd,
            "detail": detalle,
        }, 200 if ok else 503)


HTML = """\
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CANSAT - Telemetría en Vivo</title>
<style>
  :root {
    --bg: #0a0e17; --card: #141a2a; --green: #00ff88; --cyan: #00ccff;
    --yellow: #ffcc00; --red: #ff4466; --orange: #ff8800; --text: #e0e8ff;
  }
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background: var(--bg); color: var(--text); font-family: 'JetBrains Mono', 'Fira Code', monospace; }

  .header { padding:16px 24px; background:linear-gradient(135deg, #1a1f35, #0d1525); border-bottom:2px solid var(--green); }
  .header h1 { font-size:1.4em; color:var(--green); letter-spacing:1px; }
  .header .sub { font-size:.75em; color:#6a8fbf; margin-top:4px; }

  .grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); gap:16px; padding:16px; max-width:1500px; margin:auto; }

  .card { background:var(--card); border-radius:10px; padding:16px; border:1px solid #1e2a45; box-shadow:0 4px 12px #00000040; }
  .card h2 { font-size:.85em; color:var(--cyan); text-transform:uppercase; letter-spacing:2px; margin-bottom:12px; padding-bottom:8px; border-bottom:1px solid #1e2a4566; }

  .telemetry-row { display:flex; justify-content:space-between; align-items:center; padding:4px 0; font-size:.85em; }
  .telemetry-row .label { color:#6a8fbf; }
  .telemetry-row .value { color:var(--green); font-weight:bold; }
  .telemetry-row .value.warn { color:var(--yellow); }
  .telemetry-row .value.crit { color:var(--red); }

  .status-dot {
    display:inline-block; width:10px; height:10px; border-radius:50%;
    background:var(--green); margin-right:6px; animation:blink 1s infinite;
  }
  .status-dot.offline { background:var(--red); animation:none; }
  @keyframes blink { 0%,100%{opacity:1} 50%{opacity:.3} }

  .packet-list { max-height:300px; overflow-y:auto; font-size:.75em; }
  .packet-list::-webkit-scrollbar { width:4px; }
  .packet-list::-webkit-scrollbar-thumb { background:#334; border-radius:2px; }
  .pkt-row { padding:3px 8px; border-bottom:1px solid #1a2240; display:flex; justify-content:space-between; gap:8px; }
  .pkt-row:hover { background:#1a2240; }
  .pkt-seq { color:var(--cyan); }
  .pkt-vbat { color:var(--yellow); }
  .pkt-rssi { color:var(--green); }

  .rssi-bar { height:8px; background:#1e2a45; border-radius:4px; margin-top:6px; overflow:hidden; }
  .rssi-fill { height:100%; background:var(--green); transition:width .5s, background .5s; }

  @media (max-width:768px) {
    .grid { grid-template-columns:1fr; padding:8px; }
  }
</style>
</head>
<body>

<div class="header">
  <h1><span class="status-dot offline" id="dot"></span>CANSAT - Telemetría en Vivo</h1>
  <div class="sub">RX LoRa - SF9 BW125 - <span id="conn-status">Conectando...</span></div>
</div>

<div class="grid">
  <!-- GPS Card -->
  <div class="card">
    <h2>Posición GPS</h2>
    <div class="telemetry-row"><span class="label">Latitud</span><span class="value" id="lat">--</span></div>
    <div class="telemetry-row"><span class="label">Longitud</span><span class="value" id="lon">--</span></div>
    <div class="telemetry-row"><span class="label">Altitud</span><span class="value" id="alt">--</span></div>
    <div class="telemetry-row"><span class="label">Fix GPS</span><span class="value" id="fix">--</span></div>
    <div class="telemetry-row"><span class="label">Tiempo misión</span><span class="value" id="ts">--</span></div>
  </div>

  <!-- Sensors Card -->
  <div class="card">
    <h2>Sensores</h2>
    <div class="telemetry-row"><span class="label">Temperatura</span><span class="value" id="temp">--</span></div>
    <div class="telemetry-row"><span class="label">Presión</span><span class="value" id="pres">--</span></div>
    <div class="telemetry-row"><span class="label">Humedad</span><span class="value" id="hum">--</span></div>
    <div class="telemetry-row"><span class="label">VBAT</span><span class="value" id="vbat">--</span></div>
    <div class="telemetry-row"><span class="label">Daño estimado</span><span class="value" id="damage">--</span></div>
  </div>

  <!-- LoRa Card -->
  <div class="card">
    <h2>LoRa</h2>
    <div class="telemetry-row"><span class="label">RSSI</span><span class="value" id="rssi">--</span></div>
    <div class="rssi-bar"><div class="rssi-fill" id="rssi-bar" style="width:0%"></div></div>
    <div class="telemetry-row"><span class="label">SNR</span><span class="value" id="snr">--</span></div>
    <div class="telemetry-row"><span class="label">Último paquete</span><span class="value" id="last-pkt">--</span></div>
    <div class="telemetry-row"><span class="label">Total recibidos</span><span class="value" id="total">--</span></div>
  </div>

  <!-- IMU Card -->
  <div class="card">
    <h2>IMU (MPU6050)</h2>
    <div class="telemetry-row"><span class="label">Gyro X</span><span class="value" id="gx">--</span></div>
    <div class="telemetry-row"><span class="label">Gyro Y</span><span class="value" id="gy">--</span></div>
    <div class="telemetry-row"><span class="label">Gyro Z</span><span class="value" id="gz">--</span></div>
    <div class="telemetry-row"><span class="label">Euler</span><span class="value" id="euler">--</span></div>
    <div class="telemetry-row"><span class="label">Último evento</span><span class="value" id="evento">--</span></div>
  </div>

  <!-- Mission Card -->
  <div class="card">
    <h2>Misión secundaria</h2>
    <div class="telemetry-row"><span class="label">Personas</span><span class="value" id="personas">--</span></div>
    <div class="telemetry-row"><span class="label">Vehículos</span><span class="value" id="vehiculos">--</span></div>
    <div class="telemetry-row"><span class="label">Veredicto</span><span class="value" id="vcode">--</span></div>
    <div class="telemetry-row"><span class="label">Alerta</span><span class="value" id="alert">--</span></div>
    <div class="telemetry-row"><span class="label">Checksum</span><span class="value" id="checksum">--</span></div>
  </div>
</div>

<!-- Full packet history -->
<div style="padding:0 16px; max-width:1500px; margin:auto;">
  <div class="card">
    <h2>Historial de Paquetes</h2>
    <div class="packet-list" id="pkt-list"></div>
  </div>
</div>

<script>
  const dot = document.getElementById('dot');
  const connStatus = document.getElementById('conn-status');
  let lastN = 0;
  let busy = false;

  const fmt = (v, d = 1, unit = '') =>
    (v === null || v === undefined || Number.isNaN(Number(v))) ? '--' : Number(v).toFixed(d) + unit;

  async function updateStatus() {
    try {
      const r = await fetch('/status?t=' + Date.now());
      const s = await r.json();
      if (s.connected && s.has_data) {
        dot.classList.remove('offline');
        connStatus.textContent = `OK ${s.port} @ ${s.baud} - paquete ${s.pkt}`;
      } else if (s.connected) {
        dot.classList.add('offline');
        connStatus.textContent = `Conectado a ${s.port}, esperando paquetes...`;
      } else {
        dot.classList.add('offline');
        connStatus.textContent = 'Sin conexión: ' + (s.error || s.port);
      }
      const total = document.getElementById('total');
      if (total) total.textContent = s.count;
      const ev = document.getElementById('evento');
      if (ev) {
        ev.textContent = s.evento
          ? `${s.evento.evento} (${s.evento.t_ms ?? '?'} ms)`
          : '--';
        ev.className = 'value' + (s.evento ? ' warn' : '');
      }
    } catch {
      dot.classList.add('offline');
      connStatus.textContent = 'Desconectado del servidor';
    }
  }

  async function updateTelemetry() {
    try {
      const r = await fetch('/telemetry?t=' + Date.now());
      const t = await r.json();
      const d = t.data;
      if (!d) return;

      document.getElementById('lat').textContent = d.lat ? Number(d.lat).toFixed(6) : '--';
      document.getElementById('lon').textContent = d.lon ? Number(d.lon).toFixed(6) : '--';
      document.getElementById('alt').textContent = fmt(d.alt_m, 1, ' m');
      document.getElementById('fix').textContent = (d.lat || d.lon) ? 'SI' : 'NO';
      document.getElementById('ts').textContent = fmt(d.t_s, 1, ' s');

      document.getElementById('temp').textContent = fmt(d.temp_C, 1, ' C');
      document.getElementById('pres').textContent = fmt(d.p_hPa, 1, ' hPa');
      document.getElementById('hum').textContent = fmt(d.hum_pct, 1, ' %');
      document.getElementById('damage').textContent = fmt(d.danado_pct, 1, ' %');

      const vbatEl = document.getElementById('vbat');
      vbatEl.textContent = fmt(d.vbat, 2, ' V');
      vbatEl.className = 'value' + (d.vbat != null && d.vbat < 3.6 ? ' crit' : '');

      const rssiEl = document.getElementById('rssi');
      rssiEl.textContent = fmt(d.rssi, 1, ' dBm');
      if (d.rssi != null) {
        const bar = document.getElementById('rssi-bar');
        const pct = Math.max(0, Math.min(100, ((-Number(d.rssi) - 30) / 90) * 100));
        bar.style.width = pct + '%';
        bar.style.background = d.rssi > -80 ? 'var(--green)' : (d.rssi > -100 ? 'var(--yellow)' : 'var(--red)');
      }
      document.getElementById('snr').textContent = fmt(d.snr, 1, ' dB');
      document.getElementById('last-pkt').textContent = d.pkt;

      document.getElementById('gx').textContent = fmt(d.gx, 2, ' deg/s');
      document.getElementById('gy').textContent = fmt(d.gy, 2, ' deg/s');
      document.getElementById('gz').textContent = fmt(d.gz, 2, ' deg/s');
      document.getElementById('euler').textContent = d.euler
        ? `${fmt(d.euler.roll, 1)} / ${fmt(d.euler.pitch, 1)} / ${fmt(d.euler.yaw, 1)}`
        : '--';

      document.getElementById('personas').textContent = d.personas ?? '--';
      document.getElementById('vehiculos').textContent = d.vehiculos ?? '--';
      const VEREDICTOS = ['ZONA SALUDABLE', 'ESTRÉS MODERADO', 'ALTO ESTRÉS URBANO',
                          'SUELO EXPUESTO', 'SIN DATOS'];
      document.getElementById('vcode').textContent =
        VEREDICTOS[d.vcode] ?? d.vcode ?? '--';

      const alertEl = document.getElementById('alert');
      alertEl.textContent = d.alert ? 'ALERTA' : 'OK';
      alertEl.className = 'value' + (d.alert ? ' crit' : '');

      const ck = document.getElementById('checksum');
      ck.textContent = d.checksum_ok === true ? 'OK' :
                       (d.checksum_ok === false ? 'INVALIDO' : 'N/D');
      ck.className = 'value' + (d.checksum_ok === false ? ' crit' : '');
    } catch (e) {
      console.log('Telemetry fetch error:', e);
    }
  }

  async function updateHistory() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch('/history?from=' + lastN + '&t=' + Date.now());
      const h = await r.json();
      const list = document.getElementById('pkt-list');
      for (const pkt of h.history) {
        const row = document.createElement('div');
        row.className = 'pkt-row';
        row.innerHTML = `
          <span class="pkt-seq">#${pkt.n} (pkt ${pkt.pkt})</span>
          <span>${fmt(pkt.temp_C, 1, ' C')}</span>
          <span>VBAT: <span class="pkt-vbat">${fmt(pkt.vbat, 2, 'V')}</span></span>
          <span>RSSI: <span class="pkt-rssi">${fmt(pkt.rssi, 0, ' dBm')}</span></span>
          <span>${pkt.rx_wall || ''}</span>
        `;
        list.insertBefore(row, list.firstChild);
        lastN = Math.max(lastN, pkt.n);
      }
      while (list.children.length > 50) list.removeChild(list.lastChild);
    } catch (e) {
      console.log('History error:', e);
    } finally {
      busy = false;
    }
  }

  setInterval(updateStatus, 1000);
  setInterval(updateTelemetry, 1000);
  setInterval(updateHistory, 1000);
  updateStatus();
  updateTelemetry();
  updateHistory();
</script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Visor web de telemetria LB135")
    parser.add_argument("--port", type=int, default=8765, help="puerto HTTP")
    parser.add_argument("--com", default="auto",
                        help="puerto de la RX Heltec ('auto' detecta el CP210x)")
    parser.add_argument("--baud", type=int, default=PROTO.BAUD)
    args = parser.parse_args()

    estado = Estado(args.com, args.baud)
    TelemetryHandler.estado = estado

    hilo = threading.Thread(target=serial_reader, args=(estado,), daemon=True)
    hilo.start()

    httpd = ThreadingHTTPServer(("0.0.0.0", args.port), TelemetryHandler)
    print("=" * 60)
    print(f"  CANSAT - Telemetria en vivo: http://localhost:{args.port}")
    print(f"  RX: {args.com} @ {args.baud}")
    print("=" * 60)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando...")
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
