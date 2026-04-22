

"""
Device scanner module — SmartNet Monitor

"""
import os
import logging
import socket
import subprocess
import time
from datetime import datetime, timezone
import urllib.request
import urllib.error
import json
logger = logging.getLogger(__name__)

# ── OUI / Vendor lookup ──────────────────────────────────────────────────────

def is_randomized_mac(mac: str) -> bool:
    """Second nibble 2/6/A/E = locally administered (randomized)."""
    try:
        return bool(int(mac.replace(":", "")[:2], 16) & 0x02)
    except Exception:
        return False


# def get_vendor_info(mac: str) -> tuple[str, str, str]:
#     """Returns (vendor, device_type, product). Uses manuf library if available."""
#     if is_randomized_mac(mac):
#         return "Unknown", "unknown", "Unknown Device"
#     try:
#         import manuf
#         p = manuf.MacParser()
#         vendor = p.get_manuf(mac) or "Unknown"
#         comment = p.get_comment(mac) or ""
#         return vendor, _infer_type(vendor, comment), comment or vendor
#     except ImportError:
#         pass

#     # Minimal fallback OUI map for most common prefixes only
#     oui = mac.upper().replace(":", "")[:6]
#     QUICK_OUI = {
#         "APPLE":  ["001EC2","001F5B","3C0754","AC9E17"],
#         "Samsung":["001777","2CF432","E82AEA"],
#         "Raspberry Pi": ["B827EB","DCA632"],
#         "Espressif": ["CC50E3","A4CF12"],
#         "TP-Link": ["EC086B","50 3EAA","C4E984"],
#         "VMware":  ["005056","000C29"],
#     }
#     for vendor, prefixes in QUICK_OUI.items():
#         if oui in prefixes:
#             return vendor, _infer_type(vendor, ""), vendor
#     return "Unknown", "unknown", "Unknown Device"


def _lookup_vendor_api(mac: str) -> str | None:
    """Try two free APIs in order. Returns vendor string or None."""
    
    apis = [
        # API 1: maclookup.app (more generous rate limit)
        {
            "url": f"https://api.maclookup.app/v2/macs/{mac}",
            "parse": lambda data: (
                json.loads(data).get("company") or None
                if json.loads(data).get("found") else None
            )
        },
        # API 2: macvendors.com (fallback)
        {
            "url": f"https://api.macvendors.com/{mac}",
            "parse": lambda data: data.strip() or None
        },
    ]
    
    for api in apis:
        try:
            req = urllib.request.Request(
                api["url"],
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                raw = r.read().decode()
                result = api["parse"](raw)
                if result:
                    return result
        except (urllib.error.HTTPError, urllib.error.URLError, Exception):
            continue  # try next API

    return None

_vendor_cache: dict[str, str] = {}

def _lookup_vendor_api_cached(mac: str) -> str | None:
    oui = mac.upper()[:8]  # cache by OUI, not full MAC
    if oui in _vendor_cache:
        return _vendor_cache[oui]
    result = _lookup_vendor_api(mac)
    if result:
        _vendor_cache[oui] = result
    return result

def get_vendor_info(mac: str) -> tuple[str, str, str]:
    if is_randomized_mac(mac):
        return "Unknown", "unknown", "Unknown Device"

    # 1. Try manuf library (local, no internet needed)
    try:
        import manuf
        p = manuf.MacParser()
        vendor = p.get_manuf(mac) or "Unknown"
        comment = p.get_comment(mac) or ""
        if vendor != "Unknown":
            return vendor, _infer_type(vendor, comment), comment or vendor
    except ImportError:
        pass

    # 2. Try free APIs with cache ← NEW
    vendor = _lookup_vendor_api_cached(mac)
    if vendor:
        return vendor, _infer_type(vendor, ""), vendor

    # 3. Minimal local OUI fallback
    oui = mac.upper().replace(":", "")[:6]
    QUICK_OUI = {
        "Apple":        ["001EC2", "001F5B", "3C0754", "AC9E17"],
        "Samsung":      ["001777", "2CF432", "E82AEA"],
        "Raspberry Pi": ["B827EB", "DCA632"],
        "Espressif":    ["CC50E3", "A4CF12"],
        "TP-Link":      ["EC086B", "503EAA", "C4E984"],
        "VMware":       ["005056", "000C29"],
    }
    for vendor, prefixes in QUICK_OUI.items():
        if oui in prefixes:
            return vendor, _infer_type(vendor, ""), vendor

    return "Unknown", "unknown", "Unknown Device"


def _infer_type(vendor: str, comment: str) -> str:
    v = (vendor + " " + comment).lower()
    if any(k in v for k in ("iphone","galaxy","pixel","oneplus","xiaomi","mobile","phone")):
        return "mobile"
    if any(k in v for k in ("macbook","laptop","thinkpad","latitude","surface")):
        return "laptop"
    if any(k in v for k in ("router","access point","tp-link","cisco","netgear","mikrotik")):
        return "network"
    if any(k in v for k in ("raspberry","esp32","esp8266","arduino","iot")):
        return "iot"
    if any(k in v for k in ("echo","chromecast","fire tv","apple tv","roku")):
        return "smart-home"
    if any(k in v for k in ("vmware","hyper-v","virtual")):
        return "vm"
    return "unknown"


# ── Hostname resolution ──────────────────────────────────────────────────────

def resolve_hostname(ip: str) -> str | None:
    try:
        name = socket.gethostbyaddr(ip)[0]
        return name if name != ip else None
    except Exception:
        return None


# ── ARP scanning ─────────────────────────────────────────────────────────────

def _scan_scapy(network: str) -> list[dict]:
    try:
        from scapy.all import ARP, Ether, srp
        result, _ = srp(Ether(dst="ff:ff:ff:ff:ff:ff") / ARP(pdst=network), timeout=3, verbose=False)
        return [{"ip": r.psrc, "mac": r.hwsrc.lower()} for _, r in result]
    except Exception as e:
        logger.debug(f"scapy failed: {e}")
        return []


def _scan_nmap(network: str) -> list[dict]:
    try:
        import nmap
        nm = nmap.PortScanner()
        nm.scan(hosts=network, arguments="-sn")
        return [{"ip": h, "mac": nm[h]["addresses"]["mac"].lower()}
                for h in nm.all_hosts() if "mac" in nm[h]["addresses"]]
    except Exception as e:
        logger.debug(f"nmap failed: {e}")
        return []


def _scan_arp_table(network: str) -> list[dict]:
    base = ".".join(network.split(".")[:3])
    procs = [subprocess.Popen(["ping","-c","1","-W","1",f"{base}.{i}"],
             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for i in range(1, 255)]
    for p in procs: p.wait()

    devices = []
    try:
        out = subprocess.run(["arp", "-a"], capture_output=True, text=True).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                ip, mac = parts[1].strip("()"), parts[3].lower()
                if ":" in mac and mac != "ff:ff:ff:ff:ff:ff":
                    devices.append({"ip": ip, "mac": mac})
    except Exception as e:
        logger.warning(f"ARP table read failed: {e}")
    return devices


# ── Main scan ────────────────────────────────────────────────────────────────

def scan_network(network: str) -> list[dict]:

    
    #first
    # raw = []
    # for name, fn in [("scapy", _scan_scapy), ("nmap", _scan_nmap), ("arp-table", _scan_arp_table)]:
    #     raw = fn(network)
    #     if raw:
    #         logger.info(f"[scanner] {name} found {len(raw)} devices")
    #         break

    #second
    raw = []
    for name, fn in [("scapy", _scan_scapy), ("nmap", _scan_nmap), ("arp-table", _scan_arp_table)]:
            result = fn(network)
            if result:
                raw.extend(result)
            logger.info(f"\n[scanner:inside] {name} found {len(raw)} devices")
    logger.info(f"[scanner] ==>found {len(raw)} devices")

    print(f"\n==> Raw output devices : {raw}\n")

    enriched = []
    for d in raw:
        hostname = resolve_hostname(d["ip"])
        vendor, device_type, product = get_vendor_info(d["mac"])
        enriched.append({
            "ip": d["ip"],
            "mac": d["mac"],
            "hostname": hostname,
            "vendor": vendor,
            "device_type": device_type,
            "suggested_name": hostname or product,
            "mac_randomized": is_randomized_mac(d["mac"]),
            "scanned_at": datetime.now(timezone.utc),
        })

    logger.info(f"[scanner] enriched {len(enriched)} devices")
    print(f"===> enriched {len(enriched)} devices.")
    return enriched


# ── Bandwidth ────────────────────────────────────────────────────────────────

_prev_bandwidth: dict[str, dict] = {}

def get_bandwidth_snapshot() -> dict[str, dict]:
    import re
    global _prev_bandwidth
    now_ts = time.time()
    current: dict[str, dict] = {}

    try:
        out = subprocess.run(["conntrack","-L","--output","extended"],
                            capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            src = re.search(r"src=(\d+\.\d+\.\d+\.\d+)", line)
            byt = re.search(r"bytes=(\d+)", line)
            if not src: continue
            ip = src.group(1)
            current.setdefault(ip, {"sent": 0, "recv": 0})
            current[ip]["sent"] += int(byt.group(1)) if byt else 0
    except Exception as e:
        logger.debug(f"[bandwidth] conntrack unavailable: {e}")
        return {}

    snap = {}
    for ip, c in current.items():
        prev = _prev_bandwidth.get(ip)
        interval = max(now_ts - prev["ts"], 1) if prev else 1
        ds = max(c["sent"] - prev["sent"], 0) if prev else 0
        dr = max(c["recv"] - prev["recv"], 0) if prev else 0
        snap[ip] = {
            "bytes_sent": ds, "bytes_recv": dr,
            "rate_up_kbps": round(ds / interval / 1024, 2),
            "rate_down_kbps": round(dr / interval / 1024, 2),
            "interval_seconds": int(interval),
        }
        _prev_bandwidth[ip] = {**c, "ts": now_ts}

    return snap

