from collections import defaultdict
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from auth import login_required
from db import act, call, cursor, to_utc

bp = Blueprint("deliveries", __name__, url_prefix="/deliveries")


SCHEDULABLE_SQL = """
SELECT a.AllocationID, donor.OrganizationName AS Donor, ch.OrganizationName AS Charity, di.ItemName,
       u.UnitSymbol, ROUND(a.AllocatedQuantity - IFNULL(p.Planned, 0), 2) AS Unplanned,
       donor.AddressID AS PickupAddressID, ch.AddressID AS DropoffAddressID
FROM Allocations a
JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
JOIN Donations d ON d.DonationID = di.DonationID
JOIN Organizations donor ON donor.OrganizationID = d.OrganizationID
JOIN RequestItems ri ON ri.RequestItemID = a.RequestItemID
JOIN FoodRequests r ON r.RequestID = ri.RequestID
JOIN Organizations ch ON ch.OrganizationID = r.OrganizationID
JOIN UnitsOfMeasure u ON u.UnitID = di.UnitID
LEFT JOIN (SELECT x.AllocationID,
                  SUM(CASE WHEN ds.StatusName = 'Delivered' THEN x.QuantityDelivered ELSE x.QuantityToDeliver END) AS Planned
           FROM DeliveryItems x
           JOIN Deliveries dx ON dx.DeliveryID = x.DeliveryID
           JOIN DeliveryStatuses ds ON ds.DeliveryStatusID = dx.DeliveryStatusID
           WHERE ds.StatusName <> 'Cancelled'
           GROUP BY x.AllocationID) p ON p.AllocationID = a.AllocationID
WHERE s.StatusName = 'Reserved' AND di.IsFoodSafe = 1 AND di.ExpiryAt > datetime('now')
  AND ROUND(a.AllocatedQuantity - IFNULL(p.Planned, 0), 2) > 0
ORDER BY a.AllocationID"""


def active_volunteers(c):
    return c.execute(
        """SELECT u.UserID, u.FullName FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
           WHERE r.RoleName = 'Volunteer' AND u.IsActive = 1 ORDER BY u.FullName""").fetchall()


@bp.route("")
@login_required
def index():
    with cursor() as c:
        deliveries = c.execute(
            """SELECT d.DeliveryID, s.StatusName, d.ScheduledAt, d.PickedUpAt, d.DeliveredAt,
                      d.AssignedVolunteerUserID, v.FullName AS Volunteer, d.Notes
               FROM Deliveries d
               JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
               LEFT JOIN Users v ON v.UserID = d.AssignedVolunteerUserID
               ORDER BY CASE WHEN s.StatusName IN ('Scheduled', 'PickedUp') THEN 0 ELSE 1 END,
                        d.ScheduledAt DESC""").fetchall()
        rows = c.execute(
            """SELECT x.DeliveryID, donor.OrganizationName AS Donor, ch.OrganizationName AS Charity,
                      di.ItemName, x.QuantityToDeliver, x.QuantityDelivered, u.UnitSymbol
               FROM DeliveryItems x
               JOIN Allocations a ON a.AllocationID = x.AllocationID
               JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
               JOIN Donations dn ON dn.DonationID = di.DonationID
               JOIN Organizations donor ON donor.OrganizationID = dn.OrganizationID
               JOIN RequestItems ri ON ri.RequestItemID = a.RequestItemID
               JOIN FoodRequests r ON r.RequestID = ri.RequestID
               JOIN Organizations ch ON ch.OrganizationID = r.OrganizationID
               JOIN UnitsOfMeasure u ON u.UnitID = di.UnitID
               ORDER BY x.DeliveryItemID""").fetchall()
        schedulable = c.execute(SCHEDULABLE_SQL).fetchall()
        volunteers = active_volunteers(c)
    items = defaultdict(list)
    for r in rows:
        items[r.DeliveryID].append(r)
    return render_template("deliveries.html", deliveries=deliveries, items=items, schedulable=schedulable,
                           volunteers=volunteers, preselect=request.args.get("alloc", type=int))


@bp.post("/new")
@login_required
def create():
    f, uid = request.form, session["user_id"]

    def work(c):
        alloc_id = int(f["allocation_id"])
        info = next((r for r in c.execute(SCHEDULABLE_SQL).fetchall() if r.AllocationID == alloc_id), None)
        if info is None:
            raise ValueError("allocation is not schedulable")
        did = call(c, "sp_CreateDelivery", PickupAddressID=info.PickupAddressID,
                       DropoffAddressID=info.DropoffAddressID, ScheduledAt=to_utc(f["scheduled"]), UserID=uid,
                       AssignedVolunteerUserID=int(f["volunteer_id"]) if f.get("volunteer_id") else None,
                       Notes=f.get("notes", "").strip() or None)
        call(c, "sp_AddDeliveryItem", DeliveryID=did, AllocationID=alloc_id, Quantity=Decimal(f["quantity"]), UserID=uid)

    if act(work, "Delivery scheduled."):
        return redirect(url_for("deliveries.index"))
    return redirect(url_for("deliveries.index", alloc=f.get("allocation_id")))


@bp.post("/<int:delivery_id>/status")
@login_required
def set_status(delivery_id):
    new = request.form.get("status", "")
    labels = {"PickedUp": "Marked as picked up.", "Delivered": "Marked as delivered.",
              "Cancelled": "Delivery cancelled."}
    if new not in labels:
        flash("Unknown status.", "error")
    else:
        act(lambda c: call(c, "sp_UpdateDeliveryStatus", DeliveryID=delivery_id, NewStatus=new,
                           UserID=session["user_id"]), labels[new])
    return redirect(url_for("deliveries.index"))


@bp.post("/<int:delivery_id>/assign")
@login_required
def assign(delivery_id):
    vid = request.form.get("volunteer_id", type=int)
    act(lambda c: call(c, "sp_AssignVolunteer", DeliveryID=delivery_id, VolunteerUserID=vid,
                       UserID=session["user_id"]), "Volunteer assigned.")
    return redirect(url_for("deliveries.index"))
