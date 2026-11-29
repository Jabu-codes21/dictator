"""Checks for `dictator.cmd update` with throw-away git repos (no network): fast-forward, nothing new, a repo whose
history was started afresh (unrelated history: moves once, keeps the old commit on a local branch, keeps untracked
files), a copy with hand-made changes, and a copy with commits of its own. Temporary APPDATA, so the running app is
never stopped or started.

    python tests\\check_update.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="dictator-update-")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = dict(os.environ, APPDATA=os.path.join(TMP, "appdata"), GIT_TERMINAL_PROMPT="0")
os.makedirs(ENV["APPDATA"], exist_ok=True)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"))
    fails += 0 if ok else 1


def git(cwd, *args):
    r = subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "init.defaultBranch=main",
                        *args], cwd=cwd, capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()


def commit(repo, name, text, msg):
    with open(os.path.join(repo, name), "w", encoding="utf-8") as f:
        f.write(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


def new_repo(name):
    d = os.path.join(TMP, name)
    os.makedirs(d)
    git(d, "init", "-q")
    shutil.copy2(os.path.join(ROOT, "dictator.py"), d)
    return d


def update(clone):
    r = subprocess.run([sys.executable, os.path.join(clone, "dictator.py"), "update"], capture_output=True, text=True,
                       env=ENV, timeout=120)
    return r.returncode, r.stdout + r.stderr


remote = os.path.join(TMP, "remote.git")
git(TMP, "init", "-q", "--bare", remote)

old = new_repo("old")
old_head = commit(old, "a.txt", "old file\n", "old history")
git(old, "remote", "add", "origin", remote)
git(old, "push", "-q", "origin", "main")

friend = os.path.join(TMP, "friend")
git(TMP, "clone", "-q", remote, friend)
with open(os.path.join(friend, "notes.local"), "w") as f:
    f.write("untracked, must survive\n")

# nothing new
rc, out = update(friend)
check("nothing new: says it is the newest", rc == 0 and "already the newest" in out, out[-300:])

# fast-forward
old_head2 = commit(old, "a.txt", "old file v2\n", "old history 2")
git(old, "push", "-q", "origin", "main")
rc, out = update(friend)
check("fast-forward: moves to the new commit", rc == 0 and git(friend, "rev-parse", "HEAD") == old_head2, out[-300:])

# the repo starts a new history at the same address
new = new_repo("new")
new_head = commit(new, "b.txt", "new file\n", "fresh start")
git(new, "remote", "add", "origin", remote)
git(new, "push", "-q", "--force", "origin", "main")

with open(os.path.join(friend, "a.txt"), "w") as f:
    f.write("changed by hand\n")
rc, out = update(friend)
check("fresh history + hand-changed file: refused, nothing moved",
      rc == 1 and "changed by hand" in out and git(friend, "rev-parse", "HEAD") == old_head2, out[-300:])
git(friend, "checkout", "--", "a.txt")

rc, out = update(friend)
branches = git(friend, "branch", "--format=%(refname:short) %(objectname)").splitlines()
kept = [b for b in branches if b.startswith("before-")]
check("fresh history: moves to the new history", rc == 0 and git(friend, "rev-parse", "HEAD") == new_head, out[-300:])
check("fresh history: old commit kept on a before-* branch", len(kept) == 1 and kept[0].endswith(old_head2), branches)
check("fresh history: old-only files gone, new files there",
      not os.path.exists(os.path.join(friend, "a.txt")) and os.path.exists(os.path.join(friend, "b.txt")))
check("fresh history: untracked files kept", os.path.exists(os.path.join(friend, "notes.local")))
check("fresh history: says what it did", "new history" in out, out[-300:])

# after the move, normal updates fast-forward again
new_head2 = commit(new, "b.txt", "new file v2\n", "next release")
git(new, "push", "-q", "origin", "main")
rc, out = update(friend)
check("after the move: fast-forward works", rc == 0 and git(friend, "rev-parse", "HEAD") == new_head2, out[-300:])

# a copy with commits of its own is left alone
commit(friend, "mine.txt", "my change\n", "local work")
commit(new, "b.txt", "new file v3\n", "another release")
git(new, "push", "-q", "origin", "main")
mine = git(friend, "rev-parse", "HEAD")
rc, out = update(friend)
check("own commits: refused, nothing moved", rc == 1 and "commits of its own" in out
      and git(friend, "rev-parse", "HEAD") == mine, out[-300:])

shutil.rmtree(TMP, ignore_errors=True)
print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
