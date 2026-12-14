"""Ping sweep 192.168.68.x to find Pi"""
import subprocess
import socket

print("Scanning 192.168.68.1-30...")
for i in range(1, 31):
    ip = f"192.168.68.{i}"
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", "500", ip],
            capture_output=True, text=True, timeout=3
        )
        if result.returncode == 0:
            print(f"  {ip} ONLINE")
    except:
        pass

# Also try common Pi broadcast
print("\nTrying Pi hostname...")
try:
    ip = socket.gethostbyname("raspberrypi.local")
    print(f"  raspberrypi.local -> {ip}")
except:
    print("  raspberrypi.local NOT FOUND")

print("\nTrying mDNS/Bonjour discovery...")
try:
    import struct
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.sendto(b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00',
                ('224.0.0.251', 5353))
    sock.settimeout(2)
    data, addr = sock.recvfrom(1024)
    print(f"  mDNS response: {addr}")
    sock.close()
except Exception as e:
    print(f"  mDNS: {e}")
