#!/bin/bash
# Repara el rootfs de la Pi desde Linux, sin formatear:
#  - monta la partición ext4 de la SD;
#  - crea un perfil NetworkManager persistente para HugoWifi;
#  - desactiva el servicio cansat-descenso-rapido;
#  - saca systemd.run/systemd.mask del cmdline.
# Uso: ejecutar COMO ROOT desde la carpeta bootfs de la SD:
#   sudo bash reparar_rootfs.sh
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "[ERROR] Ejecutá con sudo: sudo bash reparar_rootfs.sh" >&2
  exit 1
fi

BOOTMNT="$(findmnt -n -o TARGET -T "$0")"
if [ -z "$BOOTMNT" ] || [ ! -f "$BOOTMNT/cmdline.txt" ]; then
  echo "[ERROR] Este script tiene que estar en la partición bootfs de la SD." >&2
  exit 1
fi
BOOTDEV="$(findmnt -n -o SOURCE -T "$BOOTMNT")"
DISK="/dev/$(lsblk -no PKNAME "$BOOTDEV" | head -n1)"
ROOTDEV="${DISK}2"
ROOTMNT="/mnt/cansat_rootfs"
LOG="$BOOTMNT/rootfs_fix.log"

exec > >(tee -a "$LOG") 2>&1
echo "=== reparar_rootfs $(date -Is) ==="
echo "bootfs: $BOOTDEV ($BOOTMNT)"
echo "rootfs: $ROOTDEV"

if [ ! -b "$ROOTDEV" ]; then
  echo "[ERROR] No encuentro $ROOTDEV. Revisá lsblk." >&2
  exit 1
fi

mkdir -p "$ROOTMNT"
if ! mountpoint -q "$ROOTMNT"; then
  if ! mount "$ROOTDEV" "$ROOTMNT"; then
    echo "[WARN] mount falló; intento fsck..."
    e2fsck -y "$ROOTDEV"
    mount "$ROOTDEV" "$ROOTMNT"
  fi
fi

PSK="$(sed -n 's/.*password "\([^"]*\)".*/\1/p' "$BOOTMNT/wifi_once.sh" | head -n1)"
if [ -z "$PSK" ]; then
  echo "[ERROR] No pude leer la clave WiFi de wifi_once.sh" >&2
  umount "$ROOTMNT" || true
  exit 1
fi

CONNDIR="$ROOTMNT/etc/NetworkManager/system-connections"
mkdir -p "$CONNDIR"
UUID="$(cat /proc/sys/kernel/random/uuid)"
cat > "$CONNDIR/HugoWifi.nmconnection" <<EOF
[connection]
id=HugoWifi
uuid=$UUID
type=wifi
interface-name=wlan0
autoconnect=true
autoconnect-priority=100
autoconnect-retries=0

[wifi]
mode=infrastructure
ssid=HugoWifi

[wifi-security]
key-mgmt=wpa-psk
psk=$PSK

[ipv4]
method=auto

[ipv6]
method=auto
EOF
chown 0:0 "$CONNDIR/HugoWifi.nmconnection"
chmod 600 "$CONNDIR/HugoWifi.nmconnection"

# Desactivar el servicio que quedó esperando UART/cámara al arranque.
rm -f "$ROOTMNT/etc/systemd/system/multi-user.target.wants/cansat-descenso-rapido.service"

# Sacar los parches del cmdline para volver al arranque normal.
CMDLINE="$BOOTMNT/cmdline.txt"
cp -f "$CMDLINE" "$CMDLINE.bak-rootfs-$(date +%Y%m%d-%H%M%S)"
sed -i \
  -e 's# systemd.run=/bin/sh /boot/firmware/wifi_once.sh##' \
  -e 's# systemd.run_success_action=none##' \
  -e 's# systemd.run_failure_action=none##' \
  -e 's# systemd.mask=cansat-descenso-rapido.service##' \
  "$CMDLINE"

sync
echo "--- perfil ---"
ls -l "$CONNDIR/HugoWifi.nmconnection"
echo "--- cmdline ---"
cat "$CMDLINE"
echo "--- servicio desactivado ---"
ls -l "$ROOTMNT/etc/systemd/system/multi-user.target.wants/" 2>/dev/null | grep cansat || true

umount "$ROOTMNT"
sync
echo "=== LISTO $(date -Is) ==="
