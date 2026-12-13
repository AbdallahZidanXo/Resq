import os
import re
import secrets
from datetime import timezone

import sqlite3
from dotenv import load_dotenv
from flask import Flask, abort, render_template, request, session

from allocations import bp as allocations_bp
from auth import bp as auth_bp, login_required
from dashboard import get_dashboard
from db import BusinessError, friendly
from deliveries import bp as deliveries_bp
from donations import bp as donations_bp
from food_requests import bp as food_requests_bp
from history import bp as history_bp
from organizations import bp as organizations_bp
from reports import bp as reports_bp
from volunteers import bp as volunteers_bp

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY is missing in .env")

for blueprint in (auth_bp, donations_bp, organizations_bp, food_requests_bp,
                  allocations_bp, deliveries_bp, volunteers_bp, history_bp, reports_bp):
    app.register_blueprint(blueprint)


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def check_csrf():
    if request.method == "POST" and request.form.get("csrf") != session.get("csrf"):
        abort(400)


@app.template_filter("local")
def local(dt, fmt="%d %b %Y, %H:%M"):
    if not dt:
        return "—"
    return dt.replace(tzinfo=timezone.utc).astimezone().strftime(fmt)


@app.template_filter("nice")
def nice(s):
    return re.sub(r"(?<!^)(?=[A-Z])", " ", s or "")


@app.template_filter("num")
def num(v):
    try:
        return format(v, ",.2f").rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(v)


def error_page(code, message):
    return render_template("error.html", code=code, message=message), code


@app.errorhandler(400)
def bad_request(_):
    return error_page(400, "Your session expired or the request was invalid. Go back, refresh the page and try again.")


@app.errorhandler(404)
def not_found(_):
    return error_page(404, "This page does not exist.")


@app.errorhandler(sqlite3.Error)
@app.errorhandler(BusinessError)
def db_error(e):
    return error_page(500, friendly(e))


@app.route("/")
@login_required
def home():
    return render_template("home.html", **get_dashboard())


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "1") == "1")
