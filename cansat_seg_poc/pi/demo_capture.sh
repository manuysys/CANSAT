#!/bin/bash
# Captura una misión corta y la deja lista para llevar a la PC.
#
# Uso (en la Pi):
#   FRAMES=5 bash pi/demo_capture.sh
#
# 1. Corre el pipeline de vuelo (cámara + NPU + UART).
# 2. Copia la misión a /boot/firmware/vuelos_demo/<TS>/mission, que Windows
#    SÍ puede leer al sacar la microSD (la raíz ext4 no se puede montar en
#    Windows sin drivers).
# 3. Deja la misión original en /home/pi/vuelos/<TS>/mission para el pull WiFi.
#
# No apaga la Pi: eso lo hacés vos cuando estés listo para sacar la SD.
set -uo pipefail

cd /home/pi/cansat_seg_poc || { echo "[ERROR] falta /home/pi/cansat_seg_poc"; exit 1; }
FRAMES="${FRAMES:-3}"

echo "[demo] capturando $FRAMES frames..."
echo "[demo] 3-5 frames es lo recomendado; 15 frames tarda ~2:20 en la Pi."
FRAMES="$FRAMES" bash pi/run_flight.sh
RC=$?
if [ "$RC" -ne 0 ]; then
    echo "[ERROR] el pipeline terminó con exit=$RC"
    exit "$RC"
fi

D=$(ls -1dt /home/pi/vuelos/*/ 2>/dev/null | head -1)
if [ -z "${D:-}" ]; then
    echo "[ERROR] no encontré la carpeta del vuelo"
    exit 1
fi
D=${D%/}
TS=$(basename "$D")
echo "[demo] vuelo: $D"
echo "[demo] frames: $(ls -1 "$D/mission/vis" 2>/dev/null | wc -l)"

BOOT=/boot/firmware
DEST="$BOOT/vuelos_demo/$TS"
if [ -d "$BOOT" ]; then
    if sudo -n mkdir -p "$DEST" 2>/dev/null; then
        if sudo -n cp -r "$D/mission" "$DEST/" 2>/dev/null; then
            for f in vuelo.log uart_log.jsonl uart_state.json; do
                [ -f "$D/$f" ] && sudo -n cp "$D/$f" "$DEST/" 2>/dev/null || true
            done
            sudo -n sync
            echo "[demo] exportado a la partición bootfs:"
            echo "       $DEST/mission"
        else
            echo "[WARN] no pude copiar a $DEST (¿espacio en bootfs?)"
        fi
    else
        echo "[WARN] no pude crear $DEST; usá el pull por WiFi"
    fi
else
    echo "[WARN] no existe $BOOT; usá el pull por WiFi"
fi

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
echo "=== Listo ==="
echo "En la PC (PowerShell), después de salir de la Pi con: exit"
echo "  scp -r pi@${IP:-<ip>}:$D/mission C:\\CANSAT_DEMO\\mission"
echo
echo "SD (Windows):"
echo "  1) sudo shutdown -h now"
echo "  2) esperá que el LED deje de parpadear y sacá la microSD"
echo "  3) en la PC abrí la unidad 'bootfs'"
echo "  4) la carpeta es: vuelos_demo/$TS/mission"
echo
echo "En la PC, para importar y correr las IAs pesadas:"
echo "  cd EstacionTerrena_MuestreoDeDatos"
echo "  python tools/demo_mision.py --src C:\\CANSAT_DEMO\\mission"
