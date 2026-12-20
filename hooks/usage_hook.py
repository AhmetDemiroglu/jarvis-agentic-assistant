#!/usr/bin/python3
"""Stop hook: oturumun bu turdaki LLM kullanimini usage.jsonl'e yazar. Hata olsa da oturumu durdurmaz."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
try:
    from jarvis import usage
    ev = json.loads(sys.stdin.read())
    if os.environ.get("JARVIS_HEADLESS"):
        sys.exit(0)  # tek seferlik cagrilari calistiran kod zaten kaydeder (cift sayim olmasin)
    usage.log_transcript(str(ev.get("session_id")), str(ev.get("transcript_path")),
                         os.environ.get("JARVIS_ROLE") or "dispatcher")
except Exception:  # noqa: BLE001
    pass
sys.exit(0)
