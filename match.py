"""Local, explainable ranking. A score is never authorization to apply."""

from __future__ import annotations

import re
import unicodedata


def _clean(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    value = value.translate(str.maketrans("’–—‑", "'---"))
    return re.sub(r"\s+", " ", value).strip()


def _has(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.I) is not None


_ROLES = {
    "Data Engineering": r"data (?:engineer\w*|infrastructure|platform|pipeline\w*|warehouse\w*)|analytics engineer\w*|etl developer\w*",
    "Data Science": r"data scien(?:ce|tists?)|machine learning|applied scien(?:ce|tists?)|statisticians?|predictive analytics",
    "Business Intelligence": r"business intelligence|bi|business insights?|reporting analyst\w*",
    "Data Processing": r"data (?:process\w*|management|operations?|quality|integrity|governance|curation|annotation)",
    "Research Analyst": r"(?:market|investment|equity|quantitative|economic|financial|operations?|customer|consumer|user|business|strategy) research|research (?:and )?analy(?:sts?|tics|sis)|research associate|market intelligence",
    "Data Analytics": r"data analy(?:sts?|tics|sis)|analytics|(?:product|marketing|business|insights?|operations?|quantitative|statistical|growth|strategy|market) analysts?|data insights?",
}
_INTERN = r"\b(?:intern(?:ship)?s?|co[ -]?op|summer (?:analysts?|associates?|students?|trainees?))\b"


def _role(job: dict) -> tuple[str, bool, bool]:
    title = _clean(job.get("title", ""))
    desc = _clean(job.get("description", ""))
    text = re.sub(r"[ ,&/|:()\-]+", " ", title)
    internship = _has(_INTERN, title) or _has(
        r"\b(?:(?:this|the|an?|paid|summer|our) intern(?:ship)?|internship (?:program|role|position)|as (?:a|an) [\w ]{1,35} intern)\b",
        desc[:3000],
    )
    for category, pattern in _ROLES.items():
        if _has(r"\b(?:" + pattern + r")\b", text):
            return category, internship, True
    # Generic analyst and research titles need evidence of data work.
    if _has(r"\b(?:analysts?|research|intern(?:ships?)?|data|insights?)\b", text):
        if _has(r"\bdata\b", text):
            return "Data Analytics", internship, False
        if (
            not _has(
                r"\b(?:software|hardware|design|processor|accounting|sales|legal|security|writing|human resources?)\b",
                text,
            )
            and _has(r"\b(?:analysts?|research)\b", text + " " + desc[:800])
            and _has(
                r"\b(?:sql|data analy\w+|statistics|tableau|python|power bi|market research|quantitative)\b",
                desc,
            )
        ):
            return (
                (
                    "Research Analyst"
                    if _has(r"\bresearch\b", text)
                    else "Data Analytics"
                ),
                internship,
                False,
            )
    return "", internship, False


def relevant(job: dict) -> bool:
    """Fast board prefilter. Preserve incomplete seasons/locations for manual review."""
    category, internship, _ = _role(job)
    return bool(category and internship)


_STATES = (
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO "
    "MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
).replace(" ", "|")
_US = (
    r"\b(?:united states(?: of america)?|u\.?s\.?(?:a\.?)?|california|new york|"
    r"massachusetts|illinois|texas|new jersey|washington|florida|pennsylvania|"
    r"connecticut|michigan|ohio|arizona|colorado|minnesota|virginia|north carolina|"
    r"chicago|seattle|san francisco|new york city|nyc|boston|austin|denver|palo alto|"
    r"dallas|houston|atlanta|los angeles|san diego|san jose|pittsburgh|menlo park|"
    r"mountain view|redmond|bellevue|philadelphia|cupertino|sunnyvale|portland)\b"
)
_NON_US = (
    r"\b(?:canada|toronto|montreal|vancouver|ontario|ind[ia]{2}|bengaluru|bangalore|"
    r"hyderabad|mumbai|london|uk|united kingdom|england|ireland|dublin|europe|emea|"
    r"asia|apac|germany|france|paris|berlin|netherlands|amsterdam|spain|switzerland|"
    r"poland|israel|australia|new zealand|sydney|japan|china|hong kong|singapore|"
    r"taiwan|south korea|malaysia|mexico|brazil|argentina|latam|philippines)\b"
)


def _location(location: str) -> str:
    foreign = _has(_NON_US, location)
    country = _has(r"\b(?:united states|u\.?s\.?(?:a\.?)?)\b", location)
    state = re.search(r"(?:,\s*|\s+)(" + _STATES + r")(?=$|\W)", location)
    # "Toronto, CA" and "London, ON" must not be read as US locations.
    if foreign and not country:
        if _has(_US, location) or (state and state[1] != "CA"):
            return "mixed"
        return "foreign"
    if country or _has(_US, location) or state:
        return "mixed" if foreign else "us"
    return "unknown"


def _term(title: str, desc: str) -> str:
    """A graduation year or a posting date in the description is not an internship year."""
    year = r"(?:20\d{2}|'\d{2})"
    summer = r"(?:summer|(?:may|june?)(?:\s*(?:-|to|through|/)\s*(?:aug(?:ust)?|sep(?:tember)?))?)"
    gap = r"[ ,:/-]*(?:(?:of|intern(?:ship)?s?|program|analyst|associate)[ ,:/-]+){0,3}"
    for part in (title, desc):
        # Remove dates clearly attached to graduation requirements.
        part = re.sub(
            r"\b(?:graduat(?:e|ing|ion)|class of)\b[^.;\n]{0,42}?\b(?:20\d{2})\b",
            "",
            part,
            flags=re.I,
        )
        dates = re.findall(r"\b" + summer + gap + "(" + year + r")\b", part, re.I)
        dates += re.findall(r"(" + year + r")" + gap + r"summer\b", part, re.I)
        if dates:
            yrs = {d[-2:] for d in dates}
            return ("yes" if yrs == {"27"} else "unknown") if "27" in yrs else "no"
    if _has(r"\bsummer\b", title) and _has(r"\b2027\b", title):
        return "yes"
    if _has(r"\b(?:fall|autumn|winter|spring)\b", title) and not _has(
        r"\bsummer\b", title
    ):
        return "no"
    if _has(r"\b20\d{2}\b", title) and not _has(r"\b2027\b", title):
        return "no"
    if _has(r"\bsummer\b", title) or _has(r"\b2027\b", title):
        return "partial"
    return "unknown"


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_DATE = re.compile(
    r"\b(?:(jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*|"
    r"fall|autumn|winter|spring|summer|0?[1-9]|1[0-2])[ ./,-]+)?(20\d{2})(?:[-/](0?[1-9]|1[0-2])\b)?\b",
    re.I,
)
_GRAD = re.compile(
    r"\b(?:graduation(?: dates?| window)?|graduating|(?:to |must |will )?graduate(?= (?:by|between|after|before|in|no |on |from (?:[a-z]+ )?20))|class of)\b",
    re.I,
)


def _bounds(m: re.Match) -> tuple[int, int]:
    name, year, month = m.groups()
    base = int(year) * 12
    label = (month or name or "").lower()
    if label.isdigit():
        low = high = int(label)
    elif label[:3] in _MONTHS:
        low = high = _MONTHS.index(label[:3]) + 1
    else:
        low, high = {
            "fall": (8, 12),
            "autumn": (8, 12),
            "spring": (1, 6),
            "summer": (5, 9),
        }.get(label, (1, 12))
    return base + low, base + high


def _graduation(text: str, graduation: str) -> str:
    """Compare explicit graduation dates. Uncertain wordings remain reviewable."""
    if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])", graduation):
        return "profile"
    when = int(graduation[:4]) * 12 + int(graduation[5:])
    results = set()
    for anchor in _GRAD.finditer(text):
        tail = text[anchor.end() : anchor.end() + 120].lower()
        tail = re.split(
            r"[;!?]|(?<!\b[a-z]{3})\.(?!\d)|\b(?:internship|employment|start date|deadline)\b",
            tail,
        )[0]
        dates = list(_DATE.finditer(tail))
        if not dates or dates[0].start() > 48:
            continue
        first = dates[0]
        before = tail[: first.start()]
        after = tail[first.end() :]
        a, b = _bounds(first)
        if "winter" in tail or _has(
            r"\b(?:prefer\w*|ideally|such as|e\.g|example)\b",
            text[max(0, anchor.start() - 24) : anchor.end()] + tail,
        ):
            results.add("review")
            continue
        if len(dates) > 1:
            sep = tail[first.end() : dates[1].start()].strip(" ,")
            c, d = _bounds(dates[1])
            if sep in {"to", "and", "-", "through", "until", "/"} and a <= d:
                fits = a <= when <= d
            elif sep == "or":
                fits = a <= when <= b or c <= when <= d
            else:
                results.add("review")
                continue
        elif _has(
            r"(?:no earlier than|not before|on or after|at least|from|starting)\s*$",
            before,
        ) or _has(r"^\s*(?:or (?:later|after|beyond)|and (?:later|beyond)|\+)", after):
            fits = when >= a
        elif _has(r"(?:no later than|not after|on or before|by)\s*$", before) or _has(
            r"^\s*or (?:earlier|before)", after
        ):
            fits = when <= b
        elif _has(r"after\s*$", before):
            fits = when > b
        elif _has(r"(?:prior to|before)\s*$", before):
            fits = when < a
        elif _has(
            r"\b(?:between|through|around|approximately|within)\b", before
        ) or _has(r"\b(?:or|and|through|to)\b", after[:10]):
            results.add("review")
            continue
        else:
            fits = a <= when <= b
        results.add("yes" if fits else "no")
    if len(results) == 1:
        return results.pop()
    return "review" if results or _GRAD.search(text) else "none"


_FIELDS = {
    "Data Science": r"data science|数据科学",
    "Analytics": r"data analy(?:sis|tics)|business analytics|数据分析|商业分析",
    "Statistics": r"(?:bio)?statistic(?:al science|s)|统计学",
    "Computer Science": r"computer science|computer engineering|计算机科学",
    "Mathematics": r"(?:applied )?math(?:ematics)?|数学",
    "Economics": r"economics|econometrics|经济学",
    "Business": r"business(?: administration)?|工商管理",
    "Finance": r"finance|金融学",
    "Engineering": r"engineering|工程学",
    "Information Systems": r"information systems|information science|信息系统",
    "Operations Research": r"operations research|运筹学",
}
_DEGREES = {
    "Bachelor": r"bachelor'?s?|undergrad(?:uates?)?|b\.s\.|b\.a\.",
    "Master": r"master'?s?|m\.s\.|m\.a\.|mba",
    "PhD": r"ph\.?d\.?|doctoral|doctorate",
}


def _fields(text: str) -> set[str]:
    return {
        name
        for name, pattern in _FIELDS.items()
        if _has(r"(?<!\w)(?:" + pattern + r")(?!\w)", text)
    }


def _degrees(text: str) -> set[str]:
    found = {
        name
        for name, pattern in _DEGREES.items()
        if _has(r"(?<!\w)(?:" + pattern + r")(?!\w)", text)
    }
    if _has(r"\bgraduate (?:students?|degree|program)\b", text):
        found.update({"Master", "PhD"})
    return found


# Canonical labels are used only for matching; the CV retains its original wording.
_SKILLS = {
    "Python": "python",
    "SQL": "sql",
    "R": r"(?-i:R)(?![&-]D)",
    "Excel": "excel",
    "PowerPoint": r"power ?point",
    "Tableau": "tableau",
    "Power BI": r"power ?bi",
    "Looker": "looker",
    "Google Sheets": "google sheets",
    "DAX": "dax",
    "Pandas": "pandas",
    "NumPy": "numpy",
    "Matplotlib": "matplotlib",
    "Seaborn": "seaborn",
    "scikit-learn": r"scikit[ -]?learn|sklearn",
    "PyTorch": "pytorch",
    "TensorFlow": "tensorflow",
    "Machine Learning": "machine learning",
    "NLP": "nlp|natural language processing",
    "Statistics": "statistics",
    "Statistical modeling": r"statistical modelling|statistical modeling",
    "Regression": r"regression",
    "Logistic regression": "logistic regression",
    "A/B testing": r"a/b test(?:ing|s)?",
    "Forecasting": "forecasting",
    "Data visualization": r"data visuali[sz]ation",
    "Dashboards": r"dashboards?",
    "Data cleaning": "data cleaning",
    "Data processing": "data processing",
    "Data modeling": r"data modell?ing",
    "Data pipelines": r"data pipelines?",
    "Data warehousing": r"data warehousing|data warehouses?",
    "ETL": "etl",
    "dbt": "dbt",
    "Spark": r"(?:apache )?spark",
    "PySpark": "pyspark",
    "Hadoop": "hadoop",
    "Airflow": r"(?:apache )?airflow",
    "Kafka": r"(?:apache )?kafka",
    "Snowflake": "snowflake",
    "Databricks": "databricks",
    "BigQuery": "bigquery",
    "AWS": r"aws|amazon web services",
    "GCP": r"gcp|google cloud(?: platform)?",
    "Azure": "azure",
    "Git": "git",
    "Linux": "linux",
    "Java": "java",
    "Scala": "scala",
    "SAS": "sas",
    "Stata": "stata",
    "SPSS": "spss",
    "PostgreSQL": r"postgres(?:ql)?",
    "MySQL": "mysql",
    "Market research": "market research",
    "Market sizing": "market sizing",
    "Competitive analysis": "competitive analysis",
    "Industry trends": "industry trends",
    "Report writing": r"(?:research )?report writing",
    "Quantitative research": "quantitative research",
    "Econometrics": "econometrics",
    "Data mining": "data mining",
}
_PATTERNS = {
    k: re.compile(r"(?<!\w)(?:" + p + r")(?!\w)", re.I) for k, p in _SKILLS.items()
}
_UNVERIFIED = re.compile(
    r"\b(?:no|never|not|without|lack(?:s|ing)?|unfamiliar|interested in|eager to|hoping to|want to|would like to|plan to|seeking|aspiring|yet to|future goals?)\b",
    re.I,
)


def skills(text: str, *, verified: bool = False) -> list[str]:
    """Names of explicit keyword mentions, in source order, not an assessment of proficiency."""
    if verified:
        text = re.sub(r"(?:https?://|www\.)\S+|\S+@\S+", "", text)
        text = "\n".join(s for s in text.splitlines() if not _UNVERIFIED.search(s))
    text = _clean(text)
    hits = [
        (m.start(), name)
        for name, pattern in _PATTERNS.items()
        if (m := pattern.search(text))
    ]
    return [name for _, name in sorted(hits)]


_SENSITIVE = (
    r"\b(?:visa\w*|sponsor(?:s|ship|ships|ed|ing)?|work (?:permit|eligibility|status|rights?|authori[zs]ation)|"
    r"authori[zs](?:ation|ed|e) (?:to (?:legally )?work|for employment)|eligible to work|right to work|"
    r"eligibility to work|citizen\w*|immigration|permanent residen\w*|green card|security clearance|"
    r"cpt|opt|stem opt|ead|h[ -]?1[ -]?b|f[ -]?1|j[ -]?1|itar|export control\w*|u\.?s\.? persons?)\b"
)
_NO_SPONSOR = (
    r"\b(?:without (?:the )?(?:need for )?(?:future |current |employer |visa |immigration |company |any )*sponsorship|"
    r"no (?:visa |immigration |employment |employer )?sponsorship|"
    r"(?:will not|cannot|can't|do not|does not|unable to|not able to|won't) (?:be able to )?"
    r"(?:(?:provide|offer|support) )?(?:any |visa |employment |immigration |work visa )*sponsor(?:ship)?|"
    r"sponsorship (?:is )?(?:not available|unavailable|not offered|not provided))\b"
)
_MUST_AUTH = (
    r"\b(?:must (?:already )?(?:be |have )?(?:legally )?(?:authori[zs]ed to work|eligible to work|"
    r"(?:valid |current )?work authori[zs]ation)|work authori[zs]ation (?:is )?required)\b"
)


def _letter(text: str) -> bool:
    for part in re.split(r"[.;!?]", text.lower()):
        if _has(r"\bcover[ -]?letters?\b", part) and not _has(
            r"\b(?:optional|not (?:required|necessary|needed)|no (?:need|cover)|do not|don't|not submit|if (?:desired|available)|welcome but|without a|or (?:a )?cover)\b",
            part,
        ):
            return True
    return False


def evaluate(job: dict, profile: dict) -> dict:
    """Pure deterministic ranking and independent eligibility / review lists."""
    title, desc, location = (
        _clean(job.get(k, "")) for k in ("title", "description", "location")
    )
    text = f"{title}. {desc}"
    reasons, questions, blockers = [], [], []
    score = 0

    def add(label: str, points: int, maximum: int):
        nonlocal score
        score += points
        reasons.append(f"{label} · {points}/{maximum}")

    category, internship, direct = _role(job)
    if not category:
        questions.append("岗位名称未明确匹配数据或研究方向，是否属于你的目标岗位？")
    if not internship:
        questions.append("职位未明确注明实习性质，请核对用工类型。")
    if not desc:
        questions.append("职位描述为空，请补充官网原文并核对申请要求。")
    add(
        category or "岗位方向不明",
        (25 if direct else 18 if category else 0) if internship else 0,
        25,
    )

    term = _term(title, desc)
    if term == "no":
        blockers.append("职位标注的年份或季节与 2027 暑期不符。")
    elif term != "yes":
        questions.append("请确认该实习的工作时间是否为 2027 年夏季。")
    add(
        "2027 暑期" if term == "yes" else "实习时间未匹配",
        {"yes": 15, "partial": 7}.get(term, 0),
        15,
    )

    region = _location(location)
    if region == "foreign":
        blockers.append("列明的工作地点在美国境外。")
    elif region != "us":
        questions.append("请核对是否可在美国工作，包括远程岗位的居住地限制。")
    add("美国工作地点", {"us": 10, "mixed": 5}.get(region, 0), 10)

    graduation = profile.get("graduation", "")
    grad = _graduation(text, graduation)
    if grad == "no":
        blockers.append(f"预计毕业时间 {graduation} 不符合职位列出的毕业时间。")
    elif grad == "review":
        questions.append(
            f"请确认职位毕业时间限制是否接受 {graduation or '你的毕业时间'}。"
        )
    elif grad == "profile":
        questions.append("请填写预计毕业年月。")
    if _has(
        r"\b(?:return(?:ing)? to (?:school|university|college|studies)|semester remaining|semester left)\b",
        desc,
    ):
        questions.append("实习结束后是否仍在读并符合返校或剩余学期要求？")
    add(
        "未列明毕业时间" if grad == "none" else "毕业时间",
        {"yes": 9, "none": 6}.get(grad, 0),
        9,
    )

    degree = profile.get("degree", "unknown")
    degrees = _degrees(text)
    degree_known = degree in _DEGREES
    if not degree_known:
        questions.append("请确认当前在读学位。")
    elif degrees and degree not in degrees:
        if _has(r"\b(?:only|required|must be|must currently be)\b", text) and not _has(
            r"\bprefer\w*\b", text
        ):
            # Restrict hard decisions to explicit degree requirements, not "SQL required".
            if _has(
                r"(?:ph\.?d\.?|doctorate|doctoral|bachelor'?s?|master'?s?|undergraduate)(?: degree| students?| candidates?)? (?:is )?(?:only|required)|must (?:currently )?be (?:an? |(?:currently )?(?:pursuing|enrolled in) (?:an? )?)(?:ph\.?d|doctorate|doctoral|bachelor|master|undergrad)",
                text,
            ):
                blockers.append("明确列出的学位要求与当前在读学位不符。")
            else:
                questions.append("请核对该岗位的在读学位要求。")
        else:
            questions.append("请核对该岗位的在读学位要求。")
    add(
        "在读学位" if degrees else "未列明学位要求",
        (4 if degree in degrees else 3 if not degrees else 0) if degree_known else 0,
        4,
    )

    major = _clean(profile.get("major", ""))
    major_fit = bool(
        major and (major.lower() in text.lower() or _fields(major) & _fields(text))
    )
    if not major:
        questions.append("请填写实际专业，以便核对教育背景。")
    elif not major_fit and _has(
        r"\b(?:degree in|major(?:ing)? in|field of study|related field)\b", desc
    ):
        questions.append("请确认你的专业是否属于职位接受的专业或相关领域。")
    add(
        "专业关键词" if major_fit else "专业未直接匹配",
        7 if major_fit else 3 if major else 0,
        7,
    )

    resume = profile.get("resume", "").strip()
    target = skills(desc)
    verified = set(skills(resume, verified=True))
    matched = [s for s in target if s in verified]
    missing = [s for s in target if s not in verified]
    if not resume:
        questions.append("请先导入并核对简历正文。")
    add(
        f"简历关键词 {len(matched)}/{len(target)}" if target else "未识别技能关键词",
        round(25 * len(matched) / len(target)) if target else 0,
        25,
    )

    auth = profile.get("authorized", "unknown")
    sponsorship = profile.get("sponsorship", "unknown")
    if auth not in {"yes", "no"}:
        questions.append("实习期间是否具备在美国合法工作的许可？请自行核实。")
    if sponsorship not in {"yes", "no"}:
        questions.append("现在或将来是否需要雇主提供签证或工作许可担保？")
    if _has(_SENSITIVE, text):
        questions.append(
            "岗位涉及签证、身份、工作许可或担保要求，请逐项核对原文并亲自回答。"
        )
    no_sponsor = sponsorship == "yes" and _has(_NO_SPONSOR, text)
    if no_sponsor:
        blockers.append("职位注明不提供担保，你的资料显示需要担保。")
    if auth == "no":
        questions.append("资料显示暂无工作许可，请核实实习期间是否符合聘用条件。")
        if _has(_MUST_AUTH, text):
            blockers.append("职位明确要求工作许可，当前资料显示不具备。")
    add(
        "工作许可自报信息",
        5 if auth == "yes" and not no_sponsor and sponsorship in {"yes", "no"} else 0,
        5,
    )

    if blockers and score > 39:
        score = 39
        reasons.append("存在明确冲突，最高 39 分")
    elif score >= 75 and not (
        category
        and internship
        and desc
        and resume
        and major
        and matched
        and term == "yes"
        and region == "us"
        and grad != "profile"
    ):
        score = 74
        reasons.append("核心信息不完整，最高 74 分")
    return {
        "score": score,
        "reasons": reasons,
        "questions": questions,
        "blockers": blockers,
        "matched": matched,
        "missing": missing,
        "category": category or "待核对",
        "needs_letter": _letter(desc),
    }
