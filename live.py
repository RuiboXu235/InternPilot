"""Mailbox and alert processing. No external writes. Each job update is transactional."""

import json, re, time, hashlib, subprocess, os
from datetime import datetime, timezone, timedelta, date
from pathlib import Path
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
from . import receipts as r, sources, graph

LABELS = {
    "待提交": "已核准 · 未提交",
    "填写中": "填写中 · 未提交",
    "已投递": "已提交",
    "测评": "待做 OA",
    "测评完成": "OA 已完成",
    "面试中": "待面试",
    "面试完成": "面试后等待",
    "录用": "Offer",
    "拒绝": "已拒绝",
    "撤回": "已撤回",
}
FINAL = {"拒绝", "撤回", "录用"}
STRONG = [
    (
        "拒绝",
        r"not (?:be )?(?:moving|move|proceeding|proceed|going) (?:forward|ahead)|proceeding with your application|decided (?:not to (?:proceed|move forward)|to pursue other candidates)|you were not selected|application was unsuccessful|will not be advancing|未通过筛选",
    ),
    (
        "测评完成",
        r"thank you for completing (?:the |your |our )?(?:online |coding )?assessment|assessment (?:completed|received)",
    ),
    (
        "面试中",
        r"interview invitation|invitation to interview|interview confirmation|invite you to (?:an? )?(?:\w+ ){0,3}interview|schedule (?:an?|your|the) (?:\w+ ){0,3}interview|面试邀请",
    ),
    (
        "测评",
        r"assessment invitation|invitation to (?:an? )?(?:online |coding )?assessment|please complete (?:the |your |our )?(?:online |coding )?assessment|complete (?:a brief series of |the |your |an? )?(?:online|coding) assessments?|测评邀请",
    ),
    (
        "已投递",
        r"thank you for applying|thanks for applying|application (?:received|submitted|confirmation)|received your application|receipt of your application|收到您的申请",
    ),
]


def init(c):
    r.init(c)
    c.execute("create table if not exists mail_seen (id text primary key,ts integer)")


def config(c, **data):
    for k, v in data.items():
        c.execute(
            "insert or replace into config values(?,?)",
            (k, json.dumps(v, ensure_ascii=False)),
        )


def classify(text):
    return [k for k, pat in STRONG if re.search(pat, text)]


def exact(j, text):
    co = r.norm(j["company"])
    title = r.norm(j["title"])
    return (
        len(co) >= 3
        and len(title) >= 7
        and co != "公司待核实"
        and all(" " + s + " " in " " + text + " " for s in (co, title))
    )


def apply_if_clear(c, key, ev, jobs, text):
    import engine as e

    matches = [j for j in jobs if exact(j, text)]
    if len(matches) != 1 or not ev["day"]:
        return False
    j = matches[0]
    status = ev["status"]
    prev = j["status"]
    if j.get("duplicate") or prev in FINAL or status in FINAL - {"拒绝"}:
        return False
    if j.get("applied") and r.STATES.index(status) < r.STATES.index(prev):
        return False
    if ev["day"] < max(
        j.get("mail_day", ""), j["applied"] if j["applied"][:1].isdigit() else ""
    ) or ev["day"] > str(date.today() + timedelta(days=1)):
        return False
    if status == "拒绝" and not j["applied"]:
        return False
    if not j["applied"] and prev != "待提交" and status != "已投递":
        return False
    if not j["applied"] and j.get("seen", "")[:10] > ev["day"]:
        return False
    if not j["applied"]:
        j["applied"] = "日期待核实"
        if prev not in ("待提交", "填写中"):
            j["version"] = ""
    if status == "面试中":
        j.update(reply=True, interview=j["interview"] or "面试邀请")
    j.update(status=status, mail_day=ev["day"], last_subject=ev["subject"])
    j["history"].append(
        e.stamp(time.time()) + " 邮件自动识别 " + status + " / " + ev["subject"]
    )
    e.save(c, j)
    c.execute("update receipts set resolved=? where k=?", ("auto:" + str(j["id"]), key))
    return True


def process(c, m, cfg, report, profile):
    import engine as e

    init(c)
    subject = " ".join(m["subject"].split())[:300]
    body = m.get("body", "")
    sender = m.get("sender", "")
    day = m.get("day", "")
    plain = sources._html_text(body) if m.get("html") else body
    text = r.norm(
        subject
        + " "
        + re.split(r"(?im)^\s*(?:From:|On .+ wrote:|-----Original Message)", plain)[0][
            :5000
        ]
    )
    if not text:
        return
    if not (
        classify(text)
        or any(re.search(pat, text) for _, pat in r.RULES)
        or (
            cfg.get("alerts")
            and re.search(r"linkedin\.com|joinhandshake\.com|indeed\.com", body, re.I)
        )
    ):
        return
    key = hashlib.sha256(
        (day + sender + subject + text[:400] + str(m.get("uid") or body)).encode()
    ).hexdigest()
    with c:
        c.execute("begin immediate")
        if not c.execute(
            "insert or ignore into mail_seen values(?,?)", (key, int(time.time()))
        ).rowcount:
            return
        if cfg.get("alerts"):
            cards = list(sources._alert_cards(body, bool(m.get("html"))))[:80]
            fresh = [
                j
                for j in cards
                if not c.execute(
                    "select 1 from aliases where k=?", (e.canonical(j["url"]),)
                ).fetchone()
            ]
            if fresh:
                e.ingest(c, fresh, profile, cfg, report)
            if cards:
                report["职位链接"] += len(cards)
        hits = classify(text)
        status = next((k for k, pat in r.RULES if re.search(pat, text)), None)
        if hits and (hits[0] != "已投递" or not status):
            status = hits[0]
        if not status:
            return
        if re.search(
            r"job alert|jobs you may|recommended jobs|jobs for you", subject, re.I
        ):
            return
        jobs = e.rows(c)
        candidates = sorted([(r.weight(j, text), j["id"]) for j in jobs], reverse=True)
        ev = dict(
            subject=re.sub(r"https?://\S+", "[link]", subject),
            status=status,
            day=day,
            ids=[i for w, i in candidates if w][:8],
            sender=sender[:150],
        )
        if not c.execute(
            "insert or ignore into receipts values(?,?,NULL)", (key, json.dumps(ev))
        ).rowcount:
            return
        signals = set(hits) - {"已投递"}
        if (
            cfg.get("auto_stage")
            and "@" in sender
            and hits
            and status == hits[0]
            and len(signals) <= 1
            and not re.search(
                r"\b(if you are selected|if selected|not yet|do not complete|disregard|cancelled|canceled|practice assessment|job alert)\b",
                text,
            )
            and not any(
                re.search(pat, text) for k, pat in r.RULES if k in ("录用", "撤回")
            )
            and apply_if_clear(c, key, ev, jobs, text)
        ):
            report["自动更新"] += 1
        else:
            report["新增回执"] += 1


def file_message(f):
    if f.stat().st_size > 5000000:
        raise ValueError()
    m = BytesParser(policy=policy.default).parsebytes(f.read_bytes())
    part = m.get_body(("html", "plain"))
    try:
        day = str(parsedate_to_datetime(str(m["date"])).date())
    except (ValueError, TypeError, OverflowError):
        day = ""
    return dict(
        subject=str(m["subject"] or ""),
        body=part.get_content() if part else "",
        html=bool(part and part.get_content_type() == "text/html"),
        day=day,
        sender=parseaddr(str(m["from"]))[1],
    )


def classic():
    if os.name != "nt":
        raise OSError()
    r = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(Path(__file__).with_name("outlook.ps1")),
        ],
        capture_output=True,
        timeout=55,
        check=True,
    )
    return json.loads(r.stdout.decode("utf-8-sig"))


def poll(c, force=False):
    import engine as e

    init(c)
    with c:
        c.execute("begin immediate")
        cfg = e.config(c)
        now = int(time.time())
        if cfg.get("busy_to", 0) > now or (not force and cfg.get("next_poll", 0) > now):
            return None
        config(c, busy_to=now + 300, next_poll=now + max(60, cfg.get("interval", 120)))
    report = {
        "时间": e.stamp(now),
        "新增": 0,
        "职位链接": 0,
        "自动更新": 0,
        "新增回执": 0,
        "错误": [],
    }
    try:
        p = e.profile()
        queue = []
        for path in ("receipts", "inbox"):
            folder = e.HOME / path
            folder.mkdir(exist_ok=True)
            for f in folder.glob("*.eml"):
                try:
                    queue.append(file_message(f))
                except Exception:
                    report["错误"].append("无法读取 EML 或超过 5 MB")
        new_since = None
        if cfg.get("graph_user"):
            try:
                messages = graph.fetch(e.HOME, cfg)
                queue.extend(messages)
                new_since = (
                    datetime.fromtimestamp(now, timezone.utc) - timedelta(minutes=5)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")
            except Exception as exc:
                report["错误"].append(
                    "Graph 同步失败，检查账户、回溯天数和网络。" + type(exc).__name__
                )
        elif cfg.get("classic"):
            try:
                queue.extend(classic())
            except Exception:
                report["错误"].append("无法连接经典 Outlook，请检查登录和脚本权限。")
        for m in sorted(queue, key=lambda m: m.get("day", "")):
            try:
                process(c, m, cfg, report, p)
            except Exception as exc:
                report["错误"].append("邮件解析异常 " + type(exc).__name__)
        if (
            new_since
            and not report["错误"]
            and e.config(c).get("graph_user") == cfg.get("graph_user")
        ):
            with c:
                config(c, graph_since=new_since)
        if report["自动更新"] or report["新增"]:
            try:
                e.export(c)
            except OSError:
                report["错误"].append("请关闭 Excel 后重新生成")
    except Exception as exc:
        report["错误"].append("同步中断 " + type(exc).__name__)
    finally:
        with c:
            config(c, busy_to=0, last_poll=report)
    return report


def register_external(c, key, company, title, status, day):
    """Explicitly record a past application even when the posting URL is gone."""
    import engine as e

    company = company.strip()
    title = title.strip()
    if (
        not company
        or not title
        or status not in r.STATES
        or (day and date.fromisoformat(day) > date.today())
    ):
        raise ValueError("请核对公司、岗位和日期")
    with c:
        c.execute("begin immediate")
        if any(
            r.norm(j["company"]) == r.norm(company)
            and r.norm(j["title"]) == r.norm(title)
            for j in e.rows(c)
        ):
            raise ValueError("已有同名记录，请选择已有岗位。")
        row = c.execute(
            "select event from receipts where k=? and resolved is null", (key,)
        ).fetchone()
        if not row:
            raise ValueError("回执已处理")
        item = json.loads(row[0])
        ident = c.execute("insert into jobs default values").lastrowid
        now = e.stamp(time.time())
        j = dict(
            id=ident,
            company=company,
            title=title,
            source="邮件补录",
            location="",
            posted="",
            url="",
            description="",
            active=False,
            seen=now,
            applied=day or "日期待核实",
            status=status,
            reply=status in ("面试中", "面试完成", "录用"),
            interview="面试邀请" if status in ("面试中", "面试完成") else "",
            note="",
            follow="",
            deadline="",
            version="",
            history=[now + " 从回执补录 " + status],
            mail_day=item["day"],
            last_subject=item["subject"],
            manual=True,
            external=True,
            role="历史投递",
            score=0,
            tier="未评分",
            blocked=[],
            reason="邮件登记，未评分",
            evidence=[],
            matched=[],
            missing=[],
            questions=[],
            needs_letter=False,
        )
        e.save(c, j)
        c.execute("update receipts set resolved=? where k=?", (str(ident), key))
    return ident
