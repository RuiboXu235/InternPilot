# InternPilot

**A local internship tracker that shows why a job matches and when an application needs your attention.**

InternPilot brings job listings, application drafts and email updates into one dashboard for the 2027 US internship cycle. It uses Python, Streamlit and SQLite. The interface is in Chinese and the matching rules target English job descriptions.

[Quick start](#quick-start) · [Scoring example](#scoring-example) · [Tests](#tests) · [Privacy](#privacy)

![InternPilot dashboard showing two submitted applications, one assessment and one interview](https://raw.githubusercontent.com/RuiboXu235/InternPilot/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/dashboard.png)

*Fictional applications shown in the demo. The dashboard separates upcoming assessments and interviews from applications awaiting a response.*

## Scoring example

The sample candidate knows Python and SQL. A Data Analyst internship at Pine Metrics also asks for Tableau. InternPilot gives the listing **81 out of 100** under the default weights and flags Tableau as missing. Open the draft résumé to verify that Tableau stays out of the candidate’s skills.

| Factor | Maximum points |
| --- | ---: |
| Skills | 30 |
| Relevant experience | 25 |
| Field and degree | 15 |
| Graduation and internship dates | 15 |
| Industry fit | 10 |
| Location | 5 |

The score helps prioritize review. It cannot predict an offer. Check eligibility separately, especially citizenship, work authorization and sponsorship requirements.

## Quick start

Use Python 3.11 or 3.12 in a fresh checkout. The demo creates six fictional listings and requires no mailbox, API key or personal résumé.

~~~bash
git clone https://github.com/RuiboXu235/InternPilot.git
cd InternPilot
python -m venv .venv
~~~

Activate the environment with `.venv\\Scripts\\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS and Linux.

~~~bash
python restore_layout.py
python -m pip install -r requirements.txt
python demo.py
python -m streamlit run app.py --server.address 127.0.0.1
~~~

The first command restores missing folders in a flat download and skips existing files. Run the seed script only once. For later sessions, run just the Streamlit command.

Open the local URL printed in the terminal. The first sidebar view shows application progress. Select the second view to explore job matches and find Pine Metrics.

## How application tracking works

1. **Collect listings.** Normalize URLs and compare source IDs to merge repeated listings. Flag similar roles for review.
2. **Prepare documents.** Reorder relevant evidence from the profile and save versioned Word drafts. The applicant checks the final form and submits it.
3. **Reconcile email.** If two applications at one company could match the same message, leave it pending for review. A user can correct the timeline and export it to Excel.

## Tests

Run in a fresh checkout with the sample profile. Browser tests use Chromium and Playwright.

~~~bash
python -m unittest discover -s tests -v
~~~

Explore the original test cases for [duplicate listings and Excel exports](https://github.com/RuiboXu235/InternPilot/blob/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/test_engine.py), [ambiguous emails](https://github.com/RuiboXu235/InternPilot/blob/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/test_live.py) and [form safeguards](https://github.com/RuiboXu235/InternPilot/blob/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/test_assist.py).

## Privacy

For personal use, start in a separate checkout, restore the folders and skip the demo. Copy `profile.example.json` to `private/profile.json` and replace every sample field. Keep the database, exports, backups and credentials out of version control.

Scoring and drafting run locally. Job feeds, optional mailbox connections and employer sites use the network. Keep the app bound to localhost.

## Further reading

[Job sources (Chinese)](https://github.com/RuiboXu235/InternPilot/blob/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/SOURCES.md) · [Outlook and Edge setup (Chinese)](https://github.com/RuiboXu235/InternPilot/blob/00fdb44a028dc6ce13b67a5a2b1830f7601d2588/CONNECT.md)
