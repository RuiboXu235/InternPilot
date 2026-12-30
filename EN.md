# Run InternPilot locally

Use a clean checkout with Python 3.11 or 3.12. The interface is in Chinese. Matching rules target English descriptions for US internships in summer 2027.

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
python -m streamlit run app.py --server.address 127.0.0.1
~~~

On Windows replace the activation command with `.venv\Scripts\Activate.ps1` in PowerShell. Open the local URL. The dashboard (进度看板) shows upcoming assessments and interviews. Select 岗位发现 to inspect six weighted factors and compare job requirements against the sample profile. Look for Tableau in the job description and verify it stays out of the résumé.

For personal use, start from a separate fresh copy, skip the seed step and edit a copy of profile.example.json at private/profile.json. Replace all fields before using any drafts. Keep private data and exports off GitHub. No external language model is required. Job feeds and optional mailbox connections use network services. Review all suggestions before acting.
