# Check all network adapters and their IP addresses
Write-Host "=== Network Adapters (all) ===" -ForegroundColor Cyan
Get-NetAdapter | Format-Table Name, Status, ifIndex, MacAddress, LinkSpeed -AutoSize

Write-Host "`n=== All IP addresses ===" -ForegroundColor Cyan
Get-NetIPAddress | Where-Object {$_.AddressFamily -eq "IPv4"} | Format-Table InterfaceAlias, IPAddress, PrefixLength -AutoSize

Write-Host "`n=== USB devices (all) ===" -ForegroundColor Cyan
Get-PnpDevice | Where-Object {$_.Class -eq "USB" -or $_.Class -eq "Net"} | Format-Table FriendlyName, Status, InstanceId -AutoSize
