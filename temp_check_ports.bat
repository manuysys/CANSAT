@echo off
for /f "tokens=*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Enum\USB\VID_10C4&PID_EA60" 2^>nul ^| findstr "HKEY"') do (
    for /f "tokens=2*" %%b in ('reg query "%%a\Device Parameters" 2^>nul ^| findstr /i "PortName"') do (
        echo %%a - Port: %%c
    )
)
