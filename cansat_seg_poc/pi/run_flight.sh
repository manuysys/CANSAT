#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════════
#  run_flight.sh — vuelo autónomo (se corre EN la Pi)
# ═══════════════════════════════════════════════════════════════════════════
#  Cadena: Heltec (UART GPIO15, sensores reales) → listener → pipeline con la
#  AI Camera (tiny@224 + detección YOLO11n on-sensor) → telemetría en la SD.
#  El daño/flood/fuego/severidad corren POST-VUELO en la PC.
#
#  Uso manual:     FRAMES=20 bash pi/run_flight.sh
#  Arranque auto:  sudo systemctl enable cansat-vuelo   (ver guia §7)
#                  (o crontab -e → @reboot /home/pi/cansat_seg_poc/pi/run_flight.sh)
#
#  Variables: FRAMES (default 1000 = hasta cortar energía), OUT_BASE, DET_MODEL.
set -uo pipefail
cd /home/pi/cansat_seg_poc || { echo "[ERROR] falta /home/pi/cansat_seg_poc"; exit 1; }
# shellcheck disable=SC1091
source venv/bin/activate || { echo "[ERROR] falta el venv (correr pi/instalar_en_pi.sh)"; exit 1; }

FRAMES="${FRAMES:-1000}"
# Vuelo de 100 s: FRAMES=16 (~6.1 s/frame medido en la Pi Zero v1).
# Vuelo real: WAIT_EVENT=apogeo hace que el pipeline precaliente cámara/NPU y
# espere el evento del MPU/BME antes de capturar. La Pi se enciende al detectar
# el despegue, así que el arranque queda fuera de la ventana de descenso.
# Para banco/demo, dejar WAIT_EVENT vacío (default).
WAIT_EVENT="${WAIT_EVENT:-}"
WAIT_EVENT_TIMEOUT="${WAIT_EVENT_TIMEOUT:-120}"
STOP_EVENT="${STOP_EVENT:-}"
STOP_EVENT_EXTRA="${STOP_EVENT_EXTRA:-2}"
INTERVAL="${INTERVAL:-0}"
OUT_BASE="${OUT_BASE:-/home/pi/vuelos}"
TS=$(date +%Y%m%d_%H%M%S)
OUT="$OUT_BASE/$TS"
STATE="$OUT/uart_state.json"
mkdir -p "$OUT"

# La AI Camera es exclusiva: si el visor de foco quedo abierto, Picamera2
# espera ~2 min y termina con "Device or resource busy". Mejor fallar rapido.
if pgrep -f '[c]amara_en_vivo.py' >/dev/null 2>&1; then
    echo "[ERROR] pi/camara_en_vivo.py esta usando la camara."
    echo "        Cerralo (Ctrl+C) y volve a intentar; la captura necesita la camara libre."
    exit 1
fi

# Detector del NPU: YOLO11n (mAP 0.374) si está; si no, el SSD del apt (0.218).
DET_MODEL="${DET_MODEL:-/home/pi/cansat_seg_poc/models_rpk/yolo11n_pp.rpk}"
[ -f "$DET_MODEL" ] || DET_MODEL="/usr/share/imx500-models/imx500_network_ssd_mobilenetv2_fpnlite_320x320_pp.rpk"

echo "[$(date -Is)] inicio de vuelo → $OUT ($FRAMES frames)" | tee -a "$OUT/vuelo.log"

# Listener UART (si la Heltec no emite, el pipeline sigue con atmósfera
# simulada: no se cae).
python uart_listener.py --port /dev/serial0 \
    --out "$OUT/uart_log.jsonl" --state "$STATE" --overwrite \
    > "$OUT/uart_listener.log" 2>&1 &
LISTENER=$!
sleep 3
if [ -s "$STATE" ]; then
    echo "[$(date -Is)] UART OK: llegaron paquetes de la Heltec" >> "$OUT/vuelo.log"
else
    echo "[$(date -Is)] [WARN] UART sin paquetes: atmósfera simulada" >> "$OUT/vuelo.log"
fi

python mission_pipeline.py --camera --frames "$FRAMES" --interval "$INTERVAL" \
    --wait-event "$WAIT_EVENT" --wait-event-timeout "$WAIT_EVENT_TIMEOUT" \
    --stop-event "$STOP_EVENT" --stop-event-extra "$STOP_EVENT_EXTRA" \
    --no-damage --overwrite \
    --onnx outputs/cansat_seg_terrain_tiny_224.onnx --img-size 224 \
    --color-norm \
    --det-backend imx500 --imx500-model "$DET_MODEL" --shutter 8000 --gain 16 \
    --uart-state "$STATE" \
    --pop-density 1500 \
    --out-dir "$OUT/mission" >> "$OUT/vuelo.log" 2>&1
RC=$?
kill "$LISTENER" 2>/dev/null || true
wait "$LISTENER" 2>/dev/null || true

if [ "$RC" -eq 0 ]; then
    echo "[$(date -Is)] vuelo terminado OK ($FRAMES frames)" >> "$OUT/vuelo.log"
else
    echo "[$(date -Is)] [ERROR] el pipeline terminó con exit=$RC" >> "$OUT/vuelo.log"
fi
exit "$RC"
