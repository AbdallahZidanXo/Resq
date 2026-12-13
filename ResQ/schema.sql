-- ResQ schema for SQLite (ported from the SQL Server script).
-- Safe to run repeatedly: everything is IF NOT EXISTS / INSERT OR IGNORE.
-- Dates are stored as UTC text "YYYY-MM-DD HH:MM:SS" (columns declared TIMESTAMP so Python returns datetime).
-- Stored procedures live in procs.py; triggers and the view live here.

CREATE TABLE IF NOT EXISTS Roles (
    RoleID      INTEGER PRIMARY KEY AUTOINCREMENT,
    RoleName    TEXT NOT NULL UNIQUE,
    Description TEXT
);
CREATE TABLE IF NOT EXISTS OrganizationTypes (
    OrganizationTypeID INTEGER PRIMARY KEY AUTOINCREMENT,
    TypeName           TEXT NOT NULL UNIQUE,
    Description        TEXT
);
CREATE TABLE IF NOT EXISTS Addresses (
    AddressID   INTEGER PRIMARY KEY AUTOINCREMENT,
    Street      TEXT NOT NULL,
    City        TEXT NOT NULL,
    Governorate TEXT NOT NULL,
    PostalCode  TEXT,
    Latitude    REAL CHECK (Latitude  BETWEEN -90  AND 90),
    Longitude   REAL CHECK (Longitude BETWEEN -180 AND 180)
);
CREATE TABLE IF NOT EXISTS Organizations (
    OrganizationID     INTEGER PRIMARY KEY AUTOINCREMENT,
    OrganizationTypeID INTEGER NOT NULL REFERENCES OrganizationTypes(OrganizationTypeID),
    AddressID          INTEGER NOT NULL REFERENCES Addresses(AddressID),
    OrganizationName   TEXT NOT NULL,
    ContactPerson      TEXT NOT NULL,
    Phone              TEXT NOT NULL,
    Email              TEXT,
    IsActive           INTEGER NOT NULL DEFAULT 1 CHECK (IsActive IN (0, 1))
);
CREATE TABLE IF NOT EXISTS Users (
    UserID         INTEGER PRIMARY KEY AUTOINCREMENT,
    RoleID         INTEGER NOT NULL REFERENCES Roles(RoleID),
    OrganizationID INTEGER REFERENCES Organizations(OrganizationID),
    FullName       TEXT NOT NULL,
    Email          TEXT NOT NULL CONSTRAINT UQ_Users_Email UNIQUE,
    PasswordHash   TEXT NOT NULL,
    IsActive       INTEGER NOT NULL DEFAULT 1 CHECK (IsActive IN (0, 1)),
    CreatedAt      TIMESTAMP NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS DonationStatuses (
    DonationStatusID INTEGER PRIMARY KEY AUTOINCREMENT,
    StatusName       TEXT NOT NULL UNIQUE,
    Description      TEXT
);
CREATE TABLE IF NOT EXISTS FoodCategories (
    FoodCategoryID INTEGER PRIMARY KEY AUTOINCREMENT,
    CategoryName   TEXT NOT NULL UNIQUE,
    Description    TEXT
);
CREATE TABLE IF NOT EXISTS UnitsOfMeasure (
    UnitID     INTEGER PRIMARY KEY AUTOINCREMENT,
    UnitName   TEXT NOT NULL UNIQUE,
    UnitSymbol TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS Donations (
    DonationID       INTEGER PRIMARY KEY AUTOINCREMENT,
    OrganizationID   INTEGER NOT NULL REFERENCES Organizations(OrganizationID),
    CreatedByUserID  INTEGER NOT NULL REFERENCES Users(UserID),
    DonationStatusID INTEGER NOT NULL REFERENCES DonationStatuses(DonationStatusID),
    CreatedAt        TIMESTAMP NOT NULL DEFAULT (datetime('now')),
    AvailableFrom    TIMESTAMP NOT NULL,
    Notes            TEXT
);
CREATE TABLE IF NOT EXISTS DonationItems (
    DonationItemID      INTEGER PRIMARY KEY AUTOINCREMENT,
    DonationID          INTEGER NOT NULL REFERENCES Donations(DonationID),
    FoodCategoryID      INTEGER NOT NULL REFERENCES FoodCategories(FoodCategoryID),
    UnitID              INTEGER NOT NULL REFERENCES UnitsOfMeasure(UnitID),
    ItemName            TEXT NOT NULL,
    Quantity            REAL NOT NULL CONSTRAINT CK_DonationItems_Quantity CHECK (Quantity > 0),
    RemainingQuantity   REAL NOT NULL,
    ExpiryAt            TIMESTAMP NOT NULL,
    StorageInstructions TEXT,
    IsFoodSafe          INTEGER NOT NULL DEFAULT 1 CHECK (IsFoodSafe IN (0, 1)),
    CONSTRAINT CK_DonationItems_Remaining CHECK (RemainingQuantity >= 0 AND RemainingQuantity <= Quantity)
);
CREATE TABLE IF NOT EXISTS RequestStatuses (
    RequestStatusID INTEGER PRIMARY KEY AUTOINCREMENT,
    StatusName      TEXT NOT NULL UNIQUE,
    Description     TEXT
);
CREATE TABLE IF NOT EXISTS FoodRequests (
    RequestID         INTEGER PRIMARY KEY AUTOINCREMENT,
    OrganizationID    INTEGER NOT NULL REFERENCES Organizations(OrganizationID),
    RequestedByUserID INTEGER NOT NULL REFERENCES Users(UserID),
    RequestStatusID   INTEGER NOT NULL REFERENCES RequestStatuses(RequestStatusID),
    CreatedAt         TIMESTAMP NOT NULL DEFAULT (datetime('now')),
    NeededBy          TIMESTAMP,
    PriorityLevel     INTEGER NOT NULL CONSTRAINT CK_FoodRequests_Priority CHECK (PriorityLevel BETWEEN 1 AND 3),
    Notes             TEXT
);
CREATE TABLE IF NOT EXISTS RequestItems (
    RequestItemID     INTEGER PRIMARY KEY AUTOINCREMENT,
    RequestID         INTEGER NOT NULL REFERENCES FoodRequests(RequestID),
    FoodCategoryID    INTEGER NOT NULL REFERENCES FoodCategories(FoodCategoryID),
    UnitID            INTEGER NOT NULL REFERENCES UnitsOfMeasure(UnitID),
    ItemName          TEXT NOT NULL,
    RequestedQuantity REAL NOT NULL CONSTRAINT CK_RequestItems_Quantity CHECK (RequestedQuantity > 0)
);
CREATE TABLE IF NOT EXISTS AllocationStatuses (
    AllocationStatusID INTEGER PRIMARY KEY AUTOINCREMENT,
    StatusName         TEXT NOT NULL UNIQUE,
    Description        TEXT
);
CREATE TABLE IF NOT EXISTS Allocations (
    AllocationID       INTEGER PRIMARY KEY AUTOINCREMENT,
    DonationItemID     INTEGER NOT NULL REFERENCES DonationItems(DonationItemID),
    RequestItemID      INTEGER NOT NULL REFERENCES RequestItems(RequestItemID),
    AllocationStatusID INTEGER NOT NULL REFERENCES AllocationStatuses(AllocationStatusID),
    AllocatedQuantity  REAL NOT NULL CONSTRAINT CK_Allocations_Quantity CHECK (AllocatedQuantity > 0),
    AllocatedAt        TIMESTAMP NOT NULL DEFAULT (datetime('now')),
    Notes              TEXT
);
CREATE TABLE IF NOT EXISTS DeliveryStatuses (
    DeliveryStatusID INTEGER PRIMARY KEY AUTOINCREMENT,
    StatusName       TEXT NOT NULL UNIQUE,
    Description      TEXT
);
CREATE TABLE IF NOT EXISTS Deliveries (
    DeliveryID              INTEGER PRIMARY KEY AUTOINCREMENT,
    AssignedVolunteerUserID INTEGER REFERENCES Users(UserID),
    DeliveryStatusID        INTEGER NOT NULL REFERENCES DeliveryStatuses(DeliveryStatusID),
    PickupAddressID         INTEGER NOT NULL REFERENCES Addresses(AddressID),
    DropoffAddressID        INTEGER NOT NULL REFERENCES Addresses(AddressID),
    ScheduledAt             TIMESTAMP NOT NULL,
    PickedUpAt              TIMESTAMP,
    DeliveredAt             TIMESTAMP,
    Notes                   TEXT,
    CONSTRAINT CK_Deliveries_Times CHECK (DeliveredAt IS NULL OR PickedUpAt IS NULL OR DeliveredAt >= PickedUpAt)
);
CREATE TABLE IF NOT EXISTS DeliveryItems (
    DeliveryItemID    INTEGER PRIMARY KEY AUTOINCREMENT,
    DeliveryID        INTEGER NOT NULL REFERENCES Deliveries(DeliveryID),
    AllocationID      INTEGER NOT NULL REFERENCES Allocations(AllocationID),
    QuantityToDeliver REAL NOT NULL CONSTRAINT CK_DeliveryItems_ToDeliver CHECK (QuantityToDeliver > 0),
    QuantityDelivered REAL NOT NULL DEFAULT 0,
    CONSTRAINT CK_DeliveryItems_Delivered CHECK (QuantityDelivered >= 0 AND QuantityDelivered <= QuantityToDeliver)
);
CREATE TABLE IF NOT EXISTS StatusHistory (
    StatusHistoryID INTEGER PRIMARY KEY AUTOINCREMENT,
    ChangedByUserID INTEGER NOT NULL REFERENCES Users(UserID),
    EntityType      TEXT NOT NULL CONSTRAINT CK_StatusHistory_EntityType
                         CHECK (EntityType IN ('Donation', 'Request', 'Allocation', 'Delivery')),
    EntityID        INTEGER NOT NULL,
    OldStatus       TEXT,
    NewStatus       TEXT NOT NULL,
    ChangedAt       TIMESTAMP NOT NULL DEFAULT (datetime('now')),
    Notes           TEXT
);

CREATE INDEX IF NOT EXISTS IX_Donations_OrganizationID ON Donations (OrganizationID);
CREATE INDEX IF NOT EXISTS IX_Donations_DonationStatusID ON Donations (DonationStatusID);
CREATE INDEX IF NOT EXISTS IX_DonationItems_DonationID ON DonationItems (DonationID);
CREATE INDEX IF NOT EXISTS IX_DonationItems_FoodCategoryID_UnitID_ExpiryAt ON DonationItems (FoodCategoryID, UnitID, ExpiryAt);
CREATE INDEX IF NOT EXISTS IX_FoodRequests_OrganizationID ON FoodRequests (OrganizationID);
CREATE INDEX IF NOT EXISTS IX_FoodRequests_RequestStatusID ON FoodRequests (RequestStatusID);
CREATE INDEX IF NOT EXISTS IX_RequestItems_RequestID ON RequestItems (RequestID);
CREATE INDEX IF NOT EXISTS IX_Allocations_DonationItemID ON Allocations (DonationItemID);
CREATE INDEX IF NOT EXISTS IX_Allocations_RequestItemID ON Allocations (RequestItemID);
CREATE INDEX IF NOT EXISTS IX_Deliveries_AssignedVolunteerUserID ON Deliveries (AssignedVolunteerUserID);
CREATE INDEX IF NOT EXISTS IX_Deliveries_DeliveryStatusID ON Deliveries (DeliveryStatusID);
CREATE INDEX IF NOT EXISTS IX_DeliveryItems_AllocationID ON DeliveryItems (AllocationID);
CREATE INDEX IF NOT EXISTS IX_StatusHistory_EntityType_EntityID ON StatusHistory (EntityType, EntityID);
CREATE UNIQUE INDEX IF NOT EXISTS UX_DeliveryItems_Delivery_Allocation ON DeliveryItems (DeliveryID, AllocationID);

-- Lookup data
INSERT OR IGNORE INTO Roles (RoleName, Description) VALUES
 ('Administrator', 'Manages the whole system through the dashboard'),
 ('Volunteer',     'Transports allocated food');
INSERT OR IGNORE INTO OrganizationTypes (TypeName, Description) VALUES
 ('Donor',   'Restaurant, supermarket, bakery or supplier with surplus food'),
 ('Charity', 'Charitable association, food bank or community organization');
INSERT OR IGNORE INTO DonationStatuses (StatusName, Description) VALUES
 ('Available',          'Nothing allocated yet'),
 ('PartiallyAllocated', 'Some items are allocated'),
 ('FullyAllocated',     'Everything is allocated'),
 ('Cancelled',          'Donation withdrawn');
INSERT OR IGNORE INTO RequestStatuses (StatusName, Description) VALUES
 ('Pending',            'Nothing allocated yet'),
 ('PartiallyFulfilled', 'Some quantities are allocated'),
 ('Fulfilled',          'All requested quantities are allocated'),
 ('Cancelled',          'Request withdrawn');
INSERT OR IGNORE INTO AllocationStatuses (StatusName, Description) VALUES
 ('Reserved',  'Food is set aside for the request'),
 ('Delivered', 'Everything allocated has arrived'),
 ('Cancelled', 'Allocation cancelled; quantity returned to the donation item');
INSERT OR IGNORE INTO DeliveryStatuses (StatusName, Description) VALUES
 ('Scheduled', 'Planned, waiting for pickup'),
 ('PickedUp',  'Food collected from the donor'),
 ('Delivered', 'Food handed to the charity'),
 ('Cancelled', 'Delivery cancelled');
INSERT OR IGNORE INTO FoodCategories (CategoryName) VALUES
 ('Grains'), ('Dairy'), ('Vegetables'), ('Fruits'), ('Canned Food'), ('Meat'), ('Bakery'), ('Prepared Meals');
INSERT OR IGNORE INTO UnitsOfMeasure (UnitName, UnitSymbol) VALUES
 ('Kilogram', 'kg'), ('Gram', 'g'), ('Liter', 'L'), ('Box', 'box'), ('Piece', 'pcs');

-- Triggers (SQL Server AFTER INSERT, UPDATE -> one SQLite trigger per event)
CREATE TRIGGER IF NOT EXISTS tr_Allocations_RequestCap_i AFTER INSERT ON Allocations
BEGIN
    SELECT RAISE(ABORT, 'Allocations would exceed the requested quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(a.AllocatedQuantity), 0), 2)
           FROM Allocations a JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE a.RequestItemID = NEW.RequestItemID AND s.StatusName <> 'Cancelled')
          > (SELECT RequestedQuantity FROM RequestItems WHERE RequestItemID = NEW.RequestItemID);
END;
CREATE TRIGGER IF NOT EXISTS tr_Allocations_RequestCap_u AFTER UPDATE ON Allocations
BEGIN
    SELECT RAISE(ABORT, 'Allocations would exceed the requested quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(a.AllocatedQuantity), 0), 2)
           FROM Allocations a JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE a.RequestItemID = NEW.RequestItemID AND s.StatusName <> 'Cancelled')
          > (SELECT RequestedQuantity FROM RequestItems WHERE RequestItemID = NEW.RequestItemID);
END;

CREATE TRIGGER IF NOT EXISTS tr_Allocations_DonationCap_i AFTER INSERT ON Allocations
BEGIN
    SELECT RAISE(ABORT, 'Allocations would exceed the donated quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(a.AllocatedQuantity), 0), 2)
           FROM Allocations a JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE a.DonationItemID = NEW.DonationItemID AND s.StatusName <> 'Cancelled')
          > (SELECT Quantity FROM DonationItems WHERE DonationItemID = NEW.DonationItemID);
END;
CREATE TRIGGER IF NOT EXISTS tr_Allocations_DonationCap_u AFTER UPDATE ON Allocations
BEGIN
    SELECT RAISE(ABORT, 'Allocations would exceed the donated quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(a.AllocatedQuantity), 0), 2)
           FROM Allocations a JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE a.DonationItemID = NEW.DonationItemID AND s.StatusName <> 'Cancelled')
          > (SELECT Quantity FROM DonationItems WHERE DonationItemID = NEW.DonationItemID);
END;

CREATE TRIGGER IF NOT EXISTS tr_DeliveryItems_AllocationCap_i AFTER INSERT ON DeliveryItems
BEGIN
    SELECT RAISE(ABORT, 'Delivery quantities would exceed the allocated quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(CASE WHEN ds.StatusName = 'Delivered'
                                         THEN di.QuantityDelivered ELSE di.QuantityToDeliver END), 0), 2)
           FROM DeliveryItems di
           JOIN Deliveries d ON d.DeliveryID = di.DeliveryID
           JOIN DeliveryStatuses ds ON ds.DeliveryStatusID = d.DeliveryStatusID
           WHERE di.AllocationID = NEW.AllocationID AND ds.StatusName <> 'Cancelled')
          > (SELECT AllocatedQuantity FROM Allocations WHERE AllocationID = NEW.AllocationID);
END;
CREATE TRIGGER IF NOT EXISTS tr_DeliveryItems_AllocationCap_u AFTER UPDATE ON DeliveryItems
BEGIN
    SELECT RAISE(ABORT, 'Delivery quantities would exceed the allocated quantity.')
    WHERE (SELECT ROUND(IFNULL(SUM(CASE WHEN ds.StatusName = 'Delivered'
                                         THEN di.QuantityDelivered ELSE di.QuantityToDeliver END), 0), 2)
           FROM DeliveryItems di
           JOIN Deliveries d ON d.DeliveryID = di.DeliveryID
           JOIN DeliveryStatuses ds ON ds.DeliveryStatusID = d.DeliveryStatusID
           WHERE di.AllocationID = NEW.AllocationID AND ds.StatusName <> 'Cancelled')
          > (SELECT AllocatedQuantity FROM Allocations WHERE AllocationID = NEW.AllocationID);
END;

CREATE TRIGGER IF NOT EXISTS tr_DonationItems_Protect AFTER UPDATE ON DonationItems
WHEN NEW.Quantity <> OLD.Quantity OR NEW.UnitID <> OLD.UnitID
  OR NEW.FoodCategoryID <> OLD.FoodCategoryID OR NEW.DonationID <> OLD.DonationID
BEGIN
    SELECT RAISE(ABORT, 'This donation item is allocated and cannot be changed.')
    WHERE EXISTS (SELECT 1 FROM Allocations a
                  JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                  WHERE a.DonationItemID = NEW.DonationItemID AND s.StatusName <> 'Cancelled');
END;

CREATE TRIGGER IF NOT EXISTS tr_RequestItems_Protect AFTER UPDATE ON RequestItems
WHEN NEW.RequestedQuantity <> OLD.RequestedQuantity OR NEW.UnitID <> OLD.UnitID
  OR NEW.FoodCategoryID <> OLD.FoodCategoryID OR NEW.RequestID <> OLD.RequestID
BEGIN
    SELECT RAISE(ABORT, 'This request item is allocated and cannot be changed.')
    WHERE EXISTS (SELECT 1 FROM Allocations a
                  JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
                  WHERE a.RequestItemID = NEW.RequestItemID AND s.StatusName <> 'Cancelled');
END;

CREATE VIEW IF NOT EXISTS vw_MatchCandidates AS
SELECT ri.RequestItemID, r.RequestID, ch.OrganizationName AS Charity, r.PriorityLevel, r.NeededBy,
       di.DonationItemID, d.DonationID, donor.OrganizationName AS Donor, di.ItemName, di.ExpiryAt,
       di.RemainingQuantity, ri.RequestedQuantity - IFNULL(x.Allocated, 0) AS StillNeeded, u.UnitSymbol
FROM RequestItems ri
JOIN FoodRequests r      ON r.RequestID = ri.RequestID
JOIN RequestStatuses rs  ON rs.RequestStatusID = r.RequestStatusID
JOIN Organizations ch    ON ch.OrganizationID = r.OrganizationID
JOIN DonationItems di    ON di.FoodCategoryID = ri.FoodCategoryID AND di.UnitID = ri.UnitID
JOIN Donations d         ON d.DonationID = di.DonationID
JOIN DonationStatuses ds ON ds.DonationStatusID = d.DonationStatusID
JOIN Organizations donor ON donor.OrganizationID = d.OrganizationID
JOIN UnitsOfMeasure u    ON u.UnitID = di.UnitID
LEFT JOIN (SELECT a.RequestItemID, ROUND(SUM(a.AllocatedQuantity), 2) AS Allocated
           FROM Allocations a
           JOIN AllocationStatuses s ON s.AllocationStatusID = a.AllocationStatusID
           WHERE s.StatusName <> 'Cancelled'
           GROUP BY a.RequestItemID) x ON x.RequestItemID = ri.RequestItemID
WHERE rs.StatusName <> 'Cancelled' AND ds.StatusName <> 'Cancelled'
  AND ch.IsActive = 1 AND donor.IsActive = 1
  AND di.IsFoodSafe = 1 AND di.ExpiryAt > datetime('now')
  AND di.RemainingQuantity > 0 AND ri.RequestedQuantity > IFNULL(x.Allocated, 0);
