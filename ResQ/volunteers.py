import secrets

from flask import Blueprint, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from auth import login_required
from db import act, cursor

bp = Blueprint("volunteers", __name__, url_prefix="/volunteers")


@bp.route("")
@login_required
def index():
    with cursor() as c:
        volunteers = c.execute(
            """SELECT u.UserID, u.FullName, u.Email, u.IsActive, u.CreatedAt,
                      COUNT(d.DeliveryID) AS Total,
                      SUM(CASE WHEN s.StatusName = 'Delivered' THEN 1 ELSE 0 END) AS Done,
                      SUM(CASE WHEN s.StatusName IN ('Scheduled', 'PickedUp') THEN 1 ELSE 0 END) AS Active
               FROM Users u
               JOIN Roles r ON r.RoleID = u.RoleID
               LEFT JOIN Deliveries d ON d.AssignedVolunteerUserID = u.UserID
               LEFT JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
               WHERE r.RoleName = 'Volunteer'
               GROUP BY u.UserID, u.FullName, u.Email, u.IsActive, u.CreatedAt
               ORDER BY u.IsActive DESC, u.FullName""").fetchall()
    return render_template("volunteers.html", volunteers=volunteers)


@bp.post("/new")
@login_required
def create():
    f = request.form
    act(lambda c: c.execute(
        """INSERT INTO Users (RoleID, FullName, Email, PasswordHash)
           SELECT RoleID, ?, ?, ? FROM Roles WHERE RoleName = 'Volunteer'""",
        f["name"].strip(), f["email"].strip().lower(), generate_password_hash(secrets.token_hex(16))),
        "Volunteer added.")
    return redirect(url_for("volunteers.index"))


@bp.post("/<int:user_id>/toggle")
@login_required
def toggle(user_id):
    act(lambda c: c.execute(
        """UPDATE Users SET IsActive = 1 - IsActive
           WHERE UserID = ? AND RoleID = (SELECT RoleID FROM Roles WHERE RoleName = 'Volunteer')""", user_id), "Volunteer status updated.")
    return redirect(url_for("volunteers.index"))
