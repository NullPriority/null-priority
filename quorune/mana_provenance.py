from __future__ import annotations

"""Canonical provenance for mana whose source or spend restriction matters."""

from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping, MutableMapping, Sequence

from .util import normalize_mana_bundle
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
        if self.retention not in {None, "end_of_combat", "end_of_turn"}:
            raise ManaProvenanceError("mana provenance retention is invalid")
        if (
            not self.snow
            and not self.treasure
            and self.restriction is None
            and self.retention is None
        ):
            raise ManaProvenanceError(
                "ordinary unrestricted mana does not need a provenance lot"
            )

    @classmethod
    def create(
        cls,
        bundle: Mapping[str, int],
        *,
        snow: bool = False,
        restriction: str | None = None,
        retention: str | None = None,
        treasure: bool = False,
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
        )

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ManaProvenanceLot":
        if not isinstance(value, Mapping) or set(value) - {"treasure"} not in {
            frozenset({"bundle", "snow", "restriction"}),
            frozenset({"bundle", "snow", "restriction", "retention"}),
        } or "treasure" in value and value["treasure"] is not True:
            raise ManaProvenanceError("mana provenance lot fields are invalid")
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
        )

    def to_dict(self) -> dict[str, Any]:
        result = {
            "bundle": dict(self.bundle),
            "snow": self.snow,
            "restriction": self.restriction,
        }
        if self.retention is not None:
            result["retention"] = self.retention
        if self.treasure:
            result["treasure"] = True
        return result


def _legacy_restricted_lots(stats: Mapping[str, Any]) -> tuple[ManaProvenanceLot, ...]:
    raw = stats.get(_RESTRICTED_MANA_KEY) or {}
    if not isinstance(raw, Mapping):
        raise ManaProvenanceError("restricted mana must be an object")
    result = []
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
                    restriction=str(restriction),
                )
            )
    return tuple(result)


def mana_provenance_lots(player: Any) -> tuple[ManaProvenanceLot, ...]:
    raw = player.stats.get(MANA_PROVENANCE_KEY)
    if raw is None:
        lots = _legacy_restricted_lots(player.stats)
    else:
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
        _store_lots(snapshot, mana_provenance_lots(player))
        return snapshot


def add_mana(
    player: Any,
    bundle: Mapping[str, int],
    *,
    snow: bool = False,
    restriction: str | None = None,
    retention: str | None = None,
    treasure: bool = False,
) -> None:
    normalized = normalize_mana_bundle(bundle)
    if not any(normalized.values()):
        return
    lots = list(mana_provenance_lots(player))
    pool = normalize_mana_bundle(player.mana_pool)
    for color in _COLORS:
        pool[color] += normalized[color]
    player.mana_pool = pool
    if snow or restriction is not None or retention is not None or treasure:
        lot = ManaProvenanceLot.create(
            normalized,
            snow=snow,
            restriction=restriction,
            retention=retention,
            treasure=treasure,
        )
        if lots and (
            lots[-1].snow == lot.snow
            and lots[-1].restriction == lot.restriction
            and lots[-1].retention == lot.retention
            and lots[-1].treasure == lot.treasure
        ):
            merged = normalize_mana_bundle(dict(lots[-1].bundle))
            for color, amount in lot.bundle:
                merged[color] += amount
            lots[-1] = ManaProvenanceLot.create(
                merged,
                snow=lot.snow,
                restriction=lot.restriction,
                retention=lot.retention,
                treasure=lot.treasure,
            )
        else:
            lots.append(lot)
    _store_lots(player, lots)


def mark_existing_mana_restricted(
    player: Any,
    restriction: str,
    bundle: Mapping[str, int],
) -> None:
    normalized = normalize_mana_bundle(bundle)
    if not any(normalized.values()):
        return
    lots = list(mana_provenance_lots(player))
    tracked = normalize_mana_bundle(None)
    for lot in lots:
        for color, amount in lot.bundle:
            tracked[color] += amount
    pool = normalize_mana_bundle(player.mana_pool)
    if any(
        normalized[color] > pool[color] - tracked[color]
        for color in _COLORS
    ):
        raise ManaProvenanceError(
            "restricted mana exceeds untracked authoritative mana"
        )
    lots.append(
        ManaProvenanceLot.create(
            normalized,
            restriction=restriction,
        )
    )
    _store_lots(player, lots)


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
    for lot in mana_provenance_lots(player):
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
        for lot in mana_provenance_lots(player)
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
        for lot, bundle in lots:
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


def lose_all_unspent_mana(player: Any, *, convert_loss: bool = False) -> dict[str, int]:
    """Remove the current pool and its provenance as an explicit effect."""
    pool = normalize_mana_bundle(player.mana_pool)
    if convert_loss:
        lots = [replace(lot, bundle=(("C", sum(dict(lot.bundle).values())),))
                for lot in mana_provenance_lots(player)]
        player.mana_pool = normalize_mana_bundle({"C": sum(pool.values())})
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
    turn_sequence: int | None = None,
) -> dict[str, int]:
    """Clear the pool except for mana retained by duration or current static rules."""

    pool = normalize_mana_bundle(player.mana_pool)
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
    for lot in mana_provenance_lots(player):
        if (preserve_combat and lot.retention == "end_of_combat") or (preserve_turn and lot.retention == "end_of_turn"):
            kept_lots.append(lot)
            continue
        # A temporary duration can expire while the underlying mana survives.
        # Ordinary mana needs no journal entry once that is its only annotation.
        if not (lot.snow or lot.treasure or lot.restriction):
            continue
        if bundle := tuple(pair for pair in lot.bundle if pair[0] in preserve_colors):
            kept_lots.append(replace(lot, bundle=bundle, retention=None))
        if convert_loss:
            amount = sum(n for color, n in lot.bundle if color not in preserve_colors)
            if amount:
                expiring.append(replace(lot, bundle=(("C", amount),), retention=None))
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
    if convert_loss:
        kept["C"] += sum(lost.values())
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
    ) -> None:
        add_mana(
            self.state.players[seat],
            bundle,
            snow=snow_source,
            restriction=restriction,
            retention=retention,
            treasure=treasure_source,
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
        consumed = dict.fromkeys(
            unit.restriction for unit, _ in allocation.units if unit.restriction is not None
        )
        if "legendary_spell_uncounterable" in consumed:
            _mark_uncounterable_spell_payment(self.state.players[seat])
        if any(mana_spend_protects_spell(restriction, spend_context) for restriction in consumed):
            _mark_typed_spell_payment(self.state.players[seat])
        for restriction in consumed:
            lifetime = mana_spend_haste_lifetime(restriction, spend_context)
            if lifetime is not None:
                remember_paid_mana_haste(self.state.players[seat].stats, lifetime)
        return allocation


__all__ = [
    "MANA_PROVENANCE_KEY",
    "ManaProvenanceError",
    "ManaProvenanceHostMixin",
    "ManaProvenanceLot",
    "add_mana",
    "clear_step_mana",
    "clear_mana_provenance",
    "mana_provenance_lots",
    "mark_existing_mana_restricted",
    "restricted_mana",
    "snow_mana_pool",
    "spend_mana",
    "spendable_mana_pool",
]
