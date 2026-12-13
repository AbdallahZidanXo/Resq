from flask import Blueprint, render_template

from auth import login_required
from db import cursor, last_months, series

bp = Blueprint("reports", __name__, url_prefix="/reports")

KG = "CASE u.UnitSymbol WHEN 'kg' THEN 1 WHEN 'g' THEN 0.001 ELSE 0 END"


def status_count(status_table, id_col, fact_table, fk):
    return f"""SELECT s.StatusName, COUNT(f.{fk}) FROM {status_table} s
               LEFT JOIN {fact_table} f ON f.{id_col} = s.{id_col}
               GROUP BY s.StatusName, s.{id_col} ORDER BY s.{id_col}"""


CHARTS = {
    "monthly": ("months", """SELECT strftime('%Y-%m', d.CreatedAt), COUNT(*) FROM Donations d
                             JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                             WHERE s.StatusName <> 'Cancelled' AND d.CreatedAt >= datetime('now', '-6 months')
                             GROUP BY strftime('%Y-%m', d.CreatedAt)"""),
    "delivered_kg": ("months", f"""SELECT strftime('%Y-%m', d.DeliveredAt), SUM(x.QuantityDelivered * {KG})
                             FROM DeliveryItems x
                             JOIN Deliveries d ON d.DeliveryID = x.DeliveryID
                             JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
                             JOIN Allocations a ON a.AllocationID = x.AllocationID
                             JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
                             JOIN UnitsOfMeasure u ON u.UnitID = di.UnitID
                             WHERE s.StatusName = 'Delivered' AND d.DeliveredAt >= datetime('now', '-6 months')
                             GROUP BY strftime('%Y-%m', d.DeliveredAt)"""),
    "category": ("series", """SELECT c.CategoryName, COUNT(*) FROM DonationItems i
                              JOIN FoodCategories c ON c.FoodCategoryID = i.FoodCategoryID
                              JOIN Donations d ON d.DonationID = i.DonationID
                              JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                              WHERE s.StatusName <> 'Cancelled'
                              GROUP BY c.CategoryName ORDER BY COUNT(*) DESC"""),
    "governorate": ("series", """SELECT a.Governorate, COUNT(*) FROM Donations d
                                 JOIN Organizations o ON o.OrganizationID = d.OrganizationID
                                 JOIN Addresses a ON a.AddressID = o.AddressID
                                 JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                                 WHERE s.StatusName <> 'Cancelled'
                                 GROUP BY a.Governorate ORDER BY COUNT(*) DESC"""),
    "requests": ("series", status_count("RequestStatuses", "RequestStatusID", "FoodRequests", "RequestID")),
    "allocations": ("series", status_count("AllocationStatuses", "AllocationStatusID", "Allocations", "AllocationID")),
    "deliveries": ("series", status_count("DeliveryStatuses", "DeliveryStatusID", "Deliveries", "DeliveryID")),
}


def charts(*names):
    out = {}
    with cursor() as c:
        for n in names:
            mode, sql = CHARTS[n]
            rows = c.execute(sql).fetchall()
            out[n] = last_months(rows) if mode == "months" else series(rows)
    return out


@bp.route("")
@login_required
def index():
    data = charts(*CHARTS)
    with cursor() as c:
        donors = c.execute(
            f"""SELECT o.OrganizationName, COUNT(DISTINCT d.DonationID) AS Donations,
                       IFNULL(SUM(i.Quantity * {KG}), 0) AS Kg
                FROM Organizations o
                JOIN Donations d ON d.OrganizationID = o.OrganizationID
                JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                JOIN DonationItems i ON i.DonationID = d.DonationID
                JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID
                WHERE s.StatusName <> 'Cancelled'
                GROUP BY o.OrganizationName ORDER BY Kg DESC, Donations DESC LIMIT 5""").fetchall()
        charities = c.execute(
            """SELECT o.OrganizationName, COUNT(*) AS Requests,
                      SUM(CASE WHEN s.StatusName = 'Fulfilled' THEN 1 ELSE 0 END) AS Fulfilled,
                      SUM(CASE WHEN s.StatusName IN ('Pending', 'PartiallyFulfilled') THEN 1 ELSE 0 END) AS OpenCount
               FROM Organizations o
               JOIN FoodRequests r ON r.OrganizationID = o.OrganizationID
               JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
               WHERE s.StatusName <> 'Cancelled'
               GROUP BY o.OrganizationName ORDER BY Requests DESC""").fetchall()
    return render_template("reports.html", charts=data, donors=donors, charities=charities)
