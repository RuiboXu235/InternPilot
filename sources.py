"""Read public job boards and *user-supplied* job alerts, never an application form."""

from __future__ import annotations

import html
import imaplib
import json
import os
import re
import ssl
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEFAULT_SOURCES = [
    {"kind": "greenhouse", "slug": "databricks", "company": "Databricks"},
    {"kind": "greenhouse", "slug": "robinhood", "company": "Robinhood"},
    {"kind": "lever", "slug": "zoox", "company": "Zoox"},
    {"kind": "ashby", "slug": "ramp", "company": "Ramp"},
]

_ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}
_BOARD_BYTES = 32 * 1024 * 1024
_MAIL_BYTES = 2 * 1024 * 1024
_IMAP_HOSTS = {
    "imap.gmail.com",
    "imap.mail.yahoo.com",
    "outlook.office365.com",
    "imap.mail.me.com",
}


class SourceError(ValueError):
    """A user-visible source error without credentials or untrusted response text."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_json(url: str):
    req = Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "InternPilot/1.0 (personal internship search)",
        },
    )
    try:
        with build_opener(_NoRedirect()).open(req, timeout=15) as response:
            data = response.read(_BOARD_BYTES + 1)
        if len(data) > _BOARD_BYTES:
            raise SourceError("职位列表超过 32 MB，请改为手动导入感兴趣的职位。")
        return json.loads(data)
    except HTTPError as exc:
        exc.close()
        if exc.code in (401, 403, 429):
            raise SourceError(
                f"HTTP {exc.code}，访问受限，本次已停止。请查看官方站点说明。"
            ) from None
        raise SourceError(
            f"HTTP {exc.code}，请检查公司招聘页标识和接口状态。"
        ) from None
    except (OSError, HTTPException):
        raise SourceError("招聘接口连接失败，请检查网络或稍后再试。") from None
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise SourceError("招聘接口未返回有效的 JSON 数据，本次已停止。") from None


def _clean(value) -> str:
    return " ".join(str(value or "").split())


def _secure_host(url: str) -> str:
    """Require a public DNS-style HTTPS host, with no credentials or custom port."""
    if (
        not isinstance(url, str)
        or len(url) > 8192
        or re.search(r"[\s\\\x00-\x1f\x7f]", url)
    ):
        return ""
    try:
        link = urlsplit(url)
        if (
            link.scheme != "https"
            or link.username is not None
            or link.port not in (None, 443)
        ):
            return ""
        host = link.hostname or ""
    except ValueError:
        return ""
    if re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+[a-z]{2,63}", host, re.ASCII):
        return host
    return ""


class _Text(HTMLParser):
    """Drop scripts, styles and markup. No downloads, rendering or remote assets."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head", "noscript"):
            self.skip += 1
        if tag in ("p", "div", "tr", "td", "br", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head", "noscript"):
            self.skip = max(0, self.skip - 1)
        if tag in ("p", "div", "tr", "td", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _html_text(value) -> str:
    parser = _Text()
    parser.feed(str(value or ""))
    parser.close()
    return "\n".join(filter(None, map(_clean, "".join(parser.parts).splitlines())))


def _date_string(value) -> str:
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, timezone.utc).date().isoformat()
        return date.fromisoformat(str(value)[:10]).isoformat()
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _board_job(kind: str, company: str, record: dict) -> dict | None:
    title = _clean(record.get("text" if kind == "lever" else "title"))
    key = {"greenhouse": "absolute_url", "lever": "hostedUrl", "ashby": "jobUrl"}[kind]
    url = record.get(key)
    if not title or not _secure_host(url):
        return None
    if kind == "greenhouse":
        location = (record.get("location") or {}).get("name")
        posted = record.get("first_published")
        description = _html_text(html.unescape(record.get("content") or ""))
    elif kind == "lever":
        categories = record.get("categories") or {}
        locations = categories.get("allLocations") or [categories.get("location")]
        location = " / ".join(filter(None, map(_clean, locations)))
        if record.get("country") == "US" and not re.search(
            r"\b(?:US|USA|United States)\b", location
        ):
            location = f"{location}, US" if location else "US"
        posted = record.get("createdAt")
        parts = [
            categories.get("commitment"),
            record.get("descriptionPlain") or _html_text(record.get("description")),
        ]
        for section in record.get("lists") or []:
            parts.extend([section.get("text"), _html_text(section.get("content"))])
        parts.append(
            record.get("additionalPlain") or _html_text(record.get("additional"))
        )
        description = "\n".join(filter(None, parts))
    else:
        if record.get("isListed") is False:
            return None
        locations = [record.get("location")]
        locations += [
            item.get("location") for item in record.get("secondaryLocations") or []
        ]
        location = " / ".join(filter(None, map(_clean, locations)))
        country = ((record.get("address") or {}).get("postalAddress") or {}).get(
            "addressCountry"
        )
        if country and country not in location:
            location = f"{location}, {country}" if location else country
        posted = record.get("publishedAt")
        description = "\n".join(
            filter(
                None,
                [
                    record.get("employmentType"),
                    record.get("descriptionPlain")
                    or _html_text(record.get("descriptionHtml")),
                ],
            )
        )
    return {
        "title": title,
        "company": company,
        "location": _clean(location),
        "url": url,
        "description": description.strip(),
        "source": kind.title(),
        "posted": _date_string(posted),
    }


def fetch_board(source: dict) -> list[dict]:
    """Single public GET to a fixed provider. No credentials, redirects or retries."""
    kind = _clean(source.get("kind")).lower()
    slug = _clean(source.get("slug"))
    company = _clean(source.get("company")) or slug
    if kind not in _ENDPOINTS or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", slug
    ):
        raise SourceError(
            "请填写 Greenhouse、Lever 或 Ashby 的公开职位板标识，不能填写网址。"
        )
    data = _get_json(_ENDPOINTS[kind].format(slug))
    if kind != "lever":
        data = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(data, list):
        raise SourceError("接口返回的岗位列表格式不符合预期。")
    jobs = []
    for record in data:
        if not isinstance(record, dict):
            continue
        try:
            job = _board_job(kind, company, record)
        except (TypeError, ValueError, AttributeError):
            continue
        if job:
            jobs.append(job)
    if (
        data
        and not jobs
        and not all(
            kind == "ashby" and isinstance(row, dict) and row.get("isListed") is False
            for row in data
        )
    ):
        raise SourceError("未能读取有效的公开岗位，请核实接口格式或手动导入。")
    return jobs


def _alert_link(url: str) -> tuple[str, str] | None:
    """Rebuild stable job URLs from IDs, dropping tracking data and redirect links."""
    host = _secure_host(url)
    if not host:
        return None
    parsed = urlsplit(url)
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        match = re.fullmatch(
            r"/(?:comm/)?jobs/view/(?:[^/]+-)?([0-9]{1,20})/?", parsed.path
        )
        if match:
            return "LinkedIn", "https://www.linkedin.com/jobs/view/" + match[1]
    if host == "joinhandshake.com" or host.endswith(".joinhandshake.com"):
        match = re.fullmatch(r"/(?:stu/)?(?:jobs|postings)/([0-9]{1,20})/?", parsed.path)
        if match:
            return "Handshake", "https://app.joinhandshake.com/stu/jobs/" + match[1]
    if host == "indeed.com" or host.endswith(".indeed.com"):
        args = parse_qs(parsed.query)
        job_id = (args.get("jk") or args.get("vjk") or [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
            return "Indeed", "https://www.indeed.com/viewjob?jk=" + job_id
    return None


class _AlertHtml(_Text):
    """Record each supported job anchor's position in surrounding visible text."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.active = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "a" and not self.skip:
            key = _alert_link(dict(attrs).get("href") or "")
            if key:
                self.active = (key, len(self.parts))
        if tag == "span":
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag == "a" and self.active:
            self.links.append((*self.active, len(self.parts)))
            self.active = None
        super().handle_endtag(tag)


_URL = re.compile(r"https://[^\s<>\"']+")
_ACTION = re.compile(
    r"(?i)^(?:apply(?: now)?|view(?: this)? (?:job|details|posting)|"
    r"learn more|see job|save|查看职位|立即申请|https?://.*)$"
)
_TITLE = re.compile(
    r"(?i)\b(?:intern(?:ship)?s?|co-op|trainee|analyst|engineer|scientist)\b|实习"
)
_METADATA = re.compile(
    r"(?i)^(?:\d+ (?:day|hour|minute|week)s? ago|easy apply|"
    r"(?:view|see|show) all.*|unsubscribe.*|\$|https?://|new$|promoted|"
    r"actively recruiting|apply now|be an early applicant|posted\b)"
)


def _lines(text: str) -> list[str]:
    return [
        line
        for raw in text.splitlines()
        if (line := _clean(raw).strip(" \t<>|•·")) and not _METADATA.match(line)
    ]


def _alert_job(key, anchor, before, after) -> dict | None:
    # Alerts usually have a linked title, or a View job button below a plain title.
    previous, following = _lines(before)[-5:], _lines(after)[:4]
    labels = _lines(anchor)
    title = labels[0] if labels else ""
    detail = labels[1:] + following
    if not title or _ACTION.fullmatch(title):
        index = next(
            (i for i in reversed(range(len(previous))) if _TITLE.search(previous[i])),
            None,
        )
        if index is not None:
            title = previous[index]
            detail = previous[index + 1 :] or following
        elif following and _TITLE.search(following[0]):
            title, detail = following[0], following[1:]
        else:
            return None
    fields = re.split(r"\s+(?:at|@|[|•·])\s+", title, maxsplit=2, flags=re.I)
    title, detail = fields[0], fields[1:] + detail
    if len(title) < 3 or len(title) > 250:
        return None
    metadata = []
    for item in detail:
        if _ACTION.fullmatch(item) or _TITLE.search(item) or len(item) > 140:
            break
        metadata.extend(re.split(r"\s+[|•·]\s+", item))
        if len(metadata) >= 2:
            break
    company = (
        re.sub(r"^(?:Company|Employer)\s*:\s*", "", metadata[0], flags=re.I)
        if metadata
        else ""
    )
    location = (
        re.sub(r"^Location\s*:\s*", "", metadata[1], flags=re.I)
        if len(metadata) > 1
        else ""
    )
    if not location and re.search(r", [A-Z]{2}\b|^Remote\b|^United States\b", company):
        location, company = company, ""
    return {
        "source": key[0],
        "url": key[1],
        "title": title.strip(),
        "company": company or "公司待核实",
        "location": location,
        "posted": "",
        "description": "",
    }


def _alert_cards(content: str, as_html: bool):
    if as_html:
        parser = _AlertHtml()
        parser.feed(content)
        parser.close()
        links, parts = parser.links, parser.parts
    else:
        links, parts = [], content
        for match in _URL.finditer(content):
            key = _alert_link(match[0].rstrip(".,)];"))
            if key:
                links.append((key, match.start(), match.end()))
    for index, (key, start, end) in enumerate(links):
        prior = links[index - 1][2] if index else 0
        later = links[index + 1][1] if index + 1 < len(links) else len(parts)
        job = _alert_job(
            key,
            "".join(parts[start:end]),
            "".join(parts[prior:start]),
            "".join(parts[end:later]),
        )
        if job:
            yield job


def _text_parts(part):
    if part.get_filename() or part.get_content_disposition() == "attachment":
        return
    if part.get_content_maintype() == "multipart" and part.is_multipart():
        for child in part.iter_parts():
            yield from _text_parts(child)
    elif part.get_content_type() in ("text/html", "text/plain"):
        yield part


def parse_alert(data: bytes) -> list[dict]:
    """Parse an RFC 822 message without following links or opening attachments."""
    if len(data) > _MAIL_BYTES:
        raise SourceError("提醒邮件超过 2 MB，请手动录入岗位。")
    jobs = {}
    try:
        message = BytesParser(policy=policy.default).parsebytes(data)
        for part in _text_parts(message):
            try:
                content = part.get_content()
            except LookupError:
                content = (part.get_payload(decode=True) or b"").decode(
                    "utf-8", "replace"
                )
            for job in _alert_cards(content, part.get_content_type() == "text/html"):
                current = jobs.get(job["url"])
                if (
                    not current
                    or (
                        current["company"] == "公司待核实"
                        and job["company"] != "公司待核实"
                    )
                    or (
                        not current["location"]
                        and job["location"]
                        and job["company"] == current["company"]
                    )
                ):
                    jobs[job["url"]] = job
    except (MessageError, ValueError, TypeError, RecursionError, AssertionError):
        raise SourceError("无法解析此邮件，请检查 .eml 文件或手动录入。") from None
    return list(jobs.values())


def fetch_mail() -> list[dict]:
    """Optionally read the last 7 days of a dedicated IMAP folder, newest 100 messages."""
    host = os.getenv("INTERNPILOT_IMAP_HOST", "").strip().lower()
    if not host:
        return []
    username = os.getenv("INTERNPILOT_IMAP_USER", "")
    password = os.getenv("INTERNPILOT_IMAP_PASSWORD", "")
    folder = os.getenv("INTERNPILOT_IMAP_FOLDER", "InternPilot")
    if host not in _IMAP_HOSTS or not username or not password:
        raise SourceError(
            "IMAP 主机未受支持或未配置邮箱及应用密码，请查看 docs/SOURCES.md。"
        )
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", folder) or folder.lower() in {
        "inbox",
        "trash",
        "spam",
        "drafts",
        "sent",
        "archive",
        "all",
        "junk",
    }:
        raise SourceError(
            "请为职位提醒创建专用文件夹，名称只能包含数字、英文字母、横线和下划线。"
        )
    cutoff = date.today() - timedelta(days=7)
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[cutoff.month - 1]
    since = f"{cutoff.day:02d}-{month}-{cutoff.year}"
    jobs = {}
    try:
        with imaplib.IMAP4_SSL(
            host, port=993, ssl_context=ssl.create_default_context(), timeout=15
        ) as mailbox:
            mailbox.login(username, password)
            if mailbox.select(folder, readonly=True)[0] != "OK":
                raise SourceError("无法打开职位提醒文件夹，请确认 IMAP 文件夹名称。")
            status, data = mailbox.uid("SEARCH", None, "SINCE", since)
            if status != "OK" or not data or data[0] is None:
                raise SourceError("IMAP 搜索失败，请确认邮箱权限。")
            uids = data[0].split()[-100:]
            for uid in reversed(uids):
                status, payload = mailbox.uid(
                    "FETCH", uid, f"(BODY.PEEK[]<0.{_MAIL_BYTES + 1}>)"
                )
                if status != "OK":
                    continue
                for entry in payload:
                    if isinstance(entry, tuple) and isinstance(entry[1], bytes):
                        try:
                            for job in parse_alert(entry[1]):
                                jobs.setdefault(job["url"], job)
                        except SourceError:
                            continue
            if uids and not jobs:
                raise SourceError(
                    "已找到邮件，但没有可识别的职位。请查看原邮件或手动录入。"
                )
    except (imaplib.IMAP4.error, OSError, UnicodeError):
        raise SourceError(
            "IMAP 连接或认证失败。请核实服务商支持的登录方式，或改用 .eml 文件。"
        ) from None
    return list(jobs.values())
