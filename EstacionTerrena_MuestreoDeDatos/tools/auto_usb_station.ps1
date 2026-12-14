param(
  # Puertos observados el 2026-11-24 tras reconectar las placas:
  # TX = COM8, RX = COM4. Si Windows los cambia, pasarlos por parámetro.
  [string]$TxPort = 'COM8',
  [string]$RxPort = 'COM4',
  [string]$PiHost = '10.0.9.21',
  [string]$SshKey = "$env:USERPROFILE\.ssh\id_ed25519",
  [int]$IntervalSec = 5
)

$ErrorActionPreference = 'Continue'
$Station = Split-Path -Parent $PSScriptRoot
$Flight = Join-Path (Split-Path -Parent $Station) 'cansat_seg_poc'
$LogFile = Join-Path $Station 'outputs\auto_usb.log'
$VenvPython = Join-Path $Flight 'venv\Scripts\python.exe'

function Write-Log([string]$Message) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $Message
  try {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $LogFile) | Out-Null
    Add-Content -Path $LogFile -Value $line -Encoding utf8
  } catch {}
}

function Test-Listening([int]$Port) {
  return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-SerialPorts {
  return @(Get-CimInstance Win32_SerialPort -ErrorAction SilentlyContinue | Select-Object -ExpandProperty DeviceID)
}

function Ensure-TxSafe {
  try {
    $sp = New-Object System.IO.Ports.SerialPort($TxPort, 115200, 'None', 8, 'One')
    $sp.NewLine = "`n"
    $sp.ReadTimeout = 800
    $sp.Open()
    Start-Sleep -Milliseconds 900
    $sp.WriteLine('VE OFF')
    Start-Sleep -Milliseconds 700
    try { $null = $sp.ReadLine() } catch {}
    $sp.Close()
    Write-Log "TX $TxPort reiniciado; VE OFF enviado"
  } catch {
    Write-Log "TX $TxPort no se pudo configurar: $($_.Exception.Message)"
  }
}

function Ensure-StationProcesses {
  if (-not (Test-Listening 8765)) {
    Start-Process -FilePath 'python' -ArgumentList "pi\web_telemetry.py --com $RxPort --port 8765" `
      -WorkingDirectory $Flight -WindowStyle Hidden | Out-Null
    Write-Log "iniciado web_telemetry en $RxPort"
  }
  if (-not (Test-Listening 8000)) {
    Start-Process -FilePath 'python' -ArgumentList 'web_server.py' `
      -WorkingDirectory $Station -WindowStyle Hidden | Out-Null
    Write-Log 'iniciado web_server'
  }
  $watcher = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'sync_pi_mission' }
  if (-not $watcher) {
    Start-Process -FilePath $VenvPython `
      -ArgumentList "tools\sync_pi_mission.py --pi $PiHost --watch --edsr-frames 0" `
      -WorkingDirectory $Station -WindowStyle Hidden `
      -RedirectStandardOutput (Join-Path $Station 'outputs\sync_pi_watch.out') `
      -RedirectStandardError (Join-Path $Station 'outputs\sync_pi_watch.err') | Out-Null
    Write-Log "iniciado watcher Pi=$PiHost (sin EDSR)"
  }
}

function Ensure-CameraWaiting {
  # La captura ahora es un servicio systemd con WARMUP y los topes nuevos.
  # No levantar un segundo captura_rapida con parámetros viejos.
  try {
    $out = & ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no `
      -o UserKnownHostsFile=NUL -i $SshKey "pi@$PiHost" `
      "systemctl is-active cansat-descenso-rapido 2>/dev/null || true" 2>&1
    $text = ($out | Out-String).Trim()
    if ($text -match '^active') {
      # Silencioso: servicio esperando/capturando.
    } else {
      Write-Log "servicio de cámara Pi no activo ($text); ejecutar sudo systemctl start cansat-descenso-rapido"
    }
  } catch {
    Write-Log "Pi $PiHost no disponible para cámara: $($_.Exception.Message)"
  }
}

Write-Log 'watcher USB iniciado'
$lastPorts = ''
$txArmed = $false
while ($true) {
  $ports = Get-SerialPorts
  $both = ($ports -contains $TxPort) -and ($ports -contains $RxPort)
  $key = ($ports -join ',')
  if ($both) {
    if (-not $txArmed) {
      Ensure-TxSafe
      $txArmed = $true
    }
    Ensure-StationProcesses
    Ensure-CameraWaiting
  } elseif ($key -ne $lastPorts) {
    Write-Log "esperando USB TX=$TxPort RX=$RxPort (vistos: $key)"
    $txArmed = $false
  }
  $lastPorts = $key
  Start-Sleep -Seconds ([Math]::Max(2, $IntervalSec))
}
