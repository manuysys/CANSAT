#!/bin/bash
# Captura de fotos de tierra SIN red: se ejecuta sola al arrancar la Pi.
#
# Instalación (una sola vez, con la Pi accesible):
#   chmod +x /home/pi/cansat_seg_poc/pi/captura_tierra_auto.sh
#   sudo cp pi/cansat-fotos.service /etc/systemd/system/
#   sudo systemctl daemon-reload
#   sudo systemctl enable cansat-fotos
#
# Después alcanza con darle energía a la Pi: espera DELAY segundos (para que
# arranque la cámara), saca FRAMES fotos y las deja en /boot/firmware para
# leerlas desde Windows. No usa WiFi.
set -uo pipefail
cd /home/pi/cansat_seg_poc || { echo "[ERROR] falta /home/pi/cansat_seg_poc"; exit 1; }

DELAY="${DELAY:-25}"
FRAMES="${FRAMES:-3}"
echo "[auto-fotos] esperando ${DELAY}s para que arranque la camara..."
sleep "$DELAY"
echo "[auto-fotos] capturando ${FRAMES} frames..."
FRAMES="$FRAMES" bash pi/demo_capture.sh
RC=$?
echo "[auto-fotos] fin con exit=$RC"
exit "$RC"
