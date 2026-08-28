"""
views_public.py — marketing pages + authentication.

Public pages render with `public_base.html`, which uses the same
starcloud-theme.css as the panel shell (docs/THEME_SPEC.md).
"""
from __future__ import annotations

import time

from flask import (Blueprint, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db as database
import infra

bp = Blueprint("public", __name__)


# ============================================================ marketing
@bp.route("/")
def index():
    counts = {
        "vps": database.one("SELECT COUNT(*) AS c FROM vps")["c"],
        "nodes": database.one("SELECT COUNT(*) AS c FROM nodes WHERE status = 'online'")["c"],
        "users": database.one("SELECT COUNT(*) AS c FROM users")["c"],
    }
    return render_template("public/index.html", counts=counts)


@bp.route("/features")
def features():
    return render_template("public/features.html")


@bp.route("/pricing")
def pricing():
    return render_template("public/pricing.html")


@bp.route("/network")
def network():
    nodes = database.q("SELECT * FROM nodes ORDER BY region, hostname")
    regions: dict[str, dict] = {}
    for node in nodes:
        bucket = regions.setdefault(node["region"], {"region": node["region"], "nodes": [], "cores": 0, "ram_mb": 0})
        bucket["nodes"].append(node)
        bucket["cores"] += node["cpu_cores"]
        bucket["ram_mb"] += node["ram_mb"]
    return render_template("public/network.html", regions=list(regions.values()))


@bp.route("/status")
def status():
    nodes = database.q("SELECT * FROM nodes ORDER BY hostname")
    online = sum(1 for n in nodes if n["status"] == "online")
    return render_template("public/status.html", nodes=nodes, online=online,
                           total=len(nodes))


@bp.route("/docs")
def docs():
    return render_template("public/docs.html")


@bp.route("/terms")
def terms():
    return render_template("public/terms.html")


@bp.route("/health")
def health():
    vps = database.one("SELECT COUNT(*) AS c FROM vps")["c"]
    nodes = database.one("SELECT COUNT(*) AS c FROM nodes")["c"]
    return {"status": "ok", "vps": vps, "nodes": nodes, "time": int(time.time())}


@bp.route("/maintenance")
def maintenance():
    return render_template("errors/maintenance.html"), 503


# ============================================================ auth
@bp.route("/register", methods=["GET", "POST"])
def register():
    if not database.get_setting("registration_enabled", "1") == "1":
        flash("Registration is currently disabled.", "warning")
        return redirect(url_for("public.login"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""

        errors = []
        if len(username) < 3:
            errors.append("Username must be at least 3 characters.")
        if not all(ch.isalnum() or ch in "_-." for ch in username):
            errors.append("Username may only contain letters, numbers, _ - and .")
        if "@" not in email or "." not in email:
            errors.append("Enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if database.one("SELECT id FROM users WHERE lower(username) = lower(?)", (username,)):
            errors.append("That username is already taken.")
        if database.one("SELECT id FROM users WHERE lower(email) = ?", (email,)):
            errors.append("That email is already registered.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("public/register.html", form=request.form), 400

        uid = database.execute(
            """INSERT INTO users(username, email, password_hash, api_key, created_at)
               VALUES(?,?,?,?,?)""",
            (username, email, generate_password_hash(password), infra.api_token(), time.time()),
        )
        database.notify(uid, "Welcome to StarCloud",
                        "Your account is ready. Deploy your first VPS in under 30 seconds.", "success")
        database.log(username, "register", email, "info")
        session["user_id"] = uid
        flash("Account created — welcome to StarCloud.", "success")
        return redirect(url_for("app.dashboard"))

    return render_template("public/register.html", form={})


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ident = (request.form.get("ident") or "").strip()
        password = request.form.get("password") or ""
        user = database.one(
            "SELECT * FROM users WHERE lower(username) = lower(?) OR lower(email) = lower(?)",
            (ident, ident))

        if user is None or not check_password_hash(user["password_hash"], password):
            database.log(ident or "?", "login_failed", "bad credentials", "warning")
            flash("Invalid username/email or password.", "danger")
            return render_template("public/login.html"), 401

        if not user["is_active"]:
            flash("This account has been deactivated.", "danger")
            return render_template("public/login.html"), 403

        if user["is_suspended"]:
            flash("This account is suspended. Contact support.", "danger")
            return render_template("public/login.html"), 403

        if user["totp_enabled"] and user["totp_secret"]:
            session["pending_2fa_user"] = user["id"]
            database.log(user["username"], "login_2fa", "2FA challenge issued", "info")
            return redirect(url_for("public.two_factor"))

        session["user_id"] = user["id"]
        database.log(user["username"], "login", "", "info")
        flash(f"Welcome back, {user['username']}.", "success")
        return redirect(request.args.get("next") or url_for("app.dashboard"))

    return render_template("public/login.html")


@bp.route("/2fa", methods=["GET", "POST"])
def two_factor():
    uid = session.get("pending_2fa_user")
    if not uid:
        return redirect(url_for("public.login"))
    user = database.one("SELECT * FROM users WHERE id = ?", (uid,))
    if user is None:
        session.pop("pending_2fa_user", None)
        return redirect(url_for("public.login"))

    if request.method == "POST":
        code = request.form.get("code") or ""
        if infra.totp_verify(user["totp_secret"], code):
            session.pop("pending_2fa_user", None)
            session["user_id"] = user["id"]
            database.log(user["username"], "login_2fa_ok", "", "info")
            flash("Two-factor verified.", "success")
            return redirect(url_for("app.dashboard"))
        database.log(user["username"], "login_2fa_failed", "", "warning")
        flash("That code is not valid. Check your authenticator app.", "danger")
        return render_template("public/2fa.html"), 401

    return render_template("public/2fa.html")


@bp.route("/logout")
def logout():
    user = database.one("SELECT * FROM users WHERE id = ?", (session.get("user_id") or 0,))
    if user:
        database.log(user["username"], "logout", "", "info")
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("public.index"))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        user = database.one("SELECT * FROM users WHERE lower(email) = ?", (email,))
        if user:
            import secrets
            token = secrets.token_urlsafe(24)
            database.execute("UPDATE users SET reset_token = ?, reset_expires = ? WHERE id = ?",
                             (token, time.time() + 3600, user["id"]))
            database.notify(user["id"], "Password reset requested",
                            f"Use token {token} within 1 hour.", "warning")
            database.log(user["username"], "password_reset_requested", "", "warning")
            # No SMTP in this sandbox — surface the link so the flow is testable.
            return render_template("public/forgot_password.html", reset_token=token,
                                   reset_url=url_for("public.reset_password", token=token,
                                                     _external=True), emailed=True)
        flash("If that email exists, a reset link has been sent.", "info")
        return render_template("public/forgot_password.html", emailed=False)

    return render_template("public/forgot_password.html", emailed=False)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    user = database.one("SELECT * FROM users WHERE reset_token = ?", (token,))
    if user is None or not user["reset_expires"] or user["reset_expires"] < time.time():
        flash("That reset link is invalid or has expired.", "danger")
        return redirect(url_for("public.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""
        if len(password) < 8:
            flash("Password must be at least 8 characters.", "danger")
            return render_template("public/reset_password.html", token=token), 400
        if password != confirm:
            flash("Passwords do not match.", "danger")
            return render_template("public/reset_password.html", token=token), 400

        database.execute(
            "UPDATE users SET password_hash = ?, reset_token = NULL, reset_expires = NULL WHERE id = ?",
            (generate_password_hash(password), user["id"]))
        database.notify(user["id"], "Password changed", "Your account password was updated.", "success")
        database.log(user["username"], "password_reset", "", "warning")
        flash("Password updated — you can sign in now.", "success")
        return redirect(url_for("public.login"))

    return render_template("public/reset_password.html", token=token)
