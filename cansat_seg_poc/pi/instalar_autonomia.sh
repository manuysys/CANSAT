#!/bin/bash
# Instalador OFFLINE de autonomía de la Pi (no usa WiFi ni internet).
#
# Uso, en la Pi:
#   sudo bash pi/instalar_autonomia.sh fotos
#   sudo bash pi/instalar_autonomia.sh despliegue
#   sudo bash pi/instalar_autonomia.sh rapido
#
# - fotos:      saca 3 fotos 25 s después de arrancar.
# - despliegue: espera el evento APOGEO y corre el pipeline completo.
# - rapido:     espera APOGEO y saca fotos cada 2 s sin IA; la IA va en la PC.
#
# Deja habilitado UN solo servicio de cámara. No toca WiFi ni la configuración
# de red. Si la cámara no está detectada, igual deja todo listo y avisa.
set -euo pipefail

MODE="${1:-fotos}"
case "$MODE" in
  fotos)      SERVICIO="cansat-fotos" ;;
  despliegue) SERVICIO="cansat-despliegue" ;;
  rapido)     SERVICIO="cansat-descenso-rapido" ;;
  *) echo "Uso: sudo bash pi/instalar_autonomia.sh [fotos|despliegue|rapido]"; exit 2 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
  echo "[ERROR] ejecutalo con sudo."
  exit 1
fi

REPO="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO"

echo "[auto] repositorio: $REPO"
echo "[auto] modo: $MODE -> $SERVICIO"

chmod +x pi/captura_tierra_auto.sh pi/captura_despliegue.sh \
  pi/run_flight.sh pi/demo_capture.sh pi/captura_rapida.py

# Copiar unidades y recargar systemd.
install -m 0644 pi/cansat-fotos.service /etc/systemd/system/cansat-fotos.service
install -m 0644 pi/cansat-despliegue.service /etc/systemd/system/cansat-despliegue.service
install -m 0644 pi/cansat-descenso-rapido.service /etc/systemd/system/cansat-descenso-rapido.service
systemctl daemon-reload

# Nunca dejar dos servicios peleando por la cámara (incluye el modo rápido).
for s in cansat-vuelo cansat-fotos cansat-despliegue cansat-descenso-rapido; do
  systemctl stop "$s" 2>/dev/null || true
  systemctl disable "$s" 2>/dev/null || true
done
systemctl enable "$SERVICIO"

echo
echo "[auto] servicio habilitado: $SERVICIO"
systemctl is-enabled "$SERVICIO" || true

echo
if rpicam-hello --list-cameras 2>&1 | grep -q "imx500"; then
  echo "[OK] cámara IMX500 detectada."
  echo "     Para probar ahora:  sudo systemctl start $SERVICIO"
  CAM_OK=1
else
  echo "[WARN] la cámara NO está detectada todavía."
  echo "       Revisá el flex/conector. Cuando aparezca en 'rpicam-hello --list-cameras',"
  echo "       ejecutá:  sudo systemctl reset-failed $SERVICIO && sudo systemctl start $SERVICIO"
  CAM_OK=0
fi

echo
echo "[auto] al próximo arranque:"
if [ "$MODE" = "fotos" ]; then
  echo "       espera 25 s y saca 3 fotos."
elif [ "$MODE" = "rapido" ]; then
  echo "       espera apogeo y saca una foto cada 2 s hasta aterrizaje."
  echo "       La IA pesada se corre después en la PC."
else
  echo "       precalienta cámara/NPU, espera apogeo y captura hasta aterrizaje."
fi
echo "       Las fotos quedan en /home/pi/vuelos/<TS>/mission"
echo "       y se copian a /boot/firmware/vuelos_demo/<TS>/mission."
echo
echo "[auto] no se modificó la configuración WiFi."
exit 0
