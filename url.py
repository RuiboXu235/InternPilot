import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from . import sources

Invalid = ValueError


def canonical(url):
    host = sources._secure_host(url)
    if not host or host.endswith((".local", ".localhost")):
        raise Invalid("岗位链接须为不含账号和自定义端口的完整 HTTPS 网址。")
    alert = sources._alert_link(url)
    if alert:
        return alert[1]
    u = urlsplit(url)
    path = u.path.rstrip("/")
    if host in ("jobs.lever.co", "jobs.ashbyhq.com"):
        path = re.sub(r"/(apply|application)$", "", path)
    if host == "boards.greenhouse.io":
        host = "job-boards.greenhouse.io"
    query = sorted(
        (k, v)
        for k, v in parse_qsl(u.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "mc_"))
        and k.lower()
        not in ("source", "ref", "refid", "trk", "gh_src", "fbclid", "gclid")
    )
    # Some corporate sites route job pages through the URL fragment.
    fragment = u.fragment if "/" in u.fragment or "=" in u.fragment else ""
    return urlunsplit(("https", host, path, urlencode(query), fragment))
