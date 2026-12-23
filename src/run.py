"""Run one payroll cutoff from the CSV inputs in data/ and write the outputs to output/.

Usage: python src/run.py [data_dir] [output_dir]
Outputs: daily_detail.csv, payroll_summary.csv, exceptions.csv, payroll_cutoff.xlsx, report.html
"""
from __future__ import annotations

import csv
import html
import sys
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import timekeeping as tk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
START, END = date(2026, 11, 26), date(2026, 12, 10)


def load(data: Path):
    emps = []
    with open(data / "employees.csv", newline="") as f:
        for r in csv.DictReader(f):
            emps.append(tk.Employee(r["emp_id"], r["name"], r["department"], float(r["daily_rate"]),
                                    time.fromisoformat(r["shift_start"]), time.fromisoformat(r["shift_end"]),
                                    frozenset(int(x) for x in r["rest_days"].split(",") if x)))
    punches: dict[str, list[datetime]] = {}
    bad = []
    with open(data / "punches.csv", newline="") as f:
        for n, r in enumerate(csv.DictReader(f), start=2):
            try:
                punches.setdefault(r["emp_id"].strip(), []).append(datetime.fromisoformat(r["timestamp"].strip()))
            except ValueError:
                bad.append(n)
    holidays = {}
    with open(data / "holidays.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["type"] not in tk.DAY_MULT:
                raise ValueError(f"unknown holiday type {r['type']!r}")
            holidays[date.fromisoformat(r["date"])] = r["type"]
    approved = {}
    with open(data / "ot_approvals.csv", newline="") as f:
        for r in csv.DictReader(f):
            approved[(r["emp_id"], date.fromisoformat(r["date"]))] = float(r["approved_hours"])
    known = {e.emp_id for e in emps}
    unknown = sorted(set(punches) - known)
    return emps, punches, holidays, approved, bad, unknown


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def detail_rows(results, emps):
    names = {e.emp_id: e.name for e in emps}
    fmt = lambda t: t.strftime("%Y-%m-%d %H:%M") if t else ""
    return [{"emp_id": r.emp_id, "name": names[r.emp_id], "date": r.work_date.isoformat(), "day_type": r.day_type,
             "status": r.status, "time_in": fmt(r.time_in), "time_out": fmt(r.time_out), "reg_hours": r.reg_hours,
             "ot_hours": r.ot_hours, "nd_hours": r.nd_hours, "late_min": r.late_min, "undertime_min": r.undertime_min,
             "gross": r.gross, "notes": "; ".join(r.notes)} for r in results]


def write_xlsx(path: Path, sheets: dict[str, list[dict]]) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    head_fill = PatternFill("solid", fgColor="1F4E79")
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        if not rows:
            ws.append(["No rows"])
            continue
        cols = list(rows[0])
        ws.append([c.replace("_", " ").title() for c in cols])
        for r in rows:
            ws.append([r[c] for c in cols])
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center")
        for i, c in enumerate(cols, 1):
            width = max(len(str(c)), *(len(str(r[c])) for r in rows)) + 2
            ws.column_dimensions[get_column_letter(i)].width = min(width, 45)
            if c.startswith("pay") or c in ("gross_pay", "gross", "daily_rate"):
                for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                    row[0].number_format = "#,##0.00"
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    wb.properties.creator = "Rickris Mariano"
    wb.properties.lastModifiedBy = "Rickris Mariano"
    wb.save(path)


def write_html(path: Path, summary, exc, results, bad, unknown) -> None:
    total = sum(r["gross_pay"] for r in summary)
    cards = [("Employees", len(summary)), ("Gross pay (cutoff)", f"PHP {total:,.2f}"),
             ("Overtime paid", f"{sum(r['ot_hours'] for r in summary):g} h"), ("Night diff hours", f"{sum(r['nd_hours'] for r in summary):g} h"),
             ("Exceptions for HR", len(exc))]
    card_html = "".join(f'<div class="card"><div class="k">{k}</div><div class="v">{v}</div></div>' for k, v in cards)
    top = sorted(summary, key=lambda r: -r["gross_pay"])[:10]
    cols = ["emp_id", "name", "department", "days_present", "reg_hours", "ot_hours", "nd_hours", "late_min", "gross_pay"]
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(f'{r[c]:,.2f}' if c == 'gross_pay' else str(r[c]))}</td>" for c in cols) + "</tr>" for r in top)
    issue_counts = Counter(e["issue"] for e in exc)
    issues = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in issue_counts.most_common())
    ex_rows = "".join(f"<tr><td>{e['emp_id']}</td><td>{e['date']}</td><td>{html.escape(e['issue'])}</td><td>{html.escape(e['detail'])}</td></tr>" for e in exc[:9])
    status = Counter(r.status for r in results)
    stat_rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in status.most_common())
    checks = f"{len(bad)} unreadable punch rows, {len(unknown)} unknown badge IDs"
    css = (ROOT / "src" / "report.css").read_text()
    path.write_text(f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Payroll cutoff report</title><style>{css}</style></head><body>
<header><h1>Timekeeping to Payroll: Cutoff Nov 26 to Dec 10, 2026</h1><p>Raw biometric punches turned into payroll-ready hours, premiums and an HR exceptions list. Sample data only. Input checks: {checks}.</p></header>
<main><div class="cards">{card_html}</div>
<section><h2>Top 10 employees by gross pay</h2><table><thead><tr>{''.join(f'<th>{c.replace("_", " ")}</th>' for c in cols)}</tr></thead><tbody>{trs}</tbody></table></section>
<div class="grid"><section><h2>Exceptions to review before payroll</h2><table><thead><tr><th>Emp</th><th>Date</th><th>Issue</th><th>Detail</th></tr></thead><tbody>{ex_rows}</tbody></table>
<p class="note">{len(exc)} in total, all in exceptions.csv</p></section>
<section style="flex:0.55"><h2>Exceptions by type</h2><table><tbody>{issues}</tbody></table><h2 style="margin-top:14px">Day status count</h2><table><tbody>{stat_rows}</tbody></table></section></div>
</main></body></html>""", encoding="utf-8")


def main(data: Path, out: Path) -> dict:
    emps, punches, holidays, approved, bad, unknown = load(data)
    results = tk.run_cutoff(emps, punches, START, END, holidays, approved)
    summary = tk.summarize(emps, results)
    exc = tk.exceptions(results)
    exc += [{"emp_id": u, "date": "", "issue": "Unknown badge", "detail": "Punches for an ID not in employees.csv"} for u in unknown]
    exc += [{"emp_id": "", "date": "", "issue": "Bad row", "detail": f"punches.csv line {n} has an unreadable timestamp"} for n in bad]
    out.mkdir(parents=True, exist_ok=True)
    detail = detail_rows(results, emps)
    write_csv(out / "daily_detail.csv", detail)
    write_csv(out / "payroll_summary.csv", summary)
    write_csv(out / "exceptions.csv", exc)
    write_xlsx(out / "payroll_cutoff.xlsx", {"Summary": summary, "Daily detail": detail, "Exceptions": exc})
    write_html(out / "report.html", summary, exc, results, bad, unknown)
    return {"employees": len(summary), "gross": round(sum(r["gross_pay"] for r in summary), 2), "exceptions": len(exc)}


if __name__ == "__main__":
    data = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "output"
    print(main(data, out))
