#!/usr/bin/env python3
"""Configura WiFi desde bootfs, sin HDMI ni acceso a la particiÃ³n root.

Se ejecuta una vez por arranque desde cmdline.txt:

    systemd.run="/usr/bin/python3 /boot/firmware/fix_wifi_bootfs.py" \
      systemd.run_success_action=none systemd.run_failure_action=none

El script corre como root, crea el perfil de NetworkManager y deja un log en
/boot/firmware/cansat_fix.log, que se puede leer desde el celular/PC.
"""
from __future__ import annotations

import subprocess
import time
from datetime import datetime
from pathlib import Path

LOG = Path("/boot/firmware/cansat_fix.log")
SSID_HINT = "candy"
PASSWORD = "1973200508"


def log(msg: str) -> None:
    try:
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except OSError:
        pass


def run(cmd: list[str], timeout: int = 60) -> int:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        log(f"$ {' '.join(cmd)} -> {r.returncode}")
        if r.stdout.strip():
            log(r.stdout.strip()[-1000:])
        if r.stderr.strip():
            log("ERR " + r.stderr.strip()[-1000:])
        return r.returncode
    except Exception as exc:
        log(f"$ {' '.join(cmd)} -> EXC {exc}")
        return 1


def main() -> int:
    log("=== fix_wifi_bootfs start ===")
    time.sleep(25)

    run(["rfkill", "unblock", "wifi"])
    run(["nmcli", "radio", "wifi", "on"])

    for _ in range(20):
        r = subprocess.run(["ip", "link", "show", "wlan0"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            break
        time.sleep(2)

    connected = False
    for intento in range(6):
        run(["nmcli", "device", "wifi", "rescan"], timeout=30)
        time.sleep(6)
        r = subprocess.run(
            ["nmcli", "-t", "-f", "SSID", "device", "wifi", "list"],
            capture_output=True, text=True, timeout=30,
        )
        candidatos = [s for s in r.stdout.splitlines()
                      if s.strip().lower().startswith(SSID_HINT)]
        log(f"intento {intento + 1}: {candidatos!r}")
        for ssid in candidatos:
            run(["nmcli", "connection", "delete", ssid], timeout=20)
            rc = run(["nmcli", "--wait", "40", "device", "wifi", "connect",
                      ssid, "password", PASSWORD], timeout=60)
            if rc == 0:
                run(["nmcli", "connection", "modify", ssid,
                     "connection.autoconnect", "yes"], timeout=20)
                connected = True
                break
        if connected:
            break
        time.sleep(8)

    log(f"connected={connected}")
    run(["ip", "-4", "addr", "show", "wlan0"], timeout=20)
    # Si el WiFi no apareciÃ³, intentar rescatar tambiÃ©n el gadget USB.
    run(["systemctl", "restart", "usb-ncm-gadget"], timeout=30)
    run(["ip", "-br", "addr"], timeout=20)
    log("=== fix_wifi_bootfs end ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
