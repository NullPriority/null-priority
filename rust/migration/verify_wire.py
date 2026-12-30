"""Confirm Rust wire contracts (np_project / np_native / native adapters) with zero silent Python fallback."""
import argparse
from importlib import import_module
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

from verify_native_game import (
    assert_no_python_fallback,
    metric_buckets,
    run_admit_deck,
    run_native_duel,
    run_native_replay,
    run_np_project,
    verify_project_outputs,
)


def same_wire(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return list(left) == list(right) and all(same_wire(left[key], right[key]) for key in left)
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(same_wire(a, b) for a, b in zip(left, right))
    return left == right


def verify(repo, examples, report, decoder_examples=None, *, compare_reference=True):
    sys.path.insert(0, str(repo.resolve()))
    from quorune import native_rules

    library = native_rules.native
    if library is None:
        raise ValueError("Install the native rules extension before verifying its callers")
    checked = {}
    reference_checked = {}
    for record in json.loads(examples.read_bytes()):
        module_path, class_name = record["model"].rsplit(":", 1)
        module = import_module(module_path.removesuffix(".py").replace("/", "."))
        owner = getattr(module, class_name)
        export = record["export"]
        native = getattr(library, export)
        used = 0
        ref_used = 0
        for row in record["rows"]:
            # The generator only supplies exact field types. Construction
            # invariants remain the separate Python and Rust validator tests.
            model = object.__new__(owner)
            for name, value in row.items():
                object.__setattr__(model, name, value)
            if native_rules.native is None:
                raise AssertionError(f"Silent fallback detected: native extension missing before {export}")
            with patch.object(library, export, wraps=native) as invoked:
                result = model.to_dict()
            if invoked.call_count != 1:
                raise AssertionError(f"The public serializer did not reach {export} (silent Python fallback rejected)")
            assert_no_python_fallback(result, f"{record['model']}.to_dict")
            used += 1
            if compare_reference:
                with patch.object(native_rules, "native", None), patch.object(module, "_quorune_rules_native", None, create=True):
                    reference = model.to_dict()
                if not same_wire(result, reference) or not same_wire(native(model), reference):
                    raise AssertionError(f"Native wire value differs for {record['model']}")
                ref_used += 1
        checked[record["model"]] = used
        if compare_reference:
            reference_checked[record["model"]] = ref_used
    decoded = {}
    reference_decoded = {}
    if decoder_examples is not None:
        for record in json.loads(decoder_examples.read_bytes()):
            module = import_module(record["owner"].removesuffix(".py").replace("/", "."))
            owner = getattr(module, record["class"])
            entry = record["export"]
            positive = record["sample"]
            invalid = {**positive, "unexpected_native_test_key": True}
            decode = getattr(library, entry)
            if decode(positive) is None or decode(invalid) is not None:
                raise AssertionError(f"Invalid or unexercised decoder boundary {entry}")
            with patch.object(library, entry, wraps=decode) as invoked:
                native_value = owner.from_dict(positive)
                try:
                    owner.from_dict(invalid)
                except ValueError as error:
                    native_error = (type(error), str(error))
                else:
                    raise AssertionError("Native decoding admitted an unknown field")
            if invoked.call_count != 2:
                raise AssertionError(f"The public decoder did not reach {entry} (silent Python fallback rejected)")
            decoded[entry] = 2
            if compare_reference:
                with patch.object(native_rules, "native", None):
                    if native_value != owner.from_dict(positive):
                        raise AssertionError(f"Native decode differs for {entry}")
                    try:
                        owner.from_dict(invalid)
                    except ValueError as error:
                        if (type(error), str(error)) != native_error:
                            raise AssertionError(f"Reference decoding changed the diagnostic for {entry}")
                    else:
                        raise AssertionError("Reference decoding admitted an unknown field")
                reference_decoded[entry] = 2
    payload = {
        "native_library": library.__file__,
        "python_fallback_detected": False,
        "public_calls_verified": checked,
        "public_decoder_calls_verified": decoded,
        "metrics": metric_buckets(
            reference={
                "serializers_compared": reference_checked,
                "decoders_compared": reference_decoded,
            } if compare_reference else None,
            translation={
                "serializers_native_verified": checked,
                "decoders_native_verified": decoded,
            },
            admission=None,
            live_play=None,
        ),
    }
    report.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {sum(checked.values())} public serializer calls through {len(checked)} generated adapters")
    if decoded:
        print(f"Verified {sum(decoded.values())} public decoder calls and error outcomes through {len(decoded)} generated adapters")


def verify_standalone_wire(args):
    translation = None
    admission = None
    live_play = None
    with tempfile.TemporaryDirectory(prefix="np-wire-verify-") as scratch_dir:
        scratch = Path(scratch_dir)
        if args.check_project_dir:
            translation = verify_project_outputs(
                args.check_project_dir.resolve(strict=True),
                expect_diff=args.expect_diff,
            )
        elif args.np_project:
            if not args.np_project_input or not args.np_project_output:
                raise ValueError("--np-project requires --np-project-input and --np-project-output")
            translation = run_np_project(
                args.np_project.resolve(strict=True),
                [path.resolve(strict=True) for path in args.np_project_input],
                args.np_project_output.resolve(),
                schema_version=args.schema_version,
                profile=args.profile,
                threads=args.threads,
                output_format=args.project_format,
                diff_baseline=args.diff_baseline.resolve(strict=True) if args.diff_baseline else None,
                check_groups=True,
                scratch=scratch,
            )

        if args.np_native:
            if not args.pack:
                raise ValueError("--np-native requires --pack")
            native_bin = args.np_native.resolve(strict=True)
            pack = args.pack.resolve(strict=True)
            if args.deck:
                admission = run_admit_deck(
                    native_bin, pack, args.deck, review_profile=args.profile, scratch=scratch,
                )
            play = {}
            if args.replay_commands:
                play["replay"] = run_native_replay(
                    native_bin,
                    pack,
                    args.replay_commands.resolve(strict=True),
                    resume=args.resume.resolve(strict=True) if args.resume else None,
                    scratch=scratch,
                )
            if args.duel:
                play["duel"] = run_native_duel(
                    native_bin,
                    pack,
                    args.deck,
                    seed=args.seed,
                    life=args.life,
                    review_profile=args.profile,
                    scratch=scratch,
                )
            if play:
                live_play = play

    payload = {
        "mode": "standalone_wire_verification",
        "python_fallback_detected": False,
        "metrics": metric_buckets(
            reference=None,
            translation=translation,
            admission=admission,
            live_play=live_play,
        ),
    }
    args.report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Verified standalone Rust wire contracts. Report: {args.report}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--examples", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--decoder-examples", type=Path)
    parser.add_argument("--skip-reference-compare", action="store_true",
                        help="Verify native calls only without patching native=None for reference comparison")
    parser.add_argument("--check-project-dir", type=Path, help="Validate an existing np_project output directory")
    parser.add_argument("--expect-diff", action="store_true", help="Require diff.json when using --check-project-dir")
    parser.add_argument("--np-project", type=Path)
    parser.add_argument("--np-project-input", action="append", type=Path, default=[])
    parser.add_argument("--np-project-output", type=Path)
    parser.add_argument("--diff-baseline", type=Path)
    parser.add_argument("--project-format", choices=("json", "jsonl"), default="json")
    parser.add_argument("--schema-version", type=int, choices=range(1, 7), default=6)
    parser.add_argument("--profile", choices=("commander_review", "commander_duel", "traditional"), default="commander_review")
    parser.add_argument("--threads", type=int)
    parser.add_argument("--np-native", type=Path)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--deck", action="append", default=[])
    parser.add_argument("--replay-commands", type=Path)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--duel", action="store_true")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--life", type=int, choices=(20, 40), default=40)
    args = parser.parse_args()
    if args.check_project_dir or args.np_project or args.np_native:
        verify_standalone_wire(args)
    else:
        if not args.repo or not args.examples:
            parser.error("supply --repo and --examples, or use --check-project-dir/--np-project/--np-native")
        verify(
            args.repo,
            args.examples,
            args.report,
            args.decoder_examples,
            compare_reference=not args.skip_reference_compare,
        )
