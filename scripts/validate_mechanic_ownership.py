#!/usr/bin/env python3
"""Validate platform/mechanic-ownership.json against the live repository.

Checks:
1. Schema v2 required fields (`authoritative_source_note`, per-module metadata).
2. No dead/missing file paths in `actual_homes`, `current_path`, or `ownership`.
3. Every symbol in `current_symbols` exists in live `.rs` files (`current_path`
   or `actual_homes`), parsed directly from source (supports `const fn`,
   `async fn`, `unsafe fn`, `pub(...)`, `struct`, `enum`, `const`, `static`,
   `type`, `trait`, `mod`, and `macro_rules!`).
4. No duplicate owners:
   - unique `retired_source`
   - unique primary `(current_path, symbol)` claim across distinct entries
   - unique `(subdomain, mechanism)` claim across distinct entries
5. No newly numbered `w<digits>_*.rs` modules anywhere under `rust/`.
6. No forbidden keys or private evidence paths (`cards_total`, `oracle_id`,
   `artifacts/native-1230`).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

NUMBERED_MODULE_RE = re.compile(r"^w\d+_.*\.rs$")

CONST_FN_RE = re.compile(
    r"^(?:pub(?:\s*\([^)]*\))?\s+)?(?:unsafe\s+)?const\s+(?:async\s+)?(?:unsafe\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\b"
)
ITEM_RE = re.compile(
    r"^(?:pub(?:\s*\([^)]*\))?\s+)?"
    r"(?:(?:async|const|unsafe)\s+)*"
    r"(?:extern(?:\s+\"[^\"]*\")?\s+)?"
    r"(fn|struct|enum|const|static|type|trait|mod)\s+"
    r"([A-Za-z_][A-Za-z0-9_]*)\b"
)
MACRO_RE = re.compile(r"^macro_rules!\s+([A-Za-z_][A-Za-z0-9_]*)\b")
CFG_TEST_RE = re.compile(r"#\[\s*cfg\s*\([^)]*\btest\b[^)]*\)\s*\]")

FORBIDDEN_KEYS = {"cards_total", "oracle_id"}
FORBIDDEN_VALUE_SUBSTRINGS = ("artifacts/native-1230", "artifacts\\native-1230")
NULL_LAYER_VALUES = {"none", "n/a", ""}
REQUIRED_OWNERSHIP_LAYERS = ("schema", "lowering", "admission", "execution")


def extract_rust_symbols(text: str, *, include_tests: bool = True) -> set[str]:
    """Extract top-level (and optionally `#[cfg(test)] mod` top-level) Rust item names."""
    symbols: set[str] = set()
    brace_depth = 0
    pending_cfg_test = False
    test_brace_depth: int | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue

        if CFG_TEST_RE.search(line):
            pending_cfg_test = True
            if "{" not in line:
                continue

        in_test_mod = test_brace_depth is not None
        is_decl_level = (brace_depth == 0) or (
            include_tests
            and in_test_mod
            and test_brace_depth is not None
            and brace_depth == test_brace_depth
        )

        if is_decl_level and (include_tests or not (in_test_mod or pending_cfg_test)):
            m = CONST_FN_RE.match(line)
            if m:
                symbols.add(m.group(1))
            else:
                m_macro = MACRO_RE.match(line)
                if m_macro:
                    symbols.add(m_macro.group(1))
                else:
                    m2 = ITEM_RE.match(line)
                    if m2:
                        kind, name = m2.group(1), m2.group(2)
                        if not (kind == "const" and name in ("fn", "async", "unsafe")):
                            symbols.add(name)

        if pending_cfg_test and re.search(r"\bmod\s+[A-Za-z_][A-Za-z0-9_]*\s*\{", line):
            if line.count("{") > line.count("}"):
                test_brace_depth = brace_depth + 1
            pending_cfg_test = False
        elif pending_cfg_test and not CFG_TEST_RE.search(line):
            pending_cfg_test = False

        brace_depth += line.count("{") - line.count("}")
        if test_brace_depth is not None and brace_depth < test_brace_depth:
            test_brace_depth = None

    return symbols


def scan_forbidden(obj: Any, path: str, errors: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = k.lower()
            if kl in FORBIDDEN_KEYS:
                errors.append(f"forbidden key '{k}' at {path}.{k}")
            scan_forbidden(v, f"{path}.{k}", errors)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            scan_forbidden(item, f"{path}[{idx}]", errors)
    elif isinstance(obj, str):
        vl = obj.lower()
        for needle in FORBIDDEN_VALUE_SUBSTRINGS:
            if needle in vl:
                errors.append(f"forbidden private path reference '{needle}' at {path}")


def is_test_module(entry: dict[str, Any]) -> bool:
    disp = str(entry.get("disposition", "")).lower()
    retired = str(entry.get("retired_source", ""))
    return "test" in disp or "/tests/" in retired


def validate_repo(repo: Path) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    stats = {
        "modules": 0,
        "verified_symbols": 0,
        "checked_paths": 0,
    }

    index_path = repo / "platform" / "mechanic-ownership.json"
    if not index_path.is_file():
        return [f"missing index file: {index_path}"], stats

    try:
        data = json.loads(index_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid JSON in {index_path}: {exc}"], stats

    # Forbidden keys / private paths check
    scan_forbidden(data, "$", errors)

    # Top-level schema checks
    if data.get("schema_version") != 2:
        errors.append(f"expected schema_version 2, got {data.get('schema_version')!r}")

    note = data.get("authoritative_source_note")
    if not isinstance(note, str) or not note.strip():
        errors.append("missing or empty top-level authoritative_source_note")

    modules = data.get("modules")
    if not isinstance(modules, list) or not modules:
        errors.append("modules must be a non-empty list")
        return errors, stats

    stats["modules"] = len(modules)
    if data.get("retired_count") != len(modules):
        errors.append(
            f"retired_count ({data.get('retired_count')!r}) does not match len(modules) ({len(modules)})"
        )

    # Cache parsed symbols per file path
    symbol_cache: dict[str, set[str]] = {}

    def get_symbols(rel_path: str) -> set[str] | None:
        if rel_path in symbol_cache:
            return symbol_cache[rel_path]
        abs_path = repo / rel_path
        if not abs_path.is_file():
            return None
        parsed = extract_rust_symbols(abs_path.read_text(encoding="utf-8"))
        symbol_cache[rel_path] = parsed
        return parsed

    seen_retired: dict[str, int] = {}
    seen_primary_sym: dict[tuple[str, str], str] = {}
    seen_domain_mech: dict[tuple[str, str], str] = {}

    for idx, entry in enumerate(modules):
        if not isinstance(entry, dict):
            errors.append(f"modules[{idx}] must be an object")
            continue

        retired = entry.get("retired_source")
        if not isinstance(retired, str) or not retired.strip():
            errors.append(f"modules[{idx}] missing retired_source")
            continue

        # Duplicate retired_source
        if retired in seen_retired:
            errors.append(f"duplicate retired_source '{retired}' (indices {seen_retired[retired]} and {idx})")
        else:
            seen_retired[retired] = idx

        # actual_homes
        homes = entry.get("actual_homes")
        if not isinstance(homes, list) or not homes:
            errors.append(f"{retired}: actual_homes must be a non-empty list")
            homes = []

        home_symbols: set[str] = set()
        for home in homes:
            if not isinstance(home, str) or not home.strip():
                errors.append(f"{retired}: invalid path in actual_homes: {home!r}")
                continue
            stats["checked_paths"] += 1
            syms = get_symbols(home)
            if syms is None:
                errors.append(f"{retired}: dead path in actual_homes: {home}")
            else:
                home_symbols.update(syms)

        # current_path
        current_path = entry.get("current_path")
        if not isinstance(current_path, str) or not current_path.strip():
            errors.append(f"{retired}: missing current_path")
            current_path = ""
        else:
            stats["checked_paths"] += 1
            if not (repo / current_path).is_file():
                errors.append(f"{retired}: dead current_path: {current_path}")
            if homes and current_path not in homes:
                errors.append(f"{retired}: current_path '{current_path}' is not listed in actual_homes")

        # subdomain & mechanism uniqueness
        subdomain = entry.get("subdomain")
        mechanism = entry.get("mechanism")
        if not isinstance(subdomain, str) or not subdomain.strip():
            errors.append(f"{retired}: missing subdomain")
        if not isinstance(mechanism, str) or not mechanism.strip():
            errors.append(f"{retired}: missing mechanism")
        if isinstance(subdomain, str) and subdomain.strip() and isinstance(mechanism, str) and mechanism.strip():
            key = (subdomain, mechanism)
            if key in seen_domain_mech:
                errors.append(
                    f"duplicate owner (subdomain, mechanism)={key} for '{retired}' (already owned by '{seen_domain_mech[key]}')"
                )
            else:
                seen_domain_mech[key] = retired

        # current_symbols
        current_symbols = entry.get("current_symbols")
        if not isinstance(current_symbols, list):
            errors.append(f"{retired}: current_symbols must be a list")
            current_symbols = []
        elif not current_symbols and not is_test_module(entry):
            errors.append(f"{retired}: library module must have non-empty current_symbols")

        primary_symbols: set[str] = set()
        production_symbols: set[str] = set()
        if isinstance(current_path, str) and current_path:
            cp = repo / current_path
            if cp.is_file() and not is_test_module(entry):
                cp_text = cp.read_text(encoding="utf-8")
                primary_symbols = extract_rust_symbols(cp_text, include_tests=True)
                production_symbols = extract_rust_symbols(cp_text, include_tests=False)

        prod_matched = 0
        for sym in current_symbols:
            if not isinstance(sym, str) or not sym.strip():
                errors.append(f"{retired}: invalid symbol in current_symbols: {sym!r}")
                continue
            if sym not in home_symbols:
                errors.append(f"{retired}: missing symbol '{sym}' not found in actual_homes {homes}")
            elif current_path and not is_test_module(entry) and sym not in primary_symbols:
                errors.append(
                    f"{retired}: symbol '{sym}' is not defined in primary owner '{current_path}'"
                )
            else:
                stats["verified_symbols"] += 1
                if sym in production_symbols:
                    prod_matched += 1

            if current_path:
                primary_key = (current_path, sym)
                if primary_key in seen_primary_sym:
                    errors.append(
                        f"duplicate primary owner ({current_path}, {sym}) for '{retired}' "
                        f"(already owned by '{seen_primary_sym[primary_key]}')"
                    )
                else:
                    seen_primary_sym[primary_key] = retired

        if (
            current_path
            and not is_test_module(entry)
            and current_symbols
            and (repo / current_path).is_file()
            and prod_matched == 0
        ):
            errors.append(
                f"{retired}: non-test owner '{current_path}' must declare at least one "
                f"production symbol outside #[cfg(test)] (found only test/non-production "
                f"symbols: {current_symbols})"
            )

        # ownership layers
        ownership = entry.get("ownership")
        if not isinstance(ownership, dict):
            errors.append(f"{retired}: missing ownership object")
        else:
            for layer in REQUIRED_OWNERSHIP_LAYERS:
                if layer not in ownership:
                    errors.append(f"{retired}: ownership missing layer '{layer}'")
                    continue
                val = ownership[layer]
                if val is None:
                    continue
                if isinstance(val, str):
                    if val.strip().lower() in NULL_LAYER_VALUES:
                        continue
                    stats["checked_paths"] += 1
                    if not (repo / val).is_file():
                        errors.append(f"{retired}: dead path in ownership.{layer}: {val}")
                else:
                    errors.append(f"{retired}: ownership.{layer} must be a path string or null")

        # test_selector, permitted_dependencies, review_status
        ts = entry.get("test_selector")
        if not isinstance(ts, str) or not ts.strip():
            errors.append(f"{retired}: missing test_selector")
        deps = entry.get("permitted_dependencies")
        if not isinstance(deps, list) or not all(isinstance(d, str) and d.strip() for d in deps):
            errors.append(f"{retired}: permitted_dependencies must be a list of non-empty strings")
        status = entry.get("review_status")
        if not isinstance(status, str) or not status.strip():
            errors.append(f"{retired}: missing review_status")

    # Scan rust/ for newly numbered w<digits>_*.rs modules
    rust_dir = repo / "rust"
    if rust_dir.is_dir():
        for rs_file in sorted(rust_dir.rglob("*.rs")):
            if NUMBERED_MODULE_RE.match(rs_file.name):
                rel = rs_file.relative_to(repo).as_posix()
                errors.append(f"forbidden numbered module found: {rel}")

    return errors, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate platform/mechanic-ownership.json")
    parser.add_argument(
        "--repo",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (defaults to parent of scripts/)",
    )
    args = parser.parse_args(argv)
    errors, stats = validate_repo(args.repo.resolve())
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        print(
            f"FAILED: {len(errors)} error(s) across {stats['modules']} modules",
            file=sys.stderr,
        )
        return 1
    print(
        f"OK: {stats['modules']} modules, {stats['verified_symbols']} verified symbols, "
        f"{stats['checked_paths']} checked paths, 0 dead paths, 0 duplicate owners, "
        f"0 numbered wN_*.rs files, 0 forbidden keys"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
