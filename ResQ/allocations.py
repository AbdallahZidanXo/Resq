from decimal import Decimal

from flask import Blueprint, redirect, render_template, request, session, url_for

from auth import login_required
from db import act, call, cursor

bp = Blueprint("allocations", __name__, url_prefix="/allocations")


@bp.route("")
@login_required
def index():
    with cursor() as c:
        matches = c.execute(
            """SELECT * FROM vw_MatchCandidates
               ORDER BY PriorityLevel, CASE WHEN NeededBy IS NULL THEN 1 ELSE 0 END, NeededBy, ExpiryAt"""
        ).fetchall()
        allocations = c.execute(
            """SELECT a.AllocationID, donor.OrganizationName AS Donor, charity.OrganizationName AS Charity,
                      di.ItemName, a.AllocatedQuantity, u.UnitSymbol, s.StatusName, a.AllocatedAt
               FROM Allocations a
               JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
               JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
               JOIN Donations d ON d.DonationID = di.DonationID
               JOIN Organizations donor ON donor.OrganizationID = d.OrganizationID
               JOIN RequestItems ri ON ri.RequestItemID = a.RequestItemID
               JOIN FoodRequests r ON r.RequestID = ri.RequestID
               JOIN Organizations charity ON charity.OrganizationID = r.OrganizationID
               JOIN UnitsOfMeasure u ON u.UnitID = di.UnitID
               ORDER BY a.AllocationID DESC""").fetchall()
    return render_template("allocations.html", matches=matches, allocations=allocations)


@bp.post("/new")
@login_required
def allocate():
    f = request.form
    act(lambda c: call(c, "sp_AllocateFood", DonationItemID=int(f["donation_item_id"]),
                       RequestItemID=int(f["request_item_id"]), Quantity=Decimal(f["quantity"]),
                       UserID=session["user_id"]),
        "Food allocated.")
    return redirect(url_for("allocations.index"))


@bp.post("/<int:allocation_id>/cancel")
@login_required
def cancel(allocation_id):
    act(lambda c: call(c, "sp_CancelAllocation", AllocationID=allocation_id, UserID=session["user_id"]),
        "Allocation cancelled. The quantity returned to the donation.")
    return redirect(url_for("allocations.index"))
