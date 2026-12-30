"""Verify a declared native runner through an exact local-only Linux case plan."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tarfile

import standalone_linux as verifier


NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*\Z")
NATURAL_FIELDS = {"outcome", "turn", "events", "revision", "accepted", "seed", "policy_seed"}
STAGES = {"normal", "traced"}
PROFILES = {"traditional", "commander_duel", "commander_review"}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def load(path):
    def unique(pairs):
        value = dict(pairs)
        require(len(value) == len(pairs), f"Repeated JSON key in {path}")
        return value

    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def save(path, body):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(body, output, indent=2, sort_keys=True)
        output.write("\n")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def docker(*arguments, context=None, check=True, timeout=45):
    prefix = ["docker", "--context", context] if context else ["docker"]
    return subprocess.run([*prefix, *map(str, arguments)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=check, timeout=timeout)


def validate_context(context):
    endpoint = json.loads(docker("context", "inspect", context).stdout)[0]["Endpoints"]["docker"]["Host"]
    require(endpoint == "npipe:////./pipe/dockerDesktopLinuxEngine" or endpoint.startswith("unix:///"),
            "Only a local Linux Docker context can receive the capsule")
    info = docker("info", "--format", "{{.OSType}}/{{.Architecture}}", context=context).stdout.strip()
    require(info in {"linux/x86_64", "linux/amd64"}, "The capsule requires a local x86-64 Linux engine")
    return endpoint


def input_path(root, name):
    require(isinstance(name, str) and NAME.fullmatch(name), f"Invalid fixture filename {name!r}")
    path = root / name
    require(path.is_file() and not path.is_symlink(), f"Expected local regular fixture {name}")
    return path


def read_reference(plan_dir, reference):
    path = input_path(plan_dir, reference["file"])
    data = path.read_bytes()
    require(sha256(data).hexdigest() == reference["sha256"], f"Reference changed: {path.name}")
    return data


def benchmark_budget(setup):
    for key in ("max_decisions", "max_ms"):
        require(type(setup[key]) is int and setup[key] > 0, f"Expected a positive exact {key}")
    require(type(setup["seed"]) is int and setup["seed"] >= 0 and type(setup["policy_seed"]) is int
            and setup["policy_seed"] >= 0, "Expected exact nonnegative seeds")


def registered_checkpoint_setup(case, pack, profile):
    setup = case["setup"]
    require(set(setup) == {"format", "registrations", "seed", "first", "life"}
            and setup["format"] == "constructed" and setup["life"] == 20
            and profile == "commander_review" and pack["schema_version"] == 5,
            "Unsupported fresh registered standalone setup")
    rows = pack["registered_decks"]
    eligible = {row["id"] for row in rows if row["scope"] == "constructed_private"}
    registrations = setup["registrations"]
    require(len({row["id"] for row in rows}) == len(rows) and isinstance(registrations, list)
            and len(registrations) == 2 and all(isinstance(identity, str) and identity in eligible
                                               for identity in registrations),
            "Expected two exact eligible Constructed registrations")
    require(type(setup["seed"]) is int and setup["seed"] >= 0
            and type(setup["first"]) is int and 0 <= setup["first"] < len(registrations),
            "Wrong fresh registration seed or first seat")
    arguments = ["--format", "constructed", "--seed", str(setup["seed"]),
                 "--first", str(setup["first"]), "--life", "20"]
    for identity in registrations:
        arguments.extend(["--registration", identity])
    return arguments


def prepare(plan, fixtures, plan_dir):
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 1, "Unknown standalone plan version")
    cases = plan["cases"]
    ids = [row["id"] for row in cases]
    require(ids and len(ids) == len(set(ids)) and all(NAME.fullmatch(name) for name in ids), "Case identifiers must be unique filenames")
    require(fixtures.is_dir() and not fixtures.is_symlink(), "Expected a real local scoped fixture root")
    actual = {path.name: verifier.sha(input_path(fixtures, path.name)) for path in fixtures.iterdir()}
    require(actual == plan["fixture_sha256"], "Runtime fixtures differ from the exact declared set")
    inputs, prepared = set(), []
    for case in cases:
        tag = case["kind"]
        pack_name = case["pack"]
        profile = case["review_profile"]
        require(profile in PROFILES, "Unknown review scope in a case")
        pack = load(input_path(fixtures, pack_name))
        pack_profile = pack["provenance"]["profile"]
        require(tag == "rejection" or pack_profile == profile, "Positive case artifact differs from its declared profile")
        inputs.add(pack_name)
        expected = case["expected_reply"]
        args = ["--artifact", f"/fixtures/{pack_name}"]
        reference = None
        if tag == "natural":
            setup = case["setup"]
            benchmark_budget(setup)
            formats = {"duel": 2, "pod": 4}
            require(setup["format"] in formats and len(setup["decks"]) == formats[setup["format"]], "Invalid real deck seating")
            require(type(setup["first"]) is int and 0 <= setup["first"] < len(setup["decks"]), "Invalid first seat")
            require(set(expected) == NATURAL_FIELDS, "Natural cases require the full stable outcome fields")
            require(expected["outcome"]["status"] in {"win", "draw"}, "The natural witness must complete a match")
            args = ["play", *args]
            if profile != "commander_review":
                args.extend(["--review-profile", profile])
            for option in ("format", "seed", "policy_seed", "first", "life", "policy", "max_decisions", "max_ms"):
                args.extend(["--" + option.replace("_", "-"), str(setup[option])])
            for deck in setup["decks"]:
                require(isinstance(deck, str) and deck, "Missing actual deck label")
                args.extend(["--deck", deck])
            args.extend(["--games", "1", "--jobs", "1"])
            timeout = max(45, setup["max_ms"] / 1000 + 15)
        elif tag in {"checkpoint", "rejection", "registered_checkpoint"}:
            args = ["checkpoint", *args]
            if tag == "registered_checkpoint":
                require("resume" not in case, "Fresh registration cannot resume")
                args.extend(registered_checkpoint_setup(case, pack, profile))
                start_revision = 0
            else:
                resume = case["resume"]
                inputs.add(resume)
                start = load(input_path(fixtures, resume))
                require(start["state"]["config"].get("review_profile", "commander_review") == profile,
                        "Resume profile differs from the immutable selected checkpoint")
                args.extend(["--resume", f"/fixtures/{resume}"])
                start_revision = start["state"]["revision"]
            commands = case.get("commands")
            if commands:
                inputs.add(commands)
                args.extend(["--commands", f"/fixtures/{commands}"])
            if tag in {"checkpoint", "registered_checkpoint"}:
                require((commands or tag == "registered_checkpoint") and expected["status"] == "saved",
                        "Fixed positive cases must supply accepted commands")
                tape = load(input_path(fixtures, commands)) if commands else []
                require(type(expected["accepted"]) is int and type(expected["revision"]) is int
                        and isinstance(tape, list) and expected["accepted"] == len(tape)
                        and expected["revision"] == start_revision + len(tape),
                        "Fixed acceptance count or revision is not pinned to the command tape")
                reference = read_reference(plan_dir, case["reference_snapshot"])
                if tag == "registered_checkpoint":
                    endpoint = json.loads(reference)
                    state = endpoint["state"]
                    setup = case["setup"]
                    require(endpoint["catalog_fingerprint"] == pack["fingerprint"]
                            and state["config"]["format"] == setup["format"]
                            and state["config"]["starting_life"] == setup["life"]
                            and state["config"].get("review_profile", "commander_review") == profile
                            and state["registration"]["seats"] == setup["registrations"]
                            and state["first_player"] == setup["first"] and state["rng"]["seed"] == setup["seed"]
                            and state["revision"] == expected["revision"],
                            "Fresh registration reference differs from proposed authoritative setup")
            else:
                require(expected["status"] in {"rejected", "artifact_rejected", "admission_rejected", "unsupported"}, "Invalid rejection expectation")
            args.extend(["--output", "/out/final.json"])
            timeout = 45
        else:
            raise ValueError(f"Unknown witness kind {tag!r}")
        require(all(name in actual for name in inputs), "A case names an unstaged fixture")
        prepared.append((case, args, reference, timeout))
    require(inputs == actual.keys(), "The runtime mount contains unused fixtures")
    return prepared


def approved_trace_files(tools, expected):
    files = {"audit/strace": tools / "strace", "lib/ld-musl-x86_64.so.1": tools / "ld-musl-x86_64.so.1"}
    files.update({f"lib/{path.name}": path for path in (tools / "lib").iterdir()})
    require(set(files) == {"audit/strace", *(f"lib/{name}" for name in verifier.TRACE_LIBRARY_NAMES)}
            and all(path.is_file() and not path.is_symlink() for path in files.values()), "Unexpected tracer members")
    require({name: verifier.sha(path) for name, path in files.items()} == expected, "Exact approved tracer files differ")


def image(verifier_root, binary, mode, tools, context, expected_members):
    target = verifier_root / f"{mode}.tar"
    receipt = verifier.runtime_root(target, binary, tools if mode == "traced" else None)
    with tarfile.open(target) as archive:
        members = archive.getmembers()
        require(len(members) == len({member.name for member in members})
                and all(member.isdir() or member.isfile() for member in members), "Unexpected scratch root archive member")
        require(sorted(member.name for member in members if member.isdir()) == receipt["directories"],
                "Scratch root directories changed")
        archived = {member.name: sha256(archive.extractfile(member).read()).hexdigest()
                    for member in members if member.isfile()}
    require(receipt["files"] == archived == expected_members, "Scratch root archive bytes differ from the pinned runtime")
    identity = docker("image", "import", "--platform", "linux/amd64", target, context=context).stdout.strip()
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", identity), "Unexpected local scratch image identity")
    checked = json.loads(docker("image", "inspect", identity, "--format", "{{json .}}", context=context).stdout)
    require((checked["Id"], checked["Os"], checked["Architecture"]) == (identity, "linux", "amd64"), "Scratch image differs")
    return {**receipt, "image_id": identity}


def execute(context, mode, scratch, image_id, case, args, timeout):
    output = scratch / case["id"] / mode
    output.mkdir(parents=True)
    read_only = scratch.parent / "fixtures"
    require(all("," not in str(path) for path in (output, read_only)), "Docker mount paths cannot contain commas")
    options = ["create", "--pull", "never", "--platform", "linux/amd64", "--network", "none", "--ipc", "none",
               "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true",
               "--pids-limit", "32", "--memory", "512m", "--cpus", "1", "--user", "65532:65532", "--env", "PATH=",
               "--mount", f"type=bind,source={read_only},target=/fixtures,readonly",
               "--mount", f"type=bind,source={output},target=/out"]
    if mode == "traced":
        argv = ["--entrypoint", "/audit/strace", image_id, "-ff", "-qq", "-e", "trace=%process,%network",
                "-o", "/out/trace", "/app/np_native", *args]
    else:
        argv = ["--entrypoint", "/app/np_native", image_id, *args]
    identity = docker(*options, *argv, context=context).stdout.strip()
    require(re.fullmatch(r"[a-f0-9]{64}", identity), "Missing uniquely identified local case container")
    try:
        inspected = json.loads(docker("inspect", identity, "--format", "{{json .}}", context=context).stdout)
        host, config = inspected["HostConfig"], inspected["Config"]
        mounts = {m["Destination"]: (m["Type"], m["RW"]) for m in inspected["Mounts"]}
        require(host["NetworkMode"] == "none" and host["IpcMode"] == "none" and host["PidMode"] != "host"
                and host["ReadonlyRootfs"] and not host["Privileged"] and host["CapDrop"] == ["ALL"]
                and "no-new-privileges=true" in host["SecurityOpt"] and config["User"] == "65532:65532"
                and (host["Memory"], host["NanoCpus"], host["PidsLimit"]) == (536870912, 1000000000, 32)
                and mounts == {"/fixtures": ("bind", False), "/out": ("bind", True)}
                and inspected["Image"] == image_id, f"Unexpected runtime isolation for {case['id']}")
        save(output / "checked-container.json", {"image": image_id, "mounts": mounts, "entrypoint": config["Entrypoint"],
             "command": config["Cmd"], "network": host["NetworkMode"], "ipc": host["IpcMode"],
             "pid_scope": host["PidMode"], "read_only": host["ReadonlyRootfs"], "user": config["User"],
             "privileged": host["Privileged"], "caps_dropped": host["CapDrop"], "security": host["SecurityOpt"]})
        launched = docker("start", "--attach", identity, context=context, check=False, timeout=timeout)
        (output / "stdout.json").write_text(launched.stdout, encoding="utf-8", newline="\n")
        (output / "stderr.log").write_text(launched.stderr, encoding="utf-8", newline="\n")
        state = json.loads(docker("inspect", "--format", "{{json .State}}", identity, context=context).stdout)
        expected_exit = 3 if case["kind"] == "rejection" else 0
        require(not state["Running"] and not state["OOMKilled"] and state["ExitCode"] == expected_exit,
                f"Wrong runtime completion for {case['id']} ({mode})")
        return output, load(output / "stdout.json")
    finally:
        docker("rm", "--force", identity, context=context, check=False, timeout=15)


def run_plan(plan_path, capsule, context, trace_tools):
    plan = load(plan_path)
    prepared = prepare(plan, capsule / "fixtures", plan_path.parent)
    endpoint = validate_context(context)
    binary, build = verifier.build_evidence(capsule / "stage-receipt.json", capsule / "build-out")
    require(build["source"]["commit"] == plan["source_commit"] and build["source"]["tree"] == plan["source_tree"]
            and build["lock_sha256"] == plan["lock_sha256"], "The built runner does not match the frozen plan")
    scratch = capsule / "proof-output"
    scratch.mkdir()
    trace_files = plan["trace_tool_files_sha256"]
    approved_trace_files(trace_tools, trace_files)
    executable = {"app/np_native": build["binary_sha256"]}
    images = {"normal": image(scratch, binary, "normal", trace_tools, context, executable),
              "traced": image(scratch, binary, "traced", trace_tools, context, {**executable, **trace_files})}
    results, rejected = {}, {}
    for case, args, reference, timeout in prepared:
        observed = {}
        for mode, receipt in images.items():
            observed[mode] = execute(context, mode, scratch, receipt["image_id"], case, args, timeout)
        normal, traced = observed["normal"], observed["traced"]
        expected = case["expected_reply"]
        if case["kind"] == "natural":
            require(all(len(data["attempts"]) == 1 for _, data in (normal, traced)), "Expected one audited and ordinary game")
            compared = [{field: data["attempts"][0][field] for field in NATURAL_FIELDS} for _, data in (normal, traced)]
        else:
            compared = [data for _, data in (normal, traced)]
        require(all(canonical(actual) == canonical(expected) for actual in compared),
                f"Exact stable/runtime failure output differs: {case['id']}")
        trace = verifier.trace_result(sorted(traced[0].glob("trace.*")))
        row = {"kind": case["kind"], "review_profile": case["review_profile"], "outcome": expected, "trace": trace}
        endpoints = [folder / "final.json" for folder, _ in (normal, traced)]
        if reference is not None:
            left, right = [path.read_bytes() for path in endpoints]
            require(left == right and canonical(load(endpoints[0])) == canonical(json.loads(reference)),
                    f"Controlled native snapshot differs: {case['id']}")
            row["snapshot_sha256"] = verifier.sha(endpoints[0])
            row["exact_reference_snapshot_bytes"] = left == reference
        if case["kind"] == "rejection":
            require(not any(path.exists() for path in endpoints), f"Rejected case wrote new state: {case['id']}")
            rejected[case["id"]] = row
        else:
            results[case["id"]] = row
    common = {"schema_version": 1, "source": build["source"], "binary_sha256": build["binary_sha256"], "result": "passed"}
    save(scratch / "native-boundary.json", {**common, "kind": "native-boundary", "selected_graph": build["selected_graph"],
         "linkage": build["linkage"], "build_target": build["build_target"], "manifest_sha256": build["manifest_sha256"],
         "lock_sha256": build["lock_sha256"], "strict_execution": {"result": "passed", "cases": sorted(results)}})
    save(scratch / "standalone-isolation.json", {**common, "kind": "standalone-isolation", "python_unavailable": True,
         "runtime_images": images, "docker_endpoint": endpoint, "cases": results, "rejected_controls": rejected,
         "plan_sha256": verifier.sha(plan_path), "fixture_sha256": plan["fixture_sha256"],
         "completed_scenarios": len(results), "natural_game_completions": sum(row["kind"] == "natural" for row in results.values()),
         "attempted_rules_fallbacks": 0})
    save(scratch / "native-semantic-bounded.json", {**common, "kind": "native-semantic", "cases": [
         {"id": name, "result": "passed", "coverage": "slice", "capability_ids": [], "profiles": [row["review_profile"]],
          "witness": row["outcome"]} for name, row in results.items()]})
    print(f"Verified {len(results)} exact isolated cases and {len(rejected)} rejected controls using {build['binary_sha256']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--capsule", type=Path, required=True)
    parser.add_argument("--context")
    parser.add_argument("--trace-tools", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()
    source = args.plan.resolve(strict=True)
    require(verifier.sha(source) == args.plan_sha256, "Standalone plan digest differs")
    capsule = args.capsule.resolve(strict=True)
    if args.validate_only:
        plan = load(source)
        cases = prepare(plan, capsule / "fixtures", source.parent)
        if args.trace_tools:
            approved_trace_files(args.trace_tools.resolve(strict=True), plan["trace_tool_files_sha256"])
        print(f"Validated {len(cases)} pinned case plans without starting the runtime")
        return
    if not args.context or args.trace_tools is None:
        parser.error("runtime verification requires an explicit local context and verified trace tools")
    run_plan(source, capsule, args.context, args.trace_tools.resolve(strict=True))


if __name__ == "__main__":
    main()
