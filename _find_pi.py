import subprocess, socket

print("=== AGGRESSIVE Pi SEARCH ===")
print("")

subnets_to_scan = [
    "169.254",
    "192.168.1",
    "192.168.2",
    "172.16.0",
    "10.0.0",
    "10.0.5",
    "10.42.0",
    "192.168.137",
    "192.168.136",
    "192.168.50",
    "192.168.46",
    "192.168.47",
    "172.20.0",
]

online = {}
for subnet in subnets_to_scan:
    for i in range(1, 30):
        ip = subnet + "." + str(i)
        try:
            r = subprocess.run(["ping", "-n", "1", "-w", "100", ip],
                             capture_output=True, text=True, timeout=1)
            if r.returncode == 0:
                if ip not in online:
                    online[ip] = []
                online[ip].append("ping")
        except: pass

print("ONLINE hosts found:")
for ip in sorted(online.keys()):
    print("  " + ip + ": " + str(online[ip]))

print("")
print("mDNS scan:")
names = ["raspberrypi.local", "pi.local", "raspi.local", "cansat-pi.local",
         "pi-2026.local", "cansat.local", "rpi4.local"]
for name in names:
    try:
        ip = socket.gethostbyname(name)
        print("  mDNS OK: " + name + " -> " + ip)
    except:
        pass

print("")
print("ARP table:")
r = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=3)
if r.stdout:
    for line in r.stdout.split("\n"):
        print("  " + line.strip())

print("")
print("SSH tests:")
for ip in sorted(online.keys()):
    try:
        r = subprocess.run(["ssh", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=no",
                           "pi@" + ip, "hostname"],
                          capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout:
            print("  SSH SUCCESS: pi@" + ip + " -> " + r.stdout.strip())
    except: pass

print("")
print("=== DONE ===")
