
from flask import Flask, render_template, request, redirect, url_for, flash
import sqlite3
import os
import logging

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

# Project folders
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "logs")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)

DATABASE = os.path.join(DATA_DIR, "inventory.db")

logging.basicConfig(
    filename=os.path.join(LOG_DIR, "website.log"),
    level=logging.ERROR,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


def get_db():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                sku TEXT UNIQUE NOT NULL,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                total REAL NOT NULL,
                sold_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id)
                    ON DELETE RESTRICT
            )
        """)


@app.route("/")
def home():
    try:
        with get_db() as connection:
            products = connection.execute(
                "SELECT * FROM products ORDER BY id DESC"
            ).fetchall()

            summary = connection.execute("""
                SELECT
                    COUNT(*) AS product_count,
                    COALESCE(SUM(quantity), 0) AS total_units,
                    COALESCE(SUM(price * quantity), 0) AS total_value
                FROM products
            """).fetchone()

            sales_summary = connection.execute("""
                SELECT
                    COUNT(*) AS sales_count,
                    COALESCE(SUM(total), 0) AS revenue
                FROM sales
            """).fetchone()

            recent_sales = connection.execute("""
                SELECT sales.*, products.name AS product_name
                FROM sales
                JOIN products ON sales.product_id = products.id
                ORDER BY sales.id DESC
                LIMIT 5
            """).fetchall()

        return render_template(
            "index.html",
            products=products,
            summary=summary,
            sales_summary=sales_summary,
            recent_sales=recent_sales
        )

    except sqlite3.Error:
        logging.exception("Dashboard loading failed")
        flash("Unable to load inventory data.", "error")
        return redirect(url_for("home"))


@app.route("/add", methods=["POST"])
def add_product():
    name = request.form.get("name", "").strip()
    sku = request.form.get("sku", "").strip()

    try:
        price = float(request.form.get("price", ""))
        quantity = int(request.form.get("quantity", ""))

        if not name or not sku or price < 0 or quantity < 0:
            raise ValueError

        with get_db() as connection:
            connection.execute("""
                INSERT INTO products (name, sku, price, quantity)
                VALUES (?, ?, ?, ?)
            """, (name, sku, price, quantity))

        flash("Product added successfully!", "success")

    except ValueError:
        flash("Enter valid product details.", "error")
    except sqlite3.IntegrityError:
        flash("SKU already exists. Use another SKU.", "error")
    except sqlite3.Error:
        logging.exception("Adding product failed")
        flash("Could not add product.", "error")

    return redirect(url_for("home"))


@app.route("/update/<int:product_id>", methods=["POST"])
def update_product(product_id):
    name = request.form.get("name", "").strip()

    try:
        price = float(request.form.get("price", ""))
        quantity = int(request.form.get("quantity", ""))

        if not name or price < 0 or quantity < 0:
            raise ValueError

        with get_db() as connection:
            cursor = connection.execute("""
                UPDATE products
                SET name = ?, price = ?, quantity = ?
                WHERE id = ?
            """, (name, price, quantity, product_id))

        if cursor.rowcount:
            flash("Product updated successfully!", "success")
        else:
            flash("Product not found.", "error")

    except ValueError:
        flash("Enter valid product details.", "error")
    except sqlite3.Error:
        logging.exception("Updating product failed")
        flash("Could not update product.", "error")

    return redirect(url_for("home"))


@app.route("/delete/<int:product_id>", methods=["POST"])
def delete_product(product_id):
    try:
        with get_db() as connection:
            cursor = connection.execute(
                "DELETE FROM products WHERE id = ?", (product_id,)
            )

        if cursor.rowcount:
            flash("Product deleted successfully!", "success")
        else:
            flash("Product not found.", "error")

    except sqlite3.IntegrityError:
        flash("A product with sales history cannot be deleted.", "error")
    except sqlite3.Error:
        logging.exception("Deleting product failed")
        flash("Could not delete product.", "error")

    return redirect(url_for("home"))


@app.route("/restock/<int:product_id>", methods=["POST"])
def restock_product(product_id):
    try:
        quantity = int(request.form.get("quantity", ""))

        if quantity <= 0:
            raise ValueError

        with get_db() as connection:
            cursor = connection.execute("""
                UPDATE products
                SET quantity = quantity + ?
                WHERE id = ?
            """, (quantity, product_id))

        if cursor.rowcount:
            flash("Stock updated successfully!", "success")
        else:
            flash("Product not found.", "error")

    except ValueError:
        flash("Enter a quantity greater than zero.", "error")
    except sqlite3.Error:
        logging.exception("Restocking failed")
        flash("Could not update stock.", "error")

    return redirect(url_for("home"))


@app.route("/sell/<int:product_id>", methods=["POST"])
def sell_product(product_id):
    try:
        quantity = int(request.form.get("quantity", ""))

        if quantity <= 0:
            raise ValueError

        with get_db() as connection:
            product = connection.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()

            if product is None:
                flash("Product not found.", "error")

            elif product["quantity"] < quantity:
                flash("Not enough stock available.", "error")

            else:
                total = product["price"] * quantity

                connection.execute("""
                    UPDATE products
                    SET quantity = quantity - ?
                    WHERE id = ?
                """, (quantity, product_id))

                connection.execute("""
                    INSERT INTO sales
                    (product_id, quantity, unit_price, total)
                    VALUES (?, ?, ?, ?)
                """, (product_id, quantity, product["price"], total))

                flash("Sale recorded successfully!", "success")

    except ValueError:
        flash("Enter a valid sale quantity.", "error")
    except sqlite3.Error:
        logging.exception("Recording sale failed")
        flash("Could not record sale.", "error")

    return redirect(url_for("home"))


# Create the database tables when the app starts
initialize_database()


if __name__ == "__main__":
    app.run(debug=True)
