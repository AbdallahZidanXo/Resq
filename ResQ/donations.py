from collections import defaultdict
from decimal import Decimal

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from auth import login_required
from db import act, call, cursor, lookups, to_utc, utc_now

bp = Blueprint("donations", __name__, url_prefix="/donations")


@bp.route("")
@login_required
def index():
    with cursor() as c:
        donors = c.execute(
            """SELECT o.OrganizationID, o.OrganizationName FROM Organizations o
               JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
               WHERE t.TypeName = 'Donor' AND o.IsActive = 1 ORDER BY o.OrganizationName""").fetchall()
        cats, units = lookups(c)
        donations = c.execute(
            """SELECT d.DonationID, o.OrganizationName AS Donor, d.CreatedAt, s.StatusName, d.Notes
               FROM Donations d
               JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
               JOIN Organizations o ON o.OrganizationID = d.OrganizationID
               ORDER BY d.DonationID DESC""").fetchall()
        rows = c.execute(
            """SELECT i.DonationID, i.ItemName, i.Quantity, i.RemainingQuantity, u.UnitSymbol, i.ExpiryAt,
                      CASE WHEN i.ExpiryAt <= datetime('now') THEN 1 ELSE 0 END AS Expired
               FROM DonationItems i JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID
               ORDER BY i.DonationItemID""").fetchall()
    items = defaultdict(list)
    for r in rows:
        items[r.DonationID].append(r)
    return render_template("donations.html", donors=donors, categories=cats, units=units,
                           donations=donations, items=items)


@bp.post("/new")
@login_required
def create():
    f, uid = request.form, session["user_id"]
    rows = [r for r in zip(f.getlist("item_name"), f.getlist("category_id"), f.getlist("unit_id"),
                           f.getlist("quantity"), f.getlist("expiry")) if r[0].strip()]
    if not rows:
        flash("Add at least one food item.", "error")
        return redirect(url_for("donations.index"))

    def work(c):
        did = call(c, "sp_CreateDonation", OrganizationID=int(f["donor_id"]),
                       AvailableFrom=utc_now(), UserID=uid, Notes=f.get("notes", "").strip() or None)
        for name, cat, unit, qty, expiry in rows:
            call(c, "sp_AddDonationItem", DonationID=did, FoodCategoryID=int(cat),
                     UnitID=int(unit), ItemName=name.strip(), Quantity=Decimal(qty),
                     ExpiryAt=to_utc(expiry), UserID=uid)

    act(work, "Donation created.")
    return redirect(url_for("donations.index"))


@bp.post("/<int:donation_id>/cancel")
@login_required
def cancel(donation_id):
    act(lambda c: call(c, "sp_CancelDonation", DonationID=donation_id, UserID=session["user_id"]),
        "Donation cancelled. Reserved allocations were released.")
    return redirect(url_for("donations.index"))
