# Inventory and Stocks Analysis System

A full-stack local inventory project using a Flask REST API, MySQL, Pandas, NumPy, Matplotlib, and a responsive HTML/CSS/JavaScript dashboard.

## Features
- Responsive graphical dashboard with inventory summary cards, stock chart, and low-stock alerts.
- Browser forms to add products and record stock-in/stock-out movements.
- Searchable product table, recent movement history, and CSV export.
- Add and list products with SKU, category, unit price, quantity, and reorder level.
- Record stock-in and stock-out transactions.
- Prevent stock-out quantities from exceeding available inventory.
- Validate requests and return useful HTTP error responses.
- Inventory summary: product count, total units, total stock value, and low-stock items.
- Category analysis and descriptive statistics using Pandas and NumPy.
- Stock bar chart as a PNG image using Matplotlib.
- CSV inventory report.
- Relational database with primary keys, foreign keys, unique constraints, and checks.

## Requirements
- Python 3.10 or newer
- MySQL Server
- A REST client such as Postman or Thunder Client (optional)

## Setup (Windows)
1. Install Python and MySQL Server.
2. Open a terminal in this project folder.
3. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .venv\\Scripts\\activate
   ```

4. Install dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

5. Copy `.env.example` to `.env` and enter your MySQL password.
6. Create the database by running `schema.sql` in MySQL Workbench, or run:

   ```sql
   CREATE DATABASE inventory_stock_db;
   ```

7. Start the application:

   ```powershell
   python app.py
   ```

8. Open `http://127.0.0.1:5000` in your browser to use the graphical dashboard. This is the local address on your own computer; the project does not need to be published online.

The dashboard uses Chart.js from a CDN for its interactive chart, so an internet connection is needed to load that chart library. The backend and other dashboard features run locally.

## Test the API
Use Postman/Thunder Client, or curl. The app runs at `http://127.0.0.1:5000`.

### Add a product
`POST /api/products` with JSON body:

```json
{
  "sku": "KB-001",
  "product_name": "Wireless Keyboard",
  "category": "Electronics",
  "unit_price": 899.50,
  "quantity": 25,
  "reorder_level": 5
}
```

### Record stock received
`POST /api/stock/in`

```json
{"product_id": 1, "quantity": 10, "note": "Supplier delivery"}
```

### Record stock issued or sold
`POST /api/stock/out`

```json
{"product_id": 1, "quantity": 3, "note": "Customer sale"}
```

### Other endpoints
- `GET /api/health`
- `GET /api/products`
- `GET /api/summary`
- `GET /api/analysis/category`
- `GET /api/movements`
- `GET /api/reports/products.csv`
- `GET /api/reports/stock-chart.png`

## Example curl request (PowerShell)
```powershell
curl.exe -X POST http://127.0.0.1:5000/api/products `
  -H "Content-Type: application/json" `
  -d "{\"sku\":\"KB-001\",\"product_name\":\"Wireless Keyboard\",\"category\":\"Electronics\",\"unit_price\":899.50,\"quantity\":25,\"reorder_level\":5}"
```

## Design notes
- SQL queries use placeholders (`%s`) rather than string concatenation.
- Database credentials are loaded from `.env`, not hard-coded in application logic.
- Never commit your real `.env` file or share your database password.
- This is a local learning/demo project. Before production deployment, add authentication, authorization, audit logging, migrations, rate limits, and stronger operational monitoring.
- `debug` mode is disabled by default. Do not enable it on a public server.


## Accounts (login, registration, profile)

- Open `/register` to create a user account.
- Open `/login` to sign in.
- Use the **Profile** link in the dashboard to view account details.
- Use **Log out** to end the session.
- The first registered account is not automatically an administrator; all signed-in users currently share the same inventory data.
- Set a unique random `SECRET_KEY` in `.env` before using outside local development. Passwords are stored as hashes, not plain text.

## Inventory trends dashboard

The dashboard includes daily (30 days), weekly (12 weeks), and monthly (12 months) trend views for total stock quantity, estimated inventory value, stock IN vs OUT, and total product count. Each trend compares the latest period with the previous period and displays the absolute and percentage change.

Historical stock quantities are reconstructed from the current product quantities and the stock movement ledger. Historical inventory value is an estimate calculated with current unit prices because the database does not keep price-change history. Existing products and stock movement records are retained; no database reset is required.
