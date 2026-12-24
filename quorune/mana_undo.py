from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping, Protocol, Sequence

from .rules.mana_pool_payment import ManaPoolAllocation, PoolManaUnit, mana_pool_units
from .spell_mana_counts import TREASURE_MANA_ORIGIN_VERSION_FIELD
from .printed_mana_cost_model import records_mana_origins
from .tap_state import set_permanent_tapped
from .util import normalize_mana_bundle


_STAT_KEY = "reversible_mana_activations"


class ManaUndoError(ValueError):
    pass


class ManaUndoHost(Protocol):
    state: Any

    def _check_priority(self, seat: str) -> None: ...

    def _apply_mana_spend(
        self,
        seat: str,
        spent: Mapping[str, int],
        spend_context: str | None,
        *,
        pool_allocation: ManaPoolAllocation | None = None,
    ) -> None: ...

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str]
    ) -> Any: ...

    def _log(self, *args: Any, **kwargs: Any) -> Any: ...


@dataclass(frozen=True, slots=True)
class ReversibleManaActivation:
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    ability_id: str
    bundle: tuple[tuple[str, int], ...]
    turn_sequence: int
    phase: str
    step: str
    priority_epoch: int
    previous_activation: tuple[str, int] | None = None
    # CR 734.1 mana_undo_version = 2 fields (omitted when empty / v1):
    spent_allocation: tuple[tuple[str, int], ...] = ()
    spent_lots: tuple[dict[str, Any], ...] = ()
    produced_snow: bool = False
    produced_treasure: bool = False
    produced_restriction: str | None = None

    def __post_init__(self) -> None:
        if not all(
            (
                self.source_object_id,
                self.source_logical_object_id,
                self.source_ref,
                self.ability_id,
                self.phase,
                self.step,
            )
        ):
            raise ManaUndoError("Mana rollback identity is incomplete")
        if self.turn_sequence < 0 or self.priority_epoch < 0:
            raise ManaUndoError("Mana rollback window values are invalid")
        previous = self.previous_activation
        if previous is not None and (
            type(previous) is not tuple or len(previous) != 2
            or type(previous[0]) is not str or not previous[0]
            or type(previous[1]) is not int or not 0 <= previous[1] <= self.turn_sequence
        ):
            raise ManaUndoError("Invalid previous activation")
        normalized = normalize_mana_bundle(dict(self.bundle))
        expected = tuple(
            (color, normalized[color])
            for color in "WUBRGC"
            if normalized[color]
        )
        if expected != self.bundle:
            raise ManaUndoError(
                "Mana rollback bundle must be canonical"
            )

    @classmethod
    def create(
        cls,
        *,
        source_object_id: str,
        source_logical_object_id: str,
        source_ref: str,
        ability_id: str,
        bundle: Mapping[str, int],
        turn_sequence: int,
        phase: str,
        step: str,
        priority_epoch: int,
        previous_activation: tuple[str, int] | None = None,
        spent_allocation: Mapping[str, int] | tuple[tuple[str, int], ...] = (),
        spent_lots: Sequence[Mapping[str, Any]] = (),
        produced_snow: bool = False,
        produced_treasure: bool = False,
        produced_restriction: str | None = None,
    ) -> "ReversibleManaActivation":
        normalized = normalize_mana_bundle(bundle)
        if isinstance(spent_allocation, Mapping):
            spent_norm = normalize_mana_bundle(spent_allocation)
        else:
            spent_norm = normalize_mana_bundle(dict(spent_allocation))
        spent_tuple = tuple((c, spent_norm[c]) for c in "WUBRGC" if spent_norm[c])
        return cls(
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            source_ref=source_ref,
            ability_id=ability_id,
            bundle=tuple(
                (color, normalized[color])
                for color in "WUBRGC"
                if normalized[color]
            ),
            turn_sequence=int(turn_sequence),
            phase=str(phase),
            step=str(step),
            priority_epoch=int(priority_epoch),
            previous_activation=previous_activation,
            spent_allocation=spent_tuple,
            spent_lots=tuple(dict(lot) for lot in spent_lots),
            produced_snow=bool(produced_snow),
            produced_treasure=bool(produced_treasure),
            produced_restriction=produced_restriction,
        )

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "ReversibleManaActivation":
        expected = {
            "source_object_id",
            "source_logical_object_id",
            "source_ref",
            "ability_id",
            "bundle",
            "turn_sequence",
            "phase",
            "step",
            "priority_epoch",
        }
        previous = None
        if "previous_activation" in value:
            expected.add("previous_activation")
            if type(value["previous_activation"]) is not list:
                raise ManaUndoError("Invalid previous activation")
            previous = tuple(value["previous_activation"])
        optional_v2 = {
            "spent_allocation", "spent_lots", "produced_snow",
            "produced_treasure", "produced_restriction",
        }
        present_optional = set(value) & optional_v2
        if set(value) - present_optional != expected:
            raise ManaUndoError("Mana rollback entry fields are invalid")
        bundle = value["bundle"]
        if not isinstance(bundle, Mapping) or any(
            type(key) is not str or type(amount) is not int for key, amount in bundle.items()
        ):
            raise ManaUndoError("Mana rollback bundle must map mana colors to integers")
        for key in ("source_object_id", "source_logical_object_id", "source_ref", "ability_id", "phase", "step"):
            if type(value[key]) is not str:
                raise ManaUndoError(f"Mana rollback field {key} must be a string")
        for key in ("turn_sequence", "priority_epoch"):
            if type(value[key]) is not int:
                raise ManaUndoError(f"Mana rollback field {key} must be an integer")
        raw_spent = value.get("spent_allocation", {})
        if not isinstance(raw_spent, Mapping) or any(
            type(k) is not str or type(v) is not int for k, v in raw_spent.items()
        ):
            raise ManaUndoError("Mana rollback spent allocation must map mana colors to integers")
        raw_lots = value.get("spent_lots", [])
        if not isinstance(raw_lots, list) or any(not isinstance(lot, Mapping) for lot in raw_lots):
            raise ManaUndoError("Mana rollback spent lots must be a list of objects")
        produced_snow = value.get("produced_snow", False)
        if type(produced_snow) is not bool:
            raise ManaUndoError("Mana rollback produced_snow must be a boolean")
        produced_treasure = value.get("produced_treasure", False)
        if type(produced_treasure) is not bool:
            raise ManaUndoError("Mana rollback produced_treasure must be a boolean")
        produced_restriction = value.get("produced_restriction")
        if produced_restriction is not None and type(produced_restriction) is not str:
            raise ManaUndoError("Mana rollback produced_restriction must be a string or null")
        return cls.create(
            source_object_id=value["source_object_id"],
            source_logical_object_id=value["source_logical_object_id"],
            source_ref=value["source_ref"],
            ability_id=value["ability_id"],
            bundle=dict(bundle),
            turn_sequence=value["turn_sequence"],
            phase=value["phase"],
            step=value["step"],
            priority_epoch=value["priority_epoch"],
            previous_activation=previous,
            spent_allocation=dict(raw_spent),
            spent_lots=raw_lots,
            produced_snow=produced_snow,
            produced_treasure=produced_treasure,
            produced_restriction=produced_restriction,
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "source_ref": self.source_ref,
            "ability_id": self.ability_id,
            "bundle": dict(self.bundle),
            "turn_sequence": self.turn_sequence,
            "phase": self.phase,
            "step": self.step,
            "priority_epoch": self.priority_epoch,
            **({"previous_activation": list(self.previous_activation)}
               if self.previous_activation is not None else {}),
        }
        if self.spent_allocation:
            result["spent_allocation"] = dict(self.spent_allocation)
        if self.spent_lots:
            result["spent_lots"] = [dict(lot) for lot in self.spent_lots]
        if self.produced_snow:
            result["produced_snow"] = True
        if self.produced_treasure:
            result["produced_treasure"] = True
        if self.produced_restriction is not None:
            result["produced_restriction"] = self.produced_restriction
        return result


def mana_undo_stack(
    stats: Mapping[str, Any],
) -> tuple[ReversibleManaActivation, ...]:
    raw = stats.get(_STAT_KEY, [])
    if not isinstance(raw, list):
        raise ManaUndoError("Mana rollback journal must be a list")
    return tuple(
        ReversibleManaActivation.from_dict(value)
        if isinstance(value, Mapping)
        else (_raise_entry_shape())
        for value in raw
    )


def _raise_entry_shape() -> ReversibleManaActivation:
    raise ManaUndoError("Mana rollback journal entry must be an object")


def store_mana_undo_stack(
    stats: MutableMapping[str, Any],
    entries: tuple[ReversibleManaActivation, ...],
) -> None:
    if entries:
        stats[_STAT_KEY] = [entry.to_dict() for entry in entries]
    else:
        stats.pop(_STAT_KEY, None)


def clear_mana_undo_stack(stats: MutableMapping[str, Any]) -> None:
    stats.pop(_STAT_KEY, None)


def push_mana_undo(
    stats: MutableMapping[str, Any],
    entry: ReversibleManaActivation,
) -> None:
    store_mana_undo_stack(stats, (*mana_undo_stack(stats), entry))


def extend_mana_undo(
    stats: MutableMapping[str, Any],
    entries: Sequence[ReversibleManaActivation] | tuple[ReversibleManaActivation, ...],
) -> None:
    """Append multiple reversible mana activations in one load/store pass."""
    if not entries:
        return
    store_mana_undo_stack(stats, (*mana_undo_stack(stats), *entries))


def pop_mana_undo(
    stats: MutableMapping[str, Any],
) -> ReversibleManaActivation:
    entries = mana_undo_stack(stats)
    if not entries:
        raise ManaUndoError("There is no reversible mana activation")
    store_mana_undo_stack(stats, entries[:-1])
    return entries[-1]


def available_mana_undo(
    state: Any, seat: str
) -> ReversibleManaActivation | None:
    try:
        entries = mana_undo_stack(state.players[seat].stats)
    except (KeyError, ManaUndoError):
        return None
    if not entries:
        return None
    if state.pending_trigger_batches:
        return None
    entry = entries[-1]
    source = state.cards.get(entry.source_object_id)
    if (
        source is None
        or source.ref != entry.source_ref
        or source.logical_object_id != entry.source_logical_object_id
        or source.zone != "battlefield"
        or source.controller != seat
        or not source.tapped
        or entry.turn_sequence != state.turn_sequence
        or entry.phase != state.phase
        or entry.step != state.step
        or entry.priority_epoch != state.priority_epoch
        or state.priority_player != seat
    ):
        return None
    pool = state.players[seat].mana_pool
    if any(pool[color] < amount for color, amount in entry.bundle):
        return None
    if records_mana_origins(state):
        if (
            entry.spent_allocation
            or entry.spent_lots
            or entry.produced_snow
            or entry.produced_treasure
            or entry.produced_restriction is not None
        ):
            from .mana_provenance import undo_chain_balance

            if undo_chain_balance(
                state.players[seat],
                entry.source_ref,
                dict(entry.bundle),
                spent_allocation=entry.spent_allocation,
                spent_lots=entry.spent_lots,
                produced_snow=entry.produced_snow,
                produced_treasure=entry.produced_treasure,
                produced_restriction=entry.produced_restriction,
                source_order=tuple(item.source_ref for item in entries[:-1]),
            ) is None:
                return None
        else:
            from .mana_provenance import undo_production_balance

            if undo_production_balance(state.players[seat], entry.source_ref, dict(entry.bundle)) is None:
                return None
    return entry


def priority_actions_with_mana_undo(
    state: Any, seat: str
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = [
        {"id": "pass", "action": "pass", "label": "Pass priority"}
    ]
    entry = available_mana_undo(state, seat)
    if entry is not None:
        actions.append(
            {
                "id": f"undo-mana:{entry.source_ref}",
                "action": "undo_mana",
                "kind": "undo_mana",
                "label": f"Undo mana from {entry.source_ref}",
                "source": entry.source_ref,
            }
        )
    return actions


def _undo_with_treasure_in_pool(state, seat, bundle):
    if getattr(state, TREASURE_MANA_ORIGIN_VERSION_FIELD, None) != 1:
        return None
    colors = {color for color, _ in bundle}
    units = mana_pool_units(state.players[seat])
    if not any(unit.treasure and unit.color in colors for unit in units):
        return None
    return ManaPoolAllocation(tuple((PoolManaUnit(color), amount) for color, amount in bundle))


def undo_mana_activation(
    host: ManaUndoHost,
    seat: str,
    response: Mapping[str, Any],
) -> None:
    """Revert one pure tap-mana activation in its unchanged priority window."""

    host._check_priority(seat)
    entry = available_mana_undo(host.state, seat)
    requested_source = str(response.get("source") or "")
    if entry is None or (
        requested_source and requested_source != entry.source_ref
    ):
        raise ManaUndoError("That mana activation can no longer be undone")
    source = host.state.cards[entry.source_object_id]
    if records_mana_origins(host.state):
        if (
            entry.spent_allocation
            or entry.spent_lots
            or entry.produced_snow
            or entry.produced_treasure
            or entry.produced_restriction is not None
        ):
            from .mana_provenance import reverse_mana_production_with_restore

            prior_order = tuple(item.source_ref for item in mana_undo_stack(host.state.players[seat].stats)[:-1])
            reverse_mana_production_with_restore(
                host.state.players[seat],
                entry.source_ref,
                dict(entry.bundle),
                spent_allocation=entry.spent_allocation,
                spent_lots=entry.spent_lots,
                produced_snow=entry.produced_snow,
                produced_treasure=entry.produced_treasure,
                produced_restriction=entry.produced_restriction,
                source_order=prior_order,
            )
        else:
            from .mana_provenance import reverse_mana_production

            reverse_mana_production(host.state.players[seat], entry.source_ref, dict(entry.bundle))
    else:
        allocation = _undo_with_treasure_in_pool(host.state, seat, entry.bundle)
        host._apply_mana_spend(seat, dict(entry.bundle), None,
                              **({"pool_allocation": allocation} if allocation is not None else {}))
        if entry.spent_allocation:
            player = host.state.players[seat]
            pool = normalize_mana_bundle(player.mana_pool)
            for color, amount in entry.spent_allocation:
                pool[color] += amount
            player.mana_pool = pool
    set_permanent_tapped(
        host,
        source.ref,
        actor=seat,
        tapped=False,
        reason="mana activation rollback",
        revert=True,
        log=False,
    )
    from .activation_usage import restore_permanent_activation

    restore_permanent_activation(source, entry.previous_activation)
    pop_mana_undo(host.state.players[seat].stats)
    host._log(
        seat,
        "mana.undo",
        f"{seat} undid {source.ref}'s mana activation.",
        {
            "source": source.ref,
            "ability": entry.ability_id,
            "bundle": dict(entry.bundle),
        },
        importance=0,
        changed_objects=[source.object_id],
        changed_players=[seat],
    )


def mana_tag_for_ability(
    ability: Any,
    *,
    state: Any = None,
    side_effects: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Authoritative CR 605.3a classification shared between solver, actions, and preview."""
    mana_cost = {c: int(v) for c, v in getattr(ability, "mana", {}).items() if isinstance(v, int) and v > 0}
    spends_mana = bool(mana_cost or getattr(ability, "mana_cost_options", ()))
    has_other_cost = any((
        getattr(ability, "untap_source", False),
        getattr(ability, "discard_source", False),
        getattr(ability, "sacrifice_source", False),
        getattr(ability, "exile_source", False),
        getattr(ability, "life_payment", 0),
        getattr(ability, "energy_payment", 0),
        getattr(ability, "random_discard_payment", False),
        getattr(ability, "loyalty_delta", None) is not None,
        getattr(ability, "source_counter_removal_cost", None) is not None,
    ))
    has_choice = bool(getattr(ability, "choices", ()))
    fixed_output = len(getattr(ability, "fixed_mana_outputs", ())) == 1 and not (
        getattr(ability, "dynamic_mana_output", None)
        or getattr(ability, "color_set_mana_output", None)
    )
    has_side_effect = bool(side_effects or getattr(ability, "fixed_mana_result", None))
    tap_source = bool(getattr(ability, "tap_source", False))
    if has_other_cost or not tap_source:
        kind = "costed_other"
    elif spends_mana:
        kind = "filtered_tap"
    elif has_choice or not fixed_output:
        kind = "choice_tap"
    else:
        kind = "pure_tap"
    v2 = getattr(state, "mana_undo_version", None) == 2
    reversible_if_unspent = bool(
        tap_source
        and not has_other_cost
        and not has_choice
        and not has_side_effect
        and getattr(ability, "activation_limit", None) is None
        and (v2 or (not spends_mana and not getattr(ability, "mana_spend_restriction", None)))
    )
    tag: dict[str, Any] = {
        "cr_rule": "605.3a",
        "kind": kind,
        "self_funding": not spends_mana,
        "spends_mana": spends_mana,
        "reversible_if_unspent": reversible_if_unspent,
        "has_side_effect": has_side_effect,
        "fixed_output": fixed_output,
    }
    if mana_cost:
        tag["mana_cost"] = mana_cost
    return tag


def project_mana_undo_state(
    state: Any,
    seat: str,
    legal_actions: Sequence[Mapping[str, Any]],
) -> dict[str, Any] | None:
    """Build pilot-only `decision.ctx.mana_undo` summary matching CR 734.1 LIFO state."""
    try:
        entries = mana_undo_stack(state.players[seat].stats)
    except (KeyError, ManaUndoError):
        return None
    if not entries:
        return None
    top_available = available_mana_undo(state, seat)
    undo_action_by_source = {
        row.get("source"): row.get("id")
        for row in legal_actions
        if row.get("action") == "undo_mana" and isinstance(row.get("source"), str)
    }
    chain: list[dict[str, Any]] = []
    undoable_depth = 0
    for index, entry in enumerate(entries):
        is_top = index == len(entries) - 1
        card = state.cards.get(entry.source_object_id)
        name = getattr(card, "name", None) or entry.source_ref
        if is_top and top_available is not None:
            status = "reversible"
            undoable = True
            undoable_depth = 1
        elif not is_top and top_available is not None:
            status = "blocked_by_later_step"
            undoable = False
        else:
            status = "locked"
            undoable = False
        item: dict[str, Any] = {
            "source_ref": entry.source_ref,
            "source_name": name,
            "ability_id": entry.ability_id,
            "bundle": dict(entry.bundle),
            "spent_bundle": dict(entry.spent_allocation),
            "undoable": undoable,
            "status": status,
        }
        action_id = undo_action_by_source.get(entry.source_ref)
        if undoable and isinstance(action_id, str):
            item["action_id"] = action_id
        chain.append(item)
    return {
        "chain": chain,
        "locked": top_available is None,
        "undoable_depth": undoable_depth,
    }
