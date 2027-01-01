"""Capture a complete two-leg benchmark with private actor context and parity checks.

Feed only matched, completed schedules to this offline tool. The simulator
replays every command. Output stays private to the reviewer. Supply a baseline
directory to compare every command to an earlier run before analysis.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from itertools import zip_longest
from check_recording import checked_schedule


def replay_one(binary, pack, schedule, row, target, reference):
    cmd = [str(binary.resolve()),str(pack),str(row["seed"]),str(row["first"]),str(row["budget"]),
           ",".join(row["policies"]),*row["decks"]]
    tmp = target.with_suffix(".partial")
    if not target.exists():
        with tmp.open("wb") as output:
            subprocess.run(cmd, stdout=output, check=True,
                           env={**os.environ,"NP_SIM_REVIEW_POSITION":"1"})
    path = target if target.exists() else tmp
    with path.open("rb") as f:
        head = json.loads(next(f))
        for key in ("decks","first","seed","policies","budget"):
            if head[key] != row[key]:
                raise ValueError(f"{path.name} disagrees with {key}")
        if head["catalog"] != schedule["catalog"]:
            raise ValueError(f"pack fingerprint changed in {path}")
        end = None
        count = 0
        for line in f:
            if end is not None:
                raise ValueError("trailing record")
            record = json.loads(line)
            if record["type"] == "result":
                end = record
                continue
            if (record["type"] != "decision" or record["index"] != count
                    or not record["replay_verified"]):
                raise ValueError(f"missing verified command {count}")
            players = record["review"]["position"]["players"]
            if any(p["hand"] for p in players if p["seat"] != record["actor"]):
                raise ValueError("foreign hand in position")
            count += 1
        if (not end or not end["replay_verified"] or end["stop"] != "terminal"
                or count != row["decisions"] or count != end["decisions"]
                or end["outcome"] != row["outcome"]):
            raise ValueError(f"failed replay {path}")
    if reference:
        with path.open("rb") as new, (reference / target.name).open("rb") as old:
            for n, (left,right) in enumerate(zip_longest(new,old)):
                current = json.loads(left)
                previous = json.loads(right)
                if current["type"]=="decision":
                    current["review"].pop("position")
                if current != previous:
                    raise ValueError(f"baseline drift at {target.name} line {n+1}")
    if path == tmp:
        tmp.rename(target)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("binary","pack","left","right","out"):
        p.add_argument(arg,type=Path)
    p.add_argument("--baseline",type=Path)
    p.add_argument("--focus",default="bounded-combat-v7")
    opts=p.parse_args()
    work=[]
    for leg,path in zip("ab",(opts.left,opts.right)):
        with path.open(encoding="utf-8-sig")as stream:
            head,rows=checked_schedule(stream)
        for r in rows:
            key=f"{leg}{r['index']:02}.jsonl"
            work.append((r["policies"][r["outcome"]["winner"]]==opts.focus if r["outcome"]!="draw" else False,
                         key,head,r))
    opts.out.mkdir(parents=True,exist_ok=True)
    stamp=dict(binary=hashlib.sha256(opts.binary.read_bytes()).hexdigest(),
               schedules=[hashlib.sha256(p.read_bytes()).hexdigest()for p in (opts.left,opts.right)])
    manifest=opts.out/"capture.meta"
    if manifest.exists():
        if json.loads(manifest.read_text())!=stamp:
            raise ValueError("choose a new directory for a different binary or schedule")
    else:
        if any(opts.out.iterdir()):
            raise ValueError("unbound directory")
        manifest.write_text(json.dumps(stamp,indent=2))
    for i,(_,name,head,row) in enumerate(sorted(work),1):
        replay_one(opts.binary,opts.pack,head,row,opts.out/name,opts.baseline)
        print(i,name,flush=True)


if __name__=="__main__":
    main()
