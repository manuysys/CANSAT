#!/usr/bin/env python3
"""Auto-ingesta de una misión cuando se conecta la microSD por USB.

Busca en las unidades extraíbles una carpeta::

    <unidad>:\\vuelos_demo\\<TS>\\mission

y, cuando aparece una misión nueva, ejecuta ``tools/demo_mision.py --src``.
Ese script copia la misión a ``outputs/mission``, corre las IAs pesadas y deja
la estación lista; el ``web_server`` se refresca solo.

Uso::

    python tools/auto_ingest.py              # queda vigilando
    python tools/auto_ingest.py --once       # escanea una vez y sale
    python tools/auto_ingest.py --watch-dir C:\\CANSAT_DEMO

No usa dependencias externas. El estado se guarda en
``outputs/.auto_ingest.json`` para no reprocesar la misma carpeta.
"""
from __future__ import annotations

import argparse
import json
import string
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "tools" / "demo_mision.py"
STATE = ROOT / "outputs" / ".auto_ingest.json"


def _candidatas(watch_dirs: list[Path]) -> list[Path]:
    """Devuelve carpetas mission encontradas en unidades y watch-dirs."""
    roots: list[Path] = []
    for letra in string.ascii_uppercase:
        unidad = Path(f"{letra}:\\")
        if unidad.exists():
            roots.append(unidad / "vuelos_demo")
    roots.extend(watch_dirs)

    out: list[Path] = []
    for base in roots:
        if not base.is_dir():
            continue
        for csv in base.glob("*/mission/telemetry.csv"):
            mission = csv.parent
            if (mission / "full_res").is_dir():
                out.append(mission)
    return out


def _clave(mission: Path) -> str:
    try:
        csv = mission / "telemetry.csv"
        st = csv.stat()
        return f"{mission.resolve()}|{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        return str(mission.resolve())


def _leer_estado() -> dict:
    try:
        raw = json.loads(STATE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _guardar_estado(data: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE)


def _procesar(mission: Path, estado: dict) -> None:
    key = _clave(mission)
    if key in estado:
        return
    print(f"[auto] misión nueva: {mission}", flush=True)
    cmd = [sys.executable, str(DEMO), "--src", str(mission)]
    t0 = time.time()
    try:
        subprocess.run(cmd, cwd=ROOT, check=True)
        estado[key] = {
            "cuando": datetime.now().isoformat(timespec="seconds"),
            "ok": True,
            "segundos": round(time.time() - t0, 1),
        }
        print(f"[auto] OK en {time.time() - t0:.1f}s", flush=True)
    except subprocess.CalledProcessError as exc:
        estado[key] = {
            "cuando": datetime.now().isoformat(timespec="seconds"),
            "ok": False,
            "error": f"exit={exc.returncode}",
        }
        print(f"[auto] ERROR exit={exc.returncode}; revisar la salida de arriba",
              flush=True)
    finally:
        _guardar_estado(estado)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Auto-ingesta de misión por USB")
    ap.add_argument("--once", action="store_true", help="escanear una vez y salir")
    ap.add_argument("--watch-dir", action="append", default=[],
                    help="carpeta extra a vigilar (puede repetirse)")
    ap.add_argument("--interval", type=float, default=2.0,
                    help="segundos entre escaneos (default: 2)")
    args = ap.parse_args(argv)

    watch_dirs = [Path(p).expanduser() for p in args.watch_dir]
    print(f"[auto] estación: {ROOT}", flush=True)
    print(f"[auto] buscando vuelos_demo/*/mission en unidades y {watch_dirs or 'solo unidades'}",
          flush=True)

    while True:
        estado = _leer_estado()
        misiones = sorted(_candidatas(watch_dirs), key=lambda p: p.stat().st_mtime,
                          reverse=True)
        for mission in misiones:
            _procesar(mission, estado)
        if args.once:
            return 0
        time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
