#!/bin/bash
# preparar_sd.sh — prepara la microSD de la Pi para USB Ethernet gadget.
# Para Ubuntu/Debian. Se ejecuta con: sudo bash preparar_sd.sh
set -euo pipefail

say() { printf '\n== %s ==\n' "$*"; }

say "Buscando la particion bootfs"
# PATH da /dev/sdb1 limpio; NAME puede traer caracteres de arbol (├─).
dev=$(lsblk -o PATH,LABEL,FSTYPE -pn 2>/dev/null | awk '$2=="bootfs" {print $1; exit}')
if [ -z "${dev:-}" ]; then
  dev=$(lsblk -o NAME,LABEL,FSTYPE -pn 2>/dev/null | awk '$2=="bootfs" {print $1; exit}' | sed -E 's/^[^/]*//')
fi
if [ -z "${dev:-}" ]; then
  echo "No encontre una particion con etiqueta 'bootfs'. Particiones disponibles:"
  lsblk -o NAME,SIZE,LABEL,FSTYPE,MOUNTPOINT
  read -rp "Escribi el dispositivo de bootfs (ej. /dev/sdb1): " dev
  dev=$(printf '%s' "$dev" | sed -E 's/^[^/]*//; s/[[:space:]]+$//')
fi
[ -b "$dev" ] || { echo "No existe el dispositivo $dev"; exit 1; }

existing=$(lsblk -no MOUNTPOINT "$dev" | head -n1)
if [ -n "$existing" ]; then
  mnt="$existing"
  sudo mount -o remount,rw "$mnt" 2>/dev/null || true
else
  mnt=$(mktemp -d)
  sudo mount "$dev" "$mnt"
fi

config="$mnt/config.txt"
cmdline="$mnt/cmdline.txt"
if [ ! -f "$config" ] || [ ! -f "$cmdline" ]; then
  echo "En $mnt no estan config.txt/cmdline.txt. No parece la particion bootfs."
  exit 1
fi

say "Backup"
stamp=$(date +%Y%m%d-%H%M%S)
sudo cp "$config"  "$mnt/config.txt.bak-$stamp"
sudo cp "$cmdline" "$mnt/cmdline.txt.bak-$stamp"
echo "config.txt.bak-$stamp / cmdline.txt.bak-$stamp"

say "config.txt: dtoverlay=dwc2"
if ! grep -qE '^[[:space:]]*dtoverlay=dwc2[[:space:]]*$' "$config"; then
  printf '\ndtoverlay=dwc2\n' | sudo tee -a "$config" >/dev/null
  echo "+ dtoverlay=dwc2"
else
  echo "ya estaba"
fi

say "cmdline.txt: modules-load + script de primer arranque"
cmd=$(sudo cat "$cmdline" | tr -d '\r' | tr '\n' ' ')
cmd=$(printf '%s' "$cmd" | sed -E \
  -e 's/ modules-load=dwc2[^ ]*//g' \
  -e 's/ ip=192\.168\.7\.2::192\.168\.7\.1:255\.255\.255\.0::usb0:off//g' \
  -e 's/ systemd\.run=[^ ]+//g' \
  -e 's/ systemd\.run_success_action=[^ ]+//g' \
  -e 's/ systemd\.unit=kernel-command-line\.target//g')
if printf '%s' "$cmd" | grep -q 'rootwait'; then
  cmd=$(printf '%s' "$cmd" | sed 's/rootwait/rootwait modules-load=dwc2,g_ether/')
else
  cmd="$cmd modules-load=dwc2,g_ether"
fi
cmd="$cmd systemd.run=/boot/firmware/setup-usb.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target"
printf '%s\n' "$cmd" | sudo tee "$cmdline" >/dev/null
echo "$cmd"

say "Copiando setup-usb.sh y LEEME.txt"
here=$(cd "$(dirname "$0")" && pwd)
sudo cp "$here/setup-usb.sh" "$mnt/setup-usb.sh"
sudo cp "$here/LEEME.txt"     "$mnt/LEEME.txt"
sudo sync

if [ -z "$existing" ]; then
  sudo umount "$mnt"
  rmdir "$mnt"
fi

say "LISTO"
echo "Expulsa la SD, ponela en la Pi y conecta el USB/OTG a la PC."
echo "La Pi se reinicia una vez y despues aparece la placa de red."
