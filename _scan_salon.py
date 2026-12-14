import subprocess, socket

print("=== SCANNING 192.168.2.x (1-100) ===")
online = {}
for i in range(1, 101):
    ip = f"192.168.2.{i}"
    try:
        r = subprocess.run(["ping", "-n", "1", "-w", "200", ip],
                         capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            online[ip] = "ping"
            print(f"  ONLINE: {ip}")
    except:
        pass

print(f"\nTotal online: {len(online)}")

# ARP check
print("\n=== FULL ARP TABLE ===")
r = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=3)
if r.stdout:
    print(r.stdout)

# Try SSH on all online
print("\n=== SSH TEST ===")
pi_macs = ["b8:27:eb", "dc:a6:32", "02:xx:xx", "e4:5f:01"]
for ip in sorted(online.keys()):
    try:
        r = subprocess.run(
            ["ssh", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=no",
             "-o", "IdentitiesOnly=yes", "pi@" + ip, "hostname"],
            capture_output=True, text=True, timeout=5)
        print(f"  pi@{ip}: rc={r.returncode}")
        if r.stdout:
            print(f"    STDOUT: {r.stdout.strip()}")
        if r.stderr:
            print(f"    STDERR: {r.stderr.strip()[:200]}")
    except Exception as e:
        print(f"  pi@{ip}: error={e}")

print("\n=== hostname/raspberrypi mDNS ===")
for name in ["raspberrypi", "raspberrypi.local", "pi", "pi.local"]:
    try:
        ip = socket.gethostbyname(name)
        print(f"  FOUND: {name} -> {ip}")
    except:
        pass

print("\n=== DONE ===")
