"""
Protocolo de telemetría LB135 — FUENTE ÚNICA.

════════════════════════════════════════════════════════════════════════════
POR QUÉ EXISTE ESTE MÓDULO
════════════════════════════════════════════════════════════════════════════
Había **tres formatos incompatibles** que nunca se pudieron hablar entre sí:

  ``mission_pipeline.py`` emitía
      $LB135,t,alt,p,temp,veg,bui,wat,bare,oth,dom,usi,ndvi,vcode,personas,vehiculos,alert
      → 18 campos, con ``$``, **sin número de paquete**.

  ``uart_listener.py`` parseaba
      LB135,pkt,p_base_hPa,p_abs_hPa,alt_m,temp_C
      → 6 campos, **sin** ``$``, y exigía ``startswith("LB135")``.
      O sea: era incapaz de leer lo que emitía el pipeline.

  ``sim_uart.py`` emitía
      LB135,i,p,p,alt,temp
      → 6 campos, y calculaba veg/bui/wat/bare/oth/dom/usi/ndvi/vcode
        para **no usarlos nunca**.

El firmware de la ESP32 no está en ninguno de los dos ZIP, así que el formato
que realmente viaja por el aire es un cuarto desconocido. Este módulo define el
contrato y **parsea tolerante** para aceptar los tres históricos.

════════════════════════════════════════════════════════════════════════════
CONTRATO v2 (el que hay que usar de acá en adelante)
════════════════════════════════════════════════════════════════════════════
::

    $LB135,2,<pkt>,<t_s>,<alt_m>,<p_hPa>,<temp_C>,<veg>,<bui>,<wat>,<bare>,
           <oth>,<dom>,<usi>,<gvi>,<vcode>,<personas>,<vehiculos>,<alert>,
           [<danado_pct>],[<lat>],[<lon>],[<hum_pct>],
           [<gx>],[<gy>],[<gz>]

    · ``$`` inicial y ``*hh`` de checksum opcionales al parsear; el emisor los pone.
    · campo 2 = versión del protocolo. Un receptor viejo que no lo entienda
      puede detectar el ``2`` y avisar en vez de desalinearse en silencio.
    · ``pkt`` = número de paquete monótono (faltaba en v1: sin él no se puede
      detectar pérdida de paquetes por radio, que es justo lo que importa).
    · ``gvi`` = el índice de verdor que antes se llamaba ``ndvi`` (ver
      ``cansat/indices.py``). El nombre de campo en el CSV sigue siendo ``ndvi``.
    · campos 20-26 opcionales: ``danado_pct`` (% máximo de daño del
      consenso), ``lat`` y ``lon`` (posición GPS, 5 decimales ≈ 1 m),
      ``hum_pct`` (humedad relativa del BME280; 0 = sin dato),
      ``gx, gy, gz`` (giroscopio en °/s), y ``euler`` opcional (``roll,pitch,yaw``)
      si el emisor lo incluye. Se agregan AL FINAL a propósito: un receptor viejo
      los ignora, y el parser tolera paquetes de 19 a 26 campos. La posición
      viene del GPS de la ESP32 (ATGM336H) y es la que permite georreferenciar cada
      frame (requisito del DPD: "hora, posición, altitud, presión, temperatura"); la
      humedad cierra la trazabilidad del BME280 del DPD, que la mide y no viajaba.

Longitud máxima del paquete: 160 bytes. A 115200 8N1 son ~14 ms por paquete,
cómodo para 1 Hz con margen (antes eran 120 bytes con 19 campos).
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

PREFIX: str = "LB135"
VERSION: int = 2
BAUD: int = 115200
MAX_LEN: int = 160

# Nombres canónicos de los campos de terreno, en orden de línea.
TERRAIN_FIELDS: tuple[str, ...] = ("veg", "bui", "wat", "bare", "oth")


@dataclass
class Packet:
    """Un paquete de telemetría de misión secundaria."""

    pkt: int = 0
    t_s: float = 0.0
    alt_m: float = 0.0
    p_hPa: float = 0.0
    temp_C: float = 0.0
    veg: float = 0.0
    bui: float = 0.0
    wat: float = 0.0
    bare: float = 0.0
    oth: float = 0.0
    dom: int = -1
    usi: float = 0.0
    gvi: float = 0.0
    vcode: int = 0
    personas: int = 0
    vehiculos: int = 0
    alert: int = 0
    # Campos opcionales (van al final de la línea para que un receptor viejo
    # los ignore sin desalinearse).
    danado_pct: float = 0.0
    lat: float = 0.0        # grados; 0/0 = sin fix GPS
    lon: float = 0.0
    hum_pct: float = 0.0    # humedad relativa (BME280); 0 = sin dato
    # Campos opcionales de sensores inerciales (v2 extendido):
    gx: float = 0.0         # giroscopio eje X  (°/s)
    gy: float = 0.0         # giroscopio eje Y  (°/s)
    gz: float = 0.0         # giroscopio eje Z  (°/s)
    euler: dict[str, float | None] | None = None
    # Opcionales agregados al final por el firmware de vuelo (v2 extendido):
    vbat: float | None = None        # bateria de la Heltec (V)
    gps_fix: bool | None = None      # True = lat/lon reales; False = simulados
    version: int = VERSION
    # Metadatos que NO viajan por radio; los agrega el receptor.
    rx_wall: str | None = None
    raw: str | None = None
    checksum_ok: bool | None = None

    def euler_str(self) -> str | None:
        """Serializa euler como 'roll,pitch,yaw' para el protocolo."""
        if self.euler is None:
            return None
        parts: list[str] = []
        for key in ("roll", "pitch", "yaw"):
            v = self.euler.get(key)
            parts.append(f"{v if v is not None else 0:.1f}")
        return ",".join(parts)

    def terrain(self) -> list[float]:
        return [self.veg, self.bui, self.wat, self.bare, self.oth]

    def has_fix(self) -> bool:
        """True si el paquete trae una posición GPS utilizable."""
        return not (self.lat == 0.0 and self.lon == 0.0)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ══════════════════════════════════════════════════════════════════════ #
#  Checksum
# ══════════════════════════════════════════════════════════════════════ #
def checksum(body: str) -> str:
    """XOR de los bytes entre ``$`` y ``*``, en hex de 2 dígitos (estilo NMEA)."""
    x = 0
    for ch in body:
        x ^= ord(ch)
    return f"{x:02X}"


def verify(line: str) -> tuple[str, bool | None]:
    """
    Quita ``$`` inicial y ``*hh`` final. Devuelve ``(cuerpo, checksum_ok)``.
    ``checksum_ok`` es ``None`` si la línea no traía checksum.
    """
    s = line.strip().strip("\r\n")
    if s.startswith("$"):
        s = s[1:]
    ok: bool | None = None
    if "*" in s:
        s, _, cs = s.rpartition("*")
        ok = cs.strip().upper() == checksum(s)
    return s, ok


# ══════════════════════════════════════════════════════════════════════ #
#  Emisión
# ══════════════════════════════════════════════════════════════════════ #
def format_packet(p: Packet, with_checksum: bool = True, version: int | None = None) -> str:
    """Serializa a la línea v2 extendida (con ``$`` y checksum).
    
    El paquete siempre tiene 26 campos posicionales (19-25 son opcionales pero
    SIEMPRE presentes): danado_pct, lat, lon, hum_pct, gx, gy, gz.
    El campo 26 (euler) es opcional: se incluye solo si ``p.euler`` tiene los
    3 ángulos (roll, pitch, yaw).
    
    Esto garantiza que el parser de receptores pueda leer desde posiciones fijas
    sin desalinearse, incluso si algún opcional es 0.
    """
    v = VERSION if version is None else version
    parts: list[str] = [
        PREFIX,
        str(v),
        str(int(p.pkt)),
        f"{p.t_s:07.1f}",
        f"{p.alt_m:06.1f}",
        f"{p.p_hPa:06.1f}",
        f"{p.temp_C:05.1f}",
        *(f"{x:5.1f}" for x in p.terrain()),
        str(int(p.dom)),
        f"{p.usi:6.2f}",
        f"{p.gvi:+6.3f}",
        str(int(p.vcode)),
        str(int(p.personas)),
        str(int(p.vehiculos)),
        str(int(p.alert)),
    ]
    # Campos posicionales fijos 19-25 (siempre incluidos, incluso si 0):
    # danado_pct, lat, lon, hum_pct, gx, gy, gz
    parts.append(f"{p.danado_pct:5.1f}")
    parts.append(f"{p.lat:.5f}")
    parts.append(f"{p.lon:.5f}")
    parts.append(f"{p.hum_pct:4.1f}")
    parts.append(f"{p.gx:+.2f}")
    parts.append(f"{p.gy:+.2f}")
    parts.append(f"{p.gz:+.2f}")
    # Euler opcional (campo 26): solo si tiene los 3 ángulos válidos
    euler_s = p.euler_str()
    if euler_s:
        parts.append(euler_s)

    body = ",".join(parts)
    if with_checksum:
        return f"${body}*{checksum(body)}"
    return f"${body}"


def format_legacy_v1(p: Packet) -> str:
    """
    Formato v1 (18 campos, sin versión ni número de paquete).

    Sólo para no romper un receptor ya desplegado. Preferir :func:`format_packet`.
    """
    return (
        f"$LB135,{p.t_s:07.1f},{p.alt_m:06.1f},{p.p_hPa:06.1f},{p.temp_C:05.1f},"
        + ",".join(f"{x:5.1f}" for x in p.terrain())
        + f",{int(p.dom)},{p.usi:5.2f},{p.gvi:+6.3f},{int(p.vcode)}"
        + f",{int(p.personas)},{int(p.vehiculos)},{int(p.alert)}"
    )


# ══════════════════════════════════════════════════════════════════════ #
#  Parseo tolerante
# ══════════════════════════════════════════════════════════════════════ #
def _f(s: str, default: float = 0.0) -> float:
    try:
        v = float(s)
        return default if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return default


def _i(s: str, default: int = 0) -> int:
    return int(_f(s, float(default)))


def _numeric_ok(parts: list[str], indices: tuple[int, ...], minimo: int = 2) -> bool:
    """
    Verifica que al menos ``minimo`` de los campos indicados sean numéricos.

    Sin esto, ``parse`` aceptaba cualquier línea que empezara con ``LB135`` y
    tuviera suficientes comas: ``LB135,abc,def,ghi,jkl,mno`` devolvía un paquete
    con todo en cero, que es peor que devolver ``None`` porque el listener lo
    registra como dato válido.
    """
    ok = 0
    for i in indices:
        if i >= len(parts):
            continue
        try:
            v = float(parts[i])
        except (TypeError, ValueError):
            continue
        if not (math.isnan(v) or math.isinf(v)):
            ok += 1
    return ok >= minimo


def parse(line: str) -> Packet | None:
    """
    Parsea cualquier variante conocida del protocolo LB135.

    Acepta:
      · v2  — 19 campos, con versión (lo que emite :func:`format_packet`)
      · v1  — 18 campos, sin versión (lo que emitía ``mission_pipeline.py``)
      · atm — 6 campos ``pkt,p_base,p_abs,alt,temp`` (lo que parseaba
              ``uart_listener.py``, presumiblemente el firmware de la ESP32)

    Devuelve ``None`` si la línea no es un paquete LB135 (comentario ``#``,
    basura de arranque de la ESP32, línea partida). Nunca lanza.
    """
    if not line:
        return None
    body, cs_ok = verify(line)
    parts = [p.strip() for p in body.split(",")]
    if len(parts) < 2 or not parts[0].upper().lstrip("$").startswith(PREFIX):
        return None

    try:
        n = len(parts)

        # ── v2 extendido: LB135,2,pkt,t,alt,p,temp,5×terrain,dom,usi,gvi,vcode,
        #    per,veh,alert, danado_pct, lat, lon, hum_pct, gx, gy, gz [+euler]
        #    Los primeros 19 campos (0-18) son fijos. Los campos 19-25 son
        #    opcionales pero SIEMPRE presentes en el formato del firmware
        #    (aunque tengan valor 0). El campo 26 (euler) es opcional.
        #    Forward-compat: si hay +26 campos pero versión != VERSION,
        #    es un paquete extendido desconocido → rechazar para no desalinear.
        if n > 26 and parts[1] != str(VERSION):
            return None
        if n >= 19 and parts[1] == str(VERSION):
            if not _numeric_ok(parts, (3, 4, 5, 6), minimo=3):
                return None
            # Campos fijos (índices 0-18)
            pkt_i = _i(parts[2])
            t_s_f = _f(parts[3])
            alt_m_f = _f(parts[4])
            p_hPa_f = _f(parts[5])
            temp_C_f = _f(parts[6])
            veg_f = _f(parts[7])
            bui_f = _f(parts[8])
            wat_f = _f(parts[9])
            bare_f = _f(parts[10])
            oth_f = _f(parts[11])
            dom_i = _i(parts[12], -1)
            usi_f = _f(parts[13])
            gvi_f = _f(parts[14])
            vcode_i = _i(parts[15])
            personas_i = _i(parts[16])
            vehiculos_i = _i(parts[17])
            alert_i = _i(parts[18])

            # Opcionales posicionales (19-25): siempre presentes en v2 extendido
            danado_f = _f(parts[19]) if n > 19 else 0.0
            lat_f = _f(parts[20]) if n > 20 else 0.0
            lon_f = _f(parts[21]) if n > 21 else 0.0
            hum_f = _f(parts[22]) if n > 22 else 0.0
            gx_f = _f(parts[23]) if n > 23 else 0.0
            gy_f = _f(parts[24]) if n > 24 else 0.0
            gz_f = _f(parts[25]) if n > 25 else 0.0

            # euler: puede venir en dos formatos:
            #   A) n >= 29 => el euler se expandió en 3 campos: parts[26], [27], [28]
            #   B) 26 < n < 29 => parts[26] es "roll,pitch,yaw" compacto
            euler_out: dict[str, float | None] | None = None
            if n >= 29:
                # euler expandido: roll, pitch, yaw en partes 26, 27, 28
                try:
                    euler_out = {
                        "roll": _f(parts[26]) if n > 26 else None,
                        "pitch": _f(parts[27]) if n > 27 else None,
                        "yaw": _f(parts[28]) if n > 28 else None,
                    }
                except (ValueError, TypeError):
                    pass
            elif n == 27 and "," in parts[26]:
                # euler compacto: "roll,pitch,yaw"
                try:
                    ev = parts[26].split(",")
                    if len(ev) == 3:
                        euler_out = {
                            "roll": _f(ev[0]),
                            "pitch": _f(ev[1]),
                            "yaw": _f(ev[2]),
                        }
                except (ValueError, TypeError):
                    pass

            # Extras opcionales del firmware nuevo: vbat, gps_fix.
            # Se leen solo si el euler vino expandido (3 campos), que es el
            # formato que emite el firmware de vuelo actual.
            vbat_out: float | None = None
            gps_fix_out: bool | None = None
            if n >= 31:
                vbat_crudo = _f(parts[29], -1.0)
                if 2.0 <= vbat_crudo <= 5.5:
                    vbat_out = vbat_crudo
                gps_crudo = _i(parts[30], -1)
                if gps_crudo in (0, 1):
                    gps_fix_out = bool(gps_crudo)

            return Packet(
                version=VERSION,
                pkt=pkt_i,
                t_s=t_s_f,
                alt_m=alt_m_f,
                p_hPa=p_hPa_f,
                temp_C=temp_C_f,
                veg=veg_f,
                bui=bui_f,
                wat=wat_f,
                bare=bare_f,
                oth=oth_f,
                dom=dom_i,
                usi=usi_f,
                gvi=gvi_f,
                vcode=vcode_i,
                personas=personas_i,
                vehiculos=vehiculos_i,
                alert=alert_i,
                danado_pct=danado_f,
                lat=lat_f,
                lon=lon_f,
                hum_pct=hum_f,
                gx=gx_f,
                gy=gy_f,
                gz=gz_f,
                euler=euler_out,
                vbat=vbat_out,
                gps_fix=gps_fix_out,
                checksum_ok=cs_ok,
                raw=line.rstrip(),
            )

        # Versión diferente a v2: NO interpretarla como v1 (lo que desalineaba
        # silenciosamente todos los índices). v2 extendido (23+ campos) SÍ pasa.
        if n > 25 and parts[1] != str(VERSION):
            return None

        # ── v1: LB135,t,alt,p,temp,5×terrain,dom,usi,ndvi,vcode,per,veh,alert
        if n >= 17:
            if not _numeric_ok(parts, (1, 2, 3, 4), minimo=3):
                return None
            return Packet(
                version=1,
                t_s=_f(parts[1]),
                alt_m=_f(parts[2]),
                p_hPa=_f(parts[3]),
                temp_C=_f(parts[4]),
                veg=_f(parts[5]),
                bui=_f(parts[6]),
                wat=_f(parts[7]),
                bare=_f(parts[8]),
                oth=_f(parts[9]),
                dom=_i(parts[10], -1),
                usi=_f(parts[11]),
                gvi=_f(parts[12]),
                vcode=_i(parts[13]),
                personas=_i(parts[14]),
                vehiculos=_i(parts[15]),
                alert=_i(parts[16]) if n > 16 else 0,
                checksum_ok=cs_ok,
                raw=line.rstrip(),
            )

        # ── atmosférico ESP32: LB135,pkt,p_base,p_abs,alt,temp
        if n >= 6:
            if not _numeric_ok(parts, (1, 2, 3, 4, 5), minimo=3):
                return None
            return Packet(
                version=0,
                pkt=_i(parts[1]),
                p_hPa=_f(parts[3]),
                alt_m=_f(parts[4]),
                temp_C=_f(parts[5]),
                checksum_ok=cs_ok,
                raw=line.rstrip(),
            )
    except Exception:  # nunca romper el listener por una línea rara
        return None
    return None


#: Eventos de vuelo que el firmware emite como línea debug (fuera del
#: contrato de radio: ver decisión `mpu-fuera-contrato`).
EVENTOS: tuple[str, ...] = ("despegue", "apogeo", "aterrizaje")


def parse_fase(line: str) -> str | None:
    """Parsea la fase de vuelo que emite el firmware.

    ``# FASE ASCENSO`` → ``"ascenso"``. Fuera del contrato de radio.
    """
    s = line.strip().upper()
    if not s.startswith("# FASE"):
        return None
    partes = s.lstrip("#").split()
    if len(partes) < 2:
        return None
    fase = partes[1].lower()
    if fase not in ("pre", "ascenso", "descenso", "aterrizado"):
        return None
    return fase


def parse_power(line: str) -> dict[str, Any] | None:
    """Parsea la fuente de energía que reporta el firmware.

    ``# POWER source=usb vbat=4.07`` → ``{"source": "usb", "vbat": 4.07}``.
    ``source`` puede ser ``usb``, ``battery`` o ``unknown``.
    """
    s = line.strip()
    if not s.upper().startswith("# POWER"):
        return None
    out: dict[str, Any] = {}
    for parte in s.replace("#", " ").split():
        if "=" not in parte:
            continue
        k, _, v = parte.partition("=")
        k = k.lower()
        if k == "source" and v.lower() in ("usb", "battery", "unknown"):
            out["source"] = v.lower()
        elif k == "vbat":
            try:
                out["vbat"] = round(float(v), 2)
            except ValueError:
                pass
    return out or None


def parse_vbat(line: str) -> dict[str, float] | None:
    """
    Parsea la línea debug de la batería de la Heltec::

        # VBAT 3.87 V

    (también acepta la línea de arranque ``# VBAT: ctrl=0 -> 3.90 V | ...``).
    Devuelve ``{"v": 3.87}`` o ``None`` si no hay un voltaje plausible.
    """
    s = line.strip()
    if not s.upper().startswith("# VBAT"):
        return None
    # La linea de arranque tiene DOS voltajes:
    #   # VBAT: ctrl=0 -> 0.00 V | ctrl=1 -> 4.37 V
    # Nos quedamos con el ultimo valor plausible (el control correcto es el
    # que da una bateria real). Descartar 0.01 V evita que una linea basura
    # deje la estacion mostrando "VBAT 0.01 V" para siempre.
    plausible: list[float] = []
    for parte in s.replace("|", " ").split():
        try:
            v = float(parte)
        except ValueError:
            continue
        if 2.0 <= v <= 5.5:
            plausible.append(v)
    if plausible:
        return {"v": round(plausible[-1], 2)}
    return None


def parse_lora_dbg(line: str) -> dict[str, Any] | None:
    """
    Parsea la línea debug del RX LoRa de la estación::

        # LORA rx=12 rssi=-61.00 snr=7.25

    Devuelve ``{"n": 12, "rssi": -61.0, "snr": 7.25}`` (los que estén) o
    ``None`` si no es una línea LORA.
    """
    s = line.strip()
    if not s.startswith("#") or "LORA" not in s.upper():
        return None
    out: dict[str, Any] = {}
    for parte in s.replace("#", " ").split():
        if "=" not in parte:
            continue
        k, _, v = parte.partition("=")
        k = k.lower()
        try:
            if k in ("rx", "tx"):
                out["n"] = int(v)
            elif k in ("rssi", "snr"):
                out[k] = float(v)
        except ValueError:
            continue
    return out or None


def parse_event(line: str) -> dict[str, Any] | None:
    """
    Parsea una línea debug de evento de vuelo (U3, MPU6050 en la Heltec)::

        # EVENTO DESPEGUE t_ms=12345
        # EVENTO APOGEO t_ms=12345
        # EVENTO ATERRIZAJE t_ms=12345

    Devuelve ``{"evento": "despegue", "t_ms": 12345}`` (``t_ms`` puede ser
    ``None``) o ``None`` si la línea no es un evento conocido.
    """
    s = line.strip()
    if not s.startswith("#"):
        return None
    partes = s.lstrip("#").strip().split()
    if len(partes) < 2 or partes[0].upper() != "EVENTO":
        return None
    tipo = partes[1].lower()
    if tipo not in EVENTOS:
        return None
    t_ms = None
    for p in partes[2:]:
        if p.lower().startswith("t_ms="):
            try:
                t_ms = int(p.split("=", 1)[1])
            except ValueError:
                t_ms = None
    return {"evento": tipo, "t_ms": t_ms}


# ══════════════════════════════════════════════════════════════════════ #
#  Atmosfera
# ══════════════════════════════════════════════════════════════════════ #
def parse_gps_dbg(line: str) -> dict[str, Any] | None:
    """Parsea la linea debug del GPS del TX::

        # GPS fix=0 n=0
        # GPS fix=1 n=42 lat=-34.12345 lon=-58.12345

    Devuelve ``{"fix": bool, "n": int, "lat": ..., "lon": ...}`` o ``None``.
    """
    s = line.strip()
    if not s.startswith("#") or "GPS" not in s.upper():
        return None
    out: dict[str, Any] = {}
    for parte in s.replace("#", " ").split():
        if "=" not in parte:
            continue
        k, _, v = parte.partition("=")
        k = k.lower()
        try:
            if k == "fix":
                out["fix"] = bool(int(v))
            elif k == "n":
                out["n"] = int(v)
            elif k in ("lat", "lon"):
                out[k] = float(v)
        except ValueError:
            continue
    return out if "fix" in out else None


def sim_atmo(t: float, apogee: float = 250.0, speed: float = 3.0) -> tuple[float, float, float]:
    """
    Perfil del DPD: eyección ~250 m, descenso 2-4 m/s bajo paracaídas.

    Estaba duplicada idéntica en ``mission_pipeline.py`` y ``sim_uart.py``.
    """
    alt = max(0.0, apogee - speed * t)
    p = 1013.25 * (1 - 2.25577e-5 * alt) ** 5.25588
    temp = 15.0 - 0.0065 * alt
    return alt, p, temp


def pressure_to_altitude(p_hPa: float, p0_hPa: float) -> float:
    """Altitud barométrica. ``p0`` es la presión de referencia **calibrada**."""
    if p0_hPa <= 0 or p_hPa <= 0:
        return 0.0
    return 44330.0 * (1.0 - (p_hPa / p0_hPa) ** 0.1903)


def sea_level_pressure(p_hPa: float, alt_m: float) -> float:
    """
    Presión reducida al nivel del mar (QNH) a partir de una lectura en sitio.

    ⚠ ``mission_pipeline.py`` hacía ``p0 = bmp.pressure``, o sea usaba la
      presión **local** como referencia: la altitud arrancaba en ~0 m y derivaba
      con el clima. Lo correcto es una de estas dos:

      1. Calibrar en el punto de lanzamiento con la altitud conocida del predio
         (``p0 = sea_level_pressure(lectura, altitud_predio)``), o
      2. Tomar el QNH del informe meteorológico más cercano.

      Con cualquiera de las dos, la altitud reportada es absoluta y comparable
      entre vuelos.
    """
    if p_hPa <= 0:
        return 1013.25
    return p_hPa / (1 - 2.25577e-5 * max(0.0, alt_m)) ** 5.25588


# ══════════════════════════════════════════════════════════════════════ #
#  Estado del listener UART
# ══════════════════════════════════════════════════════════════════════ #
def read_uart_state(path: str | Path, max_age_s: float = 10.0) -> dict | None:
    """
    Última lectura fresca que dejó ``uart_listener.py`` en ``--state``.

    Devuelve un dict ``{"p_hPa", "temp_C", "lat", "lon", "hum_pct",
    "evento", "evento_ms", "gx", "gy", "gz", "euler", "alt_mpu6050"}``
    (el evento y la altitud del MPU pueden ser ``None``) o ``None`` si el
    archivo no existe, está corrupto o es más viejo que ``max_age_s``.

    ⚠ Antes este archivo lo escribía el listener y **nadie lo leía**: el
      pipeline simulaba la atmósfera aunque hubiera telemetría real de la
      ESP32 disponible. Ahora ``mission_pipeline.py --uart-state`` lo consume
      cuando no hay BMP280, y además toma la posición GPS de la ESP32 (el DPD
      pide asociar hora/posición/altitud a cada imagen).
    """
    try:
        p = Path(path)
        if not p.is_file():
            return None
        if (time.time() - p.stat().st_mtime) > max(0.0, max_age_s):
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        p_hpa = float(data["p_hPa"])
        temp = float(data["temp_C"])
        lat = float(data.get("lat") or 0.0)
        lon = float(data.get("lon") or 0.0)
        hum = float(data.get("hum_pct") or 0.0)
        # Evento de vuelo (U3): lo deja el listener al ver "# EVENTO ...".
        ev = str(data.get("evento") or "").lower()
        evento = ev if ev in EVENTOS else None
        evento_ms = data.get("evento_ms")
        try:
            evento_ms = int(evento_ms) if evento_ms is not None else None
        except (TypeError, ValueError):
            evento_ms = None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not (300.0 < p_hpa < 1200.0) or math.isnan(temp):
        return None
    if math.isnan(lat) or math.isnan(lon) or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        lat = lon = 0.0
    if math.isnan(hum) or not (0.0 <= hum <= 100.0):
        hum = 0.0
    # alt_mpu6050: el listener la escribe, pero antes no se propagaba al
    # pipeline y la columna del CSV quedaba siempre vacía.
    alt_mpu = data.get("alt_mpu6050")
    try:
        alt_mpu = float(alt_mpu) if alt_mpu is not None else None
    except (TypeError, ValueError):
        alt_mpu = None
    return {
        "p_hPa": p_hpa, "temp_C": temp, "lat": lat, "lon": lon,
        "hum_pct": hum, "evento": evento, "evento_ms": evento_ms,
        # Bateria y GPS (debug del TX, propagados por uart_listener).
        "vbat_v": (float(data.get("vbat_v"))
                   if data.get("vbat_v") is not None else None),
        "vbat_src": (str(data.get("vbat_src")).lower()
                     if data.get("vbat_src") in ("usb", "battery", "unknown")
                     else None),
        "fase": (str(data.get("fase")).lower()
                 if data.get("fase") in
                 ("pre", "ascenso", "descenso", "aterrizado")
                 else None),
        "gps_fix": (bool(data.get("gps_fix"))
                    if data.get("gps_fix") is not None else None),
        "gps_n": (int(data.get("gps_n"))
                  if data.get("gps_n") is not None else None),
        # MPU6050: giroscopio (°/s) y euler integrado (grados)
        "gx": float(data.get("gx") or 0.0),
        "gy": float(data.get("gy") or 0.0),
        "gz": float(data.get("gz") or 0.0),
        "euler": data.get("euler"),
        "alt_mpu6050": alt_mpu,
    }
