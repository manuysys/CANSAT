"""Dynamically discover and list all available COM ports."""
import serial.tools.list_ports

ports = serial.tools.list_ports.comports()
print(f"\n{'Device':<45} {'PID/VID':<15} {'Serial':<25} {'COM':<10}")
print("-" * 95)

for p in ports:
    vid_pid = f"{p.vid}:{p.pid}" if p.vid and p.pid else "N/A"
    serial_num = p.serial_number or ""
    hw_id = p.hwid or ""
    print(f"{p.device:<45} {vid_pid:<15} {serial_num:<25} COM{p.device.replace('COM', '').strip()}")
    print(f"  -> {p.description}")

print(f"\nTotal active COM ports: {len(ports)}")
