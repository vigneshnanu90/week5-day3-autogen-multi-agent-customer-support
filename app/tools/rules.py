"""Business-rule constants shared by tools and confirmation executors (mirrors app/data/policies/*.md)."""

from datetime import date, datetime

RETURN_WINDOW_DAYS = {"electronics": 7}
DEFAULT_RETURN_WINDOW_DAYS = 10
NON_RETURNABLE_CATEGORIES = {"innerwear", "personal_care", "gift_card", "software"}
DAMAGE_REPORT_HOURS = 48
ELECTRONICS_DOA_DAYS = 7
CANCELLABLE_STATUSES = {"placed", "packed"}
EDITABLE_STATUSES = {"placed"}
REATTEMPT_STATUSES = {"delivery_failed", "out_for_delivery"}
GOODWILL_CAPS_INR = {"delay": 200.0, "damaged_or_wrong": 500.0, "repeat_issue": 500.0}
MIN_REDEEM_POINTS = 400
MAX_ITEM_QTY = 5


def return_window_days(category: str) -> int:
    return RETURN_WINDOW_DAYS.get(category, DEFAULT_RETURN_WINDOW_DAYS)


def window_end(delivered_at: datetime | None, days: int) -> date | None:
    if delivered_at is None:
        return None
    from datetime import timedelta

    return (delivered_at + timedelta(days=days)).date()
