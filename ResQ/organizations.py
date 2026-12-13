from flask import Blueprint, redirect, render_template, request, url_for

from auth import login_required
from db import act, cursor

bp = Blueprint("organizations", __name__, url_prefix="/organizations")

GOVERNORATES = ["Cairo", "Giza", "Alexandria", "Qalyubia", "Port Said", "Suez", "Ismailia", "Damietta",
                "Dakahlia", "Sharqia", "Gharbia", "Monufia", "Kafr El Sheikh", "Beheira", "Fayoum",
                "Beni Suef", "Minya", "Assiut", "Sohag", "Qena", "Luxor", "Aswan", "Red Sea",
                "New Valley", "Matrouh", "North Sinai", "South Sinai"]


@bp.route("")
@login_required
def index():
    with cursor() as c:
        orgs = c.execute(
            """SELECT o.OrganizationID, o.OrganizationName, t.TypeName, o.ContactPerson, o.Phone, o.Email,
                      a.Street, a.City, a.Governorate, o.IsActive
               FROM Organizations o
               JOIN OrganizationTypes t ON t.OrganizationTypeID = o.OrganizationTypeID
               JOIN Addresses a ON a.AddressID = o.AddressID
               ORDER BY o.IsActive DESC, o.OrganizationName""").fetchall()
        types = c.execute("SELECT OrganizationTypeID, TypeName FROM OrganizationTypes").fetchall()
    return render_template("organizations.html", orgs=orgs, types=types, governorates=GOVERNORATES)


@bp.post("/new")
@login_required
def create():
    f = request.form

    def work(c):
        address_id = c.execute(
            "INSERT INTO Addresses (Street, City, Governorate) VALUES (?, ?, ?)",
            f["street"].strip(), f["city"].strip(), f["governorate"].strip()).lastrowid
        c.execute(
            """INSERT INTO Organizations (OrganizationTypeID, AddressID, OrganizationName, ContactPerson, Phone, Email)
               VALUES (?, ?, ?, ?, ?, ?)""",
            int(f["type_id"]), address_id, f["name"].strip(), f["contact"].strip(), f["phone"].strip(),
            f.get("email", "").strip() or None)

    act(work, "Organization added.")
    return redirect(url_for("organizations.index"))


@bp.post("/<int:org_id>/toggle")
@login_required
def toggle(org_id):
    act(lambda c: c.execute("UPDATE Organizations SET IsActive = 1 - IsActive WHERE OrganizationID = ?", org_id),
        "Organization status updated.")
    return redirect(url_for("organizations.index"))
