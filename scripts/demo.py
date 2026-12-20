"""Run the recorded demo end to end and log every command and output line.

Needs the regtest network (scripts/regtest_up.sh) and the miner (scripts/miner.py).
Writes demo-out/demo-log.jsonl: one JSON object per line {"t": seconds, "kind": ..., "text": ...}.
"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo-out"
WORK = OUT / "work"
LOG = OUT / "demo-log.jsonl"
T0 = time.time()
log_f = None


def log(kind, text, **kw):
    rec = {"t": round(time.time() - T0, 2), "kind": kind, "text": text, **kw}
    log_f.write(json.dumps(rec) + "\n")
    log_f.flush()
    print(text, flush=True)


def run(cmd, shown=None, cwd=WORK):
    log("cmd", "$ " + (shown or cmd))
    p = subprocess.Popen(cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         env={**__import__("os").environ, "PYTHONPATH": str(ROOT),
                              "PATH": f"{ROOT / 'bin'}:{__import__('os').environ['PATH']}"})
    for line in p.stdout:
        log("out", line.rstrip("\n"))
    return p.wait()


def scene(title):
    log("scene", title)


def main():
    global log_f
    OUT.mkdir(exist_ok=True)
    shutil.rmtree(WORK, ignore_errors=True)
    (WORK / "lab").mkdir(parents=True)
    (WORK / "reviewer").mkdir(parents=True)
    log_f = open(LOG, "w")

    lab = WORK / "lab"
    (lab / "thesis-draft-v3.md").write_text(
        "# Sparse attention for Kazakh speech recognition (draft v3)\n\n"
        "Main result: word error rate 11.2% on the test set with 40% less compute.\n")
    (lab / "results.csv").write_text("model,wer,compute\nbaseline,13.9,1.00\nsparse,11.2,0.60\n")
    (lab / "analysis.py").write_text("import csv\nrows = list(csv.DictReader(open('results.csv')))\nprint(rows)\n")

    scene("1. A researcher stamps three files privately")
    run("ls -l thesis-draft-v3.md results.csv analysis.py", cwd=lab)
    run("shieldstamp stamp thesis-draft-v3.md results.csv analysis.py --out receipts", cwd=lab)
    rec = json.loads((lab / "receipts/thesis-draft-v3.md.shieldstamp.json").read_text())
    txid = rec["anchor"]["txid"]

    scene("2. What everyone else on the network sees")
    run(f"shieldstamp inspect {txid}")

    log("wait", "fast-forward: waiting for 5 more blocks (about 15 s on regtest)")
    target = rec["anchor"]["height"] + 5
    from shieldstamp.rpc import ZcashRPC
    ver = ZcashRPC("http://127.0.0.1:18342")
    while int(ver.call("getblockcount")) < target:
        time.sleep(1)

    scene("3. Later: a reviewer checks one file on their own node")
    rev = WORK / "reviewer"
    shutil.copy(lab / "thesis-draft-v3.md", rev)
    shutil.copy(lab / "receipts/thesis-draft-v3.md.shieldstamp.json", rev)
    run("ls", cwd=rev)
    run("shieldstamp verify thesis-draft-v3.md thesis-draft-v3.md.shieldstamp.json "
        "--deadline 2026-12-20T18:59:00Z --min-confirmations 6", cwd=rev)

    scene("4. Prove one sentence, keep the thesis secret")
    log("note", "the reviewer of a paper only needs the headline result, not the whole draft")
    run("shieldstamp excerpt thesis-draft-v3.md thesis-draft-v3.md.shieldstamp.json --lines 3 --out result.excerpt.json",
        cwd=rev)
    run("shieldstamp verify-excerpt result.excerpt.json --deadline 2026-12-20T18:59:00Z", cwd=rev)

    scene("5. Tampering is caught")
    (rev / "thesis-draft-v3.md").write_text((lab / "thesis-draft-v3.md").read_text().replace("11.2%", "9.8%"))
    log("note", "edit: the result in the draft is changed from 11.2% to 9.8%")
    run("shieldstamp verify thesis-draft-v3.md thesis-draft-v3.md.shieldstamp.json", cwd=rev)
    shutil.copy(lab / "thesis-draft-v3.md", rev)
    forged = json.loads((rev / "thesis-draft-v3.md.shieldstamp.json").read_text())
    forged["anchor"]["height"] = 101
    forged["anchor"]["block_time"] -= 86400
    (rev / "forged.shieldstamp.json").write_text(json.dumps(forged, indent=2))
    log("note", "edit: a forged receipt claims the file was stamped one day earlier, in block 101")
    run("shieldstamp verify thesis-draft-v3.md forged.shieldstamp.json", cwd=rev)

    scene("6. What the reviewer received")
    run("python3 -m json.tool thesis-draft-v3.md.shieldstamp.json | cut -c1-110", cwd=rev)

    scene("7. Tests")
    run("python3 -m unittest discover -s tests -t . 2>&1 | tail -4", cwd=ROOT)
    log_f.close()


if __name__ == "__main__":
    sys.exit(main())
