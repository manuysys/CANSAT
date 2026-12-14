"""Tests del visor ``pi/web_telemetry.py`` sin hardware ni puerto serial.

Cubren el bug que tenia el WIP: el parser propio no coincidia con el contrato
v2 y los endpoints ``/telemetry`` y ``/history`` no existian de verdad. Aca se
verifica que el visor delega en ``cansat.protocol`` y que la API responde.
"""
from __future__ import annotations

import importlib.util
import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from cansat import protocol as P

RUTA = Path(__file__).resolve().parent.parent / "pi" / "web_telemetry.py"


@pytest.fixture(scope="module")
def visor():
    spec = importlib.util.spec_from_file_location("web_telemetry_pi", RUTA)
    modulo = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def estado(visor):
    return visor.Estado("COM0", 115200)


def _paquete() -> P.Packet:
    return P.Packet(
        pkt=7, t_s=32.8, alt_m=180.4, p_hPa=992.1, temp_C=18.3,
        veg=49.2, bui=0.6, wat=25.8, bare=14.7, oth=9.7,
        dom=2, usi=0.01, gvi=0.541, vcode=3,
        personas=3, vehiculos=5, alert=1,
        danado_pct=12.5, lat=-31.42000, lon=-64.19000, hum_pct=41.0,
        gx=0.10, gy=-0.20, gz=0.30,
        euler={"roll": 1.0, "pitch": 2.0, "yaw": 3.0},
    )


def test_paquete_v2_llega_completo_al_dashboard(estado):
    assert estado.agregar(P.format_packet(_paquete())) is True

    d = estado.snapshot()
    assert d is not None
    assert d["pkt"] == 7
    assert d["t_s"] == 32.8
    assert d["alt_m"] == 180.4
    assert d["p_hPa"] == 992.1
    assert d["temp_C"] == 18.3
    assert d["hum_pct"] == 41.0
    assert d["lat"] == pytest.approx(-31.42)
    assert d["lon"] == pytest.approx(-64.19)
    assert d["danado_pct"] == 12.5
    assert d["gx"] == 0.10
    assert d["euler"] == {"roll": 1.0, "pitch": 2.0, "yaw": 3.0}
    assert d["checksum_ok"] is True
    assert d["n"] == 1


def test_debug_vbat_lora_y_evento_se_adjuntan(estado):
    assert estado.agregar("# VBAT 3.87 V") is False
    assert estado.agregar("# LORA rx=12 rssi=-61.00 snr=7.25") is False
    assert estado.agregar("# EVENTO DESPEGUE t_ms=12345") is False

    assert estado.agregar(P.format_packet(_paquete())) is True
    d = estado.snapshot()
    assert d["vbat"] == 3.87
    assert d["rssi"] == -61.0
    assert d["snr"] == 7.25
    assert estado.status()["evento"]["evento"] == "despegue"
    assert estado.status()["evento"]["t_ms"] == 12345


def test_modo_distingue_pi_de_sensores_armados(estado):
    assert estado.agregar(
        "# MODO LANZAMIENTO preparado=1 preheat=0 listo=1 sens=0 power=1 pi=1"
    ) is False
    s = estado.status()
    assert s["modo"] == "LANZAMIENTO"
    assert s["preparado"] == 1
    assert s["sensores"] == 0
    assert s["pi_power"] == 1

    assert estado.agregar(
        "# MODO LANZAMIENTO prep=1 heat=0 listo=1 sens=1 power=1 pi=1"
    ) is False
    assert estado.status()["sensores"] == 1

    assert estado.agregar(P.format_packet(_paquete())) is True
    assert estado.snapshot()["sensores"] == 1


def test_power_usb_y_fase_no_inventan_bateria(estado):
    assert estado.agregar("# VBAT 4.07 V") is False
    assert estado.agregar("# POWER source=usb vbat=4.07") is False
    assert estado.agregar("# FASE DESCENSO") is False
    assert estado.agregar(P.format_packet(_paquete())) is True

    d = estado.snapshot()
    assert d["vbat"] is None
    assert d["vbat_src"] == "usb"
    assert d["fase"] == "descenso"
    s = estado.status()
    assert s["vbat"] is None and s["vbat_src"] == "usb"
    assert s["fase"] == "descenso"


def test_power_desconocida_tampoco_inventa_bateria(estado):
    assert estado.agregar("# VBAT 4.10 V") is False
    assert estado.agregar("# POWER source=unknown vbat=4.10") is False
    assert estado.agregar(P.format_packet(_paquete())) is True
    d = estado.snapshot()
    assert d["vbat"] is None
    assert d["vbat_src"] == "unknown"
    assert estado.status()["vbat"] is None


def test_basura_no_rompe_ni_pisa_el_ultimo(estado):
    assert estado.agregar("texto de arranque de la ESP32") is False
    assert estado.agregar("$LB135,2,...") is False
    assert estado.snapshot() is None
    assert estado.status()["has_data"] is False


def test_historial_filtra_por_n(estado):
    for pkt in (1, 2, 3):
        p = _paquete()
        p.pkt = pkt
        assert estado.agregar(P.format_packet(p))

    assert [p["n"] for p in estado.desde(0)] == [1, 2, 3]
    assert [p["n"] for p in estado.desde(2)] == [3]


def test_api_http_responde(visor, estado):
    visor.TelemetryHandler.estado = estado
    assert estado.agregar(P.format_packet(_paquete()))

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), visor.TelemetryHandler)
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    base = f"http://127.0.0.1:{servidor.server_address[1]}"
    try:
        with urllib.request.urlopen(base + "/telemetry", timeout=5) as r:
            assert r.status == 200
            cuerpo = json.loads(r.read())
            assert cuerpo["data"]["pkt"] == 7

        with urllib.request.urlopen(base + "/history?from=0", timeout=5) as r:
            assert r.status == 200
            assert json.loads(r.read())["history"][0]["n"] == 1

        with urllib.request.urlopen(base + "/status", timeout=5) as r:
            assert r.status == 200
            assert json.loads(r.read())["port"] == "COM0"
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo.join(timeout=5)
