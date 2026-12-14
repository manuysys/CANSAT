# Find all COM ports from registry
$keys = Get-ChildItem "HKLM:\SYSTEM\CurrentControlSet\Enum\USB" -Recurse -ErrorAction SilentlyContinue
foreach ($key in $keys) {
    $value = Get-ItemProperty "$key\Device Parameters" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty PortName -ErrorAction SilentlyContinue
    if ($value) {
        $parent = $key.PSPath -replace 'HKLM:\\', 'USB\\'
        Write-Output "COM Port: $value | Device: $parent"
    }
}

# Also try USB Serial\VID_ to find the Heltec
Get-ChildItem "HKLM:\SYSTEM\CurrentControlSet\Enum\USB\VID_258A*" -ErrorAction SilentlyContinue | ForEach-Object {
    $port = Get-ItemProperty "$_\Device Parameters" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty PortName -ErrorAction SilentlyContinue
    if ($port) {
        Write-Output "ESP32 COM Port: $port | Device: $($_.PSName)"
    }
}
