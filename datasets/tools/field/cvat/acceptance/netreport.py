"""Summarise conntrack evidence: every flow whose original source is a container (172.16/12) and whose destination is
NOT private/loopback/Docker-Desktop-internal. Maps source IPs to container names (docker network inspect) and
destination IPs to names seen in the Windows DNS cache. Usage: python netreport.py <netmon.log> [since-ISO]
"""
import ipaddress
import json
import re
import subprocess
import sys
from collections import defaultdict

log, since = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
names = {}
for net in subprocess.run(["docker", "network", "ls", "--format", "{{.Name}}"], capture_output=True, text=True).stdout.split():
    info = json.loads(subprocess.run(["docker", "network", "inspect", net], capture_output=True, text=True).stdout or "[]")
    for n in info:
        for c in (n.get("Containers") or {}).values():
            names[c["IPv4Address"].split("/")[0]] = c["Name"]
dns = defaultdict(set)
out = subprocess.run(["powershell", "-NoProfile", "-Command",
                      "Get-DnsClientCache | ForEach-Object { $_.Entry + ' ' + $_.Data }"], capture_output=True, text=True).stdout
for line in out.splitlines():
    parts = line.split()
    if len(parts) == 2:
        dns[parts[1]].add(parts[0])
flows = defaultdict(lambda: {"first": None, "last": None, "ports": set()})
internal_dns = defaultdict(int)
stamp = ""
pat = re.compile(r"^ipv4\s+\d+\s+(\w+)\s+\d+\s+\d+\s+.*?src=(\S+) dst=(\S+) sport=\d+ dport=(\d+)")
for line in open(log, encoding="utf-8", errors="ignore"):
    if line.startswith("@@ "):
        stamp = line[3:].strip()
        continue
    if since and stamp < since:
        continue
    m = pat.match(line)
    if not m:
        continue
    proto, src, dst, dport = m.groups()
    s, d = ipaddress.ip_address(src), ipaddress.ip_address(dst)
    if not (s in ipaddress.ip_network("172.16.0.0/12")):
        continue
    if d.is_private or d.is_loopback or d.is_link_local or d.is_multicast:
        if dport == "53":
            internal_dns[names.get(src, src)] += 1
        continue
    k = (names.get(src, src), dst, proto)
    f = flows[k]
    f["first"] = f["first"] or stamp
    f["last"] = stamp
    f["ports"].add(dport)
print(f"external flows from containers (since {since or 'start'}):")
for (c, d, p), f in sorted(flows.items(), key=lambda x: x[1]["first"]):
    print(f"  {c:28s} -> {d:16s} {p}/{','.join(sorted(f['ports']))}  first {f['first']} last {f['last']}  "
          f"names: {', '.join(sorted(dns.get(d, []))) or '?'}")
if not flows:
    print("  none")
print("container DNS lookups via Docker resolver (count of conntrack samples):", dict(internal_dns))
