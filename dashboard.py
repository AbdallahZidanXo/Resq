from db import cursor, one_dict
from reports import KG, charts

STATS_SQL = f"""
SELECT
 (SELECT COUNT(*) FROM Donations d JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
   WHERE s.StatusName <> 'Cancelled') AS donations,
 (SELECT COUNT(*) FROM Donations d JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
   WHERE s.StatusName IN ('Available', 'PartiallyAllocated')) AS open_donations,
 (SELECT IFNULL(SUM(i.Quantity * {KG}), 0) FROM DonationItems i
   JOIN Donations d ON d.DonationID = i.DonationID
   JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
   JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID WHERE s.StatusName <> 'Cancelled') AS kg_donated,
 (SELECT IFNULL(SUM((i.Quantity - i.RemainingQuantity) * {KG}), 0) FROM DonationItems i
   JOIN Donations d ON d.DonationID = i.DonationID
   JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
   JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID WHERE s.StatusName <> 'Cancelled') AS kg_allocated,
 (SELECT COUNT(*) FROM FoodRequests r JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
   WHERE s.StatusName <> 'Cancelled') AS requests,
 (SELECT COUNT(*) FROM FoodRequests r JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
   WHERE s.StatusName IN ('Pending', 'PartiallyFulfilled')) AS open_requests,
 (SELECT COUNT(*) FROM FoodRequests r JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
   WHERE s.StatusName = 'Fulfilled') AS fulfilled_requests,
 (SELECT COUNT(*) FROM Organizations o JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
   WHERE o.IsActive = 1 AND t.TypeName = 'Donor') AS donors,
 (SELECT COUNT(*) FROM Organizations o JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
   WHERE o.IsActive = 1 AND t.TypeName = 'Charity') AS charities,
 (SELECT COUNT(*) FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
   WHERE r.RoleName = 'Volunteer' AND u.IsActive = 1) AS volunteers,
 (SELECT COUNT(*) FROM Deliveries d JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
   WHERE s.StatusName IN ('Scheduled', 'PickedUp')) AS active_deliveries,
 (SELECT COUNT(*) FROM Deliveries d JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
   WHERE s.StatusName = 'Delivered') AS completed_deliveries
"""

EXPIRING_SQL = """
SELECT o.OrganizationName AS Donor, i.ItemName, i.RemainingQuantity, u.UnitSymbol, i.ExpiryAt
FROM DonationItems i
JOIN Donations d ON d.DonationID = i.DonationID
JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
JOIN Organizations o ON o.OrganizationID = d.OrganizationID
JOIN UnitsOfMeasure u ON u.UnitID = i.UnitID
WHERE s.StatusName <> 'Cancelled' AND i.RemainingQuantity > 0 AND i.IsFoodSafe = 1
  AND i.ExpiryAt > datetime('now') AND i.ExpiryAt <= datetime('now', '+48 hours')
ORDER BY i.ExpiryAt LIMIT 6"""

URGENT_SQL = """
SELECT ch.OrganizationName AS Charity, r.PriorityLevel, r.NeededBy, s.StatusName
FROM FoodRequests r
JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
JOIN Organizations ch ON ch.OrganizationID = r.OrganizationID
WHERE s.StatusName IN ('Pending', 'PartiallyFulfilled')
ORDER BY r.PriorityLevel, CASE WHEN r.NeededBy IS NULL THEN 1 ELSE 0 END, r.NeededBy LIMIT 6"""

UPCOMING_SQL = """
SELECT d.DeliveryID, d.ScheduledAt, s.StatusName, IFNULL(v.FullName, 'Unassigned') AS Volunteer
FROM Deliveries d
JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
LEFT JOIN Users v ON v.UserID = d.AssignedVolunteerUserID
WHERE s.StatusName IN ('Scheduled', 'PickedUp') ORDER BY d.ScheduledAt LIMIT 5"""

ACTIVITY_SQL = """
SELECT h.ChangedAt, h.EntityType, h.EntityID, h.OldStatus, h.NewStatus, u.FullName
FROM StatusHistory h JOIN Users u ON u.UserID = h.ChangedByUserID
ORDER BY h.StatusHistoryID DESC LIMIT 8"""


def get_dashboard():
    with cursor() as c:
        stats = one_dict(c, STATS_SQL)
        expiring = c.execute(EXPIRING_SQL).fetchall()
        urgent = c.execute(URGENT_SQL).fetchall()
        upcoming = c.execute(UPCOMING_SQL).fetchall()
        activity = c.execute(ACTIVITY_SQL).fetchall()
    kg = float(stats["kg_donated"] or 0)
    stats["alloc_pct"] = round(100 * float(stats["kg_allocated"] or 0) / kg) if kg else 0
    return dict(stats=stats, expiring=expiring, urgent=urgent, upcoming=upcoming, activity=activity,
                charts=charts("monthly", "requests", "deliveries"))
