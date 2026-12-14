"""Scan all available COM ports and read data from each."""
import serial
import time
import sys

# Common COM ports to check
ports_to_check = [f"COM{c}" for c in range(1, 26)]

active_ports = []

print("=" * 70)
print("COM PORT SCANNER")
print("=" * 70)

for port_name in ports_to_check:
    try:
        ser = serial.Serial(port_name, 115200, timeout=1)
        if ser.is_open:
            lines = []
            start = time.time()
            while time.time() - start < 3:  # 3 seconds per port
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='replace').strip()
                    if line:
                        lines.append(line)
            ser.close()
            
            if lines or True:  # show even empty ports
                print(f"\n[{port_name}] {'ACTIVE' if lines else '(no data)'}")
                for i, line in enumerate(lines[:10]):  # max 10 lines
                    print(f"  {i+1}: {line[:150]}")
                if len(lines) > 10:
                    print(f"  ... ({len(lines)-10} more lines)")
                active_ports.append(port_name)
                
    except PermissionError:
        print(f"\n[{port_name}] (access denied)")
    except FileNotFoundError:
        pass  # port doesn't exist
    except Exception as e:
        print(f"\n[{port_name}] (error: {e})")

print(f"\n{'=' * 70}")
print(f"TOTAL ACTIVE PORTS: {len(active_ports)} -> {active_ports}")
print(f"{'=' * 70}")
