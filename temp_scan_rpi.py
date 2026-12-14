"""Scan all local subnets for Pi (MAC: b8:27:eb or dc:a6:32)"""
import subprocess, socket

def ping_range(subnet, limit=40):
    online = []
    for i in range(1, limit):
        ip = f"{subnet}.{i}"
        try:
            r = subprocess.run(["ping", "-n", "1", "-w", "300", ip],
                             capture_output=True, text=True, timeout=3)
            if r.returncode == 0:
                online.append(ip)
        except:
            pass
    return online

print("=== Ping sweep 192.168.2.x ===")
for ip in ping_range("192.168.2", 255):
    print(f"  {ip}")

print("\n=== Ping sweep 192.168.68.x ===")
for ip in ping_range("192.168.68", 30):
    print(f"  {ip}")

print("\n=== Ping sweep 192.168.50.x ===")  # Pi Zero W RNDIS common
for ip in ping_range("192.168.50", 255):
    print(f"  {ip}")

print("\n=== Ping sweep 192.168.137.x ===")  # Shared network common
for ip in ping_range("192.168.137", 255):
    print(f"  {ip}")

print("\n=== Ping sweep 169.254.x.x ===")  # APIPA
for ip in ping_range("169.254", 255):
    print(f"  {ip}")

print("\n=== mDNS raspberrypi.local ===")
try:
    ip = socket.gethostbyname("raspberrypi.local")
    print(f"  raspberrypi.local -> {ip}")
except:
    print("  NOT FOUND")

print("\nDone")
