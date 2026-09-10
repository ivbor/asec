from __future__ import annotations

import json
import sys

from .core import append_event


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m audit_log LOG EVENT_JSON", file=sys.stderr)
        return 2
    print(json.dumps(append_event(argv[0], json.loads(argv[1]))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
