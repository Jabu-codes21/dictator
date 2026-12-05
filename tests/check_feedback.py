"""Send feedback: the link opens a new GitHub issue with only the Dictator version and Windows build filled in, and the
tray menu, the Settings page and the window server all offer it. No network; temporary APPDATA.

    python tests\check_feedback.py
"""
import getpass
import os
import sys
import tempfile
import urllib.parse

os.environ["APPDATA"] = tempfile.mkdtemp(prefix="dictator-fb-")  # BEFORE importing dictator
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import dictator as D  # noqa: E402

fails = 0


def check(name: str, ok: bool, extra: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}{('  ' + extra) if extra else ''}")


url = D.feedback_url()
q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
body = q.get("body", [""])[0]
check("opens a new issue on the public repo", url.startswith("https://github.com/Jabu-codes21/dictator/issues/new?"), url[:70])
check("carries the Dictator version and Windows build", f"Dictator {D.VERSION}" in body and "Windows" in body, body)
user = getpass.getuser()
check("nothing personal: no user name, no paths", user.lower() not in url.lower() and "%5C" not in url and "\\" not in body)
src = {f: open(os.path.join(ROOT, *f.split("/")), encoding="utf-8").read() for f in ("tray.py", "window.py", "ui/app.js")}
check("tray menu has Send feedback", '"Send feedback"' in src["tray.py"] and "D.open_feedback" in src["tray.py"])
check("window server has /api/feedback", '"/api/feedback"' in src["window.py"])
check("Settings page has the button", 'id="feedback"' in src["ui/app.js"] and '"/api/feedback"' in src["ui/app.js"])

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
