"""Seed a fresh checkout with fictional applications only."""
from datetime import date, timedelta
import engine as e

def seed():
    p = e.profile()
    if not p["demo"] or (e.HOME / "jobs.db").exists():
        raise SystemExit("Use a fresh checkout without private data.")
    c = e.db()
    today = date.today()
    with c:
        for i, (company, role, status) in enumerate([
            ("Cedar Labs", "Data Science", "面试中"),
            ("Orbit Studio", "Product Analytics", "测评"),
            ("Aster Cloud", "Data Engineering", "已投递"),
            ("Bluepeak", "Research Analyst", "已投递"),
            ("Northstar", "Business Intelligence", "待提交"),
            ("Pine Metrics", "Data Analyst", "待审核"),
        ], 1):
            job = dict(company=company, title=role + " Intern Summer 2027",
                       url=f"https://example.org/jobs/{i}", location="Seattle, WA",
                       manual=True, source="Demo", posted=str(today),
                       description="Data Science Master. Python, SQL, Tableau and sales data analysis.")
            e.ingest(c, [job], p, e.config(c), {"新增": 0})
            j = next(x for x in e.rows(c) if x["company"] == company)
            j["status"] = status
            if i <= 4:
                j["applied"] = str(today - timedelta(days=i))
            if i == 1:
                j.update(reply=True, interview="Technical interview")
            e.save(c, j)
    e.export(c)
    c.close()

if __name__ == "__main__":
    seed()
