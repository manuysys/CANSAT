import subprocess, socket

# Get ARP table
r = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=3)
print("=== ARP TABLE (current) ===")
arp_entries = {}
if r.stdout:
    for line in r.stdout.split("\n"):
        parts = line.strip().split()
        if len(parts) >= 2 and "." in parts[0]:
            ip = parts[0]
            mac = parts[1] if len(parts) > 1 else ""
            arp_entries[ip] = mac
            print("  " + ip + "  " + mac)

# Pi MAC patterns
pi_macs = ["b8:27:eb", "dc:a6:32", "02:xx:xx", "e4:5f:01"]

print("\n=== Looking for Pi MACs in ARP... ===")
found = False
for ip, mac in arp_entries.items():
    mac_lower = mac.lower().replace("-", ":")
    for pattern in pi_macs:
        if mac_lower.startswith(pattern.replace("xx", "00")):
            print(f"  POTENTIAL PI: {ip} with MAC {mac}")
            found = True

# Scan WiFi range 192.168.2.x (our connected WiFi)
print("\n=== Scanning 192.168.2.x (WiFi) ===")
wifi_hosts = []
for i in range(1, 60):
    ip = f"192.168.2.{i}"
    try:
        r2 = subprocess.run(["ping", "-n", "1", "-w", "200", ip],
                           capture_output=True, text=True, timeout=3)
        if r2.returncode == 0:
            wifi_hosts.append(ip)
            # Check ARP
            mac = arp_entries.get(ip, "unknown")
            ping_result = "ONLINE"
            if "raspberrypi" in mac.lower() or "b8:27:eb" in mac.lower():
                ping_result = "POTENTIAL PI!"
            print(f"  {ping_result}: {ip} (MAC from ARP: {mac})")
    except:
        pass

# Scan 169.254.x.x for Pi USB Ethernet
print("\n=== Scanning 169.254.x.x (USB Ethernet) ===")
usb_hosts = []
for i in range(1, 20):
    ip = f"169.254.{i}.{i + 1}"
    try:
        r2 = subprocess.run(["ping", "-n", "1", "-w", "200", ip],
                           capture_output=True, text=True, timeout=3)
        if r2.returncode == 0:
            usb_hosts.append(ip)
            mac = arp_entries.get(ip, "unknown")
            print(f"  ONLINE: {ip} (ARP: {mac})")
    except:
        pass

# Try SSH on all found
print("\n=== SSH tests ===")
all_hosts = set(wifi_hosts + usb_hosts)
for ip in sorted(all_hosts):
    keys_tested = []
    for key_type in ["~/.ssh/id_rsa", "~/.ssh/id_ed25519"]:
        try:
            r2 = subprocess.run(
                ["ssh", f"-i", key_type.upper().replace("~", "/C/Users/manuy/.ssh").replace("ID_RSA", "ID_RSA"),
                 "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=no",
                 "pi@" + ip, "hostname"],
                capture_output=True, text=True, timeout=5)
            if r2.returncode == 0 and r2.stdout:
                print(f"  SSH via {key_type}: pi@{ip} -> {r2.stdout.strip()}")
                keys_tested.append(key_type)
        except:
            pass
    if not keys_tested:
        try:
            r2 = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=no",
                 "pi@" + ip, "hostname"],
                capture_output=True, text=True, timeout=5)
            if r2.returncode == 0 and r2.stdout:
                print(f"  SSH default: pi@{ip} -> {r2.stdout.strip()}")
                keys_tested.append("default")
        except:
            pass

print("\n=== DONE ===")
print(f"Found {len(all_hosts)} online hosts on WiFi/USB")
