"""Build drafts locally from confirmed text. No external model or résumé upload."""

from __future__ import annotations

import io
import re

from .match import skills

_BULLET = re.compile(r"^\s*(?:[-•▪●*◦‣])\s+")
_SKILL_ROW = re.compile(
    r"^(\s*(?:(?:technical |relevant |core )?skills|programming(?: languages| & data analysis)?|"
    r"data (?:analysis|science|engineering)|technologies|tools|libraries|frameworks|"
    r"visualization(?: & reporting)?|business & research|databases|languages)\s*:\s*)(.+)$",
    re.I,
)
_HEADING = re.compile(
    r"^(?:(?:professional|work|research|relevant|internship|leadership|project|industry|volunteer) )?"
    r"(?:experience|education|skills|projects|technical skills|technical expertise|qualifications|"
    r"certifications|awards|honors|additional information|summary|activities|leadership|publications)"
    r"(?: (?:and|&) (?:activities|awards|interests|honors|certifications|projects|leadership))?:?$",
    re.I,
)
_ACTION = re.compile(
    r"^(?:analyzed|assessed|automated|built|calculated|cleaned|collected|collaborated|combined|"
    r"compared|compiled|conducted|contributed|coordinated|created|delivered|designed|developed|"
    r"documented|estimated|evaluated|examined|explored|extracted|forecasted|gathered|generated|"
    r"identified|implemented|improved|integrated|investigated|led|maintained|managed|measured|"
    r"modeled|monitored|optimized|organized|performed|prepared|presented|processed|produced|"
    r"researched|reviewed|streamlined|summarized|supported|surveyed|synthesized|tested|tracked|"
    r"trained|transformed|translated|used|utilized|validated|visualized|worked|wrote)\b",
    re.I,
)
_GOAL = {
    "Data Science": "I would start by defining the outcome the team needs to predict, then compare a simple baseline with more complex models and examine where their predictions fail.",
    "Data Analytics": "I would start by asking which decision an analysis should inform. I would check how the metrics are defined and show whether the conclusion changes across customer segments or time periods.",
    "Data Engineering": "I would first trace a dataset from source to report, identify where records could be lost or duplicated, and build checks at those points.",
    "Data Processing": "I would document how records move from raw inputs to a clean dataset and flag exceptions for review so that unusual observations are not silently discarded.",
    "Business Intelligence": "I would start with the questions a dashboard needs to answer, check its measures against the source records, and document the definitions so that different teams can interpret the results consistently.",
    "Research Analyst": "I would compare independent sources, document the assumptions behind each estimate, and explain which conclusions hold up when those assumptions change.",
}
_MONTH = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _rank(line: str, targets: list[str]) -> tuple[int, int]:
    present = set(skills(line, verified=True))
    hits = [i for i, name in enumerate(targets) if name in present]
    return -len(hits), min(hits, default=len(targets))


def _tailor(resume: str, targets: list[str]) -> str:
    """Reorder only intact peer items. Never append terms or move claims across employers."""
    lines = resume.splitlines()
    i = 0
    while i < len(lines):
        if _BULLET.match(lines[i]):
            j = i + 1
            while j < len(lines) and _BULLET.match(lines[j]):
                j += 1
            # A wrapped bullet or an indented sub-list must stay with its parent.
            group = lines[i:j]
            if (
                len(group) > 1
                and all(s.rstrip().endswith((".", "!", "?")) for s in group)
                and len({_BULLET.match(s)[0] for s in group}) == 1
            ):
                lines[i:j] = sorted(group, key=lambda s: _rank(s, targets))
            i = j
            continue
        match = _SKILL_ROW.match(lines[i])
        if match and not re.search(
            r"[()[\]{}]|\b(?:basic|advanced|intermediate|learning|beginner)\b",
            match[2],
            re.I,
        ):
            raw = match[2]
            delimiter = next((d for d in (", ", " | ", "; ") if d in raw), None)
            if delimiter and not raw.endswith((".", ":", ";", ",")):
                items = raw.split(delimiter)
                if all(0 < len(item) < 65 for item in items):
                    lines[i] = match[1] + delimiter.join(
                        sorted(items, key=lambda s: _rank(s, targets))
                    )
        i += 1
    return "\n".join(lines)


def _line(text: str) -> str:
    return " ".join(text.split()).strip()


def _education(profile: dict) -> str:
    major = _line(profile.get("major", ""))
    graduation = profile.get("graduation", "")
    degree = {
        "Bachelor": "a bachelor’s degree",
        "Master": "a master’s degree",
        "PhD": "a PhD",
    }.get(profile.get("degree"))
    education = ""
    if degree:
        education = f"I am pursuing {degree}" + (f" in {major}" if major else "")
    elif major:
        education = f"I am studying {major}"
    if re.fullmatch(r"20\d\d-(?:0[1-9]|1[0-2])", graduation):
        when = f"{_MONTH[int(graduation[5:])-1]} {graduation[:4]}"
        education += (
            " and expect" if education else "I expect"
        ) + f" to graduate in {when}"
    return (education + ".") if education else ""


def _examples(resume: str, targets: list[str]) -> str:
    # Use only complete, affirmative action bullets, preserving qualifiers and numbers.
    candidates = []
    for raw in resume.splitlines():
        if not _BULLET.match(raw):
            continue
        line = _BULLET.sub("", raw).strip()
        if (
            _ACTION.match(line)
            and 32 <= len(line) <= 320
            and line.endswith(".")
            and not re.search(
                r"https?://|@|\b(?:visa|sponsorship|work permit|citizen\w*|cpt|opt)\b",
                line,
                re.I,
            )
        ):
            candidates.append(line)
    best = sorted(dict.fromkeys(candidates), key=lambda s: _rank(s, targets))[:2]
    return " ".join("I " + s[0].lower() + s[1:] for s in best)


def _list(items: list[str]) -> str:
    return (
        ", ".join(items[:-1]) + ", and " + items[-1]
        if len(items) > 2
        else " and ".join(items)
    )


def drafts(job: dict, profile: dict, result: dict) -> dict:
    """Return plain text, never publishing materials or claiming unavailable skills."""
    original = profile.get("resume", "").strip()
    if not original:
        return {"resume": "", "letter": ""}
    evidence = set(skills(original, verified=True))
    targets = [s for s in result.get("matched", []) if s in evidence]
    tailored = (
        _tailor(original, targets)
        if result.get("score", 0) >= 70 and targets
        else original
    )
    title = _line(job.get("title", "")) or "internship"
    company = _line(job.get("company", ""))
    name = _line(profile.get("name", ""))
    opening = (
        f"I am applying for the {title} position"
        + (f" at {company}" if company else "")
        + "."
    )
    education = _education(profile)
    examples = _examples(original, targets)
    interest = ""
    if targets:
        # Name the overlap as an interest, never as mastery or years of experience.
        interest = (
            f"The role’s focus on {_list(targets[:3])} is of particular interest to me."
        )
    goal = _GOAL.get(
        result.get("category"),
        "I would work with the team to define the question, check the evidence, and communicate the limits of each finding.",
    )
    close = "Thank you for considering my application. I would welcome the opportunity to discuss how I could contribute to your team this summer."
    sign = "Sincerely," + ("\n" + name if name else "")
    paragraphs = [
        "Dear Hiring Team,",
        " ".join(s for s in (opening, education, interest) if s),
        examples,
        goal,
        close,
        sign,
    ]
    return {"resume": tailored, "letter": "\n\n".join(s for s in paragraphs if s)}


def to_docx(text: str, kind: str) -> bytes:
    if kind == "resume":
        from .layout import render
        return render(text)
    """Export the approved text to a simple ATS-friendly one-column Word document."""
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    if kind not in {"resume", "letter"}:
        raise ValueError("仅支持简历或求职信。")
    resume = kind == "resume"
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    doc.core_properties.title = "Résumé" if resume else "Cover Letter"
    page = doc.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.left_margin = page.right_margin = Inches(0.65 if resume else 1)
    page.top_margin = page.bottom_margin = Inches(0.55 if resume else 1)
    base = doc.styles["Normal"]
    base.font.name = "Calibri"
    base.font.size = Pt(10.5 if resume else 11.5)
    base.font.color.rgb = RGBColor.from_string("182733")
    base.paragraph_format.line_spacing = 1.0 if resume else 1.15
    base.paragraph_format.space_after = Pt(1.2 if resume else 0)
    navy = RGBColor.from_string("174F64")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)
    if not resume:
        for block in re.split(r"\n\s*\n", text.strip()):
            p = doc.add_paragraph(block.strip())
            p.paragraph_format.space_after = Pt(12)
    else:
        lines = [s.strip() for s in text.splitlines() if s.strip()]
        for i, line in enumerate(lines):
            p = doc.add_paragraph()
            fmt = p.paragraph_format
            if _HEADING.fullmatch(line):
                fmt.space_before = Pt(4)
                fmt.keep_with_next = True
                run = p.add_run(line)
                run.bold = True
                run.font.color.rgb = navy
                run.font.size = Pt(11)
            elif (
                i == 0
                and len(line) < 60
                and "@" not in line
                and not _BULLET.match(line)
            ):
                run = p.add_run(line)
                run.bold = True
                run.font.size = Pt(17)
                run.font.color.rgb = navy
                fmt.keep_with_next = True
            elif _BULLET.match(line):
                fmt.left_indent = Inches(0.15)
                fmt.first_line_indent = Inches(-0.15)
                p.add_run(line)
            elif match := _SKILL_ROW.match(line):
                p.add_run(match[1]).bold = True
                p.add_run(match[2])
            else:
                run = p.add_run(line)
                if i + 1 < len(lines) and _BULLET.match(lines[i + 1]):
                    run.bold = True
                    fmt.keep_with_next = True
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue()
