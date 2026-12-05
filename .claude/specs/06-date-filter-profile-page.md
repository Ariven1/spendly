# Spec: Date Filter for Profile Page

## Overview
Step 6 lets a logged-in user narrow the profile page to a date range. Since
Step 5 the profile shows live data, but always across a user's entire history,
which becomes less useful as expenses pile up. This step adds a small filter bar
above the summary stats with a "From" and "To" date input plus quick presets
(This month, Last 3 months, This year, All time). The chosen range travels as
query-string parameters on `GET /profile`, and the existing query helpers in
`database/queries.py` gain optional `date_from` / `date_to` arguments so the
summary stats, category breakdown and recent expenses all reflect the same
range. Doing this now, before add/edit/delete (Steps 7–9), keeps the read side
of the page complete and well-tested before writes are introduced.

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]` is set on login)
- Step 4: Profile page design (`templates/profile.html` layout)
- Step 5: Backend routes for profile page (`database/queries.py` helpers and live `/profile` route)

## Routes
No new routes. The existing route is modified:
- `GET /profile?from=YYYY-MM-DD&to=YYYY-MM-DD` — profile page filtered to the given inclusive date range — logged-in
  - Both parameters are optional. Omitting one leaves that side of the range open.
  - No parameters means all time (current behaviour, unchanged).

## Database changes
No database changes. `expenses.date` is already `TEXT NOT NULL` in ISO
`YYYY-MM-DD` format (verified in `database/db.py`), so string comparison with
`>=` / `<=` filters correctly.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar (`<form method="get" action="{{ url_for('profile') }}">`) between the profile header and the stats grid containing:
    - `<input type="date" name="from">` and `<input type="date" name="to">`, pre-filled with the active values
    - An "Apply" submit button and a "Clear" link to `url_for('profile')`
    - Preset links: This month, Last 3 months, This year, All time. The active preset (or custom range) is visually highlighted.
  - Show a short label for the active range under the filter bar (e.g. "Showing 1 Nov 2026 – 30 Nov 2026" or "Showing all time").
  - If a validation error exists, show it inline in the filter bar using the existing error styling.
  - Change the "Total spent" stat label to "Spent in range" when a filter is active.
  - Split the empty state:
    - User has no expenses at all → existing "No expenses yet" block (unchanged).
    - User has expenses but none in the range → "No expenses in this range" with a "Clear filter" link.

## Files to change
- `app.py` — `profile()` reads, validates and normalises `from` / `to`, builds presets, and passes the range to the query helpers and template
- `database/queries.py` — add optional `date_from=None, date_to=None` to `get_summary_stats`, `get_recent_transactions` and `get_category_breakdown`; add a small private helper that builds the `AND date >= ? AND date <= ?` clause and its params
- `templates/profile.html` — filter bar, range label, split empty state (see Templates)
- `static/css/style.css` — styles for the filter bar, date inputs, preset pills and active state

## Files to create
- `tests/test_date_filter.py` — unit tests for the filtered query helpers and route tests for `/profile` with query parameters

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` via `get_db()` only
- Parameterised queries only — dates are always passed as `?` params, never formatted into SQL
- Passwords hashed with werkzeug (no auth changes in this step; existing hashing untouched)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles
- Currency always displays as ₹ via the existing `inr` filter
- Validate dates with `datetime.strptime(value, "%Y-%m-%d")`. An invalid value is ignored (treated as not provided) and the page shows "Invalid date — showing all time" or similar; it never returns a 500.
- If `from` is later than `to`, ignore both, show an error message, and render the unfiltered page with status 200
- The range is inclusive on both ends
- `month_total` ("Spent this month") always shows the current calendar month and is **not** affected by the filter
- Helpers with no date arguments must behave exactly as in Step 5, so existing tests in `tests/test_backend_connection.py` keep passing
- Category breakdown `pct` values must still sum to 100 for any non-empty filtered range
- Preset ranges are computed from `date.today()` in `app.py`, not hardcoded:
  - This month: first day of the current month → today
  - Last 3 months: first day of the month two months ago → today
  - This year: 1 January of the current year → today
  - All time: no parameters
- Filtering is per user: a range must never return another user's expenses

## Definition of done
- [ ] Logging in as demo@spendly.com / demo123 and opening `/profile` with no parameters shows the same totals as Step 5 (₹346.24, 8 expenses, top category Bills)
- [ ] A filter bar with From/To date inputs, Apply, Clear and four presets appears above the stats
- [ ] Choosing a From/To range and clicking Apply updates the URL to `/profile?from=…&to=…` and the stats, category breakdown and recent expenses only include expenses in that range
- [ ] Filtering the seed user to the 1st–5th of the current month shows 3 expenses totalling ₹177.50, with Bills as the top category
- [ ] Category percentages add up to 100% for a filtered range
- [ ] Clicking "This month" pre-fills the inputs with the first of the month and today, and highlights that preset
- [ ] Clicking "All time" or "Clear" returns to `/profile` with no parameters and full totals
- [ ] A range with no matching expenses shows "No expenses in this range" with a Clear filter link, not "No expenses yet"
- [ ] `/profile?from=not-a-date` renders 200 with an error message and all-time data
- [ ] `/profile?from=2026-12-31&to=2026-01-01` renders 200 with an error message and all-time data
- [ ] "Spent this month" stays the same whatever filter is applied
- [ ] Visiting `/profile?from=…` while logged out redirects to `/login`
- [ ] No hardcoded hex colours appear in the new CSS and the filter bar is usable at phone width
- [ ] `pytest` passes, including the existing `tests/test_backend_connection.py`
