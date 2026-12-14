import serial, time

try:
    ser = serial.Serial('COM7', 115200, timeout=3)
    lines = []
    start = time.time()
    while time.time() - start < 5:
        if ser.in_waiting:
            line = ser.readline().decode('utf-8', 'replace').strip()
            if line and '###' in line:
                lines.append(line)
                print(f'  RX: {line}')
            elif not line and time.time() - start > 2:
                break
    if not lines:
        print('  COM7: No datos LoRa recibidos (solo init ESP-ROM)')
    ser.close()
except Exception as e:
    print(f'  COM7 error: {e}')
