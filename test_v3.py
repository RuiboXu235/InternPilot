import unittest, tempfile, shutil, io, zipfile
from pathlib import Path
from unittest.mock import patch
import engine as e
from pilot import edge, assist, receipts, pack


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.p = e.profile()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.object(e, "HOME", Path(tmp.name))
        env.start()
        self.addCleanup(env.stop)
        self.c = e.db()
        self.addCleanup(self.c.close)
        with self.c:
            e.ingest(
                self.c,
                [
                    dict(
                        title="Summer 2027 Analyst",
                        company="Alex Co",
                        location="Baltimore, MD",
                        manual=True,
                        source="manual",
                        url="https://example.com/job",
                        description="Python",
                    )
                ],
                self.p,
                e.config(self.c),
                {"新增": 0},
            )

    def test_docs(self):
        j = e.rows(self.c)[0]
        o, a = e.documents(
            dict(j, score=20, description="Equity research valuation"), self.p
        )
        x, b = e.documents(
            dict(j, score=20, description="Machine learning PyTorch"), self.p
        )
        self.assertNotEqual(a, b)
        self.assertNotIn("PyTorch", x["resume"])
        self.assertNotIn("DCF", o["resume"])
        self.assertNotIn("PyTorch", x["letter"])
        self.assertIn("Volunteer Research Assistant", o["resume"])
        self.assertEqual(
            len(zipfile.ZipFile(io.BytesIO(pack.bundle(j, a))).namelist()), 2
        )

    def test_mail(self):
        folder = e.HOME / "receipts"
        folder.mkdir()
        (folder / "test.eml").write_bytes(
            b"Subject: Alex Co - application received\r\n\r\nPlease take the online assessments."
        )
        self.assertEqual(receipts.scan(self.c, e.HOME)["新增回执"], 1)
        self.assertEqual(receipts.scan(self.c, e.HOME)["新增回执"], 0)
        self.assertFalse(e.rows(self.c)[0]["applied"])
        k, item = receipts.pending(self.c)[0]
        self.assertEqual(item["ids"], [1])
        self.assertEqual(item["status"], "测评")
        receipts.apply(self.c, k, 1, "测评", "")
        self.assertEqual(e.rows(self.c)[0]["status"], "测评")
        with self.assertRaises(ValueError):
            receipts.apply(self.c, k, 1, "拒绝", "")
        with self.c:
            receipts.add(self.c, "Application submitted")
        with self.assertRaises(ValueError):
            receipts.apply(self.c, receipts.pending(self.c)[0][0], 1, "已投递", "")
        self.assertEqual(len(receipts.pending(self.c)), 1)

    def test_browser(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            page = browser.new_page(offline=True)
            url = "https://job-boards.greenhouse.io/example/jobs/102"
            html = """<form><input id=first_name autocomplete=given-name><label>Email<input type=email></label>
   <label>Resume<input type=file></label><label>Cover Letter<input type=file></label>
   <label>Visa sponsorship?<input name=visa></label><button>Apply</button></form>
   <script>window.sent=0;document.onsubmit=e=>{window.sent++;e.preventDefault()}</script>"""
            page.route("**/*", lambda r: r.fulfill(content_type="text/html", body=html))
            page.goto(url)
            p = dict(
                first_name="Test",
                email="test@example.org",
                stem="Sample",
                resume=b"x",
                letter=b"y",
            )
            choices, skip = edge.plan(page, url, p)
            self.assertEqual(len(choices), 4)
            with self.assertRaises(assist._Pause):
                edge.apply(page, url, p, choices)
            edge.apply(page, url, p, choices, skip)
            self.assertEqual(page.locator("#first_name").input_value(), "Test")
            self.assertEqual(page.locator("[name=visa]").input_value(), "")
            self.assertEqual(page.evaluate("sent"), 0)
            self.assertEqual(
                page.locator("[type=file]").last.evaluate("e=>e.files[0].name"),
                "Sample_letter.docx",
            )
            page.evaluate('document.body.append("CAPTCHA")')
            with self.assertRaises(assist._Pause):
                edge.plan(page, url, p)
            browser.close()
