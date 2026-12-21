"""Read-only canonical Commander precon catalog backed by MTGJSON + Scryfall."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any
import uuid

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckLoader
from quorune.mtgjson_precons import (
    CanonicalPrecon,
    MtgjsonPreconError,
    ResolvedPrecon,
    build_scryfall_id_index,
    load_precon_cache,
    resolve_precon_cards,
)
from .deck_discovery import add_commander_art
from .deck_readiness import assess_deck, compact_deck_preflight, has_integrity_blocker, programs_ready
from .precon_commanders import alternate_commanders, select_precon_commander
from .store_errors import StoreNotFound

_WUBRG = ("W", "U", "B", "R", "G")
_VALID_READINESS = frozenset({"ready", "partial", "unsupported", "unresolved"})


@dataclass(frozen=True, slots=True)
class PreconEntry:
    resolved: ResolvedPrecon
    readiness_status: str
    readiness: dict[str, Any]
    format_issues: tuple[str, ...]
    total_cards: int
    commander_art: tuple[dict[str, str], ...] = ()
    alternate_printings: tuple[dict[str, str], ...] = ()

    @property
    def precon(self) -> CanonicalPrecon:
        return self.resolved.precon

    def summary(self) -> dict[str, Any]:
        precon = self.precon
        return {
            "id": precon.precon_id,
            "name": precon.name,
            "code": precon.code,
            "release_date": precon.release_date,
            "year": precon.year,
            "deck_type": precon.deck_type,
            "commanders": list(self.resolved.deck.commanders),
            **({"commander_art": [dict(item) for item in self.commander_art]} if self.commander_art else {}),
            **({"alternate_printings": [dict(item) for item in self.alternate_printings]} if self.alternate_printings else {}),
            "color_identity": list(self.resolved.color_identity),
            "total_cards": self.total_cards,
            "token_count": sum(1 for e in self.resolved.deck.entries if e.board == "tokens"),
            "readiness": {
                "status": self.readiness_status,
                "programs_ready": bool(self.readiness.get("programs_ready")),
                "playable": self.readiness_status == "ready",
                "fully_playable_cards": self.readiness.get("fully_playable_cards"),
                "partial_cards": self.readiness.get("partial_cards"),
                "unresolved_cards": self.readiness.get("unresolved_cards"),
                "affected_card_count": self.readiness.get("affected_card_count", 0),
                "data_integrity_issue": bool(self.readiness.get("data_integrity_issue")),
                "catalog_unresolved_count": len(self.resolved.unresolved_cards),
                "format_valid": not self.format_issues,
            },
            "source": {
                "provider": "mtgjson",
                "source_url": precon.source_url,
                "code": precon.code,
                "release_date": precon.release_date,
                "fetched_at": precon.fetched_at,
                **({"meta_version": precon.meta_version} if precon.meta_version else {}),
            },
            "immutable": True,
        }

    def detail(self) -> dict[str, Any]:
        precon = self.precon
        return {
            **self.summary(),
            "entries": [entry.to_dict() for entry in self.resolved.deck.entries],
            "unresolved_cards": list(self.resolved.unresolved_cards),
            "resolution_methods": dict(self.resolved.resolution_methods),
            "format_issues": list(self.format_issues),
            "preflight": deepcopy(self.readiness),
            "source": precon.provenance,
        }


def _compute_readiness(card_db: CardDatabase, resolved: ResolvedPrecon) -> tuple[str, dict[str, Any], tuple[str, ...]]:
    total_playable = sum(
        entry.quantity for entry in resolved.deck.entries if entry.board in {"commander", "mainboard", "companion"}
    )
    if resolved.unresolved_cards:
        unresolved_names = [row["name"] for row in resolved.unresolved_cards]
        affected = [
            {"name": row["name"], "reasons": ["Card is missing from the active Scryfall catalog"]}
            for row in resolved.unresolved_cards
        ]
        return (
            "unresolved",
            {
                "programs_ready": False,
                "card_rules_ready": False,
                "trusted_only_ready": False,
                "deck_review_eligible_possible": False,
                "fully_playable_cards": 0,
                "partial_cards": 0,
                "unresolved_cards": len(resolved.unresolved_cards),
                "oracle_residual_gate_pass": False,
                "data_integrity_issue": False,
                "data_integrity_blockers": [],
                "card_behavior_ready": False,
                "format_verification_pending": False,
                "problem_card_names": sorted(set(unresolved_names)),
                "affected_cards": affected[:40],
                "affected_card_count": len(affected),
                "total_cards": total_playable,
            },
            (),
        )

    loader = DeckLoader(card_db)
    try:
        format_issues = tuple(loader.validate_commander_deck(resolved.deck, check_legality=False))
    except (KeyError, ValueError) as exc:
        format_issues = (str(exc),)

    try:
        report = assess_deck(card_db, resolved.deck)
        preflight = compact_deck_preflight(report)
        ready = (
            not format_issues
            and programs_ready(report)
            and not has_integrity_blocker(report)
        )
    except (KeyError, ValueError, RuntimeError) as exc:
        preflight = {
            "programs_ready": False,
            "card_rules_ready": False,
            "trusted_only_ready": False,
            "deck_review_eligible_possible": False,
            "fully_playable_cards": 0,
            "partial_cards": 0,
            "unresolved_cards": total_playable,
            "oracle_residual_gate_pass": False,
            "data_integrity_issue": False,
            "data_integrity_blockers": [],
            "card_behavior_ready": False,
            "format_verification_pending": False,
            "problem_card_names": [],
            "affected_cards": [{"name": resolved.precon.name, "reasons": [str(exc)]}],
            "affected_card_count": 1,
        }
        ready = False

    if ready:
        status = "ready"
    elif (preflight.get("fully_playable_cards") or 0) > 0 and not has_integrity_blocker(preflight):
        status = "partial"
    else:
        status = "unsupported"
    return status, preflight, format_issues


def _parse_color_filter(raw_colors: str) -> tuple[bool, frozenset[str]]:
    tokens = [part.strip().upper() for part in raw_colors.split(",") if part.strip()]
    if not tokens:
        return False, frozenset()
    if "C" in tokens:
        return True, frozenset()
    return False, frozenset(c for c in tokens if c in _WUBRG)


def _is_collectors_edition(precon: CanonicalPrecon) -> bool:
    return "collector's edition" in (precon.name or "").casefold() or (precon.code or "").upper().endswith("CE")


def _precon_cardset_fingerprint(resolved: ResolvedPrecon, card_db: CardDatabase) -> tuple[tuple[str, str, int], ...]:
    # MTGJSON may split identical lands across several printings. Preserve
    # board and total copies, independent of how those rows were divided.
    items: Counter[tuple[str, str]] = Counter()
    for entry in resolved.deck.entries:
        if entry.board not in {"commander", "mainboard", "companion"}:
            continue
        try:
            oid = card_db.lookup(entry.name, fuzzy=False).oracle_id
        except KeyError:
            oid = f"name:{entry.name.casefold()}"
        items[entry.board, oid] += int(entry.quantity)
    return tuple(sorted((board, oid, count) for (board, oid), count in items.items()))


def _canonical_sort_key(precon: CanonicalPrecon) -> tuple[Any, ...]:
    is_ce = 1 if _is_collectors_edition(precon) else 0
    rel = precon.release_date or "9999-99-99"
    return (is_ce, rel, precon.code or "", precon.name.casefold(), precon.precon_id)


def _capability_registry_stamp() -> tuple[Any, ...]:
    rules_dir = Path(__file__).resolve().parents[1] / "quorune" / "rules"
    paths = [rules_dir / "capability-registry.json"]
    for sub in ("capability-registry-shards", "capability-evidence-shards"):
        folder = rules_dir / sub
        if folder.is_dir():
            paths.extend(sorted(folder.glob("*.json")))
    marks: list[tuple[str, int, int]] = []
    for path in paths:
        if path.is_file():
            st = path.stat()
            marks.append((path.name, st.st_mtime_ns, st.st_size))
    return tuple(marks)


def _groups(raw_precons: Iterable[CanonicalPrecon], card_db: CardDatabase) -> list[list[ResolvedPrecon]]:
    printing_index = build_scryfall_id_index(card_db)
    grouped: dict[tuple[tuple[str, str, int], ...], list[ResolvedPrecon]] = {}
    for precon in raw_precons:
        resolved = resolve_precon_cards(precon, card_db, scryfall_id_index=printing_index)
        fp = _precon_cardset_fingerprint(resolved, card_db)
        grouped.setdefault(fp, []).append(resolved)

    for group in grouped.values():
        group.sort(key=lambda item: _canonical_sort_key(item.precon))
    return list(grouped.values())


class PreconCatalog:
    """Thread-safe, read-only catalog of canonical MTGJSON Commander precons."""

    def __init__(self, cache_dir: str | Path, card_db: CardDatabase) -> None:
        self.cache_dir = Path(cache_dir)
        self._card_db = card_db
        self._lock = Lock()
        self._cache_stamp: tuple[Any, ...] | None = None
        self._entries: dict[str, PreconEntry] = {}
        self._ordered: tuple[PreconEntry, ...] = ()

    def set_card_database(self, card_db: CardDatabase) -> None:
        with self._lock:
            if self._card_db is not card_db:
                self._card_db = card_db
                self._cache_stamp = None

    def _current_stamp(self, card_db: CardDatabase) -> tuple[Any, ...]:
        catalog_path = self.cache_dir / "catalog.json"
        if catalog_path.is_file():
            stat = catalog_path.stat()
            catalog_mark: Any = (stat.st_mtime_ns, stat.st_size)
        else:
            catalog_mark = None
        try:
            meta = card_db.metadata()
            db_mark: Any = (
                meta.get("oracle_source_sha256"),
                meta.get("rulings_source_sha256"),
                meta.get("schema_version"),
            )
        except Exception:
            db_mark = id(card_db)
        return (catalog_mark, db_mark, _capability_registry_stamp())

    def _ensure_loaded(self) -> tuple[dict[str, PreconEntry], tuple[PreconEntry, ...]]:
        with self._lock:
            card_db = self._card_db
            stamp = self._current_stamp(card_db)
            if self._cache_stamp == stamp:
                return self._entries, self._ordered
            try:
                raw_precons = load_precon_cache(self.cache_dir)
            except MtgjsonPreconError:
                raw_precons = []
            from .precon_snapshot import read_snapshot

            snapshot = read_snapshot(self.cache_dir, card_db) if raw_precons else {}
            with card_db.pinned_reads():
                groups = _groups(raw_precons, card_db)
            entries: dict[str, PreconEntry] = {}
            ordered_list: list[PreconEntry] = []
            for group in groups:
                canonical = group[0]
                alternates = tuple(
                    {
                        "id": alt.precon.precon_id,
                        "code": alt.precon.code,
                        "name": alt.precon.name,
                        "release_date": alt.precon.release_date,
                    }
                    for alt in group[1:]
                )
                status, preflight, format_issues = (
                    snapshot.get(canonical.precon.precon_id) or _compute_readiness(card_db, canonical)
                )
                total = sum(
                    e.quantity for e in canonical.deck.entries if e.board in {"commander", "mainboard"}
                )
                art_carrier: dict[str, Any] = {"commanders": list(canonical.deck.commanders)}
                add_commander_art([art_carrier], card_db)
                commander_art = tuple(art_carrier.get("commander_art") or ())
                entry = PreconEntry(
                    resolved=canonical,
                    readiness_status=status,
                    readiness=preflight,
                    format_issues=format_issues,
                    total_cards=total,
                    commander_art=commander_art,
                    alternate_printings=alternates,
                )
                for member in group:
                    entries[member.precon.precon_id] = entry
                ordered_list.append(entry)
            ordered_list.sort(
                key=lambda item: (
                    item.precon.release_date or "",
                    item.precon.code or "",
                    item.precon.name.casefold(),
                ),
                reverse=True,
            )
            self._entries = entries
            self._ordered = tuple(ordered_list)
            self._cache_stamp = stamp
            return self._entries, self._ordered

    def invalidate(self) -> None:
        with self._lock:
            self._cache_stamp = None

    def list_precons(
        self,
        *,
        query: str = "",
        set_code: str = "",
        year: int | None = None,
        colors: str = "",
        readiness: str = "",
        facets: bool = False,
    ) -> dict[str, Any]:
        _, ordered = self._ensure_loaded()
        needle = query.strip().casefold()
        wanted_set = set_code.strip().upper()
        colorless_only, wanted_colors = _parse_color_filter(colors)
        wanted_readiness = readiness.strip().casefold()
        if wanted_readiness and wanted_readiness not in _VALID_READINESS:
            wanted_readiness = ""

        matches: list[dict[str, Any]] = []
        for entry in ordered:
            precon = entry.precon
            if wanted_set and precon.code.upper() != wanted_set:
                continue
            if year is not None and precon.year != year:
                continue
            if wanted_readiness and entry.readiness_status != wanted_readiness:
                continue
            entry_colors = frozenset(entry.resolved.color_identity)
            if colorless_only and entry_colors:
                continue
            if wanted_colors and not wanted_colors.issubset(entry_colors):
                continue
            if needle:
                haystack = " ".join(
                    [precon.name, precon.code, precon.release_date, *entry.resolved.deck.commanders]
                ).casefold()
                if not all(term in haystack for term in needle.split()):
                    continue
            matches.append(entry.summary())

        result: dict[str, Any] = {
            "precons": matches,
            "total": len(matches),
        }
        if facets:
            sets = sorted({entry.precon.code for entry in ordered if entry.precon.code})
            years = sorted({entry.precon.year for entry in ordered if entry.precon.year is not None}, reverse=True)
            counts: dict[str, int] = {"ready": 0, "partial": 0, "unsupported": 0, "unresolved": 0}
            for entry in ordered:
                counts[entry.readiness_status] = counts.get(entry.readiness_status, 0) + 1
            result["facets"] = {
                "sets": sets,
                "years": years,
                "readiness": counts,
            }
        return result

    def get_entry(self, precon_id: str) -> PreconEntry:
        entries, _ = self._ensure_loaded()
        entry = entries.get(precon_id)
        if entry is None:
            raise StoreNotFound("Commander precon not found")
        return entry

    def precon_detail(self, precon_id: str) -> dict[str, Any]:
        entry = self.get_entry(precon_id)
        detail = entry.detail()
        detail["alternate_commanders"] = (
            [] if entry.resolved.unresolved_cards else alternate_commanders(self._card_db, entry.resolved.deck)
        )
        return detail

    def deck_for_play(self, precon_id: str, commander: str | None = None) -> DeckDefinition:
        """Return an isolated deep copy for room submission; canonical precon stays immutable."""
        entry = self.get_entry(precon_id)
        if commander and entry.resolved.unresolved_cards:
            raise ValueError("Resolve missing cards before changing commanders")
        return select_precon_commander(self._card_db, entry.resolved.deck, commander)

    def clone_for_player(self, precon_id: str, *, name: str | None = None) -> DeckDefinition:
        """Fork a canonical precon into an editable personal deck with source provenance."""
        entry = self.get_entry(precon_id)
        cloned = deepcopy(entry.resolved.deck)
        requested_name = (name or "").strip()
        if requested_name:
            cloned.name = requested_name[:100]
        cloned.source = "browser-editor"
        metadata = dict(cloned.metadata)
        metadata.pop("immutable_precon", None)
        metadata.pop("format_legality", None)
        metadata["library_copy_id"] = uuid.uuid4().hex
        provenance = dict(entry.precon.provenance)
        provenance["copied_at"] = datetime.now(timezone.utc).isoformat()
        metadata["precon_source"] = provenance
        cloned.metadata = metadata
        return cloned

    def card_names(self, precon_id: str) -> Iterable[str]:
        entry = self.get_entry(precon_id)
        return dict.fromkeys(row.name for row in entry.resolved.deck.entries)
