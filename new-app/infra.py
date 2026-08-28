"""
infra.py — simulated hypervisor + security helpers.

The real StarCloud-HVM-PANEL drives LXC containers over SSH (paramiko). That is
not possible inside this sandbox, so the container lifecycle is simulated with
the same state machine and the same fields the panel exposes: installing ->
running / stopped / suspended / error, install_pct, per-VPS CPU / RAM / disk /
network metrics, snapshots, port forwards.

Everything here is deterministic-ish random so the dashboard looks alive.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import random
import secrets
import struct
import time

from db import execute, get_setting, one, q

# --------------------------------------------------------------- identity
def random_password(length: int = 18) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#%^*-_"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def api_token() -> str:
    return "sc_live_" + secrets.token_hex(24)


def totp_secret(length: int = 32) -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _hotp(secret_b32: str, counter: int, digits: int = 6) -> str:
    key = base64.b32decode(secret_b32.upper() + "=" * ((8 - len(secret_b32) % 8) % 8))
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp_now(secret_b32: str) -> str:
    return _hotp(secret_b32, int(time.time()) // 30)


def totp_verify(secret_b32: str, code: str, window: int = 1) -> bool:
    code = (code or "").strip()
    if not code.isdigit():
        return False
    step = int(time.time()) // 30
    return any(hmac.compare_digest(_hotp(secret_b32, step + i), code) for i in range(-window, window + 1))


def otpauth_uri(secret_b32: str, account: str, issuer: str = "StarCloud") -> str:
    return f"otpauth://totp/{issuer}:{account}?secret={secret_b32}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


# --------------------------------------------------------------- network
def _next_ip() -> str:
    """Deterministic-ish free public IP inside a reserved documentation range."""
    for _ in range(500):
        ip = f"203.0.{random.randint(1, 254)}.{random.randint(2, 254)}"
        if one("SELECT id FROM vps WHERE ip = ?", (ip,)) is None:
            return ip
    return "203.0.137." + str(random.randint(2, 254))


def _next_host_port() -> int:
    for _ in range(500):
        port = random.randint(20000, 60000)
        if one("SELECT id FROM ports WHERE host_port = ?", (port,)) is None:
            return port
    return random.randint(20000, 60000)


def hostname_for(os_slug: str, name: str) -> str:
    base = "".join(ch for ch in name.lower() if ch.isalnum()) or "vps"
    return f"{base}-{os_slug.split('-')[0]}-{secrets.token_hex(2)}"


# --------------------------------------------------------------- metrics
def synth_metrics(vps, prev: dict | None = None) -> dict:
    """Produce plausible live metrics for a VPS row (sqlite3.Row)."""
    status = vps["status"]
    if status in ("stopped", "suspended", "installing"):
        return {"cpu": 0.0, "ram_used_mb": 0, "ram_total_mb": vps["ram_mb"],
                "disk_used_gb": round(vps["disk_gb"] * 0.18, 2), "disk_total_gb": vps["disk_gb"],
                "net_in_kbps": 0, "net_out_kbps": 0, "uptime_sec": 0, "status": status}

    base_cpu = {"running": random.uniform(2, 34)}.get(status, 0.0)
    if prev:
        base_cpu = max(0.5, min(96.0, prev.get("cpu", base_cpu) + random.uniform(-7, 7)))
    ram_total = vps["ram_mb"]
    ram_used = int(ram_total * random.uniform(0.12, 0.62))
    disk_used = round(vps["disk_gb"] * random.uniform(0.16, 0.48), 2)
    uptime = (prev.get("uptime_sec", 3600) + 30) if prev else random.randint(3600, 86400 * 9)
    return {
        "cpu": round(base_cpu, 1),
        "ram_used_mb": ram_used,
        "ram_total_mb": ram_total,
        "disk_used_gb": disk_used,
        "disk_total_gb": vps["disk_gb"],
        "net_in_kbps": random.randint(20, 4200),
        "net_out_kbps": random.randint(10, 2600),
        "uptime_sec": uptime,
        "status": status,
    }


def metrics_from_row(vps) -> dict:
    raw = vps["last_stats"]
    if raw:
        try:
            return json.loads(raw)
        except (TypeError, ValueError):
            pass
    return synth_metrics(vps)


def tick_vps() -> int:
    """Advance the simulated lifecycle one step. Returns number of rows touched."""
    touched = 0

    # installing -> running, in 12% steps (~30s to provision like the panel claims)
    for row in q("SELECT * FROM vps WHERE status = 'installing'"):
        pct = min(100, row["install_pct"] + random.randint(9, 22))
        if pct >= 100:
            execute("UPDATE vps SET install_pct = 100, status = 'running' WHERE id = ?", (row["id"],))
        else:
            execute("UPDATE vps SET install_pct = ? WHERE id = ?", (pct, row["id"]))
        touched += 1

    for row in q("SELECT * FROM vps WHERE status = 'reinstalling'"):
        pct = min(100, row["install_pct"] + random.randint(12, 26))
        if pct >= 100:
            execute("UPDATE vps SET install_pct = 100, status = 'running', root_password = ? WHERE id = ?",
                    (random_password(), row["id"]))
        else:
            execute("UPDATE vps SET install_pct = ? WHERE id = ?", (pct, row["id"]))
        touched += 1

    for row in q("SELECT * FROM vps WHERE status = 'migrating'"):
        pct = min(100, row["install_pct"] + random.randint(10, 30))
        if pct >= 100:
            execute("UPDATE vps SET install_pct = 100, status = 'running' WHERE id = ?", (row["id"],))
        else:
            execute("UPDATE vps SET install_pct = ? WHERE id = ?", (pct, row["id"]))
        touched += 1

    for row in q("SELECT * FROM vps WHERE status IN ('running','stopped','suspended')"):
        prev = metrics_from_row(row)
        metrics = synth_metrics(row, prev)
        execute("UPDATE vps SET last_stats = ? WHERE id = ?", (json.dumps(metrics), row["id"]))
        touched += 1

    return touched


# --------------------------------------------------------------- actions
VALID_ACTIONS = {"start", "stop", "restart", "shutdown", "reboot"}


def control_vps(vps_id: int, action: str) -> tuple[bool, str]:
    vps = one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if vps is None:
        return False, "VPS not found"
    if vps["suspended"]:
        return False, "VPS is suspended — contact support"

    if action in ("start", "reboot", "restart"):
        execute("UPDATE vps SET status = 'running' WHERE id = ?", (vps_id,))
        return True, f"VPS {action} signal sent"
    if action in ("stop", "shutdown"):
        execute("UPDATE vps SET status = 'stopped' WHERE id = ?", (vps_id,))
        return True, "VPS is shutting down"
    return False, f"Unknown action: {action}"


def create_vps(user_id: int, plan: dict, name: str, os_slug: str, node_id: int | None,
               months: int = 1) -> int:
    now = time.time()
    ip = _next_ip()
    host = hostname_for(os_slug, name)
    vps_id = execute(
        """INSERT INTO vps(user_id, node_id, name, os, hostname, ip, cpu_cores, ram_mb, disk_gb,
                           swap_mb, bandwidth_gb, status, install_pct, root_password,
                           expires_at, created_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (user_id, node_id, name, os_slug, host, ip, plan["cpu"], plan["ram_mb"], plan["disk_gb"],
         plan["swap_mb"], plan["bandwidth_gb"], "installing", 0, random_password(),
         now + months * 30 * 86400, now),
    )
    # seed default SSH port forward
    execute("INSERT INTO ports(vps_id, host_port, target_port, protocol, label, created_at) VALUES(?,?,?,?,?,?)",
            (vps_id, _next_host_port(), 22, "tcp", "SSH", now))
    return vps_id


def quota_for(user_id: int) -> dict:
    max_vps = int(get_setting("max_vps_per_user", "5") or 5)
    used = one("SELECT COUNT(*) AS c FROM vps WHERE user_id = ?", (user_id,))["c"]
    return {"used": used, "max": max_vps, "remaining": max(0, max_vps - used)}


def expiry_badge(expires_at: float | None) -> dict:
    """Same thresholds as the panel's formatExpirationTime()."""
    if not expires_at:
        return {"text": "No Expiry", "cls": "badge-secondary", "icon": "fa-infinity"}
    diff = expires_at - time.time()
    if diff < 0:
        return {"text": "Expired", "cls": "badge-expired", "icon": "fa-triangle-exclamation"}
    days = int(diff // 86400)
    hours = int((diff % 86400) // 3600)
    if days == 0:
        return {"text": f"{hours}h left", "cls": "badge-expired", "icon": "fa-clock"}
    if days <= 3:
        return {"text": f"{days}d left", "cls": "badge-expiring-soon", "icon": "fa-clock"}
    if days <= 7:
        return {"text": f"{days}d left", "cls": "badge-warning", "icon": "fa-clock"}
    return {"text": f"{days}d left", "cls": "badge-success", "icon": "fa-clock"}


def system_info() -> dict:
    """Read real numbers from /proc where available (psutil is not a dependency)."""
    info = {"cpu_model": "unknown", "cpu_count": os.cpu_count() or 1,
            "load": [0.0, 0.0, 0.0], "ram_total_mb": 0, "ram_used_mb": 0,
            "uptime_sec": 0, "hostname": os.uname().nodename,
            "kernel": os.uname().release, "python": os.sys.version.split()[0]}
    try:
        with open("/proc/cpuinfo") as fh:
            for line in fh:
                if line.lower().startswith("model name"):
                    info["cpu_model"] = line.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    try:
        with open("/proc/meminfo") as fh:
            mem = {}
            for line in fh:
                key, _, rest = line.partition(":")
                mem[key.strip()] = int(rest.strip().split()[0])  # kB
            info["ram_total_mb"] = mem.get("MemTotal", 0) // 1024
            avail = mem.get("MemAvailable", 0)
            info["ram_used_mb"] = (mem.get("MemTotal", 0) - avail) // 1024
    except (OSError, ValueError):
        pass
    try:
        with open("/proc/uptime") as fh:
            info["uptime_sec"] = int(float(fh.read().split()[0]))
    except (OSError, ValueError):
        pass
    try:
        info["load"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        pass
    return info


def human_duration(seconds: float) -> str:
    seconds = int(seconds or 0)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    if seconds < 86400:
        return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
    return f"{seconds // 86400}d {(seconds % 86400) // 3600}h"
