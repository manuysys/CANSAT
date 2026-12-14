"""Read raw serial output from the Heltec and print sensor values."""
import time
import sys
import os

sys.path.insert(0, r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc")
os.chdir(r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc")

from cansat.protocol import parse

port = sys.argv[1] if len(sys.argv) > 1 else "COM4"
baud = int(sys.argv[2]) if len(sys.argv) > 2 else 115200

import serial
try:
    ser = serial.Serial(port, baud, timeout=2)
    print(f"[OK] Connected to {port} @ {baud} baud")
except Exception as e:
    print(f"[ERROR] Cannot open {port}: {e}")
    sys.exit(1)

start = time.time()
frames = 0
pkt_count = 0
bme_count = 0
imu_count = 0
gps_count = 0
max_alt = 0
min_alt = 9999
avg_pres = 0
avg_temp = 0
avg_hum = 0
count = 0

def cleanup():
    ser.close()
    print(f"\n[SUMMARY] {frames} frames collected ({pkt_count} parsed, {bme_count} B梅280 packets, {imu_count} MPU events, {gps_count} GPS logs)")
    if bme_count:
        print(f"Promedio: pres={avg_pres/bme_count:.1f} hPa, temp={avg_temp/bme_count:.1f} C, hum={avg_hum/bme_count:.1f}%")
    if frames:
        print(f"Altitud rango: {min_alt:.1f} - {max_alt:.1f} m")

try:
    while time.time() - start < 30:
        line = ser.readline().decode('utf-8', errors='replace').strip()
        if not line:
            continue
        
        pkt = parse(line)
        if pkt:
            pkt_count += 1
            bme_count += 1
            avg_pres += pkt.p_hPa
            avg_temp += pkt.temp_C
            avg_hum += pkt.hum_pct
            max_alt = max(max_alt, pkt.alt_m)
            min_alt = min(min_alt, pkt.alt_m)
            frames += 1
            print(f"  [PAQ #{pkt.pkt}] alt={pkt.alt_m:7.1f}m  p={pkt.p_hPa:>8.1f}hPa  t={pkt.temp_C:>6.1f}C  hum={pkt.hum_pct:5.1f}%  lat={pkt.lat:9.5f} lon={pkt.lon:9.5f}")
        elif line.startswith('# EVENTO'):
            imu_count += 1
            print(f"  [MPU] {line}")
        elif line.startswith('# GPS'):
            gps_count += 1
            print(f"  [GPS] {line}")
        else:
            pass  # skip comments and debug lines
        
        time.sleep(0.1)
        
except KeyboardInterrupt:
    print("\n[SIGINT] Interrupted")
except Exception as e:
    print(f"[ERROR] {e}")
finally:
    cleanup()
