from functools import wraps

import sqlite3
from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from db import cursor, friendly

bp = Blueprint("auth", __name__)

ADMIN_SQL = """SELECT u.UserID, u.FullName, u.PasswordHash
               FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
               WHERE {} AND u.IsActive = 1 AND r.RoleName = 'Administrator'"""


def find_admin(email):
    with cursor() as c:
        return c.execute(ADMIN_SQL.format("u.Email = ?"), email).fetchone()


def is_admin(user_id):
    with cursor() as c:
        return c.execute(ADMIN_SQL.format("u.UserID = ?"), user_id).fetchone() is not None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session or not is_admin(session["user_id"]):
            session.clear()
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            user = find_admin(request.form.get("email", "").strip().lower())
        except sqlite3.Error as e:
            flash(friendly(e), "error")
            return render_template("login.html")
        if user and check_password_hash(user.PasswordHash, request.form.get("password", "")):
            session.clear()
            session["user_id"] = user.UserID
            session["name"] = user.FullName
            return redirect(url_for("home"))
        flash("Wrong email or password.", "error")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
