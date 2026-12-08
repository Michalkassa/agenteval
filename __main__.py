"""Run this copy of agenteval without installing it: `python eval/agenteval <command>`.

The copy usually sits in an agent's `eval/` folder (design 4.3), so the project folder
defaults to the folder holding it, unless `--project` says otherwise.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))  # not resolved: a symlinked copy still counts
sys.path.insert(0, os.path.join(HERE, "src"))

from agenteval.cli import app

args = sys.argv[1:]
if not any(arg == "--project" or arg.startswith("--project=") for arg in args):
    args = ["--project", os.path.dirname(HERE), *args]
app(args=args, prog_name="python " + os.path.relpath(HERE))
