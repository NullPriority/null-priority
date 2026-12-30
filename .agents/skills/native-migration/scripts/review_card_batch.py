"""Check a complete card batch through the canonical issuer and the strict Rust loader."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from prepare_game_profiles import (
    EXPORTER, check_head, checked_path, current_head, file_sha, producer_sources, run_stage, seal, write_json,
)


ROOT = Path(__file__).resolve().parents[4]


def verify_issuer(directory, review):
    pack = directory / "pack.json"
    source = json.loads((directory / "issuer.json").read_bytes())
    data = json.loads(pack.read_bytes())
    cards = source["cards"]
    if (source["output_sha256"] != file_sha(pack) or source["input_sha256"] != file_sha(directory / "cards.json")
            or source["provenance"]["source_revision"] != review["head"] or data["provenance"] != source["provenance"]
            or source["provenance"]["profile"] != review["profile"] or data["schema_version"] != review["pack_version"]
            or source["extension_sha256"] != review["stock_extension_sha256"]
            or data["fingerprint"] != source["fingerprint"] or data["decks"] or source["decks"]
            or sorted(c["name"] for c in cards) != sorted(review["requested"])
            or len({c["oracle_id"] for c in cards}) != len(cards)):
        raise ValueError("The issuer did not bind the requested cards, source and profile")
    for file in review["sources"]:
        name = Path(file["path"])
        if name == ROOT / EXPORTER or name.parent == ROOT / "scripts/native_pack":
            if source["exporter_sha256"][str(name.relative_to(ROOT))] != file["sha256"]:
                raise ValueError(f"Unexpected issuer bytes for {name}")
    emitted = sorted((c["id"], c["name"], [a["id"] for a in c["abilities"]]) for c in data["cards"])
    described = sorted((c["oracle_id"], c["name"], c["native_abilities"]) for c in cards)
    tokens = data.get("token_definitions", [])
    if (emitted != described
            or sorted(t["id"] for t in tokens) != sorted(child for c in cards for child in c["derived_tokens"])):
        raise ValueError("The issuer and pack disagree on definitions or derivatives")
    review.update(issuer_sha256=file_sha(directory / "issuer.json"), fingerprint=source["fingerprint"],
                  pack_sha256=source["output_sha256"])
    return dict(fingerprint=source["fingerprint"], schema_version=data["schema_version"],
                cards_checked=len(cards), derivatives_checked=len(tokens), decks_checked=0,
                abilities_checked=sum(len(c["abilities"]) for c in [*data["cards"], *tokens]))


def check_output(directory, review, code, counts):
    result = json.loads((directory / "loader.json").read_bytes())
    expected = {0: "pack_admitted", 3: "pack_issues", 4: "pack_envelope_rejected"}
    if code not in expected or result["status"] != expected[code] or result["profile"] != review["profile"]:
        raise ValueError("Unexpected native diagnostic or process exit")
    if code == 4:
        if (result.get("stage") != "envelope" or not isinstance(result.get("detail"), str)
                or not result["detail"].strip() or "issues" in result):
            raise ValueError("Missing envelope rejection detail")
    elif (any(result[k] != v or type(result[k]) is not type(v) for k, v in counts.items())
          or not isinstance(result["issues"], list) or bool(result["issues"]) != (code == 3)):
        raise ValueError("The native catalog report does not cover this exact issued pack")
    if file_sha(directory / "pack.json") != review["pack_sha256"]:
        raise ValueError("Pack changed while the loader was running")
    review.update(status=result["status"], loader_sha256=file_sha(directory / "loader.json"))
    return code


def review_batch(args):
    directory = args.output.resolve()
    binary = args.binary.resolve(strict=True)
    db = args.db.resolve(strict=True)
    directory.mkdir(parents=True)
    roster = directory / "cards.json"
    write_json(roster, {"cards": args.card, "decks": []})
    review = {
        "schema_version": 1, "head": current_head(ROOT), "profile": args.profile,
        "pack_version": args.pack_version, "requested": args.card, "gameplay_credit": False,
        "binary": seal(binary), "database": seal(db), "stock_extension_sha256": args.stock_extension_sha256.lower(),
        "sources": [seal(p) for p in producer_sources(ROOT, [])] + [seal(roster), seal(Path(__file__).resolve())],
    }
    try:
        if review["binary"]["sha256"] != args.binary_sha256.lower():
            raise ValueError("The native binary differs from the supplied build digest")
        code = run_review(args, directory, review)
        check_head(ROOT, review["head"])
        for entry in [review["binary"], review["database"], *review["sources"]]:
            checked_path(entry)
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        write_json(directory / "review.json", {**review, "status": "review_incomplete", "exit": 2, "detail": str(exc)})
        raise
    write_json(directory / "review.json", {**review, "exit": code})
    print(f"{review['status']} — {len(args.card)} requested, zero gameplay commands. See {directory}")
    return code


def run_review(args, directory, review):
    binary = checked_path(review["binary"])
    db = Path(review["database"]["path"])
    roster = directory / "cards.json"
    env = dict(os.environ, PYTHONUTF8="1")
    issue = [sys.executable, "-B", str(ROOT / EXPORTER), "--input", str(roster),
             "--db", str(db), "--profile", args.profile, "--pack-version", str(args.pack_version)]
    pack = directory / "pack.json"
    code = run_stage(ROOT, directory, "issuer", [
        *issue, "--output", str(pack), "--receipt", str(directory / "issuer.json"),
    ], env)
    if code:
        # Preserve the denial even if some or all individual rows translate.
        diagnostic = run_stage(ROOT, directory, "inventory", [
            *issue, "--inventory", "--output", str(directory / "inventory.json"),
        ], env)
        review.update(status="issuer_failed", inventory_exit=diagnostic,
                      issuer_log_sha256=file_sha(directory / "issuer.log"),
                      inventory_log_sha256=file_sha(directory / "inventory.log"),
                      inventory_scope="diagnostic only, stock extension identity unverified")
        if not diagnostic:
            review["inventory_sha256"] = file_sha(directory / "inventory.json")
    else:
        counts = verify_issuer(directory, review)
        checked_path(review["binary"])
        with (directory / "loader.json").open("xb") as stdout, (directory / "loader.log").open("xb") as stderr:
            run = subprocess.run([str(binary), "check-pack", "--artifact", str(pack), "--review-profile", args.profile],
                                 cwd=ROOT, stdout=stdout, stderr=stderr)
        code = check_output(directory, review, run.returncode, counts)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--binary", required=True, type=Path, help="Verified local np_native executable")
    parser.add_argument("--binary-sha256", required=True, help="SHA-256 in the selected native build receipt")
    parser.add_argument("--stock-extension-sha256", required=True, help="Digest of the stock authoring extension")
    parser.add_argument("--profile", choices=("commander_review", "commander_duel", "traditional"),
                        default="commander_review")
    parser.add_argument("--pack-version", choices=(3, 4), default=4, type=int)
    parser.add_argument("--card", required=True, action="append", help="Exact printed name. Repeat to require every card.")
    parser.add_argument("--output", required=True, type=Path, help="Fresh private evidence directory")
    args = parser.parse_args()
    if len(set(args.card)) != len(args.card) or any(not name.strip() for name in args.card):
        parser.error("Use distinct, nonempty exact card names")
    try:
        return review_batch(args)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"Review incomplete. Inspect {args.output}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
