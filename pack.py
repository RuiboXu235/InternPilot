"""Build application documents from the current profile."""
import re, io, zipfile
from . import materials, match


def build(j, p):
    result = match.evaluate(j, p)
    result["score"] = j.get("score", result["score"])
    return materials.drafts(j, p, result)


def stem(j):
    return re.sub(
        r"[^a-zA-Z0-9_-]+",
        "_",
        f'Application_{j["company"][:22]}_{j["title"][:40]}_{j["id"]}',
    ).strip("_")


def bundle(j, folder):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k in ("resume", "letter"):
            z.write(folder / (k + ".docx"), stem(j) + "_" + k + ".docx")
    return b.getvalue()
