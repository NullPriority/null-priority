"""Retrieve verified PR browser evidence for a single run without unpacking arbitrary ZIP paths."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile

REPO = "repos/NullPriority/null-priority"


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return "sha256:" + hashlib.file_digest(source, "sha256").hexdigest()


def collect(run: int, suite: str, output: Path) -> None:
    name = f"browser-results-{suite}-{run}"
    endpoint = f"{REPO}/actions/runs/{run}/artifacts?name={name}"
    candidates = json.loads(subprocess.check_output(["gh", "api", endpoint]))["artifacts"]
    matches = [item for item in candidates if item["name"] == name and not item["expired"]]
    if len(matches) != 1 or not matches[0].get("digest"):
        raise SystemExit(f"Expected one unexpired, digest-verified artifact for {name}")
    item = matches[0]
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"{name}-{int(item['id'])}.zip"
    if not archive.exists():
        partial = archive.with_suffix(".part")
        with partial.open("xb") as stream:
            subprocess.run(["gh", "api", f"{REPO}/actions/artifacts/{int(item['id'])}/zip"],
                           stdout=stream, check=True)
        if partial.stat().st_size != item["size_in_bytes"] or digest(partial) != item["digest"]:
            raise SystemExit("Browser evidence failed the size or digest check.")
        partial.rename(archive)
    if digest(archive) != item["digest"]:
        raise SystemExit("Cached evidence changed.")
    print(f"Verified {archive.name}")
    with zipfile.ZipFile(archive) as report:
        for file in report.infolist():
            hit = re.fullmatch(r"web/test-results/([A-Za-z0-9_-]+)/(error-context\.md|test-failed-\d+\.png|trace\.zip)", file.filename)
            if not hit:
                continue
            dest = output / hit[1] / hit[2]
            dest.parent.mkdir(exist_ok=True)
            if dest.is_symlink() or dest.parent.resolve() != output.resolve() / hit[1]:
                raise SystemExit("Expected a local evidence directory.")
            if not dest.exists():
                with report.open(file) as source, dest.open("xb") as target:
                    while data := source.read(1024 * 1024):
                        target.write(data)
            elif dest.stat().st_size != file.file_size:
                raise SystemExit(f"Existing file has an unexpected size: {dest.name}")
            print(f"{hit[1]}/{hit[2]} ({file.file_size} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=int)
    parser.add_argument("suite", choices=["rules", "lifecycle", "soak"])
    parser.add_argument("output", type=Path, help="Private evidence directory, outside the checkout")
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[4]):
        parser.error("Choose an evidence directory outside the checkout.")
    collect(args.run, args.suite, args.output)
