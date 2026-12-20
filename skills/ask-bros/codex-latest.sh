#!/bin/bash
# codex exec on the newest model of a family, which has no alias: codex-latest.sh astra|sol <codex exec args>
set -euo pipefail
family=$1; shift
slug=$(python3 - "$family" <<'PY'
import json, sys
from pathlib import Path
d = json.loads((Path.home() / ".codex/models_cache.json").read_text())
models = [m for m in (d["models"] if isinstance(d, dict) else d) if m["slug"].endswith("-" + sys.argv[1]) and m["visibility"] == "list"]
if not models:
    sys.exit(f"no listed *-{sys.argv[1]} model in ~/.codex/models_cache.json")
print(min(models, key=lambda m: m["priority"])["slug"])
PY
)
exec codex exec -m "$slug" "$@"
