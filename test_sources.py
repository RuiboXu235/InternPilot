"""Offline fixtures for all source types. No mailbox or outbound requests required."""

import os
import unittest
from email.message import EmailMessage
from unittest.mock import patch
from urllib.error import HTTPError

from pilot import sources


def mail(body, subtype="html"):
    message = EmailMessage()
    message.set_content(body, subtype=subtype)
    return message


class BoardTests(unittest.TestCase):
    def fetch(self, kind, response):
        board = {"kind": kind, "slug": "test-1", "company": "Example"}
        with patch.object(sources, "_get_json", return_value=response) as get:
            jobs = sources.fetch_board(board)
        self.assertEqual(get.call_count, 1)
        self.assertIn("test-1", get.call_args.args[0])
        for job in jobs:
            self.assertEqual(set(job), {"company", "title", "location", "description",
                                        "url", "source", "posted"})
            self.assertTrue(all(type(v) is str for v in job.values()))
        return jobs

    def test_greenhouse_html_and_first_published(self):
        row = {"absolute_url": "https://careers.example.org/apply?gh_jid=122",
               "location": {"name": "NY, US"}, "title": "Data Science Intern",
               "content": "&lt;p&gt;Stats &amp;amp; Python&lt;/p&gt;<script>evil()</script>",
               "first_published": "2026-10-15T17:12:00-07:00", "updated_at": "2026-11-12"}
        jobs = self.fetch("greenhouse", {"jobs": [row]})
        self.assertEqual(jobs[0]["posted"], "2026-10-15")
        self.assertEqual(jobs[0]["url"], row["absolute_url"])
        self.assertEqual(jobs[0]["description"], "Stats & Python")

    def test_lever_finds_requirements_in_lists(self):
        row = {"hostedUrl": "https://jobs.lever.co/test-1/abc",
               "categories": {"allLocations": ["Remote", "Boston, MA"]},
               "country": "US", "text": "Data Analyst Intern", "createdAt": 1794006857184,
               "lists": [{"text": "Requirements", "content": "<li>SQL</li><li>Python</li>"}],
               "additionalPlain": "No visa sponsorship."}
        job = self.fetch("lever", [row])[0]
        self.assertEqual(job["posted"], "2026-11-06")
        self.assertIn("Boston, MA", job["location"])
        self.assertIn("SQL\nPython", job["description"])
        self.assertIn("No visa sponsorship.", job["description"])

    def test_ashby_skips_unlisted(self):
        row = {"jobUrl": "https://jobs.ashbyhq.com/test-1/abc",
               "location": "Chicago", "secondaryLocations": [{"location": "Remote"}],
               "address": {"postalAddress": {"addressCountry": "United States"}},
               "title": "Data Processing Intern", "descriptionPlain": "Summer 2027"}
        jobs = self.fetch("ashby", {"jobs": [row, {**row, "isListed": False}]})
        self.assertEqual(len(jobs), 1)
        self.assertIn("Remote", jobs[0]["location"])
        self.assertIn("United States", jobs[0]["location"])
        self.assertEqual(jobs[0]["posted"], "")
        self.assertEqual(self.fetch("ashby", {"jobs": []}), [])

    def test_unsafe_urls_and_invalid_response_rejected(self):
        for url in ("https://localhost/job", "data:image", "javascript:alert(1)",
                    "https://127.0.0.1", "https://user:pw@careers.example.org"):
            with self.subTest(url=url), self.assertRaises(sources.SourceError):
                self.fetch("lever", [{"hostedUrl": url, "text": "BI Intern"}])
        with self.assertRaises(sources.SourceError):
            self.fetch("greenhouse", {"error": "offline"})

    @patch("pilot.sources._get_json")
    def test_can_only_request_known_api(self, get):
        for config in ({"slug": "http://host", "kind": "ashby"},
                       {"slug": "../jobs", "kind": "greenhouse"},
                       {"slug": "test", "kind": "linkedin"}):
            with self.assertRaises(sources.SourceError):
                sources.fetch_board(config)
        get.assert_not_called()

    @patch("pilot.sources.build_opener")
    def test_restriction_stops_and_does_not_retry(self, opener):
        call = opener.return_value.open
        call.side_effect = HTTPError("https://api.example.org", 429, "", None, None)
        with self.assertRaisesRegex(sources.SourceError, "429"):
            sources.fetch_board(sources.DEFAULT_SOURCES[0])
        call.assert_called_once()


class AlertTests(unittest.TestCase):
    def test_multiple_html_anchors_and_tracking(self):
        data = mail("""
        <a href="https://www.linkedin.com/comm/jobs/view/123?trk=secret">Data Science Intern</a>
        <p>Example Co · San Jose, CA</p>
        <a href="https://www.linkedin.com/jobs/view/data-science-123">View job</a>
        <a href="https://college.joinhandshake.com/jobs/222?utm_source=mail">
          <div>Data Processing Intern</div><div>Test Inc</div><div>Chicago, IL</div>
        </a>
        <div>Research Analyst Intern</div><p>Test Company</p><p>Remote</p>
        <a href="https://www.indeed.com/rc/clk?jk=ab123&amp;token=secret">Apply now</a>""")
        with patch("pilot.sources.build_opener") as net:
            jobs = sources.parse_alert(data.as_bytes())
            net.assert_not_called()
        self.assertEqual([j["source"] for j in jobs], ["LinkedIn", "Handshake", "Indeed"])
        self.assertEqual(jobs[0]["company"], "Example Co")
        self.assertEqual(jobs[0]["location"], "San Jose, CA")
        self.assertEqual(jobs[1]["company"], "Test Inc")
        self.assertEqual(jobs[1]["url"], "https://app.joinhandshake.com/stu/jobs/222")
        self.assertEqual(jobs[2]["url"], "https://www.indeed.com/viewjob?jk=ab123")
        self.assertEqual(jobs[2]["title"], "Research Analyst Intern")
        self.assertNotIn("secret", str(jobs))
        self.assertTrue(all(not j["posted"] for j in jobs))

    def test_plain_text_and_attachments(self):
        msg = mail("""Business Intelligence Intern at Sample Inc
Austin, TX
https://www.indeed.com/jobs?vjk=ghi123
Data Analytics Intern
Firm
Los Angeles, CA
https://app.joinhandshake.com/stu/jobs/4567""", "plain")
        msg.add_attachment('<a href="https://www.linkedin.com/jobs/view/444">Hidden Intern</a>',
                           subtype="html", filename="attached.html")
        msg.add_attachment(mail('<a href="https://www.linkedin.com/jobs/view/555">X Intern</a>'))
        jobs = sources.parse_alert(msg.as_bytes())
        self.assertEqual(len(jobs), 2)
        self.assertEqual(jobs[0]["title"], "Business Intelligence Intern")
        self.assertEqual(jobs[0]["company"], "Sample Inc")
        self.assertEqual(jobs[1]["company"], "Firm")

    def test_multipart_keeps_richer_record(self):
        message = mail("Data Intern\nhttps://www.linkedin.com/jobs/view/1", "plain")
        message.add_alternative('<a href="https://www.linkedin.com/jobs/view/1">Data Intern</a>'
                                '<p>Example Co</p><p>Boston, MA</p>', subtype="html")
        jobs = sources.parse_alert(message.as_bytes())
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["company"], "Example Co")

    def test_untrusted_hosts_redirects_and_search_links_ignored(self):
        for url in ("https://linkedin.com.example.org/jobs/view/1",
                    "https://eviljoinhandshake.com/stu/jobs/1", "http://www.indeed.com/?jk=ab",
                    "https://user@www.indeed.com/viewjob?jk=4", "https://www.linkedin.com/jobs/search/",
                    "https://redirect.invalid/?url=https://www.linkedin.com/jobs/view/1"):
            data = mail(f'<a href="{url}">BI Intern</a>')
            with self.subTest(url=url):
                self.assertEqual(sources.parse_alert(data.as_bytes()), [])
        with self.assertRaises(sources.SourceError):
            sources.parse_alert(b" " * (sources._MAIL_BYTES + 1))


class MailboxTests(unittest.TestCase):
    ENV = {"INTERNPILOT_IMAP_HOST": "imap.gmail.com", "INTERNPILOT_IMAP_USER": "user@example.org",
           "INTERNPILOT_IMAP_PASSWORD": "test-only"}

    @patch("pilot.sources.imaplib.IMAP4_SSL")
    def test_off_by_default_and_rejects_wrong_host_and_inbox(self, client):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(sources.fetch_mail(), [])
        for cfg in ({"INTERNPILOT_IMAP_HOST": "127.0.0.1"}, {"INTERNPILOT_IMAP_FOLDER": "INBOX"},
                    {"INTERNPILOT_IMAP_FOLDER": "test\r\n"}):
            with patch.dict(os.environ, {**self.ENV, **cfg}, clear=True):
                with self.assertRaises(sources.SourceError):
                    sources.fetch_mail()
        client.assert_not_called()

    @patch("pilot.sources.imaplib.IMAP4_SSL")
    def test_read_only_folder_without_marking_mail_read(self, client):
        box = client.return_value.__enter__.return_value
        box.select.return_value = ("OK", [b"1"])
        msg = mail('<a href="https://www.linkedin.com/jobs/view/998">Data Science Intern</a>')
        box.uid.side_effect = [("OK", [b"444"]), ("OK", [(b"meta", msg.as_bytes())])]
        with patch.dict(os.environ, self.ENV, clear=True):
            jobs = sources.fetch_mail()
        self.assertEqual(jobs[0]["title"], "Data Science Intern")
        box.select.assert_called_once_with("InternPilot", readonly=True)
        self.assertEqual(box.uid.call_args_list[0].args[0], "SEARCH")
        self.assertIn("BODY.PEEK[]", box.uid.call_args_list[1].args[2])


if __name__ == "__main__":
    unittest.main()
