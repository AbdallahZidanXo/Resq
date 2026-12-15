# ResQ — Food Rescue Admin Dashboard

Admin dashboard for managing surplus food rescue: donations → requests → allocations → deliveries.

Flask talks to **SQLite**. Constraints, triggers and the match view live in `schema.sql`; the former stored procedures live in `procs.py` (same names, same rules). The database file is created automatically on first run.

---

## Stack

- **Backend:** Flask 3 + sqlite3 (standard library)  
- **Database:** SQLite  
- **Auth:** Session-based (Administrator role only)  
- **Frontend:** Jinja2 + Chart.js  

---

## Workflow

```
Donation → Food Request → Allocation → Schedule Delivery → Assign Volunteer → Picked up → Delivered
```

| Step | What happens |
|------|----------------|
| **Donation** | Donor org registers surplus items (qty, unit, expiry) |
| **Request** | Charity requests food with priority and needed-by date |
| **Allocation** | Match available items to open requests (`vw_MatchCandidates` + `sp_AllocateFood` in `procs.py`) |
| **Delivery** | Schedule pickup/dropoff, optional volunteer, track status to Delivered |

---

## Setup

### 1. Database

Nothing to install. On first run the app creates `resq.db` (or the path in `DB_PATH`) from `schema.sql`.

### 2. Python environment

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Configuration

```bash
cp .env.example .env
```

Edit `.env`:

| Variable | Required | Description |
|----------|----------|-------------|
| `DB_PATH` | No | SQLite file path (default `resq.db` next to `app.py`) |
| `SECRET_KEY` | Yes | Long random string for sessions |
| `FLASK_DEBUG` | No | `1` (default) or `0` for production |

### 4. Admin account

```bash
python creaye_admin.py
```

### 5. Optional demo data

```bash
python seed_demo.py
```

### 6. Run

```bash
python app.py
```

Open **http://127.0.0.1:5000**

---

## Project structure

| Path | Role |
|------|------|
| `app.py` | App entry, CSRF, template filters, error handlers |
| `db.py` | SQLite connection, `cursor()`, `act()`, `call()`, friendly errors |
| `procs.py` | Business rules (ported stored procedures) |
| `schema.sql` | Tables, lookup data, triggers, `vw_MatchCandidates` |
| `auth.py` | Login / logout / `login_required` (admin only) |
| `dashboard.py` | Home KPIs, alerts, activity |
| `donations.py` | Create / list / cancel donations |
| `food_requests.py` | Charity requests |
| `allocations.py` | Match & allocate food |
| `deliveries.py` | Schedule deliveries, assign volunteers, status updates |
| `organizations.py` | Donors & charities |
| `volunteers.py` | Volunteer users |
| `history.py` | Status change audit trail |
| `reports.py` | Charts and report queries |
| `templates/` | Jinja2 UI |
| `static/` | CSS, JS, logo |

---

## Security notes

- Only users with role **Administrator** can sign in.
- All POST requests require a CSRF token.
- Never commit `.env` — it is listed in `.gitignore`.
- Use a strong unique `SECRET_KEY` in production.

---

## License

Use and modify as needed for your project or coursework.


https://abdalluhzidan.pythonanywhere.com/
