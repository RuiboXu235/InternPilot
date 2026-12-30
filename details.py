"""Read only fixed public API hosts, never arbitrary links in the feed."""

import re
from .sources import _get_json, _html_text, _board_job
from .url import canonical


def description(job):
    link = canonical(job["url"]).split("?")[0]
    gh = re.fullmatch(r"https://job-boards.greenhouse.io/([\w-]+)/jobs/(\d+)", link)
    lever = re.fullmatch(r"https://jobs.lever.co/([\w-]+)/([a-f0-9-]{36})", link)
    smart = re.fullmatch(
        r"https://jobs.smartrecruiters.com/([\w-]+)/(\d+)(?:-.*)?", link
    )
    if gh:
        obj = _get_json(
            "https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s" % gh.groups()
        )
        return (_board_job("greenhouse", job["company"], obj) or {}).get(
            "description", ""
        )
    if lever:
        obj = _get_json(
            "https://api.lever.co/v0/postings/%s/%s?mode=json" % lever.groups()
        )
        return (_board_job("lever", job["company"], obj) or {}).get("description", "")
    if smart:
        obj = _get_json(
            "https://api.smartrecruiters.com/v1/companies/%s/postings/%s"
            % smart.groups()
        )
        return "\n".join(
            _html_text(x.get("text", "")) for x in obj["jobAd"]["sections"].values()
        )
    return None
