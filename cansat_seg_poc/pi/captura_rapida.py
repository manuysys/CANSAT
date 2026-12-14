#!/usr/bin/env python3
"""Captura rápida de fotos durante el descenso, SIN IA a bordo.

Modo pensado para la Raspberry Pi Zero W v1 + AI Camera IMX500:
  · espera el evento ``apogeo`` que publica ``uart_listener.py``;
  · saca una foto cada ``--interval`` segundos con ``rpicam-still``;
  · corta con ``aterrizaje`` o con los topes de seguridad;
  · guarda JPEG en ``mission/full_res/`` y una telemetría básica en
    ``mission/telemetry.csv`` (contrato de columnas de ``mission_pipeline.py``).

No usa WiFi ni corre modelos de IA. La PC hace después el post-vuelo con
``post_flight.py`` / ``tools/demo_mision.py``.

Uso (en la Pi):
    venv/bin/python pi/captura_rapida.py --help
    venv/bin/python pi/captura_rapida.py --dry-run
    venv/bin/python pi/captura_rapida.py --no-wait --max-frames 1 \\
        --no-listener --out-base /tmp/cansat_prueba

Servicio opcional (NO instalar junto con cansat-vuelo/cansat-fotos):
    pi/cansat-descenso-rapido.service

Salidas:
    /home/pi/vuelos/<TS>/mission/full_res/cam_000.jpg
    /home/pi/vuelos/<TS>/mission/vis/cam_000_evid.jpg   (copia/enlace para el corredor)
    /home/pi/vuelos/<TS>/mission/telemetry.csv
    /home/pi/vuelos/<TS>/mission/telemetry.jsonl
    /home/pi/vuelos/<TS>/uart_state.json                (si lanza el listener)
    /home/pi/vuelos/<TS>/descenso_rapido.log
    /home/pi/vuelos/<TS>/descenso_rapido.json
"""
from __future__ import annotations

import argparse
import contextlib
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
LISTENER = REPO / "uart_listener.py"

# Mismas columnas que mission_pipeline.CSV_COLUMNS (contrato con web_server.py
# y post_flight.py). Se agregan al final columnas de trazabilidad del modo
# rápido; los consumidores viejos que leen por DictReader las ignoran.
CONTRACT_CSV = [
    "t_s", "alt_m", "p_hpa", "temp_c",
    "veg", "bui", "wat", "bare", "oth", "dom",
    "usi", "ndvi", "verdict",
    "people", "vehicles", "danado_pct", "aff_m2", "diag", "alert",
    "sharp", "src", "sample_pri", "sample_score",
    "lat", "lon", "hum_pct", "area_m2", "personas_afectadas", "perdidas_est",
    "fire_pct", "smoke_pct", "haze_pct", "humidex", "stress_idx", "colapso_pct",
    "euler", "raw", "gx", "gy", "gz", "alt_mpu6050",
]
# p_hPa es el nombre del campo en el contrato LB135; p_hpa es el nombre
# histórico del CSV. Se emiten los dos con el mismo valor para no romper a
# ninguno de los dos consumidores.
EXTRA_CSV = [
    "p_hPa", "evento", "fase", "uart_t_s", "state_age_s", "state_stale",
    "capture_utc", "capture_ms", "usable", "quality_reason", "gyro_mag_dps",
]
CSV_HEADER = CONTRACT_CSV + EXTRA_CSV

CAMERA_PROC_PATTERNS = (
    r"mission_pipeline\.py",
    r"camara_en_vivo\.py",
    r"ai_expo_vivo\.py",
    r"captura_rapida\.py",
    # Servicios/scripts que pueden estar esperando antes de abrir la cámara.
    r"captura_tierra_auto\.sh",
    r"captura_despliegue\.sh",
    r"run_flight\.sh",
    r"demo_capture\.sh",
    r"(rpicam-still|libcamera-still|rpicam-vid|libcamera-vid)",
)

EXIT_OK = 0
EXIT_FATAL = 1
EXIT_PREFLIGHT = 2
EXIT_NO_FRAMES = 3

STOP = False


class CapturaError(RuntimeError):
    """Error de una captura individual (se puede reintentar)."""


class Detenido(Exception):
    """El operador o systemd pidió terminar."""


class PreflightError(RuntimeError):
    """Falla de configuración/cámara/UART antes de capturar."""


# ── Entorno y utilidades ────────────────────────────────────────────────── #
def _env_str(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _utc_now(ms: bool = False) -> str:
    fmt = "milliseconds" if ms else "seconds"
    return datetime.now(timezone.utc).isoformat(timespec=fmt)


def _sync_disk() -> None:
    """Fuerza la escritura a la SD; evita JPG/JSON de 0 bytes al cortar energía."""
    try:
        os.sync()
    except (AttributeError, OSError):
        pass


def _norm_evento(value: Any) -> str:
    """Minúsculas y sin acentos, para comparar 'APOGEO'/'apogeo'."""
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return s.strip().lower()


def _sleep_interruptible(seconds: float) -> None:
    """Duerme en tramos cortos para atender SIGINT/SIGTERM."""
    end = time.monotonic() + max(0.0, seconds)
    while not STOP:
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.1, left))


def _free_mb(path: Path) -> float:
    try:
        return shutil.disk_usage(path).free / 1e6
    except OSError:
        return float("inf")


def _terminate_proc(proc: subprocess.Popen[str] | None, *,
                    sig: int = signal.SIGTERM, grace: float = 3.0,
                    name: str = "proceso") -> None:
    """Termina un subproceso y su grupo; nunca deja la cámara tomada."""
    if proc is None or proc.poll() is not None:
        return
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), sig)
        else:
            proc.terminate()
    except (ProcessLookupError, OSError):
        return
    try:
        proc.wait(timeout=grace)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except (ProcessLookupError, OSError):
        pass
    with contextlib.suppress(Exception):
        proc.wait(timeout=2.0)


def _instalar_handlers() -> None:
    def _handler(_signum, _frame):
        global STOP
        STOP = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(ValueError, OSError):
            signal.signal(sig, _handler)


# ── Lectura del estado UART ─────────────────────────────────────────────── #
def _leer_estado(path: Path) -> tuple[dict[str, Any], float | None]:
    """Devuelve (estado, antigüedad_s). Tolera archivos parciales."""
    try:
        st = path.stat()
    except OSError:
        return {}, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, max(0.0, time.time() - st.st_mtime)
    if not isinstance(data, dict):
        return {}, max(0.0, time.time() - st.st_mtime)
    return data, max(0.0, time.time() - st.st_mtime)


def _evento_coincide(estado: dict[str, Any], buscado: str) -> bool:
    buscado_n = _norm_evento(buscado)
    if not buscado_n:
        return True
    ev = _norm_evento(estado.get("evento"))
    fase = _norm_evento(estado.get("fase"))
    if ev == buscado_n:
        return True
    if buscado_n == "apogeo" and fase == "descenso":
        # La Pi pudo arrancar después del flanco APOGEO; la fase persistente
        # permite empezar igual. ATERRIZADO no cuenta: ya no hay descenso.
        return True
    if buscado_n == "aterrizaje" and fase == "aterrizado":
        return True
    if buscado_n == "despegue" and fase in ("ascenso", "descenso"):
        return True
    return False


# ── Cámara ──────────────────────────────────────────────────────────────── #
def _resolver_camara(prefer: str) -> str:
    prefer = (prefer or "auto").strip()
    if prefer.lower() != "auto":
        found = shutil.which(prefer)
        if found:
            return found
        candidate = Path(prefer).expanduser()
        if candidate.is_file():
            return str(candidate)
        raise PreflightError(
            f"no encontré el comando de cámara '{prefer}'. "
            "Probá con --camera-cmd rpicam-still."
        )
    for name in ("rpicam-still", "libcamera-still"):
        found = shutil.which(name)
        if found:
            return found
    raise PreflightError(
        "no encontré rpicam-still ni libcamera-still. "
        "En la Pi: sudo apt install imx500-all (trae rpicam-apps)."
    )


def _comando_captura(camera: str, ruta: Path, args: argparse.Namespace) -> list[str]:
    cmd = [
        camera, "-n", "--timeout", str(args.timeout_ms),
        "--width", str(args.width), "--height", str(args.height),
        "--quality", str(args.quality),
        "-o", str(ruta),
    ]
    if args.shutter > 0:
        cmd += ["--shutter", str(args.shutter)]
    if args.gain > 0:
        cmd += ["--gain", str(args.gain)]
    return cmd


def _verificar_camara(camera: str) -> str:
    """Corre rpicam-still --list-cameras y falla con un mensaje claro."""
    try:
        proc = subprocess.run(
            [camera, "--list-cameras"],
            capture_output=True, text=True, timeout=10,
        )
    except FileNotFoundError as exc:
        raise PreflightError(f"no se pudo ejecutar '{camera}': {exc}") from None
    except subprocess.TimeoutExpired:
        raise PreflightError(
            f"'{camera} --list-cameras' no respondió en 10 s. "
            "¿La cámara está conectada y libre?"
        ) from None
    except OSError as exc:
        raise PreflightError(f"error ejecutando '{camera}': {exc}") from None

    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    low = out.lower()
    if "imx500" in low or re.search(r"^\s*\d+\s*:", out, re.MULTILINE):
        return out
    detalle = out[-500:] if out else "(sin salida)"
    raise PreflightError(
        f"la cámara no está disponible según '{camera} --list-cameras' "
        f"(exit={proc.returncode}).\n"
        f"  Revisá el flex CSI y el conector. Salida:\n{detalle}"
    )


def _procesos_camara() -> list[str]:
    """Procesos que podrían estar usando la cámara (excluye este proceso)."""
    if not shutil.which("pgrep"):
        return []
    vistos: dict[int, str] = {}
    for patron in CAMERA_PROC_PATTERNS:
        try:
            proc = subprocess.run(
                ["pgrep", "-af", patron],
                capture_output=True, text=True, timeout=3,
            )
        except (FileNotFoundError, subprocess.SubprocessError, OSError):
            continue
        for line in (proc.stdout or "").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                pid = int(line.split(None, 1)[0])
            except (ValueError, IndexError):
                continue
            if pid in (os.getpid(), os.getppid()):
                continue
            vistos[pid] = line
    return [vistos[pid] for pid in sorted(vistos)]


def _adquirir_lock(lock_file: str):
    """Lock exclusivo entre instancias de este script (POSIX)."""
    if os.name != "posix":
        return None
    import fcntl

    path = Path(lock_file).expanduser()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = path.open("w", encoding="utf-8")
    except OSError as exc:
        raise PreflightError(f"no pude abrir el lock {path}: {exc}") from None
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise PreflightError(
            f"ya hay otra captura corriendo (lock {path}). "
            "Esperá a que termine o revisá con: pgrep -af captura_rapida.py"
        ) from None
    except OSError as exc:
        fh.close()
        raise PreflightError(f"no pude bloquear {path}: {exc}") from None
    fh.write(str(os.getpid()))
    fh.flush()
    return fh


def _capturar(ruta: Path, camera: str, args: argparse.Namespace) -> float:
    """Saca una foto y devuelve cuánto tardó. No deja procesos colgados."""
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CapturaError(f"no pude crear {ruta.parent}: {exc}") from None

    cmd = _comando_captura(camera, ruta, args)
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=(os.name == "posix"),
        )
    except FileNotFoundError as exc:
        raise CapturaError(f"no se pudo ejecutar '{camera}': {exc}") from None
    except OSError as exc:
        raise CapturaError(f"error lanzando '{camera}': {exc}") from None

    t0 = time.monotonic()
    salida = ""
    try:
        while True:
            try:
                salida, _ = proc.communicate(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                if STOP:
                    _terminate_proc(proc, name="rpicam-still")
                    raise Detenido() from None
                if time.monotonic() - t0 > args.capture_timeout:
                    _terminate_proc(proc, name="rpicam-still")
                    raise CapturaError(
                        f"timeout de {args.capture_timeout:.0f}s; proceso terminado"
                    ) from None
    finally:
        # Cualquier salida anormal (excepción, señal) no debe dejar la cámara
        # tomada por un rpicam-still vivo.
        if proc.poll() is None:
            _terminate_proc(proc, name="rpicam-still")
    elapsed = time.monotonic() - t0
    if proc.returncode != 0:
        with contextlib.suppress(OSError):
            ruta.unlink()
        detalle = (salida or "")[-400:].strip()
        raise CapturaError(
            f"exit={proc.returncode}" + (f": {detalle}" if detalle else "")
        )
    if not ruta.is_file() or ruta.stat().st_size <= 0:
        with contextlib.suppress(OSError):
            ruta.unlink()
        raise CapturaError("el comando terminó OK pero no escribió la imagen")
    return elapsed


def _enlazar_vis(origen: Path, destino: Path) -> str | None:
    """Hardlink para no duplicar espacio; si no se puede, copia."""
    try:
        destino.unlink(missing_ok=True)
        os.link(origen, destino)
        return None
    except OSError:
        pass
    try:
        shutil.copy2(origen, destino)
        return None
    except OSError as exc:
        return str(exc)


def _diferencia_imagen(prev: Path, actual: Path) -> float | None:
    """Diferencia media 0-255 entre dos JPEG reducidos a 64x64 gris.

    Un valor bajo = misma escena/posición. Se usa como fallback de aterrizaje
    cuando el MPU no lo detecta en la mesa.
    """
    try:
        # No decodificar JPEG de 2028x1520 completos en la Pi Zero: cv2 tarda
        # decenas de segundos y bloquea la captura del siguiente frame.
        # Pillow puede decodificar el JPEG directamente a un tamaño reducido.
        from PIL import Image, ImageChops, ImageStat
        resampling = getattr(Image, "Resampling", Image).BILINEAR

        def _mini(path: Path) -> Image.Image:
            with Image.open(path) as im:
                im.draft("L", (64, 64))
                im = im.convert("L")
                im.thumbnail((64, 64), resampling)
                return im.copy()

        a = _mini(prev)
        b = _mini(actual)
        return float(ImageStat.Stat(ImageChops.difference(a, b)).mean[0])
    except Exception:
        return None


def _nitidez_imagen(path: Path) -> float | None:
    """Varianza del Laplaciano sobre una miniatura gris (más alto = más nítido).

    Se calcula a 320x240 para que sea barato en la Pi Zero y no retrase el
    siguiente frame. No pretende reemplazar al EDSR: sólo marcar si la foto
    tiene sentido para el post-vuelo.
    """
    try:
        from PIL import Image, ImageFilter, ImageStat
        resampling = getattr(Image, "Resampling", Image).BILINEAR
        with Image.open(path) as im:
            im.draft("L", (320, 240))
            im = im.convert("L")
            im.thumbnail((320, 240), resampling)
            # Laplaciano 3x3: bordes fuertes => varianza alta.
            kernel = ImageFilter.Kernel(
                (3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=0
            )
            bordes = im.filter(kernel)
            return round(float(ImageStat.Stat(bordes).var[0]), 2)
    except Exception:
        return None


def _evaluar_calidad(path: Path, estado: dict[str, Any], args: argparse.Namespace
                     ) -> tuple[float | None, int, str, float | None]:
    """Devuelve (sharp, usable, motivo, giro). No borra nunca la imagen."""
    sharp = _nitidez_imagen(path)
    motivos: list[str] = []
    if sharp is None:
        motivos.append("sin_metrica")
    elif sharp < args.sharp_min:
        motivos.append("baja_nitidez")

    gx = _num(estado, "gx")
    gy = _num(estado, "gy")
    gz = _num(estado, "gz")
    try:
        gyro = (float(gx) ** 2 + float(gy) ** 2 + float(gz) ** 2) ** 0.5
    except (TypeError, ValueError):
        gyro = None
    if gyro is not None and gyro > args.gyro_max_dps:
        motivos.append("giro_alto")
    return sharp, (0 if motivos else 1), "+".join(motivos), gyro


# ── Telemetría ──────────────────────────────────────────────────────────── #
def _num(estado: dict[str, Any], key: str, ndigits: int | None = None):
    value = estado.get(key)
    if value is None or value == "":
        return ""
    try:
        value_f = float(value)
    except (TypeError, ValueError):
        return ""
    return round(value_f, ndigits) if ndigits is not None else value_f


def _fila_desde_estado(estado: dict[str, Any], src: str, t_s: float,
                       state_age: float | None, state_max_age: float,
                       capture_utc: str, capture_ms: float) -> dict[str, Any]:
    euler = estado.get("euler")
    if isinstance(euler, dict):
        euler = ",".join(str(euler.get(k, "")) for k in ("roll", "pitch", "yaw"))
    elif isinstance(euler, (list, tuple)):
        euler = ",".join(str(x) for x in euler)
    elif euler is None:
        euler = ""
    else:
        euler = str(euler)

    p_hpa = _num(estado, "p_hPa", 1)
    stale = ""
    if state_age is not None:
        stale = 1 if state_age > state_max_age else 0

    return {
        "t_s": f"{t_s:.2f}",
        "alt_m": _num(estado, "alt_m", 1),
        "p_hpa": p_hpa,
        "temp_c": _num(estado, "temp_C", 1),
        # Campos de IA: este modo NO los calcula. Vacío = sin dato (no inventar
        # un 0 que se lea como "no hay personas/daño").
        "veg": "", "bui": "", "wat": "", "bare": "", "oth": "",
        "dom": "", "usi": "", "ndvi": "",
        "verdict": "SIN IA", "people": "", "vehicles": "",
        "danado_pct": "", "aff_m2": "", "diag": "", "alert": "",
        "sharp": "", "src": src, "sample_pri": "FULL", "sample_score": "",
        "lat": _num(estado, "lat", 5),
        "lon": _num(estado, "lon", 5),
        "hum_pct": _num(estado, "hum_pct", 1),
        "area_m2": "", "personas_afectadas": "", "perdidas_est": "",
        "fire_pct": "", "smoke_pct": "", "haze_pct": "",
        "humidex": "", "stress_idx": "", "colapso_pct": "",
        "euler": euler,
        "raw": "",
        "gx": _num(estado, "gx", 1),
        "gy": _num(estado, "gy", 1),
        "gz": _num(estado, "gz", 1),
        "alt_mpu6050": _num(estado, "alt_mpu6050", 1),
        # Extras de trazabilidad del modo rápido.
        "p_hPa": p_hpa,
        "evento": str(estado.get("evento") or ""),
        "fase": str(estado.get("fase") or ""),
        "uart_t_s": _num(estado, "t_s", 2),
        "state_age_s": "" if state_age is None else round(state_age, 1),
        "state_stale": stale,
        "capture_utc": capture_utc,
        "capture_ms": int(round(capture_ms)),
        "usable": "",
        "quality_reason": "",
        "gyro_mag_dps": "",
    }


# ── Salida ──────────────────────────────────────────────────────────────── #
def _preparar_salida(args: argparse.Namespace) -> tuple[Path, Path, Path, Path]:
    if args.run_dir:
        run_dir = Path(args.run_dir).expanduser()
        if run_dir.exists():
            if not run_dir.is_dir():
                raise PreflightError(f"--run-dir no es una carpeta: {run_dir}")
            if any(run_dir.iterdir()):
                raise PreflightError(
                    f"--run-dir ya existe y no está vacío: {run_dir}\n"
                    "  No se borra nada: elegí otra carpeta."
                )
        try:
            run_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PreflightError(f"no pude crear {run_dir}: {exc}") from None
    else:
        base = Path(args.out_base).expanduser()
        try:
            base.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PreflightError(f"no pude crear {base}: {exc}") from None
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        run_dir = base / stamp
        n = 1
        while run_dir.exists():
            run_dir = base / f"{stamp}_{n:02d}"
            n += 1
            if n > 99:
                raise PreflightError(f"demasiadas carpetas con timestamp en {base}")
        try:
            run_dir.mkdir()
        except OSError as exc:
            raise PreflightError(f"no pude crear {run_dir}: {exc}") from None

    mission = run_dir / "mission"
    full = mission / "full_res"
    vis = mission / "vis"
    try:
        for directory in (mission, full, vis):
            directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise PreflightError(f"no pude crear la estructura en {run_dir}: {exc}") from None
    return run_dir, mission, full, vis


def _escribir_resumen(path: Path, resumen: dict[str, Any]) -> None:
    try:
        with path.open("w", encoding="utf-8") as fh:
            fh.write(json.dumps(
                resumen, ensure_ascii=False, indent=2, default=str
            ) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        _sync_disk()
    except OSError as exc:
        print(f"[WARN] no pude escribir {path}: {exc}", file=sys.stderr)


# ── UART ────────────────────────────────────────────────────────────────── #
def _iniciar_listener(args: argparse.Namespace, run_dir: Path, state_path: Path,
                      say) -> tuple[subprocess.Popen[str] | None, Any]:
    if args.no_listener:
        if args.wait_event and not args.state:
            raise PreflightError(
                "--no-listener requiere --state <uart_state.json> para esperar "
                f"'{args.wait_event}'."
            )
        if args.state:
            say(f"[rapida] UART externo: state={state_path} (no se lanza listener)")
        else:
            say("[rapida] UART deshabilitado: la telemetría saldrá vacía")
        return None, None

    if not LISTENER.is_file():
        raise PreflightError(
            f"no encontré {LISTENER}. Copiá uart_listener.py al proyecto o usá "
            "--no-listener."
        )

    log_path = run_dir / "uart_listener.log"
    try:
        listener_log = log_path.open("w", encoding="utf-8")
    except OSError as exc:
        raise PreflightError(f"no pude abrir {log_path}: {exc}") from None

    cmd = [
        sys.executable, str(LISTENER),
        "--port", args.serial,
        "--out", str(run_dir / "uart_log.jsonl"),
        "--state", str(state_path),
        "--overwrite", "--quiet",
    ]
    try:
        listener = subprocess.Popen(
            cmd, cwd=str(REPO),
            stdout=listener_log, stderr=subprocess.STDOUT,
            start_new_session=(os.name == "posix"),
        )
    except OSError as exc:
        listener_log.close()
        raise PreflightError(f"no pude lanzar uart_listener.py: {exc}") from None

    say(f"[rapida] uart_listener PID={listener.pid} ({args.serial})")
    _sleep_interruptible(0.3)
    if listener.poll() is not None:
        detalle = ""
        with contextlib.suppress(OSError):
            detalle = log_path.read_text(encoding="utf-8", errors="replace")[-500:]
        listener_log.close()
        if args.wait_event:
            raise PreflightError(
                f"uart_listener terminó al arrancar (exit={listener.returncode}).\n"
                f"  Revisá {args.serial} y el log {log_path}.\n{detalle}"
            )
        say("[rapida] [WARN] uart_listener no arrancó; sigo sin telemetría UART")
        return None, None
    return listener, listener_log


def _esperar_evento(args: argparse.Namespace, state_path: Path,
                    listener: subprocess.Popen[str] | None, say) -> float:
    """Espera el evento de inicio y devuelve el monotonic de arranque."""
    if not args.wait_event:
        say("[rapida] sin espera de evento: empiezo a capturar ya")
        return time.monotonic()

    say(
        f"[rapida] esperando '{args.wait_event}' en {state_path} "
        f"(timeout {args.wait_timeout:.0f}s)"
    )
    t_wait = time.monotonic()
    while True:
        if STOP:
            raise Detenido()
        # Leer el estado ANTES de mirar si el listener murió: si alcanzó a
        # escribir APOGEO y después se cayó, igual hay que arrancar.
        estado, _age = _leer_estado(state_path)
        if _evento_coincide(estado, args.wait_event):
            say(
                f"[rapida] evento '{args.wait_event}' a los "
                f"{time.monotonic() - t_wait:.1f}s; arranca la captura"
            )
            return time.monotonic()
        if args.stop_event and _evento_coincide(estado, args.stop_event):
            raise PreflightError(
                f"ya se observó '{args.stop_event}' antes de '{args.wait_event}'; "
                "no tiene sentido capturar después del aterrizaje."
            )
        if listener is not None and listener.poll() is not None:
            raise PreflightError(
                f"uart_listener terminó (exit={listener.returncode}) mientras "
                f"esperaba '{args.wait_event}'. No se captura a ciegas."
            )
        elapsed = time.monotonic() - t_wait
        if elapsed >= args.wait_timeout:
            raise PreflightError(
                f"timeout de {args.wait_timeout:.0f}s esperando "
                f"'{args.wait_event}'. No se capturó nada."
            )
        _sleep_interruptible(min(0.2, args.wait_timeout - elapsed))


# ── Modo dry-run ────────────────────────────────────────────────────────── #
def _dry_run(args: argparse.Namespace) -> int:
    if args.run_dir:
        run_dir = Path(args.run_dir).expanduser()
    else:
        run_dir = Path(args.out_base).expanduser() / datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )
    state_path = (
        Path(args.state).expanduser() if args.state
        else run_dir / "uart_state.json"
    )
    camera_display = (
        args.camera_cmd if args.camera_cmd.lower() != "auto"
        else "rpicam-still|libcamera-still"
    )
    ejemplo = _comando_captura(
        camera_display if "|" not in camera_display else "rpicam-still",
        run_dir / "mission" / "full_res" / "cam_000.jpg", args,
    )

    print("[dry-run] modo: descenso rápido SIN IA")
    print(f"[dry-run] salida: {run_dir}")
    print(f"[dry-run] frames: {run_dir / 'mission' / 'full_res'}")
    print(f"[dry-run] vis:    {run_dir / 'mission' / 'vis'}")
    print(f"[dry-run] telemetría: {run_dir / 'mission' / 'telemetry.csv'}")
    print(f"[dry-run] state UART: {state_path}")
    print(f"[dry-run] listener: {'no' if args.no_listener else 'sí'} ({args.serial})")
    print(f"[dry-run] wait={args.wait_event!r} stop={args.stop_event!r} "
          f"stop_extra={args.stop_extra}")
    print(f"[dry-run] interval={args.interval:g}s max_frames={args.max_frames} "
          f"max_seconds={args.max_seconds:g}s "
          f"max_after_apogee={args.max_after_apogee:g}s")
    print(f"[dry-run] stop_state_age={args.stop_state_age:g}s "
          f"sharp_min={args.sharp_min:g} "
          f"gyro_max_dps={args.gyro_max_dps:g} warmup={args.warmup}")
    print(f"[dry-run] cámara: {camera_display}")
    print("[dry-run] comando: " + " ".join(ejemplo))
    print("[dry-run] no se crea nada, no se abre la cámara ni se lanza el listener")

    if not args.check_camera:
        print("[dry-run] cámara: no verificada (usá --check-camera para probarla)")
        return EXIT_OK

    try:
        ocupados = _procesos_camara()
        if ocupados:
            raise PreflightError(
                "la cámara parece ocupada por:\n  " + "\n  ".join(ocupados[:6])
            )
        camera = _resolver_camara(args.camera_cmd)
        info = _verificar_camara(camera)
        print(f"[dry-run] cámara OK: {camera}")
        if info:
            print(info)
        return EXIT_OK
    except PreflightError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr, flush=True)
        return EXIT_PREFLIGHT


# ── Ejecución ───────────────────────────────────────────────────────────── #
def ejecutar(args: argparse.Namespace) -> int:
    t_inicio = time.monotonic()
    resumen: dict[str, Any] = {
        "modo": "descenso_rapido_sin_ia",
        "started_utc": _utc_now(),
        "interval_s": args.interval,
        "max_frames": args.max_frames,
        "max_seconds": args.max_seconds,
        "max_after_apogee_s": args.max_after_apogee,
        "stop_state_age_s": args.stop_state_age,
        "sharp_min": args.sharp_min,
        "gyro_max_dps": args.gyro_max_dps,
        "warmup": args.warmup,
        "wait_event": args.wait_event,
        "stop_event": args.stop_event,
        "stop_extra": args.stop_extra,
        "state_max_age_s": args.state_max_age,
        "min_free_mb": args.min_free_mb,
        "width": args.width,
        "height": args.height,
        "quality": args.quality,
        "timeout_ms": args.timeout_ms,
        "shutter_us": args.shutter,
        "gain": args.gain,
    }
    run_dir = mission = full = vis = state_path = None
    log = listener = listener_log = lock_fh = csvf = jsonl = None
    frames_ok = frames_error = attempts = 0
    same_position_count = 0
    previous_frame: Path | None = None
    capture_times: list[float] = []
    period_times: list[float] = []
    warnings: list[str] = []
    session_start: float | None = None
    stop_reason: str | None = None
    rc = EXIT_FATAL
    say = None

    try:
        if args.dry_run:
            return _dry_run(args)

        lock_fh = _adquirir_lock(args.lock_file)
        ocupados = _procesos_camara()
        if ocupados:
            raise PreflightError(
                "la cámara está ocupada por otro proceso:\n  "
                + "\n  ".join(ocupados[:6])
                + "\n  Cerrá cansat-vuelo/cansat-fotos/camara_en_vivo.py y reintentá."
            )

        camera = _resolver_camara(args.camera_cmd)
        camera_info = _verificar_camara(camera)
        resumen["camera"] = camera
        resumen["camera_info"] = camera_info

        run_dir, mission, full, vis = _preparar_salida(args)
        resumen.update({
            "run_dir": str(run_dir),
            "mission_dir": str(mission),
            "full_res_dir": str(full),
            "vis_dir": str(vis),
            "telemetry_csv": str(mission / "telemetry.csv"),
            "telemetry_jsonl": str(mission / "telemetry.jsonl"),
        })
        resumen["free_mb_start"] = round(_free_mb(mission), 1)

        log = (run_dir / "descenso_rapido.log").open("w", encoding="utf-8")

        def say(msg: str) -> None:
            line = f"[{datetime.now().strftime('%H:%M:%S')}] {msg}"
            print(line, flush=True)
            if log is not None:
                log.write(line + "\n")
                log.flush()

        def warn(msg: str) -> None:
            warnings.append(msg)
            say(f"[WARN] {msg}")

        state_path = Path(args.state).expanduser() if args.state else (
            run_dir / "uart_state.json"
        )
        resumen["uart_state"] = str(state_path)
        say(
            f"[rapida] salida={run_dir} cámara={camera} "
            f"{args.width}x{args.height} q={args.quality}"
        )
        say(
            f"[rapida] interval={args.interval:g}s frames<={args.max_frames} "
            f"seconds<={args.max_seconds:g} free>={args.min_free_mb:g}MB"
        )

        listener, listener_log = _iniciar_listener(args, run_dir, state_path, say)
        if listener is not None:
            resumen["listener_pid"] = listener.pid

        if args.warmup:
            warm = run_dir / "warmup.jpg"
            say("[rapida] warmup de cámara antes de esperar apogeo")
            try:
                warm_s = _capturar(warm, camera, args)
                say(f"[rapida] warmup OK en {warm_s * 1000:.0f} ms")
                resumen["warmup_ms"] = round(warm_s * 1000)
            except CapturaError as exc:
                warn(f"warmup falló (sigo igual): {exc}")
            finally:
                with contextlib.suppress(OSError):
                    warm.unlink()

        session_start = _esperar_evento(args, state_path, listener, say)
        resumen["session_start_utc"] = _utc_now()

        csvf = (mission / "telemetry.csv").open(
            "w", newline="", encoding="utf-8"
        )
        writer = csv.DictWriter(csvf, fieldnames=CSV_HEADER)
        writer.writeheader()
        csvf.flush()
        jsonl = (mission / "telemetry.jsonl").open("w", encoding="utf-8")

        stop_seen = False
        stop_extra_done = 0
        failures_consecutivos = 0
        listener_warned = False
        last_start: float | None = None
        vis_warned = False
        max_capture_s = args.max_seconds
        if args.max_after_apogee > 0:
            max_capture_s = min(max_capture_s, args.max_after_apogee)

        while True:
            if STOP:
                stop_reason = "signal"
                break
            if frames_ok >= args.max_frames:
                stop_reason = "max_frames"
                break
            elapsed = time.monotonic() - session_start
            if elapsed >= max_capture_s:
                stop_reason = (
                    "max_after_apogee"
                    if args.max_after_apogee > 0 and
                    max_capture_s == args.max_after_apogee
                    else "max_seconds"
                )
                break
            free_mb = _free_mb(mission)
            if free_mb < args.min_free_mb:
                warn(
                    f"quedan {free_mb:.0f} MB libres (< {args.min_free_mb:.0f} MB); "
                    "corto para no llenar la SD"
                )
                stop_reason = "low_disk"
                break
            if (listener is not None and listener.poll() is not None
                    and not listener_warned):
                listener_warned = True
                warn(
                    "uart_listener terminó; sigo capturando con el último "
                    "uart_state.json"
                )

            estado, age = _leer_estado(state_path)
            if (args.stop_state_age > 0 and age is not None
                    and elapsed >= 5.0 and age > args.stop_state_age):
                warn(
                    f"UART sin actualizar hace {age:.0f}s "
                    f"(> {args.stop_state_age:.0f}s); corto por seguridad"
                )
                stop_reason = "state_stale"
                break
            if args.stop_event and _evento_coincide(estado, args.stop_event):
                if not stop_seen:
                    stop_seen = True
                    say(f"[rapida] evento '{args.stop_event}' detectado")
                    if args.stop_extra <= 0:
                        stop_reason = "stop_event"
                        break
                if stop_extra_done >= args.stop_extra:
                    stop_reason = "stop_event"
                    break

            target = session_start + attempts * args.interval
            if target > session_start + max_capture_s:
                stop_reason = (
                    "max_after_apogee"
                    if args.max_after_apogee > 0 and
                    max_capture_s == args.max_after_apogee
                    else "max_seconds"
                )
                break
            now = time.monotonic()
            if now < target:
                _sleep_interruptible(target - now)
                continue

            attempts += 1
            idx = attempts - 1
            src = f"cam_{idx:03d}"
            jpg = full / f"{src}.jpg"
            estado, age = _leer_estado(state_path)
            t_cap_start = time.monotonic()
            t_s = t_cap_start - session_start
            capture_utc = _utc_now(ms=True)
            try:
                capture_s = _capturar(jpg, camera, args)
            except Detenido:
                stop_reason = "signal"
                break
            except CapturaError as exc:
                frames_error += 1
                failures_consecutivos += 1
                warn(f"error capturando {src}: {exc}")
                if failures_consecutivos >= args.max_failures:
                    stop_reason = "failures"
                    break
                continue

            failures_consecutivos = 0
            sharp, usable, quality_reason, gyro_mag = _evaluar_calidad(
                jpg, estado, args
            )
            error_vis = _enlazar_vis(jpg, vis / f"{src}_evid.jpg")
            if error_vis and not vis_warned:
                vis_warned = True
                warn(f"no pude crear {vis / f'{src}_evid.jpg'}: {error_vis}")

            fila = _fila_desde_estado(
                estado, src, t_s, age, args.state_max_age,
                capture_utc, capture_s * 1000.0,
            )
            fila["sharp"] = "" if sharp is None else sharp
            fila["usable"] = usable
            fila["quality_reason"] = quality_reason
            fila["gyro_mag_dps"] = (
                "" if gyro_mag is None else round(float(gyro_mag), 1)
            )
            writer.writerow(fila)
            csvf.flush()
            jsonl.write(json.dumps(
                {"frame": fila, "uart_state": estado}, ensure_ascii=False
            ) + "\n")
            jsonl.flush()
            # La foto y su fila tienen que quedar en la SD antes de que el TX
            # corte la Pi después del aterrizaje.
            _sync_disk()

            frames_ok += 1
            capture_times.append(capture_s)
            if last_start is not None:
                period_times.append(t_cap_start - last_start)
            last_start = t_cap_start
            say(
                f"[rapida] {src} t={t_s:.1f}s alt={fila['alt_m']} "
                f"p={fila['p_hpa']} T={fila['temp_c']} "
                f"cap={capture_s * 1000:.0f}ms sharp={fila['sharp']} "
                f"usable={usable} ({quality_reason or 'ok'})"
            )
            if previous_frame is None:
                same_position_count = 1
            else:
                diff = _diferencia_imagen(previous_frame, jpg)
                if diff is None:
                    same_position_count = 1
                elif diff < args.same_position_threshold:
                    same_position_count += 1
                else:
                    same_position_count = 1
                if diff is not None:
                    say(
                        f"[rapida] {src} posicion diff={diff:.2f} "
                        f"iguales={same_position_count}"
                    )
            previous_frame = jpg
            # Desactivado por defecto: un terreno parecido no debe cortar la
            # captura. Se puede habilitar con SAME_POSITION_FRAMES >= 2.
            if (args.same_position_frames >= 2
                    and same_position_count >= args.same_position_frames):
                say(
                    f"[rapida] {same_position_count} imagenes casi iguales; "
                    "corto como aterrizaje"
                )
                stop_reason = "same_position"
                break
            if args.interval > 0 and capture_s > args.interval:
                warn(
                    f"{src} tardó {capture_s:.2f}s > INTERVAL={args.interval:g}s; "
                    "el próximo frame arranca inmediatamente"
                )
            if stop_seen:
                stop_extra_done += 1
                if stop_extra_done >= args.stop_extra:
                    stop_reason = "stop_event"
                    break

        stop_reason = stop_reason or "unknown"
        resumen["stop_reason"] = stop_reason
        if session_start is not None:
            resumen["capture_duration_s"] = round(
                time.monotonic() - session_start, 2
            )
        if stop_reason in {"max_frames", "max_seconds", "max_after_apogee",
                           "stop_event", "low_disk", "signal",
                           "same_position", "state_stale"}:
            rc = EXIT_OK if frames_ok > 0 else EXIT_NO_FRAMES
        else:
            rc = EXIT_FATAL
        resumen["frames_ok"] = frames_ok
        resumen["frames_error"] = frames_error
        resumen["attempts"] = attempts
        say(
            f"[rapida] fin: {frames_ok} frames OK, {frames_error} errores, "
            f"motivo={stop_reason}"
        )
    except PreflightError as exc:
        resumen["stop_reason"] = "preflight"
        resumen["error"] = str(exc)
        rc = EXIT_PREFLIGHT
        if log is not None:
            log.write(f"[ERROR] {exc}\n")
            log.flush()
        raise
    except Detenido:
        stop_reason = "signal"
        resumen["stop_reason"] = stop_reason
        rc = EXIT_OK if frames_ok > 0 else EXIT_NO_FRAMES
    except Exception as exc:  # nunca dejar la cámara tomada por una excepción
        resumen["stop_reason"] = "error"
        resumen["error"] = f"{type(exc).__name__}: {exc}"
        if log is not None:
            log.write(traceback.format_exc() + "\n")
            log.flush()
        print(f"[ERROR] {resumen['error']}", file=sys.stderr, flush=True)
        rc = EXIT_FATAL
    finally:
        with contextlib.suppress(Exception):
            if csvf is not None:
                csvf.close()
        with contextlib.suppress(Exception):
            if jsonl is not None:
                jsonl.close()
        if listener is not None:
            _terminate_proc(listener, sig=signal.SIGINT, name="uart_listener")
        with contextlib.suppress(Exception):
            if listener_log is not None:
                listener_log.close()

        resumen.update({
            "ended_utc": _utc_now(),
            "duration_s": round(time.monotonic() - t_inicio, 2),
            "frames_ok": frames_ok,
            "frames_error": frames_error,
            "attempts": attempts,
            "stop_reason": resumen.get("stop_reason") or stop_reason or "unknown",
            "rc": rc,
            "warnings": warnings,
            "free_mb_end": (round(_free_mb(mission), 1) if mission else None),
        })
        if capture_times:
            resumen["capture_s_min"] = round(min(capture_times), 3)
            resumen["capture_s_max"] = round(max(capture_times), 3)
            resumen["capture_s_avg"] = round(
                sum(capture_times) / len(capture_times), 3
            )
        if period_times:
            resumen["period_s_avg"] = round(
                sum(period_times) / len(period_times), 3
            )
        if run_dir is not None:
            _escribir_resumen(run_dir / "descenso_rapido.json", resumen)
        with contextlib.suppress(Exception):
            if lock_fh is not None:
                lock_fh.close()
        with contextlib.suppress(Exception):
            if log is not None:
                log.close()
    return rc


# ── CLI ─────────────────────────────────────────────────────────────────── #
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description=(
            "Captura rápida de fotos para el descenso del CANSAT, sin IA a "
            "bordo. Espera APOGEO por UART y corta con ATERRIZAJE."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    ap.add_argument("--interval", type=float,
                    default=_env_float("INTERVAL", 2.0),
                    help="segundos entre inicios de captura (0 = lo más rápido)")
    ap.add_argument("--max-frames", type=int,
                    default=_env_int("MAX_FRAMES", _env_int("FRAMES", 150)),
                    help="tope de fotos capturadas")
    ap.add_argument("--max-seconds", type=float,
                    default=_env_float("MAX_SECONDS", 300.0),
                    help="tope de tiempo desde el evento de inicio")
    ap.add_argument("--max-after-apogee", type=float,
                    default=_env_float("MAX_AFTER_APOGEE", 180.0),
                    help="tope duro de captura después del apogeo, aunque "
                         "nunca llegue ATERRIZAJE (0 = usar --max-seconds)")
    ap.add_argument("--wait-event", default=_env_str("WAIT_EVENT", "apogeo"),
                    help="evento UART para empezar (vacío = inmediato)")
    ap.add_argument("--no-wait", action="store_true",
                    default=_env_bool("NO_WAIT", False),
                    help="no esperar evento; capturar ya (prueba de banco)")
    ap.add_argument("--wait-timeout", type=float,
                    default=_env_float(
                        "WAIT_EVENT_TIMEOUT", _env_float("WAIT_TIMEOUT", 1800.0)
                    ),
                    help="máximo a esperar el evento de inicio")
    ap.add_argument("--stop-event", default=_env_str("STOP_EVENT", "aterrizaje"),
                    help="evento UART para cortar (vacío = no escuchar)")
    ap.add_argument("--stop-extra", type=int,
                    default=_env_int("STOP_EVENT_EXTRA", 0),
                    help="frames extra después del evento de fin")
    ap.add_argument("--out-base", default=_env_str("OUT_BASE", "/home/pi/vuelos"),
                    help="carpeta base; se crea <TS>/mission")
    ap.add_argument("--run-dir", default=_env_str("RUN_DIR", ""),
                    help="carpeta exacta (debe estar vacía); no se borra nada")
    ap.add_argument("--state", default=_env_str("STATE", ""),
                    help="uart_state.json (default: <run>/uart_state.json); "
                         "si es externo, usar también --no-listener")
    ap.add_argument("--serial", default=_env_str("UART_PORT", "/dev/serial0"),
                    help="puerto UART de la Heltec")
    ap.add_argument("--no-listener", action="store_true",
                    default=_env_bool("NO_LISTENER", False),
                    help="no lanzar uart_listener.py (usar state externo)")
    ap.add_argument("--camera-cmd", default=_env_str("CAMERA_CMD", "auto"),
                    help="rpicam-still, libcamera-still, ruta o 'auto'")
    ap.add_argument("--width", type=int, default=_env_int("WIDTH", 2028),
                    help="ancho de la foto")
    ap.add_argument("--height", type=int, default=_env_int("HEIGHT", 1520),
                    help="alto de la foto")
    ap.add_argument("--quality", type=int, default=_env_int("QUALITY", 90),
                    help="calidad JPEG (1-100)")
    ap.add_argument("--timeout-ms", type=int,
                    default=_env_int("TIMEOUT_MS", 1),
                    help="ms de estabilización de rpicam antes del still "
                         "(1 = inmediato; subir si el color sale raro)")
    ap.add_argument("--shutter", type=int, default=_env_int("SHUTTER", 8000),
                    help="exposición en µs (0 = automática)")
    ap.add_argument("--gain", type=float, default=_env_float("GAIN", 16.0),
                    help="ganancia analógica (0 = automática)")
    ap.add_argument("--capture-timeout", type=float,
                    default=_env_float("CAPTURE_TIMEOUT", 12.0),
                    help="máximo por foto antes de matar rpicam-still")
    ap.add_argument("--max-failures", type=int,
                    default=_env_int("MAX_FAILURES", 3),
                    help="errores de captura consecutivos antes de abortar")
    ap.add_argument("--same-position-frames", type=int,
                    default=_env_int("SAME_POSITION_FRAMES", 0),
                    help="0 = no cortar por terreno parecido; >=2 = cortar "
                         "si N imágenes consecutivas son casi iguales")
    ap.add_argument("--same-position-threshold", type=float,
                    default=_env_float("SAME_POSITION_THRESHOLD", 2.0),
                    help="diferencia media 0-255 para considerar misma posición")
    ap.add_argument("--min-free-mb", type=float,
                    default=_env_float("MIN_FREE_MB", 200.0),
                    help="cortar si quedan menos MB libres")
    ap.add_argument("--state-max-age", type=float,
                    default=_env_float("STATE_MAX_AGE", 10.0),
                    help="antigüedad a partir de la cual state_stale=1")
    ap.add_argument("--stop-state-age", type=float,
                    default=_env_float("STOP_STATE_AGE", 30.0),
                    help="cortar si el UART lleva más de estos segundos sin "
                         "actualizar (0 = no cortar por ese motivo)")
    ap.add_argument("--sharp-min", type=float,
                    default=_env_float("SHARP_MIN", 20.0),
                    help="varianza mínima del Laplaciano para marcar usable=1 "
                         "(sólo marca; nunca borra)")
    ap.add_argument("--gyro-max-dps", type=float,
                    default=_env_float("GYRO_MAX_DPS", 250.0),
                    help="giro máximo en °/s para marcar usable=1 "
                         "(sólo marca; nunca borra)")
    ap.add_argument("--warmup", action="store_true",
                    default=_env_bool("WARMUP", False),
                    help="hacer una captura de calentamiento antes de esperar "
                         "el apogeo y descartarla")
    ap.add_argument("--lock-file",
                    default=_env_str(
                        "LOCK_FILE",
                        str(Path(tempfile.gettempdir()) / "cansat-camera.lock"),
                    ),
                    help="lock para impedir dos capturas simultáneas")
    ap.add_argument("--dry-run", action="store_true",
                    help="mostrar el plan y salir; no toca cámara ni UART")
    ap.add_argument("--check-camera", action="store_true",
                    help="con --dry-run, verificar cámara y procesos ocupados")
    args = ap.parse_args(argv)

    if args.no_wait:
        args.wait_event = ""
    if args.interval < 0:
        ap.error("--interval debe ser >= 0")
    if args.max_frames < 1:
        ap.error("--max-frames debe ser >= 1")
    if args.max_seconds <= 0:
        ap.error("--max-seconds debe ser > 0")
    if args.max_after_apogee < 0:
        ap.error("--max-after-apogee debe ser >= 0")
    if args.wait_timeout < 0:
        ap.error("--wait-timeout debe ser >= 0")
    if args.stop_extra < 0:
        ap.error("--stop-extra debe ser >= 0")
    if args.width <= 0 or args.height <= 0:
        ap.error("--width/--height deben ser > 0")
    if not (1 <= args.quality <= 100):
        ap.error("--quality debe estar entre 1 y 100")
    if args.timeout_ms < 0:
        ap.error("--timeout-ms debe ser >= 0")
    if args.shutter < 0:
        ap.error("--shutter debe ser >= 0")
    if args.gain < 0:
        ap.error("--gain debe ser >= 0")
    if args.capture_timeout <= 0:
        ap.error("--capture-timeout debe ser > 0")
    if args.max_failures < 1:
        ap.error("--max-failures debe ser >= 1")
    if args.same_position_frames != 0 and args.same_position_frames < 2:
        ap.error("--same-position-frames debe ser 0 o >= 2")
    if args.same_position_threshold < 0:
        ap.error("--same-position-threshold debe ser >= 0")
    if args.min_free_mb < 0:
        ap.error("--min-free-mb debe ser >= 0")
    if args.state_max_age < 0:
        ap.error("--state-max-age debe ser >= 0")
    if args.stop_state_age < 0:
        ap.error("--stop-state-age debe ser >= 0")
    if args.sharp_min < 0:
        ap.error("--sharp-min debe ser >= 0")
    if args.gyro_max_dps < 0:
        ap.error("--gyro-max-dps debe ser >= 0")
    if not args.run_dir and not args.out_base:
        ap.error("--out-base no puede estar vacío")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _instalar_handlers()
    try:
        return ejecutar(args)
    except PreflightError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr, flush=True)
        return EXIT_PREFLIGHT
    except Detenido:
        return EXIT_OK
    except KeyboardInterrupt:
        return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
