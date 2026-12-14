@echo off
pnputil /enable-device /instanceid "USB\VID_10C4&PID_EA60\0001" 2>&1
echo Exit code: %errorlevel%
