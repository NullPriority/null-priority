"""Import successful, bounded Playwright observations without copying private traces."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

if __package__:
    from .tooling_io import read_json
else:
    _SCRIPTS_DIR = str(Path(__file__).resolve().parent)
    if _SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, _SCRIPTS_DIR)
    from tooling_io import read_json


def _specs(suites):
    for suite in suites:
        yield from suite.get("specs", ())
        yield from _specs(suite.get("suites", ()))


def _offer(annotation):
    value = json.loads(annotation["description"])
    fields = {"kind", "operation", "controls", "duplicate"}
    if annotation["type"] == "issued-action-v2":
        fields.add("submitted")
    if (not isinstance(value, dict) or set(value) != fields
            or type(value["duplicate"]) is not bool or not isinstance(value["controls"], list)
            or not isinstance(value.get("submitted", []), list)):
        raise ValueError("Unexpected issued-action annotation shape")
    keys = [value["kind"], *value["controls"], *value.get("submitted", [])]
    if value["operation"] is not None:
        keys.append(value["operation"])
    if any(not isinstance(key, str) or not re.fullmatch(r"[a-z][a-z0-9_.]{0,119}", key) for key in keys):
        raise ValueError("Unexpected action metadata")
    return value


def summarize(document, operations):
    """Only the final passing attempt of a clean test can supply evidence.

    A context operation can denote a presentation alias. Keep the decision kind,
    explicit operation and top-level control facets separate. A match does not
    certify a handler, a nested price option, or the full CardProgram.
    """
    if document.get("errors") or not isinstance(document.get("suites"), list):
        raise ValueError("Expected a Playwright JSON report without runner errors")
    observed = defaultdict(list)
    cases, excluded = [], 0
    for spec in _specs(document["suites"]):
        filename = str(spec.get("file", "")).replace("\\", "/").split("/")[-1]
        tags = {tag.removeprefix("@") for tag in spec.get("tags", [])}
        live = "interaction-live" in tags and re.fullmatch(r"interaction-[a-z-]+-live\.spec\.ts", filename)
        priority = filename == "current-turn-pass.spec.ts" and "playtest-yield" in tags
        if not (live or priority):
            continue
        for test in spec["tests"]:
            attempts = test.get("results", [])
            browser = test.get("projectName")
            if (test.get("status") != "expected" or test.get("expectedStatus") != "passed"
                    or browser not in {"chromium", "firefox"} or len(attempts) != 1
                    or attempts[0].get("status") != "passed" or attempts[0].get("errors")):
                excluded += 1
                continue
            annotations = attempts[0].get("annotations") or test.get("annotations", ())
            offers = [_offer(a) for a in annotations if a.get("type") in {"issued-action-v1", "issued-action-v2"}]
            if not offers:
                excluded += 1
                continue
            # Source line is useful for review without trusting report titles,
            # captured networks, command bodies or arbitrary attachment content.
            case = {"file": "web/tests/" + filename, "line": int(spec["line"]), "browser": browser}
            cases.append({**case, "offers": offers})
            for op in sorted({row["operation"] for row in offers
                              if row["kind"] == "semantic.choice" and row["operation"] in operations}):
                observed[op].append(case)
    return {
        "cases": cases, "excluded": excluded, "operations": dict(observed),
        "decisions": dict(Counter(row["kind"] for case in cases for row in case["offers"])),
        "controls": dict(Counter(control for case in cases for row in case["offers"] for control in row["controls"])),
        "submitted": dict(Counter(control for case in cases for row in case["offers"]
                                  for control in row.get("submitted", []))),
        "legacy_offers": sum("submitted" not in row for case in cases for row in case["offers"]),
    }


def join(paths: list[Path], rows):
    reports = [read_json(path, encoding="utf-8-sig") for path in paths]
    if any(report.get("errors") or not isinstance(report.get("suites"), list) for report in reports):
        raise ValueError("Expected Playwright JSON reports without runner errors")
    result = summarize({"suites": [suite for report in reports for suite in report["suites"]]}, rows)
    if not result["cases"]:
        raise ValueError("No clean, annotated interaction-live cases found")
    for op, cases in result["operations"].items():
        rows[op]["command_reach"] = "observed_context"
        rows[op]["observations"] = cases
    return result
