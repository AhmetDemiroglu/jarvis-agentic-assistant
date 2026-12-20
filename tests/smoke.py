#!/usr/bin/python3
"""Uctan uca duman testi (gercek LLM cagrisi yapar, haiku). iMessage yerine simule edilmis olay kullanir.

1) Simule iMessage -> dispatcher yonlendirir -> cevap doner.
2) Gecici repoda alt oturum: taslak -> onay istegi -> "onay KOD" -> baslar -> dalda commit -> rapor ve bildirim.
Gercek ~/.jarvis'e dokunmaz: JARVIS_HOME gecici klasordur, bildirimler dosyaya duser.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
JARVIS = os.path.join(REPO, "bin", "jarvis")
HOOK = os.path.join(REPO, "hooks", "guard_hook.py")
home = tempfile.mkdtemp(prefix="jarvis-smoke-")
proj = os.path.realpath(tempfile.mkdtemp(prefix="jarvis-smoke-proje-"))
inbox = os.path.join(home, "inbox.jsonl")
pfile = os.path.join(home, "projects.json")
env = dict(os.environ, JARVIS_HOME=home, JARVIS_NOTIFY="file", JARVIS_INBOX_FILE=inbox, JARVIS_PROJECTS_FILE=pfile)
env.pop("JARVIS_ROLE", None)
fails = []


def step(name, ok, detail=""):
    print("%s  %s%s" % ("GECTI " if ok else "KALDI ", name, ("  | " + detail) if detail else ""))
    if not ok:
        fails.append(name)


def sh(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, env=kw.pop("env", env), **kw)


def hook(cmd):
    ev = {"session_id": "smoke", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": proj}
    r = sh(["/usr/bin/python3", HOOK], input=json.dumps(ev), env=dict(env, JARVIS_ROLE="dispatcher"))
    return json.loads(r.stdout)["hookSpecificOutput"]


for d in ("security", "profiles", "state/approvals", "state/sessions", "logs", "reports"):
    os.makedirs(os.path.join(home, d))
json.dump({"chat_ids": ["any;-;+900000000000"]}, open(os.path.join(home, "security", "self.json"), "w"))
json.dump({"bash_allow": []}, open(os.path.join(home, "profiles", "default.json"), "w"))
json.dump({"projects": [{"name": "duman projesi", "short": "duman", "aliases": ["duman"], "path": proj, "stack": "metin"}]}, open(pfile, "w"))
sh(["git", "init", "-q", "-b", "main", proj])
open(os.path.join(proj, "README.md"), "w").write("# Duman projesi\n")
sh(["git", "-C", proj, "add", "-A"])
sh(["git", "-C", proj, "commit", "-q", "-m", "ilk"])

# 1) simule mesaj -> yonlendirme -> cevap
r = sh([JARVIS, "ask", "--sim", "durum"], timeout=300)
audit = [json.loads(l) for l in open(os.path.join(home, "logs", "audit.jsonl"))] if os.path.exists(os.path.join(home, "logs", "audit.jsonl")) else []
routed = any(a["tool"] == "Bash" and a["decision"] == "allow" and "jarvis" in a["summary"] for a in audit)
step("simule mesaj dispatcher'a ulasti, jarvis komutuna yonlendi", routed, "; ".join(a["summary"][:40] for a in audit)[:160])
step("dispatcher cevap dondu", r.returncode == 0 and len(r.stdout.strip()) > 3, r.stdout.strip().replace("\n", " ")[:140])

# 2) alt oturum
r = sh([JARVIS, "session", "prepare", "--project", "duman", "--model", "haiku", "--task",
        "README.md dosyasinin sonuna tam olarak su satiri ekle: Duman testi tamam."])
sid = r.stdout.split()[1] if r.returncode == 0 else ""
step("taslak hazirlandi", bool(sid), r.stdout.split("\n")[0])
cmd = "jarvis session start %s" % sid
h = hook(cmd)
recs = [json.load(open(os.path.join(home, "state", "approvals", n))) for n in os.listdir(os.path.join(home, "state", "approvals"))]
step("baslatma onaysiz reddedildi ve onay istegi acildi", h["permissionDecision"] == "deny" and len(recs) == 1)
outbox = open(os.path.join(home, "state", "outbox.jsonl")).read()
step("onay istegi tam gorev metniyle bildirildi", "Duman testi tamam" in outbox and recs[0]["code"] in outbox)
open(inbox, "a").write(json.dumps({"ts": time.time() - 3600, "text": "onay %s" % recs[0]["code"]}) + "\n")
step("eski tarihli onay gecmedi", hook(cmd)["permissionDecision"] == "deny")
open(inbox, "a").write(json.dumps({"ts": time.time(), "text": "onay %s" % recs[0]["code"]}) + "\n")
step("kullanicinin onayi baslatmayi acti", hook(cmd)["permissionDecision"] == "allow")
r = sh([JARVIS, "session", "start", sid], env=dict(env, JARVIS_ROLE="dispatcher"))
step("alt oturum basladi", r.returncode == 0, r.stdout.strip()[:120])
rec = {}
for _ in range(120):
    time.sleep(3)
    rec = json.load(open(os.path.join(home, "state", "sessions", sid + ".json")))
    if rec.get("status") != "running":
        break
step("alt oturum bitti", rec.get("status") == "done", "durum=%s" % rec.get("status"))
branch = rec.get("branch", "")
show = sh(["git", "-C", proj, "show", "%s:README.md" % branch]).stdout
step("degisiklik jarvis/ dalinda commit edildi", "Duman testi tamam." in show, branch)
main_readme = sh(["git", "-C", proj, "show", "main:README.md"]).stdout
head = sh(["git", "-C", proj, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
step("main'e dokunulmadi, calisma kopyasi main'e dondu", "Duman testi" not in main_readme and head == "main", "HEAD=%s" % head)
rpath = rec.get("report") or ""
rtext = open(rpath).read() if rpath and os.path.exists(rpath) else ""
step("rapor yazildi (dosyalar, diff, dal)", "README.md" in rtext and branch in rtext and "Diff ozeti" in rtext)
outbox = open(os.path.join(home, "state", "outbox.jsonl")).read()
step("bitis raporu kullaniciya bildirildi", "Alt oturum %s bitti" % sid in outbox)
usage_rows = [json.loads(l) for l in open(os.path.join(home, "logs", "usage.jsonl"))]
step("LLM cagrilari usage.jsonl'e yazildi", {"dispatcher", "worker"} <= {u["kind"] for u in usage_rows}, str([(u["kind"], u["cost_usd"]) for u in usage_rows]))
waudit = [json.loads(l) for l in open(os.path.join(home, "logs", "audit.jsonl"))]
step("alt oturumun arac cagrilari denetlendi", any(a["role"] == "worker" for a in waudit), "%d worker satiri" % sum(a["role"] == "worker" for a in waudit))
# 3) kirli calisma kopyasi -> ayri worktree
open(os.path.join(proj, "taslak-notlar.txt"), "w").write("kullanicinin commitlenmemis isi\n")
r = sh([JARVIS, "session", "prepare", "--project", "duman", "--model", "haiku", "--task",
        "NOTLAR.md adinda yeni bir dosya olustur, icine tek satir yaz: Worktree testi tamam."])
sid2 = r.stdout.split()[1] if r.returncode == 0 else ""
cmd2 = "jarvis session start %s" % sid2
hook(cmd2)
rec2 = [x for x in (json.load(open(os.path.join(home, "state", "approvals", n))) for n in os.listdir(os.path.join(home, "state", "approvals"))) if x["status"] == "pending"][0]
open(inbox, "a").write(json.dumps({"ts": time.time(), "text": "Onay %s" % rec2["code"]}) + "\n")
step("ikinci onay (aciklama degisse de) gecti", hook(cmd2 + " ")["permissionDecision"] == "allow")
r = sh([JARVIS, "session", "start", sid2], env=dict(env, JARVIS_ROLE="dispatcher"))
step("kirli kopyada worktree ile basladi", r.returncode == 0 and "worktree" in r.stdout, r.stdout.strip()[:110])
s2 = {}
for _ in range(120):
    time.sleep(3)
    s2 = json.load(open(os.path.join(home, "state", "sessions", sid2 + ".json")))
    if s2.get("status") != "running":
        break
show2 = sh(["git", "-C", proj, "show", "%s:NOTLAR.md" % s2.get("branch", "x")]).stdout
step("worktree'de dalda commit edildi", s2.get("status") == "done" and "Worktree testi tamam" in show2, "durum=%s reddedilen=%s" % (s2.get("status"), s2.get("denials")))
step("kullanicinin commitlenmemis dosyasi yerinde, dala girmedi",
     os.path.exists(os.path.join(proj, "taslak-notlar.txt")) and "taslak-notlar" not in sh(["git", "-C", proj, "ls-tree", "-r", "--name-only", s2.get("branch", "x")]).stdout
     and sh(["git", "-C", proj, "rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() == "main")
if s2.get("workdir") and s2.get("mode") == "worktree":
    sh(["git", "-C", proj, "worktree", "remove", "--force", s2["workdir"]])

if "--keep" in sys.argv:
    print("klasorler:", home, proj)
else:
    if rtext:
        print("--- rapor ---\n" + rtext[:1200])
    shutil.rmtree(home, ignore_errors=True)
    shutil.rmtree(proj, ignore_errors=True)
print("\nSONUC: %s" % ("TUM ADIMLAR GECTI" if not fails else "KALAN: " + ", ".join(fails)))
sys.exit(1 if fails else 0)
