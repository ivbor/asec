from __future__ import annotations

import argparse
import json

from .core import search_notes


def main() -> None:
    parser = argparse.ArgumentParser(prog="notes-search")
    parser.add_argument("root")
    parser.add_argument("query")
    args = parser.parse_args()
    print(json.dumps(search_notes(args.root, args.query), sort_keys=True))


if __name__ == "__main__":
    main()
