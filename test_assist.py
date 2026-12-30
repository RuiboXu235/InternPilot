"""In-memory browser tests. No network requests to any ATS or employer."""
import io
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from pilot import assist

LEVER = "https://jobs.lever.co/sample/123e4567-e89b-12d3-a456-426614174000"
ASHBY = LEVER.replace("jobs.lever.co", "jobs.ashbyhq.com")
FORM = "https://job-boards.greenhouse.io/sample/jobs/123456"
PROFILE = {"email": "alex@example.invalid", "name": "Alex Test", "phone": "555-0105"}


def sample_docx():
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in ("[Content_Types].xml", "word/document.xml"):
            archive.writestr(name, "<stub/>")
    return data.getvalue()


class ApprovalBoundary(unittest.TestCase):
    def test_forms_only(self):
        self.assertEqual(assist.form_url(LEVER), LEVER + "/apply")
        self.assertEqual(assist.form_url(ASHBY + "/"), ASHBY + "/application")
        for url in (FORM, FORM.replace("job-boards.", "boards."), FORM + "?gh_src=alpha",
                    LEVER + "/apply", ASHBY + "/application/"):
            self.assertTrue(assist.allowed_url(url), url)

    def test_refuses_unapproved_targets(self):
        for url in (LEVER, ASHBY, "https://www.linkedin.com/jobs/view/124",
                    "https://www.indeed.com/viewjob?jk=1234", "https://app.joinhandshake.com/jobs/132",
                    "http://boards.greenhouse.io/foo/jobs/1", "https://boards.greenhouse.io.evil.test/c/jobs/1",
                    "https://boards.greenhouse.io@evil.test/c/jobs/1", FORM + "#redirect",
                    FORM + "/../../foo", FORM + "?next=evil.test", FORM + "%00", FORM + "\n",
                    "", "https://[invalid", None):
            with self.subTest(url=url):
                self.assertFalse(assist.allowed_url(url))
                notices = []
                assist.run(url, {}, Path("missing.docx"), notices.append)
                self.assertEqual(len(notices), 1)
                self.assertIn("已暂停", notices[0])

    def test_docx_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "resume.docx"
            path.write_bytes(b"bad")
            notices = []
            assist.run(FORM, {}, path, notices.append)
            self.assertIn("格式异常", notices[0])
            data = sample_docx()
            path.write_bytes(data)
            self.assertEqual(assist._read_resume(path), data)


class BrowserBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright, Error
        except ImportError:
            raise unittest.SkipTest("Playwright not installed")
        cls.pw = sync_playwright().start()
        cls.addClassCleanup(cls.pw.stop)
        try:
            cls.browser = cls.pw.chromium.launch(executable_path=shutil.which("chromium"), headless=True)
        except Error:
            raise unittest.SkipTest("Chromium not installed")
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(offline=True)
        self.addCleanup(self.page.close)
        self.history = []
        self.html = ""

        def serve(route):
            self.history.append((route.request.method, route.request.url))
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=self.html)

        self.page.route("**/*", serve)

    def mount(self, extra="", script="", attrs="", visit=True):
        self.html = f"""<!doctype html>
            <form method='post' {attrs}>
              <input type='hidden' name='csrf_token' value='do-not-touch'>
              <label>Full name <input name='name'></label>
              <label>Email *<input name='email' type='email'></label>
              <label>Phone number <input name='phone' type='tel'></label>
              <label>Resume/CV <input type='file' name='resume' accept='.pdf,.docx'></label>
              {extra}
              <button type='submit'>Apply</button>
            </form>
            <script>
              window.events = [];
              for (const kind of ['click','submit','keydown']) {{
                document.addEventListener(kind, e => {{window.events.push(kind);e.preventDefault()}});
              }}
              {script}
            </script>"""
        if visit:
            self.page.goto(FORM)

    def test_only_approved_fields_no_submit(self):
        self.mount(visit=False)
        assist._assist_page(self.page, FORM, PROFILE, sample_docx())
        self.assertEqual(self.page.evaluate("window.events"), [])
        self.assertEqual(self.history, [("GET", FORM)])
        for key, value in PROFILE.items():
            self.assertEqual(self.page.locator(f"[name={key}]").input_value(), value)
        self.assertEqual(self.page.locator("[name=csrf_token]").input_value(), "do-not-touch")
        self.assertEqual(self.page.locator("[name=resume]").evaluate("e => e.files[0].name"), "Resume.docx")

    def test_block_entire_form_before_any_change(self):
        cases = [
            ("<p>Will you require visa sponsorship</p>", "签证"),
            ("<p>Applicants must be legally authorized to work in the US</p>", "工作许可"),
            ("<p>Citizenship requirement</p>", "签证"),
            ("<div class='g-recaptcha'></div>", "验证码"),
            ("<iframe></iframe>", "嵌入"),
            ("<input name='salary'>", "未识别"),
            ("<input type=checkbox name='terms'>", "未识别"),
            ("<input type='password' name='name'>", "类型"),
            ("<input name='first_name'>", "请先确认"),
            ("<input name='phone'>", "重复"),
            ("<textarea></textarea>", "未识别"),
            ("<input aria-label='Email' name='phone'>", "未识别"),
            ("<p>Are you at least 18?</p>", "问题"),
            ("<input name='location' hidden>", "未识别"),
        ]
        for html, expected in cases:
            with self.subTest(html=html):
                self.mount(extra=html)
                with self.assertRaisesRegex(assist._Pause, expected):
                    assist._fill(self.page, FORM, PROFILE, sample_docx())
                self.assertEqual(self.page.locator("[name=name]").first.input_value(), "")
                self.assertEqual(self.page.locator("[name=resume]").input_value(), "")

    def test_education_letter(self):
        self.mount(extra="""<input name="school"><textarea name="work_history"></textarea><input type="file" name="cover_letter">""")
        assist._fill(self.page,FORM,dict(PROFILE,school="Example",experience="Test",letter=sample_docx()),sample_docx())
        self.assertEqual(self.page.locator("textarea").input_value(),"Test")
        self.assertEqual(self.page.evaluate("window.events"),[])

    def test_wrong_action(self):
        self.mount(attrs="action='https://example.invalid/collect'")
        with self.assertRaisesRegex(assist._Pause, "目标"):
            assist._fill(self.page, FORM, PROFILE, sample_docx())
        self.assertEqual(self.page.locator("[name=name]").input_value(), "")

    def test_redirect_never_fills(self):
        self.mount()
        response = SimpleNamespace(request=SimpleNamespace(redirected_from=object()))
        fake_page = SimpleNamespace(goto=lambda *a, **kw: response, url=FORM)
        with self.assertRaisesRegex(assist._Pause, "重定向"):
            assist._assist_page(fake_page, FORM, PROFILE, sample_docx())
        self.page.evaluate("history.replaceState({}, '', '/different-job')")
        with self.assertRaisesRegex(assist._Pause, "网址"):
            assist._fill(self.page, FORM, PROFILE, sample_docx())
        self.assertEqual(self.page.locator("[name=email]").input_value(), "")

    def test_dynamic_sensitive_question_stops_before_next_field(self):
        self.mount(script="""document.querySelector('[name=name]').addEventListener('input',
            () => document.body.append('Work authorization required'));""")
        with self.assertRaisesRegex(assist._Pause, "工作许可"):
            assist._fill(self.page, FORM, PROFILE, sample_docx())
        self.assertEqual(self.page.locator("[name=name]").input_value(), PROFILE["name"])
        self.assertEqual(self.page.locator("[name=email]").input_value(), "")
        self.assertEqual(self.page.locator("[name=resume]").input_value(), "")

    def test_never_overwrite(self):
        self.mount(script="document.querySelector('[name=email]').value='other@example.invalid'")
        with self.assertRaisesRegex(assist._Pause, "已有"):
            assist._fill(self.page, FORM, PROFILE, sample_docx())
        self.assertEqual(self.page.locator("[name=name]").input_value(), "")


if __name__ == "__main__":
    unittest.main()
