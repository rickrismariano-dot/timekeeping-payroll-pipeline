"""Write made-up sample inputs for one cutoff (Nov 26 to Dec 10, 2026) into data/."""
from __future__ import annotations

import csv
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START, END = date(2026, 11, 26), date(2026, 12, 10)
NAMES = ["Aira Santos", "Bong Reyes", "Cora Lim", "Dino Cruz", "Eva Garcia", "Fritz Uy", "Gina Ramos", "Hans Torres",
         "Iris Mendoza", "Jomar Dela Cruz", "Kaye Aquino", "Lito Bautista", "Mika Flores", "Noel Ocampo", "Ofelia Tan",
         "Pia Navarro", "Quin Villanueva", "Rhea Castillo", "Sonny Diaz", "Tina Robles", "Ugo Salazar", "Vilma Perez",
         "Wally Ong", "Xyza Morales", "Yuri Gonzales"]


def main(seed: int = 7) -> None:
    rng = random.Random(seed)
    data = ROOT / "data"
    data.mkdir(exist_ok=True)
    emps = []
    for i, name in enumerate(NAMES, 1):
        night = i % 5 == 0
        dept = "Security" if night else rng.choice(["Operations", "Warehouse", "Admin", "Customer Care"])
        start, end = ("22:00", "07:00") if night else rng.choice([("08:00", "17:00"), ("09:00", "18:00")])
        rest = "5,6" if not night else rng.choice(["0,1", "2,3"])
        emps.append({"emp_id": f"E{i:03d}", "name": name, "department": dept, "daily_rate": rng.choice([695, 695, 750, 820, 900]),
                     "shift_start": start, "shift_end": end, "rest_days": rest})
    with open(data / "employees.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(emps[0]))
        w.writeheader()
        w.writerows(emps)

    holidays = [("2026-11-30", "regular_holiday", "Bonifacio Day"), ("2026-12-08", "special", "Feast of the Immaculate Conception")]
    with open(data / "holidays.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "type", "name"])
        w.writerows(holidays)
    hol = {date.fromisoformat(h[0]) for h in holidays}

    punches, approvals = [], []
    d = START
    while d <= END:
        for e in emps:
            rest = {int(x) for x in e["rest_days"].split(",")}
            s = datetime.combine(d, time.fromisoformat(e["shift_start"]))
            en = datetime.combine(d, time.fromisoformat(e["shift_end"]))
            if en <= s:
                en += timedelta(days=1)
            off = d.weekday() in rest or d in hol
            if off and rng.random() > 0.08:  # a few people work rest days or holidays
                continue
            if not off and rng.random() < 0.03:  # absent
                continue
            t_in = s + timedelta(minutes=rng.choice([-25, -15, -10, -5, -2, 0, 3, 8, 12, 41]) if rng.random() < 0.9 else rng.randint(-30, -5))
            ot = rng.random() < 0.15
            t_out = en + timedelta(minutes=rng.randint(0, 20) if not ot else rng.choice([60, 90, 120, 150]))
            if rng.random() < 0.04:
                t_out = en - timedelta(minutes=rng.randint(30, 90))  # left early
            punches.append((e["emp_id"], t_in, "Lobby-01"))
            if rng.random() < 0.05:
                punches.append((e["emp_id"], t_in + timedelta(seconds=40), "Lobby-01"))  # double tap
            if rng.random() < 0.03:
                continue  # forgot to punch out
            punches.append((e["emp_id"], t_out, "Lobby-02"))
            if ot and rng.random() < 0.75:
                approvals.append((e["emp_id"], d.isoformat(), round((t_out - en).total_seconds() / 3600, 2)))
        d += timedelta(days=1)
    rng.shuffle(punches)  # exports from readers are not always in order
    with open(data / "punches.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["emp_id", "timestamp", "device"])
        for emp_id, ts, dev in punches:
            w.writerow([emp_id, ts.strftime("%Y-%m-%d %H:%M:%S"), dev])
    with open(data / "ot_approvals.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["emp_id", "date", "approved_hours"])
        w.writerows(approvals)
    print(f"wrote {len(emps)} employees, {len(punches)} punches, {len(approvals)} OT approvals")


if __name__ == "__main__":
    main()
