$port = New-Object System.IO.Ports.SerialPort COM4,115200,None,8,one
$port.Open()
$timeout = 90
$start = Get-Date
$count = 0
Write-Output "=== Escuchando COM4 (90 seg max o 15 paquetes) ==="
while (($start.AddSeconds($timeout)) -gt (Get-Date) -and $count -lt 15) {
    if ($port.IsOpen) {
        $line = $port.ReadLine()
        if ($line) {
            $count++
            $timestamp = Get-Date -Format 'HH:mm:ss'
            Write-Output "[$timestamp] $line"
        }
        Start-Sleep -Milliseconds 2000
    }
}
$port.Close()
Write-Output "=== Fin de escucha ($count paquetes recibidos) ==="
