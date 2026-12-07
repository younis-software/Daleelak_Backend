from datetime import datetime

import pytest

from recommendation_engine.hours import OpeningHours, parse_day_cell

THIN = "\u2009"


def test_both_periods_given():
    day = parse_day_cell(f"10:00 ص{THIN}–{THIN}10:00 م")
    assert day.kind == "ranges" and day.ranges == ((600, 1320),)


def test_start_inherits_end_period():
    assert parse_day_cell("12:00–10:00 م").ranges == ((720, 1320),)
    assert parse_day_cell("1:00–10:00 م").ranges == ((780, 1320),)
    assert parse_day_cell("9:00–11:30 ص").ranges == ((540, 690),)


def test_inherited_start_flips_when_it_would_exceed_end():
    assert parse_day_cell("10:00–2:00 م").ranges == ((600, 840),)


def test_midnight_end_and_overnight_ranges():
    assert parse_day_cell("9:00 ص – 12:00 ص").ranges == ((540, 1440),)
    assert parse_day_cell("4:00 م – 1:00 ص").ranges == ((960, 1500),)
    assert parse_day_cell("2:30 م – 8:30 ص").ranges == ((870, 1950),)
    assert parse_day_cell("12:00 ص – 10:00 م").ranges == ((0, 1320),)


def test_multiple_ranges():
    day = parse_day_cell("11:00 ص – 3:00 م, 8:00–10:00 م")
    assert day.ranges == ((660, 900), (1200, 1320))


def test_24_hours_closed_and_unknown():
    assert parse_day_cell("نعمل على مدار 24 ساعة").kind == "open_24h"
    assert parse_day_cell("مغلق").kind == "closed"
    for empty in ("", None, "   "):
        assert parse_day_cell(empty).kind == "unknown"


@pytest.mark.parametrize("garbage", ["soon", "9-5", "9:00 ص", "25:00 ص – 3:00 م", "9:75 ص – 3:00 م", "10:00 – 11:00"])
def test_unparseable_text_is_unknown_not_guessed(garbage):
    assert parse_day_cell(garbage).kind == "unknown"


def test_arabic_digits_are_understood():
    assert parse_day_cell("٩:٠٠ ص – ٥:٠٠ م").ranges == ((540, 1020),)


def hours_for(cells):
    return OpeningHours.from_cells(cells)


def test_is_open_at_basic_and_weekday_mapping():
    cells = ["9:00 ص – 5:00 م", "9:00 ص – 5:00 م", "9:00 ص – 5:00 م", "9:00 ص – 5:00 م", "مغلق", "9:00 ص – 5:00 م", "9:00 ص – 5:00 م"]
    h = hours_for(cells)
    assert h.is_open_at(datetime(2026, 11, 18, 12, 0)) is True
    assert h.is_open_at(datetime(2026, 11, 18, 8, 59)) is False
    assert h.is_open_at(datetime(2026, 11, 18, 17, 0)) is False
    assert h.is_open_at(datetime(2026, 11, 20, 12, 0)) is False


def test_overnight_spill_from_previous_day():
    cells = ["4:00 م – 3:00 ص"] * 7
    h = hours_for(cells)
    assert h.is_open_at(datetime(2026, 11, 18, 1, 30)) is True
    assert h.is_open_at(datetime(2026, 11, 18, 3, 30)) is False
    assert h.is_open_at(datetime(2026, 11, 18, 18, 0)) is True


def test_unknown_hours_return_none_never_open_or_closed():
    h = OpeningHours.unknown()
    assert h.is_open_at(datetime(2026, 11, 18, 12, 0)) is None
    assert h.any_known is False


def test_closed_today_but_unknown_yesterday_is_unknown_in_early_morning():
    cells = [None, "مغلق", None, None, None, None, None]
    assert hours_for(cells).is_open_at(datetime(2026, 11, 17, 2, 0)) is None
    assert hours_for(cells).is_open_at(datetime(2026, 11, 17, 14, 0)) is False


def test_24h_day_is_open_any_time():
    h = hours_for(["نعمل على مدار 24 ساعة"] * 7)
    assert h.is_open_at(datetime(2026, 11, 18, 3, 33)) is True
