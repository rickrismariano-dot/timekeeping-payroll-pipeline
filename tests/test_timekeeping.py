import csv
import shutil
import sys
from datetime import date, datetime, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import timekeeping as tk  # noqa: E402
import run  # noqa: E402

DAY = tk.Employee("E1", "Day Worker", "Ops", 800.0, time(8), time(17), frozenset({5, 6}))
NIGHT = tk.Employee("E2", "Night Guard", "Security", 800.0, time(22), time(7), frozenset({5, 6}))
WED = date(2026, 12, 2)  # a Wednesday
dt = lambda s: datetime.fromisoformat(s)


def day(emp, punches, d=WED, holidays=None, ot=None):
    return tk.compute_day(emp, d, [dt(p) for p in punches], holidays or {}, ot or {})


def test_double_tap_removed():
    assert tk.dedupe([dt("2026-12-02 08:00:00"), dt("2026-12-02 08:00:40"), dt("2026-12-02 17:00:00")]) == [dt("2026-12-02 08:00:00"), dt("2026-12-02 17:00:00")]


def test_full_regular_day():
    r = day(DAY, ["2026-12-02 07:55", "2026-12-02 17:02"])
    assert (r.reg_hours, r.late_min, r.undertime_min, r.ot_hours) == (8.0, 0, 0, 0.0)
    assert r.pay_basic == 800.0


def test_late_and_undertime():
    r = day(DAY, ["2026-12-02 08:20", "2026-12-02 16:30"])
    assert r.late_min == 20 and r.undertime_min == 30
    assert r.reg_hours == pytest.approx(9 - 20 / 60 - 0.5 - 1, abs=0.01)


def test_overtime_needs_approval():
    punches = ["2026-12-02 08:00", "2026-12-02 19:00"]
    unapproved = day(DAY, punches)
    assert unapproved.ot_hours == 0 and unapproved.unapproved_ot_hours == 2
    approved = day(DAY, punches, ot={("E1", WED): 1.5})
    assert approved.ot_hours == 1.5 and approved.unapproved_ot_hours == 0.5
    assert approved.pay_ot == round(1.5 * 100 * 1.25, 2)


def test_short_overtime_ignored():
    r = day(DAY, ["2026-12-02 08:00", "2026-12-02 17:20"], ot={("E1", WED): 2})
    assert r.ot_hours == 0 and r.unapproved_ot_hours == 0


def test_overnight_shift_pairs_across_midnight():
    results = tk.run_cutoff([NIGHT], {"E2": [dt("2026-12-03 07:01"), dt("2026-12-02 21:58")]}, WED, WED, {}, {})
    r = results[0]
    assert r.time_in == dt("2026-12-02 21:58") and r.time_out == dt("2026-12-03 07:01")
    assert r.reg_hours == 8.0
    assert r.nd_hours == 8.0
    assert r.pay_nd == round(8 * 100 * 0.10, 2)


def test_night_hours_for_day_shift_overtime():
    assert tk.night_hours(dt("2026-12-02 17:00"), dt("2026-12-02 23:30")) == pytest.approx(1.5)


def test_missing_punch_held():
    r = day(DAY, ["2026-12-02 08:00"])
    assert r.status == "Missing punch" and r.gross == 0
    assert tk.exceptions([r])[0]["issue"] == "Missing punch"


def test_absent_on_workday_but_not_rest_day():
    assert day(DAY, []).status == "Absent"
    assert day(DAY, [], d=date(2026, 12, 5)).status == "Rest day"


def test_regular_holiday_unworked_is_paid():
    r = day(DAY, [], d=date(2026, 11, 30), holidays={date(2026, 11, 30): "regular_holiday"})
    assert r.pay_holiday_unworked == 800.0


def test_regular_holiday_worked_pays_double():
    r = day(DAY, ["2026-11-30 08:00", "2026-11-30 17:00"], d=date(2026, 11, 30), holidays={date(2026, 11, 30): "regular_holiday"})
    assert r.pay_basic == 1600.0 and r.late_min == 0


def test_rest_day_work_premium():
    r = day(DAY, ["2026-12-05 08:00", "2026-12-05 17:00"], d=date(2026, 12, 5))
    assert r.status == "Worked rest day" and r.pay_basic == 1040.0


def test_end_to_end_with_bad_rows(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(ROOT / "data", data)
    with open(data / "punches.csv", "a", newline="") as f:
        w = csv.writer(f)
        w.writerow(["E999", "2026-12-02 08:00:00", "Lobby-01"])
        w.writerow(["E001", "not a date", "Lobby-01"])
    result = run.main(data, tmp_path / "out")
    assert result["employees"] == 25 and result["gross"] > 0
    issues = {r["issue"] for r in csv.DictReader(open(tmp_path / "out" / "exceptions.csv"))}
    assert {"Unknown badge", "Bad row"} <= issues
    assert (tmp_path / "out" / "payroll_cutoff.xlsx").stat().st_size > 5000
