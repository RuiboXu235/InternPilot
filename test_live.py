from pathlib import Path
import shutil, unittest, tempfile, base64
from unittest.mock import patch, Mock
from datetime import date
import engine as e
from pilot import live, receipts as r, bridge, graph

URL = "https://job-boards.greenhouse.io/example/jobs/333"


class LiveTest(unittest.TestCase):
    def setUp(self):
        self.p = e.profile()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.object(e, "HOME", Path(tmp.name))
        env.start()
        self.addCleanup(env.stop)
        self.c = e.db()
        self.addCleanup(self.c.close)
        self.cfg = dict(e.config(self.c), auto_stage=True, alerts=True)
        self.report = dict(新增=0, 自动更新=0, 新增回执=0, 职位链接=0)
        self.item = dict(
            title="Data Science Intern Summer 2027",
            company="Example Corp",
            location="Baltimore, MD",
            manual=True,
            source="manual",
            url=URL,
            description="Python SQL",
        )
        with self.c:
            e.ingest(self.c, [self.item], self.p, self.cfg, self.report)

    def job(self):
        return e.rows(self.c)[0]

    def mail(self, subject):
        live.process(
            self.c,
            dict(subject=subject, day=str(date.today()), sender="hr@example.org"),
            self.cfg,
            self.report,
            self.p,
        )

    def test_pipeline(self):
        for event, stage in [
            ("Application received", "已投递"),
            ("Online assessment invitation", "测评"),
            ("Assessment completed", "测评完成"),
            ("Interview invitation", "面试中"),
            ("Application submitted", "面试中"),
            ("We will not be moving forward", "拒绝"),
            ("Interview confirmation", "拒绝"),
        ]:
            for _ in range(2):
                self.mail("Example Corp Data Science Intern Summer 2027 " + event)
            self.assertEqual(self.job()["status"], stage)
        self.assertEqual(self.report["自动更新"], 5)
        self.assertEqual(len(r.pending(self.c)), 2)

    def test_ambiguous(self):
        with self.c:
            e.ingest(
                self.c, [dict(self.item, url=URL + "4")], self.p, self.cfg, self.report
            )
        self.mail("Example Corp Data Science Intern Summer 2027 Application submitted")
        self.mail("Example Corp Interview invitation")
        self.assertEqual(len(r.pending(self.c)), 2)
        self.assertFalse(self.job()["applied"])

    def test_graph_paging(self):
        get = Mock()
        get.return_value.status_code = 200
        get.return_value.json.return_value = {
            "value": [],
            "@odata.nextLink": "https://example.com/unexpected",
        }
        with self.assertRaises(ValueError):
            list(graph.pages("TEST", "today", get))
        self.assertEqual(get.call_count, 1)

    def test_graph_to_database(self):
        with self.c:
            live.config(self.c, graph_user="demo", auto_stage=True)
        with patch.object(
            graph,
            "fetch",
            return_value=[
                dict(
                    subject="Example Corp Data Science Intern Summer 2027 Application received",
                    day=str(date.today()),
                    sender="hr@example.org",
                )
            ],
        ):
            self.assertEqual(live.poll(self.c, True)["自动更新"], 1)
            self.assertIsNone(live.poll(self.c))
        self.assertEqual(self.job()["status"], "已投递")

    def test_alerts(self):
        for link in [
            "https://www.linkedin.com/jobs/view/123",
            "https://jhu.joinhandshake.com/stu/postings/123",
            "https://www.indeed.com/viewjob?jk=abc",
        ]:
            msg = dict(
                subject="job alert",
                body=f'<a href="{link}">Data Analyst Intern Summer 2027</a><p>Firm</p><p>Seattle, WA</p>',
                html=True,
            )
            for _ in range(2):
                live.process(self.c, msg, self.cfg, self.report, self.p)
        self.assertEqual(len(e.rows(self.c)), 4)

    def test_broker(self):
        b = bridge.Broker()
        j = self.job()
        with self.assertRaises(ValueError):
            b.issue(j, URL, {}, True)
        j["status"] = "待提交"
        e.update(self.c, j, "ok")
        code = b.issue(j, URL, {}, True)
        with self.assertRaises(ValueError):
            b.access(code, URL + "2", "load")
        self.assertEqual(len(b.access(code, URL, "load")["files"]), 2)
        b.access(code, URL, "filled")
        self.assertFalse(self.job()["applied"])
        self.assertTrue(self.job()["filling"])
        with self.assertRaises(KeyError):
            b.access(code, URL, "load")

    def test_extension(self):
        from playwright.sync_api import sync_playwright, Error

        js = (Path(__file__).resolve().parents[1] / "edge/popup.js").read_text()
        fun = js[js.index("function onPage") : js.index("async function run")]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(offline=True)
            page.route(
                "**/*",
                lambda r: r.fulfill(
                    content_type="text/html",
                    body="""<form><label>First name<input></label><label>Email<input value='keep'></label><label>Resume<input type=file></label><label>Visa sponsorship<input></label><button>Submit</button></form><script>window.sent=0;document.onsubmit=e=>{e.preventDefault();sent++}</script>""",
                ),
            )
            page.goto(URL)

            def run(write=None):
                return page.evaluate(
                    "([url,write])=>(" + fun + ")(url,write)", [URL, write]
                )

            plan = run()
            self.assertEqual([v["k"] for v in plan["fields"]], ["first_name", "resume"])
            for field in plan["fields"]:
                self.assertTrue(
                    run(
                        dict(
                            field=field,
                            value="example",
                            file="aGk=",
                            skip=plan["skip"],
                            warning=True,
                        )
                    )
                )
            self.assertEqual(
                page.evaluate(
                    '[sent,...Array.from(document.querySelectorAll("input"),e=>e.files?e.files.length:e.value)]'
                ),
                [0, "example", "keep", 1, ""],
            )
            page.evaluate('document.body.append("CAPTCHA")')
            with self.assertRaises(Error):
                run()
            browser.close()

    def test_no_url(self):
        self.mail("Alton online assessment invitation")
        key, ev = r.pending(self.c)[0]
        live.register_external(self.c, key, "Alton", "Associate Intern", "测评", "")
        self.assertEqual(e.rows(self.c)[1]["status"], "测评")
        self.assertEqual(r.pending(self.c), [])
        e.export(self.c)
        self.assertTrue((e.HOME / "applications.xlsx").is_file())

    def test_off_by_default(self):
        self.cfg["auto_stage"] = False
        self.mail("Example Corp Data Science Intern Summer 2027 Application submitted")
        self.assertFalse(self.job()["applied"])
        self.assertEqual(len(r.pending(self.c)), 1)

    def test_combined_oa(self):
        self.mail(
            "We confirm receipt of your application and ask you to complete a brief series of online assessments."
        )
        self.assertEqual(r.pending(self.c)[0][1]["status"], "测评")
