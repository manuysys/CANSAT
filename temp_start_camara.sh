#!/bin/bash
cd /home/pi/cansat_seg_poc
venv/bin/python pi/camara_en_vivo.py --port 8081 &
CAM_PID=$!
echo "camara_en_vivo.py PID=$CAM_PID"
sleep 2
curl -s -o /dev/null -w "HTTP %{http_code}\n" http://localhost:8081/
ps aux | grep camara_en_vivo | grep -v grep
