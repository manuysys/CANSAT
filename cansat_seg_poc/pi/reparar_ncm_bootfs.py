#!/usr/bin/env python3
"""Repara el gadget USB NCM desde bootfs, sin HDMI ni SSH.

Se ejecuta como root al arrancar mediante systemd.run:

    systemd.run="/usr/bin/python3 /boot/firmware/reparar_ncm_bootfs.py" \
      systemd.run_success_action=none systemd.run_failure_action=none

Deja el log en /boot/firmware/ncm_repair.log.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

LOG = Path("/boot/firmware/ncm_repair.log")
NCM_SCRIPT = Path("/usr/local/sbin/usb-ncm-gadget.sh")
NCM_UNIT = Path("/etc/systemd/system/usb-ncm-gadget.service")

SCRIPT = r"""#!/bin/sh
set -e
modprobe libcomposite
modprobe usb_f_ncm
G=/sys/kernel/config/usb_gadget/cansat
mkdir -p "$G"
echo 0x2e8a > "$G/idVendor"
echo 0x0014 > "$G/idProduct"
echo 0x0100 > "$G/bcdDevice"
echo 0x0200 > "$G/bcdUSB"
mkdir -p "$G/strings/0x409"
echo CANSAT > "$G/strings/0x409/manufacturer"
echo "Pi Zero NCM" > "$G/strings/0x409/product"
echo 0001 > "$G/strings/0x409/serialnumber"
mkdir -p "$G/configs/c.1/strings/0x409"
echo NCM > "$G/configs/c.1/strings/0x409/configuration"
mkdir -p "$G/functions/ncm.usb0"
[ -L "$G/configs/c.1/ncm.usb0" ] || ln -s "$G/functions/ncm.usb0" "$G/configs/c.1/"
for i in $(seq 1 120); do
  [ -n "$(ls /sys/class/udc 2>/dev/null)" ] && break
  sleep 1
done
UDC=$(ls /sys/class/udc | head -n1)
[ -n "$UDC" ] || { echo "sin UDC"; exit 1; }
echo "$UDC" > "$G/UDC"
for i in $(seq 1 30); do
  DEV=$(ip -br link | awk '$1 ~ /^usb/ {print $1; exit}')
  [ -n "$DEV" ] && break
  sleep 1
done
[ -n "$DEV" ] || DEV=usb0
ip addr add 192.168.7.2/24 dev "$DEV" 2>/dev/null || true
ip link set "$DEV" up
echo "NCM listo: UDC=$UDC DEV=$DEV"
"""

UNIT = """[Unit]
Description=USB NCM Ethernet gadget (192.168.7.2)
After=systemd-modules-load.service
Before=network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/usb-ncm-gadget.sh

[Install]
WantedBy=multi-user.target
"""


def log(msg: str) -> None:
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


def run(cmd: list[str]) -> int:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        log(f"$ {' '.join(cmd)} -> {r.returncode}")
        if r.stdout.strip():
            log(r.stdout.strip()[-2000:])
        if r.stderr.strip():
            log("ERR " + r.stderr.strip()[-2000:])
        return r.returncode
    except Exception as exc:
        log(f"$ {' '.join(cmd)} -> EXC {exc}")
        return 1


def main() -> int:
    log("=== reparar_ncm_bootfs start ===")
    try:
        NCM_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
        NCM_SCRIPT.write_text(SCRIPT, encoding="utf-8")
        os.chmod(NCM_SCRIPT, 0o755)
        NCM_UNIT.write_text(UNIT, encoding="utf-8")
        log(f"escrito {NCM_SCRIPT} y {NCM_UNIT}")
        run(["systemctl", "daemon-reload"])
        run(["systemctl", "enable", "usb-ncm-gadget.service"])
        run(["systemctl", "restart", "usb-ncm-gadget.service"])
        time.sleep(3)
        run(["systemctl", "status", "usb-ncm-gadget.service", "--no-pager", "-l"])
        run(["ip", "-br", "addr"])
        run(["ls", "/sys/class/udc"])
        log("=== reparar_ncm_bootfs end ===")
        return 0
    except Exception as exc:
        log(f"FATAL {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
