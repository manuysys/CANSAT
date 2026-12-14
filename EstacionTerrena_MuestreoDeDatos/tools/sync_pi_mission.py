#!/usr/bin/env python3
"""Sincroniza misiones terminadas de la Pi y corre el post-vuelo pesado.

Pensado para la PC de la estación: deja el watcher corriendo y, cuando la Pi
termina una misión en /home/pi/vuelos/<TS>/descenso_rapido.json, la copia por
SSH/SCP, ejecuta tools/demo_mision.py (IA pesada + EDSR opcional) y la estación
se refresca sola.

Uso:
    python tools/sync_pi_mission.py --pi 192.168.100.148 --watch
    python tools/sync_pi_mission.py --pi cansat.local --once --edsr-frames 3
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "tools" / "demo_mision.py"
STATE = ROOT / "outputs" / ".sync_pi_state.json"
LOG = ROOT / "outputs" / "sync_pi.log"
INCOMING = ROOT / "outputs" / "pi_incoming"


def log(msg: str) -> None:
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _ssh(pi: str, key: str, remote_cmd: str, timeout: int = 20) -> str:
    cmd = [
        "ssh", "-i", str(Path(key).expanduser()),
        "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
        f"pi@{pi}", remote_cmd,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "ssh failed").strip())
    return r.stdout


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


def _misiones(pi: str, key: str) -> list[str]:
    out = _ssh(
        pi, key,
        "find /home/pi/vuelos -maxdepth 2 -type f -name descenso_rapido.json "
        "-size +0c -printf '%h\\n' 2>/dev/null || true",
    )
    return sorted({line.strip() for line in out.splitlines() if line.strip()})


def _copiar(pi: str, key: str, run: str, ts: str) -> Path:
    dest = INCOMING / ts
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [
        "scp", "-q", "-r", "-i", str(Path(key).expanduser()),
        "-o", "BatchMode=yes",
        f"pi@{pi}:{run}/mission", str(dest / "mission"),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout or "scp failed").strip())
    mission = dest / "mission"
    if not (mission / "telemetry.csv").is_file():
        raise RuntimeError(f"la misión copiada no tiene telemetry.csv: {mission}")
    if not (mission / "full_res").is_dir():
        raise RuntimeError(f"la misión copiada no tiene full_res/: {mission}")
    return mission


def _procesar(pi: str, key: str, run: str, estado: dict, edsr: int) -> None:
    if run in estado:
        return
    ts = Path(run).name
    log(f"misión terminada en la Pi: {run}")
    mission = _copiar(pi, key, run, ts)
    log(f"copiada a {mission}; post-vuelo pesado...")
    t0 = time.time()
    cmd = [sys.executable, str(DEMO), "--src", str(mission)]
    if edsr > 0:
        cmd += ["--edsr-frames", str(edsr)]
    r = subprocess.run(cmd, cwd=ROOT, text=True)
    ok = r.returncode == 0
    estado[run] = {
        "cuando": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "ok": ok,
        "segundos": round(time.time() - t0, 1),
    }
    _guardar_estado(estado)
    log(f"post-vuelo {'OK' if ok else 'ERROR'} en {time.time() - t0:.1f}s")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Sync Pi -> estación + post-vuelo")
    ap.add_argument("--pi", default="192.168.100.148", help="IP o hostname de la Pi")
    ap.add_argument("--key", default="~/.ssh/id_ed25519", help="clave SSH")
    ap.add_argument("--interval", type=float, default=10.0, help="segundos entre scans")
    ap.add_argument("--once", action="store_true", help="un scan y salir")
    ap.add_argument("--watch", action="store_true", help="quedarse vigilando")
    ap.add_argument("--edsr-frames", type=int, default=3,
                    help="frames a mejorar con EDSR (0 = no)")
    args = ap.parse_args(argv)
    if not args.once and not args.watch:
        args.once = True

    estado = _leer_estado()
    log(f"sync Pi={args.pi} edSR={args.edsr_frames} once={args.once}")
    while True:
        try:
            for run in _misiones(args.pi, args.key):
                if run not in estado:
                    try:
                        _procesar(args.pi, args.key, run, estado, args.edsr_frames)
                    except Exception as exc:
                        log(f"ERROR procesando {run}: {exc}")
        except Exception as exc:
            log(f"Pi no disponible: {exc}")
        if args.once:
            return 0
        time.sleep(max(2.0, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
