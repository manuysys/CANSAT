#!/bin/sh
# setup-usb.sh — se ejecuta UNA vez en el primer arranque (systemd.run).
# Deja usb0 con IP fija 192.168.7.2 de forma PERSISTENTE y se autolimpia.
# El módulo g_ether y el overlay dwc2 vienen de config.txt/cmdline.txt.

mount -o remount,rw /boot/firmware 2>/dev/null
LOG=/boot/firmware/setup-usb.log
exec > "$LOG" 2>&1
set -x

# Si el sistema tenia cargado g_serial/g_multi, liberar la UDC y usar g_ether.
modprobe -r g_serial 2>/dev/null || true
modprobe -r g_multi 2>/dev/null || true
modprobe g_ether 2>/dev/null || true

# Quitar g_serial/g_multi de /etc/modules para que no vuelvan en el proximo arranque.
if [ -f /etc/modules ]; then
  sed -i '/^[[:space:]]*g_serial[[:space:]]*$/d; /^[[:space:]]*g_multi[[:space:]]*$/d' /etc/modules
fi

# 1) NetworkManager: perfil estático para usb0.
if [ -d /etc/NetworkManager ]; then
  mkdir -p /etc/NetworkManager/system-connections
  cat > /etc/NetworkManager/system-connections/usb0-static.nmconnection <<'EOF'
[connection]
id=usb0-static
type=ethernet
interface-name=usb0
autoconnect=true
autoconnect-priority=100

[ethernet]

[ipv4]
method=manual
address1=192.168.7.2/24

[ipv6]
method=ignore
EOF
  chmod 600 /etc/NetworkManager/system-connections/usb0-static.nmconnection
fi

# 2) dhcpcd (si se usa): IP estática para usb0.
if [ -f /etc/dhcpcd.conf ] && ! grep -q '^interface usb0' /etc/dhcpcd.conf; then
  cat >> /etc/dhcpcd.conf <<'EOF'

interface usb0
static ip_address=192.168.7.2/24
nogateway
EOF
fi

# 3) Quitar systemd.run de cmdline.txt para que no se repita.
sed -i 's| systemd.run=[^ ]*||g; s| systemd.run_success_action=[^ ]*||g; s| systemd.unit=kernel-command-line.target||g' /boot/firmware/cmdline.txt
sync
