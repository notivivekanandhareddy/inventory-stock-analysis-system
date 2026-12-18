import os
from io import BytesIO
from datetime import date
from flask import Flask, jsonify, request, send_file, render_template, redirect, url_for, session, flash
from dotenv import load_dotenv
import mysql.connector
from mysql.connector import Error
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret-key-before-deployment")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            if request.path.startswith("/api/"):
                return jsonify(error="Please log in to continue."), 401
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def db_config():
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "inventory_stock_db"),
    }


def get_connection():
    ca_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        os.getenv("DB_SSL_CA", "isrgrootx1.pem")
    )

    config = {
        "host": os.getenv("DB_HOST"),
        "port": int(os.getenv("DB_PORT", "4000")),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
        "database": os.getenv("DB_NAME"),
        "ssl_ca": ca_path,
        "ssl_verify_cert": True,
        "ssl_verify_identity": True
    }

    return mysql.connector.connect(**config)


def initialize_database():
    """Create database tables if they do not exist. The database itself must exist first."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INT AUTO_INCREMENT PRIMARY KEY,
            full_name VARCHAR(120) NOT NULL,
            email VARCHAR(190) NOT NULL UNIQUE,
            password_hash VARCHAR(255) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS products (
            product_id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NULL,
            sku VARCHAR(40) NOT NULL,
            product_name VARCHAR(120) NOT NULL,
            category VARCHAR(80) NOT NULL,
            unit_price DECIMAL(12,2) NOT NULL CHECK (unit_price >= 0),
            purchase_price DECIMAL(12,2) NOT NULL DEFAULT 0 CHECK (purchase_price >= 0),
            quantity INT NOT NULL DEFAULT 0 CHECK (quantity >= 0),
            reorder_level INT NOT NULL DEFAULT 5 CHECK (reorder_level >= 0),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock_movements (
            movement_id INT AUTO_INCREMENT PRIMARY KEY,
            product_id INT NOT NULL,
            movement_type ENUM('IN', 'OUT') NOT NULL,
            quantity INT NOT NULL CHECK (quantity > 0),
            note VARCHAR(255),
            movement_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            profit_per_unit DECIMAL(12,2) NOT NULL DEFAULT 0,
            profit_total DECIMAL(14,2) NOT NULL DEFAULT 0,
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        )
    """)
    # Backward-compatible migration for databases created by earlier versions.
    cur.execute("SHOW COLUMNS FROM products LIKE 'user_id'")
    if not cur.fetchone(): cur.execute("ALTER TABLE products ADD COLUMN user_id INT NULL")
    cur.execute("SHOW COLUMNS FROM products LIKE 'purchase_price'")
    if not cur.fetchone(): cur.execute("ALTER TABLE products ADD COLUMN purchase_price DECIMAL(12,2) NOT NULL DEFAULT 0")
    cur.execute("SHOW COLUMNS FROM stock_movements LIKE 'profit_per_unit'")
    if not cur.fetchone(): cur.execute("ALTER TABLE stock_movements ADD COLUMN profit_per_unit DECIMAL(12,2) NOT NULL DEFAULT 0")
    cur.execute("SHOW COLUMNS FROM stock_movements LIKE 'profit_total'")
    if not cur.fetchone(): cur.execute("ALTER TABLE stock_movements ADD COLUMN profit_total DECIMAL(14,2) NOT NULL DEFAULT 0")
    # Assign old shared products to the oldest account, preserving all rows.
    cur.execute("SELECT user_id FROM users ORDER BY user_id LIMIT 1")
    first_user = cur.fetchone()
    if first_user:
        cur.execute("UPDATE products SET user_id=%s WHERE user_id IS NULL", (first_user[0],))
    cur.execute("SHOW INDEX FROM products WHERE Key_name='sku'")
    sku_index = cur.fetchall()
    if sku_index:
        cur.execute("ALTER TABLE products DROP INDEX sku")
    cur.execute("SHOW INDEX FROM products WHERE Key_name='uq_user_sku'")
    if not cur.fetchall(): cur.execute("ALTER TABLE products ADD UNIQUE KEY uq_user_sku (user_id, sku)")
    conn.commit()
    cur.close()
    conn.close()

def rows_to_dicts(cursor):
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]

def json_safe(value):
    if isinstance(value, (np.integer,)): return int(value)
    if isinstance(value, (np.floating,)): return float(value)
    if pd.isna(value): return None
    if hasattr(value, "isoformat"): return value.isoformat()
    if hasattr(value, "as_tuple"): return float(value)
    return value

def query_products(user_id):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""SELECT product_id, sku, product_name, category, unit_price, unit_price AS selling_price,
                          purchase_price, quantity, reorder_level, quantity * unit_price AS stock_value, created_at
                   FROM products WHERE user_id=%s ORDER BY product_name""", (user_id,))
    result = rows_to_dicts(cur)
    cur.close(); conn.close()
    return result

@app.get("/")
def home():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("index.html", user_name=session.get("user_name"), user_email=session.get("user_email"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("home"))
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or not password:
            flash("Please fill in every field.", "error")
        elif len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        else:
            conn = None; cur = None
            try:
                conn = get_connection(); cur = conn.cursor()
                cur.execute("INSERT INTO users (full_name, email, password_hash) VALUES (%s, %s, %s)",
                            (name, email, generate_password_hash(password)))
                new_user_id = cur.lastrowid
                # If this is the first account, claim any legacy rows that predate user ownership.
                cur.execute("UPDATE products SET user_id=%s WHERE user_id IS NULL", (new_user_id,))
                conn.commit()
                flash("Account created. You can now log in.", "success")
                return redirect(url_for("login"))
            except Error as exc:
                if getattr(exc, "errno", None) == 1062:
                    flash("An account with this email already exists.", "error")
                else:
                    flash("Could not create account. Check the database connection.", "error")
            finally:
                if cur: cur.close()
                if conn: conn.close()
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("home"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        conn = None; cur = None
        try:
            conn = get_connection(); cur = conn.cursor(dictionary=True)
            cur.execute("SELECT user_id, full_name, email, password_hash FROM users WHERE email=%s", (email,))
            user = cur.fetchone()
            if user and check_password_hash(user["password_hash"], password):
                session.clear()
                session["user_id"] = user["user_id"]
                session["user_name"] = user["full_name"]
                session["user_email"] = user["email"]
                return redirect(url_for("home"))
            flash("Incorrect email or password.", "error")
        except Error:
            flash("Could not log in. Check the database connection.", "error")
        finally:
            if cur: cur.close()
            if conn: conn.close()
    return render_template("login.html")

@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/profile")
@login_required
def profile():
    return render_template("profile.html", user_name=session.get("user_name"), user_email=session.get("user_email"))

@app.get("/api/health")
@login_required
def health():
    try:
        conn = get_connection()
        conn.ping(reconnect=True, attempts=1, delay=0)
        conn.close()
        return jsonify(status="ok", database="connected")
    except Error as exc:
        return jsonify(status="error", message="Database connection failed. Check .env and MySQL."), 503

@app.get("/api/products")
@login_required
def list_products():
    try:
        return jsonify([ {k: json_safe(v) for k,v in p.items()} for p in query_products(session["user_id"]) ])
    except Error:
        return jsonify(error="Could not fetch products. Check database configuration."), 503

@app.post("/api/products")
@login_required
def add_product():
    data = request.get_json(silent=True) or {}
    required = ["sku", "product_name", "category", "selling_price", "purchase_price"]
    missing = [key for key in required if key not in data]
    if missing:
        return jsonify(error="Missing required fields", fields=missing), 400
    try:
        price = float(data["selling_price"]); purchase = float(data["purchase_price"]); qty = 0
        reorder = int(data.get("reorder_level", 5))
        if price < 0 or purchase < 0 or reorder < 0:
            return jsonify(error="Purchase price, selling price, and reorder level cannot be negative."), 400
        if not all(str(data[k]).strip() for k in ["sku", "product_name", "category"]):
            return jsonify(error="SKU, product name, and category cannot be blank."), 400
    except (TypeError, ValueError):
        return jsonify(error="selling_price and purchase_price must be numeric; reorder_level must be an integer."), 400
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""INSERT INTO products (user_id, sku, product_name, category, unit_price, purchase_price, quantity, reorder_level)
                       VALUES (%s,%s,%s,%s,%s,%s,0,%s)""",
                    (session["user_id"], str(data["sku"]).strip(), str(data["product_name"]).strip(),
                     str(data["category"]).strip(), price, purchase, reorder))
        product_id = cur.lastrowid
        conn.commit(); cur.close(); conn.close()
        return jsonify(message="Product added", product_id=product_id), 201
    except Error as exc:
        if getattr(exc, "errno", None) == 1062:
            return jsonify(error="SKU already exists. Use a unique SKU."), 409
        return jsonify(error="Could not save product. Check database and input values."), 400

def change_stock(movement_type):
    data = request.get_json(silent=True) or {}
    try:
        product_id = int(data["product_id"]); qty = int(data["quantity"])
        if product_id <= 0 or qty <= 0:
            return jsonify(error="product_id and quantity must be positive integers."), 400
    except (KeyError, TypeError, ValueError):
        return jsonify(error="Provide integer product_id and positive integer quantity."), 400
    conn = get_connection(); cur = conn.cursor()
    try:
        conn.start_transaction()
        cur.execute("SELECT quantity, unit_price, purchase_price FROM products WHERE product_id=%s AND user_id=%s FOR UPDATE", (product_id, session["user_id"]))
        row = cur.fetchone()
        if not row:
            conn.rollback()
            return jsonify(error="Product not found."), 404
        current_qty = int(row[0])
        selling_price = float(row[1]); purchase_price = float(row[2])
        if movement_type == "OUT" and qty > current_qty:
            conn.rollback()
            return jsonify(error=f"Insufficient stock. Available quantity: {current_qty}."), 409
        new_qty = current_qty + qty if movement_type == "IN" else current_qty - qty
        cur.execute("UPDATE products SET quantity=%s WHERE product_id=%s", (new_qty, product_id))
        profit_per_unit = round(selling_price - purchase_price, 2) if movement_type == "OUT" else 0
        profit_total = round(profit_per_unit * qty, 2)
        cur.execute("""INSERT INTO stock_movements (product_id,movement_type,quantity,note,profit_per_unit,profit_total)
                       VALUES (%s,%s,%s,%s,%s,%s)""",
                    (product_id, movement_type, qty, str(data.get("note", "")).strip()[:255], profit_per_unit, profit_total))
        conn.commit()
        return jsonify(message="Stock movement recorded", product_id=product_id,
                       movement_type=movement_type, quantity=new_qty), 200
    except Error:
        conn.rollback()
        return jsonify(error="Could not update stock."), 400
    finally:
        cur.close(); conn.close()

@app.post("/api/stock/in")
@login_required
def stock_in(): return change_stock("IN")

@app.post("/api/stock/out")
@login_required
def stock_out(): return change_stock("OUT")

@app.get("/api/summary")
@login_required
def summary():
    try:
        products = pd.DataFrame(query_products(session["user_id"]))
        if products.empty:
            return jsonify(total_products=0, total_units=0, total_stock_value=0,
                           low_stock_count=0, low_stock_products=[])
        products["quantity"] = pd.to_numeric(products["quantity"])
        products["unit_price"] = pd.to_numeric(products["unit_price"])
        products["stock_value"] = products["quantity"] * products["unit_price"]
        low = products[products["quantity"] <= products["reorder_level"]]
        conn = get_connection(); cur = conn.cursor()
        cur.execute("SELECT COALESCE(SUM(m.profit_total),0) FROM stock_movements m JOIN products p ON p.product_id=m.product_id WHERE p.user_id=%s", (session["user_id"],))
        total_profit = float(cur.fetchone()[0] or 0); cur.close(); conn.close()
        return jsonify(total_profit=round(total_profit,2), total_products=int(products["product_id"].nunique()),
                       total_units=int(products["quantity"].sum()),
                       total_stock_value=round(float(products["stock_value"].sum()), 2),
                       low_stock_count=int(len(low)),
                       low_stock_products=low[["product_id","sku","product_name","quantity","reorder_level"]].to_dict("records"))
    except Error:
        return jsonify(error="Could not create summary. Check database connection."), 503

@app.get("/api/analysis/category")
@login_required
def category_analysis():
    try:
        df = pd.DataFrame(query_products(session["user_id"]))
        if df.empty:
            return jsonify(categories=[])
        df["unit_price"] = pd.to_numeric(df["unit_price"])
        df["quantity"] = pd.to_numeric(df["quantity"])
        df["stock_value"] = df["unit_price"] * df["quantity"]
        grouped = df.groupby("category", as_index=False).agg(
            product_count=("product_id","count"), total_units=("quantity","sum"),
            total_stock_value=("stock_value","sum"), average_unit_price=("unit_price","mean"))
        for col in ["total_stock_value","average_unit_price"]:
            grouped[col] = grouped[col].round(2)
        # NumPy descriptive statistics over inventory values
        values = df["stock_value"].to_numpy(dtype=float)
        stats = {"mean_stock_value_per_product": round(float(np.mean(values)), 2),
                 "median_stock_value_per_product": round(float(np.median(values)), 2)}
        return jsonify(categories=grouped.to_dict("records"), statistics=stats)
    except Error:
        return jsonify(error="Could not analyze categories."), 503

@app.get("/api/analysis/trends")
@login_required
def inventory_trends():
    """Return historical stock, stock value, movement and product trends.

    Historical stock is reconstructed from the current quantity and the complete
    IN/OUT movement ledger. Stock value uses today's unit prices because price
    history is not stored in this database.
    """
    from datetime import datetime, timedelta
    from collections import defaultdict

    period = request.args.get("period", "month").lower()
    if period not in {"day", "week", "month"}:
        return jsonify(error="period must be day, week, or month"), 400

    today = date.today()
    if period == "day":
        start = today - timedelta(days=29)
        bucket_count = 30
        keys = [(start + timedelta(days=i)).isoformat() for i in range(bucket_count)]
        labels = [(start + timedelta(days=i)).strftime("%d %b") for i in range(bucket_count)]
        def bucket_key(value): return value.date().isoformat() if hasattr(value, "date") else value.isoformat()
    elif period == "week":
        current_monday = today - timedelta(days=today.weekday())
        start = current_monday - timedelta(weeks=11)
        bucket_count = 12
        dates = [start + timedelta(weeks=i) for i in range(bucket_count)]
        keys = [d.isoformat() for d in dates]
        labels = ["Week of " + d.strftime("%d %b") for d in dates]
        def bucket_key(value):
            d = value.date() if hasattr(value, "date") else value
            monday = d - timedelta(days=d.weekday())
            return monday.isoformat()
    else:
        start = today.replace(day=1)
        for _ in range(11):
            start = (start - timedelta(days=1)).replace(day=1)
        bucket_count = 12
        dates = []
        cursor = start
        for _ in range(bucket_count):
            dates.append(cursor)
            cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        keys = [d.isoformat() for d in dates]
        labels = [d.strftime("%b %Y") for d in dates]
        def bucket_key(value):
            d = value.date() if hasattr(value, "date") else value
            return d.replace(day=1).isoformat()

    try:
        conn = get_connection(); cur = conn.cursor(dictionary=True)
        cur.execute("SELECT product_id, quantity, unit_price, created_at FROM products WHERE user_id=%s", (session["user_id"],))
        product_rows = cur.fetchall()
        cur.execute("SELECT m.product_id, m.movement_type, m.quantity, m.movement_date FROM stock_movements m JOIN products p ON p.product_id=m.product_id WHERE p.user_id=%s ORDER BY m.movement_date", (session["user_id"],))
        movement_rows = cur.fetchall()
        cur.close(); conn.close()

        product_by_id = {int(row["product_id"]): row for row in product_rows}
        total_in = defaultdict(int); total_out = defaultdict(int)
        per_product_period_delta = defaultdict(lambda: defaultdict(int))
        in_by_period = defaultdict(int); out_by_period = defaultdict(int)
        for movement in movement_rows:
            pid = int(movement["product_id"])
            qty = int(movement["quantity"])
            kind = movement["movement_type"]
            movement_date = movement["movement_date"]
            key = bucket_key(movement_date)
            if kind == "IN":
                total_in[pid] += qty
                in_by_period[key] += qty
                per_product_period_delta[pid][key] += qty
            else:
                total_out[pid] += qty
                out_by_period[key] += qty
                per_product_period_delta[pid][key] -= qty

        created_by_period = defaultdict(int)
        for product in product_rows:
            created_by_period[bucket_key(product["created_at"])] += 1

        # Recover opening quantity before the first recorded movement.
        opening_by_product = {}
        for pid, product in product_by_id.items():
            opening_by_product[pid] = int(product["quantity"]) - total_in[pid] + total_out[pid]

        # Reconstruct the quantity at the start of the displayed window.
        quantity_at_start = 0
        value_at_start = 0.0
        for pid, product in product_by_id.items():
            qty_before_window = opening_by_product[pid]
            for key, delta in per_product_period_delta[pid].items():
                if key < keys[0]:
                    qty_before_window += delta
            quantity_at_start += qty_before_window
            value_at_start += qty_before_window * float(product["unit_price"])

        quantities=[]; values=[]; ins=[]; outs=[]; product_counts=[]
        running_qty=quantity_at_start; running_value=value_at_start
        # Products created before the displayed window.
        running_products=sum(1 for product in product_rows if bucket_key(product["created_at"]) < keys[0])
        for key in keys:
            ins.append(int(in_by_period[key])); outs.append(int(out_by_period[key]))
            running_qty += int(in_by_period[key]) - int(out_by_period[key])
            # Value changes by each product's current unit price.
            for pid, deltas in per_product_period_delta.items():
                delta = deltas.get(key, 0)
                if delta:
                    running_value += delta * float(product_by_id[pid]["unit_price"])
            running_products += int(created_by_period[key])
            quantities.append(int(running_qty))
            values.append(round(float(running_value), 2))
            product_counts.append(int(running_products))

        return jsonify(period=period, labels=labels, stock_quantity=quantities,
                       stock_value=values, stock_in=ins, stock_out=outs,
                       product_count=product_counts,
                       note="Historical stock value is estimated using current unit prices; past price changes are not recorded.")
    except Error:
        return jsonify(error="Could not calculate inventory trends. Check database connection."), 503



def calculate_growth(current, previous):
    """Compare the latest bucket with the bucket immediately before it."""
    current = float(current or 0)
    previous = float(previous or 0)
    difference = current - previous
    if previous == 0:
        percentage = None if current == 0 else None
        status = "no_previous_data" if current != 0 else "no_change"
    else:
        percentage = round((difference / abs(previous)) * 100, 2)
        status = "increased" if difference > 0 else "decreased" if difference < 0 else "no_change"
    return {
        "current": round(current, 2),
        "previous": round(previous, 2),
        "difference": round(difference, 2),
        "percentage": percentage,
        "status": status,
    }


def get_trend_payload(period):
    """Reuse the main trend calculation without making an HTTP request."""
    with app.test_request_context(
        "/api/analysis/trends", query_string={"period": period}
    ):
        response = inventory_trends()
        if isinstance(response, tuple):
            response = response[0]
        return response.get_json()


def make_metric_response(period, metric_key):
    if period not in {"day", "week", "month"}:
        return jsonify(error="period must be day, week, or month"), 400
    try:
        payload = get_trend_payload(period)
        if not payload or "error" in payload:
            return jsonify(error=(payload or {}).get("error", "Could not calculate trend data.")), 503
        values = payload.get(metric_key, [])
        current = values[-1] if values else 0
        previous = values[-2] if len(values) > 1 else 0
        return jsonify(
            period=period,
            labels=payload.get("labels", []),
            values=values,
            comparison=calculate_growth(current, previous),
            note=payload.get("note", ""),
        )
    except Error:
        return jsonify(error="Could not calculate analysis. Check the database connection."), 503


@app.get("/api/analysis/stock-quantity")
@login_required
def stock_quantity_analysis():
    return make_metric_response(request.args.get("period", "month").lower(), "stock_quantity")


@app.get("/api/analysis/stock-value")
@login_required
def stock_value_analysis():
    return make_metric_response(request.args.get("period", "month").lower(), "stock_value")


@app.get("/api/analysis/stock-in")
@login_required
def stock_in_analysis():
    return make_metric_response(request.args.get("period", "month").lower(), "stock_in")


@app.get("/api/analysis/stock-out")
@login_required
def stock_out_analysis():
    return make_metric_response(request.args.get("period", "month").lower(), "stock_out")


@app.get("/api/analysis/product-count")
@login_required
def product_count_analysis():
    return make_metric_response(request.args.get("period", "month").lower(), "product_count")


@app.get("/api/reports/products.csv")
@login_required
def products_csv():
    try:
        df = pd.DataFrame(query_products(session["user_id"]))
        output = BytesIO()
        output.write(df.to_csv(index=False).encode("utf-8-sig")); output.seek(0)
        return send_file(output, mimetype="text/csv", as_attachment=True, download_name="inventory_report.csv")
    except Error:
        return jsonify(error="Could not generate CSV report."), 503

@app.get("/api/reports/stock-chart.png")
@login_required
def stock_chart():
    try:
        df = pd.DataFrame(query_products(session["user_id"]))
        if df.empty:
            return jsonify(error="Add products before generating a chart."), 400
        df = df.sort_values("quantity", ascending=False).head(15)
        fig, ax = plt.subplots(figsize=(10, 5))
        ax.bar(df["product_name"].astype(str), df["quantity"].astype(int))
        ax.set_title("Current Stock by Product")
        ax.set_xlabel("Product"); ax.set_ylabel("Quantity (units)")
        ax.tick_params(axis="x", rotation=35)
        fig.tight_layout()
        buffer = BytesIO(); fig.savefig(buffer, format="png", dpi=140); plt.close(fig); buffer.seek(0)
        return send_file(buffer, mimetype="image/png", download_name="stock_chart.png")
    except Error:
        return jsonify(error="Could not generate stock chart."), 503

@app.get("/api/movements")
@login_required
def movements():
    try:
        conn = get_connection(); cur = conn.cursor()
        cur.execute("""SELECT m.movement_id, p.sku, p.product_name, m.movement_type,
                              m.quantity, m.note, m.movement_date, m.profit_per_unit, m.profit_total
                       FROM stock_movements m JOIN products p ON p.product_id=m.product_id
                       WHERE p.user_id=%s ORDER BY m.movement_date DESC LIMIT 200""", (session["user_id"],))
        result = rows_to_dicts(cur); cur.close(); conn.close()
        return jsonify([{k: json_safe(v) for k,v in r.items()} for r in result])
    except Error:
        return jsonify(error="Could not fetch stock movements."), 503

if __name__ == "__main__":
    try:
        initialize_database()
        print("Database tables are ready.")
    except Error as exc:
        print("Database setup failed. Create the database and check .env settings.")
        print("Details:", exc)
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
