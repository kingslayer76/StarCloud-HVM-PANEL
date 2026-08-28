#!/usr/bin/env python3
"""
StarCloud — VPS cloud hosting platform.

Theme is identical to StarCloud-HVM-PANEL: the stylesheet is extracted from the
panel's templates/base.html by `python3 tools/sync_theme.py`. See
docs/THEME_SPEC.md — no new colors, radii or fonts are introduced anywhere.

Run:  python3 app.py     ->  http://0.0.0.0:5055
"""
from __future__ import annotations

import json
import os
import threading
import time

from flask import Flask, request

import db as database
import infra

APP_VERSION = os.getenv("APP_VERSION", "1.0.0")


# ------------------------------------------------------------------ helpers
from helpers import (admin_required, current_user, login_required,  # noqa: F401,E402
                     theme_custom_of, user_owns_vps)


# --------------------------------------------------------------- nav config
USER_NAV = [
    {"title": "Main", "links": [
        {"label": "Dashboard", "icon": "fa-chart-pie", "endpoint": "app.dashboard", "url": "/dashboard"},
        {"label": "My VPS", "icon": "fa-server", "endpoint": "app.vps_list", "url": "/vps"},
        {"label": "Create VPS", "icon": "fa-plus", "endpoint": "app.vps_create", "url": "/vps/create"},
    ]},
    {"title": "Management", "links": [
        {"label": "Port Forwarding", "icon": "fa-plug", "endpoint": "app.ports", "url": "/ports"},
        {"label": "Snapshots", "icon": "fa-camera", "endpoint": "app.snapshots", "url": "/snapshots"},
        {"label": "Billing", "icon": "fa-file-invoice-dollar", "endpoint": "app.billing", "url": "/billing"},
        {"label": "Notifications", "icon": "fa-bell", "endpoint": "app.notifications", "url": "/notifications"},
        {"label": "Profile & Theme", "icon": "fa-user-gear", "endpoint": "app.profile", "url": "/profile"},
    ]},
]

ADMIN_NAV = [
    {"title": "Administration", "links": [
        {"label": "Dashboard", "icon": "fa-chart-pie", "endpoint": "admin.dashboard", "url": "/admin"},
        {"label": "Users", "icon": "fa-users", "endpoint": "admin.users", "url": "/admin/users"},
        {"label": "All VPS", "icon": "fa-server", "endpoint": "admin.vps", "url": "/admin/vps"},
        {"label": "Expiring VPS", "icon": "fa-hourglass-half", "endpoint": "admin.expiring", "url": "/admin/vps/expiring"},
        {"label": "Nodes", "icon": "fa-circle-nodes", "endpoint": "admin.nodes", "url": "/admin/nodes"},
    ]},
    {"title": "System", "links": [
        {"label": "Settings", "icon": "fa-gear", "endpoint": "admin.settings", "url": "/admin/settings"},
        {"label": "System Info", "icon": "fa-microchip", "endpoint": "admin.system_info", "url": "/admin/system-info"},
        {"label": "Logs", "icon": "fa-scroll", "endpoint": "admin.logs", "url": "/admin/logs"},
        {"label": "Backups", "icon": "fa-database", "endpoint": "admin.backups", "url": "/admin/backups"},
        {"label": "Maintenance", "icon": "fa-screwdriver-wrench", "endpoint": "admin.maintenance", "url": "/admin/maintenance"},
    ]},
]


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    database.init_db()

    from views_public import bp as public_bp
    from views_app import bp as app_bp
    from views_admin import bp as admin_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(app_bp)
    app.register_blueprint(admin_bp)

    @app.context_processor
    def inject_globals():
        user = current_user()
        settings = database.all_settings()
        unread = 0
        if user:
            row = database.one(
                "SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0",
                (user["id"],))
            unread = row["c"] if row else 0

        is_admin_area = bool(user and user["is_admin"] and (request.path or "").startswith("/admin"))
        nav = ADMIN_NAV if is_admin_area else USER_NAV

        # mark the active nav entry for detail pages too
        endpoint = request.endpoint or ""
        active_prefix = endpoint.rsplit(".", 1)[0] if "." in endpoint else endpoint
        for section in nav:
            for link in section["links"]:
                link["active"] = (link["endpoint"] == endpoint) or (
                    active_prefix and link["endpoint"].startswith(active_prefix + "."))

        return {
            "panel_name": settings["site_name"],
            "footer_text": settings["footer_text"],
            "app_version": APP_VERSION,
            "theme_mode": (user["theme"] if user else settings["theme_mode"]) or "dark",
            "theme_custom": theme_custom_of(user),
            "video_background_enabled": settings["video_background_enabled"] == "1",
            "video_background_url": settings["video_background_url"],
            "registration_enabled": settings["registration_enabled"] == "1",
            "maintenance_mode": settings["maintenance_mode"] == "1",
            "maintenance_message": settings["maintenance_message"],
            "currency": settings["currency"],
            "currency_symbol": {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£"}.get(settings["currency"], "$"),
            "support_email": settings["support_email"],
            "current_user": user,
            "is_admin_area": is_admin_area,
            "nav": nav,
            "unread_notifications": unread,
            "os_images": database.OS_IMAGES,
            "plans": database.PLANS,
            "year": time.localtime().tm_year,
            "now": lambda: time.time(),
        }

    @app.template_filter("dt")
    def _dt(ts, fmt="%d %b %Y, %H:%M"):
        if not ts:
            return "—"
        return time.strftime(fmt, time.localtime(float(ts)))

    @app.template_filter("mb")
    def _mb(value):
        value = float(value or 0)
        if value >= 1024:
            return f"{value / 1024:.1f} GB"
        return f"{value:.0f} MB"

    @app.template_filter("duration")
    def _duration(seconds):
        return infra.human_duration(seconds)

    @app.errorhandler(403)
    def forbidden(_e):
        from flask import render_template
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_e):
        from flask import render_template
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(_e):
        from flask import render_template
        return render_template("errors/500.html"), 500

    return app


# ------------------------------------------------------------ maintenance gate
def _install_maintenance_gate(app: Flask) -> None:
    # Only the authenticated app area is gated. Every public endpoint stays up so
    # the marketing pages, the status page (linked from the maintenance page) and
    # the sign-in flow keep working while the panel itself is offline.
    @app.before_request
    def _gate():
        if database.get_setting("maintenance_mode", "0") != "1":
            return None
        endpoint = request.endpoint or ""
        if endpoint.startswith("public.") or endpoint == "static" or (request.path or "").startswith("/static"):
            return None
        user = current_user()
        if user is not None and user["is_admin"]:
            return None
        from flask import render_template
        return render_template("errors/maintenance.html"), 503


def start_ticker(app: Flask, interval: float = 5.0) -> threading.Thread:
    """Advance the simulated infrastructure, like the panel's live-stats manager."""
    def loop():
        with app.app_context():
            while True:
                try:
                    infra.tick_vps()
                except Exception as exc:  # keep the thread alive
                    print("[ticker] error:", exc)
                time.sleep(interval)

    thread = threading.Thread(target=loop, daemon=True, name="infra-ticker")
    thread.start()
    return thread


app = create_app()
_install_maintenance_gate(app)


def bootstrap_demo_data() -> None:
    """Create admin + demo user + a few VPS so the site is usable immediately."""
    from werkzeug.security import generate_password_hash

    if database.one("SELECT id FROM users WHERE username = 'admin'") is None:
        uid = database.execute(
            """INSERT INTO users(username, email, password_hash, is_admin, api_key, created_at)
               VALUES(?,?,?,?,?,?)""",
            ("admin", "admin@starcloud.local", generate_password_hash("admin123"), 1,
             infra.api_token(), time.time()),
        )
        database.notify(uid, "Welcome to StarCloud", "Your admin account is ready.", "success")
        database.log("system", "admin_created", "admin / admin123", "warning")

    demo = database.one("SELECT id FROM users WHERE username = 'demo'")
    if demo is None:
        from werkzeug.security import generate_password_hash as gph
        uid = database.execute(
            """INSERT INTO users(username, email, password_hash, api_key, created_at)
               VALUES(?,?,?,?,?)""",
            ("demo", "demo@starcloud.local", gph("demo1234"), infra.api_token(), time.time()),
        )
        database.notify(uid, "Welcome to StarCloud", "Deploy your first VPS in under 30 seconds.", "info")
        demo = database.one("SELECT id FROM users WHERE id = ?", (uid,))

    if database.one("SELECT COUNT(*) AS c FROM nodes")["c"] == 0:
        for host, ip, region, cores, ram, disk in [
            ("blr-edge-01", "10.20.0.11", "ap-south-1", 32, 131072, 2000),
            ("blr-edge-02", "10.20.0.12", "ap-south-1", 16, 65536, 1000),
            ("sin-core-01", "10.30.0.21", "ap-southeast-1", 64, 262144, 4000),
        ]:
            database.execute(
                """INSERT INTO nodes(hostname, ip, region, cpu_cores, ram_mb, disk_gb, status, created_at)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (host, ip, region, cores, ram, disk, "online", time.time()),
            )

    node = database.one("SELECT id FROM nodes ORDER BY id LIMIT 1")
    if database.one("SELECT COUNT(*) AS c FROM vps")["c"] == 0 and node and demo:
        plans = {p["slug"]: p for p in database.PLANS}
        for name, slug, os_slug, status in [
            ("web-01", "developer", "ubuntu-24.04", "running"),
            ("db-01", "business", "debian-12", "running"),
            ("staging", "starter", "alpine-3.20", "stopped"),
        ]:
            vps_id = infra.create_vps(demo["id"], plans[slug], name, os_slug, node["id"])
            database.execute("UPDATE vps SET status = ?, install_pct = 100 WHERE id = ?", (status, vps_id))
            database.execute("UPDATE vps SET last_stats = ? WHERE id = ?",
                             (json.dumps(infra.synth_metrics(
                                 database.one("SELECT * FROM vps WHERE id = ?", (vps_id,)))), vps_id))
            database.execute(
                "INSERT INTO invoices(user_id, vps_id, amount, plan, status, period, created_at) VALUES(?,?,?,?,?,?,?)",
                (demo["id"], vps_id, plans[slug]["price"], plans[slug]["name"], "paid", "monthly", time.time()),
            )
            database.execute(
                "INSERT INTO snapshots(vps_id, name, size_mb, scheduled, created_at) VALUES(?,?,?,?,?)",
                (vps_id, f"{name}-auto", round(120 + 40 * len(name), 1), 1, time.time() - 86400),
            )
        database.log("system", "demo_seeded", "3 VPS created for demo user", "info")


if __name__ == "__main__":
    bootstrap_demo_data()
    start_ticker(app)
    port = int(os.getenv("PORT", "5055"))
    app.run(host="0.0.0.0", port=port, debug=os.getenv("FLASK_DEBUG") == "1", threaded=True)
