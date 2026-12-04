param([string]$Out)
# Windows-side outbound TCP connections of Docker Desktop processes, every 2 s, until a stop file exists.
$stop = "$Out.stop"; $seen = @{}
while (-not (Test-Path $stop)) {
  $p = Get-Process -Name "com.docker.backend","com.docker.vpnkit","vpnkit","com.docker.proxy","Docker Desktop" -ErrorAction SilentlyContinue
  $ids = $p.Id
  Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $ids -contains $_.OwningProcess -and $_.RemoteAddress -notin @("0.0.0.0","::","127.0.0.1","::1") } | ForEach-Object {
    $k = "$($_.RemoteAddress):$($_.RemotePort)"
    if (-not $seen.ContainsKey($k)) { $seen[$k]=1; "$((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')),$((Get-Process -Id $_.OwningProcess).Name),$k,$($_.State)" | Out-File -Append -Encoding utf8 $Out }
  }
  Start-Sleep 2
}
