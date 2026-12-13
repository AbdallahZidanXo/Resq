from collections import defaultdict
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from auth import login_required
from db import act, call, cursor, lookups, to_utc

bp = Blueprint("food_requests", __name__, url_prefix="/requests")


@bp.route("")
@login_required
def index():
    with cursor() as c:
        charities = c.execute(
            """SELECT o.OrganizationID, o.OrganizationName FROM Organizations o
               JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
               WHERE t.TypeName = 'Charity' AND o.IsActive = 1 ORDER BY o.OrganizationName""").fetchall()
        cats, units = lookups(c)
        requests = c.execute(
            """SELECT r.RequestID, o.OrganizationName AS Charity, r.CreatedAt, r.NeededBy,
                      r.PriorityLevel, s.StatusName, r.Notes
               FROM FoodRequests r
               JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
               JOIN Organizations o ON o.OrganizationID = r.OrganizationID
               ORDER BY CASE WHEN s.StatusName IN ('Fulfilled', 'Cancelled') THEN 1 ELSE 0 END,
                        r.PriorityLevel, r.CreatedAt DESC""").fetchall()
        rows = c.execute(
            """SELECT i.RequestID, i.ItemName, i.RequestedQuantity, u.UnitSymbol,
                      IFNULL(x.Alloc, 0) AS Alloc,
                      CAST(100.0 * IFNULL(x.Alloc, 0) / i.RequestedQuantity AS INT) AS Pct
               FROM RequestItems i
               JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID
               LEFT JOIN (SELECT a.RequestItemID, SUM(a.AllocatedQuantity) AS Alloc
                          FROM Allocations a
                          JOIN AllocationStatuses st ON st.AllocationStatusID = a.AllocationStatusID
                          WHERE st.StatusName <> 'Cancelled'
                          GROUP BY a.RequestItemID) x ON x.RequestItemID = i.RequestItemID
               ORDER BY i.RequestItemID""").fetchall()
    items = defaultdict(list)
    for r in rows:
        items[r.RequestID].append(r)
    return render_template("food_requests.html", charities=charities, categories=cats, units=units,
                           requests=requests, items=items)


@bp.post("/new")
@login_required
def create():
    f, uid = request.form, session["user_id"]
    rows = [r for r in zip(f.getlist("item_name"), f.getlist("category_id"), f.getlist("unit_id"),
                           f.getlist("quantity")) if r[0].strip()]
    if not rows:
        flash("Add at least one requested item.", "error")
        return redirect(url_for("food_requests.index"))

    def work(c):
        rid = call(c, "sp_CreateFoodRequest", OrganizationID=int(f["charity_id"]),
                       PriorityLevel=int(f["priority"]), UserID=uid,
                       NeededBy=to_utc(f["needed_by"]) if f.get("needed_by") else None,
                       Notes=f.get("notes", "").strip() or None)
        for name, cat, unit, qty in rows:
            call(c, "sp_AddRequestItem", RequestID=rid, FoodCategoryID=int(cat),
                     UnitID=int(unit), ItemName=name.strip(), Quantity=Decimal(qty), UserID=uid)

    act(work, "Request created.")
    return redirect(url_for("food_requests.index"))


@bp.post("/<int:request_id>/cancel")
@login_required
def cancel(request_id):
    act(lambda c: call(c, "sp_CancelFoodRequest", RequestID=request_id, UserID=session["user_id"]),
        "Request cancelled. Reserved allocations were released.")
    return redirect(url_for("food_requests.index"))
