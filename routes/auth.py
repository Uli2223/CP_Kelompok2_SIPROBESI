import bcrypt
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from db import query

bp = Blueprint("auth", __name__)

HOME = {
    "admin": "admin.dashboard",
    "kasir": "kasir.dashboard",
    "pemilik": "pemilik.dashboard",
}


@bp.route("/")
def home():
    if session.get("role") in HOME:
        return redirect(url_for(HOME[session["role"]]))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = query("SELECT * FROM users WHERE username=%s", (username,), one=True)
        if (user and user["role"] in HOME
                and bcrypt.checkpw(password.encode(), user["password"].encode())):
            session.clear()
            session["user_id"] = user["id"]
            session["nama"] = user["nama"]
            session["role"] = user["role"]
            session["baru_login"] = user["role"]
            return redirect(url_for(HOME[user["role"]]))
        flash("Username atau password salah", "danger")
    return render_template("login.html")


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
