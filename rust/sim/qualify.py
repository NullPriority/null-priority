"""Check roster evidence before using a Commander pack for heuristic trials.

This verifies structural support, not behavioral correctness. np-sim still
checks native pack integrity, deck legality, live commands and replay.
"""
import argparse
import hashlib
import json
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def indexed(rows, key):
    result = {}
    for row in rows:
        require(row[key] not in result, f"duplicate {key}: {row[key]}")
        result[row[key]] = row
    return result


def check_card(card, row):
    label = card["name"]
    require(card["id"] == row["oracle_id"] and label == row["name"], f"identity drift on {label}")
    require(card["source"]["commander_legal"] is True and row["commander_legal"] is True,
            f"not Commander legal: {label}")
    require(row["status"] == "lowered" and not row["strict_issues"] and not row["card_issue"],
            f"not strictly lowered: {label}")
    abilities = indexed(card["abilities"], "id")
    require(abilities, f"missing native program: {label}")
    for finding in row["findings"]:
        key = finding["key"]
        require(finding["status"] == "lowered", f"blocked {label} {key}")
        kind = finding.get("native_kind")
        if kind == "printed_keywords":
            keywords = {x.replace(" ", "_") for x in finding["keywords"]}
            require(keywords and keywords.issubset(card["keywords"]), f"keyword mismatch: {label}")
            continue
        if (kind is None and finding["template_id"] == "printed-keyword-list-v1"
                and finding["capabilities"] == ["attachment.equip.fixed_mana"]):
            # A printed equip line has its own activated ability, confirmed by
            # the keyed finding below, not a second static implementation.
            require(any(a["kind"]["kind"] == "activated" and
                        any(op["op"] == "attach_source" for op in a["instructions"])
                        for a in abilities.values()), f"no equip action: {label}")
            continue
        require(kind and key in abilities, f"unresolved {label} {key}")
        ability = abilities[key]
        require(ability["kind"]["kind"] == kind, f"kind mismatch: {label} {key}")
        require(finding.get("native_ops", []) == [op["op"] for op in ability["instructions"]],
                f"instruction mismatch: {label} {key}")


def qualify(pack, results, names, holds):
    require(pack["provenance"]["profile"] == "commander_review", "wrong pack profile")
    cards = indexed(pack["cards"], "id")
    decks = indexed(pack["decks"], "name")
    requested = set()
    for name in names:
        require(name in decks, f"missing deck: {name}")
        d = decks[name]
        require(all(type(e["quantity"]) is int and e["quantity"] > 0 for e in d["main"]),
                f"invalid quantity: {name}")
        require(sum(e["quantity"] for e in d["main"]) == 99, f"not a 99-card library: {name}")
        requested.add(d["commander"])
        requested.update(e["card"] for e in d["main"])
    projection = indexed((r for r in results if r["oracle_id"] in requested), "oracle_id")
    for oid in sorted(requested):
        require(oid in cards and oid in projection, f"missing definition: {oid}")
        require(oid not in holds, f"open verification flag: {cards[oid]['name']}")
        check_card(cards[oid], projection[oid])
    return dict(decks=names, distinct_cards=len(requested), findings=sum(
        len(r["findings"]) for r in projection.values()), fingerprint=pack["fingerprint"],
        scope="structural support only", gameplay_credit=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pack", type=Path)
    p.add_argument("projection", type=Path)
    p.add_argument("--projection-sha256", required=True)
    p.add_argument("--pack-sha256", required=True)
    p.add_argument("--hold-csv", action="append", required=True, type=Path)
    p.add_argument("--decks", nargs=4, required=True)
    args = p.parse_args()
    import csv
    try:
        require(sha(args.pack) == args.pack_sha256 and sha(args.projection) == args.projection_sha256,
                "wrong catalog or projection hash")
        holds = set()
        for path in args.hold_csv:
            with path.open(encoding="utf-8-sig", newline="") as f:
                rows = csv.DictReader(f)
                require("oracle_id" in (rows.fieldnames or []), f"no oracle_id column in {path}")
                holds.update(r["oracle_id"] for r in rows)
        pack = json.loads(args.pack.read_text(encoding="utf-8-sig"))
        with args.projection.open(encoding="utf-8-sig") as f:
            result = qualify(pack, map(json.loads, f), args.decks, holds)
        result.update(pack_sha256=args.pack_sha256, projection_sha256=args.projection_sha256,
                      hold_files=[sha(path) for path in args.hold_csv])
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
