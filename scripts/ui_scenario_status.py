"""Compare curated interaction evidence with a supplied, sanitized browser run.

Scenario links below are deliberately narrow. A shared family ID, a passing
test file or a control name can never establish an adversarial variant.
Only reviewed catalogue text and the bounded metadata from ui_command_evidence
are returned. Never read a raw browser trace or reproduce an answer.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
LIVE = "browser_server_verified"

# Reviewed test scopes for each seed. Exact test selectors are matched within
# a named file. These are partial witnesses, even when a test spans several
# boundaries. Other evidence for these families remains separately searchable.
SLICES = {
    "NP-FX-001": (("manifest", "preserves private faces through recovery"),),
    "NP-FX-002": (("roles", "Cataclysm keeps"), ("roles", "Tragic Arrogance keeps")),
    "NP-FX-003": (("mode", "cast the second mode twice"), ("copy", "retarget one copy")),
    "NP-FX-004": (("public-piles", "Fact or Fiction keeps both piles selectable"),),
    "NP-FX-005": (("search-outcomes", "Path to Exile"), ("search-outcomes", "Demonic Tutor"),
                  ("tests/test_ui_search_outcomes.py", "test_path_decline_find_none_and_empty_library")),
    "NP-FX-006": (("apnap", "Tempting Contract waits"), ("tests/test_ui_apnap.py", "test_all_accept")),
    "NP-FX-007": (),
    "NP-FX-008": (("voting", "keeps commitments private"), ("tests/test_interaction_results.py", "test_private_until_reveal")),
    "NP-FX-009": (("election", "the search controller may elect another Agent"),),
    "NP-FX-010": (("repeat", "reconnect after the first copy"),),
    "NP-FX-011": (("ignored", "keep the second 17"), ("random", "adjust a die with an issued option"),
                  ("tests/test_interaction_results.py", "test_modified_die_and_issued_followup"),
                  ("tests/test_interaction_results.py", "test_retained_die")),
    "NP-FX-012": (),  # A win-only receipt does not exercise a called or literal face.
    "NP-FX-013": (("voting", "planar ballots advance"), ("tests/test_interaction_results.py", "test_planar_tie")),
    "NP-FX-014": (),  # Vault 11 does not exercise the separate follow-up creature-selection sequence.
    "NP-FX-015": (("overflow", "keyboard search preserves the last issued identity among"),
                  ("web/tests/interaction-lab.spec.ts", "short keyboard overflow"),
                  ("web/tests/choice-rows.spec.ts", "quantity map keeps its exact total")),
    "NP-FX-016": (("random", "adjust a die with an issued option"), ("voting", "keeps commitments private"),
                  ("privacy", "companion windows respect"), ("web/tests/outcome-tray.spec.ts", "history fills")),
}


def _test_site(root, witness):
    """Return the test declaration's source line and whether its title is dynamic."""
    file = witness["file"]
    if not re.fullmatch(r"web/tests/[a-z0-9-]+\.spec\.ts", file):
        return None
    path = root / file
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    matches = [i for i, line in enumerate(lines) if witness["test"] in line]
    if len(matches) != 1:
        return None
    index = matches[0]
    # Some tests use a ternary or a per-scene title. The same source line can
    # correspond to different decisions, even in a single browser project.
    for start in range(index, max(-1, index - 3), -1):
        line = lines[start].strip()
        found = re.search(r"\btest\s*\(", line)
        if found and not line.startswith(("//", "/*", "*")):
            args = line[found.end():].lstrip()
            fixed = re.match(r"""(["'\x60])((?:\\.|(?!\1).)*)\1\s*,""", args)
            return start + 1, not (fixed and "${" not in fixed[2] and witness["test"] in fixed[2])
    return None


def _matches(scenario_id, witness):
    for owner, prefix in SLICES.get(scenario_id, ()):
        filename = owner if "/" in owner else f"web/tests/interaction-{owner}-live.spec.ts"
        if filename == witness["file"] and witness["test"].startswith(prefix):
            return True
    return False


def _safe_observations(browser, known_kinds):
    """Do not propagate reports, project-defined titles, raw offers or diagnostics."""
    observed = defaultdict(list)
    for case in (browser or {}).get("cases", ()):
        file, line, project = case.get("file"), case.get("line"), case.get("browser")
        if not (isinstance(file, str) and re.fullmatch(r"web/tests/[a-z0-9-]+\.spec\.ts", file)
                and type(line) is int and line > 0 and project in ("chromium", "firefox")):
            continue
        kinds = {offer["kind"] for offer in case.get("offers", ())
                 if isinstance(offer.get("kind"), str) and offer["kind"] in known_kinds}
        if kinds:
            observed[file, line].append((project, kinds))
    return observed


def report(catalogue, browser=None, *, root=ROOT):
    """Supply the catalogue and optional output from ui_command_evidence.join."""
    known_kinds = {kind for family in catalogue["families"] for kind in family["decisions"]}
    observed = _safe_observations(browser, known_kinds)
    witness_index = {}
    family_links = defaultdict(list)
    live_sites = defaultdict(list)
    dynamic = set()
    for index, witness in enumerate(catalogue["witnesses"]):
        key = f"witnesses/{index}"
        witness_index[key] = {k: witness[k] for k in ("file", "test", "scope", "status")}
        for family in witness["families"]:
            family_links[family].append(key)
        if witness["status"] == LIVE:
            site = _test_site(Path(root), witness)
            if site:
                line, parameterized = site
                witness_index[key]["line"] = line
                live_sites[witness["file"], line].append(key)
                if parameterized:
                    dynamic.add(key)

    for site, keys in live_sites.items():
        if site not in observed:
            continue
        for key in keys:
            item = witness_index[key]
            item["annotation"] = "shared_site" if len(keys) > 1 or key in dynamic else "matched_site"
            item["browsers"] = sorted({project for project, _ in observed[site]})
            item["observed_kinds"] = sorted(set().union(*(kinds for _, kinds in observed[site])))

    def evidence(keys):
        live = [key for key in keys if witness_index[key]["status"] == LIVE]
        return {
            "witnesses": keys,
            "live_witnesses": live,
            "matched_sites": [key for key in live if witness_index[key].get("annotation") == "matched_site"],
            "shared_sites": [key for key in live if witness_index[key].get("annotation") == "shared_site"],
        }

    families = {}
    decisions = defaultdict(list)
    for family in catalogue["families"]:
        name = family["id"]
        families[name] = {"declared_scope": family["scope"], "decisions": sorted(set(family["decisions"])),
                          **evidence(family_links[name])}
        for kind in families[name]["decisions"]:
            decisions[kind].append(name)
    by_kind = defaultdict(set)
    for site, cases in observed.items():
        for project, kinds in cases:
            for kind in kinds:
                by_kind[kind].add((*site, project))

    scenarios = {}
    for scenario in catalogue["scenarios"]:
        identifier = scenario["id"]
        ids = scenario["family_ids"]
        linked = [key for key, witness in witness_index.items() if _matches(identifier, witness)]
        boundaries = scenario["boundaries"]
        scenarios[identifier] = {
            "declared_status": scenario["status"], "declared_scope": scenario["scope"],
            "families": ids, "family_decisions": sorted({k for f in ids for k in families[f]["decisions"]}),
            "boundary_count": sum(map(len, boundaries.values())) if isinstance(boundaries, dict) else len(boundaries),
            "related_live_families": [f for f in ids if families[f]["live_witnesses"]],
            "reviewed_slice": evidence(linked),
            "link_reviewed": identifier in SLICES,
            "variant_coverage": "not_established",
        }

    missing = sorted(f for f, row in families.items() if not row["live_witnesses"])
    unobserved = sorted(set(decisions) - set(by_kind)) if browser is not None else None
    unmatched = sorted(key for key, row in witness_index.items()
                       if row["status"] == LIVE and "annotation" not in row)
    return {
        "counts": {
            "scenarios": len(scenarios), "families": len(families), "declared_decisions": len(decisions),
            "families_with_live_witness": len(families) - len(missing),
            "scenarios_with_live_slice": sum(bool(row["reviewed_slice"]["live_witnesses"])
                                             for row in scenarios.values()),
            "matched_live_sites": sum(w.get("annotation") == "matched_site" for w in witness_index.values()),
            "shared_live_witnesses": sum(w.get("annotation") == "shared_site" for w in witness_index.values()),
            "supplied_reports": browser is not None,
        },
        "scenarios": scenarios, "families": families, "witnesses": witness_index,
        "decisions": {k: {"related_families": sorted(v), "observed_sites_by_project": len(by_kind[k])}
                      for k, v in sorted(decisions.items())},
        "missing_live_families": missing, "unobserved_decisions": unobserved,
        "live_witnesses_without_matching_site": unmatched if browser is not None else None,
        "scenarios_without_matching_site": sorted(
            name for name, row in scenarios.items()
            if row["reviewed_slice"]["live_witnesses"]
            and not row["reviewed_slice"]["matched_sites"] and not row["reviewed_slice"]["shared_sites"]
        ) if browser is not None else None,
        "missing_live_slices": sorted(k for k, row in scenarios.items() if not row["reviewed_slice"]["live_witnesses"]),
        "unmatched_observation_sites": len(set(observed) - set(live_sites)),
        "notes": [
            "A live witness covers its curated test scope only. Family joins do not prove specific scenario variants.",
            "Reviewed slices are explicit links. Full boundary coverage requires independent per-variant evidence.",
            "Supplied runs are joined to current source locations. No revision identity is inferred from matching lines.",
            "Parameterized sites can cover multiple variants. Shared-site annotations cannot identify which one ran.",
            "A decision observed anywhere is counted once per project and source site, independently of family claims.",
        ],
    }
