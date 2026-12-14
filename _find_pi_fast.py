import subprocess, socket, threading, sys

results = []
lock = threading.Lock()

def ping_ip(ip):
    """Ping one IP and record result"""
    try:
        r = subprocess.run(["ping", "-n", "1", "-w", "300", ip],
                         capture_output=True, text=True, timeout=3)
        if r.returncode == 0:
            with lock:
                results.append(ip)
    except:
        pass

def scan_subnet(subnet, max_host=30):
    """Scan a /24-ish subnet"""
    threads = []
    for i in range(1, max_host + 1):
        ip = f"{subnet}.{i}"
        t = threading.Thread(target=ping_ip, args=(ip,))
        threads.append(t)
        t.start()
        if len(threads) >= 20:
            # Drain
            for t2 in threads:
                t2.join()
            threads = []
    for t in threads:
        t.join()

# Focus on WiFi subnet first (192.168.2.x)
print("Scanning WiFi subnet 192.168.1-3.x first...")
for base in range(1, 4):
    scan_subnet(f"192.168.{base}.")

# Then USB subnets
print("Scanning USB subnets 169.254.x.x...")
scan_subnet("169.254.")

print("Scanning 10.0.0.x and 172.16.x...")
scan_subnet("10.0.0.")
scan_subnet("172.16.")

# mDNS
print("\nmDNS hostname scan...")
for name in ["raspberrypi.local", "pi.local", "raspi.local", "cansat-pi.local",
             "cansat.local"]:
    try:
        ip = socket.gethostbyname(name)
        print(f"  mDNS: {name} -> {ip}")
        if ip not in results:
            results.append(ip)
    except:
        pass

# Also try nbtscan
print("\nmDNS/Bonjour scan...")
for name in ["SALON-WIFI-2.4", "SALON-WIFI"]:
    try:
        ip = socket.gethostbyname(name)
        print(f"  NetBIOS: {name} -> {ip}")
    except: pass

print("\n" + "="*40)
print("ALL FOUND IPs:")
for ip in sorted(set(results)):
    print(f"  {ip}")
print(f"\nTotal: {len(set(results))} hosts")
print("Trying SSH on each...")

for ip in sorted(set(results)):
    try:
        r = subprocess.run(["ssh", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=no",
                           "pi@" + ip, "hostname"],
                          capture_output=True, text=True, timeout=5)
        if r.returncode == 0 and r.stdout:
            print(f"  *** SSH SUCCESS: pi@{ip} -> {r.stdout.strip()} ***")
        elif 'password' in r.stderr.lower() or 'auth' in r.stderr.lower():
            print(f"  SSH connected (need key): pi@{ip}")
    except: pass

print("\n=== DONE ===")
