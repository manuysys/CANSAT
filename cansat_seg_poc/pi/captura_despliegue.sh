#!/bin/bash
# Captura automatica de descenso: precalienta camara/NPU, espera el evento
# APOGEO del MPU/BME y toma fotos cada INTERVAL segundos hasta el evento
# ATERRIZAJE (o hasta FRAMES como tope de seguridad).
#
# Uso (en la Pi, antes de lanzar):
#   bash pi/captura_despliegue.sh
#   FRAMES=180 INTERVAL=2 bash pi/captura_despliegue.sh
#
# Para banco/fotos de tierra no usar este script: usar
#   FRAMES=3 bash pi/demo_capture.sh
# porque este espera el despegue.
set -uo pipefail
cd /home/pi/cansat_seg_poc || { echo "[ERROR] falta /home/pi/cansat_seg_poc"; exit 1; }

export FRAMES="${FRAMES:-120}"
export INTERVAL="${INTERVAL:-2}"
export WAIT_EVENT="${WAIT_EVENT:-apogeo}"
export WAIT_EVENT_TIMEOUT="${WAIT_EVENT_TIMEOUT:-1800}"
export STOP_EVENT="${STOP_EVENT:-aterrizaje}"
export STOP_EVENT_EXTRA="${STOP_EVENT_EXTRA:-2}"

echo "[auto] precalentando camara/NPU y esperando '$WAIT_EVENT'..."
echo "[auto] captura cada ${INTERVAL}s; corte por '$STOP_EVENT'"
echo "[auto] tope de seguridad: ${FRAMES} frames"

bash pi/run_flight.sh
