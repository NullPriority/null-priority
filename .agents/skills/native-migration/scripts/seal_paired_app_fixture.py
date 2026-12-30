"""Seal private inputs from an already exercised direct/adapter test fixture."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path


_STAMP = ("expected_revision", "decision_id", "offer_id")


def _number(value: object, maximum: int) -> bool:
    return type(value) is int and 0 <= value <= maximum


def _stamp(row: dict, expected_revision: int) -> tuple[int, int, int]:
    revision, decision, offer = (row[key] for key in _STAMP)
    if (revision != expected_revision or not _number(revision, 2**64 - 1)
            or not _number(decision, 2**64 - 1) or not _number(offer, 2**32 - 1)):
        raise ValueError("A command does not bind the exact compared grant")
    return revision, decision, offer


def seal(directory: Path, start: str, terminal: str, typed: str, browser: str, *, review_profile: str) -> dict:
    names = {"start": start, "terminal": terminal, "typed_commands": typed, "browser_commands": browser}
    if len(set(names.values())) != len(names):
        raise ValueError("Each paired fixture input must have its own file")
    data = {}
    for key, filename in names.items():
        member = (directory / filename).resolve(strict=True)
        if member.parent != directory or member.name != filename:
            raise ValueError("Paired fixture members must be direct children of the fixture directory")
        data[key] = member.read_bytes()
    initial, ending, direct, adapter = (json.loads(data[key]) for key in names)
    first, last = initial["state"], ending["state"]
    catalog = initial["catalog_fingerprint"]
    if (not isinstance(catalog, str) or not catalog or catalog != ending["catalog_fingerprint"]
            or initial["version"] != ending["version"] or first["game_id"] != last["game_id"]):
        raise ValueError("Paired snapshots use different Game or catalog identities")
    if (not isinstance(direct, list) or not isinstance(adapter, list) or not direct
            or len(direct) != len(adapter) or last["revision"] != first["revision"] + len(direct)):
        raise ValueError("Paired fixture commands do not span the exact sealed revision range")
    for index, (native, scoped) in enumerate(zip(direct, adapter)):
        if (set(native) != {"pilot", "selection", *_STAMP}
                or set(scoped) != {"pilot", "command"} or set(scoped["command"]) != {"choices", *_STAMP}):
            raise ValueError("A paired fixture row has fields outside the scoped test format")
        if native["pilot"] != scoped["pilot"] or not _number(native["pilot"], 2**16 - 1):
            raise ValueError("The paired fixture changes the grant's acting seat")
        revision = first["revision"] + index
        if _stamp(native, revision) != _stamp(scoped["command"], revision):
            raise ValueError("A scoped reply does not match its corresponding native command")
        if not isinstance(native["selection"], dict) or not isinstance(scoped["command"]["choices"], dict):
            raise ValueError("Missing typed or scoped choice content")
    return {
        "version": 1, "catalog_fingerprint": catalog, "review_profile": review_profile,
        **names, "sha256": {key: sha256(content).hexdigest() for key, content in data.items()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--review-profile", required=True)
    parser.add_argument("--start", default="start.json")
    parser.add_argument("--terminal", default="terminal.json")
    parser.add_argument("--typed", default="typed.json")
    parser.add_argument("--browser", default="browser.json")
    args = parser.parse_args()
    directory = args.directory.resolve(strict=True)
    manifest = seal(directory, args.start, args.terminal, args.typed, args.browser,
                    review_profile=args.review_profile)
    with (directory / "paired-input.json").open("x", encoding="utf-8") as output:
        json.dump(manifest, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
