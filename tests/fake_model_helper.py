"""Stand-in for ``--ai-worker`` in tests: same pipe protocol, no model.

Usage: python -m tests.fake_model_helper MODE
  last      answer with the last option
  hang      load, then never answer
  noload    never say ready
  exit41    exit with the "load failed" code
  refuse    say why loading failed (as the real helper does), then exit
  slow:S    answer the last option after S seconds
"""

from __future__ import annotations

import json
import sys
import time


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "last"
    if mode == "exit41":
        return 41
    if mode == "refuse":
        sys.stdout.write(json.dumps({"ready": False, "code": "model_missing",
                                     "error": "ModuleNotFoundError"}) + "\n")
        sys.stdout.flush()
        return 42
    if mode == "noload":
        time.sleep(60)
        return 0
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(json.dumps({"ready": True, "load_s": 0.0}) + "\n")
    sys.stdout.flush()
    for line in sys.stdin:
        job = json.loads(line)
        if mode == "hang":
            time.sleep(60)
        if mode.startswith("slow:"):
            time.sleep(float(mode.split(":", 1)[1]))
        sys.stdout.write(json.dumps({"id": job["id"], "answer": job["options"][-1]},
                                    ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
