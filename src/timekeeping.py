"""Timekeeping to payroll engine.

Turns raw biometric punches into payroll-ready hours and pay lines for one cutoff:
deduplicates double taps, pairs in and out punches (including overnight shifts), and
computes regular hours, late and undertime minutes, approved overtime, night
differential, rest day and holiday premiums, plus an exceptions list for HR.

The pay rules follow common Philippine practice in simplified form (see README).
They are parameters, not hard-coded truths: check them with HR before real use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

DOUBLE_TAP_MINUTES = 2
MIN_OT_MINUTES = 30
BREAK_HOURS = 1.0
ND_START, ND_END = time(22, 0), time(6, 0)
ND_RATE = 0.10
# Multiplier on the hourly rate for hours worked on each day type.
DAY_MULT = {"regular": 1.0, "rest": 1.3, "special": 1.3, "regular_holiday": 2.0}
# Overtime premium on top of the day multiplier.
OT_MULT = {"regular": 1.25, "rest": 1.3, "special": 1.3, "regular_holiday": 1.3}


@dataclass(frozen=True)
class Employee:
    emp_id: str
    name: str
    department: str
    daily_rate: float
    shift_start: time
    shift_end: time
    rest_days: frozenset[int]  # 0 = Monday

    @property
    def hourly_rate(self) -> float:
        return self.daily_rate / 8

    @property
    def overnight(self) -> bool:
        return self.shift_end <= self.shift_start


@dataclass
class DayResult:
    emp_id: str
    work_date: date
    day_type: str
    time_in: datetime | None = None
    time_out: datetime | None = None
    reg_hours: float = 0.0
    ot_hours: float = 0.0
    unapproved_ot_hours: float = 0.0
    nd_hours: float = 0.0
    late_min: int = 0
    undertime_min: int = 0
    status: str = "Present"
    pay_basic: float = 0.0
    pay_ot: float = 0.0
    pay_nd: float = 0.0
    pay_holiday_unworked: float = 0.0
    deduction_late_ut: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def gross(self) -> float:
        return round(self.pay_basic + self.pay_ot + self.pay_nd + self.pay_holiday_unworked, 2)


def dedupe(punches: list[datetime], minutes: int = DOUBLE_TAP_MINUTES) -> list[datetime]:
    """Drop punches within `minutes` of the previous kept punch (double taps on the reader)."""
    kept: list[datetime] = []
    for p in sorted(punches):
        if not kept or (p - kept[-1]) > timedelta(minutes=minutes):
            kept.append(p)
    return kept


def shift_window(emp: Employee, d: date) -> tuple[datetime, datetime]:
    start = datetime.combine(d, emp.shift_start)
    end = datetime.combine(d + timedelta(days=1) if emp.overnight else d, emp.shift_end)
    return start, end


def assign_punches(emp: Employee, punches: list[datetime], days: list[date]) -> dict[date, list[datetime]]:
    """Give each punch to the scheduled shift whose window (widened by 4 hours either side) contains it."""
    out: dict[date, list[datetime]] = {d: [] for d in days}
    for p in punches:
        best, best_gap = None, None
        for d in days + [days[0] - timedelta(days=1), days[-1] + timedelta(days=1)]:
            s, e = shift_window(emp, d)
            if s - timedelta(hours=4) <= p <= e + timedelta(hours=4):
                gap = min(abs((p - s).total_seconds()), abs((p - e).total_seconds()))
                if best_gap is None or gap < best_gap:
                    best, best_gap = d, gap
        if best in out:
            out[best].append(p)
    return out


def overlap_hours(a0: datetime, a1: datetime, b0: datetime, b1: datetime) -> float:
    return max(0.0, (min(a1, b1) - max(a0, b0)).total_seconds() / 3600)


def night_hours(t_in: datetime, t_out: datetime) -> float:
    """Hours worked between 22:00 and 06:00."""
    total = 0.0
    d = t_in.date() - timedelta(days=1)
    while datetime.combine(d, ND_START) < t_out:
        total += overlap_hours(t_in, t_out, datetime.combine(d, ND_START), datetime.combine(d + timedelta(days=1), ND_END))
        d += timedelta(days=1)
    return total


def day_type(emp: Employee, d: date, holidays: dict[date, str]) -> str:
    if d in holidays:
        return holidays[d]
    return "rest" if d.weekday() in emp.rest_days else "regular"


def compute_day(emp: Employee, d: date, punches: list[datetime], holidays: dict[date, str],
                approved_ot: dict[tuple[str, date], float]) -> DayResult:
    dt = day_type(emp, d, holidays)
    r = DayResult(emp.emp_id, d, dt)
    rate = emp.hourly_rate
    p = dedupe(punches)

    if not p:
        if dt == "regular":
            r.status = "Absent"
        elif dt == "regular_holiday":
            r.status = "Holiday (not worked)"
            r.pay_holiday_unworked = round(emp.daily_rate, 2)
        else:
            r.status = "Rest day" if dt == "rest" else "Holiday (not worked)"
        return r
    if len(p) == 1:
        r.status = "Missing punch"
        r.time_in = p[0]
        r.notes.append("Only one punch; hours held until HR confirms")
        return r
    if len(p) > 2:
        r.notes.append(f"{len(p)} punches; used first and last")

    t_in, t_out = p[0], p[-1]
    r.time_in, r.time_out = t_in, t_out
    s, e = shift_window(emp, d)

    worked_in_window = overlap_hours(t_in, t_out, s, e)
    r.reg_hours = round(max(0.0, min(8.0, worked_in_window - BREAK_HOURS)), 2)
    if dt == "regular":
        r.late_min = max(0, int((t_in - s).total_seconds() // 60))
        r.undertime_min = max(0, int((e - t_out).total_seconds() // 60))

    extra = max(0.0, (t_out - e).total_seconds() / 3600)
    if extra * 60 >= MIN_OT_MINUTES:
        allowed = approved_ot.get((emp.emp_id, d), 0.0)
        r.ot_hours = round(min(extra, allowed), 2)
        r.unapproved_ot_hours = round(extra - r.ot_hours, 2)
        if r.unapproved_ot_hours > 0:
            r.notes.append(f"{r.unapproved_ot_hours:g} h overtime without approval, not paid")

    paid_end = e + timedelta(hours=r.ot_hours)
    # Night hours inside paid time; the unpaid break is assumed to fall in the shift, so cap at paid hours.
    r.nd_hours = round(min(night_hours(max(t_in, s), min(t_out, paid_end)), r.reg_hours + r.ot_hours), 2)

    mult = DAY_MULT[dt]
    r.pay_basic = round(r.reg_hours * rate * mult, 2)
    r.pay_ot = round(r.ot_hours * rate * mult * OT_MULT[dt], 2)
    r.pay_nd = round(r.nd_hours * rate * mult * ND_RATE, 2)
    if dt == "regular_holiday" and r.reg_hours == 0:
        r.pay_holiday_unworked = round(emp.daily_rate, 2)
    if dt == "regular":
        r.deduction_late_ut = round((r.late_min + r.undertime_min) / 60 * rate, 2)
        # Late and undertime are already outside the paid window; this field is for reporting only.
    if dt != "regular":
        r.status = {"rest": "Worked rest day", "special": "Worked special day", "regular_holiday": "Worked holiday"}[dt]
    return r


def exceptions(results: list[DayResult]) -> list[dict]:
    rows = []
    for r in results:
        if r.status in ("Absent", "Missing punch"):
            rows.append({"emp_id": r.emp_id, "date": r.work_date.isoformat(), "issue": r.status, "detail": "; ".join(r.notes)})
        if r.unapproved_ot_hours > 0:
            rows.append({"emp_id": r.emp_id, "date": r.work_date.isoformat(), "issue": "Unapproved overtime",
                         "detail": f"{r.unapproved_ot_hours:g} h worked past shift end"})
        if r.late_min >= 30:
            rows.append({"emp_id": r.emp_id, "date": r.work_date.isoformat(), "issue": "Late 30+ min", "detail": f"{r.late_min} min late"})
        if any("punches; used" in n for n in r.notes):
            rows.append({"emp_id": r.emp_id, "date": r.work_date.isoformat(), "issue": "Extra punches", "detail": "; ".join(r.notes)})
    return rows


def run_cutoff(employees: list[Employee], punches: dict[str, list[datetime]], start: date, end: date,
               holidays: dict[date, str], approved_ot: dict[tuple[str, date], float]) -> list[DayResult]:
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    results = []
    for emp in employees:
        by_day = assign_punches(emp, dedupe(punches.get(emp.emp_id, [])), days)
        for d in days:
            results.append(compute_day(emp, d, by_day[d], holidays, approved_ot))
    return results


def summarize(employees: list[Employee], results: list[DayResult]) -> list[dict]:
    by = {e.emp_id: e for e in employees}
    rows = []
    for emp_id, emp in by.items():
        mine = [r for r in results if r.emp_id == emp_id]
        rows.append({
            "emp_id": emp_id, "name": emp.name, "department": emp.department, "daily_rate": emp.daily_rate,
            "days_present": sum(1 for r in mine if r.reg_hours > 0),
            "absences": sum(1 for r in mine if r.status == "Absent"),
            "missing_punches": sum(1 for r in mine if r.status == "Missing punch"),
            "reg_hours": round(sum(r.reg_hours for r in mine), 2),
            "ot_hours": round(sum(r.ot_hours for r in mine), 2),
            "nd_hours": round(sum(r.nd_hours for r in mine), 2),
            "late_min": sum(r.late_min for r in mine),
            "undertime_min": sum(r.undertime_min for r in mine),
            "pay_basic": round(sum(r.pay_basic for r in mine), 2),
            "pay_ot": round(sum(r.pay_ot for r in mine), 2),
            "pay_nd": round(sum(r.pay_nd for r in mine), 2),
            "pay_holiday": round(sum(r.pay_holiday_unworked for r in mine), 2),
            "gross_pay": round(sum(r.gross for r in mine), 2),
        })
    return rows
