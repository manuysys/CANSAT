#!/bin/bash
# Script de emergencia para bootfs: configura WiFi sin HDMI/SD root.
# Se ejecuta desde cmdline.txt con systemd.run= (ver más abajo).
# Pensado para Raspberry Pi OS Bookworm/Trixie con NetworkManager.
# Guardar el log en bootfs para poder leerlo desde el celular/PC.

exec >>/boot/firmware/cansat_fix.log 2>&1
echo "=== $(date -Is) ==="

sleep 25
rfkill unblock wifi 2>/dev/null || true
nmcli radio wifi on 2>/dev/null || true

for _ in $(seq 1 30); do
  ip link show wlan0 >/dev/null 2>&1 && break
  sleep 2
done

nmcli device wifi rescan 2>/dev/null || true
sleep 8

connected=0
for _ in $(seq 1 6); do
  SSID=$(nmcli -t -f SSID device wifi list 2>/dev/null | grep -i '^Matute deco' | head -n1)
  echo "intento SSID=[$SSID]"
  if [ -n "$SSID" ]; then
    nmcli connection delete "$SSID" 2>/dev/null || true
    if nmcli --wait 40 device wifi connect "$SSID" password "MANUCHO50"; then
      nmcli connection modify "$SSID" connection.autoconnect yes 2>/dev/null || true
      connected=1
      break
    fi
  fi
  sleep 8
  nmcli device wifi rescan 2>/dev/null || true
done

echo "connected=$connected"
ip -4 addr show wlan0 || true

# Si además falla el WiFi, intentar levantar el gadget USB NCM.
systemctl restart usb-ncm-gadget 2>/dev/null || true
ip -br addr || true
