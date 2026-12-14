#!/bin/bash
# Start servidor_vivo.py in background on Pi
cd /home/pi/cansat_seg_poc
venv/bin/python pi/servidor_vivo.py --port 8080 &
SERVER_PID=$!
echo "servidor_vivo.py started with PID: $SERVER_PID"
sleep 2
ps aux | grep servidor_vivo | grep -v grep
