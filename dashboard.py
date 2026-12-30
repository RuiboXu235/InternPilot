import json, sys, subprocess, os
from pathlib import Path
import streamlit as st
import engine as e
from . import receipts, pack, assist, live


def mailbox(c, jobs, cfg):
    st.caption("手动上传和粘贴的回执总会交由你核实。请在下方关联具体岗位。")
    with st.expander("导入邮件或粘贴回执", expanded=True):
        with st.form("mail", clear_on_submit=True):
            files = st.file_uploader(
                "拖入 .eml 文件，可多选", type="eml", accept_multiple_files=True
            )
            subj = st.text_input("或输入邮件主题（同时建议写上公司名称）")
            text = st.text_area("回执正文（请去掉登录链接、验证码、私人信息）")
            if st.form_submit_button("识别回执"):
                n = 0
                with c:
                    if subj or text:
                        n += receipts.add(c, subj or "粘贴的回执", text)
                    for f in files:
                        try:
                            raw = f.getvalue()
                            n += receipts.eml(c, raw)
                            if cfg.get("alerts"):
                                cards = e.sources.parse_alert(raw)
                                if cards:
                                    report = {"新增": 0}
                                    e.ingest(
                                        c,
                                        [
                                            x
                                            for x in cards
                                            if not c.execute(
                                                "select 1 from aliases where k=?",
                                                (e.canonical(x["url"]),),
                                            ).fetchone()
                                        ],
                                        e.profile(),
                                        cfg,
                                        report,
                                    )
                                    st.success(
                                        f"找到 {len(cards)} 个职位链接，新增 {report['新增']} 岗"
                                    )
                        except Exception:
                            st.warning("邮件解析失败，请粘贴文字。")
                try:
                    e.export(c)
                except OSError:
                    st.warning("关闭 Excel 后再更新导出")
                st.info(
                    f"新增 {n} 条建议。重复邮件和无法判断的邮件不会加入，可直接在岗位下补登记。"
                )
    suggestions = receipts.pending(c)
    st.subheader(f"待核对 · {len(suggestions)}")
    st.caption(
        "没有对应岗位可直接从回执补录，无需原链接。邮件日期只供参考，不会取代投递日期。"
    )
    byid = {j["id"]: j for j in jobs}
    selected = []
    if len(suggestions) > 30:
        pos = st.number_input("页码", 1, (len(suggestions) + 29) // 30, 1)
        suggestions = suggestions[(pos - 1) * 30 :]
    for k, item in suggestions[:30]:
        with st.container(border=True):
            st.text(
                item["day"]
                + " · "
                + live.LABELS[item["status"]]
                + " · "
                + item["subject"]
            )
            if item.get("sender"):
                st.caption(item["sender"])
            with st.expander("尚无对应岗位？直接从回执补录"):
                with st.form("external" + k):
                    company = st.text_input("公司", max_chars=150)
                    title = st.text_input("职位", max_chars=180)
                    actual = st.selectbox(
                        "阶段",
                        receipts.STATES,
                        index=receipts.STATES.index(item["status"]),
                        format_func=live.LABELS.get,
                    )
                    when = st.date_input(
                        "实际投递日（选填）", None, max_value=e.date.today()
                    )
                    if st.form_submit_button("已核实真实投递，创建记录"):
                        try:
                            live.register_external(
                                c, k, company, title, actual, str(when or "")
                            )
                            e.export(c)
                            st.rerun()
                        except ValueError as ex:
                            st.error(str(ex))
                        except OSError:
                            st.warning("记录已存，请关闭 Excel 后重新生成")
            opts = list(
                dict.fromkeys([i for i in item["ids"] if i in byid] + list(byid))
            )
            ident = st.selectbox(
                "选择对应岗位（可能匹配的排在前面）",
                opts,
                index=None,
                format_func=lambda i: f"#{i} {byid[i]['company']} · {byid[i]['title']} · {byid[i]['status']}",
                key=k + "job",
            )
            status = st.selectbox(
                "建议进度",
                receipts.STATES,
                index=receipts.STATES.index(item["status"]),
                key=k + "s",
            )
            day = None
            if ident:
                j = byid[ident]
                st.text(j["url"])
                if not j["applied"]:
                    day = st.date_input(
                        "实际投递日期（可留空）",
                        None,
                        max_value=e.date.today(),
                        key=k + "date",
                    )
            if (
                st.checkbox(
                    "已核实本人投递及这条进度", key=k + "ok", disabled=not ident
                )
                and ident
            ):
                selected.append((k, ident, status, str(day or "")))
            if st.button("忽略此回执", key=k + "ignore"):
                with c:
                    c.execute(
                        "update receipts set resolved='ignore' where k=? and resolved is null",
                        (k,),
                    )
                st.rerun()
    if st.button(f"登记已核对的 {len(selected)} 条", disabled=not selected):
        errors = []
        for args in selected:
            try:
                receipts.apply(c, *args)
            except ValueError as exc:
                errors.append(str(exc))
        try:
            e.export(c)
        except OSError:
            errors.append("已保存数据库。请关闭 Excel 后重新导出。")
        if errors:
            st.warning(" / ".join(errors))
        else:
            st.rerun()


def launch(j, details, directory, letter, key):
    st.caption(
        "仅在网站允许时使用。可粘贴该岗位在支持平台的最终申请表链接。不会复用你的登录状态或自动点击提交。"
    )
    raw = st.text_input("申请表链接", j["url"], key="link" + key)
    url = assist.form_url(raw.strip())
    if not url:
        st.warning(
            "该链接不支持辅助填写。请手动打开官网。若跳转至 Greenhouse、Lever、Ashby 或 SmartRecruiters，可粘贴该表单链接。"
        )
    else:
        st.code(url)
        ok = st.checkbox(
            "我确认该网站允许辅助操作、链接对应当前岗位，且同意打开 Edge 预览。写入或上传可能立即传送资料。",
            key=key + "allow",
        )
        if st.button("打开 Edge 核对并填写", disabled=not ok, key=key + "go"):
            payload = dict(
                url=url,
                job=f"{j['company']} / {j['title']}",
                profile=dict(details, stem=pack.stem(j)),
                files={
                    k: str(directory / (k + ".docx"))
                    for k in (["resume", "letter"] if letter else ["resume"])
                },
            )
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-m", "pilot.edge"],
                    cwd=e.HOME.parent,
                    stdin=subprocess.PIPE,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                proc.stdin.write(json.dumps(payload).encode() + b"\n")
                proc.stdin.close()
                st.info("请查看 Edge 与独立确认框。需要重试时先关闭旧窗口。")
            except OSError:
                st.error("无法启动 Edge 助手。请检查安装或使用下方资料。")
    with st.expander("手填备用 · 点击代码框右上角复制", expanded=not url):
        for k, v in details.items():
            st.caption(k)
            st.code(v, language=None)
