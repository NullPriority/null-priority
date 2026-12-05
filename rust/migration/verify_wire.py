"""Confirm selected application serializers reach Rust and preserve Python wire values."""
import argparse
from importlib import import_module
import json
from pathlib import Path
import sys
from unittest.mock import patch


def same_wire(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return list(left) == list(right) and all(same_wire(left[key], right[key]) for key in left)
    if type(left) in (list, tuple):
        return len(left) == len(right) and all(same_wire(a, b) for a, b in zip(left, right))
    return left == right


def verify(repo, examples, report, decoder_examples=None):
    sys.path.insert(0, str(repo.resolve()))
    from quorune import native_rules

    library = native_rules.native
    if library is None:
        raise ValueError("Install the native rules extension before verifying its callers")
    checked = {}
    for record in json.loads(examples.read_bytes()):
        module_path, class_name = record["model"].rsplit(":", 1)
        module = import_module(module_path.removesuffix(".py").replace("/", "."))
        owner = getattr(module, class_name)
        export = record["export"]
        native = getattr(library, export)
        used = 0
        for row in record["rows"]:
            # The generator only supplies exact field types. Construction
            # invariants remain the separate Python and Rust validator tests.
            model = object.__new__(owner)
            for name, value in row.items():
                object.__setattr__(model, name, value)
            with patch.object(library, export, wraps=native) as invoked:
                result = model.to_dict()
            if invoked.call_count != 1:
                raise AssertionError(f"The public serializer did not reach {export}")
            with patch.object(native_rules, "native", None), patch.object(module, "_quorune_rules_native", None, create=True):
                reference = model.to_dict()
            if not same_wire(result, reference) or not same_wire(native(model), reference):
                raise AssertionError(f"Native wire value differs for {record['model']}")
            used += 1
        checked[record["model"]] = used
    decoded = {}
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
                raise AssertionError(f"The public decoder did not reach {entry}")
            with patch.object(native_rules, "native", None):
                if native_value != owner.from_dict(positive):
                    raise AssertionError(f"Native decode differs for {entry}")
                try:
                    owner.from_dict(invalid)
                except ValueError as error:
                    if (type(error), str(error)) != native_error:
                        raise AssertionError(f"Native fallback changed the diagnostic for {entry}")
                else:
                    raise AssertionError("Reference decoding admitted an unknown field")
            decoded[entry] = 2
    report.write_text(json.dumps({"native_library": library.__file__, "public_calls_verified": checked,
                                  "public_decoder_calls_verified": decoded},
                                 indent=2), encoding="utf-8")
    print(f"Verified {sum(checked.values())} public serializer calls through {len(checked)} generated adapters")
    if decoded:
        print(f"Verified {sum(decoded.values())} public decoder calls and error outcomes through {len(decoded)} generated adapters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--examples", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--decoder-examples", type=Path)
    args = parser.parse_args()
    verify(args.repo, args.examples, args.report, args.decoder_examples)
