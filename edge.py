"""Visible, two-phase assist. Never clicks, types keys or navigates after opening."""

import re, sys, json
from pathlib import Path
from urllib.parse import urlsplit
from . import assist as a


def guard(page, url):
    if page.url != url or len(page.context.pages) != 1:
        raise a._Pause("地址或窗口已变化，请手动核实。")
    handles = page.locator(a._SELECTOR).element_handles()
    snap = page.evaluate(a._SNAPSHOT, handles)
    if (
        a._CHALLENGE.search(snap["challenge"] + " " + snap["evidence"])
        or page.locator("input[type=password]").count()
        or re.search(
            r"one.time code|verification code|multi.factor authentication|automation (is )?(prohibited|not permitted)|no automated|prohibit.{0,35}automat|technical assessment|coding test|online assessment",
            snap["evidence"],
            re.I,
        )
    ):
        raise a._Pause("发现验证、登录、测评或自动化限制，停止操作。")
    return handles, snap


def plan(page, url, profile):
    handles, snap = guard(page, url)
    choices = {}
    skip = []
    seen = set()
    if snap["embedded"]:
        skip.append("嵌入表单或弹窗只可手填")
    if a._SENSITIVE.search(snap["evidence"]) or re.search(
        "salary|consent|privacy|certif|compensation|legal declaration",
        snap["evidence"],
        re.I,
    ):
        skip.append("请本人核实签证、薪资或法律声明")

    for h, d in zip(handles, snap["controls"], strict=True):
        if not h.is_visible() or d["restricted"]:
            continue
        if d["type"] in ("checkbox", "radio"):
            if not h.is_checked():
                skip.append("手动选项 " + str(d["name"]))
            continue
        if d["value"]:
            continue
        label = " ".join(d["labels"]) or d["name"] or d["id"] or "unknown"
        if a._SENSITIVE.search(str(d)) or re.search(
            "salary|consent|privacy|certif|compensation|legal|assessment", str(d), re.I
        ):
            skip.append(label)
            continue
        if not h.evaluate("e=>!!(e.form || e.closest('[role=form]'))"):
            skip.append(label)
            continue
        if not h.evaluate(
            """e=>!e.form || (!e.form.target && new URL(e.form.action||location.href,location.href).origin===location.origin)"""
        ):
            skip.append(label)
            continue
        try:
            x = dict(d)
            if d["labels"] and not re.search(
                r"visa|work auth|salary|sponsor|consent|citizen|legal|privacy|assess",
                str(d),
                re.I,
            ):
                x["hint"] = ""
                if d["autofill"] in (
                    "given-name",
                    "family-name",
                    "address-level2",
                    "address-level1",
                ):
                    x["autofill"] = ""
            k = a._role(x)
        except a._Pause:
            skip.append(label)
            continue
        val = profile.get(k)
        if k in seen:
            choices.pop(k, None)
            skip.append(label)
            continue
        seen.add(k)
        if not val or (d["limit"] >= 0 and len(val) > d["limit"]):
            skip.append(label)
            continue
        choices[k] = (h, label, val)
    return choices, skip


def apply(page, url, profile, choices, reviewed=()):
    for k, (old, label, val) in sorted(
        choices.items(), key=lambda pair: pair[0] in ("resume", "letter")
    ):
        now, unknown = plan(page, url, profile)
        if (
            set(unknown) - set(reviewed)
            or k not in now
            or now[k][1] != label
            or not old.evaluate("(e,x)=>e===x", now[k][0])
        ):
            raise a._Pause("表单发生变化，请检查后手动继续。")
        if k in ("resume", "letter"):
            old.set_input_files(
                {
                    "name": profile["stem"] + "_" + k + ".docx",
                    "mimeType": a._DOCX,
                    "buffer": val,
                },
                timeout=3500,
            )
        else:
            old.fill(val, timeout=3500)
        page.wait_for_timeout(350)
        guard(page, url)


def launch():
    from playwright.sync_api import sync_playwright, Error

    data = json.loads(sys.stdin.buffer.readline())
    url = data["url"]
    p = data["profile"]
    if not a.allowed_url(url):
        return
    for k, f in data["files"].items():
        p[k] = a._read_resume(Path(f))
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=False)
        page = browser.new_page()
        try:
            r = page.goto(url, wait_until="domcontentloaded", timeout=35000)
            if not r or not r.ok or r.request.redirected_from:
                raise a._Pause("网站跳转或无法打开，请手动处理。")
            page.wait_for_timeout(1200)
            if not re.search(
                r"apply|application|candidate|resume|first name|full name",
                page.locator("body").inner_text(),
                re.I,
            ):
                raise a._Pause("未找到申请表，请手动打开官网。")
            while True:
                choices, unknown = plan(page, url, p)
                if unknown or not choices:
                    msg = (
                        "暂停。请核对网页并亲自处理以下内容。助手不会填写这些项。\n"
                        + "\n".join(x[:65] for x in unknown[:9])
                        + "\n是：我已处理或确认留空，仅预览其他已识别项。\n否：重新扫描（可先在网页打开申请表）。\n取消：转手动。"
                    )
                    root.attributes("-topmost", False)
                    answer = messagebox.askyesnocancel(
                        "等待本人确认", msg, default="cancel"
                    )
                    if answer is None:
                        break
                    if not answer:
                        continue
                    if not choices:
                        messagebox.showinfo("转手填", "当前没有可安全填写的空字段。")
                        break
                lines = [
                    label[:60]
                    + " → "
                    + (
                        p["stem"] + "_" + k + ".docx"
                        if isinstance(v, bytes)
                        else v[:120]
                    )
                    for k, (_, label, v) in choices.items()
                ]
                if messagebox.askyesno(
                    "核对后填写，不提交",
                    data["job"]
                    + "\n"
                    + urlsplit(url).hostname
                    + "\n"
                    + "\n".join(lines)
                    + "\n\n请确认页面允许辅助操作、敏感问题已核实，且以上字段与附件均正确。网站可能立即收到资料。继续？",
                    default="no",
                ):
                    apply(page, url, p, choices, unknown)
                    messagebox.showinfo(
                        "请本人核对",
                        "填写结束，未提交。请逐项核对后自行提交，回到系统登记。",
                    )
                break
        except (Error, a._Pause) as exc:
            messagebox.showwarning(
                "停止辅助",
                str(exc) if isinstance(exc, a._Pause) else "网页操作中断，请手动核对。",
            )
        while browser.is_connected() and browser.contexts and browser.contexts[0].pages:
            try:
                browser.contexts[0].pages[0].wait_for_event("close", timeout=0)
            except Error:
                break


if __name__ == "__main__":
    try:
        launch()
    except Exception as exc:
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            0,
            "请确认已安装 Microsoft Edge，关闭旧窗口后重试或手动填写。"
            + type(exc).__name__,
            "InternPilot",
            16,
        )
