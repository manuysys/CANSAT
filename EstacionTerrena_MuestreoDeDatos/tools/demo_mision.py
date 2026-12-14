#!/usr/bin/env python3
"""
demo_mision.py — importa una misión de la Pi/SD a la estación y corre el
post-vuelo pesado en la PC.

Flujo para la presentación:
  1. En la Pi: ``FRAMES=5 bash pi/demo_capture.sh``
     deja la misión en ``/home/pi/vuelos/<TS>/mission`` y una copia en
     ``/boot/firmware/vuelos_demo/<TS>/mission`` (legible por Windows).
  2. En la PC: ``python tools/demo_mision.py --src <carpeta mission>``
     copia la misión a ``outputs/mission``, corre ``post_flight.py`` con las
     IAs pesadas y deja ``entrega/`` listo para la estación.

La estación (``web_server.py``) auto-refresca cada 3 s; no hace falta
reiniciarla. El panel "Muestreo" usa la telemetría del vuelo; "Post-vuelo" e
"Informe" usan el ``summary.json``/máscaras que genera este script.

Uso:
    cd EstacionTerrena_MuestreoDeDatos
    python tools/demo_mision.py --src "E:/vuelos_demo/20261103_101500/mission"
    python tools/demo_mision.py --src C:/ruta/mission --no-post   # sin IAs
    python tools/demo_mision.py --src C:/ruta/mission --b5        # + B5
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    sys.stdout.reconfigure(line_buffering=True)
except (AttributeError, ValueError):
    pass

ROOT = Path(__file__).resolve().parent.parent
FLIGHT_REPO = ROOT.parent / "cansat_seg_poc"
POST_FLIGHT = FLIGHT_REPO / "post_flight.py"


def _mover_si_existe(src: Path, dst: Path) -> None:
    if not src.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    shutil.move(str(src), str(dst))


def _resolver_mision(src: Path) -> Path:
    """Acepta la carpeta mission o la carpeta del vuelo que la contiene."""
    src = src.resolve()
    if not src.exists():
        raise SystemExit(f"[ERROR] no existe: {src}")
    if (src / "mission").is_dir():
        return src / "mission"
    if (src / "telemetry.csv").is_file():
        return src
    raise SystemExit(
        f"[ERROR] {src} no parece una misión: falta telemetry.csv o mission/")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Importar misión Pi/SD a la estación + post-vuelo")
    ap.add_argument("--src", required=True,
                    help="carpeta mission (o carpeta del vuelo que la contiene)")
    ap.add_argument("--station", default=str(ROOT),
                    help="raíz de la estación (default: este repo)")
    ap.add_argument("--no-post", action="store_true",
                    help="solo copiar la misión, sin correr las IAs pesadas")
    ap.add_argument("--b5", action="store_true",
                    help="segunda pasada SegFormer B5 (más lenta)")
    ap.add_argument("--edsr-frames", type=int, default=0,
                    help="frames a mejorar con EDSR (0 = no; 3 = demo)")
    args = ap.parse_args(argv)

    station = Path(args.station).resolve()
    mission = _resolver_mision(Path(args.src))
    out_mission = station / "outputs" / "mission"
    out_entrega = station / "entrega"
    out_corridor = station / "outputs" / "corridor_map.jpg"

    full = mission / "full_res"
    frames = [p for p in full.iterdir() if p.is_file()] if full.is_dir() else []
    if not frames:
        raise SystemExit(
            f"[ERROR] faltan frames en {full}\n"
            "       La copia por WiFi tiene que incluir full_res/ (no solo vis/).")
    if mission.resolve() == out_mission.resolve():
        raise SystemExit("[ERROR] el --src ya es el outputs/mission de la estación")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    bak_mission = station / "outputs" / f"mission.bak_{stamp}"
    bak_entrega = station / f"entrega.bak_{stamp}"
    bak_corridor = station / "outputs" / f"corridor_map.bak_{stamp}.jpg"

    if out_corridor.is_file():
        shutil.copy2(out_corridor, bak_corridor)
    _mover_si_existe(out_mission, bak_mission)
    _mover_si_existe(out_entrega, bak_entrega)

    print(f"[1/3] copiando misión: {mission}")
    shutil.copytree(mission, out_mission)
    print(f"      -> {out_mission}")

    if args.no_post:
        print("[2/3] --no-post: no se corren las IAs pesadas.")
    else:
        n = min(12, len(frames))
        cmd = [
            sys.executable, str(POST_FLIGHT),
            "--frames", str(out_mission / "full_res"),
            "--n", str(n),
            "--telemetry", str(out_mission / "telemetry.csv"),
            "--no-pipeline",
            "--skip-unusable",
            "--entrega", str(out_entrega),
        ]
        edsr_n = min(args.edsr_frames, n)
        if edsr_n > 0:
            cmd += ["--edsr-frames", str(edsr_n)]
        else:
            cmd.append("--no-edsr")
        if args.b5:
            cmd.append("--b5")
        print(f"[2/3] IAs pesadas sobre {n} frames (puede tardar 1–2 min)...")
        t0 = time.time()
        subprocess.run(cmd, cwd=FLIGHT_REPO, check=True)
        print(f"      OK en {time.time() - t0:.1f} s")

    corr = out_entrega / "corridor_map.jpg"
    if corr.is_file():
        shutil.copy2(corr, out_corridor)
        print(f"[3/3] corredor copiado a {out_corridor}")
    else:
        print("[3/3] [WARN] el post-vuelo no generó corridor_map.jpg")

    print()
    print("=== Listo para mostrar ===")
    print(f"  Misión : {out_mission}")
    print(f"  Entrega: {out_entrega}")
    print(f"  Backups: {bak_mission.name} / {bak_entrega.name}")
    print()
    print("Si la estación no está levantada:")
    print(f"  cd {station}")
    print("  python web_server.py --port 8000")
    print("Abrí http://localhost:8000 y mostrá Muestreo / Post-vuelo / Informe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
