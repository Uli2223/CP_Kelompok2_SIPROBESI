import secrets
from functools import wraps

from flask import session, redirect, url_for, flash, request, abort


def login_required(*roles):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if "role" not in session:
                return redirect(url_for("auth.login"))
            if roles and session["role"] not in roles:
                flash("Anda tidak memiliki hak akses ke halaman tersebut.", "danger")
                return redirect(url_for("auth.home"))
            return f(*args, **kwargs)
        return wrapper
    return decorator


def csrf_token():
    """Token pengaman formulir (mencegah form dikirim dari situs lain)."""
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return session["_csrf"]


def periksa_csrf():
    if request.method == "POST":
        dikirim = request.form.get("csrf_token", "")
        if not dikirim or not secrets.compare_digest(dikirim, session.get("_csrf", "")):
            abort(400)


def batasi_peran(bp, peran):
    """Semua halaman pada blueprint hanya boleh dibuka oleh satu peran."""
    @bp.before_request
    def _batasi():
        if "role" not in session:
            return redirect(url_for("auth.login"))
        if session["role"] != peran:
            flash("Anda tidak memiliki hak akses ke halaman tersebut.", "danger")
            return redirect(url_for("auth.home"))
