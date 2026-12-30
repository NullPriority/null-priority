"""Verify or compare immutable stock and native v3 frame records."""

import argparse
from hashlib import sha256
import json
from pathlib import Path


FILES = ("commands.jsonl", "events.jsonl", "opportunities.jsonl")
ORDER_KEYS = {"commands.jsonl": "sequence", "events.jsonl": "id", "opportunities.jsonl": "sequence"}


def require(condition, context):
    if not condition:
        raise ValueError(context)


def deserialize(blob):
    def exact_object(pairs):
        value = dict(pairs)
        require(len(value) == len(pairs), "Repeated key in v3 evidence")
        return value

    return json.loads(blob, object_pairs_hook=exact_object)


def sha(blob):
    return sha256(blob).hexdigest()


def read_manifest(path, expected):
    raw = path.read_bytes()
    require(sha(raw) == expected, f"Manifest bytes differ: {path}")
    manifest = deserialize(raw)
    require(isinstance(manifest["frames"], dict) and manifest["frames"], f"Missing actual frames in {path}")
    return manifest


def first_difference(left, right, location=""):
    if type(left) is not type(right):
        return location
    if isinstance(left, dict):
        if left.keys() != right.keys():
            return f"{location}/{sorted(left.keys() ^ right.keys())[0]}"
        because = ((key, left[key], right[key]) for key in sorted(left))
    elif isinstance(left, list):
        if len(left) != len(right):
            return f"{location}/#length"
        because = ((i, a, b) for i, (a, b) in enumerate(zip(left, right, strict=True)))
    else:
        return None if left == right else location
    for key, a, b in because:
        mismatch = first_difference(a, b, f"{location}/{key}")
        if mismatch is not None:
            return mismatch
    return None


def frame_row(manifest, label):
    metadata = manifest["frames"][label]
    directory = Path(metadata["directory"])
    require(directory.name == manifest["id"], f"{label}: game record identity differs")
    checkpoint = (directory / "checkpoint.json").read_bytes()
    checkpoint_sha = sha(checkpoint)
    require(checkpoint_sha == metadata["checkpoint_sha256"], f"{label}: source checkpoint digest differs")
    body = deserialize(checkpoint)
    require(type(body["schema_version"]) is int and body["schema_version"] == 3, f"{label}: expected Game Record v3")
    require(body["state"]["game_id"] == manifest["id"], f"{label}: authoritative game identity differs")
    material = {}
    digests = {}
    for filename in FILES:
        raw = (directory / filename).read_bytes()
        if "journal_sha256" in metadata:
            require(metadata["journal_sha256"][filename] == sha(raw), f"{label}: {filename} digest differs")
        digests[filename] = sha(raw)
        rows = [deserialize(line) for line in raw.splitlines()]
        sequence = [row[ORDER_KEYS[filename]] for row in rows]
        require(all(type(item) is int and item > 0 for item in sequence)
                and sequence == sorted(set(sequence)), f"{label}: repeated or out-of-order {filename} identity")
        material[filename] = rows
    commands = material["commands.jsonl"]
    require(commands and commands[-1]["after_state_hash"] == body["state_hash"], f"{label}: last command and checkpoint disagree")
    return body, material, {"checkpoint": checkpoint_sha, **digests}


def check_prefix(before, after, frame, side):
    if before is None:
        return
    last_body, previous_streams = before
    body, streams = after
    for file in FILES:
        previous, current = previous_streams[file], streams[file]
        require(current[:len(previous)] == previous, f"{side}/{frame}: historical {file} prefix was edited")
    old_commands, new_commands = previous_streams["commands.jsonl"], streams["commands.jsonl"]
    suffix = new_commands[len(old_commands):]
    require(len(suffix) == 1, f"{side}/{frame}: each frame must consume one actual command")
    require(suffix[0]["before_state_hash"] == last_body["state_hash"]
            and suffix[0]["after_state_hash"] == body["state_hash"], f"{side}/{frame}: accepted command hash chain differs")


def paired_frame(stock, native, label):
    state_match = first_difference(stock[0], native[0], "checkpoint")
    require(state_match is None, f"{label}: {state_match} differs")
    for file in FILES:
        left, right = stock[1][file], native[1][file]
        if file == "commands.jsonl":
            # The existing v3 test compares every command field except the
            # provider-specific issued capability identity; it never edits
            # either original record or the full historical prefix above.
            left, right = [[{k: v for k, v in row.items() if k != "capability_id"} for row in rows] for rows in (left, right)]
        mismatch = first_difference(left, right, file)
        require(mismatch is None, f"{label}: {mismatch} differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stock", type=Path, required=True)
    parser.add_argument("--stock-sha256", required=True)
    parser.add_argument("--stock-extension-sha256", required=True)
    parser.add_argument("--native", type=Path, help="Independently produced native frame manifest")
    parser.add_argument("--native-sha256")
    parser.add_argument("--frame", action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(len(args.frame) == len(set(args.frame)), "Each ordered frame must be unique")
    require(bool(args.native) == bool(args.native_sha256), "Native evidence requires its exact manifest SHA-256")
    stock = read_manifest(args.stock, args.stock_sha256)
    require(stock["stock_extension"] == args.stock_extension_sha256, "Unexpected original stock extension")
    native = None
    if args.native:
        require(args.native.resolve() != args.stock.resolve(), "A paired run requires separate evidence sources")
        native = read_manifest(args.native, args.native_sha256)
        require(stock["id"] == native["id"] and stock["source_pack_sha256"] == native["source_pack_sha256"],
                "The independent fixture identity or exact authoring artifact differs")
    before_stock = before_native = None
    comparisons = []
    for name in args.frame:
        left = frame_row(stock, name)
        check_prefix(before_stock, left[:2], name, "stock")
        row = {"frame": name, "stock_raw_file_sha256": left[2], "events": len(left[1]["events.jsonl"]),
               "commands": len(left[1]["commands.jsonl"]), "stock_authoritative_hash": left[0]["state_hash"]}
        if native is not None:
            right = frame_row(native, name)
            check_prefix(before_native, right[:2], name, "native")
            paired_frame(left, right, name)
            row["native_raw_file_sha256"] = right[2]
            row["paired_authoritative_hash_equal"] = True
            before_native = right[:2]
        comparisons.append(row)
        before_stock = left[:2]
    output = {"scope": "Paired v3 records and original journal ancestry" if native else "Stock evidence and original journal ancestry",
              "acknowledged_command_field_identity_difference": "capability_id" if native else None,
              "stock_manifest_sha256": args.stock_sha256, "native_manifest_sha256": args.native_sha256,
              "compared_frames": comparisons}
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(output, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
