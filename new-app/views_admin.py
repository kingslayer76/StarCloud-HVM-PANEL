"""
views_admin.py — the admin area.

Mirrors StarCloud-HVM-PANEL's /admin/* surface: users, all VPS, expiring VPS,
nodes, settings, system info, logs, backups, maintenance.
"""
from __future__ import annotations

import json
import os
import time

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, url_for)
from werkzeug.security import generate_password_hash

import db as database
import infra
from helpers import admin_required, current_user

bp = Blueprint("admin", __name__, url_prefix="/admin")

BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "backups")


# ============================================================ dashboard
@bp.route("/")
@admin_required
def dashboard():
    stats = {
        "users": database.one("SELECT COUNT(*) AS c FROM users")["c"],
        "admins": database.one("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")["c"],
        "suspended_users": database.one("SELECT COUNT(*) AS c FROM users WHERE is_suspended = 1")["c"],
        "vps": database.one("SELECT COUNT(*) AS c FROM vps")["c"],
        "running": database.one("SELECT COUNT(*) AS c FROM vps WHERE status = 'running'")["c"],
        "installing": database.one("SELECT COUNT(*) AS c FROM vps WHERE status IN ('installing','reinstalling','migrating')")["c"],
        "nodes": database.one("SELECT COUNT(*) AS c FROM nodes")["c"],
        "nodes_online": database.one("SELECT COUNT(*) AS c FROM nodes WHERE status = 'online'")["c"],
        "snapshots": database.one("SELECT COUNT(*) AS c FROM snapshots")["c"],
        "ports": database.one("SELECT COUNT(*) AS c FROM ports")["c"],
        "revenue": database.one("SELECT COALESCE(SUM(amount),0) AS t FROM invoices WHERE status='paid'")["t"],
    }
    recent_vps = database.q(
        """SELECT v.*, u.username FROM vps v JOIN users u ON u.id = v.user_id
           ORDER BY v.created_at DESC LIMIT 8""")
    recent_users = database.q("SELECT * FROM users ORDER BY created_at DESC LIMIT 6")
    logs = database.q("SELECT * FROM activity_log ORDER BY created_at DESC LIMIT 12")
    expiring = database.q(
        "SELECT v.*, u.username FROM vps v JOIN users u ON u.id = v.user_id "
        "WHERE v.expires_at IS NOT NULL AND v.expires_at < ? ORDER BY v.expires_at LIMIT 8",
        (time.time() + 7 * 86400,))
    return render_template("admin/dashboard.html", stats=stats, recent_vps=recent_vps,
                           recent_users=recent_users, logs=logs, expiring=expiring,
                           sys=infra.system_info())


@bp.route("/api/stats")
@admin_required
def api_stats():
    rows = database.q("SELECT * FROM vps")
    cpu = sum(float(infra.metrics_from_row(r).get("cpu") or 0) for r in rows)
    ram = sum(float(infra.metrics_from_row(r).get("ram_used_mb") or 0) for r in rows)
    return jsonify({"vps": len(rows), "cpu_sum": round(cpu, 1), "ram_used_mb": int(ram),
                    "time": int(time.time())})


# ============================================================ users
@bp.route("/users")
@admin_required
def users():
    search = (request.args.get("q") or "").strip()
    if search:
        like = f"%{search}%"
        rows = database.q(
            """SELECT u.*, (SELECT COUNT(*) FROM vps WHERE user_id = u.id) AS vps_count
               FROM users u WHERE u.username LIKE ? OR u.email LIKE ? ORDER BY u.id DESC""",
            (like, like))
    else:
        rows = database.q(
            """SELECT u.*, (SELECT COUNT(*) FROM vps WHERE user_id = u.id) AS vps_count
               FROM users u ORDER BY u.id DESC""")
    return render_template("admin/users.html", users=rows, search=search)


@bp.route("/users/create", methods=["POST"])
@admin_required
def user_create():
    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip().lower()
    password = request.form.get("password") or ""
    is_admin = 1 if request.form.get("is_admin") else 0

    if len(username) < 3 or "@" not in email or len(password) < 8:
        flash("Username (3+), a valid email and an 8+ character password are required.", "danger")
        return redirect(url_for("admin.users"))
    if database.one("SELECT id FROM users WHERE lower(username)=lower(?) OR lower(email)=?",
                    (username, email)):
        flash("That username or email already exists.", "danger")
        return redirect(url_for("admin.users"))

    database.execute(
        """INSERT INTO users(username, email, password_hash, is_admin, api_key, created_at)
           VALUES(?,?,?,?,?,?)""",
        (username, email, generate_password_hash(password), is_admin, infra.api_token(), time.time()))
    database.log(current_user()["username"], "admin_user_create", username, "warning")
    flash(f"User “{username}” created.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/edit", methods=["POST"])
@admin_required
def user_edit(user_id):
    target = database.one("SELECT * FROM users WHERE id = ?", (user_id,))
    if target is None:
        abort(404)
    email = (request.form.get("email") or "").strip().lower()
    is_admin = 1 if request.form.get("is_admin") else 0
    is_active = 1 if request.form.get("is_active") else 0
    is_suspended = 1 if request.form.get("is_suspended") else 0
    if "@" not in email:
        flash("Enter a valid email address.", "danger")
        return redirect(url_for("admin.users"))
    database.execute(
        "UPDATE users SET email = ?, is_admin = ?, is_active = ?, is_suspended = ? WHERE id = ?",
        (email, is_admin, is_active, is_suspended, user_id))
    database.log(current_user()["username"], "admin_user_edit", target["username"], "warning")
    flash(f"User “{target['username']}” updated.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/reset-password", methods=["POST"])
@admin_required
def user_reset_password(user_id):
    target = database.one("SELECT * FROM users WHERE id = ?", (user_id,))
    if target is None:
        abort(404)
    new_pw = request.form.get("password") or infra.random_password(14)
    if len(new_pw) < 8:
        flash("Password must be at least 8 characters.", "danger")
        return redirect(url_for("admin.users"))
    database.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                     (generate_password_hash(new_pw), user_id))
    database.notify(user_id, "Password reset by an administrator",
                    f"Your new password is {new_pw}", "warning")
    database.log(current_user()["username"], "admin_user_reset_pw", target["username"], "danger")
    flash(f"Password for “{target['username']}” reset to: {new_pw}", "warning")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/delete", methods=["POST"])
@admin_required
def user_delete(user_id):
    target = database.one("SELECT * FROM users WHERE id = ?", (user_id,))
    if target is None:
        abort(404)
    if target["id"] == current_user()["id"]:
        flash("You cannot delete your own account.", "danger")
        return redirect(url_for("admin.users"))
    database.execute("DELETE FROM users WHERE id = ?", (user_id,))
    database.log(current_user()["username"], "admin_user_delete", target["username"], "danger")
    flash(f"User “{target['username']}” and all their VPS were deleted.", "success")
    return redirect(url_for("admin.users"))


# ============================================================ VPS
@bp.route("/vps")
@admin_required
def vps():
    status = (request.args.get("status") or "").strip()
    sql = "SELECT v.*, u.username FROM vps v JOIN users u ON u.id = v.user_id"
    params: list = []
    if status:
        sql += " WHERE v.status = ?"
        params.append(status)
    sql += " ORDER BY v.created_at DESC"
    rows = database.q(sql, tuple(params))
    return render_template("admin/vps.html", vps_list=rows, active_status=status)


@bp.route("/vps/expiring")
@admin_required
def expiring():
    days = int(request.args.get("days") or 7)
    rows = database.q(
        """SELECT v.*, u.username, u.email FROM vps v JOIN users u ON u.id = v.user_id
           WHERE v.expires_at IS NOT NULL AND v.expires_at < ? ORDER BY v.expires_at""",
        (time.time() + days * 86400,))
    return render_template("admin/expiring.html", vps_list=rows, days=days)


@bp.route("/vps/<int:vps_id>/suspend", methods=["POST"])
@admin_required
def vps_suspend(vps_id):
    vps = database.one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if vps is None:
        abort(404)
    database.execute("UPDATE vps SET suspended = 1, status = 'suspended' WHERE id = ?", (vps_id,))
    database.notify(vps["user_id"], "VPS suspended", f"{vps['name']} was suspended by an administrator.", "danger")
    database.log(current_user()["username"], "admin_vps_suspend", vps["name"], "danger")
    flash(f"“{vps['name']}” suspended.", "warning")
    return redirect(request.referrer or url_for("admin.vps"))


@bp.route("/vps/<int:vps_id>/unsuspend", methods=["POST"])
@admin_required
def vps_unsuspend(vps_id):
    vps = database.one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if vps is None:
        abort(404)
    database.execute("UPDATE vps SET suspended = 0, status = 'running' WHERE id = ?", (vps_id,))
    database.notify(vps["user_id"], "VPS reactivated", f"{vps['name']} is running again.", "success")
    database.log(current_user()["username"], "admin_vps_unsuspend", vps["name"], "warning")
    flash(f"“{vps['name']}” reactivated.", "success")
    return redirect(request.referrer or url_for("admin.vps"))


@bp.route("/vps/<int:vps_id>/renew", methods=["POST"])
@admin_required
def vps_renew(vps_id):
    vps = database.one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if vps is None:
        abort(404)
    months = int(request.form.get("months") or 1)
    base = max(vps["expires_at"] or 0, time.time())
    database.execute("UPDATE vps SET expires_at = ? WHERE id = ?", (base + months * 30 * 86400, vps_id))
    database.notify(vps["user_id"], "VPS renewed", f"{vps['name']} extended by {months} month(s).", "success")
    database.log(current_user()["username"], "admin_vps_renew", f"{vps['name']} +{months}m", "warning")
    flash(f"“{vps['name']}” renewed by {months} month(s).", "success")
    return redirect(request.referrer or url_for("admin.expiring"))


@bp.route("/vps/<int:vps_id>/delete", methods=["POST"])
@admin_required
def vps_delete(vps_id):
    vps = database.one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if vps is None:
        abort(404)
    database.execute("DELETE FROM vps WHERE id = ?", (vps_id,))
    database.notify(vps["user_id"], "VPS deleted", f"{vps['name']} was deleted by an administrator.", "danger")
    database.log(current_user()["username"], "admin_vps_delete", vps["name"], "danger")
    flash(f"“{vps['name']}” deleted.", "success")
    return redirect(request.referrer or url_for("admin.vps"))


# ============================================================ nodes
@bp.route("/nodes")
@admin_required
def nodes():
    rows = database.q(
        """SELECT n.*, (SELECT COUNT(*) FROM vps WHERE node_id = n.id) AS vps_count,
                  (SELECT COALESCE(SUM(cpu_cores),0) FROM vps WHERE node_id = n.id) AS cpu_used,
                  (SELECT COALESCE(SUM(ram_mb),0) FROM vps WHERE node_id = n.id) AS ram_used
           FROM nodes n ORDER BY n.region, n.hostname""")
    return render_template("admin/nodes.html", nodes=rows)


@bp.route("/nodes/create", methods=["POST"])
@admin_required
def node_create():
    hostname = (request.form.get("hostname") or "").strip()
    ip = (request.form.get("ip") or "").strip()
    region = (request.form.get("region") or "ap-south-1").strip()
    if not hostname or not ip:
        flash("Hostname and IP are required.", "danger")
        return redirect(url_for("admin.nodes"))
    try:
        cores = max(1, min(256, int(request.form.get("cpu_cores") or 8)))
        ram = max(512, int(request.form.get("ram_mb") or 16384))
        disk = max(10, int(request.form.get("disk_gb") or 200))
        port = max(1, min(65535, int(request.form.get("port") or 8089)))
    except ValueError:
        flash("Numeric fields must be numbers.", "danger")
        return redirect(url_for("admin.nodes"))

    database.execute(
        """INSERT INTO nodes(hostname, ip, region, cpu_cores, ram_mb, disk_gb, status, port, created_at)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (hostname, ip, region, cores, ram, disk, "online", port, time.time()))
    database.log(current_user()["username"], "admin_node_create", f"{hostname} ({ip})", "warning")
    flash(f"Node “{hostname}” added.", "success")
    return redirect(url_for("admin.nodes"))


@bp.route("/nodes/<int:node_id>/edit", methods=["POST"])
@admin_required
def node_edit(node_id):
    node = database.one("SELECT * FROM nodes WHERE id = ?", (node_id,))
    if node is None:
        abort(404)
    try:
        cores = max(1, min(256, int(request.form.get("cpu_cores") or node["cpu_cores"])))
        ram = max(512, int(request.form.get("ram_mb") or node["ram_mb"]))
        disk = max(10, int(request.form.get("disk_gb") or node["disk_gb"]))
    except ValueError:
        flash("Numeric fields must be numbers.", "danger")
        return redirect(url_for("admin.nodes"))
    status = (request.form.get("status") or "online").strip()
    if status not in ("online", "offline", "maintenance"):
        status = "online"
    database.execute(
        "UPDATE nodes SET region = ?, cpu_cores = ?, ram_mb = ?, disk_gb = ?, status = ?, notes = ? WHERE id = ?",
        ((request.form.get("region") or node["region"]).strip(), cores, ram, disk, status,
         (request.form.get("notes") or "")[:500], node_id))
    database.log(current_user()["username"], "admin_node_edit", node["hostname"], "warning")
    flash(f"Node “{node['hostname']}” updated.", "success")
    return redirect(url_for("admin.nodes"))


@bp.route("/nodes/<int:node_id>/check", methods=["POST"])
@admin_required
def node_check(node_id):
    node = database.one("SELECT * FROM nodes WHERE id = ?", (node_id,))
    if node is None:
        abort(404)
    import socket
    ok = False
    started = time.time()
    try:
        with socket.create_connection((node["ip"], node["port"]), timeout=1.5):
            ok = True
    except OSError:
        ok = False
    latency = int((time.time() - started) * 1000)
    database.execute("UPDATE nodes SET status = ?, last_check = ? WHERE id = ?",
                     ("online" if ok else "offline", time.time(), node_id))
    database.log(current_user()["username"], "admin_node_check",
                 f"{node['hostname']} -> {'reachable' if ok else 'unreachable'}", "info")
    flash(f"{node['hostname']}: {'reachable' if ok else 'unreachable'} ({latency} ms).",
          "success" if ok else "danger")
    return redirect(url_for("admin.nodes"))


@bp.route("/nodes/<int:node_id>/delete", methods=["POST"])
@admin_required
def node_delete(node_id):
    node = database.one("SELECT * FROM nodes WHERE id = ?", (node_id,))
    if node is None:
        abort(404)
    if database.one("SELECT COUNT(*) AS c FROM vps WHERE node_id = ?", (node_id,))["c"]:
        flash("Move or delete the VPS on this node first.", "danger")
        return redirect(url_for("admin.nodes"))
    database.execute("DELETE FROM nodes WHERE id = ?", (node_id,))
    database.log(current_user()["username"], "admin_node_delete", node["hostname"], "danger")
    flash(f"Node “{node['hostname']}” deleted.", "success")
    return redirect(url_for("admin.nodes"))


# ============================================================ settings
@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        changed = []
        for key in ("site_name", "footer_text", "theme_mode", "registration_enabled",
                    "video_background_enabled", "video_background_url", "max_vps_per_user",
                    "currency", "support_email", "maintenance_message"):
            if key in request.form:
                value = request.form.get(key) or ""
                if key == "theme_mode" and value not in ("dark", "light", "auto"):
                    continue
                database.set_setting(key, value)
                changed.append(key)
        database.log(current_user()["username"], "admin_settings_update", ", ".join(changed), "warning")
        flash(f"Settings saved ({len(changed)} keys).", "success")
        return redirect(url_for("admin.settings"))
    return render_template("admin/settings.html", settings=database.all_settings())


# ============================================================ system info
@bp.route("/system-info")
@admin_required
def system_info():
    caps = database.q(
        """SELECT cpu_cores, ram_mb, disk_gb,
                  (SELECT COALESCE(SUM(cpu_cores),0) FROM vps WHERE node_id = n.id) AS cpu_used,
                  (SELECT COALESCE(SUM(ram_mb),0) FROM vps WHERE node_id = n.id) AS ram_used
           FROM nodes n""")
    total = {"cores": 0, "ram_mb": 0, "disk_gb": 0, "cpu_used": 0, "ram_used": 0}
    for row in caps:
        total["cores"] += row["cpu_cores"]
        total["ram_mb"] += row["ram_mb"]
        total["disk_gb"] += row["disk_gb"]
        total["cpu_used"] += row["cpu_used"]
        total["ram_used"] += row["ram_used"]
    return render_template("admin/system_info.html", sys=infra.system_info(), capacity=total,
                           db_size=os.path.getsize(database.DB_PATH) if os.path.exists(database.DB_PATH) else 0)


# ============================================================ logs
@bp.route("/logs")
@admin_required
def logs():
    level = (request.args.get("level") or "").strip()
    limit = min(500, max(20, int(request.args.get("limit") or 150)))
    if level in ("info", "warning", "danger"):
        rows = database.q("SELECT * FROM activity_log WHERE level = ? ORDER BY created_at DESC LIMIT ?",
                          (level, limit))
    else:
        rows = database.q("SELECT * FROM activity_log ORDER BY created_at DESC LIMIT ?", (limit,))
    return render_template("admin/logs.html", logs=rows, active_level=level, limit=limit)


@bp.route("/logs/clear", methods=["POST"])
@admin_required
def logs_clear():
    database.execute("DELETE FROM activity_log")
    database.log(current_user()["username"], "admin_logs_clear", "", "danger")
    flash("Activity log cleared.", "success")
    return redirect(url_for("admin.logs"))


# ============================================================ backups
@bp.route("/backups")
@admin_required
def backups():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    files = []
    for name in sorted(os.listdir(BACKUP_DIR), reverse=True):
        if not name.endswith(".db"):
            continue
        path = os.path.join(BACKUP_DIR, name)
        files.append({"name": name, "size": os.path.getsize(path), "mtime": os.path.getmtime(path)})
    return render_template("admin/backups.html", backups=files,
                           db_size=os.path.getsize(database.DB_PATH) if os.path.exists(database.DB_PATH) else 0)


@bp.route("/backups/create", methods=["POST"])
@admin_required
def backup_create():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    name = f"starcloud-{time.strftime('%Y%m%d-%H%M%S')}.db"
    dest = os.path.join(BACKUP_DIR, name)
    # sqlite3's online backup API gives a consistent snapshot of a live WAL database.
    src = database.connect()
    try:
        target = database.sqlite3.connect(dest)
        try:
            src.backup(target)
        finally:
            target.close()
    finally:
        src.close()
    database.log(current_user()["username"], "admin_backup_create", name, "warning")
    flash(f"Backup “{name}” created.", "success")
    return redirect(url_for("admin.backups"))


@bp.route("/backups/download/<name>")
@admin_required
def backup_download(name):
    if "/" in name or ".." in name or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if not os.path.exists(path):
        abort(404)
    return send_file(path, as_attachment=True, download_name=name)


@bp.route("/backups/<name>/delete", methods=["POST"])
@admin_required
def backup_delete(name):
    if "/" in name or ".." in name or not name.endswith(".db"):
        abort(400)
    path = os.path.join(BACKUP_DIR, name)
    if os.path.exists(path):
        os.remove(path)
    database.log(current_user()["username"], "admin_backup_delete", name, "danger")
    flash(f"Backup “{name}” deleted.", "success")
    return redirect(url_for("admin.backups"))


# ============================================================ maintenance
@bp.route("/maintenance", methods=["GET", "POST"])
@admin_required
def maintenance():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "enable":
            database.set_setting("maintenance_mode", "1")
            database.set_setting("maintenance_message",
                                 request.form.get("message") or database.get_setting("maintenance_message"))
            flash("Maintenance mode enabled — non-admin users see the maintenance page.", "warning")
        elif action == "disable":
            database.set_setting("maintenance_mode", "0")
            flash("Maintenance mode disabled.", "success")
        database.log(current_user()["username"], f"admin_maintenance_{action}", "", "danger")
        return redirect(url_for("admin.maintenance"))
    return render_template("admin/maintenance.html",
                           enabled=database.get_setting("maintenance_mode") == "1",
                           message=database.get_setting("maintenance_message"))
