"""
SQLite layer for the StarCloud platform.

Schema mirrors the feature surface of StarCloud-HVM-PANEL (165 routes in hvm.py):
users, vps, snapshots, ports, notifications, nodes, api_keys, settings, logs.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
DB_PATH = os.path.join(DATA_DIR, "panel.db")

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT NOT NULL UNIQUE,
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    is_admin        INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1,
    is_suspended    INTEGER NOT NULL DEFAULT 0,
    totp_secret     TEXT,
    totp_enabled    INTEGER NOT NULL DEFAULT 0,
    api_key         TEXT,
    theme           TEXT NOT NULL DEFAULT 'dark',
    theme_custom    TEXT,
    reset_token     TEXT,
    reset_expires   REAL,
    created_at      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    hostname     TEXT NOT NULL,
    ip           TEXT NOT NULL,
    region       TEXT NOT NULL DEFAULT 'ap-south-1',
    cpu_cores    INTEGER NOT NULL DEFAULT 8,
    ram_mb       INTEGER NOT NULL DEFAULT 16384,
    disk_gb      INTEGER NOT NULL DEFAULT 200,
    status       TEXT NOT NULL DEFAULT 'online',
    port         INTEGER NOT NULL DEFAULT 8089,
    last_check   REAL,
    notes        TEXT,
    created_at   REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS vps (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    node_id       INTEGER REFERENCES nodes(id),
    name          TEXT NOT NULL,
    os            TEXT NOT NULL,
    hostname      TEXT NOT NULL,
    ip            TEXT NOT NULL,
    cpu_cores     INTEGER NOT NULL,
    ram_mb        INTEGER NOT NULL,
    disk_gb       INTEGER NOT NULL,
    swap_mb       INTEGER NOT NULL DEFAULT 0,
    bandwidth_gb  INTEGER NOT NULL DEFAULT 500,
    status        TEXT NOT NULL DEFAULT 'installing',
    install_pct   INTEGER NOT NULL DEFAULT 0,
    root_password TEXT,
    notes         TEXT,
    suspended     INTEGER NOT NULL DEFAULT 0,
    shared        INTEGER NOT NULL DEFAULT 0,
    expires_at    REAL,
    created_at    REAL NOT NULL,
    last_stats    TEXT
);

CREATE TABLE IF NOT EXISTS snapshots (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    vps_id     INTEGER NOT NULL REFERENCES vps(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    size_mb    REAL NOT NULL DEFAULT 0,
    scheduled  INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS ports (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    vps_id     INTEGER NOT NULL REFERENCES vps(id) ON DELETE CASCADE,
    host_port  INTEGER NOT NULL,
    target_port INTEGER NOT NULL,
    protocol   TEXT NOT NULL DEFAULT 'tcp',
    label      TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title      TEXT NOT NULL,
    message    TEXT,
    kind       TEXT NOT NULL DEFAULT 'info',
    is_read    INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    key_hash   TEXT NOT NULL,
    is_active  INTEGER NOT NULL DEFAULT 1,
    last_used  REAL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS activity_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    actor      TEXT,
    action     TEXT NOT NULL,
    detail     TEXT,
    level      TEXT NOT NULL DEFAULT 'info',
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    vps_id     INTEGER REFERENCES vps(id) ON DELETE SET NULL,
    amount     REAL NOT NULL,
    plan       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'paid',
    period     TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""

# Settings keys are the same ones the source panel exposes via get_setting().
DEFAULT_SETTINGS = {
    "site_name": "StarCloud",
    "footer_text": "Powered by StarCloud",
    "theme_mode": "dark",
    "registration_enabled": "1",
    "maintenance_mode": "0",
    "maintenance_message": "We are performing scheduled maintenance.",
    "video_background_enabled": "0",
    "video_background_url": "https://motionbgs.com/media/6069/minecraft-aquarium.1920x1080.mp4",
    "max_vps_per_user": "5",
    "currency": "INR",
    "support_email": "support@starcloud.example",
}

OS_IMAGES = [
    {"slug": "ubuntu-24.04", "name": "Ubuntu 24.04 LTS", "family": "ubuntu", "icon": "fa-ubuntu", "brands": True},
    {"slug": "ubuntu-22.04", "name": "Ubuntu 22.04 LTS", "family": "ubuntu", "icon": "fa-ubuntu", "brands": True},
    {"slug": "debian-12", "name": "Debian 12 Bookworm", "family": "debian", "icon": "fa-linux", "brands": True},
    {"slug": "debian-11", "name": "Debian 11 Bullseye", "family": "debian", "icon": "fa-linux", "brands": True},
    {"slug": "alpine-3.20", "name": "Alpine Linux 3.20", "family": "alpine", "icon": "fa-feather", "brands": False},
    {"slug": "rocky-9", "name": "Rocky Linux 9", "family": "rocky", "icon": "fa-server", "brands": False},
    {"slug": "alma-9", "name": "AlmaLinux 9", "family": "alma", "icon": "fa-server", "brands": False},
    {"slug": "fedora-40", "name": "Fedora 40", "family": "fedora", "icon": "fa-fedora", "brands": True},
    {"slug": "centos-stream-9", "name": "CentOS Stream 9", "family": "centos", "icon": "fa-centos", "brands": True},
    {"slug": "kali-rolling", "name": "Kali Linux Rolling", "family": "kali", "icon": "fa-shield-halved", "brands": False},
    {"slug": "arch-linux", "name": "Arch Linux", "family": "arch", "icon": "fa-linux", "brands": True},
    {"slug": "opensuse-15.6", "name": "openSUSE Leap 15.6", "family": "suse", "icon": "fa-suse", "brands": True},
]

PLANS = [
    {"slug": "starter", "name": "Starter", "price": 199, "cpu": 1, "ram_mb": 1024, "disk_gb": 20,
     "bandwidth_gb": 500, "swap_mb": 0, "ports": 3, "snapshots": 2,
     "blurb": "Personal projects, bots and small sites."},
    {"slug": "developer", "name": "Developer", "price": 499, "cpu": 2, "ram_mb": 4096, "disk_gb": 60,
     "bandwidth_gb": 2000, "swap_mb": 1024, "ports": 8, "snapshots": 5,
     "blurb": "The everyday VPS for staging and services.", "popular": True},
    {"slug": "business", "name": "Business", "price": 1299, "cpu": 4, "ram_mb": 8192, "disk_gb": 160,
     "bandwidth_gb": 6000, "swap_mb": 2048, "ports": 16, "snapshots": 10,
     "blurb": "Production workloads with swap-locked memory."},
    {"slug": "enterprise", "name": "Enterprise", "price": 3499, "cpu": 8, "ram_mb": 32768, "disk_gb": 400,
     "bandwidth_gb": 20000, "swap_mb": 8192, "ports": 32, "snapshots": 25,
     "blurb": "CPU-pinned, dedicated-IP, priority support."},
]


def connect() -> sqlite3.Connection:
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def db():
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = _local.conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def q(sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    with db() as conn:
        return conn.execute(sql, params).fetchall()


def one(sql: str, params: tuple = ()) -> sqlite3.Row | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    with db() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid or cur.rowcount


def get_setting(key: str, default: str = "") -> str:
    row = one("SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row and row["value"] is not None else default


def set_setting(key: str, value: str) -> None:
    execute("INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))


def all_settings() -> dict[str, str]:
    out = dict(DEFAULT_SETTINGS)
    for row in q("SELECT key, value FROM settings"):
        out[row["key"]] = row["value"]
    return out


def log(actor: str | None, action: str, detail: str = "", level: str = "info") -> None:
    execute("INSERT INTO activity_log(actor, action, detail, level, created_at) VALUES(?,?,?,?,?)",
            (actor, action, detail, level, time.time()))


def notify(user_id: int, title: str, message: str = "", kind: str = "info") -> None:
    execute("INSERT INTO notifications(user_id, title, message, kind, created_at) VALUES(?,?,?,?,?)",
            (user_id, title, message, kind, time.time()))


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
    for key, value in DEFAULT_SETTINGS.items():
        if one("SELECT value FROM settings WHERE key = ?", (key,)) is None:
            set_setting(key, value)
