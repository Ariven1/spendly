"""Tests for Step 06: Date Filter for Profile Page.

Written from .claude/specs/06-date-filter-profile-page.md.

Seed data (demo user, current month, relative to date.today()):
    day  1 Food          45.50  Groceries
    day  3 Transport     12.00  Metro pass top-up
    day  5 Bills        120.00  Electricity bill
    day  8 Health        30.00  Pharmacy
    day 11 Entertainment 25.00  Movie night
    day 14 Shopping      79.99  New sneakers
    day 17 Other         15.00  Gift wrap and cards
    day 20 Food          18.75  Dinner out
    total 346.24
"""
from datetime import date

import pytest

import database.db as db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
)

TODAY = date.today()


def day(n):
    """ISO date for day n of the current month."""
    return TODAY.replace(day=n).isoformat()


def first_of_month_back(months_back):
    year, month = TODAY.year, TODAY.month - months_back
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1).isoformat()


DESC = {
    1: "Groceries",
    3: "Metro pass top-up",
    5: "Electricity bill",
    8: "Pharmacy",
    11: "Movie night",
    14: "New sneakers",
    17: "Gift wrap and cards",
    20: "Dinner out",
}


def get(client, **params):
    return client.get("/profile", query_string=params)


def html_of(resp):
    return resp.get_data(as_text=True)


def insert_expense(user_id, amount, category, date_str, description):
    conn = db.get_db()
    try:
        conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, date_str, description),
        )
        conn.commit()
    finally:
        conn.close()


def expense_snapshot():
    conn = db.get_db()
    try:
        rows = conn.execute(
            "SELECT id, user_id, amount, category, date, description FROM expenses ORDER BY id"
        ).fetchall()
        return [tuple(r) for r in rows]
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Query helpers: backwards compatibility                              #
# ------------------------------------------------------------------ #

class TestHelpersWithoutDates:
    def test_summary_stats_no_dates_matches_step5(self, demo_user_id):
        stats = get_summary_stats(demo_user_id)
        assert stats["total_spent"] == pytest.approx(346.24)
        assert stats["transaction_count"] == 8
        assert stats["top_category"] == "Bills"

    def test_none_dates_equal_no_dates(self, demo_user_id):
        assert get_summary_stats(demo_user_id, date_from=None, date_to=None) == get_summary_stats(demo_user_id)
        assert get_recent_transactions(demo_user_id, date_from=None, date_to=None) == get_recent_transactions(demo_user_id)
        assert get_category_breakdown(demo_user_id, date_from=None, date_to=None) == get_category_breakdown(demo_user_id)


# ------------------------------------------------------------------ #
# Query helpers: get_summary_stats                                    #
# ------------------------------------------------------------------ #

class TestSummaryStatsFiltered:
    def test_range_day1_to_day5(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from=day(1), date_to=day(5))
        assert stats["total_spent"] == pytest.approx(177.50)
        assert stats["transaction_count"] == 3
        assert stats["top_category"] == "Bills"

    def test_range_is_inclusive_on_both_ends(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from=day(5), date_to=day(5))
        assert stats["transaction_count"] == 1
        assert stats["total_spent"] == pytest.approx(120.00)

    def test_only_from_leaves_upper_side_open(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from=day(17))
        assert stats["transaction_count"] == 2
        assert stats["total_spent"] == pytest.approx(33.75)

    def test_only_to_leaves_lower_side_open(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_to=day(3))
        assert stats["transaction_count"] == 2
        assert stats["total_spent"] == pytest.approx(57.50)

    def test_middle_range_top_category(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from=day(8), date_to=day(14))
        assert stats["transaction_count"] == 3
        assert stats["total_spent"] == pytest.approx(134.99)
        assert stats["top_category"] == "Shopping"

    def test_range_with_no_expenses(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from="1999-01-01", date_to="1999-12-31")
        assert stats["total_spent"] == 0
        assert stats["transaction_count"] == 0
        assert stats["top_category"] == "—"

    def test_month_total_not_affected_by_filter(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from=day(1), date_to=day(5))
        assert stats["month_total"] == pytest.approx(346.24)

    def test_month_total_unaffected_by_out_of_month_filter(self, demo_user_id):
        stats = get_summary_stats(demo_user_id, date_from="1999-01-01", date_to="1999-12-31")
        assert stats["month_total"] == pytest.approx(346.24)

    def test_filter_is_per_user(self, demo_user_id, empty_user_id):
        insert_expense(empty_user_id, 500.00, "Food", day(2), "Other user's meal")
        demo = get_summary_stats(demo_user_id, date_from=day(1), date_to=day(5))
        other = get_summary_stats(empty_user_id, date_from=day(1), date_to=day(5))
        assert demo["total_spent"] == pytest.approx(177.50)
        assert other["total_spent"] == pytest.approx(500.00)
        assert other["transaction_count"] == 1

    def test_sql_injection_in_dates_is_harmless(self, demo_user_id):
        payload = "2000-01-01' OR '1'='1"
        stats = get_summary_stats(demo_user_id, date_from=payload)
        # Treated as a plain string value; nothing crashes and the table survives.
        assert stats["transaction_count"] in (0, 8)
        assert len(expense_snapshot()) == 8


# ------------------------------------------------------------------ #
# Query helpers: get_recent_transactions                              #
# ------------------------------------------------------------------ #

class TestRecentTransactionsFiltered:
    def test_range_returns_only_matching_newest_first(self, demo_user_id):
        items = get_recent_transactions(demo_user_id, date_from=day(1), date_to=day(5))
        assert [i["description"] for i in items] == [DESC[5], DESC[3], DESC[1]]
        dates = [i["date"] for i in items]
        assert dates == sorted(dates, reverse=True)

    def test_inclusive_bounds(self, demo_user_id):
        items = get_recent_transactions(demo_user_id, date_from=day(3), date_to=day(8))
        assert {i["description"] for i in items} == {DESC[3], DESC[5], DESC[8]}

    def test_only_from(self, demo_user_id):
        items = get_recent_transactions(demo_user_id, date_from=day(14))
        assert [i["description"] for i in items] == [DESC[20], DESC[17], DESC[14]]

    def test_only_to(self, demo_user_id):
        items = get_recent_transactions(demo_user_id, date_to=day(1))
        assert [i["description"] for i in items] == [DESC[1]]

    def test_empty_range_returns_empty_list(self, demo_user_id):
        assert get_recent_transactions(demo_user_id, date_from="1999-01-01", date_to="1999-01-31") == []

    def test_limit_still_applies_with_filter(self, demo_user_id):
        items = get_recent_transactions(demo_user_id, limit=2, date_from=day(1), date_to=day(20))
        assert [i["description"] for i in items] == [DESC[20], DESC[17]]

    def test_does_not_return_other_users_rows(self, demo_user_id, empty_user_id):
        insert_expense(empty_user_id, 9.99, "Food", day(2), "Secret snack")
        demo_items = get_recent_transactions(demo_user_id, date_from=day(1), date_to=day(5))
        assert "Secret snack" not in [i["description"] for i in demo_items]
        other_items = get_recent_transactions(empty_user_id, date_from=day(1), date_to=day(5))
        assert [i["description"] for i in other_items] == ["Secret snack"]


# ------------------------------------------------------------------ #
# Query helpers: get_category_breakdown                               #
# ------------------------------------------------------------------ #

class TestCategoryBreakdownFiltered:
    def test_range_only_includes_categories_in_range(self, demo_user_id):
        items = get_category_breakdown(demo_user_id, date_from=day(1), date_to=day(5))
        assert [i["name"] for i in items] == ["Bills", "Food", "Transport"]
        assert items[0]["amount"] == pytest.approx(120.00)

    @pytest.mark.parametrize(
        "start,end",
        [(1, 5), (1, 20), (8, 14), (3, 17), (11, 20), (1, 3)],
    )
    def test_pct_sums_to_100(self, demo_user_id, start, end):
        items = get_category_breakdown(demo_user_id, date_from=day(start), date_to=day(end))
        assert items, "Expected a non-empty breakdown"
        assert sum(i["pct"] for i in items) == 100

    def test_single_category_is_100_percent(self, demo_user_id):
        items = get_category_breakdown(demo_user_id, date_from=day(5), date_to=day(5))
        assert len(items) == 1
        assert items[0]["name"] == "Bills"
        assert items[0]["pct"] == 100

    def test_empty_range_returns_empty_list(self, demo_user_id):
        assert get_category_breakdown(demo_user_id, date_from="1999-01-01", date_to="1999-12-31") == []

    def test_sorted_by_amount_descending(self, demo_user_id):
        items = get_category_breakdown(demo_user_id, date_from=day(1), date_to=day(20))
        amounts = [i["amount"] for i in items]
        assert amounts == sorted(amounts, reverse=True)

    def test_does_not_include_other_users(self, demo_user_id, empty_user_id):
        insert_expense(empty_user_id, 1000.00, "Travel", day(2), "Flight")
        items = get_category_breakdown(demo_user_id, date_from=day(1), date_to=day(5))
        assert "Travel" not in [i["name"] for i in items]
        assert sum(i["pct"] for i in items) == 100


# ------------------------------------------------------------------ #
# Route: auth guard                                                   #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    @pytest.mark.parametrize(
        "params",
        [
            {"from": day(1)},
            {"to": day(5)},
            {"from": day(1), "to": day(5)},
            {"from": "not-a-date"},
        ],
    )
    def test_logged_out_redirects_to_login(self, client, params):
        resp = get(client, **params)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


# ------------------------------------------------------------------ #
# Route: unfiltered behaviour unchanged                               #
# ------------------------------------------------------------------ #

class TestProfileUnfiltered:
    def test_no_params_shows_all_time_totals(self, demo_client):
        resp = get(demo_client)
        assert resp.status_code == 200
        html = html_of(resp)
        assert "₹346.24" in html
        assert ">8<" in html
        assert "Bills" in html

    def test_no_params_shows_all_time_label(self, demo_client):
        html = html_of(get(demo_client)).lower()
        assert "showing all time" in html

    def test_no_params_uses_total_spent_label(self, demo_client):
        html = html_of(get(demo_client))
        assert "Total spent" in html
        assert "Spent in range" not in html

    def test_no_params_lists_every_seed_expense(self, demo_client):
        html = html_of(get(demo_client))
        for desc in DESC.values():
            assert desc in html


# ------------------------------------------------------------------ #
# Route: filter bar                                                   #
# ------------------------------------------------------------------ #

class TestFilterBar:
    def test_filter_bar_has_get_form_and_date_inputs(self, demo_client):
        html = html_of(get(demo_client))
        assert 'method="get"' in html.lower()
        assert 'type="date"' in html
        assert 'name="from"' in html
        assert 'name="to"' in html

    def test_filter_bar_has_apply_clear_and_presets(self, demo_client):
        html = html_of(get(demo_client))
        for label in ("Apply", "Clear", "This month", "Last 3 months", "This year", "All time"):
            assert label in html, f"Missing filter bar element: {label}"

    def test_filter_bar_appears_before_stats_content(self, demo_client):
        html = html_of(get(demo_client))
        assert html.index('name="from"') < html.index("₹346.24")

    def test_inputs_prefilled_with_active_values(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert f'value="{day(1)}"' in html
        assert f'value="{day(5)}"' in html

    def test_inputs_prefilled_when_only_from_given(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(8)}))
        assert f'value="{day(8)}"' in html

    def test_preset_links_use_dates_computed_from_today(self, demo_client):
        html = html_of(get(demo_client))
        assert f"from={first_of_month_back(0)}" in html, "This month preset"
        assert f"from={first_of_month_back(2)}" in html, "Last 3 months preset"
        assert f"from={TODAY.year}-01-01" in html, "This year preset"
        assert f"to={TODAY.isoformat()}" in html

    def test_this_month_preset_prefills_inputs(self, demo_client):
        first = first_of_month_back(0)
        html = html_of(get(demo_client, **{"from": first, "to": TODAY.isoformat()}))
        assert f'value="{first}"' in html
        assert f'value="{TODAY.isoformat()}"' in html

    def test_clear_link_points_to_plain_profile(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert 'href="/profile"' in html


# ------------------------------------------------------------------ #
# Route: filtered results                                             #
# ------------------------------------------------------------------ #

class TestProfileFiltered:
    def test_day1_to_day5_shows_three_expenses_totalling_177_50(self, demo_client):
        resp = get(demo_client, **{"from": day(1), "to": day(5)})
        assert resp.status_code == 200
        html = html_of(resp)
        assert "₹177.50" in html
        assert ">3<" in html
        assert "Bills" in html

    def test_recent_expenses_limited_to_range(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        for n in (1, 3, 5):
            assert DESC[n] in html
        for n in (8, 11, 14, 17, 20):
            assert DESC[n] not in html, f"{DESC[n]} is outside the range"

    def test_category_breakdown_limited_to_range(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(8), "to": day(14)}))
        for name in ("Health", "Entertainment", "Shopping"):
            assert name in html
        for name in ("Transport", "Bills"):
            assert name not in html, f"{name} is outside the range"

    def test_only_from_param(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(17)}))
        assert "₹33.75" in html
        assert DESC[17] in html and DESC[20] in html
        assert DESC[14] not in html

    def test_only_to_param(self, demo_client):
        html = html_of(get(demo_client, to=day(3)))
        assert "₹57.50" in html
        assert DESC[1] in html and DESC[3] in html
        assert DESC[5] not in html

    def test_bounds_are_inclusive(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(5), "to": day(5)}))
        assert DESC[5] in html
        assert DESC[3] not in html and DESC[8] not in html

    def test_active_filter_changes_label_to_spent_in_range(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert "Spent in range" in html

    def test_active_filter_shows_range_label(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert "Showing" in html
        assert "showing all time" not in html.lower()

    def test_spent_this_month_unchanged_by_filter(self, demo_client):
        # Whole seed set is in the current month, so month total stays 346.24
        # even when the filter narrows everything else.
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert "Spent this month" in html
        assert "₹346.24" in html

    def test_spent_this_month_unchanged_by_out_of_month_filter(self, demo_client):
        html = html_of(get(demo_client, **{"from": "1999-01-01", "to": "1999-12-31"}))
        assert "Spent this month" in html
        assert "₹346.24" in html

    def test_clearing_filter_restores_full_totals(self, demo_client):
        get(demo_client, **{"from": day(1), "to": day(5)})
        html = html_of(get(demo_client))
        assert "₹346.24" in html
        assert ">8<" in html


# ------------------------------------------------------------------ #
# Route: empty states                                                 #
# ------------------------------------------------------------------ #

class TestEmptyStates:
    def test_range_with_no_matches_shows_no_expenses_in_range(self, demo_client):
        resp = get(demo_client, **{"from": "1999-01-01", "to": "1999-12-31"})
        assert resp.status_code == 200
        html = html_of(resp)
        assert "No expenses in this range" in html
        assert "Clear filter" in html
        assert "No expenses yet" not in html

    def test_user_with_no_expenses_still_sees_no_expenses_yet(self, empty_client):
        html = html_of(get(empty_client, **{"from": day(1), "to": day(5)}))
        assert "No expenses yet" in html
        assert "No expenses in this range" not in html

    def test_user_with_no_expenses_unfiltered(self, empty_client):
        html = html_of(get(empty_client))
        assert "No expenses yet" in html
        assert "₹0.00" in html

    def test_populated_range_does_not_show_empty_states(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert "No expenses in this range" not in html
        assert "No expenses yet" not in html


# ------------------------------------------------------------------ #
# Route: validation                                                   #
# ------------------------------------------------------------------ #

class TestValidation:
    @pytest.mark.parametrize(
        "params",
        [
            {"from": "not-a-date"},
            {"to": "not-a-date"},
            {"from": "2026-13-01"},
            {"from": "2026-02-30"},
            {"from": "01/02/2026"},
            {"to": "2026/01/01"},
            {"from": "not-a-date", "to": "also-bad"},
        ],
    )
    def test_invalid_date_returns_200_with_error(self, demo_client, params):
        resp = get(demo_client, **params)
        assert resp.status_code == 200
        assert "invalid" in html_of(resp).lower(), "Expected an inline invalid date message"

    def test_invalid_from_shows_all_time_data(self, demo_client):
        html = html_of(get(demo_client, **{"from": "not-a-date"}))
        assert "₹346.24" in html
        assert ">8<" in html
        for desc in DESC.values():
            assert desc in html

    def test_invalid_from_is_not_prefilled(self, demo_client):
        html = html_of(get(demo_client, **{"from": "not-a-date"}))
        assert 'value="not-a-date"' not in html

    def test_from_after_to_returns_200_with_error_and_all_time(self, demo_client):
        resp = get(demo_client, **{"from": "2026-12-31", "to": "2026-01-01"})
        assert resp.status_code == 200
        html = html_of(resp)
        assert "₹346.24" in html
        assert ">8<" in html
        assert "showing all time" in html.lower()

    def test_from_after_to_does_not_prefill_ignored_values(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(20), "to": day(1)}))
        assert f'value="{day(20)}"' not in html
        assert f'value="{day(1)}"' not in html
        assert "Spent in range" not in html

    def test_from_after_to_shows_all_expenses(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(20), "to": day(1)}))
        for desc in DESC.values():
            assert desc in html

    def test_from_equal_to_is_valid(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(5), "to": day(5)}))
        assert DESC[5] in html
        assert "Spent in range" in html

    @pytest.mark.parametrize(
        "payload",
        [
            "' OR 1=1 --",
            "2026-01-01'; DROP TABLE expenses; --",
            "\" OR \"\"=\"",
        ],
    )
    def test_sql_injection_attempts_do_not_error_or_leak(self, demo_client, payload):
        for key in ("from", "to"):
            resp = get(demo_client, **{key: payload})
            assert resp.status_code == 200
        assert len(expense_snapshot()) == 8, "expenses table must be intact"

    def test_very_long_value_does_not_500(self, demo_client):
        resp = get(demo_client, **{"from": "9" * 5000})
        assert resp.status_code == 200

    def test_empty_string_params_do_not_500(self, demo_client):
        resp = demo_client.get("/profile?from=&to=")
        assert resp.status_code == 200
        assert "₹346.24" in html_of(resp)

    def test_unknown_params_are_ignored(self, demo_client):
        resp = get(demo_client, foo="bar")
        assert resp.status_code == 200
        assert "₹346.24" in html_of(resp)


# ------------------------------------------------------------------ #
# Route: per-user isolation and DB side effects                       #
# ------------------------------------------------------------------ #

class TestIsolationAndSideEffects:
    def test_other_users_expenses_never_appear_in_filtered_page(self, demo_client, empty_user_id):
        insert_expense(empty_user_id, 777.77, "Travel", day(2), "Other user flight")
        html = html_of(get(demo_client, **{"from": day(1), "to": day(5)}))
        assert "Other user flight" not in html
        assert "₹777.77" not in html
        assert "₹177.50" in html

    def test_new_user_sees_only_own_expenses_in_range(self, empty_client, empty_user_id):
        insert_expense(empty_user_id, 42.00, "Food", day(2), "My lunch")
        html = html_of(get(empty_client, **{"from": day(1), "to": day(5)}))
        assert "My lunch" in html
        assert "₹42.00" in html
        for desc in DESC.values():
            assert desc not in html

    def test_get_with_filter_performs_no_writes(self, demo_client):
        before = expense_snapshot()
        get(demo_client, **{"from": day(1), "to": day(5)})
        get(demo_client, **{"from": "bad"})
        get(demo_client, **{"from": day(20), "to": day(1)})
        assert expense_snapshot() == before

    def test_filtering_does_not_change_session_user(self, demo_client):
        get(demo_client, **{"from": day(1), "to": day(5)})
        html = html_of(get(demo_client))
        assert "demo@spendly.com" in html


# ------------------------------------------------------------------ #
# Presets: active highlight and year boundary                         #
# ------------------------------------------------------------------ #

class FakeJanuaryDate(date):
    """``date`` whose ``today()`` is 10 January 2026, to test year rollover."""

    @classmethod
    def today(cls):
        return cls(2026, 1, 10)


class TestPresets:
    def test_this_month_preset_is_highlighted(self, demo_client):
        html = html_of(get(demo_client, **{"from": TODAY.replace(day=1).isoformat(),
                                            "to": TODAY.isoformat()}))
        assert html.count("profile-filter-pill--active") == 1
        assert 'profile-filter-pill--active"\n                   aria-current="true">This month' in html

    def test_custom_range_highlights_no_preset(self, demo_client):
        html = html_of(get(demo_client, **{"from": day(2), "to": day(4)}))
        assert "profile-filter-pill--active" not in html

    def test_last_three_months_crosses_year_boundary(self, demo_client, monkeypatch):
        monkeypatch.setattr("app.date", FakeJanuaryDate)
        html = html_of(get(demo_client))
        assert "/profile?from=2025-11-01&amp;to=2026-01-10" in html  # Last 3 months
        assert "/profile?from=2026-01-01&amp;to=2026-01-10" in html  # This month / year
