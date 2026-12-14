"""Check if RX device is alive by reading and checking for boot/reboot"""
import serial, time

# COM7 - the RX
print("=== COM7 (RX) diagnostic ===")
import sys
try:
    # Try to reset: open, DTR high, wait, close
    ser = serial.Serial('COM7', 115200, timeout=1)
    ser.setDTR(True)  # Reset device
    sys.stdout.flush()
    time.sleep(0.5)
    ser.setDTR(False)
    ser.close()
    print("  Sent DTR reset pulse to COM7")
    sys.stdout.flush()
except Exception as e:
    print(f"  Cannot reset COM7: {e}")
    sys.stdout.flush()

# Now read from COM7
time.sleep(2)
print("  Reading COM7 for 10s...")
try:
    ser = serial.Serial('COM7', 115200, timeout=1)
    lines = []
    start = time.time()
    while time.time() - start < 10:
        while ser.in_waiting:
            line = ser.readline().decode('utf-8', 'replace').strip()
            if line:
                lines.append(line)
                print(f"  COM7: {line[:150]}")
        time.sleep(0.1)
    ser.close()
    print(f"  Total COM7 lines: {len(lines)}")
    if lines:
        for l in lines[:10]:
            print(f"    {l[:120]}")
except Exception as e:
    print(f"  Read error COM7: {e}")
    sys.stdout.flush()

# Also try COM8 if RX moved
for port in ('COM8', 'COM9', 'COM10'):
    print(f"  Trying {port} for RX...")
    try:
        ser = serial.Serial(port, 115200, timeout=2)
        lines = []
        start = time.time()
        while time.time() - start < 5:
            while ser.in_waiting:
                line = ser.readline().decode('utf-8', 'replace').strip()
                if line:
                    lines.append(line)
                    print(f"    [{port}] {line[:150]}")
            time.sleep(0.1)
        ser.close()
        if lines:
            print(f"    {port} has data: {len(lines)} lines")
        else:
            print(f"    {port}: silent")
    except Exception as e:
        print(f"    {port}: error - {e}")

# Now test TX communication
print("\n=== COM4 (TX) check ===")
import subprocess
try:
    r = subprocess.run(
        ['python', '-c', '''
import serial
try:
    ser = serial.Serial("COM4", 115200, timeout=2)
    lines = []
    start = __import__("time").time()
    while __import__("time").time() - start < 5:
        while ser.in_waiting:
            line = ser.readline().decode("utf-8", "replace").strip()
            if "$LB" in line:
                lines.append(line)
                print(f"    [TX COM4] {line[:120]}")
        __import__("time").sleep(0.5)
    print(f"    TX lines in 5s: {len(lines)}")
    ser.close()
except Exception as e:
    print(f"    TX error: {e}")
'''],
        capture_output=False, timeout=10
    )
except Exception as e:
    print(f"    TX direct check failed: {e}")
