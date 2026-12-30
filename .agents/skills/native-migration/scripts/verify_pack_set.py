"""Check pinned native game packs with one exact standalone executable."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from prepare_game_profiles import checked_path, seal, write_json


PROFILES = {"commander_review", "commander_duel", "traditional"}
STATUSES = {0: "pack_admitted", 3: "pack_issues", 4: "pack_envelope_rejected"}


def pack_spec(value: str) -> tuple[str, str, Path]:
    label, separator, scoped_path = value.partition("=")
    profile, scope_separator, path = scoped_path.partition("=")
    if not separator or not scope_separator or not re.fullmatch(r"[a-z][a-z0-9_-]*", label):
        raise argparse.ArgumentTypeError("expected LABEL=PROFILE=PATH")
    if label == "receipt":
        raise argparse.ArgumentTypeError("receipt is reserved for the batch receipt")
    if profile not in PROFILES or not path:
        raise argparse.ArgumentTypeError("expected an explicit native review profile and path")
    return label, profile, Path(path)


def read_report(output: Path, returncode: int, profile: str, pack: Path) -> dict:
    report = json.loads(output.read_bytes())
    if report["status"] != STATUSES[returncode] or report["profile"] != profile:
        raise ValueError("Unexpected loader result for the selected profile")
    if returncode == 4:
        detail = report.get("detail")
        if (report.get("stage") != "envelope" or not isinstance(detail, str)
                or not detail.strip() or "issues" in report):
            raise ValueError("Missing envelope rejection detail")
    else:
        payload = json.loads(pack.read_bytes())
        expected = {"schema_version": payload["schema_version"], "fingerprint": payload["fingerprint"]}
        if payload["schema_version"] >= 2:
            cards = payload["cards"]
            derivatives = payload.get("token_definitions", [])
            expected.update(
                cards_checked=len(cards),
                derivatives_checked=len(derivatives),
                abilities_checked=sum(len(card["abilities"]) for card in [*cards, *derivatives]),
                decks_checked=len(payload["decks"]) + len(payload.get("registered_decks", [])),
            )
        issues = report["issues"]
        if (any(type(report[key]) is not type(value) or report[key] != value for key, value in expected.items())
                or not isinstance(issues, list) or bool(issues) != (returncode == 3)):
            raise ValueError("Loader result does not match the selected pack or exit code")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--pack", action="append", type=pack_spec, required=True, metavar="LABEL=PROFILE=PATH")
    args = parser.parse_args()
    if len({label for label, _, _ in args.pack}) != len(args.pack):
        parser.error("each pack label must be unique")
    executable = args.binary.resolve(strict=True)
    binary = seal(executable)
    if binary["sha256"] != args.binary_sha256.lower():
        parser.error("binary SHA-256 differs from the expected value")

    packs = [(label, profile, seal(path.resolve(strict=True))) for label, profile, path in args.pack]
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True)
    results = {}
    for label, profile, pack in packs:
        pack_path = checked_path(pack)
        checked_path(binary)
        stdout = evidence / f"{label}.json"
        stderr = evidence / f"{label}.stderr.log"
        command = [str(executable), "check-pack", "--artifact", str(pack_path), "--review-profile", profile]
        result = {"pack": pack, "command": command, "profile": profile}
        with stdout.open("xb") as stdout_stream, stderr.open("xb") as stderr_stream:
            try:
                run = subprocess.run(command, stdout=stdout_stream, stderr=stderr_stream,
                                     check=False, timeout=60)
            except subprocess.TimeoutExpired:
                result["diagnostic_error"] = "Loader exceeded 60 seconds"
            except OSError as error:
                result["diagnostic_error"] = str(error)
            else:
                result["returncode"] = run.returncode
        result.update(stdout=seal(stdout), stderr=seal(stderr))
        if "diagnostic_error" not in result:
            try:
                checked_path(pack)
                checked_path(binary)
                report = read_report(stdout, result["returncode"], profile, pack_path)
            except (KeyError, OSError, TypeError, ValueError) as error:
                result["diagnostic_error"] = str(error)
            else:
                result["status"] = report["status"]
        results[label] = result
        print(f"{label}: {result.get('status', result.get('diagnostic_error'))}", flush=True)

    write_json(evidence / "receipt.json", {"schema_version": 1, "binary": binary, "cases": results})
    if any("diagnostic_error" in result for result in results.values()):
        return 2
    return int(any(result["returncode"] != 0 for result in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
