# Find all COM ports from registry - simple approach
Write-Output "Looking for COM ports..."
Write-Output "=== USB devices with COM ports ==="
Get-ChildItem "HKLM:\SYSTEM\CurrentControlSet\Enum\USB" -Recurse -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Device Parameters' } | ForEach-Object {
    try {
        $port = (Get-ItemProperty "$_" -ErrorAction SilentlyContinue).PortName
        if ($port) {
            Write-Output "COM: $port | Path: $($_.PSPath)"
        }
    } catch {}
}
