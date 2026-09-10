from __future__ import annotations

import json
import sys

from .core import merge_configs


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2:
        print("usage: python -m config_merge BASE OVERLAY", file=sys.stderr)
        return 2
    base = json.loads(open(argv[0], encoding="utf-8").read())
    overlay = json.loads(open(argv[1], encoding="utf-8").read())
    print(json.dumps(merge_configs(base, overlay)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
