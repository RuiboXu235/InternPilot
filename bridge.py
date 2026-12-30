"""Short-lived, per-job capability for the unpacked Edge extension."""

import json, threading, secrets, base64, time, re
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from . import pack

PORT = 18727


def valid_form(url):
    if not re.fullmatch(r"[!-~]{1,4096}", url) or chr(92) in url:
        return False
    u = urlsplit(url)
    return (
        u.scheme == "https"
        and not u.username
        and not u.password
        and not u.port
        and u.path not in ("", "/")
        and (
            u.hostname
            in (
                "job-boards.greenhouse.io",
                "boards.greenhouse.io",
                "jobs.lever.co",
                "jobs.ashbyhq.com",
                "jobs.smartrecruiters.com",
                "careers.smartrecruiters.com",
            )
            or (u.hostname or "").endswith(".myworkdayjobs.com")
        )
    )


class Broker:
    def __init__(self):
        self.lock = threading.Lock()
        self.entries = {}

    def issue(self, j, url, profile, letter):
        if (
            not valid_form(url)
            or j["applied"]
            or j["status"] != "待提交"
            or j["blocked"]
        ):
            raise ValueError()
        token = secrets.token_urlsafe(18)
        with self.lock:
            self.entries = {
                k: v
                for k, v in self.entries.items()
                if v[0] > time.monotonic() and v[1] != j["id"]
            }
            self.entries[token] = (
                time.monotonic() + 900,
                j["id"],
                j["rev"],
                url.split("#")[0],
                profile,
                letter,
            )
        return token

    def access(self, key, url, action):
        import engine as e

        with self.lock:
            until, ident, rev, target, profile, letter = self.entries[key]
            if until < time.monotonic() or target != url.split("#")[0]:
                raise ValueError()
            c = e.db()
            try:
                j = json.loads(
                    c.execute("select data from jobs where id=?", (ident,)).fetchone()[
                        0
                    ]
                )
                if (
                    j["rev"] != rev
                    or j["applied"]
                    or j["blocked"]
                    or j["status"] != "待提交"
                    or (j.get("deadline") and j["deadline"] < str(date.today()))
                ):
                    raise ValueError()
                if action == "load":
                    _, directory = e.documents(j, e.profile())
                    if directory.name != j["version"]:
                        raise ValueError()
                    files = {
                        k: base64.b64encode(
                            (directory / (k + ".docx")).read_bytes()
                        ).decode()
                        for k in (["resume", "letter"] if letter else ["resume"])
                    }
                    return dict(
                        job=f"#{ident} {j['company']} · {j['title']}",
                        stem=pack.stem(j),
                        profile=profile,
                        files=files,
                    )
                if action != "filled":
                    raise ValueError()
                j["filling"] = True
                e.update(c, j, "Edge 已填写部分字段，尚未确认提交")
                self.entries.pop(key)
                return {"ok": True}
            finally:
                c.close()


def start():
    broker = Broker()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                if (
                    self.path != "/v4"
                    or self.headers.get("Host") != f"127.0.0.1:{PORT}"
                    or not re.fullmatch(
                        r"chrome-extension://[a-p]{32}", self.headers.get("Origin", "")
                    )
                    or self.headers.get_content_type() != "application/json"
                ):
                    raise ValueError()
                n = int(self.headers["Content-Length"])
                if not 1 <= n <= 12000:
                    raise ValueError()
                data = json.loads(self.rfile.read(n))
                out = json.dumps(
                    broker.access(data["key"], data["url"], data["action"])
                ).encode()
            except Exception:
                self.send_error(403)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return broker
