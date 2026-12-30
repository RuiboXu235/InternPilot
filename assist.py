"""One-shot, visible, user-authorized contact and résumé assistance.

No sign-in state, answers to questions, submit actions, or automatic retries.
Playwright is imported lazily so all other features work without a browser.
"""

from __future__ import annotations

import io
import re
import time
import zipfile
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

_UUID = r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"
_SLUG = r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}"
_PATHS = {
    "jobs.smartrecruiters.com": (rf"/{_SLUG}/[0-9]+(?:-[A-Za-z0-9_-]+)?", ""),
    "boards.greenhouse.io": (rf"/{_SLUG}/jobs/[0-9]+", ""),
    "job-boards.greenhouse.io": (rf"/{_SLUG}/jobs/[0-9]+", ""),
    "jobs.lever.co": (rf"/{_SLUG}/{_UUID}", "/apply"),
    "jobs.ashbyhq.com": (rf"/{_SLUG}/{_UUID}", "/application"),
}
_TRACKING = re.compile(
    r"(?:gh_src|utm_(?:source|medium|campaign|content|term)|source|lever-source|ref)"
    r"=[a-zA-Z0-9._~-]{1,150}"
)


def form_url(job_url: str) -> str:
    """For display *before* approval only. Never navigate to a guessed redirect."""
    if not isinstance(job_url, str) or not re.fullmatch(r"[!-~]{1,1024}", job_url):
        return ""
    try:
        parts = urlsplit(job_url)
    except ValueError:
        return ""
    # Exact netloc checks exclude ports, credentials and lookalike subdomains.
    if parts.scheme != "https" or parts.netloc not in _PATHS or "#" in job_url:
        return ""
    if parts.query and not all(_TRACKING.fullmatch(s) for s in parts.query.split("&")):
        return ""
    path, suffix = _PATHS[parts.netloc]
    if re.fullmatch(path + suffix + "/?", parts.path):
        result = parts
    elif suffix and re.fullmatch(path + "/?", parts.path):
        result = parts._replace(path=parts.path.rstrip("/") + suffix)
    else:
        return ""
    return result.geturl() if parts.geturl() == job_url else ""


def allowed_url(url: str) -> bool:
    """True only for full form URLs, never a general job search or board page."""
    return bool(url) and form_url(url) == url


class _Pause(Exception):
    """A human must take over. Messages contain no entered values."""


_SENSITIVE = re.compile(
    r"\b(?:visa\w*|immigration|sponsor\w*|citizen\w*|nationality|green card|"
    r"permanent residen\w*|opt|cpt|stem opt|f[ -]?1|h[ -]?1b|e[ -]?verify|"
    r"(?:right|eligib\w*|authori[sz]\w*|legal\w*|permission)\b.{0,48}\b(?:work|employ\w*)|"
    r"(?:work|employment) (?:authori[sz]\w*|permit\w*|eligib\w*|status)|"
    r"security clearance|export control\w*|us person|itar|i-9)\b|"
    r"签证|工作许可|授权工作|工作授权|工作资格|身份担保|公民身份|国籍",
    re.I | re.S,
)
_CHALLENGE = re.compile(
    r"captcha|turnstile|challenge-platform|verify (?:that )?you|human verification|"
    r"are you (?:a )?(?:human|robot)|security check|验证码|人机验证|安全验证",
    re.I,
)

# Descriptive labels and stable technical names must not conflict. Unknown
# controls, including optional inputs, require the person's own judgment.
_LABELS = {
    "name": {"name", "full name", "your name", "your full name"},
    "first_name": {"firstname", "first name", "given name", "fname"},
    "last_name": {"lastname", "last name", "family name", "surname", "lname"},
    "email": {"email", "e mail", "email address", "your email"},
    "phone": {"phone", "phone number", "mobile", "mobile number", "tel", "telephone"},
    "resume": {
        "resume",
        "cv",
        "resume cv",
        "cv resume",
        "resume or cv",
        "upload resume",
        "attach resume",
        "resume file",
        "resume upload",
        "upload your resume",
    },
}
_FIELDS = {
    "name": "姓名",
    "first_name": "名",
    "last_name": "姓",
    "email": "邮箱",
    "phone": "电话",
    "resume": "简历",
}
_TYPES = {"email": {"text", "email"}, "phone": {"text", "tel"}, "resume": {"file"}}
_SELECTOR = (
    "input:not([type=hidden]):not([type=submit]):not([type=reset]):not([type=button])"
    ":not([type=image]),textarea,select,[contenteditable]:not([contenteditable=false]),"
    "[role=combobox],[role=listbox],[role=checkbox],[role=radio],[role=switch],"
    "[role=slider],[role=textbox],[role=spinbutton]"
)

# Read only. The page's form controls are never cloned, enabled or unhidden.
_SNAPSHOT = """els => {
    const attrs = e => [e.id, e.getAttribute('name'), e.getAttribute('aria-label'),
        e.getAttribute('placeholder'), e.getAttribute('autocomplete')].filter(Boolean);
    const labels = e => [
        ...(e.labels || []), ...(e.getAttribute('aria-labelledby') || '').split(' ')
          .map(id => id && document.getElementById(id))
    ].filter(Boolean).map(n => n.innerText || n.textContent);
    const forms = new Set(els.map(e => e.form));
    const form = forms.size === 1 && els[0]?.form;
    const extraButton = form && Array.from(form.querySelectorAll(
        'button,[role=button],input[type=button],input[type=submit],input[type=image]'
    )).some(e => !/^(apply( now)?|submit( application)?|attach( resume)?|upload( resume)?|choose file)$/i
        .test((e.getAttribute('aria-label') || e.innerText || e.value || '').trim()));
    const evidence = [document.title, document.body?.innerText,
        ...Array.from(document.querySelectorAll('input,select,textarea,[role]'), e =>
            [...attrs(e), ...labels(e)].join(' '))].join(' ');
    return {
        evidence,
        challenge: Array.from(document.querySelectorAll('script[src],iframe,[id],[class]'),
          e => [e.getAttribute('src'), e.id, e.getAttribute('class')].join(' ')).join(' '),
        embedded: !!document.querySelector('iframe,frame,object,embed,dialog[open],[role=dialog]') ||
          Array.from(document.querySelectorAll('*')).some(e => e.shadowRoot),
        formSafe: !!form && !extraButton && !form.hasAttribute('target') &&
          new URL(form.action || location.href, location.href).origin === location.origin &&
          !form.querySelector('[oninput],[onchange],[onblur],[onfocus],[aria-haspopup],[aria-pressed]'),
        asks: /[?？]/.test(form?.innerText || ''),
        controls: els.map(e => ({
            tag:e.tagName, type:e.type, name:e.name || '', id:e.id || '',
            labels:[...labels(e),e.getAttribute('aria-label')].filter(Boolean),
            hint:e.placeholder || '', autofill:e.autocomplete || '',
            restricted:e.disabled || e.readOnly || e.multiple || e.matches(':disabled') ||
                e.hasAttribute('webkitdirectory') || e.closest('[inert]') !== null,
            value:e.type === 'file' ? (e.files.length ? e.files[0].name : '') : e.value,
            accept:e.accept || '', limit:e.maxLength
        }))
    };
}"""


def _normalize(label: str) -> str:
    label = re.sub(r"([a-z])([A-Z])", r"\1 \2", label).lower().replace("é", "e")
    label = re.sub(r"^job_application\[(\w+)\]$", r"\1", label)
    return re.sub(
        r"\b(?:required|optional)\b", "", re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", label)
    ).strip()


_LABELS.update(
    school={
        "school",
        "university",
        "school name",
        "college or university",
        "university name",
    },
    major={"major", "field of study"},
    city={"city"},
    state={"state"},
    education={"education history", "education background"},
    experience={"work history", "work experience", "professional experience"},
    letter={"cover letter", "upload cover letter"},
    graduation={"graduation month"},
)
_FIELDS.update(
    school="学校",
    major="专业",
    city="城市",
    state="州",
    education="教育背景",
    experience="工作经历",
    letter="求职信",
    graduation="毕业月份",
)
_TYPES.update(letter={"file"}, education={"textarea"}, experience={"textarea"})


def _role(field: dict) -> str:
    def classify(value: str) -> str:
        label = _normalize(value)
        return next((k for k, names in _LABELS.items() if label in names), "")

    labels = {classify(label) for label in field["labels"] if label.strip()}
    known = {classify(field["id"]), classify(field["name"])} - {""}
    if field["autofill"] and field["autofill"] not in {"off", "on"}:
        labels.add(classify(field["autofill"]))
    if field["hint"] and re.search(r"[a-zA-Z\u4e00-\u9fff]", field["hint"]):
        labels.add(classify(field["hint"]))
    # Do not rely on a familiar id when a different field name is present.
    if field["name"] and not classify(field["name"]) and not labels:
        raise _Pause("未识别字段用途，请手动确认。")
    possible = labels | known
    if "" in labels or len(possible) != 1:
        raise _Pause("有未识别的问题或字段标签不一致，请在原页面逐项确认。")
    role = possible.pop()
    if field["tag"] != (
        "TEXTAREA" if role in ("education", "experience") else "INPUT"
    ) or field["type"] not in _TYPES.get(role, {"text"}):
        raise _Pause("字段类型与用途不符，请手动核对。")
    if field["restricted"]:
        raise _Pause("有只读、禁用或多选字段，请手动核对。")
    if role in ("letter", "resume") and field["accept"]:
        accepts = {s.strip().lower() for s in field["accept"].split(",")}
        if not accepts.intersection({".docx", _DOCX, "*/*"}):
            raise _Pause("简历字段可能不接受 DOCX，请手动选择合适的格式。")
    return role


def _inspect(page, url: str, profile: dict, done: set[str]):
    if page.url != url or len(page.context.pages) != 1:
        raise _Pause("网址发生变化或出现新窗口，请核对岗位和页面。")
    handles = page.locator(_SELECTOR).element_handles()
    state = page.evaluate(_SNAPSHOT, handles)
    if _CHALLENGE.search(state["evidence"]) or _CHALLENGE.search(state["challenge"]):
        raise _Pause("检测到验证码或安全验证，请自行在网站上处理。")
    evidence = re.sub(r"[_\s]+", " ", state["evidence"])
    if re.search(
        r"consent|certify|assessment|privacy notice|salary|compensation expectation|verification code|prohibit.{0,40}automation",
        evidence,
        re.I,
    ):
        raise _Pause("未识别或涉及授权、声明、验证、薪资或测评，请本人处理。")
    if _SENSITIVE.search(evidence):
        raise _Pause("涉及签证、工作许可或身份资格，请根据真实情况自行核对和回答。")
    if state["embedded"] or len(page.frames) != 1:
        raise _Pause("页面含嵌入内容或弹窗，请确认页面来源并手动处理。")
    if not state["formSafe"] or state["asks"] or not handles:
        raise _Pause("无法确定表单范围、目标或问题含义，请在原页面确认。")
    result = {}
    for handle, data in zip(handles, state["controls"], strict=True):
        role = _role(data)
        if role in result:
            raise _Pause("表单有重复字段，请手动核对。")
        if not handle.is_visible():
            raise _Pause("存在隐藏字段，请手动核对。")
        value = (
            "Resume.docx"
            if role == "resume"
            else (
                ("CoverLetter.docx" if profile.get("letter") else "")
                if role == "letter"
                else profile.get(role, "").strip()
            )
        )
        if not value or (data["limit"] > -1 and len(value) > data["limit"]):
            raise _Pause(f"请先确认个人资料中的{_FIELDS[role]}，并检查表单长度限制。")
        if data["value"] != (value if role in done else ""):
            raise _Pause(f"{_FIELDS[role]}已有内容或自动发生了变化，请手动核对。")
        result[role] = (handle, value)
    if "resume" not in result or "email" not in result:
        raise _Pause("没有找到唯一的简历和邮箱字段，请手动确认申请表。")
    return result


_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _read_resume(path: Path) -> bytes:
    if path.suffix.lower() != ".docx" or path.is_symlink() or not path.is_file():
        raise _Pause("请先生成并检查 DOCX 简历。")
    with path.open("rb") as stream:
        data = stream.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise _Pause("简历超过 10 MB，请手动上传。")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as docx:
            if {"[Content_Types].xml", "word/document.xml"}.issubset(docx.namelist()):
                return data
    except zipfile.BadZipFile:
        pass
    raise _Pause("简历文件格式异常，请重新生成并核对。")


def _fill(page, url: str, profile: dict, resume: bytes) -> None:
    """Check all fields up front, then re-check after every individual change."""
    done: set[str] = set()
    plan = _inspect(page, url, profile, done)
    order = [k for k in plan if k != "resume"] + ["resume"]
    for role in order:
        handle, value = plan[role]
        if page.url != url:
            raise _Pause("页面地址已改变，请重新核对岗位。")
        if role in ("letter", "resume"):
            handle.set_input_files(
                {
                    "name": value,
                    "mimeType": _DOCX,
                    "buffer": resume if role == "resume" else profile["letter"],
                },
                timeout=3000,
            )
        else:
            handle.fill(value, timeout=3000)
        done.add(role)
        page.wait_for_timeout(400)
        current = _inspect(page, url, profile, done)
        if current.keys() != plan.keys():
            raise _Pause("表单字段已改变，请在申请页面手动确认。")
        plan = current


def _assist_page(page, url: str, profile: dict, resume: bytes):
    if not allowed_url(url):
        raise _Pause("该链接不在支持范围内，请手动申请。")
    response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
    if not response or response.request.redirected_from or page.url != url:
        raise _Pause("检测到重定向或页面地址不符，请手动检查链接。")
    if not response.ok:
        raise _Pause("网站没有返回正常的申请页面，请手动处理。")
    page.wait_for_timeout(1100)
    _fill(page, url, profile, resume)


def run(
    url: str, profile: dict, resume_path: Path, notify: Callable[[str], None]
) -> None:
    """Run in a worker thread after explicit, per-job consent to fill and upload."""
    if not allowed_url(url):
        notify("已暂停 · 此链接不支持浏览器辅助，请手动申请。")
        return
    try:
        resume = _read_resume(Path(resume_path))
    except _Pause as exc:
        notify(f"已暂停 · {exc}")
        return
    except OSError:
        notify("已暂停 · 读取简历失败，请检查本地文件。")
        return
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        notify("无法启动 · 请先安装 Playwright 和 Edge 或 Chromium。")
        return
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="msedge", headless=False)
            except Error:
                browser = p.chromium.launch(headless=False)
            context = browser.new_context(accept_downloads=False)
            page = context.new_page()
            page.set_default_timeout(5000)
            notify("正在检查 · 请等检查完成后再操作新窗口。窗口最长保留 30 分钟。")
            try:
                _assist_page(page, url, profile, resume)
            except _Pause as exc:
                notify(f"已暂停 · {exc} 请检查已填内容，后续由你操作。")
            except Error:
                notify("已暂停 · 页面访问或操作中断，请手动检查表单和已填内容。")
            else:
                notify(
                    "已辅助填写 · 请核对联系方式和简历，确认后自行点击网站提交按钮。"
                )
            # The only further operation is waiting for the user. No automatic
            # retries, CAPTCHA handling, login state reuse or submit interactions.
            deadline = time.monotonic() + 1800
            while browser.is_connected() and context.pages:
                remaining = int((deadline - time.monotonic()) * 1000)
                if remaining <= 0:
                    break
                try:
                    context.pages[0].wait_for_event("close", timeout=remaining)
                except Error:
                    break
            if browser.is_connected():
                browser.close()
    except (OSError, Error):
        notify(
            "无法启动或浏览器已关闭 · 请检查 Playwright 和浏览器安装情况，手动核对进度。"
        )
