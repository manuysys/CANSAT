#Requires -Version 5.1
param([string]$Root = '')

$ErrorActionPreference = 'Stop'
Write-Host "=== Preparar SD: USB Ethernet gadget (Raspberry Pi Zero) ==="

# 1) Encontrar la particion bootfs.
if ($Root) {
    $root = $Root.TrimEnd('\') + '\'
} else {
    $vol = Get-Volume -ErrorAction SilentlyContinue |
        Where-Object { $_.FileSystemLabel -eq 'bootfs' -and $_.DriveLetter } |
        Select-Object -First 1
    if ($vol) {
        $root = "$($vol.DriveLetter):\"
    } else {
        Write-Host "No encontre una particion con etiqueta 'bootfs'. Unidades:"
        Get-Volume -ErrorAction SilentlyContinue |
            Where-Object DriveLetter |
            Format-Table DriveLetter, FileSystemLabel, FileSystem,
                @{N='GB libres';E={[math]::Round($_.SizeRemaining/1GB,1)}} -AutoSize
        $letra = Read-Host "Escribi la letra de la unidad de bootfs (ej. E)"
        $root = "$($letra.TrimEnd(':'))\"
    }
}

$config  = Join-Path $root 'config.txt'
$cmdline = Join-Path $root 'cmdline.txt'
if (-not (Test-Path $config) -or -not (Test-Path $cmdline)) {
    throw "En $root no estan config.txt/cmdline.txt. No parece la particion bootfs."
}

# 2) Backup.
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
Copy-Item $config  "$root\config.txt.bak-$stamp"  -Force
Copy-Item $cmdline "$root\cmdline.txt.bak-$stamp" -Force
Write-Host "Backup: config.txt.bak-$stamp / cmdline.txt.bak-$stamp"

# 3) config.txt: agregar dtoverlay=dwc2 si falta.
$cfg = Get-Content $config -Raw
if ($cfg -notmatch '(?m)^\s*dtoverlay=dwc2\s*$') {
    $cfg = $cfg.TrimEnd("`r", "`n") + "`ndtoverlay=dwc2`n"
    [IO.File]::WriteAllText($config, $cfg, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "config.txt: + dtoverlay=dwc2"
} else {
    Write-Host "config.txt: dtoverlay=dwc2 ya estaba"
}

# 4) cmdline.txt: una sola linea, LF, sin restos de intentos previos.
$cmd = (Get-Content $cmdline -Raw).Trim()
$cmd = $cmd -replace ' modules-load=dwc2[^ ]*', ''
$cmd = $cmd -replace ' ip=192\.168\.7\.2::192\.168\.7\.1:255\.255\.255\.0::usb0:off', ''
$cmd = $cmd -replace ' systemd\.run=[^ ]+', ''
$cmd = $cmd -replace ' systemd\.run_success_action=[^ ]+', ''
$cmd = $cmd -replace ' systemd\.unit=kernel-command-line\.target', ''
if ($cmd -match 'rootwait') {
    $cmd = $cmd -replace 'rootwait', 'rootwait modules-load=dwc2,g_ether'
} else {
    $cmd += ' modules-load=dwc2,g_ether'
}
$cmd += ' systemd.run=/boot/firmware/setup-usb.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target'
[IO.File]::WriteAllText($cmdline, $cmd + "`n", (New-Object System.Text.UTF8Encoding($false)))
Write-Host "cmdline.txt: gadget + script de arranque"

# 5) Copiar el script y el LEEME a la SD.
Copy-Item (Join-Path $PSScriptRoot 'setup-usb.sh') (Join-Path $root 'setup-usb.sh') -Force
Copy-Item (Join-Path $PSScriptRoot 'LEEME.txt')     (Join-Path $root 'LEEME.txt')     -Force
Write-Host "Copiados setup-usb.sh y LEEME.txt a $root"

Write-Host ""
Write-Host "LISTO. Expulsa la SD, ponela en la Pi y conecta el USB/OTG a la PC."
Write-Host "La Pi arranca normal; en ~1-2 min aparece la placa de red nueva."
