from __future__ import annotations

from dataclasses import dataclass, field, replace
from .rules.influence_snapshot import InfluenceSnapshot, in_scope
from typing import Iterable, Mapping

from .commander import commander_damage_losers
from .counter_maximums import validated_counter_maximums
from .model import GameState
from .saga_lifecycle import SagaFinalChapterSnapshot

from .native_rules import native as _quorune_rules_native


def player_loss_seats(
    state: GameState,
    active_seats: Iterable[str],
) -> tuple[str, ...]:
    """Evaluate the implemented CR 704 player-loss conditions together."""

    from .team import TeamLedger
    ledger = TeamLedger.read(state)
    threshold = ledger.poison_threshold(state.config)
    commander_losers = set(commander_damage_losers(state))
    active = tuple(active_seats)
    losers = set()
    # Check each shared pool once. The ledger validates every mirrored
    # value, even if another condition already causes the team to lose.
    checked_life = set()
    checked_poison = set()
    for seat in active:
        life_pool = ledger.members(seat)
        poison_pool = ledger.poison_members(seat)
        if life_pool not in checked_life:
            checked_life.add(life_pool)
            if ledger.value(state, seat, "life") <= 0:
                losers.update(life_pool)
        if poison_pool not in checked_poison:
            checked_poison.add(poison_pool)
            if ledger.value(state, seat, "poison") >= threshold:
                losers.update(poison_pool)
        # Coalition life is shared, but its members lose individually for
        # empty libraries and commander damage. Giant pairs lose together.
        if state.players[seat].attempted_empty_draw or seat in commander_losers:
            losers.update(life_pool if ledger.pairs else (seat,))
    return tuple(seat for seat in active if seat in losers)


@dataclass(frozen=True, slots=True)
class PermanentSnapshot:
    """The derived public state needed for one CR 704.5 check.

    Callers must construct every snapshot from the same game state.  The
    evaluator is deliberately pure so detection cannot depend on battlefield
    iteration order or on mutations made while another state-based action is
    being discovered.
    """

    object_id: str
    card_types: frozenset[str] = frozenset()
    subtypes: frozenset[str] = frozenset()
    toughness: int | None = None
    marked_damage: int = 0
    deathtouch_damage: bool = False
    phased_out: bool = False
    indestructible: bool = False
    loyalty: int | None = None
    defense: int | None = None
    battle_trigger_pending: bool = False
    saga: SagaFinalChapterSnapshot | None = None
    world: bool = False
    world_timestamp: int | None = None
    attached_to: str | None = None
    attachment_legal: bool | None = None
    counters: Mapping[str, int] = field(default_factory=dict)
    counter_maximums: Mapping[str, int] = field(
        default_factory=dict
    )
    controller: str | None = None
    timestamp: int | None = None
    battle_protector: str | None = None
    other_zone_attachment_controller: str | None = None


@dataclass(frozen=True, slots=True)
class ObjectSnapshot:
    """The object-kind and zone facts needed for CR 704.5d-e."""

    object_id: str
    zone: str
    is_token: bool = False
    is_spell_copy: bool = False
    is_card_copy: bool = False
    retained_prepare_spell: bool = False


@dataclass(frozen=True, slots=True)
class StateBasedActionBatch:
    """All deterministic permanent actions found in one CR 704.3 check."""

    put_in_graveyard: tuple[str, ...] = ()
    destroy: tuple[str, ...] = ()
    detach: tuple[str, ...] = ()
    counter_pairs_to_remove: tuple[tuple[str, int], ...] = ()
    counter_maximums_to_remove: tuple[
        tuple[str, str, int], ...
    ] = ()
    cease: tuple[str, ...] = ()
    world_rule: tuple[str, ...] = ()
    saga_sacrifices: tuple[SagaFinalChapterSnapshot, ...] = ()
    deathtouch_checks: tuple[str, ...] = ()

    @property
    def changed(self) -> bool:
        return bool(
            self.put_in_graveyard
            or self.destroy
            or self.detach
            or self.counter_pairs_to_remove
            or self.counter_maximums_to_remove
            or self.cease
            or self.world_rule
            or self.saga_sacrifices
        )


def _completed_saga(
    permanent: PermanentSnapshot,
) -> tuple[SagaFinalChapterSnapshot, ...]:
    saga = permanent.saga
    if saga is None:
        return ()
    if saga.object_id != permanent.object_id or "saga" not in {
        value.casefold() for value in permanent.subtypes
    }:
        raise ValueError(
            "Saga lifecycle snapshot must match a Saga permanent"
        )
    return (saga,) if saga.requires_sacrifice else ()


def _role_rule_object_ids(permanents: Iterable[PermanentSnapshot]) -> set[str]:
    """CR 303.7a/704.5z groups current Roles by controller and attachment."""
    groups: dict[tuple[str, str], list[PermanentSnapshot]] = {}
    for permanent in permanents:
        if (permanent.phased_out or 'role' not in {s.casefold() for s in permanent.subtypes}
                or permanent.attached_to is None or permanent.attachment_legal is False):
            continue
        if (type(permanent.controller) is not str or not permanent.controller
                or type(permanent.timestamp) is not int or permanent.timestamp < 0):
            raise ValueError('Attached Role requires current controller and ordered timestamp facts')
        groups.setdefault((permanent.controller, permanent.attached_to), []).append(permanent)
    moving: set[str] = set()
    for group in groups.values():
        if len(group) < 2:
            continue
        latest = max(permanent.timestamp for permanent in group)
        if sum(permanent.timestamp == latest for permanent in group) != 1:
            raise ValueError('Simultaneous Role timestamps require explicit ordering')
        moving.update(permanent.object_id for permanent in group if permanent.timestamp < latest)
    return moving


def _world_rule_object_ids(permanents: Iterable[PermanentSnapshot]) -> set[str]:
    """CR 704.5k keeps a unique newest World and removes every tied World."""
    values = tuple(permanents)
    if len(values) < 2:
        return set()
    latest = max(int(permanent.world_timestamp) for permanent in values)
    newest = [permanent for permanent in values if int(permanent.world_timestamp) == latest]
    return {permanent.object_id for permanent in values if len(newest) != 1 or permanent is not newest[0]}


def _scoped_attachments(rows, influence: InfluenceSnapshot):
    """Apply 801.8–9 before Role competition, preserving independent illegality."""
    from .attachments import player_attachment_target_id

    players = {player_attachment_target_id(seat): seat for seat in influence.seats}
    objects = {row.object_id: row for row in rows if not row.phased_out}
    for row in rows:
        if row.phased_out or row.attached_to is None or row.attachment_legal is False:
            yield row
            continue
        reached = influence.scope(row.controller)
        target = objects.get(row.attached_to)
        if target is not None:
            legal = in_scope(target, reached)
        elif row.attached_to in players:
            legal = players[row.attached_to] in reached
        elif row.other_zone_attachment_controller is not None:
            # Only an Aura can enchant a card outside the battlefield.
            legal = (any(kind.casefold() == "aura" for kind in row.subtypes) and row.other_zone_attachment_controller in reached)
        else:
            # Preserve unknown targets for the independent attachment checks.
            legal = True
        yield row if legal else replace(row, attachment_legal=False)


def _pending_siege_trigger(permanent: PermanentSnapshot, subtypes: set[str]) -> bool:
    """Only Sieges wait at zero defense. Normalize this fact for both evaluators."""
    return "siege" in subtypes and permanent.battle_trigger_pending


def evaluate_permanent_state_based_actions(
    permanents: Iterable[PermanentSnapshot], *, influence: InfluenceSnapshot | None = None,
) -> StateBasedActionBatch:
    """Evaluate the deterministic battlefield subset of CR 704.5.

    The result distinguishes non-destruction graveyard moves from destruction
    so the engine can eventually route regeneration and other replacements
    correctly.  Unknown attachment legality is intentionally not guessed.
    """

    permanents = tuple(permanents)
    if influence is not None:
        permanents = tuple(_scoped_attachments(permanents, influence))
    put_in_graveyard: set[str] = _role_rule_object_ids(permanents)
    destroy: set[str] = set()
    detach: set[str] = set()
    counter_pairs: dict[str, int] = {}
    counter_maximums: dict[tuple[str, str], int] = {}
    world_permanents: list[PermanentSnapshot] = []
    deathtouch_checks: set[str] = set()
    saga_sacrifices: list[SagaFinalChapterSnapshot] = []

    for permanent in permanents:
        if permanent.deathtouch_damage:
            deathtouch_checks.add(permanent.object_id)
        if permanent.phased_out:
            continue
        card_types = {
            str(value).casefold() for value in permanent.card_types
        }
        subtypes = {
            str(value).casefold() for value in permanent.subtypes
        }
        is_creature = "creature" in card_types
        is_battle = "battle" in card_types
        is_aura = "aura" in subtypes
        is_equipment = "equipment" in subtypes
        is_fortification = "fortification" in subtypes
        saga_sacrifices.extend(_completed_saga(permanent))
        if permanent.world:
            if permanent.world_timestamp is None:
                raise ValueError(
                    "World permanent requires a World-since timestamp"
                )
            world_permanents.append(permanent)

        if is_creature and permanent.toughness is not None:
            if permanent.toughness <= 0:
                put_in_graveyard.add(permanent.object_id)
            elif (
                permanent.marked_damage >= permanent.toughness
                or permanent.deathtouch_damage
            ):
                destroy.add(permanent.object_id)

        if (
            "planeswalker" in card_types
            and permanent.loyalty is not None
            and permanent.loyalty <= 0
        ):
            put_in_graveyard.add(permanent.object_id)

        if (
            is_battle
            and permanent.defense is not None
            and permanent.defense <= 0
            and not _pending_siege_trigger(permanent, subtypes)
        ):
            put_in_graveyard.add(permanent.object_id)

        # A creature or battle cannot legally remain attached.  If that
        # permanent is also an Aura, CR 704.5m and 704.5p apply together; the
        # Aura graveyard action wins over emitting a redundant detach.
        self_cannot_be_attached = is_battle or is_creature
        if is_aura and (
            permanent.attached_to is None
            or permanent.attachment_legal is False
            or self_cannot_be_attached
        ):
            put_in_graveyard.add(permanent.object_id)

        if permanent.attached_to is not None:
            if (is_equipment or is_fortification) and (
                permanent.attachment_legal is False
            ):
                detach.add(permanent.object_id)
            if is_battle or is_creature or not (
                is_aura or is_equipment or is_fortification
            ):
                detach.add(permanent.object_id)

        positive = max(
            0, int(permanent.counters.get("+1/+1", 0))
        )
        negative = max(
            0, int(permanent.counters.get("-1/-1", 0))
        )
        if positive and negative:
            counter_pairs[permanent.object_id] = min(
                positive, negative
            )
        for kind, maximum in validated_counter_maximums(
            permanent.counter_maximums
        ):
            current = max(
                0, int(permanent.counters.get(kind, 0))
            )
            if current > maximum:
                counter_maximums[
                    (permanent.object_id, kind)
                ] = current - maximum

    if influence is None:
        world_rule = _world_rule_object_ids(world_permanents)
    else:
        # 801.12 is directional. Only apply the verdict for this observer's own World.
        world_rule = set()
        for world in world_permanents:
            scope = influence.scope(world.controller)
            losers = _world_rule_object_ids(row for row in world_permanents if in_scope(row, scope))
            if world.object_id in losers:
                world_rule.add(world.object_id)

    # A permanent moving zones is detached as part of that zone change.  Do
    # not emit a second independent detach operation for the same object.
    saga_ids = {value.object_id for value in saga_sacrifices}
    overlapping_saga_moves = saga_ids.intersection(
        put_in_graveyard | destroy | world_rule
    )
    if overlapping_saga_moves:
        raise ValueError(
            "A completed Saga subject to another zone-moving state-based "
            "action requires unrepresented combined-cause handling"
        )
    moving = put_in_graveyard | destroy | world_rule | saga_ids
    return StateBasedActionBatch(
        put_in_graveyard=tuple(sorted(put_in_graveyard - saga_ids)),
        destroy=tuple(sorted(destroy - put_in_graveyard - saga_ids)),
        detach=tuple(sorted(detach - moving)),
        counter_pairs_to_remove=tuple(sorted(counter_pairs.items())),
        counter_maximums_to_remove=tuple(
            (
                object_id,
                kind,
                count,
            )
            for (object_id, kind), count in sorted(
                counter_maximums.items()
            )
        ),
        world_rule=tuple(sorted(world_rule)),
        saga_sacrifices=tuple(
            sorted(saga_sacrifices, key=lambda value: value.object_id)
        ),
        deathtouch_checks=tuple(sorted(deathtouch_checks)),
    )


def _native_state_based_batch(
    permanents: list[PermanentSnapshot] | tuple[PermanentSnapshot, ...],
    objects: list[ObjectSnapshot] | tuple[ObjectSnapshot, ...],
) -> StateBasedActionBatch | None:
    if any(
        type(row) is not PermanentSnapshot
        or type(row.counters) is not dict
        or type(row.counter_maximums) is not dict
        or type(row.card_types) is not frozenset
        or type(row.subtypes) is not frozenset
        or (row.timestamp is not None and type(row.timestamp) is not int)
        for row in permanents
    ) or any(
        type(row) is not ObjectSnapshot or type(row.zone) is not str
        or type(row.is_token) is not bool or type(row.is_spell_copy) is not bool
        or type(row.is_card_copy) is not bool
        for row in objects
    ):
        return None

    prepared = []
    try:
        for row in permanents:
            types = set() if row.phased_out else {str(value).casefold() for value in row.card_types}
            subtypes = set() if row.phased_out else {str(value).casefold() for value in row.subtypes}
            counters = {} if row.phased_out else row.counters
            maxima = () if row.phased_out else validated_counter_maximums(row.counter_maximums)
            prepared.append({
                "id": row.object_id, "role": "role" in subtypes, "world": row.world,
                "world_timestamp": row.world_timestamp, "controller": row.controller,
                "timestamp": row.timestamp, "attached": row.attached_to,
                "attachment_legal": row.attachment_legal, "phased": row.phased_out,
                "creature": "creature" in types, "planeswalker": "planeswalker" in types,
                "battle": "battle" in types, "aura": "aura" in subtypes,
                "equipment_or_fortification": bool({"equipment", "fortification"} & subtypes),
                "toughness": row.toughness, "marked_damage": row.marked_damage,
                "deathtouch_damage": row.deathtouch_damage, "loyalty": row.loyalty,
                "defense": row.defense, "battle_trigger_pending": _pending_siege_trigger(row, subtypes),
                "saga_sacrifice": not row.phased_out and bool(_completed_saga(row)),
                "pair": (int(counters.get("+1/+1", 0)), int(counters.get("-1/-1", 0))),
                "maxima_and_actual": [(kind, maximum, max(0, int(counters.get(kind, 0)))) for kind, maximum in maxima],
            })
        result = _quorune_rules_native.evaluate_state_based(prepared, [
            (row.object_id, row.zone.casefold(), row.is_token, row.is_spell_copy,
             row.is_card_copy, row.retained_prepare_spell is True)
            for row in objects if row.is_token or row.is_spell_copy or row.is_card_copy
        ])
    except (TypeError, ValueError, OverflowError, UnicodeError):
        return None
    if result is None:
        return None
    graveyard, destroy, detach, pairs, counters, cease, world, saga, deathtouch = result
    return StateBasedActionBatch(
        put_in_graveyard=tuple(graveyard), destroy=tuple(destroy), detach=tuple(detach),
        counter_pairs_to_remove=tuple(pairs), counter_maximums_to_remove=tuple(counters),
        cease=tuple(cease), world_rule=tuple(world),
        saga_sacrifices=tuple(permanents[index].saga for index in saga),
        deathtouch_checks=tuple(deathtouch),
    )


def evaluate_state_based_actions(
    *,
    permanents: Iterable[PermanentSnapshot],
    objects: Iterable[ObjectSnapshot],
    influence: InfluenceSnapshot | None = None,
) -> StateBasedActionBatch:
    """Evaluate the implemented CR 704 object and permanent subset.

    Every input must be captured from the same authoritative state.  Tokens
    and noncard copies cease to exist; they do not move to ``outside`` as a
    second zone-change event.
    """
    # The native batch ABI has no asymmetric reach masks.
    if influence is None and _quorune_rules_native is not None and type(permanents) in (list, tuple) and type(objects) in (list, tuple):
        native = _native_state_based_batch(permanents, objects)
        if native is not None:
            return native


    permanent_batch = evaluate_permanent_state_based_actions(permanents, influence=influence)
    cease: set[str] = set()
    for value in objects:
        zone = str(value.zone).casefold()
        if zone == "outside":
            continue
        if value.is_token and zone != "battlefield":
            cease.add(value.object_id)
        if value.is_spell_copy and zone != "stack":
            cease.add(value.object_id)
        if (
            value.is_card_copy
            and zone not in {"stack", "battlefield"}
            and not (zone=='exile' and value.retained_prepare_spell is True)
        ):
            cease.add(value.object_id)
    return StateBasedActionBatch(
        put_in_graveyard=permanent_batch.put_in_graveyard,
        destroy=permanent_batch.destroy,
        detach=permanent_batch.detach,
        counter_pairs_to_remove=(
            permanent_batch.counter_pairs_to_remove
        ),
        counter_maximums_to_remove=(
            permanent_batch.counter_maximums_to_remove
        ),
        cease=tuple(sorted(cease)),
        world_rule=permanent_batch.world_rule,
        saga_sacrifices=permanent_batch.saga_sacrifices,
        deathtouch_checks=permanent_batch.deathtouch_checks,
    )
