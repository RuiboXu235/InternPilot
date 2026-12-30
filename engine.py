import re, json, sqlite3, os, time, hashlib, tempfile
from datetime import datetime, date
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from pilot import pack, receipts, match, materials, sources
from pilot.url import canonical
from pilot.details import description

HOME = Path(__file__).resolve().parent / "private"
URL = "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"
W = {
    "技能": 30,
    "经历": 25,
    "专业学历": 15,
    "毕业与实习时间": 15,
    "行业方向": 10,
    "地点": 5,
}
K = "data science,data scientist,data analy,data process,data engineer,business intelligence,business analy,machine learning,AI,ML,research analyst,quantitative research,statistical analyst,operations research,risk analytics,financial data,healthcare data,analytics,BI intern,artificial intelligence"


def profile():
    path = HOME / "profile.json"
    demo = not path.exists()
    if demo:
        path = Path(__file__).with_name("profile.example.json")
    p = json.loads(path.read_text(encoding="utf-8-sig"))
    p["demo"] = demo
    p["resume"] = "\n".join([
        p["name"], p["phone"] + " | " + p["email"],
        "EDUCATION", p["education"], "EXPERIENCE", p["experience"],
        "SKILLS", p["skills"],
    ])
    return p


def db():
    HOME.mkdir(exist_ok=True, parents=True)
    c = sqlite3.connect(HOME / "jobs.db", timeout=60)
    c.executescript(
        "CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,data TEXT); CREATE TABLE IF NOT EXISTS aliases(k TEXT PRIMARY KEY,id INTEGER); CREATE TABLE IF NOT EXISTS config(k TEXT PRIMARY KEY,v TEXT);"
    )
    return c


def config(c):
    return dict(
        dict(weights=W, keywords=K, boards=sources.DEFAULT_SOURCES),
        **{k: json.loads(v) for k, v in c.execute("select * from config")},
    )


def rows(c):
    return [
        json.loads(x[0])
        for x in c.execute("select data from jobs where data is not null")
    ]


def save(c, j):
    j["rev"] = j.get("rev", 0) + 1
    c.execute(
        "update jobs set data=? where id=?",
        (json.dumps(j, ensure_ascii=False), j["id"]),
    )


def stamp(ts):
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds") if ts else ""


def github(data):
    for a in data:
        if "Summer 2027" in a["terms"]:
            yield dict(
                uid=a["id"],
                source="Simplify GitHub",
                company=a["company_name"],
                title=a["title"],
                location=" / ".join(a["locations"]),
                url=a["url"],
                active=a["active"] and a.get("is_visible", True),
                posted=stamp(a.get("date_posted")),
                updated=stamp(a.get("date_updated")),
                visa=a.get("sponsorship", "Other"),
                degrees=a.get("degrees", []),
                category=a["category"],
                description="",
            )


def wanted(j, k):
    t = j["title"] + " " + j.get("description", "")
    return bool(
        re.search(
            "|".join(
                r"\b" + re.escape(x.strip()) + (r"\b" if len(x.strip()) <= 3 else "")
                for x in k.split(",")
                if x.strip()
            ),
            t,
            re.I,
        )
        and (
            j.get("uid")
            or re.search(r"\bintern(ship)?s?\b|summer analyst|co-op", t, re.I)
        )
    ) or match.relevant(j)


def score(j, p, w):
    text = j["description"]
    x = dict(j)
    if j.get("uid"):
        x["title"] += " Summer 2027"
    r = match.evaluate(x, p)
    b = [a for a in r["blockers"] if "担保" not in a and "赞助" not in a]
    q = r["questions"]
    if re.search(r"^Ph\.?D\b", j["title"], re.I):
        b.append("博士专属岗位")
    if not j.get("active", True):
        b.append("岗位已关闭或已隐藏")
    if re.search(
        r"citizenship required|requires? (?:u\.?s\.? )?citizenship|must be (?:a )?u\.?s\.? citizen|us citizens only",
        j["description"] + " " + j.get("visa", ""),
        re.I,
    ):
        b.append("要求美国公民身份，请核实资格")
    if j.get("degrees") and not re.search("master|graduate", str(j["degrees"]), re.I):
        q.append("仓库学历标签未列硕士，请确认官网接受该学位。")
    if re.search(
        r"no.{0,20}sponsor|not.{0,30}sponsor|without.{0,30}sponsor", text, re.I
    ):
        q.append("原文可能限制赞助，请区别未来 H-1B 和当前 CPT。")
    q.append("请确认本岗位接受你的实际工作许可及 CPT 安排，并核实未来赞助限制。")
    if j.get("deadline") and j["deadline"] < str(date.today()):
        b.append("截止日期已过")
    if j.get("duplicate"):
        q.append("疑似重复，请确认与记录 " + str(j["duplicate"]) + " 是不同招聘编号。")
    text = j["description"]
    hits = r["matched"]
    exp = p["experience"].lower()
    terms = [
        "research",
        "analysis",
        "data",
        "regression",
        "market",
        "investment",
        "sales",
        "statistical",
        "excel",
        "clinical",
        "report",
        "presentation",
        "mortality",
        "vehicle",
        "competitive",
        "industry",
    ]
    evidence = [a for a in terms if a in exp and re.search(r"\b" + a, text, re.I)]
    deg = match._degrees(text)
    grad = match._graduation(text, p["graduation"])
    region = match._location(j["location"])
    values = [
        len(hits) / max(1, len(hits) + len(r["missing"])),
        min(1, len(evidence) / 4),
        0.6 * bool(re.search("data science|related field|math|statistics", text, re.I))
        + 0.4 * ("Master" in deg or "Master's" in j.get("degrees", [])),
        0.6 * (match._term(x["title"], text) == "yes")
        + 0.4 * {"yes": 1, "none": 0.5}.get(grad, 0),
        1 if match._role(x)[0] else 0.6,
        1 if region == "us" else 0.5 if region != "foreign" else 0,
    ]
    parts = {k: round(w[k] * v, 1) for k, v in zip(W, values)}
    n = min(100, round(sum(parts.values())))
    j.update(
        score=n,
        tier=(
            "优先申请"
            if n >= 85
            else "推荐申请" if n >= 70 else "人工审核" if n >= 55 else "暂时跳过"
        ),
        blocked=b,
        questions=list(dict.fromkeys(q)),
        reason="  ".join(f"{k} {v}/{w[k]}" for k, v in parts.items()),
        evidence=evidence,
        matched=hits,
        missing=r["missing"],
        needs_letter=r["needs_letter"],
        role=r["category"] if r["category"] != "待核对" else j.get("category", "其他"),
    )
    if not j.get("applied") and not b:
        j["version"] = documents(j, p)[1].name
    if j.get("status") == "待提交":
        j["status"] = "待审核"


def ingest(c, items, p, cfg, report, limit=None):
    known = {a: b for a, b in c.execute("select * from aliases")}
    norm = lambda s: re.sub(r"\W|summer|2027", "", s.lower())
    similar = {norm(j["company"] + j["title"]): j["id"] for j in rows(c)}
    for raw in items:
        try:
            ref = canonical(raw["url"])
        except ValueError:
            continue
        uid = raw.get("uid", ref)
        key = known.get(uid) or known.get(ref)
        if not key and not raw.get("active", True):
            continue
        if (
            not key
            and not raw.get("manual")
            and not wanted(raw, cfg["keywords"])
            and raw.get("category") not in ("AI/ML/Data", "Quant")
        ):
            continue
        if not key and limit is not None and report["新增"] >= limit:
            continue
        tag = norm(raw["company"] + raw["title"])
        if key:
            j = json.loads(
                c.execute("select data from jobs where id=?", (key,)).fetchone()[0]
            )
            if raw.get("uid") and j.get("uid") and raw["uid"] != j["uid"]:
                continue
            if raw.get("uid") and j.get("description") and not raw.get("description"):
                raw.pop("title", None)
            if j.get("uid") and not raw.get("uid"):
                raw = {
                    k: v
                    for k, v in raw.items()
                    if k in ("description", "posted")
                    and v
                    and not j.get(k)
                    or k == "description"
                    and v
                }
            if not raw.get("description") or j.get("manual"):
                raw.pop("description", None)
            if all(j.get(k) == v for k, v in raw.items()):
                continue
            event = (
                ("重新开放" if raw["active"] else "关闭")
                if raw.get("active", True) != j.get("active", True) and "active" in raw
                else "更新"
            )
        else:
            key = c.execute("insert into jobs default values").lastrowid
            j = dict(
                id=key,
                seen=stamp(time.time()),
                active=True,
                description="",
                status="待审核",
                duplicate=similar.get(tag),
                note="",
                follow="",
                interview="",
                applied="",
                deadline="",
                version="",
                reply=False,
                history=[],
            )
            event = "新增"
        j.update(raw)
        j["history"].append(stamp(time.time()) + " " + event)
        for k in (uid, ref):
            c.execute("insert or ignore into aliases values(?,?)", (k, key))
            known.setdefault(k, key)
        similar[tag] = key
        score(j, p, cfg["weights"])
        save(c, j)
        report[event] = report.get(event, 0) + 1


def export(c):
    wb = Workbook()
    s = wb.active
    s.title = "实习申请"
    fields = "company title location posted deadline source url score tier reason visa questions blocked version applied status interview follow note reply seen id mail_day last_subject".split()
    labels = "公司 岗位 地点 发布时间 截止日期 来源 原始申请链接 分数 分级 匹配理由 赞助标记 CPT及待确认 资格冲突 简历版本 投递日 状态 面试进度 跟进日 备注 回复 首次发现 ID 回执日期 最近自动回执".split()
    s.append(labels)
    for a in s[1]:
        a.fill = PatternFill("solid", fgColor="153955")
        a.font = Font(color="FFFFFF", bold=True)
        s.column_dimensions[a.column_letter].width = 26
    for i, j in enumerate(rows(c), 2):
        for col, k in enumerate(fields, 1):
            v = j.get(k, "")
            if k == "status" and j.get("filling") and v == "待提交":
                v = "填写中 · 未提交"
            if isinstance(v, list):
                v = " / ".join(v)
            a = s.cell(i, col, v)
            if isinstance(v, str):
                a.data_type = "s"
            a.alignment = Alignment(wrap_text=True, vertical="center")
            if k == "url" and v:
                a.hyperlink = v
                a.value = "查看招聘原文"
                a.style = "Hyperlink"
        s.row_dimensions[i].height = 90
    for k in "BJL":
        s.column_dimensions[k].width = 52
    s.auto_filter.ref = s.dimensions
    s.freeze_panes = "C2"
    with tempfile.NamedTemporaryFile(dir=HOME, delete=False, suffix=".xlsx") as f:
        tmp = Path(f.name)
    wb.save(tmp)
    try:
        os.replace(tmp, HOME / "applications.xlsx")
    finally:
        tmp.unlink(missing_ok=True)


def priority(j):
    return (
        not j["blocked"],
        not j["applied"],
        bool(
            j.get("posted")
            and 0
            <= time.time() - datetime.fromisoformat(j["posted"]).timestamp()
            <= 259200
            and j["score"] >= 70
        ),
        j["score"],
        j.get("posted", ""),
    )


def smart(slug):
    if not re.fullmatch("[A-Za-z0-9_-]+", slug):
        raise ValueError("检查标识")
    api = "https://api.smartrecruiters.com/v1/companies/" + slug + "/postings"
    out = []
    for offset in range(0, 1000, 100):
        data = sources._get_json(api + "?limit=100&offset=" + str(offset))
        for a in data["content"]:
            out.append(
                dict(
                    company=slug,
                    title=a["name"],
                    location=a["location"].get("fullLocation", ""),
                    url="https://jobs.smartrecruiters.com/" + slug + "/" + a["id"],
                    posted=a["releasedDate"][:10],
                    source="SmartRecruiters",
                    description="",
                )
            )
        if offset + 100 >= data["totalFound"]:
            break
    return out


def sync(limit=None):
    c = db()
    cfg = config(c)
    p = profile()
    from pilot import live

    receipt_report = live.poll(c, True) or {"扫描": "正在运行"}
    tasks = {
        "GitHub": lambda: list(github(sources._get_json(URL))),
        "邮件": sources.fetch_mail,
    }
    for b in cfg["boards"]:
        tasks[b["company"]] = lambda b=b: (
            smart(b["slug"]) if b["kind"] == "smart" else sources.fetch_board(b)
        )
    for f in HOME.glob("inbox/*.eml"):
        tasks[f.name] = lambda f=f: sources.parse_alert(f.read_bytes())
    report = {"时间": stamp(time.time()), "新增": 0, "错误": []}
    with ThreadPoolExecutor(4) as pool:
        futures = {k: pool.submit(fn) for k, fn in tasks.items()}
        for name, f in futures.items():
            try:
                items = f.result()
                with c:
                    c.execute("begin immediate")
                    ingest(c, items, p, cfg, report, limit)
            except Exception as e:
                report["错误"].append(
                    name
                    + " "
                    + (
                        str(e)
                        if isinstance(e, sources.SourceError)
                        else type(e).__name__
                    )
                )
    items = sorted(rows(c), key=priority, reverse=True)
    quota = 12
    for j in sorted(items, key=lambda j: j.get("posted", ""), reverse=True):
        if not quota:
            break
        if j["description"] or j["blocked"] or j["applied"]:
            continue
        try:
            text = description(j)
            if text is None:
                continue
            quota -= 1
            if text:
                j["description"] = text
                score(j, p, cfg["weights"])
                update(c, j, "公开接口补充职位原文", False)
        except Exception as exc:
            report["错误"].append(
                "#" + str(j["id"]) + " 补全暂停 " + str(type(exc).__name__)
            )
            continue
    for j in rows(c):
        if j["applied"] or j["blocked"]:
            continue
        try:
            new = documents(j, p)[1].name
            if j["version"] != new:
                j.update(version=new, status="待审核")
                update(c, j, "材料版本更新，请重新审核", False)
        except Exception as exc:
            report["错误"].append(f"#{j['id']} 材料生成失败 {type(exc).__name__}")
    items = sorted(rows(c), key=priority, reverse=True)
    rec = [
        j for j in items if not j["blocked"] and not j["applied"] and j["score"] >= 70
    ]
    label = lambda j: f"#{j['id']} {j['company']} {j['title']} ({j['score']})"
    report.update(
        回执=receipt_report,
        优先数量=sum(j["score"] >= 85 for j in rec),
        推荐=[label(j) for j in rec],
        待审核={
            label(j): j["questions"]
            for j in items
            if not j["blocked"] and j["status"] == "待审核"
        },
        累计登记投递=[label(j) for j in items if j["applied"]],
    )
    try:
        export(c)
    except OSError:
        report["错误"].append("请关闭 Excel 后重新导出")
    (HOME / f"report-{time.time_ns()}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return report


def fingerprint(j):
    return hashlib.sha256(
        json.dumps(
            [j.get(k, "") for k in ("company", "title", "description", "url")]
        ).encode()
    ).hexdigest()


def documents(j, p):
    out = j["edits"] if j.get("edit_key") == fingerprint(j) else pack.build(j, p)
    version = (
        str(j["id"])
        + "-"
        + hashlib.sha256(
            b"layout-v3" + json.dumps([out, j.get("description", "")]).encode()
        ).hexdigest()[:12]
    )
    folder = HOME / "versions" / version
    folder.mkdir(exist_ok=True, parents=True)
    for k, text in out.items():
        path = folder / (k + ".docx")
        if not path.exists():
            with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
                tmp.write(materials.to_docx(text, k))
            os.replace(tmp.name, path)
    return out, folder


def update(c, j, event, refresh=True):
    with c:
        c.execute("begin immediate")
        old = json.loads(
            c.execute("select data from jobs where id=?", (j["id"],)).fetchone()[0]
        )
        if old["rev"] != j["rev"]:
            raise ValueError("岗位已更新，请刷新后重新核实")
        j["history"].append(stamp(time.time()) + " " + event)
        save(c, j)
    if refresh:
        try:
            export(c)
        except OSError:
            pass


if __name__ == "__main__":
    print(sync()["新增"])
