import difflib, json
import streamlit as st
import pandas as pd
import engine as e
from pilot import assist, dashboard, receipts, pack, home, live

st.set_page_config("InternPilot 2027", layout="wide")
c = e.db()
cfg = e.config(c)
p = e.profile()
jobs = sorted(e.rows(c), key=e.priority, reverse=True)
side = st.sidebar
home.worker()
side.header("InternPilot 4.0")
side.caption("● 后台检查已开启" if cfg.get("monitor") else "○ 后台检查未开启")

if not (e.HOME / "applications.xlsx").exists():
    e.export(c)
side.caption(f"待核对回执 {len(receipts.pending(c))} 条")
if side.button("刷新本地记录"):
    st.rerun()
if side.button("重新生成 Excel"):
    try:
        e.export(c)
    except OSError:
        st.error("请关闭 Excel 后再试")
side.caption("示例资料 · 请勿用于实际申请" if p["demo"] else p["major"])
page = side.radio(
    "工作区",
    [
        "进度看板",
        "岗位发现",
        "投递同步",
        "Edge 找岗",
        "申请记录",
        "同步报告",
        "搜索与评分",
        "手动添加",
    ],
)
if side.button("立即同步", type="primary"):
    with st.spinner("正在读取公开数据和职位提醒"):
        e.sync()
    st.rerun()
side.download_button(
    "下载 Excel", (e.HOME / "applications.xlsx").read_bytes(), "applications.xlsx"
)
side.caption("仅本机保存 · 最后提交由你操作")
st.title(page)
if page == "进度看板":
    home.board()
    st.stop()
if page == "投递同步":
    home.settings(c, cfg)
    dashboard.mailbox(c, jobs, cfg)
    st.stop()
if page == "Edge 找岗":
    import os, re
    from urllib.parse import urlencode, urlsplit, parse_qs

    st.caption(
        "用自己的 Edge 登录并搜索。程序不读取登录信息。连接邮箱后可导入职位提醒。"
    )
    for col, k in zip(st.columns(3), ["Handshake", "LinkedIn", "Indeed"]):
        col.metric(k + " 已收录", sum(j["source"] == k for j in jobs))
    keyword = st.selectbox(
        "搜索方向",
        [
            "Data Science",
            "Data Analyst",
            "Data Engineering",
            "Data Processing",
            "Business Intelligence",
            "Machine Learning",
            "AI",
            "Research Analyst",
            "Quantitative Research",
            "Healthcare Data Analyst",
            "Risk Analytics",
            "自定义",
        ],
    )
    query = st.text_input(
        "搜索词",
        (keyword if keyword != "自定义" else "") + " Intern Summer 2027",
        key="query" + keyword,
        max_chars=140,
    )
    links = {
        "LinkedIn": "https://www.linkedin.com/jobs/search/?"
        + urlencode(dict(keywords=query, location="United States")),
        "Handshake": "https://app.joinhandshake.com/stu/postings?"
        + urlencode(dict(keywords=query)),
        "Indeed": "https://www.indeed.com/jobs?"
        + urlencode(dict(q=query, l="United States")),
    }
    for col, (site, link) in zip(st.columns(3), links.items()):
        if col.button("在 Edge 打开 " + site, use_container_width=True):
            try:
                os.startfile("microsoft-edge:" + link)
            except (AttributeError, OSError):
                st.warning("未找到 Edge 启动协议，请使用下方普通链接。")
        col.link_button(site + " 普通链接", link)
    st.caption(
        "在 Edge 中自行登录。Handshake 请使用 JHU 关联账户，若网站未保留搜索词，请复制上面的搜索词并选择美国。"
    )
    st.caption(
        "登录后可在各平台自行开启职位提醒，发送到已连接的邮箱。仅导入邮件中可辨认的公开职位链接。"
    )
    if st.button("用 Edge 同时打开三个搜索"):
        for link in links.values():
            try:
                os.startfile("microsoft-edge:" + link)
            except (AttributeError, OSError):
                st.warning("请使用上方普通链接。")
                break
    if st.button("保存这组搜索"):
        with c:
            live.config(
                c, saved_queries=dict(cfg.get("saved_queries", {}), **{query: links})
            )
        st.rerun()
    for i, (name, group) in enumerate(cfg.get("saved_queries", {}).items()):
        with st.expander(name):
            for col, (source, link) in zip(st.columns(3), group.items()):
                col.link_button(source, link)
            if st.button("删除已保存搜索", key=f"del{i}"):
                group = cfg["saved_queries"]
                group.pop(name)
                with c:
                    live.config(c, saved_queries=group)
                st.rerun()
    st.subheader("导入选中的岗位")
    st.caption("已有提醒记录时，也可粘贴相同链接补全 JD、公司和地点，保留投递历史。")
    st.write("复制职位详情链接，再粘贴职位描述。不要复制整页或个人账户信息。")
    with st.form("edge-import"):
        url = st.text_input("职位链接", max_chars=4096).strip()
        a, b, d = st.columns(3)
        company = a.text_input("公司", max_chars=200).strip()
        title = b.text_input("岗位名称", max_chars=250).strip()
        location = d.text_input("工作地点", max_chars=220).strip()
        jd = st.text_area("职位描述 JD", height=180, max_chars=60000).strip()
        posted = st.date_input("发布日期（可留空）", None, max_value=e.date.today())
        submit = st.form_submit_button("保存并匹配", type="primary")
    if submit:
        try:
            parsed = e.sources._alert_link(url)
            host = e.sources._secure_host(url)
            if not parsed and (
                host == "linkedin.com" or host.endswith(".linkedin.com")
            ):
                num = parse_qs(urlsplit(url).query).get("currentJobId", [""])[0]
                if re.fullmatch("[0-9]{1,20}", num):
                    parsed = ("LinkedIn", "https://www.linkedin.com/jobs/view/" + num)
            if not parsed and (
                host == "joinhandshake.com" or host.endswith(".joinhandshake.com")
            ):
                m = re.fullmatch(r"/(?:stu/)?postings/(\d+)/?", urlsplit(url).path)
                if m:
                    parsed = (
                        "Handshake",
                        "https://app.joinhandshake.com/stu/jobs/" + m[1],
                    )
            if not parsed:
                raise ValueError(
                    "请复制这三个平台中单个职位的 HTTPS 详情链接。公司官网链接可用“手动添加”。"
                )
            if not all((company, title, location, jd)):
                raise ValueError("请补全公司、岗位、地点和 JD。")
            source, ref = parsed
            with c:
                c.execute("begin immediate")
                existing = c.execute(
                    "select id from aliases where k=?", (ref,)
                ).fetchone()
                if existing:
                    record = json.loads(
                        c.execute(
                            "select data from jobs where id=?", (existing[0],)
                        ).fetchone()[0]
                    )
                    if not record["applied"] and not record["description"]:
                        record.update(
                            company=company,
                            title=title,
                            location=location,
                            description=jd,
                            manual=True,
                        )
                        record["history"].append(
                            e.stamp(e.time.time()) + " 从平台补全职位"
                        )
                        e.score(record, p, e.config(c)["weights"])
                        e.save(c, record)
                if not existing:
                    item = dict(
                        company=company,
                        title=title,
                        location=location,
                        url=ref,
                        source=source,
                        description=jd,
                        posted=str(posted or ""),
                        manual=True,
                    )
                    e.ingest(c, [item], p, e.config(c), {"新增": 0})
                ident = c.execute(
                    "select id from aliases where k=?", (ref,)
                ).fetchone()[0]
                result = json.loads(
                    c.execute("select data from jobs where id=?", (ident,)).fetchone()[
                        0
                    ]
                )
            if existing:
                e.export(c)
                st.warning(
                    "已收录该链接。只有未投递且缺少原文时才补全，其他记录请到岗位发现 → 职位说明更新。"
                )
            else:
                st.success("已保存。前往岗位发现查看简历、求职信和审核选项。")
                try:
                    e.export(c)
                except OSError:
                    st.warning("Excel 正被占用，请关闭后再同步。")
            st.subheader(f"#{ident}　{result['company']} · {result['title']}")
            st.metric("简历匹配度", str(result["score"]) + "/100")
            st.write(result["reason"])
            st.write("已匹配", ", ".join(result["matched"]) or "暂无")
            st.write("简历未体现", ", ".join(result["missing"]) or "暂无")
            if result["blocked"]:
                st.error(" / ".join(result["blocked"]))
            else:
                st.info(result["tier"] + " · " + result["status"])
            for question in result["questions"]:
                st.warning(question)
        except ValueError as exc:
            st.error(str(exc))
    st.stop()
if page == "同步报告":
    reports = sorted(e.HOME.glob("report*.json"), reverse=True)
    if reports:
        f = st.selectbox(
            "运行时间", reports, format_func=lambda a: e.stamp(a.stat().st_mtime)
        )
        st.json(json.loads(f.read_text(encoding="utf8")), expanded=1)
    st.stop()
if page == "搜索与评分":
    st.info(
        "全美 · 远程 / 混合 / 到岗均可。已确认暑期工作许可，需雇主赞助。CPT 逐岗确认。"
    )
    with st.form("settings"):
        kw = st.text_area("补充关键词，用英文逗号隔开", cfg["keywords"])
        cols = st.columns(3)
        w = {
            k: cols[i % 3].number_input(k, 0, 100, cfg["weights"][k])
            for i, k in enumerate(e.W)
        }
        boards = st.data_editor(
            pd.DataFrame(cfg["boards"], columns=["company", "kind", "slug"]),
            num_rows="dynamic",
        )
        st.caption("kind 支持 greenhouse、lever、ashby、smart。slug 为公司招聘页标识。")
        if st.form_submit_button("保存并重新评分"):
            if sum(w.values()) != 100 or not kw.strip():
                st.error("权重合计必须为 100，关键词不能为空")
            else:
                with c:
                    c.execute("begin immediate")
                    for k, v in dict(
                        weights=w,
                        keywords=kw,
                        boards=boards.fillna("").to_dict("records"),
                    ).items():
                        c.execute(
                            "insert or replace into config values(?,?)",
                            (k, json.dumps(v)),
                        )
                    for j in e.rows(c):
                        if not j["applied"]:
                            e.score(j, p, w)
                            e.save(c, j)
                e.export(c)
                st.rerun()
    st.text(p["resume"])
    st.stop()
if page == "手动添加":
    with st.form("add"):
        a = {
            k: st.text_input(label)
            for k, label in zip(
                ["company", "title", "location", "url", "source"],
                ["公司", "职位", "地点", "原始 HTTPS 链接", "来源平台"],
            )
        }
        a["posted"] = st.date_input("发布日期", None)
        a["posted"] = str(a["posted"] or "")
        a["description"] = st.text_area("职位原文")
        if st.form_submit_button("添加岗位"):
            if all(a[k] for k in ["company", "title", "url", "source"]):
                report = {"新增": 0}
                a["manual"] = True
                with c:
                    e.ingest(c, [a], p, dict(cfg, keywords=a["title"]), report)
                st.write(report)
                e.export(c)
            else:
                st.error("请补全公司、职位、链接和来源")
    st.stop()
sent = [j for j in jobs if j["applied"]]
metrics = st.columns(4)
for col, k, v in zip(
    metrics,
    ["今天发现", "待申请推荐", "面试率", "回复率"],
    [
        sum(j["seen"][:10] == str(e.date.today()) for j in jobs),
        sum(not j["blocked"] and not j["applied"] and j["score"] >= 70 for j in jobs),
    ]
    + [
        f"{sum(bool(j[k]) for j in sent)/len(sent):.1%}" if sent else "—"
        for k in ["interview", "reply"]
    ],
):
    col.metric(k, v, border=True)
if page == "申请记录":
    jobs = [j for j in jobs if j["applied"] or j["status"] != "待审核"]
else:
    scope = st.radio(
        "筛选",
        ["可审核", "推荐 ≥70", "今日新增", "缺少原文", "全部含排除"],
        horizontal=True,
    )
    if scope != "全部含排除":
        jobs = [j for j in jobs if not j["applied"] and not j["blocked"]]
    if scope.startswith("推荐"):
        jobs = [j for j in jobs if j["score"] >= 70]
    if scope.startswith("今日"):
        jobs = [j for j in jobs if j["seen"][:10] == str(e.date.today())]
    if scope.startswith("缺少"):
        jobs = [j for j in jobs if not j["description"]]
origin = st.multiselect("来源平台", sorted(set(j["source"] for j in jobs)))
if origin:
    jobs = [j for j in jobs if j["source"] in origin]
a, b, d, h = st.columns(4)
query = a.text_input("公司或职位").lower()
loc = b.text_input("地点").lower()
role = d.selectbox("类型", ["全部"] + sorted({j["role"] for j in jobs}))
since = h.date_input("发布不早于", None)
jobs = [
    j
    for j in jobs
    if query in (j["company"] + j["title"]).lower()
    and loc in j["location"].lower()
    and role in ("全部", j["role"])
    and (not since or j.get("posted", "") >= str(since))
]
if not jobs:
    st.info("没有符合条件的记录")
    st.stop()
if st.toggle("严格按分数排序"):
    jobs.sort(key=lambda j: -j["score"])
st.caption(
    f"{len(jobs)} 个岗位 · 默认优先近 72 小时发布且达到 70 分的岗位。选中一行进行审核。"
)
sel = st.dataframe(
    pd.DataFrame(
        [
            [
                j["score"],
                "排除" if j["blocked"] else j["tier"],
                j["company"],
                j["title"],
                j["location"],
                j.get("posted", "")[:10],
                j["status"],
                j["follow"],
            ]
            for j in jobs
        ],
        columns=["分数", "建议", "公司", "岗位", "地点", "发布日", "状态", "跟进"],
    ),
    hide_index=True,
    on_select="rerun",
    selection_mode="single-row",
    height=275,
)
j = jobs[min((sel.selection.rows or [0])[0], len(jobs) - 1)]
key = str(j["id"]) + "-" + str(j["rev"])


def commit(event):
    e.update(c, j, event)
    st.rerun()


st.subheader(f"#{j['id']}　{j['company']} / {j['title']}")
if j["url"]:
    st.link_button("查看原始申请页", j["url"])
st.write(j["reason"])
st.caption(
    "经历证据词　"
    + ", ".join(j["evidence"])
    + "　　简历技能交集　"
    + ", ".join(j["matched"])
    + "　　未找到　"
    + ", ".join(j["missing"])
)
if j["blocked"]:
    st.error(" / ".join(j["blocked"]))
st.caption(
    j["source"]
    + "　赞助标记 "
    + j.get("visa", "未提供")
    + "　学历 "
    + str(j.get("degrees", []))
)
info, doc, review, track = st.tabs(["职位说明", "材料对比", "审核申请", "进度与备注"])
with info:
    text = st.text_area(
        "官网职位原文，保存后将重新评分", j["description"], height=300, key="jd" + key
    )
    if st.button("保存原文", disabled=bool(j["applied"])):
        j.update(description=text, manual=True)
        e.score(j, p, cfg["weights"])
        commit("更新原文")
out, directory = e.documents(j, p)
if not j["description"].strip():
    st.warning("当前仅按公司与岗位名制作初稿。请在职位说明补充 JD 后重新生成。")
if j["applied"]:
    st.caption(
        "当前为重新生成的参考稿，不代表已发送附件。历史版本保存在 private/versions。"
    )
st.download_button(
    "下载本岗位简历 + Cover Letter",
    pack.bundle(j, directory),
    pack.stem(j) + ".zip",
    key=key + "pack",
)
if j["status"] == "待提交" and directory.name != j.get("version") and not j["applied"]:
    j["status"] = "待审核"
    st.warning("材料已更新，请再次核准。")

with doc:
    if not j["applied"]:
        with st.expander("逐岗修改简历与求职信"):
            st.caption(
                "保留原有分段和标题。保存后须重新审核，岗位原文变化将切换到新草稿，历史 Word 文件仍保留。"
            )
            with st.form("edit" + key):
                cv = st.text_area(
                    "简历正文", out["resume"], height=330, max_chars=14000
                )
                cl = st.text_area(
                    "求职信正文", out["letter"], height=270, max_chars=8000
                )
                if st.form_submit_button("保存本岗位专属版本"):
                    if not cv.strip() or not cl.strip():
                        st.error("两份材料都需要内容")
                    else:
                        j.update(
                            edits=dict(resume=cv, letter=cl),
                            edit_key=e.fingerprint(j),
                            status="待审核",
                        )
                        j["version"] = e.documents(j, p)[1].name
                        commit("修改申请材料")
            if j.get("edits") and st.button("恢复自动草稿", key="reset" + key):
                j.pop("edit_key", None)
                j.pop("edits", None)
                j.update(status="待审核", version=e.documents(j, p)[1].name)
                commit("恢复草稿")
    st.code(
        "\n".join(
            difflib.unified_diff(
                p["resume"].splitlines(),
                out["resume"].splitlines(),
                fromfile="原始",
                tofile="调整后",
                lineterm="",
            )
        )
        or "保留原文",
        language="diff",
    )
    for kind, label in [("resume", "简历"), ("letter", "Cover Letter")]:
        with st.expander(label):
            st.text(out[kind])
        st.download_button(
            "下载 " + label,
            (directory / (kind + ".docx")).read_bytes(),
            pack.stem(j) + "_" + kind + ".docx",
        )
with review:
    st.text(out["resume"])
    letter = st.checkbox(
        "附上求职信",
        value=j.get("letter", j["needs_letter"]),
        key="letter" + key,
        disabled=j["status"] == "待提交",
    )
    if letter:
        st.text(out["letter"])
    details = {
        k: p[k]
        for k in [
            "name",
            "email",
            "phone",
            "school",
            "education",
            "experience",
            "major",
            "city",
            "state",
            "graduation",
        ]
    }
    details["first_name"] = st.text_input(
        "Given name，按证件确认",
        value=j.get("approved_names", {}).get("first_name", p["name"].split()[0]),
        key=key + "first",
        disabled=j["status"] == "待提交",
    )
    details["last_name"] = st.text_input(
        "Family name，按证件确认",
        value=j.get("approved_names", {}).get("last_name", p["name"].split()[-1]),
        key=key + "last",
        disabled=j["status"] == "待提交",
    )
    if j["status"] == "待提交" and j.get("approved_names"):
        details.update(j["approved_names"])
    st.json(details)
    if j.get("deadline") and j["deadline"] < str(e.date.today()):
        st.error("已过截止日期")
    elif j["applied"]:
        st.success("已经记录投递，请勿重复提交")
    elif j["blocked"] or not j["description"]:
        st.warning("请核实资格冲突或补齐职位说明。")
    elif j["status"] != "待提交":
        checks = [
            st.checkbox(q, key=key + "q" + str(i)) for i, q in enumerate(j["questions"])
        ]
        if st.button("我已核实全部问题及材料，确认申请意向", disabled=not all(checks)):
            j.update(
                status="待提交",
                filling=False,
                version=directory.name,
                letter=letter,
                approved_names={k: details[k] for k in ("first_name", "last_name")},
            )
            commit("本人核准材料，未提交")
    else:
        home.extension(j, details, letter, key)
        with st.expander("备用 · 单独打开 Edge 或复制资料"):
            dashboard.launch(j, details, directory, letter, key)
        st.info("请本人在官网核对所有答案并点击提交。遇到不确定的问题请先停止。")
        if st.button("取消确认"):
            j["status"] = "待审核"
            commit("取消确认")
        if st.checkbox("我已经在官网提交并核实成功", key="sent" + key) and st.button(
            "登记成功投递"
        ):
            j.update(applied=str(e.date.today()), status="已投递")
            commit("本人确认投递")
with track:
    if not j["applied"]:
        with st.expander("已在官网投递？直接补登记（无需重新申请）"):
            day = st.date_input(
                "实际投递日", None, max_value=e.date.today(), key=key + "day"
            )
            if st.checkbox("已核对官网提交成功", key=key + "done") and st.button(
                "补登记"
            ):
                j.update(applied=str(day or "日期待核实"), status="已投递", version="")
                commit("本人补登记")
    elif j["applied"] == "日期待核实":
        day = st.date_input(
            "补全投递日", None, max_value=e.date.today(), key=key + "day"
        )
        if day and st.button("保存投递日"):
            j["applied"] = str(day)
            commit("补全日期")
    with st.form("progress" + key):
        for k, label in [("deadline", "截止日"), ("follow", "跟进日")]:
            j[k] = str(
                st.date_input(label, e.date.fromisoformat(j[k]) if j[k] else None) or ""
            )
        j["note"] = st.text_area("备注", j["note"])
        if j["applied"]:
            options = receipts.STATES
            j["status"] = st.selectbox("状态", options, options.index(j["status"]))
            j["interview"] = st.text_input("面试进度", j["interview"])
            j["reply"] = st.checkbox("收到人工回复", j["reply"]) or bool(j["interview"])
        if st.form_submit_button("更新记录"):
            if not j["applied"]:
                e.score(j, p, cfg["weights"])
            commit("更新进度")
    st.text("\n".join(j["history"]))
