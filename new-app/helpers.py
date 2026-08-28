"""
helpers.py — request-scoped identity + auth decorators.

Kept separate from app.py so the view blueprints can import it without a
circular import (views_app -> app -> views_app).
"""
from __future__ import annotations

import json
from functools import wraps

from flask import abort, g, redirect, request, session

import db as database


def current_user():
    """The signed-in user row (sqlite3.Row) or None. Memoised per request."""
    if "user" in g:
        return g.user
    uid = session.get("user_id")
    g.user = database.one("SELECT * FROM users WHERE id = ?", (uid,)) if uid else None
    return g.user


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(request.url_root.rstrip("/") + "/login?next=" + request.path)
        if not user["is_active"]:
            session.clear()
            return redirect("/login")
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if user is None:
            return redirect(request.url_root.rstrip("/") + "/login?next=" + request.path)
        if not user["is_admin"]:
            abort(403)
        return view(*args, **kwargs)

    return wrapper


def user_owns_vps(vps_id: int):
    """Return the VPS row or raise 403/404. Admins may reach any VPS."""
    user = current_user()
    row = database.one("SELECT * FROM vps WHERE id = ?", (vps_id,))
    if row is None:
        abort(404)
    if row["user_id"] != user["id"] and not user["is_admin"]:
        abort(403)
    return row


def theme_custom_of(user) -> dict:
    """Same shape as the source panel's current_user.theme_custom (preferences JSON)."""
    if user is None or not user["theme_custom"]:
        return {}
    try:
        data = json.loads(user["theme_custom"])
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}
