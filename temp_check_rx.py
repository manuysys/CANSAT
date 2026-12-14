"""Check RX Heltec (COM4) output after flash."""
import serial
import time

ser = serial.Serial("COM4", 115200, timeout=2)
print("[RX] Opening COM4 @ 115200\n")

lines = []
start = time.time()
while time.time() - start < 15:
    if ser.in_waiting:
        line = ser.readline().decode('utf-8', errors='replace').strip()
        if line:
            lines.append(line)
            print(f"  {line[:200]}")

ser.close()
print(f"\n[DONE] RX: {len(lines)} lines")
