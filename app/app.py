"""AutoRepair Management System - Flask web application.

Roles
-----
admin : full access - insert / update / delete on every table + user management
staff : view everything; insert / update customers, vehicles, repairs, repair
        lines and payments; catalog tables (mechanics, services, spare parts)
        are read-only; cannot delete anything.
"""
import os
import secrets
from decimal import Decimal, InvalidOperation
from functools import wraps

import psycopg
from psycopg import errors, sql
from psycopg.rows import dict_row
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://autorepair:autorepair_pass@localhost:5432/autorepair")


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    if "db" not in g:
        g.db = psycopg.connect(DATABASE_URL, row_factory=dict_row,
                               options="-c search_path=autorepair,public")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query(q, params=(), one=False):
    db = get_db()
    with db.cursor() as cur:
        cur.execute(q, params)
        rows = cur.fetchall() if cur.description else []
    db.commit()
    if one:
        return rows[0] if rows else None
    return rows


def execute(q, params=()):
    """Run a write statement. Returns True on success, flashes an error otherwise."""
    db = get_db()
    try:
        with db.cursor() as cur:
            cur.execute(q, params)
        db.commit()
        return True
    except psycopg.Error as e:
        db.rollback()
        flash(friendly_error(e), "error")
        return False


def friendly_error(e):
    constraint = getattr(e.diag, "constraint_name", "") or ""
    if isinstance(e, errors.ForeignKeyViolation):
        return ("This record is linked to other records, so it cannot be deleted "
                "(or it refers to a record that does not exist).")
    if isinstance(e, errors.UniqueViolation):
        return "A record with the same unique value already exists."
    if isinstance(e, errors.CheckViolation):
        if "stock_quantity" in constraint:
            return "Not enough spare parts in stock."
        return f"A value is outside the allowed range ({constraint})."
    if isinstance(e, errors.NotNullViolation):
        return "A required field is missing."
    return f"Database error: {e.diag.message_primary or e}"


# ---------------------------------------------------------------------------
# CSRF protection
# ---------------------------------------------------------------------------
def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(16)
    return session["csrf_token"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def csrf_protect():
    if request.method == "POST":
        token = session.get("csrf_token")
        if not token or token != request.form.get("csrf_token"):
            abort(400, "Invalid or missing CSRF token. Please reload the page.")


# ---------------------------------------------------------------------------
# Authentication / authorization
# ---------------------------------------------------------------------------
def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*args, **kwargs):
        if session.get("role") != "admin":
            abort(403)
        return f(*args, **kwargs)
    return wrapper


def is_admin():
    return session.get("role") == "admin"


def can_edit(entity):
    return is_admin() or entity.get("staff_edit", False)


app.jinja_env.globals.update(is_admin=is_admin, can_edit=can_edit)


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = query(
            "SELECT user_id, username, role FROM app_user "
            "WHERE username = %s AND password_hash = crypt(%s, password_hash)",
            (username, password), one=True)
        if user:
            session.clear()
            session.update(user_id=user["user_id"], username=user["username"], role=user["role"])
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("dashboard"))
        flash("Invalid username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", code=403,
                           message="You do not have permission to do this. (admin only)"), 403


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="Page not found."), 404


@app.errorhandler(400)
def bad_request(e):
    return render_template("error.html", code=400, message=e.description), 400


# ---------------------------------------------------------------------------
# Entity configuration (drives the generic list / form / CRUD pages)
# ---------------------------------------------------------------------------
def F(name, label, type="text", required=False, options=None, fk=None, step=None):
    return dict(name=name, label=label, type=type, required=required,
                options=options, fk=fk, step=step)


REPAIR_STATUSES = ["pending", "in_progress", "completed", "cancelled"]
PAYMENT_METHODS = ["cash", "credit_card", "debit_card", "bank_transfer"]

FK_CUSTOMER = "SELECT customer_id AS value, name || ' (' || phone || ')' AS label FROM customer ORDER BY name"
FK_VEHICLE = ("SELECT v.vehicle_id AS value, v.plate_number || ' - ' || v.brand || ' ' || v.model "
              "|| ' (' || c.name || ')' AS label FROM vehicle v JOIN customer c USING (customer_id) "
              "ORDER BY v.plate_number")
FK_MECHANIC = ("SELECT mechanic_id AS value, name || COALESCE(' - ' || specialization, '') AS label "
               "FROM mechanic ORDER BY name")
FK_REPAIR = ("SELECT r.repair_id AS value, '#' || r.repair_id || ' - ' || v.plate_number || ' - ' "
             "|| r.repair_date || ' (' || r.total_cost || ' TL)' AS label FROM repair r "
             "JOIN vehicle v USING (vehicle_id) ORDER BY r.repair_id DESC")

ENTITIES = {
    "customers": dict(
        table="customer", pk="customer_id", title="Customers", singular="Customer", staff_edit=True,
        list_sql="""SELECT c.*, COUNT(v.vehicle_id) AS vehicle_count FROM customer c
                    LEFT JOIN vehicle v USING (customer_id)
                    GROUP BY c.customer_id ORDER BY c.customer_id""",
        columns=[("customer_id", "ID"), ("name", "Name"), ("phone", "Phone"),
                 ("email", "Email"), ("vehicle_count", "Vehicles")],
        fields=[F("name", "Name", required=True), F("phone", "Phone", required=True),
                F("email", "Email", type="email")]),
    "vehicles": dict(
        table="vehicle", pk="vehicle_id", title="Vehicles", singular="Vehicle", staff_edit=True,
        list_sql="""SELECT v.*, c.name AS owner FROM vehicle v JOIN customer c USING (customer_id)
                    ORDER BY v.vehicle_id""",
        columns=[("vehicle_id", "ID"), ("plate_number", "Plate"), ("brand", "Brand"),
                 ("model", "Model"), ("production_year", "Year"), ("owner", "Owner")],
        fields=[F("plate_number", "Plate number", required=True), F("brand", "Brand", required=True),
                F("model", "Model", required=True), F("production_year", "Production year", type="int"),
                F("customer_id", "Owner (customer)", type="fk", required=True, fk=FK_CUSTOMER)]),
    "mechanics": dict(
        table="mechanic", pk="mechanic_id", title="Mechanics", singular="Mechanic", staff_edit=False,
        list_sql="""SELECT m.*, COUNT(r.repair_id) AS repair_count FROM mechanic m
                    LEFT JOIN repair r USING (mechanic_id) GROUP BY m.mechanic_id ORDER BY m.mechanic_id""",
        columns=[("mechanic_id", "ID"), ("name", "Name"), ("phone", "Phone"),
                 ("specialization", "Specialization"), ("hire_date", "Hire date"), ("repair_count", "Repairs")],
        fields=[F("name", "Name", required=True), F("phone", "Phone"),
                F("specialization", "Specialization"), F("hire_date", "Hire date", type="date", required=True)]),
    "services": dict(
        table="service", pk="service_id", title="Services", singular="Service", staff_edit=False,
        list_sql="SELECT * FROM service ORDER BY service_id",
        columns=[("service_id", "ID"), ("service_name", "Service"), ("description", "Description"),
                 ("service_cost", "Cost (TL)")],
        fields=[F("service_name", "Service name", required=True), F("description", "Description", type="textarea"),
                F("service_cost", "Cost (TL)", type="numeric", required=True, step="0.01")]),
    "parts": dict(
        table="spare_part", pk="part_id", title="Spare Parts", singular="Spare Part", staff_edit=False,
        list_sql="SELECT * FROM spare_part ORDER BY part_id",
        columns=[("part_id", "ID"), ("part_name", "Part"), ("brand", "Brand"),
                 ("stock_quantity", "Stock"), ("unit_price", "Unit price (TL)")],
        fields=[F("part_name", "Part name", required=True), F("brand", "Brand"),
                F("stock_quantity", "Stock quantity", type="int", required=True),
                F("unit_price", "Unit price (TL)", type="numeric", required=True, step="0.01")]),
    "repairs": dict(
        table="repair", pk="repair_id", title="Repairs", singular="Repair", staff_edit=True, detail=True,
        list_sql="SELECT * FROM v_repair_summary ORDER BY repair_id DESC",
        columns=[("repair_id", "ID"), ("repair_date", "Date"), ("plate_number", "Plate"),
                 ("customer_name", "Customer"), ("mechanic_name", "Mechanic"), ("status", "Status"),
                 ("total_cost", "Total (TL)"), ("remaining_amount", "Remaining (TL)")],
        fields=[F("repair_date", "Repair date", type="date", required=True),
                F("vehicle_id", "Vehicle", type="fk", required=True, fk=FK_VEHICLE),
                F("mechanic_id", "Mechanic", type="fk", fk=FK_MECHANIC),
                F("status", "Status", type="select", required=True, options=REPAIR_STATUSES),
                F("description", "Description", type="textarea")]),
    "payments": dict(
        table="payment", pk="payment_id", title="Payments", singular="Payment", staff_edit=True,
        list_sql="""SELECT p.*, v.plate_number, c.name AS customer_name FROM payment p
                    JOIN repair r USING (repair_id) JOIN vehicle v USING (vehicle_id)
                    JOIN customer c USING (customer_id) ORDER BY p.payment_id DESC""",
        columns=[("payment_id", "ID"), ("payment_date", "Date"), ("repair_id", "Repair #"),
                 ("plate_number", "Plate"), ("customer_name", "Customer"), ("method", "Method"),
                 ("amount", "Amount (TL)")],
        fields=[F("repair_id", "Repair", type="fk", required=True, fk=FK_REPAIR),
                F("payment_date", "Payment date", type="date", required=True),
                F("amount", "Amount (TL)", type="numeric", required=True, step="0.01"),
                F("method", "Method", type="select", required=True, options=PAYMENT_METHODS)]),
}
app.jinja_env.globals["ENTITIES"] = ENTITIES


def get_entity(name):
    entity = ENTITIES.get(name)
    if entity is None:
        abort(404)
    return entity


def parse_form(fields):
    """Convert submitted form values into Python values; raises ValueError on bad input."""
    values = {}
    for f in fields:
        raw = request.form.get(f["name"], "").strip()
        if raw == "":
            if f["required"]:
                raise ValueError(f"'{f['label']}' is required.")
            values[f["name"]] = None
            continue
        try:
            if f["type"] in ("int", "fk"):
                values[f["name"]] = int(raw)
            elif f["type"] == "numeric":
                values[f["name"]] = Decimal(raw)
            else:
                values[f["name"]] = raw
        except (ValueError, InvalidOperation):
            raise ValueError(f"'{f['label']}' has an invalid value.")
        if f["type"] == "select" and raw not in f["options"]:
            raise ValueError(f"'{f['label']}' has an invalid value.")
    return values


def fk_options(fields):
    return {f["name"]: query(f["fk"]) for f in fields if f["type"] == "fk"}


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@app.route("/")
@login_required
def dashboard():
    stats = query("""SELECT
        (SELECT COUNT(*) FROM customer) AS customers,
        (SELECT COUNT(*) FROM vehicle)  AS vehicles,
        (SELECT COUNT(*) FROM repair WHERE status IN ('pending','in_progress')) AS open_repairs,
        (SELECT COALESCE(SUM(remaining_amount),0) FROM v_repair_summary WHERE status <> 'cancelled') AS receivable
        """, one=True)
    recent = query("SELECT * FROM v_repair_summary ORDER BY repair_date DESC, repair_id DESC LIMIT 5")
    low_stock = query("SELECT * FROM spare_part WHERE stock_quantity < 5 ORDER BY stock_quantity")
    return render_template("dashboard.html", stats=stats, recent=recent, low_stock=low_stock)


# ---------------------------------------------------------------------------
# Generic CRUD
# ---------------------------------------------------------------------------
@app.route("/<name>")
@login_required
def entity_list(name):
    entity = get_entity(name)
    return render_template("list.html", name=name, entity=entity, rows=query(entity["list_sql"]))


@app.route("/<name>/new", methods=["GET", "POST"])
@login_required
def entity_new(name):
    entity = get_entity(name)
    if not can_edit(entity):
        abort(403)
    row = {}
    if request.method == "POST":
        try:
            values = parse_form(entity["fields"])
        except ValueError as e:
            flash(str(e), "error")
            values = None
        if values is not None:
            cols = list(values)
            q = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                sql.Identifier(entity["table"]),
                sql.SQL(", ").join(map(sql.Identifier, cols)),
                sql.SQL(", ").join(sql.Placeholder() * len(cols)))
            if execute(q, [values[c] for c in cols]):
                flash(f"{entity['singular']} added.", "success")
                return redirect(url_for("entity_list", name=name))
        row = request.form
    return render_template("form.html", name=name, entity=entity, row=row,
                           options=fk_options(entity["fields"]), mode="new")


@app.route("/<name>/<int:pk>/edit", methods=["GET", "POST"])
@login_required
def entity_edit(name, pk):
    entity = get_entity(name)
    if not can_edit(entity):
        abort(403)
    select = sql.SQL("SELECT * FROM {} WHERE {} = %s").format(
        sql.Identifier(entity["table"]), sql.Identifier(entity["pk"]))
    row = query(select, (pk,), one=True)
    if row is None:
        abort(404)
    if request.method == "POST":
        try:
            values = parse_form(entity["fields"])
        except ValueError as e:
            flash(str(e), "error")
            values = None
        if values is not None:
            cols = list(values)
            q = sql.SQL("UPDATE {} SET {} WHERE {} = %s").format(
                sql.Identifier(entity["table"]),
                sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in cols),
                sql.Identifier(entity["pk"]))
            if execute(q, [values[c] for c in cols] + [pk]):
                flash(f"{entity['singular']} #{pk} updated.", "success")
                if entity.get("detail"):
                    return redirect(url_for("repair_detail", pk=pk))
                return redirect(url_for("entity_list", name=name))
        row = request.form
    return render_template("form.html", name=name, entity=entity, row=row, pk=pk,
                           options=fk_options(entity["fields"]), mode="edit")


@app.route("/<name>/<int:pk>/delete", methods=["POST"])
@admin_required
def entity_delete(name, pk):
    entity = get_entity(name)
    q = sql.SQL("DELETE FROM {} WHERE {} = %s").format(
        sql.Identifier(entity["table"]), sql.Identifier(entity["pk"]))
    if execute(q, (pk,)):
        flash(f"{entity['singular']} #{pk} deleted.", "success")
    return redirect(url_for("entity_list", name=name))


# ---------------------------------------------------------------------------
# Repair detail: services & parts used in a repair (M:N tables)
# ---------------------------------------------------------------------------
@app.route("/repairs/<int:pk>")
@login_required
def repair_detail(pk):
    repair = query("""SELECT s.*, r.description, r.vehicle_id, r.mechanic_id
                      FROM v_repair_summary s JOIN repair r USING (repair_id)
                      WHERE s.repair_id = %s""", (pk,), one=True)
    if repair is None:
        abort(404)
    services = query("""SELECT rs.*, s.service_name FROM repair_service rs
                        JOIN service s USING (service_id) WHERE rs.repair_id = %s
                        ORDER BY s.service_name""", (pk,))
    parts = query("""SELECT rp.*, p.part_name, p.brand, rp.quantity * rp.unit_price AS line_total
                     FROM repair_part rp JOIN spare_part p USING (part_id)
                     WHERE rp.repair_id = %s ORDER BY p.part_name""", (pk,))
    payments = query("SELECT * FROM payment WHERE repair_id = %s ORDER BY payment_date", (pk,))
    return render_template(
        "repair_detail.html", repair=repair, services=services, parts=parts, payments=payments,
        all_services=query("SELECT * FROM service ORDER BY service_name"),
        all_parts=query("SELECT * FROM spare_part ORDER BY part_name"))


def _optional_decimal(field):
    raw = request.form.get(field, "").strip()
    return Decimal(raw) if raw else None


@app.route("/repairs/<int:pk>/services", methods=["POST"])
@login_required
def repair_add_service(pk):
    try:
        service_id = int(request.form["service_id"])
        price = _optional_decimal("service_price")
    except (KeyError, ValueError, InvalidOperation):
        flash("Invalid service or price.", "error")
        return redirect(url_for("repair_detail", pk=pk))
    if execute("INSERT INTO repair_service (repair_id, service_id, service_price) VALUES (%s, %s, %s)",
               (pk, service_id, price)):
        flash("Service added to repair.", "success")
    return redirect(url_for("repair_detail", pk=pk))


@app.route("/repairs/<int:pk>/services/<int:service_id>/delete", methods=["POST"])
@admin_required
def repair_remove_service(pk, service_id):
    if execute("DELETE FROM repair_service WHERE repair_id = %s AND service_id = %s", (pk, service_id)):
        flash("Service removed from repair.", "success")
    return redirect(url_for("repair_detail", pk=pk))


@app.route("/repairs/<int:pk>/parts", methods=["POST"])
@login_required
def repair_add_part(pk):
    try:
        part_id = int(request.form["part_id"])
        quantity = int(request.form["quantity"])
        price = _optional_decimal("unit_price")
    except (KeyError, ValueError, InvalidOperation):
        flash("Invalid part, quantity or price.", "error")
        return redirect(url_for("repair_detail", pk=pk))
    # Adding the same part again increases the quantity (stock trigger handles the difference)
    if execute("""INSERT INTO repair_part (repair_id, part_id, quantity, unit_price)
                  VALUES (%s, %s, %s, %s)
                  ON CONFLICT (repair_id, part_id)
                  DO UPDATE SET quantity = repair_part.quantity + EXCLUDED.quantity""",
               (pk, part_id, quantity, price)):
        flash("Part added to repair (stock updated).", "success")
    return redirect(url_for("repair_detail", pk=pk))


@app.route("/repairs/<int:pk>/parts/<int:part_id>/update", methods=["POST"])
@login_required
def repair_update_part(pk, part_id):
    try:
        quantity = int(request.form["quantity"])
    except (KeyError, ValueError):
        flash("Invalid quantity.", "error")
        return redirect(url_for("repair_detail", pk=pk))
    if execute("UPDATE repair_part SET quantity = %s WHERE repair_id = %s AND part_id = %s",
               (quantity, pk, part_id)):
        flash("Quantity updated (stock adjusted).", "success")
    return redirect(url_for("repair_detail", pk=pk))


@app.route("/repairs/<int:pk>/parts/<int:part_id>/delete", methods=["POST"])
@admin_required
def repair_remove_part(pk, part_id):
    if execute("DELETE FROM repair_part WHERE repair_id = %s AND part_id = %s", (pk, part_id)):
        flash("Part removed from repair (returned to stock).", "success")
    return redirect(url_for("repair_detail", pk=pk))


# ---------------------------------------------------------------------------
# User management (admin only)
# ---------------------------------------------------------------------------
ROLES = ["admin", "staff"]


@app.route("/users")
@admin_required
def users():
    return render_template("users.html",
                           users=query("SELECT user_id, username, role, created_at FROM app_user ORDER BY user_id"))


@app.route("/users/new", methods=["GET", "POST"])
@admin_required
def user_new():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        role = request.form.get("role", "")
        if not username or len(password) < 6 or role not in ROLES:
            flash("Username is required, password must be at least 6 characters, role must be valid.", "error")
        elif execute("INSERT INTO app_user (username, password_hash, role) "
                     "VALUES (%s, crypt(%s, gen_salt('bf')), %s)", (username, password, role)):
            flash(f"User '{username}' created.", "success")
            return redirect(url_for("users"))
    return render_template("user_form.html", user=request.form, roles=ROLES, mode="new")


@app.route("/users/<int:uid>/edit", methods=["GET", "POST"])
@admin_required
def user_edit(uid):
    user = query("SELECT user_id, username, role FROM app_user WHERE user_id = %s", (uid,), one=True)
    if user is None:
        abort(404)
    if request.method == "POST":
        role = request.form.get("role", "")
        password = request.form.get("password", "")
        if role not in ROLES:
            flash("Invalid role.", "error")
        elif uid == session["user_id"] and role != "admin":
            flash("You cannot remove your own admin role.", "error")
        elif password and len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
        else:
            ok = execute("UPDATE app_user SET role = %s WHERE user_id = %s", (role, uid))
            if ok and password:
                ok = execute("UPDATE app_user SET password_hash = crypt(%s, gen_salt('bf')) WHERE user_id = %s",
                             (password, uid))
            if ok:
                flash(f"User '{user['username']}' updated.", "success")
                return redirect(url_for("users"))
    return render_template("user_form.html", user=user, roles=ROLES, mode="edit")


@app.route("/users/<int:uid>/delete", methods=["POST"])
@admin_required
def user_delete(uid):
    if uid == session["user_id"]:
        flash("You cannot delete your own account.", "error")
    elif execute("DELETE FROM app_user WHERE user_id = %s", (uid,)):
        flash("User deleted.", "success")
    return redirect(url_for("users"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), debug=True)
