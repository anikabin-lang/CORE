"""Run a Node UI script as a test user, passing that user's password via the environment only (never argv/print)."""
import os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wincred
user = sys.argv[1]
target = "CORE/cvat/core-admin" if user == "core-admin" else f"CORE/cvat/test/{user}"
_, pw = wincred.read(target)
env = dict(os.environ, CVAT_PW=pw)
sys.exit(subprocess.run(["node", *sys.argv[2:3], user, *sys.argv[3:]], env=env, cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")).returncode)
