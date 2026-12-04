"""Package exact generated Rust owners for normal Null Priority imports."""
import argparse
import ast
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import copyfile

from batch_object_functions import source_functions
from migration_inventory import git


_BOOTSTRAPS = {"quorune/__init__.py", "server/__init__.py"}


def read_json(path):
    return json.loads(path.read_bytes())


def file_sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verified_bundle(report_path, library, build_receipt):
    report = read_json(report_path)
    receipt = read_json(build_receipt)
    if file_sha(report_path) != receipt["candidate_report_sha256"]:
        raise ValueError("The Rust package requires an exact verified source report")
    if file_sha(library) != receipt["binary_sha256"]:
        raise ValueError("The Rust package library differs from its build receipt")
    return report, library, receipt["binary_sha256"]


def package(repo, reader, output, backend_report, backend_library, backend_receipt, selection, exclusions=(),
            reader_map=None, supplements=()):
    report, library, primary_hash = verified_bundle(backend_report, backend_library, backend_receipt)
    commit = report["source_commit"]
    revision = git(repo, "rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
    if revision != commit:
        raise ValueError("The Rust package requires an exact checkout baseline")
    bundles = [(report, library, primary_hash)]
    for receipt in supplements:
        supplemental = verified_bundle(receipt.parent / "object-function-report.json", receipt.parent / library.name, receipt)
        if supplemental[0]["source_commit"] != commit:
            raise ValueError("Supplemental Rust owners use a different baseline")
        bundles.append(supplemental)

    requested = None
    if selection is not None:
        evidence = read_json(selection)
        if evidence["source_commit"] != commit or not evidence["tests_passed"]:
            raise ValueError("The selection must describe passing tests on the exact baseline")
        requested = {row["function"] for row in evidence["witnesses"]}

    exclusions = set(exclusions)
    grouped = defaultdict(dict)
    held = {}
    symbols = set()
    for source_report, _, library_hash in bundles:
        for row in source_report["emitted"]:
            identity = row["function"]
            if requested is not None and identity not in requested:
                continue
            path, name = identity.split(":", 1)
            if identity in exclusions:
                held[identity] = "requires the Python implementation for this trial"
            elif not path.startswith(("quorune/", "server/")) or path in _BOOTSTRAPS:
                held[identity] = "outside normal package imports"
            elif row.get("generation_only_body"):
                held[identity] = "candidate body requires a separate runtime binding"
            elif row["ordered_dispatch"] or row["ordered_tag_dispatch"]:
                held[identity] = "requires its specialized native dispatcher"
            else:
                if row["symbol"] in symbols:
                    raise ValueError(f"A Rust owner is present in more than one bundle: {identity}")
                symbols.add(row["symbol"])
                grouped[path][name] = (row, library_hash)

    modules, selected = {}, {}
    for path, rows in grouped.items():
        # Package initializers are imported under their package names.
        module = path.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        source_path = Path(reader_map[module]) if reader_map is not None and module in reader_map else reader / path
        if not source_path.is_file():
            held.update({row["function"]: "module absent from reader" for row, _ in rows.values()})
            continue
        raw = source_path.read_bytes()
        lines = raw.decode("utf-8").splitlines()
        tree = ast.parse(raw, filename=path)
        definitions = defaultdict(list)
        for name, node in source_functions(tree, methods=True):
            if name in rows:
                definitions[name].append(node)
        functions = {}
        for name, (row, library_hash) in rows.items():
            matches = definitions[name]
            if len(matches) != 1:
                held[row["function"]] = "runtime definition is absent or ambiguous"
                continue
            node = matches[0]
            text = "\n".join(lines[node.lineno - 1:node.end_lineno])
            decorator = [item.id for item in node.decorator_list if isinstance(item, ast.Name)]
            expected = [row["descriptor"]] if row["descriptor"] else []
            if (not isinstance(node, ast.FunctionDef) or len(decorator) != len(node.decorator_list)
                    or decorator != expected or sha256(text.encode()).hexdigest() != row["source_sha256"]):
                held[row["function"]] = "runtime source differs from compiled function"
                continue
            functions[name] = [node.lineno, row["symbol"], row["parameters"]]
            if supplements:
                functions[name].append(library_hash)
            selected[row["function"]] = row["baseline_lines"]
        if functions:
            modules[module] = {"path": path, "source_sha256": sha256(raw).hexdigest(), "functions": functions}

    if not selected:
        raise ValueError("The selected reader has no exact generated owners")
    output.mkdir(parents=True, exist_ok=True)
    libraries = {}
    for _, original, digest in bundles:
        filename = f"{original.stem}-{digest[:12]}{original.suffix}" if supplements else original.name
        library = output / filename
        if not library.exists():
            copyfile(original, library)
        if file_sha(library) != digest:
            raise ValueError("A staged Rust library differs from the original build")
        libraries[digest] = filename
    manifest = {"format": 2, "source_commit": commit, "libraries": libraries, "modules": modules} if supplements else {
        "format": 1, "source_commit": commit, "library": library.name, "library_sha256": primary_hash, "modules": modules,
    }
    (output / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    status = {"source_commit": commit, "manifest_sha256": file_sha(output / "manifest.json"),
              "reader": str(reader), "selected": selected, "selected_baseline_lines": sum(selected.values()),
              "held": held, "held_counts": dict(Counter(held.values()))}
    (output / "package-receipt.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return {"functions": len(selected), "modules": len(modules), "baseline_lines": status["selected_baseline_lines"],
            "held": status["held_counts"], "manifest": str(output / "manifest.json")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--reader", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--backend-report", type=Path, required=True)
    parser.add_argument("--backend-library", type=Path, required=True)
    parser.add_argument("--backend-receipt", type=Path, required=True)
    parser.add_argument("--selection", type=Path)
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--reader-map", type=Path, help="Exact module overrides for a retained reader")
    parser.add_argument("--supplement-receipt", type=Path, action="append", default=[],
                        help="Add a verified supplemental Rust library from a disjoint scan")
    args = parser.parse_args()
    print(json.dumps(package(args.repo, args.reader.resolve(), args.output.resolve(), args.backend_report,
                             args.backend_library, args.backend_receipt, args.selection, args.exclude,
                             read_json(args.reader_map) if args.reader_map else None, args.supplement_receipt), indent=2))
