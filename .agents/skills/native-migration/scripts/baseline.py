"""Freeze the exact trusted capability and fixture population before gameplay migration."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import subprocess


def git(*args):
    return subprocess.check_output(["git", *args])


def body(revision, path):
    return git("show", revision + ":" + path)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def owner(capability):
    group = capability.partition(".")[0]
    for role, groups in {
        "actions":"activation activated cast casting cost mana payment target spell",
        "events":"trigger replacement prevention delayed",
        "layers":"continuous static characteristic layer",
        "combat":"combat damage attack block commander",
        "scheduler":"priority turn stack choice phase player",
        "state":"object zone token copy counter library control",
    }.items():
        if group in groups.split():
            return role
    return "effects"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision",required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    rev=git("rev-parse",args.revision+"^{commit}").decode().strip()
    if rev!=args.revision:
        parser.error("Supply a full immutable commit")
    root="quorune/rules/"
    index=json.loads(body(rev,root+"capability-registry.json"))
    caps={}
    files={}
    for shard in index["shards"]:
        path=root+shard["path"]
        raw=body(rev,path)
        if sha(raw)!=shard["sha256"]:
            raise ValueError(f"Shard changed: {path}")
        items=json.loads(raw)["capabilities"]
        if len(items)!=shard["count"]:
            raise ValueError("Registry count changed")
        for row in items:
            if row["id"] in caps:
                raise ValueError("Duplicate capability")
            caps[row["id"]]=row
        files[path]=sha(raw)
    if len(caps)!=index["capability_count"]:
        raise ValueError("Incomplete registry")
    for path in ("rules/manifest.json","platform/capability-evidence-declarations.json",
                 "platform/test-shards.json","platform/rules-subsystems.json","server/campaign_data/starter_decks.json",
                 "server/campaign_data/starter_cards.json",root+"capability-registry.json",
                 "rust/rules-runtime/Cargo.lock","rust/game-api/Cargo.lock","rust/game-api/python-host/Cargo.lock"):
        files[path]=sha(body(rev,path))
    args.out.mkdir(parents=True,exist_ok=False)
    ledger=args.out/"capability-baseline.jsonl.gz"
    with ledger.open("xb") as target,gzip.GzipFile(filename="",mode="wb",fileobj=target,mtime=0) as compressed:
        for key,row in sorted(caps.items()):
            entry={"id":key,"baseline":row,"assigned_group":owner(key),"status":"inventoried",
                   "native_owner":None,"integration_revision":None,"parity":None,"certified":False,
                   "residual":"General execution needs the Python host until independently verified.",
                   "retired":False}
            compressed.write(json.dumps(entry,sort_keys=True,separators=(",",":")).encode()+b"\n")
    summary={"head":rev,"tree":git("rev-parse",rev+"^{tree}").decode().strip(),"files":files,
             "ledger":ledger.name,"sha256":sha(ledger.read_bytes()),"capabilities":len(caps),
             "status":Counter(r["status"]for r in caps.values()),
             "profiles":Counter(p for r in caps.values() for p in r["supported_profiles"]),
             "registry":index["registry_version"],
             "implementation_components":len({q for r in caps.values() for q in r["implementation_components"]}),
             "fixtures":{t:len({v for row in caps.values() for v in row[t]}) for t in next(iter(caps.values())) if t.endswith("_tests")},
             "snapshot":json.loads(body(rev,"rules/manifest.json"))["card_data_snapshot"],
             "routing_only":Counter(owner(k) for k in caps),
             "certified":0,"exclusions":[]}
    (args.out/"baseline.json").write_text(json.dumps(summary,indent=2,sort_keys=True)+"\n",encoding="utf8")
    print(rev,summary["capabilities"],summary["sha256"])


if __name__=="__main__":
    main()
