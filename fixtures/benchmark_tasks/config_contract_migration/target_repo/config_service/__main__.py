import argparse
import json

from .core import load_config


parser = argparse.ArgumentParser()
parser.add_argument("path")
args = parser.parse_args()
print(json.dumps(load_config(args.path), sort_keys=True))
