"""
views_app.py — the logged-in user area: dashboard, VPS lifecycle, snapshots,
port forwarding, billing, notifications, profile + theme customisation.

Mirrors the route surface of StarCloud-HVM-PANEL's user area (/dashboard, /vps,
/vps/<id>/snapshots, /ports, /notifications, /profile, /profile/preferences …).
"""
from __future__ import annotations

import json
import time

from flask import (Blueprint, abort, flash, jsonify, redirect, render_template,
                   request, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as database
import infra
from helpers import login_required, user_owns_vps, current_user

bp = Blueprint("app", __name__)


# ============================================================ dashboard
@bp.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    vps_rows = database.q("SELECT * FROM vps WHERE user_id = ? ORDER BY created_at DESC", (user["id"],))
    nodes = database.one("SELECT COUNT(*) AS c FROM nodes WHERE status = 'online'")["c"]
    running = sum(1 for v in vps_rows if v["status"] == "running")
    snapshots = database.one(
        "SELECT COUNT(*) AS c FROM snapshots s JOIN vps v ON v.id = s.vps_id WHERE v.user_id = ?",
        (user["id"],))["c"]
    ports = database.one(
        "SELECT COUNT(*) AS c FROM ports p JOIN vps v ON v.id = p.vps_id WHERE v.user_id = ?",
        (user["id"],))["c"]
    invoices = database.q(
        """SELECT i.* FROM invoices i WHERE i.user_id = ? ORDER BY i.created_at DESC LIMIT 6""",
        (user["id"],))
    spend = database.one(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM invoices WHERE user_id = ? AND status = 'paid'",
        (user["id"],))["total"]

    soonest = None
    for v in vps_rows:
        badge = infra.expiry_badge(v["expires_at"])
        if badge["cls"] in ("badge-expired", "badge-expiring-soon", "badge-warning"):
            if soonest is None or (v["expires_at"] or 0) < (soonest["expires_at"] or 0):
                soonest = v

    return render_template("app/dashboard.html", vps_list=vps_rows, nodes_online=nodes,
                           running=running, snapshot_count=snapshots, port_count=ports,
                           invoices=invoices, total_spend=spend, soonest=soonest,
                           quota=infra.quota_for(user["id"]))


@bp.route("/api/dashboard/stats")
@login_required
def api_dashboard_stats():
    user = current_user()
    rows = database.q("SELECT * FROM vps WHERE user_id = ?", (user["id"],))
    cpu = ram = 0.0
    for row in rows:
        m = infra.metrics_from_row(row)
        cpu += float(m.get("cpu") or 0)
        ram += float(m.get("ram_used_mb") or 0)
    return jsonify({
        "vps_total": len(rows),
        "vps_running": sum(1 for r in rows if r["status"] == "running"),
        "cpu_avg": round(cpu / len(rows), 1) if rows else 0.0,
        "ram_used_mb": int(ram),
        "time": int(time.time()),
    })


# ============================================================ VPS list
@bp.route("/vps")
@login_required
def vps_list():
    user = current_user()
    status = (request.args.get("status") or "").strip()
    sql = "SELECT * FROM vps WHERE user_id = ?"
    params: list = [user["id"]]
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_at DESC"
    rows = database.q(sql, tuple(params))
    return render_template("app/vps_list.html", vps_list=rows, active_status=status,
                           quota=infra.quota_for(user["id"]))


@bp.route("/vps/create", methods=["GET", "POST"])
@login_required
def vps_create():
    user = current_user()
    quota = infra.quota_for(user["id"])
    nodes = database.q("SELECT * FROM nodes WHERE status = 'online' ORDER BY hostname")

    if request.method == "POST":
        if quota["remaining"] <= 0:
            flash(f"You have reached your limit of {quota['max']} VPS.", "danger")
            return render_template("app/vps_create.html", form=request.form, nodes=nodes,
                                   quota=quota), 400

        plan_slug = request.form.get("plan") or "developer"
        plan = next((p for p in database.PLANS if p["slug"] == plan_slug), None)
        os_slug = request.form.get("os") or "ubuntu-24.04"
        os_ok = any(o["slug"] == os_slug for o in database.OS_IMAGES)
        name = (request.form.get("name") or "").strip() or "my-vps"
        node_id = request.form.get("node_id")
        months = int(request.form.get("months") or 1)

        if plan is None or not os_ok or months not in (1, 3, 6, 12):
            flash("Please choose a valid plan, OS image and billing period.", "danger")
            return render_template("app/vps_create.html", form=request.form, nodes=nodes,
                                   quota=quota), 400

        if len(name) > 40 or not all(ch.isalnum() or ch in "-_." for ch in name):
            flash("VPS name may only contain letters, numbers, - _ and . (max 40 chars).", "danger")
            return render_template("app/vps_create.html", form=request.form, nodes=nodes,
                                   quota=quota), 400

        vps_id = infra.create_vps(user["id"], plan, name, os_slug,
                                  int(node_id) if node_id else None, months)
        database.execute(
            "INSERT INTO invoices(user_id, vps_id, amount, plan, status, period, created_at) VALUES(?,?,?,?,?,?,?)",
            (user["id"], vps_id, plan["price"] * months, plan["name"], "paid",
             f"{months} month{'s' if months > 1 else ''}", time.time()))
        database.notify(user["id"], "VPS is provisioning",
                        f"{name} ({os_slug}) is being installed.", "info")
        database.log(user["username"], "vps_create", f"{name} / {plan['name']} / {os_slug}", "info")
        flash("VPS created — provisioning takes about 30 seconds.", "success")
        return redirect(url_for("app.vps_detail", vps_id=vps_id))

    return render_template("app/vps_create.html", form={}, nodes=nodes, quota=quota)


# ============================================================ VPS detail
@bp.route("/vps/<int:vps_id>")
@login_required
def vps_detail(vps_id):
    vps = user_owns_vps(vps_id)
    metrics = infra.metrics_from_row(vps)
    snaps = database.q("SELECT * FROM snapshots WHERE vps_id = ? ORDER BY created_at DESC", (vps_id,))
    fwd = database.q("SELECT * FROM ports WHERE vps_id = ? ORDER BY host_port", (vps_id,))
    node = database.one("SELECT * FROM nodes WHERE id = ?", (vps["node_id"],)) if vps["node_id"] else None
    return render_template("app/vps_detail.html", vps=vps, metrics=metrics, snapshots=snaps,
                           forwards=fwd, node=node, badge=infra.expiry_badge(vps["expires_at"]),
                           tab=request.args.get("tab", "overview"))


@bp.route("/vps/<int:vps_id>/control/<action>", methods=["POST"])
@login_required
def vps_control(vps_id, action):
    vps = user_owns_vps(vps_id)
    ok, message = infra.control_vps(vps_id, action)
    database.log(current_user()["username"], f"vps_{action}", vps["name"],
                 "info" if ok else "warning")
    flash(message, "success" if ok else "danger")
    return redirect(request.referrer or url_for("app.vps_detail", vps_id=vps_id))


@bp.route("/vps/<int:vps_id>/reinstall", methods=["POST"])
@login_required
def vps_reinstall(vps_id):
    vps = user_owns_vps(vps_id)
    database.execute("UPDATE vps SET status = 'reinstalling', install_pct = 0 WHERE id = ?", (vps_id,))
    database.notify(current_user()["id"], "Reinstall started", f"{vps['name']} is being reinstalled.", "warning")
    database.log(current_user()["username"], "vps_reinstall", vps["name"], "warning")
    flash("Reinstall started — a new root password will be generated.", "info")
    return redirect(url_for("app.vps_detail", vps_id=vps_id))


@bp.route("/vps/<int:vps_id>/rename", methods=["POST"])
@login_required
def vps_rename(vps_id):
    vps = user_owns_vps(vps_id)
    name = (request.form.get("name") or "").strip()
    if not name or len(name) > 40 or not all(ch.isalnum() or ch in "-_." for ch in name):
        flash("Name may only contain letters, numbers, - _ and . (max 40 chars).", "danger")
        return redirect(url_for("app.vps_detail", vps_id=vps_id, tab="settings"))
    database.execute("UPDATE vps SET name = ? WHERE id = ?", (name, vps_id))
    database.log(current_user()["username"], "vps_rename", f"{vps['name']} -> {name}", "info")
    flash("VPS renamed.", "success")
    return redirect(url_for("app.vps_detail", vps_id=vps_id, tab="settings"))


@bp.route("/vps/<int:vps_id>/notes", methods=["POST"])
@login_required
def vps_notes(vps_id):
    user_owns_vps(vps_id)
    notes = (request.form.get("notes") or "")[:2000]
    database.execute("UPDATE vps SET notes = ? WHERE id = ?", (notes, vps_id))
    flash("Notes saved.", "success")
    return redirect(url_for("app.vps_detail", vps_id=vps_id, tab="settings"))


@bp.route("/vps/<int:vps_id>/password", methods=["POST"])
@login_required
def vps_password(vps_id):
    vps = user_owns_vps(vps_id)
    new_pw = infra.random_password()
    database.execute("UPDATE vps SET root_password = ? WHERE id = ?", (new_pw, vps_id))
    database.log(current_user()["username"], "vps_password_rotate", vps["name"], "warning")
    flash("Root password rotated. Copy it now — it is shown once on the Overview tab.", "success")
    return redirect(url_for("app.vps_detail", vps_id=vps_id))


@bp.route("/vps/<int:vps_id>/delete", methods=["POST"])
@login_required
def vps_delete(vps_id):
    vps = user_owns_vps(vps_id)
    if (request.form.get("confirm_name") or "") != vps["name"]:
        flash("Type the exact VPS name to confirm deletion.", "danger")
        return redirect(url_for("app.vps_detail", vps_id=vps_id, tab="settings"))
    database.execute("DELETE FROM vps WHERE id = ?", (vps_id,))
    database.notify(current_user()["id"], "VPS deleted", f"{vps['name']} and all its data are gone.", "danger")
    database.log(current_user()["username"], "vps_delete", vps["name"], "danger")
    flash("VPS deleted.", "success")
    return redirect(url_for("app.vps_list"))


@bp.route("/api/vps/<int:vps_id>/metrics")
@login_required
def vps_metrics(vps_id):
    vps = user_owns_vps(vps_id)
    return jsonify(infra.metrics_from_row(vps) | {"id": vps_id, "name": vps["name"],
                                                  "time": int(time.time())})


# ============================================================ snapshots
@bp.route("/vps/<int:vps_id>/snapshots/create", methods=["POST"])
@login_required
def snapshot_create(vps_id):
    vps = user_owns_vps(vps_id)
    name = (request.form.get("name") or f"{vps['name']}-{time.strftime('%Y%m%d-%H%M')}").strip()[:60]
    metrics = infra.metrics_from_row(vps)
    size = round(float(metrics.get("disk_used_gb") or 1) * 1024 * 0.42, 1)
    sid = database.execute(
        "INSERT INTO snapshots(vps_id, name, size_mb, scheduled, created_at) VALUES(?,?,?,?,?)",
        (vps_id, name, size, 0, time.time()))
    database.notify(current_user()["id"], "Snapshot created", f"{name} ({size} MB) for {vps['name']}.", "success")
    database.log(current_user()["username"], "snapshot_create", f"{vps['name']}/{name}", "info")
    flash(f"Snapshot “{name}” created.", "success")
    return redirect(url_for("app.vps_detail", vps_id=vps_id, tab="snapshots"))


@bp.route("/snapshots/<int:snapshot_id>/delete", methods=["POST"])
@login_required
def snapshot_delete(snapshot_id):
    snap = database.one("SELECT * FROM snapshots WHERE id = ?", (snapshot_id,))
    if snap is None:
        abort(404)
    user_owns_vps(snap["vps_id"])
    database.execute("DELETE FROM snapshots WHERE id = ?", (snapshot_id,))
    database.log(current_user()["username"], "snapshot_delete", snap["name"], "warning")
    flash("Snapshot deleted.", "success")
    return redirect(request.referrer or url_for("app.snapshots"))


@bp.route("/snapshots/<int:snapshot_id>/restore", methods=["POST"])
@login_required
def snapshot_restore(snapshot_id):
    snap = database.one("SELECT * FROM snapshots WHERE id = ?", (snapshot_id,))
    if snap is None:
        abort(404)
    vps = user_owns_vps(snap["vps_id"])
    database.execute("UPDATE vps SET status = 'reinstalling', install_pct = 0 WHERE id = ?", (vps["id"],))
    database.notify(current_user()["id"], "Restore started",
                    f"Restoring {vps['name']} from {snap['name']}.", "warning")
    database.log(current_user()["username"], "snapshot_restore", f"{vps['name']}/{snap['name']}", "warning")
    flash("Restore started.", "info")
    return redirect(url_for("app.vps_detail", vps_id=vps["id"]))


@bp.route("/snapshots")
@login_required
def snapshots():
    user = current_user()
    rows = database.q(
        """SELECT s.*, v.name AS vps_name FROM snapshots s
           JOIN vps v ON v.id = s.vps_id WHERE v.user_id = ? ORDER BY s.created_at DESC""",
        (user["id"],))
    return render_template("app/snapshots.html", snapshots=rows)


# ============================================================ ports
@bp.route("/ports")
@login_required
def ports():
    user = current_user()
    rows = database.q(
        """SELECT p.*, v.name AS vps_name FROM ports p
           JOIN vps v ON v.id = p.vps_id WHERE v.user_id = ? ORDER BY v.name, p.host_port""",
        (user["id"],))
    vps_rows = database.q("SELECT id, name FROM vps WHERE user_id = ? ORDER BY name", (user["id"],))
    return render_template("app/ports.html", forwards=rows, vps_list=vps_rows)


@bp.route("/ports/add", methods=["POST"])
@login_required
def port_add():
    user = current_user()
    vps = user_owns_vps(int(request.form.get("vps_id") or 0))
    try:
        target_port = int(request.form.get("target_port") or 0)
    except ValueError:
        target_port = 0
    protocol = (request.form.get("protocol") or "tcp").lower()
    label = (request.form.get("label") or "").strip()[:40]

    if not 1 <= target_port <= 65535:
        flash("Target port must be between 1 and 65535.", "danger")
        return redirect(url_for("app.ports"))
    if protocol not in ("tcp", "udp"):
        flash("Protocol must be tcp or udp.", "danger")
        return redirect(url_for("app.ports"))

    host_port = infra._next_host_port()
    database.execute(
        "INSERT INTO ports(vps_id, host_port, target_port, protocol, label, created_at) VALUES(?,?,?,?,?,?)",
        (vps["id"], host_port, target_port, protocol, label, time.time()))
    database.log(user["username"], "port_add", f"{vps['name']} {host_port}->{target_port}/{protocol}", "info")
    flash(f"Forwarding {host_port} → {target_port}/{protocol}.", "success")
    return redirect(url_for("app.ports"))


@bp.route("/ports/<int:forward_id>/delete", methods=["POST"])
@login_required
def port_delete(forward_id):
    fwd = database.one("SELECT * FROM ports WHERE id = ?", (forward_id,))
    if fwd is None:
        abort(404)
    user_owns_vps(fwd["vps_id"])
    database.execute("DELETE FROM ports WHERE id = ?", (forward_id,))
    database.log(current_user()["username"], "port_delete", str(fwd["host_port"]), "warning")
    flash("Port forward removed.", "success")
    return redirect(url_for("app.ports"))


# ============================================================ billing
@bp.route("/billing")
@login_required
def billing():
    user = current_user()
    rows = database.q(
        """SELECT i.*, v.name AS vps_name FROM invoices i
           LEFT JOIN vps v ON v.id = i.vps_id
           WHERE i.user_id = ? ORDER BY i.created_at DESC""", (user["id"],))
    total = database.one(
        "SELECT COALESCE(SUM(amount),0) AS t FROM invoices WHERE user_id = ? AND status='paid'",
        (user["id"],))["t"]
    return render_template("app/billing.html", invoices=rows, total=total)


# ============================================================ notifications
@bp.route("/notifications")
@login_required
def notifications():
    user = current_user()
    rows = database.q("SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 200",
                      (user["id"],))
    return render_template("app/notifications.html", notifications=rows)


@bp.route("/notifications/mark-all-read", methods=["POST"])
@login_required
def notifications_mark_all():
    database.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (current_user()["id"],))
    flash("All notifications marked as read.", "success")
    return redirect(url_for("app.notifications"))


@bp.route("/notifications/<int:nid>/read", methods=["POST"])
@login_required
def notifications_read(nid):
    database.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
                     (nid, current_user()["id"]))
    return redirect(url_for("app.notifications"))


@bp.route("/notifications/<int:nid>/delete", methods=["POST"])
@login_required
def notifications_delete(nid):
    database.execute("DELETE FROM notifications WHERE id = ? AND user_id = ?",
                     (nid, current_user()["id"]))
    flash("Notification deleted.", "success")
    return redirect(url_for("app.notifications"))


@bp.route("/notifications/clear-all", methods=["POST"])
@login_required
def notifications_clear():
    database.execute("DELETE FROM notifications WHERE user_id = ?", (current_user()["id"],))
    flash("Notifications cleared.", "success")
    return redirect(url_for("app.notifications"))


@bp.route("/api/notifications/unread")
@login_required
def api_notifications_unread():
    rows = database.q(
        """SELECT id, title, message, kind, created_at FROM notifications
           WHERE user_id = ? AND is_read = 0 ORDER BY created_at DESC LIMIT 8""",
        (current_user()["id"],))
    return jsonify([dict(r) for r in rows])


# ============================================================ profile
@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()

    if request.method == "POST":
        section = request.form.get("section")

        if section == "account":
            username = (request.form.get("username") or "").strip()
            email = (request.form.get("email") or "").strip().lower()
            if len(username) < 3 or not all(ch.isalnum() or ch in "_-." for ch in username):
                flash("Username must be 3+ characters (letters, numbers, _ - .).", "danger")
            elif database.one("SELECT id FROM users WHERE lower(username)=lower(?) AND id != ?",
                              (username, user["id"])):
                flash("That username is already taken.", "danger")
            elif "@" not in email:
                flash("Enter a valid email address.", "danger")
            else:
                database.execute("UPDATE users SET username = ?, email = ? WHERE id = ?",
                                 (username, email, user["id"]))
                database.log(username, "profile_update", "account details", "info")
                flash("Account details updated.", "success")
            return redirect(url_for("app.profile"))

        if section == "password":
            current_pw = request.form.get("current_password") or ""
            new_pw = request.form.get("new_password") or ""
            if not check_password_hash(user["password_hash"], current_pw):
                flash("Current password is incorrect.", "danger")
            elif len(new_pw) < 8:
                flash("New password must be at least 8 characters.", "danger")
            else:
                database.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                                 (generate_password_hash(new_pw), user["id"]))
                database.notify(user["id"], "Password changed", "Your account password was updated.", "success")
                database.log(user["username"], "password_change", "", "warning")
                flash("Password changed.", "success")
            return redirect(url_for("app.profile", tab="security"))

        if section == "theme":
            theme = request.form.get("theme")
            if theme not in ("dark", "light", "auto"):
                theme = "dark"
            custom = {
                "accent_primary": (request.form.get("accent_primary") or "").strip(),
                "accent_success": (request.form.get("accent_success") or "").strip(),
                "accent_warning": (request.form.get("accent_warning") or "").strip(),
                "accent_danger": (request.form.get("accent_danger") or "").strip(),
                "gradient_start": (request.form.get("gradient_start") or "").strip(),
                "gradient_end": (request.form.get("gradient_end") or "").strip(),
                "bg_primary": (request.form.get("bg_primary") or "").strip(),
                "card_bg": (request.form.get("card_bg") or "").strip(),
                "border_radius": request.form.get("border_radius"),
                "font_scale": request.form.get("font_scale"),
            }
            if custom["border_radius"] in ("", None):
                custom["border_radius"] = None
            else:
                try:
                    custom["border_radius"] = max(0, min(28, int(custom["border_radius"])))
                except ValueError:
                    custom["border_radius"] = None
            if custom["font_scale"] in ("", None):
                custom["font_scale"] = None
            else:
                try:
                    custom["font_scale"] = max(80, min(130, int(custom["font_scale"])))
                except ValueError:
                    custom["font_scale"] = None

            if request.form.get("reset_theme") == "1":
                custom = {}
            custom = {k: v for k, v in custom.items() if v not in (None, "")}

            database.execute("UPDATE users SET theme = ?, theme_custom = ? WHERE id = ?",
                             (theme, json.dumps(custom) if custom else None, user["id"]))
            database.log(user["username"], "theme_update", theme, "info")
            flash("Theme preferences saved." + (" (reset to panel defaults)" if not custom else ""), "success")
            return redirect(url_for("app.profile", tab="theme"))

        if section == "totp_enable":
            code = request.form.get("code") or ""
            secret = user["totp_secret"]
            if not secret:
                secret = infra.totp_secret()
                database.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, user["id"]))
                flash("Generate a code first.", "warning")
                return redirect(url_for("app.profile", tab="security"))
            if not infra.totp_verify(secret, code):
                flash("That code did not match. Try again.", "danger")
                return redirect(url_for("app.profile", tab="security"))
            database.execute("UPDATE users SET totp_enabled = 1 WHERE id = ?", (user["id"],))
            database.notify(user["id"], "2FA enabled", "Two-factor authentication is now required at login.", "success")
            database.log(user["username"], "2fa_enable", "", "warning")
            flash("Two-factor authentication enabled.", "success")
            return redirect(url_for("app.profile", tab="security"))

        if section == "totp_disable":
            database.execute("UPDATE users SET totp_enabled = 0, totp_secret = NULL WHERE id = ?",
                             (user["id"],))
            database.log(user["username"], "2fa_disable", "", "warning")
            flash("Two-factor authentication disabled.", "warning")
            return redirect(url_for("app.profile", tab="security"))

        if section == "api_key":
            key = infra.api_token()
            database.execute("UPDATE users SET api_key = ? WHERE id = ?", (key, user["id"]))
            database.log(user["username"], "api_key_rotate", "", "warning")
            flash("New API key generated. Copy it now.", "success")
            return redirect(url_for("app.profile", tab="api"))

        flash("Unknown form section.", "danger")
        return redirect(url_for("app.profile"))

    user = current_user()
    secret = user["totp_secret"] or infra.totp_secret()
    if not user["totp_secret"]:
        database.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, user["id"]))
    otpauth = infra.otpauth_uri(secret, user["email"])
    totp_preview = infra.totp_now(secret)
    return render_template("app/profile.html", totp_secret=secret, otpauth=otpauth,
                           totp_preview=totp_preview, tab=request.args.get("tab", "account"))
