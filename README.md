# Timekeeping to Payroll Pipeline

A Python pipeline that turns raw biometric punch exports into payroll-ready hours and pay for one cutoff, with an exceptions list HR can clear before payroll runs. It replaces the manual step of copying punches into a spreadsheet, eyeballing in and out times and computing overtime and night differential by hand.

![Report screenshot](screenshot.png)

## What it does
1. **Loads and checks inputs:** employees and schedules, punches, holidays and approved overtime (CSV). Unreadable timestamps and badge IDs that match no employee are flagged, not silently dropped.
2. **Cleans punches:** sorts them (reader exports are not in order) and removes double taps within 2 minutes.
3. **Pairs punches to shifts:** each punch goes to the nearest scheduled shift, so overnight shifts (22:00 to 07:00) pair correctly across midnight.
4. **Computes per day:** regular hours (inside the schedule, less a 1 hour unpaid break, capped at 8), late and undertime minutes, overtime (only when 30+ minutes and only up to the approved hours), night differential hours (22:00 to 06:00), and day type (regular, rest day, special day, regular holiday).
5. **Prices each day:** basic, overtime, night differential and unworked regular holiday pay.
6. **Writes outputs:** `daily_detail.csv`, `payroll_summary.csv`, `exceptions.csv`, a formatted 3-sheet `payroll_cutoff.xlsx` and an HTML report.

## Pay rules used (simplified)
| Rule | Value |
|---|---|
| Hourly rate | daily rate / 8 |
| Rest day or special day worked | 130% |
| Regular holiday worked | 200% |
| Regular holiday not worked | 100% of daily rate |
| Overtime premium | +25% on a regular day, +30% on rest days and holidays |
| Night differential | +10% for hours between 22:00 and 06:00 |
| Overtime threshold | 30 minutes, and must be approved |

These follow common Philippine practice in simplified form and live as constants at the top of `src/timekeeping.py`. Check them against current DOLE rules and company policy before real use. Statutory deductions (SSS, PhilHealth, Pag-IBIG, tax) are out of scope; the output is gross pay for the payroll system.

## Sample run (cutoff Nov 26 to Dec 10, 2026)
25 made-up employees (5 on night shift), 483 punches, Bonifacio Day (regular holiday) and Dec 8 (special day) in the period. Result: PHP 213,987.60 gross, 37.5 approved overtime hours, 434 night differential hours, and 39 exceptions for HR (18 late by 30+ minutes, 10 unapproved overtime, 6 absences, 5 missing punches).

## Run it
```
pip install -r requirements.txt
python src/generate_sample.py   # writes data/*.csv
python src/run.py               # writes output/
pytest -q                       # 13 tests
```

## Tests
13 pytest tests cover double taps, a full day, late and undertime, overtime approval and the 30 minute threshold, an overnight shift that crosses midnight, night hours on day-shift overtime, missing punches, absence vs rest day, regular holiday pay worked and unworked, the rest day premium, and an end-to-end run with an unknown badge and a corrupt row. GitHub Actions runs them and uploads the outputs on every push.

All employees, rates and punches are made up.

Author: Rickris Mariano. License: MIT.
