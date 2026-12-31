"""Fast (<1s) static pre-commit lint for Null Priority card E2E tests.

Catches recurring first-pass defects seen across Waves 1-9 before consuming
High-tier review or test_slot.py time.

Usage:
    python lint_card_test.py tests/test_my_suite.py [more.py ...]
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "NP001_BOM",
        re.compile(r"^\ufeff"),
        "File starts with UTF-8 BOM; save UTF-8 without BOM.",
    ),
    (
        "NP002_CRLF",
        re.compile(r"\r\n"),
        "File contains CRLF line endings; normalize to LF.",
    ),
    (
        "NP003_SUMMONING_SICK_ATTR",
        re.compile(r"\.summoning_sick\b"),
        "CardInstance has no 'summoning_sick' slot; use acquired_control_turn_count = -1.",
    ),
    (
        "NP004_DAMAGE_MARKED_ATTR",
        re.compile(r"\.damage_marked\b"),
        "CardInstance uses 'marked_damage', not 'damage_marked'.",
    ),
    (
        "NP005_COMBAT_DAMAGE_EVENT_CODE",
        re.compile(r"""['"]effect\.damage['"].*damage_event|\[['"]damage_event['"]\]\s*\[['"]combat['"]\]"""),
        "Combat damage logs event.code == 'combat.damage' with flat dicts in event.details['damage_events'].",
    ),
    (
        "NP006_ACCEPTED_ACTION_GAME_ARG",
        re.compile(r"accepted_action\(\s*game\s*,"),
        "scenario.accepted_action expects TestCase 'self' as first arg, not CommanderSession 'game'.",
    ),
    (
        "NP007_PHASE_INDEX_4_MAIN",
        re.compile(r"phase_index\s*=\s*4\b.*precombat_main|precombat_main.*phase_index\s*=\s*4\b"),
        "TURN_STEPS[('precombat_main', 'main')] is index 3 (index 4 is beginning_combat).",
    ),
    (
        "NP008_STACK_ID_TARGET",
        re.compile(r"targets\s*=\s*\[\s*[^\]\n]*\.stack_id\b"),
        "Stack target validation matches item.ref, not item.stack_id.",
    ),
    (
        "NP009_PLAINS_SENTINEL",
        re.compile(r"""(?:sentinel|redact|private|assertNotIn)[^\n]{0,120}(?:Generic Bound Plains|00000000)"""),
        "Avoid 'Generic Bound Plains'/'00000000' in privacy sentinels (collides with Generic Bound Commander).",
    ),
    (
        "NP010_CONTINUOUS_EFFECT_APPEND",
        re.compile(r"\.continuous_effects\.append\("),
        "Do not inject continuous effects directly in tests; cast/activate via legal actions.",
    ),
    (
        "NP011_RAW_MANA_POOL_AFTER_CHECKPOINT",
        re.compile(r"prepare_checkpoint[\s\S]{0,600}\.mana_pool(?:\.update\(|\[[^\]]+\]\s*=)"),
        "Do not mutate mana_pool after prepare_checkpoint (breaks Game Record v3 replay); stage real lands before.",
    ),
    (
        "NP012_TOP_LEVEL_CAP_ID_IN_BINDING_BLOCKERS",
        re.compile(r"""(?!.*closure_untrusted)[^\n]*for\s+\w+\s+in\s+\w*bound?\w*\[['"]blockers['"]\]"""),
        "Top-level binding['blockers'] emits closure_untrusted/unresolved; check entry['capability_closure']['blockers'] for status:<cap_id>:blocked.",
    ),
    (
        "NP013_FRONT_TRUE_LIBRARY_TOP",
        re.compile(r"front\s*=\s*True"),
        "Verify library ordering: add(..., front=True) inserts at index 0 (BOTTOM); engine draws from library[-1].",
    ),
    (
        "NP014_SHARED_CARDS_LIST_ASSUMPTION",
        re.compile(r"""shared-card-records\.json[\s\S]{0,400}\bfor\s+\w+\s+in\s+\w+\[['"]cards['"]\]\s*:"""),
        "shared-card-records.json stores 'cards' as dict[str, dict]; iterate .values() if isinstance(..., dict).",
    ),
    (
        "NP015_UNREF_LOOP_ADD_LAND",
        re.compile(r"""for\s+_\s+in\s+range\(\s*[2-9]\d*\s*\)\s*:\s*\n\s*self\.add\([^)\n]*\)"""),
        "Looping self.add(...) without unique ref= collides on fixture:<name> object_id.",
    ),
    (
        "NP016_TEST_LOCAL_COMPILER_HOOK",
        re.compile(r"""\b(?:_hub_hooks|_hooked_\w+)\b|pending hub integration|patch\.object\(\s*(?:attack_event_results|linked_exile_return_shapes|resolution_effect_templates|source_protection_choice_shapes|[\w.]*(?:templates|shapes|compiler|registry))\b"""),
        "NEVER patch/supply missing compiler or rules behavior inside a test file; wire the real production owner directly.",
    ),
]


def lint_file(path: Path) -> list[str]:
    issues: list[str] = []
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")

    try:
        ast.parse(text, filename=str(path))
    except SyntaxError as exc:
        issues.append(f"{path}:{exc.lineno}: SYNTAX {exc.msg}")
        return issues

    for code, pattern, msg in RULES:
        for match in pattern.finditer(text):
            if code == "NP015_UNREF_LOOP_ADD_LAND" and "ref=" in match.group(0):
                continue
            if code == "NP012_TOP_LEVEL_CAP_ID_IN_BINDING_BLOCKERS":
                window = text[max(0, match.start() - 250) : match.end() + 80]
                if "closure_untrusted" in window:
                    continue
            lineno = text.count("\n", 0, match.start()) + 1
            issues.append(f"{path}:{lineno}: {code}: {msg}")
    return issues


def main(argv: list[str]) -> int:
    if not argv:
        print("Usage: python lint_card_test.py <file.py> ...", file=sys.stderr)
        return 2
    all_issues: list[str] = []
    for arg in argv:
        p = Path(arg)
        if not p.is_file():
            all_issues.append(f"{p}: FILE_NOT_FOUND")
            continue
        all_issues.extend(lint_file(p))
    if all_issues:
        print("\n".join(all_issues))
        return 1
    print(f"OK ({len(argv)} file(s), 0 issues)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
