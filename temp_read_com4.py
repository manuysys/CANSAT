"""Connect to COM4 (Heltec RX) and print all serial output."""
import serial
import time
import sys

def main():
    port = "COM4"
    baud = 115200
    duration = 30  # seconds

    # First, read whatever is in the buffer before we open
    # (to get the boot sequence that arrives immediately)
    ser_read = serial.Serial(port, baud, timeout=1)
    print(f"[READ] Opening {port} @ {baud} baud...")
    sys.stdout.flush()
    
    count = 0
    start = time.time()
    
    while time.time() - start < duration:
        if ser_read.in_waiting:
            data = ser_read.readline().decode('utf-8', errors='replace').strip()
            if data:
                count += 1
                line = data[:200]  # truncate long lines
                print(f"[{count:3d}] {line}")
                sys.stdout.flush()
        time.sleep(0.02)
    
    ser_read.close()
    print(f"\n[DONE] Total: {count} lines in {int(time.time()-start)} seconds")

if __name__ == "__main__":
    main()
