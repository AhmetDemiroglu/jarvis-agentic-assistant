#!/usr/bin/python3
"""PreToolUse guard. Fail-closed: bozuk girdi, beklenmeyen hata ya da tanimsiz rol -> RET (exit 2).

Ayarlarda ayrica onFailure: "block" vardir: betik hic calisamazsa Claude Code cagriyi engeller.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def main():
    try:
        from jarvis import approvals, cc, core, guard, sessions
        raw = sys.stdin.read()
        ev = json.loads(raw)
        if not isinstance(ev, dict):
            raise ValueError("girdi nesne degil")
        role = os.environ.get("JARVIS_ROLE") or ""
        session = os.environ.get("JARVIS_SESSION_ID") or str(ev.get("session_id") or "")
        kind, why, summary = guard.decide(ev, os.environ)
        name = str(ev.get("tool_name"))
        if kind == "approval":
            text = summary
            if summary.startswith("__SESSION_START__"):
                text = sessions.approval_text(summary.split(" ", 1)[1].strip() if " " in summary else "")
                if not text:
                    kind, why = "deny", "Boyle bir oturum taslagi yok."
            elif summary.startswith("__CC_START__"):
                text = cc.approval_text(summary.split(" ", 1)[1].strip() if " " in summary else "")
                if not text:
                    kind, why = "deny", "Boyle bir taslak yok."
            elif summary.startswith("__MAIL_SEND__"):
                from jarvis import mail
                text = mail.approval_text(summary.split(" ", 1)[1].strip() if " " in summary else "")
                if not text:
                    kind, why = "deny", "Boyle bir mail taslagi yok."
            if kind == "approval":
                ok, msg = approvals.check(name, ev.get("tool_input"), "%s\n(Neden: %s)" % (text, why), session, role)
                kind, why = ("allow", msg) if ok else ("deny", msg)
                core.audit(session, name, summary, "allow-approved" if ok else "deny-approval", why, role)
        else:
            core.audit(session, name, summary, kind, why, role)
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                      "permissionDecision": "allow" if kind == "allow" else "deny",
                                      "permissionDecisionReason": why or ("izin" if kind == "allow" else "ret")}}
        sys.stdout.write(json.dumps(out, ensure_ascii=False))
        return 0
    except Exception as e:  # noqa: BLE001
        try:
            from jarvis import core
            core.audit("", "?", "hook hatasi", "deny", repr(e)[:200], os.environ.get("JARVIS_ROLE") or "")
        except Exception:  # noqa: BLE001
            pass
        sys.stderr.write("Jarvis guard: girdi islenemedi, cagri reddedildi (%s)\n" % type(e).__name__)
        return 2


if __name__ == "__main__":
    sys.exit(main())
