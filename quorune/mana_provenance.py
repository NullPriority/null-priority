from __future__ import annotations

"""Canonical provenance for mana whose source or spend restriction matters."""

from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, MutableMapping, Sequence

from .util import normalize_mana_bundle
from .printed_mana_cost_model import records_mana_origins
from .mana_restrictions import mana_spend_haste_lifetime, mana_spend_protects_spell
from .mana_spend_rules import (
    PAID_MANA_PROTECTION_FIELD, decode_source_bound_cast_mana,
    decode_mana_spend_rule, remember_paid_mana_haste,
)
from .rules.mana_pool_payment import ManaPoolAllocation, PoolManaUnit, unit_for_lot


MANA_PROVENANCE_KEY = "mana_provenance_v1"
RETAIN_RED_MANA_UNTIL_CLEANUP = "retain_red_mana_until_cleanup"
_RESTRICTED_MANA_KEY = "restricted_mana"
_COLORS = "WUBRGC"


class ManaProvenanceError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class ManaProvenanceLot:
    bundle: tuple[tuple[str, int], ...]
    snow: bool = False
    restriction: str | None = None
    retention: str | None = None
    treasure: bool = False
    source_ref: str | None = None
    producer_identity: tuple[str, str] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.bundle, tuple) or any(
            type(color) is not str
            or color not in _COLORS
            or type(amount) is not int
            or amount <= 0
            for color, amount in self.bundle
        ):
            raise ManaProvenanceError(
                "mana provenance lots require positive typed mana entries"
            )
        normalized = normalize_mana_bundle(dict(self.bundle))
        expected = tuple(
            (color, normalized[color])
            for color in _COLORS
            if normalized[color]
        )
        if expected != self.bundle or not expected:
            raise ManaProvenanceError(
                "mana provenance lots require a nonempty canonical bundle"
            )
        if type(self.snow) is not bool:
            raise ManaProvenanceError("mana provenance snow flag is invalid")
        if self.source_ref is not None and (
            type(self.source_ref) is not str
            or not self.source_ref
            or self.source_ref.strip() != self.source_ref
        ):
            raise ManaProvenanceError("mana source identity is invalid")
        if self.producer_identity is not None and (
            self.source_ref is None or type(self.producer_identity) is not tuple
            or len(self.producer_identity) != 2
            or any(type(part) is not str or not part or part.strip() != part
                   for part in self.producer_identity)
        ):
            raise ManaProvenanceError("invalid mana producer incarnation")
        if type(self.treasure) is not bool:
            raise ManaProvenanceError("Treasure mana provenance flag is invalid")
        if self.restriction is not None and (
            not isinstance(self.restriction, str)
            or not self.restriction.strip()
            or self.restriction != self.restriction.strip()
        ):
            raise ManaProvenanceError(
                "mana provenance restriction is invalid"
            )
        try:
            decode_source_bound_cast_mana(self.restriction)
            rule = decode_mana_spend_rule(self.restriction)
        except ValueError as exc:
            raise ManaProvenanceError(str(exc)) from exc
        if rule is not None and rule.is_template:
            raise ManaProvenanceError("A mana lot requires its production-bound choice")
        if self.retention not in {None, "end_of_combat", "end_of_turn", "indefinite"}:
            raise ManaProvenanceError("mana provenance retention is invalid")
        if (
            not self.snow
            and not self.treasure
            and self.source_ref is None
            and self.restriction is None
            and self.retention is None
        ):
            raise ManaProvenanceError(
                "ordinary unrestricted mana does not need a provenance lot"
            )

    @property
    def has_payment_traits(self) -> bool:
        return bool(self.snow or self.treasure or self.restriction or self.retention)

    @classmethod
    def create(
        cls,
        bundle: Mapping[str, int],
        *,
        snow: bool = False,
        restriction: str | None = None,
        retention: str | None = None,
        treasure: bool = False,
        source_ref: str | None = None,
        producer_identity: tuple[str, str] | None = None,
    ) -> "ManaProvenanceLot":
        normalized = normalize_mana_bundle(bundle)
        return cls(
            tuple(
                (color, normalized[color])
                for color in _COLORS
                if normalized[color]
            ),
            snow=snow,
            restriction=restriction,
            retention=retention,
            treasure=treasure,
            source_ref=source_ref,
            producer_identity=producer_identity,
        )

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ManaProvenanceLot":
        if not isinstance(value, Mapping) or set(value) - {"treasure", "source_ref", "producer_identity"} not in {
            frozenset({"bundle", "snow", "restriction"}),
            frozenset({"bundle", "snow", "restriction", "retention"}),
        } or "treasure" in value and value["treasure"] is not True:
            raise ManaProvenanceError("mana provenance lot fields are invalid")
        if "source_ref" in value and value["source_ref"] is None:
            raise ManaProvenanceError("missing mana source identity")
        if "producer_identity" in value and type(value["producer_identity"]) is not list:
            raise ManaProvenanceError("invalid mana producer wire shape")
        bundle = value["bundle"]
        if not isinstance(bundle, Mapping):
            raise ManaProvenanceError("mana provenance bundle must be an object")
        if any(
            type(color) is not str
            or color not in _COLORS
            or type(amount) is not int
            or amount <= 0
            for color, amount in bundle.items()
        ):
            raise ManaProvenanceError(
                "mana provenance bundle must be canonical positive mana"
            )
        return cls.create(
            bundle,
            snow=value["snow"],
            restriction=value["restriction"],
            retention=value.get("retention"),
            treasure=value.get("treasure", False),
            source_ref=value.get("source_ref"),
            producer_identity=tuple(value["producer_identity"]) if "producer_identity" in value else None,
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "bundle": dict(self.bundle),
            "snow": self.snow,
            "restriction": self.restriction,
        }
        if self.retention is not None:
            result["retention"] = self.retention
        if self.source_ref is not None:
            result["source_ref"] = self.source_ref
        if self.producer_identity is not None:
            result["producer_identity"] = list(self.producer_identity)
        if self.treasure:
            result["treasure"] = True
        return result


def _legacy_restricted_lots(stats: Mapping[str, Any]) -> tuple[ManaProvenanceLot, ...]:
    raw = stats.get(_RESTRICTED_MANA_KEY, {})
    if not isinstance(raw, Mapping):
        raise ManaProvenanceError("restricted mana must be an object")
    result = []
    if any(type(key) is not str or not key.strip() or key.strip() != key for key in raw):
        raise ManaProvenanceError("restricted mana requires canonical restriction keys")
    for restriction, bundle in sorted(raw.items()):
        if not isinstance(bundle, Mapping):
            raise ManaProvenanceError(
                "restricted mana bundles must be objects"
            )
        normalized = normalize_mana_bundle(bundle)
        if any(normalized.values()):
            result.append(
                ManaProvenanceLot.create(
                    normalized,
                    restriction=restriction,
                )
            )
    return tuple(result)


def mana_origin_lots(player: Any) -> tuple[ManaProvenanceLot, ...]:
    if MANA_PROVENANCE_KEY not in player.stats:
        lots = _legacy_restricted_lots(player.stats)
    else:
        raw = player.stats[MANA_PROVENANCE_KEY]
        if not isinstance(raw, list):
            raise ManaProvenanceError("mana provenance journal must be an array")
        lots = tuple(
            ManaProvenanceLot.from_dict(value)
            if isinstance(value, Mapping)
            else (_raise_lot_shape())
            for value in raw
        )
        if _restricted_summary(lots) != _restricted_summary(
            _legacy_restricted_lots(player.stats)
        ):
            raise ManaProvenanceError(
                "restricted-mana compatibility summary is stale"
            )
    totals = normalize_mana_bundle(None)
    for lot in lots:
        for color, amount in lot.bundle:
            totals[color] += amount
    pool = normalize_mana_bundle(player.mana_pool)
    if any(totals[color] > pool[color] for color in _COLORS):
        raise ManaProvenanceError(
            "mana provenance exceeds the authoritative mana pool"
        )
    return lots


def mana_provenance_lots(player: Any) -> tuple[ManaProvenanceLot, ...]:
    """Compatibility view for payment queries. Plain units remain fungible."""
    return tuple(lot for lot in mana_origin_lots(player) if lot.has_payment_traits)



def _raise_lot_shape() -> ManaProvenanceLot:
    raise ManaProvenanceError("mana provenance entries must be objects")


def _restricted_summary(
    lots: Sequence[ManaProvenanceLot],
) -> dict[str, dict[str, int]]:
    result: dict[str, dict[str, int]] = {}
    for lot in lots:
        if lot.restriction is None:
            continue
        bundle = result.setdefault(
            lot.restriction,
            normalize_mana_bundle(None),
        )
        for color, amount in lot.bundle:
            bundle[color] += amount
    return {
        restriction: {
            color: amount
            for color, amount in bundle.items()
            if amount
        }
        for restriction, bundle in result.items()
        if any(bundle.values())
    }


def _store_lots(player: Any, lots: Sequence[ManaProvenanceLot]) -> None:
    if lots:
        player.stats[MANA_PROVENANCE_KEY] = [lot.to_dict() for lot in lots]
    else:
        player.stats.pop(MANA_PROVENANCE_KEY, None)
    restricted = _restricted_summary(lots)
    if restricted:
        player.stats[_RESTRICTED_MANA_KEY] = restricted
    else:
        player.stats.pop(_RESTRICTED_MANA_KEY, None)


@dataclass(slots=True)
class PlanningManaPool:
    """Isolated pool used by the same provenance operations during planning."""

    mana_pool: dict[str, int]
    stats: dict[str, Any]

    @classmethod
    def capture(cls, player):
        snapshot = cls(normalize_mana_bundle(player.mana_pool), {})
        _store_lots(snapshot, mana_origin_lots(player))
        return snapshot


def add_mana(
    player: Any,
    bundle: Mapping[str, int],
    *,
    snow: bool = False,
    restriction: str | None = None,
    retention: str | None = None,
    treasure: bool = False,
    source_ref: str | None = None,
    producer_identity: tuple[str, str] | None = None,
) -> None:
    normalized = normalize_mana_bundle(bundle)
    if not any(normalized.values()):
        return
    lots = list(mana_origin_lots(player))
    pool = normalize_mana_bundle(player.mana_pool)
    for color in _COLORS:
        pool[color] += normalized[color]
    if snow or restriction is not None or retention is not None or treasure or source_ref is not None or producer_identity is not None:
        lot = ManaProvenanceLot.create(
            normalized,
            snow=snow,
            restriction=restriction,
            retention=retention,
            treasure=treasure,
            source_ref=source_ref,
            producer_identity=producer_identity,
        )
        if lots and replace(lots[-1], bundle=lot.bundle) == lot:
            merged = normalize_mana_bundle(dict(lots[-1].bundle))
            for color, amount in lot.bundle:
                merged[color] += amount
            lots[-1] = replace(
                lot, bundle=tuple((c, merged[c]) for c in _COLORS if merged[c])
            )
        else:
            lots.append(lot)
    player.mana_pool = pool
    _store_lots(player, lots)


def append_mana_lots(
    player: Any,
    entries: Sequence[tuple[Mapping[str, int], Mapping[str, Any]]],
) -> None:
    """Batch-credit mana pool and provenance lots in one load/store pass."""
    if not entries:
        return
    lots = list(mana_origin_lots(player))
    pool = normalize_mana_bundle(player.mana_pool)
    changed = False
    for bundle, traits in entries:
        normalized = normalize_mana_bundle(bundle)
        if not any(normalized.values()):
            continue
        changed = True
        for color in _COLORS:
            pool[color] += normalized[color]
        snow = bool(traits.get("snow", False))
        restriction = traits.get("restriction")
        retention = traits.get("retention")
        treasure = bool(traits.get("treasure", False))
        source_ref = traits.get("source_ref")
        producer_identity = traits.get("producer_identity")
        if (
            snow
            or restriction is not None
            or retention is not None
            or treasure
            or source_ref is not None
            or producer_identity is not None
        ):
            lot = ManaProvenanceLot.create(
                normalized,
                snow=snow,
                restriction=restriction,
                retention=retention,
                treasure=treasure,
                source_ref=source_ref,
                producer_identity=producer_identity,
            )
            if lots and replace(lots[-1], bundle=lot.bundle) == lot:
                merged = normalize_mana_bundle(dict(lots[-1].bundle))
                for color, amount in lot.bundle:
                    merged[color] += amount
                lots[-1] = replace(
                    lot, bundle=tuple((c, merged[c]) for c in _COLORS if merged[c])
                )
            else:
                lots.append(lot)
    if changed:
        player.mana_pool = pool
        _store_lots(player, lots)


def mark_existing_mana_restricted(
    player: Any,
    restriction: str,
    bundle: Mapping[str, int],
) -> None:
    normalized = normalize_mana_bundle(bundle)
    if not any(normalized.values()):
        return
    # Previously source-only units were untracked and eligible for this
    # annotation. Keep their producer even when restricting a partial lot.
    updated = []
    untracked = normalize_mana_bundle(player.mana_pool)
    for lot in mana_origin_lots(player):
        for color, amount in lot.bundle:
            untracked[color] -= amount
        if lot.has_payment_traits:
            updated.append(lot)
            continue
        restricted, remaining = [], []
        for color, amount in lot.bundle:
            used = min(amount, normalized[color])
            normalized[color] -= used
            if used:
                restricted.append((color, used))
            if amount > used:
                remaining.append((color, amount - used))
        if restricted:
            updated.append(replace(lot, bundle=tuple(restricted), restriction=restriction))
        if remaining:
            updated.append(replace(lot, bundle=tuple(remaining)))
    if any(normalized[color] > untracked[color] for color in _COLORS):
        raise ManaProvenanceError("restricted mana exceeds untracked authoritative mana")
    if any(normalized.values()):
        updated.append(ManaProvenanceLot.create(normalized, restriction=restriction))
    _store_lots(player, updated)


def restricted_mana(player: Any) -> dict[str, dict[str, int]]:
    return {
        restriction: normalize_mana_bundle(bundle)
        for restriction, bundle in _restricted_summary(
            mana_provenance_lots(player)
        ).items()
    }


def spendable_mana_pool(
    player: Any,
    *,
    restriction_allows: Callable[[str, str | None], bool],
    spend_context: str | None,
) -> dict[str, int]:
    pool = normalize_mana_bundle(player.mana_pool)
    for lot in mana_provenance_lots(player):
        if lot.restriction is None or restriction_allows(
            lot.restriction,
            spend_context,
        ):
            continue
        for color, amount in lot.bundle:
            pool[color] -= amount
    if any(pool[color] < 0 for color in _COLORS):
        raise ManaProvenanceError("spendable mana pool is inconsistent")
    return pool


def snow_mana_pool(
    player: Any,
    *,
    restriction_allows: Callable[[str, str | None], bool],
    spend_context: str | None,
) -> dict[str, int]:
    result = normalize_mana_bundle(None)
    for lot in mana_provenance_lots(player):
        if not lot.snow or (
            lot.restriction is not None
            and not restriction_allows(lot.restriction, spend_context)
        ):
            continue
        for color, amount in lot.bundle:
            result[color] += amount
    return result


def _spend_allocated_pool_mana(
    player: Any,
    allocation: ManaPoolAllocation,
    total_spent: Mapping[str, int],
    snow_spent: Mapping[str, int],
    restriction_allows: Callable[[str, str | None], bool],
    spend_context: str | None,
) -> None:
    allocation.require_available(player, restriction_allows, spend_context)
    total, snow = allocation.bundles()
    if total != total_spent or any(snow_spent[color] > snow[color] for color in _COLORS):
        raise ManaProvenanceError("The selected mana does not match the validated payment")
    pending = dict(allocation.units)
    remaining_lots = []
    for lot in mana_origin_lots(player):
        bundle = []
        for color, amount in lot.bundle:
            unit = unit_for_lot(color, lot)
            requested = pending.get(unit, 0)
            used = min(requested, amount)
            if used:
                pending[unit] = requested - used
            if amount > used:
                bundle.append((color, amount - used))
        if bundle:
            remaining_lots.append(replace(lot, bundle=tuple(bundle)))
    pool = normalize_mana_bundle(player.mana_pool)
    player.mana_pool = {color: pool[color] - total[color] for color in _COLORS}
    _store_lots(player, remaining_lots)


def spend_mana(
    player: Any,
    spent: Mapping[str, int],
    *,
    snow_payment: Mapping[str, int] | None,
    restriction_allows: Callable[[str, str | None], bool],
    spend_context: str | None,
    pool_allocation: ManaPoolAllocation | None = None,
) -> ManaPoolAllocation:
    total_spent = normalize_mana_bundle(spent)
    snow_spent = normalize_mana_bundle(snow_payment)
    if any(
        snow_spent[color] > total_spent[color]
        for color in _COLORS
    ):
        raise ManaProvenanceError(
            "snow payment exceeds the selected mana payment"
        )
    if pool_allocation is not None:
        _spend_allocated_pool_mana(
            player, pool_allocation, total_spent, snow_spent, restriction_allows, spend_context,
        )
        return pool_allocation
    lots = [
        (lot, normalize_mana_bundle(dict(lot.bundle)))
        for lot in mana_origin_lots(player)
    ]
    consumed: Counter[PoolManaUnit] = Counter()
    pool = normalize_mana_bundle(player.mana_pool)
    untracked = {
        color: pool[color] - sum(bundle[color] for _, bundle in lots)
        for color in _COLORS
    }
    if any(amount < 0 for amount in untracked.values()):
        raise ManaProvenanceError(
            "mana provenance exceeds the authoritative pool"
        )

    # Preserve the historical payment preference without reordering the
    # surviving journal when a payment uses another color.
    priority = sorted(lots, key=lambda pair: not pair[0].has_payment_traits)

    def eligible(lot: ManaProvenanceLot) -> bool:
        return lot.restriction is None or restriction_allows(lot.restriction, spend_context)

    def consume(
        color: str,
        amount: int,
        *,
        snow: bool,
        retained: bool,
    ) -> int:
        remaining = amount
        for lot, bundle in priority:
            if remaining <= 0:
                break
            if (
                lot.snow is not snow
                or (lot.retention is not None) is not retained
                or not eligible(lot)
            ):
                continue
            use = min(remaining, bundle[color])
            if use:
                consumed[unit_for_lot(color, lot)] += use
                bundle[color] -= use
                remaining -= use
        return amount - remaining

    for color in _COLORS:
        required_snow = snow_spent[color]
        paid_snow = consume(
            color,
            required_snow,
            snow=True,
            retained=False,
        )
        paid_snow += consume(
            color,
            required_snow - paid_snow,
            snow=True,
            retained=True,
        )
        if paid_snow != required_snow:
            raise ManaProvenanceError(
                "selected snow payment is not available"
            )
        remaining = total_spent[color] - required_snow
        used_nonsnow = consume(
            color,
            remaining,
            snow=False,
            retained=False,
        )
        remaining -= used_nonsnow
        use_untracked = min(remaining, untracked[color])
        if use_untracked:
            consumed[PoolManaUnit(color)] += use_untracked
            remaining -= use_untracked
        if remaining:
            used_retained = consume(
                color,
                remaining,
                snow=False,
                retained=True,
            )
            remaining -= used_retained
        if remaining:
            used_snow = consume(
                color,
                remaining,
                snow=True,
                retained=False,
            )
            remaining -= used_snow
        if remaining:
            used_retained_snow = consume(
                color,
                remaining,
                snow=True,
                retained=True,
            )
            remaining -= used_retained_snow
        if remaining:
            raise ManaProvenanceError(
                "mana payment exceeds eligible provenance"
            )
        pool[color] -= total_spent[color]
        if pool[color] < 0:
            raise ManaProvenanceError(
                "mana payment exceeds the authoritative pool"
            )
    remaining_lots = [
        replace(lot, bundle=tuple((color, bundle[color]) for color in _COLORS if bundle[color]))
        for lot, bundle in lots
        if any(bundle.values())
    ]
    allocation = ManaPoolAllocation(tuple(consumed.items()))
    player.mana_pool = pool
    _store_lots(player, remaining_lots)
    return allocation


def clear_mana_provenance(stats: MutableMapping[str, Any]) -> None:
    stats.pop(MANA_PROVENANCE_KEY, None)
    stats.pop(_RESTRICTED_MANA_KEY, None)


def undo_production_balance(
    player: Any, source_ref: str, bundle: Mapping[str, int],
) -> PlanningManaPool | None:
    """Preview reversing the latest ordinary production without paying a cost.

    Different producers share public payment keys. An undo must nevertheless
    remove the exact last producer, leaving even eligible earlier riders intact.
    """
    lots = mana_origin_lots(player)
    pool = normalize_mana_bundle(player.mana_pool)
    requested = normalize_mana_bundle(bundle)
    if any(requested.values()):
        if not lots or lots[-1].source_ref != source_ref or lots[-1].has_payment_traits:
            return None
        last = lots[-1]
        remaining = normalize_mana_bundle(dict(last.bundle))
        for color, count in requested.items():
            if count > remaining[color]:
                return None
            remaining[color] -= count
            pool[color] -= count
        lots = lots[:-1]
        if any(remaining.values()):
            lots += (ManaProvenanceLot.create(remaining, source_ref=source_ref),)
    result = PlanningManaPool(pool, {})
    _store_lots(result, lots)
    return result


def reverse_mana_production(player: Any, source_ref: str, bundle: Mapping[str, int]) -> None:
    result = undo_production_balance(player, source_ref, bundle)
    if result is None:
        raise ManaProvenanceError("Mana production is no longer reversible")
    lots = mana_origin_lots(result)
    player.mana_pool = result.mana_pool
    _store_lots(player, lots)


def diff_consumed_lots(
    before: Sequence[ManaProvenanceLot],
    after: Sequence[ManaProvenanceLot],
) -> tuple[dict[str, Any], ...]:
    """Compute exact provenance lots consumed between `before` and `after`."""
    rem: dict[tuple, dict[str, int]] = {}
    order: list[tuple] = []
    meta: dict[tuple, ManaProvenanceLot] = {}
    for lot in before:
        key = (lot.snow, lot.restriction, lot.retention, lot.treasure, lot.source_ref, lot.producer_identity)
        if key not in rem:
            rem[key] = normalize_mana_bundle(None)
            order.append(key)
            meta[key] = lot
        for color, amt in lot.bundle:
            rem[key][color] += amt
    for lot in after:
        key = (lot.snow, lot.restriction, lot.retention, lot.treasure, lot.source_ref, lot.producer_identity)
        if key in rem:
            for color, amt in lot.bundle:
                rem[key][color] -= amt
    consumed: list[dict[str, Any]] = []
    for key in order:
        positive = {c: v for c, v in rem[key].items() if v > 0}
        if positive:
            template = meta[key]
            consumed.append(
                replace(
                    template,
                    bundle=tuple((c, positive[c]) for c in _COLORS if positive.get(c)),
                ).to_dict()
            )
    return tuple(consumed)


def _lots_match_traits(
    lot: ManaProvenanceLot,
    *,
    snow: bool,
    treasure: bool,
    restriction: str | None,
) -> bool:
    return (
        lot.snow == snow
        and lot.treasure == treasure
        and lot.restriction == restriction
        and lot.retention is None
    )


def undo_chain_balance(
    player: Any,
    source_ref: str,
    bundle: Mapping[str, int],
    *,
    spent_allocation: tuple[tuple[str, int], ...] = (),
    spent_lots: tuple[Mapping[str, Any], ...] = (),
    produced_snow: bool = False,
    produced_treasure: bool = False,
    produced_restriction: str | None = None,
    source_order: tuple[str, ...] = (),
) -> PlanningManaPool | None:
    """Preview CR 734.1 v2 chain reversal (removing produced lot and restoring spent lots)."""
    lots = list(mana_origin_lots(player))
    pool = normalize_mana_bundle(player.mana_pool)
    requested = normalize_mana_bundle(bundle)
    if any(requested.values()):
        if (
            not lots
            or lots[-1].source_ref != source_ref
            or not _lots_match_traits(
                lots[-1],
                snow=produced_snow,
                treasure=produced_treasure,
                restriction=produced_restriction,
            )
        ):
            return None
        last = lots[-1]
        remaining = normalize_mana_bundle(dict(last.bundle))
        for color, count in requested.items():
            if count > remaining[color]:
                return None
            remaining[color] -= count
            pool[color] -= count
        lots.pop()
        if any(remaining.values()):
            lots.append(
                replace(
                    last,
                    bundle=tuple((c, remaining[c]) for c in _COLORS if remaining[c]),
                )
            )
    # Restore spent mana units and provenance lots in original order.
    for color, count in spent_allocation:
        pool[color] += count
    order_rank = {ref: idx for idx, ref in enumerate(source_order)}
    for raw_lot in spent_lots:
        restored = ManaProvenanceLot.from_dict(raw_lot)
        match_idx = next(
            (i for i, lot in enumerate(lots) if replace(lot, bundle=restored.bundle) == restored),
            None,
        )
        if match_idx is not None:
            merged = normalize_mana_bundle(dict(lots[match_idx].bundle))
            for color, amount in restored.bundle:
                merged[color] += amount
            lots[match_idx] = replace(
                restored,
                bundle=tuple((c, merged[c]) for c in _COLORS if merged[c]),
            )
        elif order_rank:
            target_rank = order_rank.get(restored.source_ref)
            insert_at = len(lots)
            for i, lot in enumerate(lots):
                existing_rank = order_rank.get(lot.source_ref)
                if existing_rank is None:
                    continue
                if target_rank is None or existing_rank > target_rank:
                    insert_at = i
                    break
            lots.insert(insert_at, restored)
        else:
            lots.append(restored)
    result = PlanningManaPool(pool, {})
    _store_lots(result, lots)
    return result


def reverse_mana_production_with_restore(
    player: Any,
    source_ref: str,
    bundle: Mapping[str, int],
    *,
    spent_allocation: tuple[tuple[str, int], ...] = (),
    spent_lots: tuple[Mapping[str, Any], ...] = (),
    produced_snow: bool = False,
    produced_treasure: bool = False,
    produced_restriction: str | None = None,
    source_order: tuple[str, ...] = (),
) -> None:
    result = undo_chain_balance(
        player,
        source_ref,
        bundle,
        spent_allocation=spent_allocation,
        spent_lots=spent_lots,
        produced_snow=produced_snow,
        produced_treasure=produced_treasure,
        produced_restriction=produced_restriction,
        source_order=source_order,
    )
    if result is None:
        raise ManaProvenanceError("Mana production is no longer reversible")
    lots = mana_origin_lots(result)
    player.mana_pool = result.mana_pool
    _store_lots(player, lots)


def transfer_unspent_mana(sender: Any, recipient: Any) -> dict[str, int]:
    """CR 106.13. Move the whole pool, including legacy untracked units.

    Validate both journals before changing either player. The public amount
    excludes source identities, restrictions and other private annotations.
    """
    incoming = mana_origin_lots(sender)
    pool = normalize_mana_bundle(sender.mana_pool)
    moved = {color: amount for color, amount in pool.items() if amount}
    if sender is recipient:
        # Even a self transfer empties and refills the pool. Preserve
        # every lot but invalidate undo of the earlier production.
        if moved:
            from .mana_undo import clear_mana_undo_stack

            clear_mana_undo_stack(sender.stats)
        return moved
    if sender.stats is recipient.stats:
        raise ManaProvenanceError("distinct players require distinct journals")
    existing = mana_origin_lots(recipient)
    if not moved:
        return moved
    destination = normalize_mana_bundle(recipient.mana_pool)
    for color, amount in moved.items():
        destination[color] += amount
    recipient.mana_pool = destination
    _store_lots(recipient, existing + incoming)
    from .mana_undo import clear_mana_undo_stack

    clear_mana_undo_stack(recipient.stats)
    return lose_all_unspent_mana(sender)



def lose_all_unspent_mana(player: Any, *, convert_loss: bool = False, convert_color: str | None = None) -> dict[str, int]:
    """Remove the current pool and its provenance as an explicit effect."""
    target_color = convert_color if convert_color is not None else ("C" if convert_loss else None)
    if target_color is not None and target_color not in _COLORS:
        raise ManaProvenanceError("Invalid unspent mana conversion color")
    pool = normalize_mana_bundle(player.mana_pool)
    original = mana_origin_lots(player)
    if any(pool.values()):
        from .mana_undo import clear_mana_undo_stack

        clear_mana_undo_stack(player.stats)
    if target_color is not None:
        lots = [replace(lot, bundle=((target_color, sum(dict(lot.bundle).values())),))
                for lot in original]
        player.mana_pool = normalize_mana_bundle({target_color: sum(pool.values())})
        _store_lots(player, lots)
        return {}
    player.mana_pool = normalize_mana_bundle(None)
    clear_mana_provenance(player.stats)
    return {color: amount for color, amount in pool.items() if amount}


TURN_POOL_COLOR_STAT = "retain_red_through_turn"


def clear_step_mana(
    player: Any,
    *,
    phase: str,
    step: str,
    preserve_colors: Sequence[str] = (),
    convert_loss: bool = False,
    convert_color: str | None = None,
    turn_sequence: int | None = None,
) -> dict[str, int]:
    """Clear the pool except for mana retained by duration or current static rules."""
    target_color = convert_color if convert_color is not None else ("C" if convert_loss else None)
    if target_color is not None and target_color not in _COLORS:
        raise ManaProvenanceError("Invalid unspent mana conversion color")

    pool = normalize_mana_bundle(player.mana_pool)
    original = mana_origin_lots(player)
    if any(color not in pool for color in preserve_colors):
        raise ManaProvenanceError("Invalid retained mana color")
    preserve_combat = phase == "combat" and step != "end_combat"
    preserve_turn = (phase, step) != ("ending", "cleanup")
    retained_red = player.stats.get(TURN_POOL_COLOR_STAT)
    current_retention = type(retained_red) is int and retained_red == turn_sequence
    if not current_retention or not preserve_turn:
        player.stats.pop(TURN_POOL_COLOR_STAT, None)
    # Earlier records use an unversioned flag cleared by the cleanup owner.
    legacy_retention = player.stats.get(RETAIN_RED_MANA_UNTIL_CLEANUP)
    keeps_red = current_retention or (type(legacy_retention) is int and legacy_retention == 1)
    if preserve_turn and keeps_red and "R" not in preserve_colors:
        preserve_colors = (*preserve_colors, "R")
    kept_lots = []
    expiring = []
    for lot in original:
        if (preserve_combat and lot.retention == "end_of_combat") or (preserve_turn and lot.retention == "end_of_turn"):
            kept_lots.append(lot)
            continue
        # A temporary duration can expire while the underlying mana survives.
        # Ordinary mana needs no journal entry once that is its only annotation.
        if not (lot.snow or lot.treasure or lot.restriction or lot.source_ref):
            continue
        if bundle := tuple(pair for pair in lot.bundle if pair[0] in preserve_colors):
            kept_lots.append(replace(lot, bundle=bundle, retention=None))
        if target_color is not None:
            amount = sum(n for color, n in lot.bundle if color not in preserve_colors)
            if amount:
                expiring.append(replace(lot, bundle=((target_color, amount),), retention=None))
    kept = normalize_mana_bundle(None)
    for lot in kept_lots:
        for color, amount in lot.bundle:
            kept[color] += amount
    if any(kept[color] > pool[color] for color in _COLORS):
        raise ManaProvenanceError(
            "retained mana provenance exceeds the authoritative pool"
        )
    for color in preserve_colors:
        kept[color] = pool[color]
    lost = {
        color: pool[color] - kept[color]
        for color in _COLORS
        if pool[color] != kept[color]
    }
    if target_color is not None:
        kept[target_color] += sum(lost.values())
        kept_lots.extend(expiring)
        lost = {}
    player.mana_pool = kept
    _store_lots(player, kept_lots)
    return lost


def _mark_uncounterable_spell_payment(player: Any) -> None:
    player.stats["next_spell_uncounterable"] = True


def _mark_typed_spell_payment(player: Any) -> None:
    player.stats[PAID_MANA_PROTECTION_FIELD] = 1


class ManaProvenanceHostMixin:
    """Narrow engine facade for the typed mana-provenance state owner."""

    state: Any

    def _restricted_mana(self, seat: str) -> dict[str, dict[str, int]]:
        return restricted_mana(self.state.players[seat])

    def _add_restricted_mana(
        self,
        seat: str,
        restriction: str,
        bundle: Mapping[str, int],
    ) -> None:
        mark_existing_mana_restricted(
            self.state.players[seat],
            restriction,
            bundle,
        )

    def _add_mana_to_pool(
        self,
        seat: str,
        bundle: Mapping[str, int],
        *,
        restriction: str | None = None,
        snow_source: bool = False,
        retention: str | None = None,
        treasure_source: bool = False,
        source_ref: str | None = None,
        producer_identity: tuple[str, str] | None = None,
    ) -> None:
        from .triggered_mana import ManaProduction

        # A spell is itself the producer (its stack ref distinguishes
        # copies). For an ability use its announced incarnation, never a
        # card that has since returned under the same physical id.
        if source_ref and records_mana_origins(self.state):
            item = next((entry for entry in getattr(self.state, "stack", ())
                         if entry.ref == source_ref), None)
            if item is not None and item.kind in ("spell", "spell_copy") and producer_identity is not None:
                raise ManaProvenanceError("A spell produces mana as its own stack object")
            if item is not None and item.kind in ("activated_ability", "triggered_ability"):
                logical = item.context.get("source_logical_object_id")
                if item.source_object_id and logical:
                    announced = (item.source_object_id, logical)
                    if producer_identity is not None and producer_identity != announced:
                        raise ManaProvenanceError("Mana producer disagrees with the announced source")
                    producer_identity = announced
        event = ManaProduction(seat, bundle, captured=producer_identity)
        event.credit(
            self.state,
            snow=snow_source,
            restriction=restriction,
            retention=retention,
            treasure=treasure_source,
            source_ref=source_ref,
        )

    def _mana_source_is_snow(self, source_ref: str) -> bool:
        card = next(
            (
                value
                for value in self.state.cards.values()
                if value.ref == source_ref
            ),
            None,
        )
        if card is None:
            item = next(
                (
                    value
                    for value in self.state.stack
                    if value.ref == source_ref
                ),
                None,
            )
            object_id = (
                item.source_object_id or item.card_object_id
                if item is not None
                else None
            )
            card = self.state.cards.get(object_id or "")
        if card is None:
            return False
        try:
            type_line = str(
                self._effective_card_data(card).get("type_line") or ""
            )
            return "snow" in self._type_parts(type_line)[2]
        except (KeyError, TypeError, ValueError):
            return False

    def _spendable_mana_pool(
        self,
        seat: str,
        spend_context: str | None,
    ) -> dict[str, int]:
        return spendable_mana_pool(
            self.state.players[seat],
            restriction_allows=self._mana_restriction_allows,
            spend_context=spend_context,
        )

    def _snow_mana_pool(
        self,
        seat: str,
        spend_context: str | None,
    ) -> dict[str, int]:
        return snow_mana_pool(
            self.state.players[seat],
            restriction_allows=self._mana_restriction_allows,
            spend_context=spend_context,
        )

    def _apply_mana_spend(
        self,
        seat: str,
        spent: Mapping[str, int],
        spend_context: str | None,
        *,
        snow_payment: Mapping[str, int] | None = None,
        pool_allocation: ManaPoolAllocation | None = None,
    ) -> ManaPoolAllocation:
        allocation = spend_mana(
            self.state.players[seat],
            spent,
            snow_payment=snow_payment,
            restriction_allows=self._mana_restriction_allows,
            spend_context=spend_context,
            pool_allocation=pool_allocation,
        )
        # Each final unit inherits its own effect, even when an increase
        # replacement produced several units in one compressed lot (106.6a).
        for unit, amount in allocation.units:
            restriction = unit.restriction
            if restriction is None:
                continue
            lifetime = mana_spend_haste_lifetime(restriction, spend_context)
            protects = mana_spend_protects_spell(restriction, spend_context)
            if lifetime is None and not protects and restriction != "legendary_spell_uncounterable":
                continue
            for _ in range(amount):
                if restriction == "legendary_spell_uncounterable":
                    _mark_uncounterable_spell_payment(self.state.players[seat])
                if protects:
                    _mark_typed_spell_payment(self.state.players[seat])
                if lifetime is not None:
                    remember_paid_mana_haste(self.state.players[seat].stats, lifetime)
        # Historical undo uses the spend API to reverse a production.
        # Current games reverse the original lot directly. Only committed,
        # positive allocations in current games can announce a remainder.
        if allocation.units and records_mana_origins(self.state):
            pool = self.state.players[seat].mana_pool
            remainder = {color: pool[color] for color in _COLORS if pool.get(color)}
            if remainder:
                self._log(seat, "mana.remaining", f"{seat} has {remainder} remaining.",
                          {"bundle": remainder}, importance=0, changed_players=[seat])
        return allocation


__all__ = [
    "MANA_PROVENANCE_KEY",
    "ManaProvenanceError",
    "ManaProvenanceHostMixin",
    "ManaProvenanceLot",
    "add_mana",
    "transfer_unspent_mana",
    "clear_step_mana",
    "clear_mana_provenance",
    "mana_origin_lots",
    "mana_provenance_lots",
    "mark_existing_mana_restricted",
    "restricted_mana",
    "snow_mana_pool",
    "spend_mana",
    "spendable_mana_pool",
]
