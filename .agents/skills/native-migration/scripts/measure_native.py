"""Record a standalone np_native benchmark receipt from prebuilt inputs.

The subprocess makes all gameplay decisions. This optional measurement wrapper
provides an outer watchdog and records the input binaries and process outputs.
"""

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter


def inputs(path):
    with path.open("rb") as source:
        return {"name": path.name, "sha256": hashlib.file_digest(source, "sha256").hexdigest()}


def invoke(command, timeout):
    started = perf_counter()
    try:
        result = subprocess.run(command, capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as error:
        return {
            "status": "outer_timeout",
            "wall_s": perf_counter() - started,
            "stdout_bytes": len(error.stdout or b""),
            "stderr_bytes": len(error.stderr or b""),
        }, 3
    wall = perf_counter() - started
    try:
        report = json.loads(result.stdout)
    except (UnicodeError, json.JSONDecodeError):
        return {
            "status": "invalid_receipt",
            "wall_s": wall,
            "exit_code": result.returncode,
            "stderr": result.stderr.decode("utf-8", errors="replace")[:4096],
        }, 2
    return {
        "status": "runner_receipt",
        "wall_s": wall,
        "exit_code": result.returncode,
        "report": report,
    }, result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("runner", nargs=argparse.REMAINDER, help="play options after --")
    args = parser.parse_args()
    runner_options = args.runner[1:] if args.runner[:1] == ["--"] else args.runner
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.output.exists():
        parser.error("--output already exists")
    binary, artifact = args.binary.resolve(), args.artifact.resolve()
    receipt = {
        "version": 1,
        "binary": inputs(binary),
        "artifact": inputs(artifact),
        "runner_options": runner_options,
        "host": platform.platform(),
        "machine": platform.machine(),
        "timeout_s": args.timeout,
    }
    result, code = invoke(
        [str(binary), "play", "--artifact", str(artifact), *runner_options], args.timeout
    )
    receipt.update(result)
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(receipt, output, indent=2)
        output.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
