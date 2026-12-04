param([string]$Out, [int]$Seconds = 5)
# Resource sampler: host free memory + per-container memory every $Seconds, until a stop file exists.
$stop = "$Out.stop"
while (-not (Test-Path $stop)) {
  $t = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
  $os = Get-CimInstance Win32_OperatingSystem
  $free = [math]::Round($os.FreePhysicalMemory/1MB, 2)
  $vm = (Get-Process -Name "vmmem*" -ErrorAction SilentlyContinue | Measure-Object WorkingSet64 -Sum).Sum
  $stats = docker stats --no-stream --format "{{.Name}}={{.MemUsage}}" 2>$null | Where-Object { $_ -match "cvat|traefik" }
  $sum = 0.0
  foreach ($s in $stats) { $u = ($s -split "=")[1].Split("/")[0].Trim(); if ($u -match "([\d.]+)(GiB|MiB|KiB|B)") { $v=[double]$matches[1]; switch($matches[2]){"GiB"{$v*=1024}"KiB"{$v/=1024}"B"{$v/=1048576}}; $sum+=$v } }
  "$t,host_free_gb=$free,vmmem_gb=$([math]::Round($vm/1GB,2)),containers=$($stats.Count),container_mib=$([math]::Round($sum,0))" | Out-File -Append -Encoding utf8 $Out
  Start-Sleep $Seconds
}
