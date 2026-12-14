import serial, time, collections

print("[RX] Reading COM7 @ 115200 for 30 seconds...")
ser = serial.Serial('COM7', 115200, timeout=1)
start = time.time()
rx_lines = []
all_lines = collections.deque(maxlen=200)

while time.time() - start < 30:
    # Read any new data
    while ser.in_waiting:
        line = ser.readline().decode('utf-8', 'replace').strip()
        if line:
            all_lines.append(line)
            if '$LB' in line or '###' in line or 'RX' in line.upper():
                rx_lines.append(f"[RX] {line}")
                print(rx_lines[-1])
    
    time.sleep(0.1)

ser.close()
elapsed = time.time() - start

print(f"\n--- Summary ({elapsed:.1f}s) ---")
print(f"Total lines read: {len(all_lines)}")
print(f"LoRa RX lines (LB/###/RX): {len(rx_lines)}")

if rx_lines:
    print("\nLast few RX lines:")
    for l in rx_lines[-20:]:
        print(f"  {l}")
else:
    print("\nLast 15 lines from COM7 (no LB/###/RX detected):")
    for l in list(all_lines)[-15:]:
        print(f"  {l[:150]}")
