# AutoRepair Database System

A web application for managing a car repair shop: customers, vehicles, mechanics,
repairs, the services and spare parts used in each repair, and payments.
Built with **PostgreSQL 16**, **Flask** and **Docker Compose**.

## Live demo

| | |
|---|---|
| **Server address** | http://SERVER_IP |
| **Local address**  | http://localhost |

## Test accounts

| Role  | Username | Password   | Permissions |
|-------|----------|------------|-------------|
| admin | `admin`  | `admin123` | Full access: insert, update **and delete** on all tables, manages the catalog (mechanics, services, spare parts) and the user accounts |
| staff | `staff`  | `staff123` | Views everything; can insert and update customers, vehicles, repairs, repair lines (services/parts) and payments. **Cannot delete** anything, cannot change the catalog tables, has no access to user management |

Passwords are stored as **bcrypt hashes** (PostgreSQL `pgcrypto`: `crypt(password, gen_salt('bf'))`).
They are never stored in plain text.

## Run it (one command)

Requirements: Docker with the Compose plugin.

```bash
git clone https://github.com/GITHUB_USER/REPO_NAME.git
cd REPO_NAME
docker compose up
```

Then open **http://localhost** and log in with one of the accounts above.

On first start, PostgreSQL runs the scripts in `db/init/`. They create the tables,
constraints, triggers and view, and load the sample data.
If port 80 is already taken on your machine, use another one: `APP_PORT=8080 docker compose up` → http://localhost:8080

To start again with a clean database: `docker compose down -v && docker compose up`

## Project structure

```
├── docker-compose.yml        # db (PostgreSQL 16) + web (Flask/Gunicorn)
├── db/init/
│   ├── 01_schema.sql         # tables, constraints, indexes, triggers, view
│   └── 02_seed.sql           # sample data + test users
├── app/
│   ├── app.py                # Flask app: auth, roles, CRUD
│   ├── templates/            # Jinja2 HTML pages
│   ├── static/style.css
│   ├── requirements.txt
│   └── Dockerfile
└── deploy/
    └── setup-server.sh       # one-time setup script for an Ubuntu cloud VM
```

## Database

The schema follows the ER diagram:

| Table | Description |
|---|---|
| `customer` | Customers |
| `vehicle` | Vehicles (customer 1–N vehicle) |
| `mechanic` | Mechanics |
| `repair` | Repairs (vehicle 1–N repair, mechanic 1–N repair) |
| `payment` | Payments (repair 1–N payment) |
| `service` | Service catalog |
| `spare_part` | Spare part catalog with stock |
| `repair_service` | Services used in a repair (M–N, composite PK) |
| `repair_part` | Spare parts used in a repair (M–N, composite PK) |
| `app_user` | Web application users and roles (for authentication, not part of the ER diagram) |

Business rules in the database:
- `repair.total_cost` is recalculated automatically by a trigger:
  the sum of the service prices plus quantity × unit price for each part.
- When a service or part is added without a price, the current catalog price is copied in.
  Later catalog price changes do not affect old repairs.
- Adding a part to a repair reduces its stock, and removing it puts the stock back.
  If there is not enough stock, the operation is rejected.
- The `v_repair_summary` view shows the paid and remaining amount for each repair.
- Foreign keys use `ON DELETE RESTRICT`, so a customer who has vehicles cannot be deleted.

## Insert / Update / Delete in the web app

- **Insert**: "+ New …" button on every list page. On a repair's *Details* page you can also add services and parts.
- **Update**: "Edit" button on every row. On the repair page you can change part quantities.
- **Delete**: "Delete" button on every row (admin only). On the repair page you can remove services and parts.

## Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md).
