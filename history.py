from flask import Blueprint, render_template, request

from auth import login_required
from db import cursor

bp = Blueprint("history", __name__, url_prefix="/history")

TYPES = ["Donation", "Request", "Allocation", "Delivery"]


@bp.route("")
@login_required
def index():
    kind = request.args.get("type", "")
    if kind not in TYPES:
        kind = ""
    with cursor() as c:
        rows = c.execute(
            """SELECT h.ChangedAt, h.EntityType, h.EntityID, h.OldStatus, h.NewStatus, h.Notes,
                      u.FullName
               FROM StatusHistory h JOIN Users u ON u.UserID = h.ChangedByUserID
               WHERE (? = '' OR h.EntityType = ?)
               ORDER BY h.StatusHistoryID DESC LIMIT 300""", kind, kind).fetchall()
    return render_template("history.html", rows=rows, kind=kind, types=TYPES)
