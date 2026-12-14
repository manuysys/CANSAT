"""Fast test: open each COM port and print first 50 lines from 10 seconds."""
import time
import serial

ports = ["COM4", "COM5", "COM6"]

for port in ports:
    try:
        ser = serial.Serial(port, 115200, timeout=2)
        print(f"\n{'='*60}")
        print(f"[TESTING] {port}")
        print('='*60)
        
        count = 0
        start = time.time()
        while time.time() - start < 10 and count < 50:
            line = ser.readline().decode('utf-8', errors='replace').strip()
            if line:
                count += 1
                # Print first few chars in hex if not printable
                if all(32 <= ord(c) < 127 for c in line):
                    print(f"  [{count}] {line}")
                else:
                    print(f"  [{count}] {line.encode().hex()}")
        
        ser.close()
        print(f"[DONE] {port}: read {count} lines")
        
    except Exception as e:
        print(f"[ERROR] {port}: {e}")
        continue
