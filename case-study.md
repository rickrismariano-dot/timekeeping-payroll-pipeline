# Timekeeping to Payroll Pipeline

**Type:** Data pipeline (Python, openpyxl, pytest, GitHub Actions)

**Problem:** Biometric readers export raw punches: out of order, with double taps, missing punch-outs and night shifts that cross midnight. HR then spends each cutoff matching ins and outs by hand and computing overtime, night differential and holiday pay in a spreadsheet, where one wrong formula changes someone's pay.

**What I built:** A pipeline that cleans and pairs punches to each employee's schedule, computes regular hours, late and undertime, approved overtime, night differential and rest day and holiday premiums, then writes a payroll-ready summary, a day-by-day detail, a formatted Excel workbook and an exceptions list for HR to clear first. Pay rules are parameters at the top of one file, and 13 tests pin down the tricky cases such as midnight-crossing shifts and unapproved overtime.

**Result on the sample cutoff:** 483 punches for 25 employees became PHP 213,987.60 of gross pay in under a second, with 39 exceptions (unapproved overtime, absences, missing punches, heavy lateness) surfaced for review instead of buried in a sheet.

**Skills shown:** ETL and data cleaning, business rules in code, Philippine payroll concepts, Excel automation, testing edge cases, CI.

All data is made up.
