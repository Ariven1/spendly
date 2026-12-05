import os
import sqlite3
from datetime import date, datetime

from flask import Flask, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db import get_db, init_db, seed_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
    has_expenses,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

with app.app_context():
    init_db()
    seed_db()

@app.template_filter("inr")
def inr(value):
    return f"₹{value or 0:,.2f}"


# ------------------------------------------------------------------ #
# Date filter helpers                                                 #
# ------------------------------------------------------------------ #

def _parse_date(value):
    """Return a ``date`` for a ``YYYY-MM-DD`` string, ``None`` if empty.

    Raises ``ValueError`` for anything else.
    """
    value = (value or "").strip()
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


def _months_back(day, n):
    """First day of the month ``n`` months before ``day``'s month."""
    index = day.year * 12 + (day.month - 1) - n
    return date(index // 12, index % 12 + 1, 1)


def _resolve_date_range(args):
    """Read ``from``/``to`` from request args.

    Returns ``(date_from, date_to, error)``. On an invalid date or a reversed
    range both dates are ``None`` (all time) and ``error`` explains why.
    """
    try:
        date_from = _parse_date(args.get("from"))
        date_to = _parse_date(args.get("to"))
    except ValueError:
        return None, None, "Invalid date — showing all time."
    if date_from and date_to and date_from > date_to:
        return None, None, "Start date is after end date — showing all time."
    return date_from, date_to, None


def _preset(key, label, date_from, date_to):
    return {"key": key, "label": label, "from": date_from, "to": date_to}


def _build_presets(today):
    """Quick ranges for the filter bar; each is inclusive and ends today."""
    return [
        _preset("month", "This month", today.replace(day=1), today),
        _preset("3months", "Last 3 months", _months_back(today, 2), today),
        _preset("year", "This year", date(today.year, 1, 1), today),
        _preset("all", "All time", None, None),
    ]


def _format_day(d):
    return f"{d.day} {d:%b %Y}"


def _format_range(date_from, date_to):
    if date_from and date_to:
        return f"Showing {_format_day(date_from)} – {_format_day(date_to)}"
    if date_from:
        return f"Showing from {_format_day(date_from)}"
    if date_to:
        return f"Showing up to {_format_day(date_to)}"
    return "Showing all time"


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    confirm_password = request.form.get("confirm_password", "")

    def fail(error):
        return render_template("register.html", error=error, name=name, email=email), 400

    if not name or not email or not password:
        return fail("All fields are required.")

    local, _, domain = email.partition("@")
    if not local or not domain or "@" in domain:
        return fail("Please enter a valid email address.")

    if len(password) < 8:
        return fail("Password must be at least 8 characters.")

    if password != confirm_password:
        return fail("Passwords do not match.")

    conn = get_db()
    try:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            return fail("An account with this email already exists.")
        try:
            conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, generate_password_hash(password, method="pbkdf2:sha256")),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            return fail("An account with this email already exists.")
    finally:
        conn.close()

    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    def fail(error, status):
        return render_template("login.html", error=error, email=email), status

    if not email or not password:
        return fail("Email and password are required.", 400)

    conn = get_db()
    try:
        user = conn.execute(
            "SELECT id, name, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
    finally:
        conn.close()

    if user is None or not check_password_hash(user["password_hash"], password):
        return fail("Invalid email or password.", 401)

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("landing"))


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))

    parts = user["name"].split()
    if len(parts) > 1:
        initials = (parts[0][0] + parts[-1][0]).upper()
    else:
        initials = user["name"][:2].upper()

    date_from, date_to, filter_error = _resolve_date_range(request.args)
    date_range = {"date_from": date_from, "date_to": date_to}

    today = date.today()
    presets = _build_presets(today)
    active_preset = next(
        (p["key"] for p in presets if p["from"] == date_from and p["to"] == date_to),
        None,
    )

    recent_expenses = get_recent_transactions(user_id, **date_range)

    stats = get_summary_stats(user_id, month=today.strftime("%Y-%m"), **date_range)
    total_spent = stats["total_spent"]
    month_total = stats["month_total"]
    expense_count = stats["transaction_count"]
    top_category = stats["top_category"]

    categories = get_category_breakdown(user_id, **date_range)

    return render_template(
        "profile.html",
        user=user,
        initials=initials,
        member_since=user["member_since"],
        total_spent=total_spent,
        month_total=month_total,
        expense_count=expense_count,
        top_category=top_category,
        categories=categories,
        recent_expenses=recent_expenses,
        has_any=expense_count > 0 or has_expenses(user_id),
        date_from=date_from.isoformat() if date_from else "",
        date_to=date_to.isoformat() if date_to else "",
        filter_active=bool(date_from or date_to),
        filter_error=filter_error,
        presets=presets,
        active_preset=active_preset,
        range_label=_format_range(date_from, date_to),
    )


@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
