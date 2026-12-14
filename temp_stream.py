"""Continuous telemetry stream from Heltec TX — shows live data."""
import sys
import time
import serial

# Add cansat_seg_poc to path so we can import cansat.protocol
sys.path.insert(0, r"C:\Users\manuy\PROYECTOS_Y_ESTUDIOS\CANSAT\cansat_seg_poc")

from cansat.protocol import parse

port = sys.argv[1] if len(sys.argv) > 1 else "COM4"
baud = int(sys.argv[2]) if len(sys.argv) > 2 else 115200

ser = serial.Serial(port, baud, timeout=1)
print(f"Streaming from {port} @ {baud} (Ctrl+C to stop)\n")

start = time.time()
frames = 0
parsed = 0
gps_fix_count = 0

try:
    while True:
        if ser.in_waiting:
            data = ser.readline().decode('utf-8', errors='replace').strip()
            if not data:
                continue
            
            frames += 1
            elapsed = time.time() - start
            
            # Check for GPS fix messages
            if data.startswith('# GPS fix=1'):
                gps_fix_count += 1
            
            # Try to parse LB135 packets
            pkt = parse(data)
            if pkt is not None:
                parsed += 1
                # Print compact format
                alt = pkt.get('alt_m', 0)
                pres = pkt.get('p_hPa', 0)
                temp = pkt.get('temp_C', 0)
                hum = pkt.get('hum_pct', 0)
                lat = pkt.get('lat', 0)
                lon = pkt.get('lon', 0)
                vid = pkt.get('vcode', '')
                
                print(
                    f"[{elapsed:7.1f}s] [{vid:<6}] {alt:>7.1f}m  "
                    f"p={pres:.1f}hPa  t={temp:.1f}C  hum={hum:.0f}%  "
                    f"GPS=[{lat:.5f},{lon:.5f}]"
                )
                sys.stdout.flush()
            else:
                # Raw output (startup messages, GPS logs, etc.)
                print(f"  > {data}")
                sys.stdout.flush()

except KeyboardInterrupt:
    print(f"\n\n[DONE] {frames} lines, {parsed} parsed, {gps_fix_count} GPS fixes")
    ser.close()
