#!/usr/bin/python3 -I
"""Runs every test at the same time, each with its own private hub. Uses no subscriptions. One test: tests/run.py codex"""
import glob, os, subprocess, sys, time
H = os.path.dirname(os.path.abspath(__file__)); want = sys.argv[1:]; t = time.time(); bad = 0
ps = [(f, subprocess.Popen(["/usr/bin/python3", "-B", f], stdout=-1, stderr=-2, text=True)) for f in sorted(glob.glob(H + "/test_*.py")) if not want or os.path.basename(f)[5:-3] in want]
for f, p in ps:
    try: o = p.communicate(timeout=240)[0]
    except subprocess.TimeoutExpired: p.kill(); o = p.communicate()[0] + "\nTOOK TOO LONG"
    last = next((l for l in o.splitlines() if " of " in l and l.replace(" of ", "").isdigit()), "did not finish"); good = p.returncode == 0; bad += not good
    print("ok  " if good else "FAIL", os.path.basename(f)[5:-3], last)
    if not good or want: print(o)
print(f"{'All good' if not bad else str(bad) + ' failed'}, {time.time() - t:.0f} s"); sys.exit(bool(bad))
