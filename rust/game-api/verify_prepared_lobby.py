"""Verify the resident catalog against Python on retained Game Records."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace

from quorune.record import load_record_state
from quorune.record_trust import record_semantics_provenance, semantics_fingerprint
from quorune.rules.activation.query import activation_offer_candidates
from quorune.semantics import SemanticRegistry
from quorune.util import stable_json_bytes

from verify_resident_match import load


def matched_files(record):
    manifest_path = record / "manifest.json"
    manifest = manifest_path.read_bytes()
    semantics = (record / "semantics.json").read_bytes()
    checkpoint = (record / "checkpoint.json").read_bytes()
    journal = record / "opportunities.jsonl"
    opportunities = journal.read_bytes() if journal.is_file() else None
    if manifest_path.read_bytes() != manifest:
        raise ValueError("The retained record changed during the copy")
    return manifest, semantics, checkpoint, opportunities


def timed(call):
    started = perf_counter()
    result = call()
    return result, 1000 * (perf_counter() - started)


def verify_activation_sources(native, directory, registry, manifest):
    state = load_record_state(directory)
    index, prepared_ms = timed(native.activation_sources)
    assert index.identity() == (state.revision, manifest["final_state_hash"])
    seats = list(state.turn_order)

    def python_sources():
        rows = []
        for seat in seats:
            own, shared = [], []

            def observe_source(source):
                destination = shared if source.zone == "battlefield" and source.controller != seat else own
                destination.append(source.object_id)
                return ()

            host = SimpleNamespace(state=state, active_seats=state.active_seats(), semantics=registry,
                                   _activated_abilities=observe_source)
            assert not list(activation_offer_candidates(host, seat))
            rows.append((own, shared))
        return rows

    expected = python_sources()
    assert index.candidates(seats + ["missing"]) == expected + [None]
    times = {"python": [], "rust": []}
    for iteration in range(20):
        order = ("python", "rust") if iteration % 2 == 0 else ("rust", "python")
        for kind in order:
            result, ms = timed(python_sources if kind == "python" else lambda: index.candidates(seats))
            assert result == expected
            times[kind].append(ms)
    return {
        "physical_objects": len(state.cards),
        "seat_batches": len(seats),
        "local_sources": sum(len(own) for own, _ in expected),
        "foreign_sources": sum(len(shared) for _, shared in expected),
        "rust_board_preparation_ms": prepared_ms,
        "python_source_batch_median_ms": median(times["python"]),
        "rust_source_batch_median_ms": median(times["rust"]),
    }


def verify_fixed_mana_leaves(native, registry):
    def expected_leaf(effect):
        color = effect.get("color")
        amount = effect.get("amount")
        if (set(effect) == {"op", "player", "source", "color", "amount"}
                and effect["op"] == "mana" and effect["player"] == "$controller"
                and effect["source"] == "$source" and color in tuple("WUBRGC")
                and type(amount) is int and 0 < amount < 2**64):
            return (color, amount)
        return None

    keys = sorted(registry.keys())
    effects = [registry.get(key).effects for key in keys]
    expected = [[leaf for effect in rows if (leaf := expected_leaf(effect)) is not None] for rows in effects]
    assert native.fixed_mana_leaves(keys + ["missing"]) == expected + [None]
    return {
        "fixed_mana_leaves": sum(len(row) for row in expected),
        "other_mana_leaves": sum(effect.get("op") == "mana" for rows in effects for effect in rows)
        - sum(len(row) for row in expected),
    }


def check_record(extension, scratch, record, manifest_bytes, semantic_bytes):
    manifest = json.loads(manifest_bytes)
    data = json.loads(semantic_bytes)

    def python_prepare():
        saved_manifest = json.loads((record / "manifest.json").read_bytes())
        path = record / "semantics.json"
        saved = json.loads(path.read_bytes())
        registry = SemanticRegistry.from_record_snapshot(path, saved)
        fingerprint, trust = record_semantics_provenance(registry, saved)
        pins = saved_manifest["card_programs"]
        assert fingerprint == saved_manifest["semantics_fingerprint"]
        assert trust == pins["trust"]
        assert {oracle: pin["fingerprint"] for oracle, pin in trust.items()} == pins["fingerprints"]
        return registry

    python, python_ms = timed(python_prepare)
    native, rust_ms = timed(lambda: extension.PreparedLobbyRules(scratch, record.name))
    expected = (semantics_fingerprint(python), len(data["card_programs"]), len(python.keys()))
    assert native.identity() == expected
    oracles = sorted(data["card_programs"])
    assert native.card_fingerprints(oracles) == [manifest["card_programs"]["fingerprints"][oracle] for oracle in oracles]

    windows = sorted({
        (oracle, ability["active_zones"][0], ability["timing_permissions"]["event"])
        for oracle, card in data["card_programs"].items()
        for ability in card["abilities"]
    } | {("missing", "battlefield", "activate")})

    def python_query():
        return [
            [(program.key, [effect["op"] for effect in program.effects])
             for program in python.programs_for_oracle(oracle, active_zone=zone, event=event)]
            for oracle, zone, event in windows
        ]

    expected_windows = python_query()
    actual_windows = native.query_windows(windows)
    assert actual_windows == expected_windows, "A prepared rules window differs from Python"

    timings = {"python": [], "rust": []}
    for index in range(6):
        order = ("python", "rust") if index % 2 == 0 else ("rust", "python")
        for runtime in order:
            outcome, elapsed = timed(python_query if runtime == "python" else lambda: native.query_windows(windows))
            assert outcome == expected_windows
            timings[runtime].append(elapsed)
    return {
        "manifest_sha256": sha256(manifest_bytes).hexdigest(),
        "semantics_sha256": sha256(semantic_bytes).hexdigest(),
        "semantics_fingerprint": expected[0],
        "cards": expected[1],
        "abilities": expected[2],
        "window_lookups": len(windows),
        "python_prepare_ms": python_ms,
        "rust_prepare_ms": rust_ms,
        "python_window_batch_median_ms": median(timings["python"]),
        "rust_window_batch_median_ms": median(timings["rust"]),
        "activation_sources": verify_activation_sources(native, record, python, manifest),
        **verify_fixed_mana_leaves(native, python),
    }


def check_rejections(extension, root, manifest_bytes, semantic_bytes):
    source = json.loads(manifest_bytes)
    record = root / source["game_id"]
    manifest_file = record / "manifest.json"
    semantics_file = record / "semantics.json"

    def rejects(phrase):
        try:
            extension.PreparedLobbyRules(root, record.name)
        except RuntimeError as error:
            assert phrase in str(error), str(error)
        else:
            raise AssertionError("Rust accepted a tampered catalog")
    try:
        manifest_file.write_bytes(stable_json_bytes({**source, "semantics_fingerprint": "f" * 64}))
        rejects("Semantic registry fingerprint mismatch")
        payload = json.loads(semantic_bytes)
        card = next(program for program in payload["card_programs"].values() if program["abilities"])
        card["abilities"][0]["runtime"]["notes"] += " fixture altered only the CardProgram view"
        card.pop("fingerprint")
        card["fingerprint"] = sha256(stable_json_bytes(card)).hexdigest()
        oracle = card["oracle_id"]
        source["card_programs"]["fingerprints"][oracle] = card["fingerprint"]
        source["card_programs"]["trust"][oracle]["fingerprint"] = card["fingerprint"]
        manifest_file.write_bytes(stable_json_bytes(source))
        semantics_file.write_bytes(stable_json_bytes(payload))
        rejects("CardProgram and legacy semantic views disagree")
    finally:
        manifest_file.write_bytes(manifest_bytes)
        semantics_file.write_bytes(semantic_bytes)


def verify(binary, records, output):
    extension = load(binary)
    result = []
    with TemporaryDirectory(prefix="prepared-rule-records-", dir=output) as scratch:
        scratch = Path(scratch).resolve()
        retained = sorted(records.glob("*/semantics.json"), key=lambda p: p.stat().st_size)
        for index, path in enumerate(retained):
            manifest, semantics, checkpoint, opportunities = matched_files(path.parent)
            target = scratch / path.parent.name
            target.mkdir()
            (target / "manifest.json").write_bytes(manifest)
            (target / "semantics.json").write_bytes(semantics)
            (target / "checkpoint.json").write_bytes(checkpoint)
            if opportunities is not None:
                (target / "opportunities.jsonl").write_bytes(opportunities)
            result.append(check_record(extension, scratch, target, manifest, semantics))
            print(f"Verified catalog {index + 1}/{len(retained)}", flush=True)
            if index == 0:
                check_rejections(extension, scratch, manifest, semantics)
    assert result
    return {
        "records": len(result),
        "cards": sum(row["cards"] for row in result),
        "abilities": sum(row["abilities"] for row in result),
        "window_lookups": sum(row["window_lookups"] for row in result),
        "activation_sources": {
            name: sum(row["activation_sources"][name] for row in result)
            for name in ("physical_objects", "seat_batches", "local_sources", "foreign_sources")
        },
        "fixed_mana_leaves": sum(row["fixed_mana_leaves"] for row in result),
        "other_mana_leaves_kept_separate": sum(row["other_mana_leaves"] for row in result),
        "fingerprints_and_window_parity": True,
        "changed_registry_pin_and_inconsistent_compatibility_view_rejected": True,
        "loaded_extension_sha256": sha256(binary.read_bytes()).hexdigest(),
        "scope": "Read-only catalog preparation and batched lookups. Python also performs its existing CardProgram model validation. No game commands timed or admitted.",
        "preparation_median_ms": {kind: median(row[f"{kind}_prepare_ms"] for row in result) for kind in ("python", "rust")},
        "lookup_batch_median_ms": {kind: median(row[f"{kind}_window_batch_median_ms"] for row in result) for kind in ("python", "rust")},
        "samples": result,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("extension", "records", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    result = verify(args.extension, args.records, args.output)
    (args.output / "prepared-lobby-receipt.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "samples"}, indent=2))
