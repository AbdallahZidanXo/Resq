"""Business logic ported 1:1 from the SQL Server stored procedures.

Every function takes an open cursor (the caller owns the transaction: see db.act) and uses the same
parameter names as the old procedures. Rule violations raise BusinessError with the original message.
"""
from datetime import datetime, timezone

from db import BusinessError


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _q(v):
    return round(float(v), 2)


def _check_user(c, user_id):
    if not c.execute("SELECT 1 FROM Users WHERE UserID = ? AND IsActive = 1", user_id).fetchone():
        raise BusinessError("User not found or inactive.")


def _history(c, user_id, kind, eid, old, new, notes=None):
    c.execute("""INSERT INTO StatusHistory (ChangedByUserID, EntityType, EntityID, OldStatus, NewStatus, Notes)
                 VALUES (?, ?, ?, ?, ?, ?)""", user_id, kind, eid, old, new, notes)


def _status_id(c, table, col, name):
    return c.execute(f"SELECT {col} FROM {table} WHERE StatusName = ?", name).fetchval()


def _delivered_sum(c, alloc_id):
    return c.execute(
        """SELECT IFNULL(SUM(x.QuantityDelivered), 0) FROM DeliveryItems x
           JOIN Deliveries dx ON dx.DeliveryID = x.DeliveryID
           JOIN DeliveryStatuses sx ON sx.DeliveryStatusID = dx.DeliveryStatusID
           WHERE x.AllocationID = ? AND sx.StatusName = 'Delivered'""", alloc_id).fetchval()


def _planned_sum(c, alloc_id):
    return c.execute(
        """SELECT IFNULL(SUM(CASE WHEN ds.StatusName = 'Delivered' THEN di.QuantityDelivered
                                  ELSE di.QuantityToDeliver END), 0)
           FROM DeliveryItems di
           JOIN Deliveries d ON d.DeliveryID = di.DeliveryID
           JOIN DeliveryStatuses ds ON ds.DeliveryStatusID = d.DeliveryStatusID
           WHERE di.AllocationID = ? AND ds.StatusName <> 'Cancelled'""", alloc_id).fetchval()


# ---------------------------------------------------------------- status refresh
def sp_RefreshDonationStatus(c, DonationID, UserID):
    old = c.execute("""SELECT s.StatusName FROM Donations d
                       JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                       WHERE d.DonationID = ?""", DonationID).fetchval()
    if old is None or old == "Cancelled":
        return
    if not c.execute("SELECT 1 FROM DonationItems WHERE DonationID = ? AND RemainingQuantity > 0", DonationID).fetchone():
        new = "FullyAllocated"
    elif c.execute("SELECT 1 FROM DonationItems WHERE DonationID = ? AND RemainingQuantity < Quantity",
                   DonationID).fetchone():
        new = "PartiallyAllocated"
    else:
        new = "Available"
    if new != old:
        c.execute("UPDATE Donations SET DonationStatusID = ? WHERE DonationID = ?",
                  _status_id(c, "DonationStatuses", "DonationStatusID", new), DonationID)
        _history(c, UserID, "Donation", DonationID, old, new)


def sp_RefreshRequestStatus(c, RequestID, UserID):
    old = c.execute("""SELECT s.StatusName FROM FoodRequests r
                       JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
                       WHERE r.RequestID = ?""", RequestID).fetchval()
    if old is None or old == "Cancelled":
        return
    per = c.execute(
        """SELECT ri.RequestedQuantity,
                  ROUND(IFNULL(SUM(CASE WHEN st.StatusName <> 'Cancelled' THEN a.AllocatedQuantity END), 0), 2) AS Alloc
           FROM RequestItems ri
           LEFT JOIN Allocations a ON a.RequestItemID = ri.RequestItemID
           LEFT JOIN AllocationStatuses st ON st.AllocationStatusID = a.AllocationStatusID
           WHERE ri.RequestID = ? GROUP BY ri.RequestItemID, ri.RequestedQuantity""", RequestID).fetchall()
    if not per:
        new = "Pending"
    elif not any(r.Alloc < r.RequestedQuantity for r in per):
        new = "Fulfilled"
    elif any(r.Alloc > 0 for r in per):
        new = "PartiallyFulfilled"
    else:
        new = "Pending"
    if new != old:
        c.execute("UPDATE FoodRequests SET RequestStatusID = ? WHERE RequestID = ?",
                  _status_id(c, "RequestStatuses", "RequestStatusID", new), RequestID)
        _history(c, UserID, "Request", RequestID, old, new)


# ---------------------------------------------------------------- allocations
def sp_AllocateFood(c, DonationItemID, RequestItemID, Quantity, UserID, Notes=None):
    qty = _q(Quantity) if Quantity is not None else None
    if qty is None or qty <= 0:
        raise BusinessError("Quantity must be greater than zero.")
    _check_user(c, UserID)
    di = c.execute("""SELECT RemainingQuantity, ExpiryAt, IsFoodSafe, FoodCategoryID, UnitID, DonationID
                      FROM DonationItems WHERE DonationItemID = ?""", DonationItemID).fetchone()
    if di is None:
        raise BusinessError("Donation item not found.")
    ri = c.execute("""SELECT RequestedQuantity, FoodCategoryID, UnitID, RequestID
                      FROM RequestItems WHERE RequestItemID = ?""", RequestItemID).fetchone()
    if ri is None:
        raise BusinessError("Request item not found.")
    if c.execute("""SELECT 1 FROM Donations d JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                    WHERE d.DonationID = ? AND s.StatusName = 'Cancelled'""", di.DonationID).fetchone():
        raise BusinessError("The donation is cancelled.")
    if c.execute("""SELECT 1 FROM FoodRequests r JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
                    WHERE r.RequestID = ? AND s.StatusName = 'Cancelled'""", ri.RequestID).fetchone():
        raise BusinessError("The request is cancelled.")
    if (c.execute("""SELECT 1 FROM Donations d JOIN Organizations o ON o.OrganizationID = d.OrganizationID
                     WHERE d.DonationID = ? AND o.IsActive = 0""", di.DonationID).fetchone()
            or c.execute("""SELECT 1 FROM FoodRequests r JOIN Organizations o ON o.OrganizationID = r.OrganizationID
                            WHERE r.RequestID = ? AND o.IsActive = 0""", ri.RequestID).fetchone()):
        raise BusinessError("Donor or charity is inactive.")
    if not di.IsFoodSafe:
        raise BusinessError("Food marked unsafe cannot be allocated.")
    if di.ExpiryAt <= _now():
        raise BusinessError("Expired food cannot be allocated.")
    if di.FoodCategoryID != ri.FoodCategoryID or di.UnitID != ri.UnitID:
        raise BusinessError("Donation item and request item must have the same category and unit.")
    if qty > di.RemainingQuantity:
        raise BusinessError("Quantity exceeds the remaining quantity of the donation item.")
    already = c.execute(
        """SELECT ROUND(IFNULL(SUM(a.AllocatedQuantity), 0), 2) FROM Allocations a
           JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE a.RequestItemID = ? AND s.StatusName <> 'Cancelled'""", RequestItemID).fetchval()
    if already + qty > ri.RequestedQuantity:
        raise BusinessError("Quantity exceeds what the request item still needs.")
    c.execute("UPDATE DonationItems SET RemainingQuantity = ROUND(RemainingQuantity - ?, 2) WHERE DonationItemID = ?",
              qty, DonationItemID)
    c.execute("""INSERT INTO Allocations (DonationItemID, RequestItemID, AllocationStatusID, AllocatedQuantity, Notes)
                 VALUES (?, ?, ?, ?, ?)""",
              DonationItemID, RequestItemID, _status_id(c, "AllocationStatuses", "AllocationStatusID", "Reserved"),
              qty, Notes)
    alloc_id = c.lastrowid
    _history(c, UserID, "Allocation", alloc_id, None, "Reserved")
    sp_RefreshDonationStatus(c, di.DonationID, UserID)
    sp_RefreshRequestStatus(c, ri.RequestID, UserID)
    return alloc_id


def sp_CancelAllocation(c, AllocationID, UserID, Notes=None):
    _check_user(c, UserID)
    a = c.execute("""SELECT s.StatusName, a.DonationItemID, a.RequestItemID, a.AllocatedQuantity
                     FROM Allocations a JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                     WHERE a.AllocationID = ?""", AllocationID).fetchone()
    if a is None:
        raise BusinessError("Allocation not found.")
    if a.StatusName != "Reserved":
        raise BusinessError("Only a Reserved allocation can be cancelled.")
    if c.execute("""SELECT 1 FROM DeliveryItems di
                    JOIN Deliveries d ON d.DeliveryID = di.DeliveryID
                    JOIN DeliveryStatuses ds ON ds.DeliveryStatusID = d.DeliveryStatusID
                    WHERE di.AllocationID = ? AND ds.StatusName IN ('Scheduled', 'PickedUp')""",
                 AllocationID).fetchone():
        raise BusinessError("Cancel the delivery of this allocation first.")
    delivered = _delivered_sum(c, AllocationID)
    new = "Delivered" if delivered > 0 else "Cancelled"
    c.execute("""UPDATE Allocations SET AllocationStatusID = ?,
                 AllocatedQuantity = CASE WHEN ? > 0 THEN ? ELSE AllocatedQuantity END WHERE AllocationID = ?""",
              _status_id(c, "AllocationStatuses", "AllocationStatusID", new), delivered, delivered, AllocationID)
    c.execute("UPDATE DonationItems SET RemainingQuantity = ROUND(RemainingQuantity + ?, 2) WHERE DonationItemID = ?",
              a.AllocatedQuantity - delivered, a.DonationItemID)
    _history(c, UserID, "Allocation", AllocationID, a.StatusName, new, Notes)
    donation_id = c.execute("SELECT DonationID FROM DonationItems WHERE DonationItemID = ?", a.DonationItemID).fetchval()
    request_id = c.execute("SELECT RequestID FROM RequestItems WHERE RequestItemID = ?", a.RequestItemID).fetchval()
    sp_RefreshDonationStatus(c, donation_id, UserID)
    sp_RefreshRequestStatus(c, request_id, UserID)


# ---------------------------------------------------------------- donations
def sp_CreateDonation(c, OrganizationID, AvailableFrom, UserID, Notes=None):
    _check_user(c, UserID)
    if not c.execute("""SELECT 1 FROM Organizations o JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
                        WHERE o.OrganizationID = ? AND o.IsActive = 1 AND t.TypeName = 'Donor'""",
                     OrganizationID).fetchone():
        raise BusinessError("The organization must be an active donor.")
    c.execute("""INSERT INTO Donations (OrganizationID, CreatedByUserID, DonationStatusID, AvailableFrom, Notes)
                 VALUES (?, ?, ?, ?, ?)""",
              OrganizationID, UserID, _status_id(c, "DonationStatuses", "DonationStatusID", "Available"),
              AvailableFrom, Notes)
    did = c.lastrowid
    _history(c, UserID, "Donation", did, None, "Available")
    return did


def sp_AddDonationItem(c, DonationID, FoodCategoryID, UnitID, ItemName, Quantity, ExpiryAt, UserID,
                       StorageInstructions=None):
    _check_user(c, UserID)
    if not c.execute("""SELECT 1 FROM Donations d JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                        WHERE d.DonationID = ? AND s.StatusName <> 'Cancelled'""", DonationID).fetchone():
        raise BusinessError("Donation not found or cancelled.")
    if ExpiryAt <= _now():
        raise BusinessError("Expired food cannot be added.")
    qty = _q(Quantity)
    c.execute("""INSERT INTO DonationItems (DonationID, FoodCategoryID, UnitID, ItemName, Quantity, RemainingQuantity,
                                            ExpiryAt, StorageInstructions)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
              DonationID, FoodCategoryID, UnitID, ItemName, qty, qty, ExpiryAt, StorageInstructions)
    item_id = c.lastrowid
    sp_RefreshDonationStatus(c, DonationID, UserID)
    return item_id


def sp_CancelDonation(c, DonationID, UserID):
    _check_user(c, UserID)
    while True:
        aid = c.execute("""SELECT MIN(a.AllocationID) FROM Allocations a
                           JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                           JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
                           WHERE di.DonationID = ? AND s.StatusName = 'Reserved'""", DonationID).fetchval()
        if aid is None:
            break
        sp_CancelAllocation(c, aid, UserID, "Donation cancelled")
    old = c.execute("""SELECT s.StatusName FROM Donations d
                       JOIN DonationStatuses s ON s.DonationStatusID = d.DonationStatusID
                       WHERE d.DonationID = ?""", DonationID).fetchval()
    if old is None or old == "Cancelled":
        raise BusinessError("Donation not found or cancelled.")
    c.execute("UPDATE Donations SET DonationStatusID = ? WHERE DonationID = ?",
              _status_id(c, "DonationStatuses", "DonationStatusID", "Cancelled"), DonationID)
    _history(c, UserID, "Donation", DonationID, old, "Cancelled")


# ---------------------------------------------------------------- requests
def sp_CreateFoodRequest(c, OrganizationID, PriorityLevel, UserID, NeededBy=None, Notes=None):
    _check_user(c, UserID)
    if not c.execute("""SELECT 1 FROM Organizations o JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
                        WHERE o.OrganizationID = ? AND o.IsActive = 1 AND t.TypeName = 'Charity'""",
                     OrganizationID).fetchone():
        raise BusinessError("The organization must be an active charity.")
    c.execute("""INSERT INTO FoodRequests (OrganizationID, RequestedByUserID, RequestStatusID, NeededBy, PriorityLevel, Notes)
                 VALUES (?, ?, ?, ?, ?, ?)""",
              OrganizationID, UserID, _status_id(c, "RequestStatuses", "RequestStatusID", "Pending"),
              NeededBy, PriorityLevel, Notes)
    rid = c.lastrowid
    _history(c, UserID, "Request", rid, None, "Pending")
    return rid


def sp_AddRequestItem(c, RequestID, FoodCategoryID, UnitID, ItemName, Quantity, UserID):
    _check_user(c, UserID)
    if not c.execute("""SELECT 1 FROM FoodRequests r JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
                        WHERE r.RequestID = ? AND s.StatusName <> 'Cancelled'""", RequestID).fetchone():
        raise BusinessError("Request not found or cancelled.")
    c.execute("""INSERT INTO RequestItems (RequestID, FoodCategoryID, UnitID, ItemName, RequestedQuantity)
                 VALUES (?, ?, ?, ?, ?)""", RequestID, FoodCategoryID, UnitID, ItemName, _q(Quantity))
    item_id = c.lastrowid
    sp_RefreshRequestStatus(c, RequestID, UserID)
    return item_id


def sp_CancelFoodRequest(c, RequestID, UserID):
    _check_user(c, UserID)
    while True:
        aid = c.execute("""SELECT MIN(a.AllocationID) FROM Allocations a
                           JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                           JOIN RequestItems ri ON ri.RequestItemID = a.RequestItemID
                           WHERE ri.RequestID = ? AND s.StatusName = 'Reserved'""", RequestID).fetchval()
        if aid is None:
            break
        sp_CancelAllocation(c, aid, UserID, "Request cancelled")
    old = c.execute("""SELECT s.StatusName FROM FoodRequests r
                       JOIN RequestStatuses s ON s.RequestStatusID = r.RequestStatusID
                       WHERE r.RequestID = ?""", RequestID).fetchval()
    if old is None or old == "Cancelled":
        raise BusinessError("Request not found or cancelled.")
    c.execute("UPDATE FoodRequests SET RequestStatusID = ? WHERE RequestID = ?",
              _status_id(c, "RequestStatuses", "RequestStatusID", "Cancelled"), RequestID)
    _history(c, UserID, "Request", RequestID, old, "Cancelled")


# ---------------------------------------------------------------- deliveries
def sp_CreateDelivery(c, PickupAddressID, DropoffAddressID, ScheduledAt, UserID, AssignedVolunteerUserID=None,
                      Notes=None):
    _check_user(c, UserID)
    if PickupAddressID == DropoffAddressID:
        raise BusinessError("Pickup and drop-off addresses must be different.")
    if AssignedVolunteerUserID is not None and not c.execute(
            """SELECT 1 FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
               WHERE u.UserID = ? AND u.IsActive = 1 AND r.RoleName = 'Volunteer'""",
            AssignedVolunteerUserID).fetchone():
        raise BusinessError("The assigned user must be an active volunteer.")
    c.execute("""INSERT INTO Deliveries (AssignedVolunteerUserID, DeliveryStatusID, PickupAddressID, DropoffAddressID,
                                         ScheduledAt, Notes) VALUES (?, ?, ?, ?, ?, ?)""",
              AssignedVolunteerUserID, _status_id(c, "DeliveryStatuses", "DeliveryStatusID", "Scheduled"),
              PickupAddressID, DropoffAddressID, ScheduledAt, Notes)
    did = c.lastrowid
    _history(c, UserID, "Delivery", did, None, "Scheduled")
    return did


def sp_AssignVolunteer(c, DeliveryID, VolunteerUserID, UserID):
    _check_user(c, UserID)
    if not c.execute("""SELECT 1 FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
                        WHERE u.UserID = ? AND u.IsActive = 1 AND r.RoleName = 'Volunteer'""",
                     VolunteerUserID).fetchone():
        raise BusinessError("The assigned user must be an active volunteer.")
    c.execute("""UPDATE Deliveries SET AssignedVolunteerUserID = ?
                 WHERE DeliveryID = ? AND DeliveryStatusID =
                       (SELECT DeliveryStatusID FROM DeliveryStatuses WHERE StatusName = 'Scheduled')""",
              VolunteerUserID, DeliveryID)
    if c.rowcount == 0:
        raise BusinessError("Only a Scheduled delivery can be assigned.")


def sp_AddDeliveryItem(c, DeliveryID, AllocationID, Quantity, UserID):
    qty = _q(Quantity) if Quantity is not None else None
    if qty is None or qty <= 0:
        raise BusinessError("Quantity must be greater than zero.")
    _check_user(c, UserID)
    d = c.execute("""SELECT s.StatusName, d.PickupAddressID, d.DropoffAddressID FROM Deliveries d
                     JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
                     WHERE d.DeliveryID = ?""", DeliveryID).fetchone()
    if d is None:
        raise BusinessError("Delivery not found.")
    if d.StatusName != "Scheduled":
        raise BusinessError("Items can only be added to a Scheduled delivery.")
    a = c.execute("""SELECT s.StatusName, a.AllocatedQuantity FROM Allocations a
                     JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                     WHERE a.AllocationID = ?""", AllocationID).fetchone()
    if a is None:
        raise BusinessError("Allocation not found.")
    if a.StatusName != "Reserved":
        raise BusinessError("Only a Reserved allocation can be delivered.")
    if not c.execute("""SELECT 1 FROM Allocations a
                        JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
                        JOIN Donations d ON d.DonationID = di.DonationID
                        JOIN Organizations donor ON donor.OrganizationID = d.OrganizationID
                        JOIN RequestItems ri ON ri.RequestItemID = a.RequestItemID
                        JOIN FoodRequests r ON r.RequestID = ri.RequestID
                        JOIN Organizations ch ON ch.OrganizationID = r.OrganizationID
                        WHERE a.AllocationID = ? AND donor.AddressID = ? AND ch.AddressID = ?""",
                     AllocationID, d.PickupAddressID, d.DropoffAddressID).fetchone():
        raise BusinessError("Delivery addresses do not match the donor and the charity.")
    if c.execute("""SELECT 1 FROM Allocations a JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
                    WHERE a.AllocationID = ? AND (di.IsFoodSafe = 0 OR di.ExpiryAt <= datetime('now'))""",
                 AllocationID).fetchone():
        raise BusinessError("Food is expired or unsafe.")
    if round(_planned_sum(c, AllocationID) + qty, 2) > a.AllocatedQuantity:
        raise BusinessError("Total quantity to deliver would exceed the allocated quantity.")
    c.execute("INSERT INTO DeliveryItems (DeliveryID, AllocationID, QuantityToDeliver) VALUES (?, ?, ?)",
              DeliveryID, AllocationID, qty)
    return c.lastrowid


def sp_SetDeliveredQuantity(c, DeliveryItemID, Quantity, UserID):
    _check_user(c, UserID)
    c.execute("""UPDATE DeliveryItems SET QuantityDelivered = ?
                 WHERE DeliveryItemID = ? AND ? BETWEEN 0 AND QuantityToDeliver
                   AND DeliveryID IN (SELECT d.DeliveryID FROM Deliveries d
                                      JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
                                      WHERE s.StatusName = 'PickedUp')""",
              _q(Quantity), DeliveryItemID, _q(Quantity))
    if c.rowcount == 0:
        raise BusinessError("Invalid quantity, or the delivery is not PickedUp.")


def sp_UpdateDeliveryStatus(c, DeliveryID, NewStatus, UserID, Notes=None):
    _check_user(c, UserID)
    d = c.execute("""SELECT s.StatusName, d.AssignedVolunteerUserID FROM Deliveries d
                     JOIN DeliveryStatuses s ON s.DeliveryStatusID = d.DeliveryStatusID
                     WHERE d.DeliveryID = ?""", DeliveryID).fetchone()
    if d is None:
        raise BusinessError("Delivery not found.")
    old = d.StatusName
    allowed = {("Scheduled", "PickedUp"), ("Scheduled", "Cancelled"), ("PickedUp", "Delivered"),
               ("PickedUp", "Cancelled")}
    if (old, NewStatus) not in allowed:
        raise BusinessError("This status change is not allowed.")
    moving = NewStatus in ("PickedUp", "Delivered")
    if moving and d.AssignedVolunteerUserID is None:
        raise BusinessError("Assign a volunteer before pickup.")
    if moving and not c.execute("SELECT 1 FROM DeliveryItems WHERE DeliveryID = ?", DeliveryID).fetchone():
        raise BusinessError("The delivery has no items.")
    if moving and c.execute("""SELECT 1 FROM DeliveryItems x
                               JOIN Allocations a ON a.AllocationID = x.AllocationID
                               JOIN DonationItems di ON di.DonationItemID = a.DonationItemID
                               WHERE x.DeliveryID = ? AND (di.IsFoodSafe = 0 OR di.ExpiryAt <= datetime('now'))""",
                            DeliveryID).fetchone():
        raise BusinessError("Food is expired or unsafe. Cancel this delivery.")

    now = _now()
    c.execute("""UPDATE Deliveries SET DeliveryStatusID = ?,
                 PickedUpAt  = CASE WHEN ? = 'PickedUp'  THEN ? ELSE PickedUpAt  END,
                 DeliveredAt = CASE WHEN ? = 'Delivered' THEN ? ELSE DeliveredAt END
                 WHERE DeliveryID = ?""",
              _status_id(c, "DeliveryStatuses", "DeliveryStatusID", NewStatus),
              NewStatus, now, NewStatus, now, DeliveryID)
    _history(c, UserID, "Delivery", DeliveryID, old, NewStatus, Notes)

    if NewStatus == "PickedUp":
        c.execute("UPDATE DeliveryItems SET QuantityDelivered = QuantityToDeliver WHERE DeliveryID = ?", DeliveryID)
    elif NewStatus == "Cancelled":
        c.execute("UPDATE DeliveryItems SET QuantityDelivered = 0 WHERE DeliveryID = ?", DeliveryID)
    elif NewStatus == "Delivered":
        done = [r.AllocationID for r in c.execute(
            """SELECT a.AllocationID, a.AllocatedQuantity FROM Allocations a
               JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
               WHERE a.AllocationID IN (SELECT AllocationID FROM DeliveryItems WHERE DeliveryID = ?)
                 AND s.StatusName = 'Reserved'""", DeliveryID).fetchall()
            if round(_delivered_sum(c, r.AllocationID), 2) >= r.AllocatedQuantity]
        delivered_id = _status_id(c, "AllocationStatuses", "AllocationStatusID", "Delivered")
        for aid in done:
            c.execute("UPDATE Allocations SET AllocationStatusID = ? WHERE AllocationID = ?", delivered_id, aid)
            _history(c, UserID, "Allocation", aid, "Reserved", "Delivered")
