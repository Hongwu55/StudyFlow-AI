"""Entry point of the public test website on Streamlit Community Cloud (see docs/DEPLOYMENT.md).

Streamlit Community Cloud runs this file instead of app.py. It switches on public mode (a private, temporary
database for each visitor, demo data, no LLM key field) and uses deploy/.streamlit/config.toml, which lets the
hosting service reach the server. The local prototype (streamlit run app.py) keeps its localhost-only setting.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault('STUDYFLOW_PUBLIC_DEMO', '1')

import app  # noqa: E402

app.main()
