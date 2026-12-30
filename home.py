import json, time, threading
import streamlit as st
import engine as e
from . import live, graph, bridge, receipts as r


@st.cache_resource
def worker():
    def run():
        while True:
            try:
                c = e.db()
                try:
                    if e.config(c).get("monitor"):
                        live.poll(c)
                finally:
                    c.close()
            except Exception:
                pass
            time.sleep(15)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


@st.cache_resource
def server():
    return bridge.start()


def phase(j):
    return "填写中" if j.get("filling") and j["status"] == "待提交" else j["status"]


def setcfg(c, **kw):
    with c:
        live.config(c, **kw)


def mark(c, j, status):
    if status == "已投递" and not j["applied"]:
        j.update(applied=str(e.date.today()))
    if status == "面试中":
        j.update(reply=True, interview=j["interview"] or "面试邀请")
    j["status"] = status
    try:
        e.update(c, j, "本人更新为 " + status)
    except ValueError:
        st.warning("状态已变化，请刷新后核对。")
        return
    st.rerun()


@st.fragment(run_every=20)
def board():
    c = e.db()
    cfg = e.config(c)
    current = [j for j in e.rows(c) if j["applied"] or j["status"] == "待提交"]
    pending = r.pending(c)
    st.caption(
        "每 20 秒刷新看板  ·  "
        + ("轮询已开启" if cfg.get("monitor") else "轮询未开启，请在「投递同步」设置")
        + "  ·  上次检查 "
        + cfg.get("last_poll", {}).get("时间", "尚未扫描")
    )
    for err in set(cfg.get("last_poll", {}).get("错误", [])):
        st.error(err)
    groups = [
        ("尚未提交", ["待提交", "填写中"]),
        ("已提交", ["已投递"]),
        ("待做 OA", ["测评"]),
        ("待面试", ["面试中"]),
        ("等待结果", ["测评完成", "面试完成"]),
        ("拒绝", ["拒绝"]),
        ("Offer", ["录用"]),
    ]
    for col, (name, states) in zip(st.columns(7), groups):
        col.metric(name, sum(phase(j) in states for j in current), border=True)
    if pending:
        st.warning(f"{len(pending)} 封邮件待核对，请到「投递同步」关联。未计入已投递。")
        for _, ev in sorted(
            pending, key=lambda x: x[1]["status"] not in ("测评", "面试中")
        )[:4]:
            st.text(f"{live.LABELS[ev['status']]} ?   {ev['day']}  {ev['subject']}")
    if not current:
        st.info("尚无已登记申请。可从回执导入，也可在岗位详情的「进度与备注」补登记。")
        c.close()
        return
    a, b = st.columns(2)
    stage = a.multiselect("按进度过滤", list(live.LABELS), format_func=live.LABELS.get)
    q = b.text_input("搜索公司与岗位编号").strip().lower()
    for k in [
        "测评",
        "面试中",
        "填写中",
        "待提交",
        "已投递",
        "测评完成",
        "面试完成",
        "录用",
        "拒绝",
        "撤回",
    ]:
        if stage and k not in stage:
            continue
        group = [
            j
            for j in current
            if phase(j) == k and q in (str(j["id"]) + j["company"] + j["title"]).lower()
        ]
        if not group:
            continue
        st.subheader(live.LABELS[k] + "  ·  " + str(len(group)))
        for j in sorted(group, key=lambda j: j["follow"] or "9999"):
            with st.container(border=True):
                left, right = st.columns([3, 1])
                prefix = "stage" + str(j["id"])
                left.text(f"#{j['id']}  {j['company']}  /  {j['title']}")
                left.caption(
                    f"投递日 {j['applied'] or '尚未提交'}    ·    下次跟进 {j['follow'] or '未设置'}"
                )
                if j.get("last_subject"):
                    left.text(
                        "邮件 · " + j.get("mail_day", "") + " " + j["last_subject"]
                    )
                if (
                    j["follow"]
                    and j["follow"] <= str(e.date.today())
                    and k not in live.FINAL
                ):
                    left.warning("已到跟进日")
                if j["url"]:
                    right.link_button("查看官网", j["url"])
                if k in ("待提交", "填写中"):
                    if right.checkbox(
                        "已在官网核实成功", key=prefix + "check"
                    ) and right.button("登记今天提交", key=prefix + "sent"):
                        mark(c, j, "已投递")
                if k in ("测评", "面试中") and right.button(
                    "本人已完成", key=prefix + "done"
                ):
                    mark(c, j, "测评完成" if k == "测评" else "面试完成")
                with st.expander("历史、跟进与更正"):
                    st.text("\n".join(j["history"][-10:]))
                    with st.form(prefix + "form" + str(j["rev"])):
                        if j["applied"]:
                            status = st.selectbox(
                                "实际状态",
                                r.STATES,
                                index=r.STATES.index(j["status"]),
                                format_func=live.LABELS.get,
                            )
                        else:
                            status = j["status"]
                        follow = st.date_input(
                            "OA 截止提醒 / 面试或跟进日期",
                            e.date.fromisoformat(j["follow"]) if j["follow"] else None,
                        )
                        note = st.text_area("备注", j["note"])
                        if st.form_submit_button("保存更正"):
                            j.update(follow=str(follow or ""), note=note)
                            mark(c, j, status)
    c.close()


def settings(c, cfg):
    st.subheader("连接 Outlook 与招聘提醒")
    st.caption(
        "任选经典 Outlook 或 Microsoft 个人邮箱。只读取邮件，不发送、不点链接、不代做测评。"
    )
    if cfg.get("graph_user"):
        st.success("Microsoft Graph · " + cfg["graph_user"])
        if st.button("断开并清除本机授权缓存"):
            setcfg(c, graph_user="", graph_since="", monitor=False)
            (e.HOME / "outlook.dpapi").unlink(missing_ok=True)
            st.rerun()
    else:
        with st.expander("新版 Outlook / Outlook.com 连接个人账户"):
            st.write(
                "需要自己的 Entra 公共客户端 ID。选择个人 Microsoft 账户、桌面应用、重定向 http://localhost，委托权限 Mail.Read。无需密钥。详见 docs/CONNECT.md。"
            )
            st.link_button("Microsoft 应用注册", "https://entra.microsoft.com/")
            cid = st.text_input("应用程序（客户端）ID", cfg.get("graph_id", "")).strip()
            days = st.selectbox("首次回溯天数", [1, 7, 14, 30, 45], index=2)
            if st.button("打开 Microsoft 登录并授权只读收件箱"):
                try:
                    user = graph.connect(e.HOME, cid)
                    setcfg(
                        c,
                        graph_id=cid,
                        graph_user=user,
                        graph_since="",
                        lookback=days,
                        classic=False,
                        next_poll=0,
                    )
                    st.rerun()
                except Exception:
                    st.error(
                        "连接失败，请检查 Windows、个人 Outlook 账户、客户端 ID 及重定向配置。"
                    )
    with st.form("prefs"):
        classic = st.checkbox(
            "经典 Outlook · 使用当前 Windows 默认收件箱",
            cfg.get("classic", False),
            disabled=bool(cfg.get("graph_user")),
        )
        monitor = st.checkbox(
            "软件运行期间持续检查新邮件和本机 EML 文件", cfg.get("monitor", False)
        )
        period = st.select_slider(
            "检查间隔（秒）", [60, 120, 300, 600], value=cfg.get("interval", 120)
        )
        alerts = st.checkbox(
            "导入 LinkedIn、Handshake、Indeed 提醒邮件中的职位链接",
            cfg.get("alerts", False),
        )
        auto = st.checkbox(
            "公司和完整职位名唯一匹配、状态明确时，允许自动更新并记录证据",
            cfg.get("auto_stage", False),
        )
        st.caption(
            "新授权将读取收件箱内的邮件正文以在本机匹配。自动识别可能出错。无明确岗位、冲突、Offer 和撤回只给建议。"
        )
        if st.form_submit_button("保存同步设置"):
            setcfg(
                c,
                classic=classic,
                monitor=monitor,
                alerts=alerts,
                auto_stage=auto,
                interval=period,
                next_poll=0,
            )
            st.rerun()
    if not cfg.get("classic") and not cfg.get("graph_user"):
        st.info("邮箱未连接。可将 .eml 放到 private/receipts 或从下面批量导入。")
    if st.button("现在检查邮箱与提醒", type="primary"):
        with st.spinner("读取回执与岗位提醒"):
            live.poll(c, True)
        st.rerun()
    if cfg.get("last_poll"):
        st.json(cfg["last_poll"], expanded=1)
    with st.expander("自动更新记录 · 可在看板更正"):
        for key, raw, target in c.execute(
            "select k,event,resolved from receipts where resolved like 'auto:%' order by rowid desc limit 30"
        ):
            ev = json.loads(raw)
            st.text(f"#{target[5:]} · {ev['day']} · {ev['status']} · {ev['subject']}")


def extension(j, details, letter, key):
    with st.expander("推荐 · 在当前 Edge 页面填写", expanded=True):
        st.caption(
            "首次请在 edge://extensions 打开开发人员模式 → 加载解压缩的扩展 → 选择程序的 edge 文件夹。"
        )
        url = st.text_input(
            "粘贴已打开的最终申请表地址（HTTPS）", j["url"], key="ext" + key
        ).strip()
        ok = st.checkbox(
            "本人已检查这是对应岗位，且网站允许辅助填写", key="extok" + key
        )
        if st.button("生成本岗位配对码", disabled=not ok, key="token" + key):
            try:
                code = server().issue(j, url, details, letter)
                st.code(code, language=None)
                st.caption(
                    "请立即复制到 Edge 的 InternPilot 扩展。15 分钟有效，仅本页本岗位使用，完成后失效。请勿分享。"
                )
            except ValueError:
                st.warning(
                    "仅支持 Greenhouse、Lever、Ashby、SmartRecruiters 或 myworkdayjobs.com 的具体表单。"
                )
            except OSError:
                st.error("本机 18727 端口占用，请关闭重复运行的程序。")
