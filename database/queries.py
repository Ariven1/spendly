"""Read-only query helpers for the profile page.

Pure data access: no Flask imports. Every helper takes ``user_id`` explicitly,
opens its own connection via ``get_db()`` and closes it before returning.
"""

from datetime import date, datetime

from database.db import get_db

KNOWN_CATEGORIES = {"food", "transport", "bills", "health", "entertainment", "shopping", "other"}


def category_slug(category):
    slug = (category or "").lower()
    return slug if slug in KNOWN_CATEGORIES else "other"


def _format_member_since(created_at):
    try:
        return datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S").strftime("%B %Y")
    except (TypeError, ValueError):
        return None


def get_user_by_id(user_id):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "member_since": _format_member_since(row["created_at"]),
    }


def _date_clause(date_from=None, date_to=None):
    """SQL fragment + params restricting ``expenses.date`` to an inclusive range.

    Either bound may be ``None`` (open-ended). Bounds may be ``date`` objects or
    ISO ``YYYY-MM-DD`` strings; both are passed to SQLite as ISO text, which
    orders correctly with plain string comparison.
    """
    clause, params = "", []
    if date_from:
        clause += " AND date >= ?"
        params.append(str(date_from))
    if date_to:
        clause += " AND date <= ?"
        params.append(str(date_to))
    return clause, params


def has_expenses(user_id):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT 1 FROM expenses WHERE user_id = ? LIMIT 1", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    return row is not None


# ---- Transactions ----
def get_recent_transactions(user_id, limit=10, *, date_from=None, date_to=None):
    clause, params = _date_clause(date_from, date_to)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ?" + clause + " ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, *params, limit),
        ).fetchall()
    finally:
        conn.close()

    return [
        {
            "id": row["id"],
            "date": row["date"],
            "description": row["description"],
            "category": row["category"],
            "amount": row["amount"],
            "slug": category_slug(row["category"]),
        }
        for row in rows
    ]


# ---- Summary Stats ----
def get_summary_stats(user_id, month=None, *, date_from=None, date_to=None):
    """Totals for a user, optionally limited to a date range.

    ``month_total`` always covers ``month`` (default: the current month) and
    ignores the date range.
    """
    if month is None:
        month = date.today().strftime("%Y-%m")
    clause, params = _date_clause(date_from, date_to)
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, COUNT(*) AS transaction_count "
            "FROM expenses WHERE user_id = ?" + clause,
            (user_id, *params),
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ?" + clause +
            " GROUP BY category ORDER BY SUM(amount) DESC LIMIT 1",
            (user_id, *params),
        ).fetchone()
        month_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS month_total FROM expenses "
            "WHERE user_id = ? AND strftime('%Y-%m', date) = ?",
            (user_id, month),
        ).fetchone()
        return {
            "total_spent": totals["total_spent"],
            "transaction_count": totals["transaction_count"],
            "top_category": top["category"] if top else "—",
            "month_total": month_row["month_total"],
        }
    finally:
        conn.close()


# ---- Category Breakdown ----
def get_category_breakdown(user_id, *, date_from=None, date_to=None):
    """Per-category spend for a user, largest first.

    ``pct`` values are integers that always sum to 100.
    """
    clause, params = _date_clause(date_from, date_to)
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ?" + clause +
            " GROUP BY category ORDER BY SUM(amount) DESC",
            (user_id, *params),
        ).fetchall()
    finally:
        conn.close()

    grand_total = sum(row["total"] for row in rows)
    if not rows or grand_total <= 0:
        return []

    breakdown = [
        {
            "name": row["category"],
            "slug": category_slug(row["category"]),
            "amount": round(row["total"], 2),
            "pct": int(round(row["total"] / grand_total * 100)),
        }
        for row in rows
    ]
    breakdown[0]["pct"] += 100 - sum(item["pct"] for item in breakdown)
    return breakdown
