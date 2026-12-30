"""Local, read-only receipt import. No links are opened or messages marked read."""

import hashlib, json, re, subprocess, os
from datetime import date
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime, parseaddr
from pathlib import Path
from .sources import _html_text

STATES = ["已投递", "测评", "测评完成", "面试中", "面试完成", "录用", "拒绝", "撤回"]
RULES = [
    (
        "测评完成",
        r"assessment (?:completed|received)|thank you for completing (?:your |the )?(?:online |coding )?assessment",
    ),
    (
        "拒绝",
        r"not (?:be )?(?:moving|move|proceed|progress|selected|advanc)|regret to inform|other candidates|unsuccessful|未通过",
    ),
    ("撤回", r"application (?:has been )?withdrawn|撤回申请"),
    ("录用", r"offer letter|offer of employment|pleased to offer|录用通知"),
    (
        "面试中",
        r"interview invitation|invitation to interview|schedule (?:a|an|your|the) (?:\w+ ){0,3}interview|interview confirmation|面试邀请",
    ),
    (
        "测评",
        r"online assessments?|complete (?:your|the|an) assessment|assessment invitation|测评邀请",
    ),
    (
        "已投递",
        r"thank (?:you|you very much) for applying|thanks for applying|application (?:received|confirmation|submitted)|received your application|receipt of your application|感谢.*申请|收到.*申请",
    ),
]


def norm(t):
    return " ".join(re.findall(r"\w+", t.casefold()))


def init(c):
    c.execute(
        "create table if not exists receipts(k text primary key, event text, resolved text)"
    )


def add(c, subject, body="", sender="", day=""):
    s = " ".join(subject.split())[:300]
    text = norm(s + " " + body[:6000] + " " + sender)
    from .live import classify

    status = next((k for k, pat in RULES if re.search(pat, text)), None)
    hits = classify(text)
    if hits and (hits[0] != "已投递" or not status):
        status = hits[0]
    if not status:
        return 0
    # Do not retain the mail body, assessment links or login credentials.
    key = hashlib.sha256((day + sender + s + text[:400]).encode()).hexdigest()
    from engine import rows

    candidates = sorted([(weight(j, text), j["id"]) for j in rows(c)], reverse=True)
    ids = [i for score, i in candidates if score > 0][:8]
    item = dict(
        subject=re.sub(r"https?://\S+", "[link]", s), day=day, status=status, ids=ids
    )
    return c.execute(
        "insert or ignore into receipts values(?,?,NULL)", (key, json.dumps(item))
    ).rowcount


def weight(j, text):
    co = norm(j["company"])
    if not co or " " + co + " " not in " " + text + " ":
        return 0
    return 1 + sum(
        " " + w + " " in " " + text + " "
        for w in set(norm(j["title"]).split())
        if len(w) > 2
    )


def eml(c, data):
    if len(data) > 5000000:
        raise ValueError("邮件超过 5 MB")
    m = BytesParser(policy=policy.default).parsebytes(data)
    part = m.get_body(("plain", "html"))
    body = part.get_content() if part else ""
    if part and part.get_content_type() == "text/html":
        body = _html_text(body)
    try:
        day = str(parsedate_to_datetime(str(m["date"])).date())
    except (ValueError, TypeError, OverflowError):
        day = ""
    return add(c, str(m["subject"] or ""), body, parseaddr(str(m["from"]))[1], day)


def scan(c, home, classic=False):
    init(c)
    folder = home / "receipts"
    folder.mkdir(exist_ok=True)
    n = 0
    errors = []
    for f in folder.glob("*.eml"):
        try:
            if f.stat().st_size > 5000000:
                raise ValueError()
            with c:
                n += eml(c, f.read_bytes())
        except Exception:
            errors.append("有邮件无法读取或超过 5 MB")
    if classic:
        try:
            if os.name != "nt":
                raise OSError()
            script = Path(__file__).with_name("outlook.ps1")
            r = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-File",
                    str(script),
                ],
                capture_output=True,
                timeout=45,
                check=True,
            )
            with c:
                for msg in json.loads(r.stdout.decode("utf-8-sig")):
                    n += add(c, **msg)
        except Exception:
            errors.append(
                "无法读取经典 Outlook 默认收件箱，请检查登录、脚本权限或使用 EML 导入。"
            )
    return dict(新增回执=n, 待核对=len(pending(c)), 错误=errors)


def pending(c):
    init(c)
    return [
        (k, json.loads(v))
        for k, v in c.execute(
            "select k,event from receipts where resolved is null order by rowid desc"
        )
    ]


def apply(c, key, ident, status, day):
    from engine import save, stamp, time

    if status not in STATES or (day and date.fromisoformat(day) > date.today()):
        raise ValueError("检查状态和日期")
    with c:
        c.execute("begin immediate")
        if not c.execute(
            "update receipts set resolved=? where k=? and resolved is null",
            (str(ident), key),
        ).rowcount:
            raise ValueError("回执已处理")
        row = c.execute("select data from jobs where id=?", (ident,)).fetchone()
        if not row:
            raise ValueError("找不到岗位")
        j = json.loads(row[0])
        if (
            j["applied"]
            and status != j["status"]
            and (
                j["status"] in STATES[-3:]
                or STATES.index(status) < STATES.index(j["status"])
            )
        ):
            raise ValueError("旧邮件不能回退状态，请在进度页手动更正或忽略")
        if not j["applied"]:
            j.update(
                applied=day or "日期待核实",
                version=j.get("version", "") if j["status"] == "待提交" else "",
            )
        j["status"] = status
        if status == "面试中":
            j["interview"] = j["interview"] or "面试邀请"
        if status in ("面试中", "录用"):
            j["reply"] = True
        j["history"].append(stamp(time.time()) + " 本人核对回执 " + status)
        save(c, j)
