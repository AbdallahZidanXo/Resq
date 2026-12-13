import secrets
import sys
from datetime import timedelta
from decimal import Decimal

from werkzeug.security import generate_password_hash

from db import call, get_connection, utc_now

conn = get_connection()
c = conn.cursor()
now = utc_now()

admin = c.execute("""SELECT u.UserID FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
                     WHERE r.RoleName = 'Administrator' AND u.IsActive = 1 LIMIT 1""").fetchval()
if not admin:
    sys.exit("Create an admin first: python creaye_admin.py")
if c.execute("SELECT COUNT(*) FROM Organizations").fetchval() and "--force" not in sys.argv:
    sys.exit("Organizations already exist. Use --force to add demo data anyway.")

cat = {n: i for i, n in c.execute("SELECT FoodCategoryID, CategoryName FROM FoodCategories").fetchall()}
unit = {n: i for i, n in c.execute("SELECT UnitID, UnitSymbol FROM UnitsOfMeasure").fetchall()}
otype = {n: i for i, n in c.execute("SELECT OrganizationTypeID, TypeName FROM OrganizationTypes").fetchall()}


def org(kind, name, contact, phone, street, city, gov):
    a = c.execute("INSERT INTO Addresses (Street, City, Governorate) VALUES (?,?,?)",
                  street, city, gov).lastrowid
    return c.execute("""INSERT INTO Organizations (OrganizationTypeID, AddressID, OrganizationName, ContactPerson, Phone)
                        VALUES (?,?,?,?,?)""",
                     otype[kind], a, name, contact, phone).lastrowid


donors = [org("Donor", *x) for x in [
    ("Al-Amal Bakery", "Mona Samir", "01011110001", "12 Tahrir St", "Dokki", "Giza"),
    ("Fresh Market Supermarket", "Hossam Adel", "01011110002", "45 Nile Corniche", "Maadi", "Cairo"),
    ("Sea Breeze Restaurant", "Karim Nabil", "01011110003", "8 Port Said St", "Smouha", "Alexandria"),
    ("Green Farms Supplier", "Yasmin Fathy", "01011110004", "Industrial Zone 2", "6th of October", "Giza")]]
charities = [org("Charity", *x) for x in [
    ("Resala Food Bank", "Omar Khaled", "01022220001", "3 Helwan Rd", "Helwan", "Cairo"),
    ("Orman Association", "Salma Ragab", "01022220002", "20 Pyramids Rd", "Haram", "Giza"),
    ("Hope Community Kitchen", "Tarek Mostafa", "01022220003", "17 Fleming St", "Fleming", "Alexandria")]]

vols = []
for n, e in [("Ahmed Hassan", "ahmed.h@resq.test"), ("Nour El-Din", "nour.e@resq.test"), ("Layla Ibrahim", "layla.i@resq.test")]:
    vols.append(c.execute("""INSERT INTO Users (RoleID, FullName, Email, PasswordHash)
                             SELECT RoleID, ?, ?, ? FROM Roles WHERE RoleName = 'Volunteer'""",
                          n, e, generate_password_hash(secrets.token_hex(16))).lastrowid)


def donation(org_id, days_ago, items):
    did = call(c, "sp_CreateDonation", OrganizationID=org_id, AvailableFrom=now, UserID=admin)
    for name, category, qty, u, expires_in_hours in items:
        call(c, "sp_AddDonationItem", DonationID=did, FoodCategoryID=cat[category],
                 UnitID=unit[u], ItemName=name, Quantity=Decimal(qty),
                 ExpiryAt=now + timedelta(hours=expires_in_hours), UserID=admin)

    c.execute("UPDATE Donations SET CreatedAt = datetime(CreatedAt, ?) WHERE DonationID = ?", f"-{days_ago} days", did)
    return did


def request_(org_id, priority, needed_in_hours, items):
    rid = call(c, "sp_CreateFoodRequest", OrganizationID=org_id, PriorityLevel=priority,
                   UserID=admin, NeededBy=now + timedelta(hours=needed_in_hours) if needed_in_hours else None)
    ids = [call(c, "sp_AddRequestItem", RequestID=rid, FoodCategoryID=cat[category],
                    UnitID=unit[u], ItemName=name, Quantity=Decimal(qty), UserID=admin)
           for name, category, qty, u in items]
    return rid, ids


d1 = donation(donors[0], 100, [("Baladi bread", "Bakery", "200", "pcs", 30), ("Croissants", "Bakery", "60", "pcs", 20)])
d2 = donation(donors[1], 70, [("Rice", "Grains", "50", "kg", 24 * 90), ("Canned beans", "Canned Food", "30", "box", 24 * 200),
                              ("Milk", "Dairy", "40", "L", 24 * 4)])
d3 = donation(donors[2], 40, [("Cooked meals", "Prepared Meals", "80", "box", 36)])
d4 = donation(donors[3], 15, [("Tomatoes", "Vegetables", "120", "kg", 24 * 5), ("Oranges", "Fruits", "90", "kg", 24 * 7)])
d5 = donation(donors[1], 3, [("Pasta", "Grains", "40", "kg", 24 * 120)])

r1, (r1a, r1b) = request_(charities[0], 1, 30, [("Bread", "Bakery", "150", "pcs"), ("Rice", "Grains", "30", "kg")])
r2, (r2a,) = request_(charities[1], 2, 24 * 3, [("Vegetables", "Vegetables", "100", "kg")])
r3, (r3a, r3b) = request_(charities[2], 1, 40, [("Hot meals", "Prepared Meals", "60", "box"), ("Fresh fruit", "Fruits", "50", "kg")])
r4, (r4a,) = request_(charities[0], 3, None, [("Milk", "Dairy", "25", "L")])


def item_id(donation_id, name):
    return c.execute("SELECT DonationItemID FROM DonationItems WHERE DonationID=? AND ItemName=?", donation_id, name).fetchval()


def allocate(donation_id, name, request_item, qty):
    return call(c, "sp_AllocateFood", DonationItemID=item_id(donation_id, name),
                    RequestItemID=request_item, Quantity=Decimal(qty), UserID=admin)


a1 = allocate(d1, "Baladi bread", r1a, "150")
a2 = allocate(d2, "Rice", r1b, "30")
a3 = allocate(d4, "Tomatoes", r2a, "100")
a4 = allocate(d3, "Cooked meals", r3a, "60")
a5 = allocate(d4, "Oranges", r3b, "30")
allocate(d2, "Milk", r4a, "25")


def delivery(alloc_id, donor_idx, charity_idx, volunteer, hours_from_now, qty, steps, days_back=0):
    pickup = c.execute("SELECT AddressID FROM Organizations WHERE OrganizationID=?", donors[donor_idx]).fetchval()
    drop = c.execute("SELECT AddressID FROM Organizations WHERE OrganizationID=?", charities[charity_idx]).fetchval()
    did = call(c, "sp_CreateDelivery", PickupAddressID=pickup, DropoffAddressID=drop,
                   ScheduledAt=now + timedelta(hours=hours_from_now), UserID=admin, AssignedVolunteerUserID=volunteer)
    call(c, "sp_AddDeliveryItem", DeliveryID=did, AllocationID=alloc_id, Quantity=Decimal(qty), UserID=admin)
    for s in steps:
        call(c, "sp_UpdateDeliveryStatus", DeliveryID=did, NewStatus=s, UserID=admin)
    if days_back:
        shift = f"-{days_back} days"
        c.execute("""UPDATE Deliveries SET ScheduledAt = datetime(ScheduledAt, ?), PickedUpAt = datetime(PickedUpAt, ?),
                     DeliveredAt = datetime(DeliveredAt, ?) WHERE DeliveryID = ?""", shift, shift, shift, did)


delivery(a2, 1, 0, vols[0], -48, "30", ["PickedUp", "Delivered"], days_back=35)
delivery(a3, 3, 1, vols[1], -6, "100", ["PickedUp", "Delivered"])
delivery(a4, 2, 2, vols[2], -1, "60", ["PickedUp"])
delivery(a1, 0, 0, vols[0], 3, "150", [])


conn.commit()
conn.close()
print("Demo data created. Open the dashboard to see it.")
