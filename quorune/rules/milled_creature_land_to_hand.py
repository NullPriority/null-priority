from __future__ import annotations

"""Return a chosen public subset of one committed controller Mill."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects
from .milled_permanent_battlefield import MilledPermanent
from .spell_closure_common import is_unconditional_direct_spell_program


MILL_HAND_CAPABILITY = "zone.mill.committed_creature_land_hand_choice"
MILL_HAND_KIND = "choose_up_to_two_creature_or_land_to_hand"
MILL_ATTACK_LAND_CAPABILITY = "zone.mill.committed_attack_land_hand_choice"
MILL_ATTACK_LAND_KIND = "attack_choose_one_land_to_hand"
MILL_ATTACK_LAND_TEMPLATE = "mill-committed-attack-land-hand-choice-v1"
MILL_ATTACK_ARTIFACT_TEMPLATE = "mill-committed-attack-artifact-creature-or-vehicle-hand-choice-v1"
_ATTACK_HAND_SELECTOR = "artifact creature or vehicle"
MILL_REQUIRED_CREATURE_CAPABILITY = "zone.mill.committed_required_creature_hand_choice"
MILL_REQUIRED_CREATURE_KIND = "require_one_creature_to_hand"
MILL_REQUIRED_CREATURE_TEMPLATE = "mill-committed-required-creature-hand-choice-v1"
MILL_HAND_CHOICE = "committed_mill_hand_choice"
MILL_HAND_MOVE = "committed_mill_hand_move"
MILL_COUNT = 4
MAXIMUM = 2
DEPENDENCIES = (
    "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY, MILL_HAND_CAPABILITY,
    "zone.change.destination_replacement",
)
ATTACK_LAND_DEPENDENCIES = (
    "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY, MILL_ATTACK_LAND_CAPABILITY,
    "zone.change.destination_replacement",
)
REQUIRED_CREATURE_DEPENDENCIES = (
    "zone.mill.fixed", PUBLIC_MILLED_CARDS_CAPABILITY, MILL_REQUIRED_CREATURE_CAPABILITY,
    "zone.change.destination_replacement",
)


def eligible_milled_hand_card(types):
    return bool({"creature", "land"}.intersection(types))


@dataclass(frozen=True, slots=True)
class MillCreatureLandToHand:
    schema_version = 1
    kind = MILL_HAND_KIND
    count = MILL_COUNT
    minimum = 0
    maximum = MAXIMUM
    dependencies = DEPENDENCIES
    prompt = "Put up to two milled creature or land cards into your hand."

    def to_dict(self):
        return {"schema_version": self.schema_version, "kind": self.kind}

    @classmethod
    def from_dict(cls, value):
        result = cls()
        if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
                or dict(value) != result.to_dict()):
            raise ValueError("Committed Mill hand subset has an unsupported result")
        return result

    def effect(self):
        return {"op": "mill", "player": "$controller", "count": self.count, "followup": self.to_dict()}

    def eligible(self, types, subtypes=(), keywords=()):
        return eligible_milled_hand_card(types)

    def receipt(self, candidates):
        return {"schema_version": self.schema_version, "candidates": candidates}

    def from_committed_result(self, host, result):
        from ..milling import current_public_milled_cards

        candidates = []
        for card in current_public_milled_cards(host, result):
            if _eligible_card(host, self, card):
                candidates.append(MilledPermanent(
                    card.ref, card.object_id, card.logical_object_id, card.zone, card.zone_change_counter,
                ).to_dict())
        if not candidates:
            return CommittedQuantityFollowup(())
        return CommittedQuantityFollowup((FrozenMap({
            "op": "choose_option", "player": result.player,
            MILL_HAND_CHOICE: self.receipt(candidates),
        }),))


@dataclass(frozen=True, slots=True)
class MillAttackLandToHand(MillCreatureLandToHand):
    schema_version = 2
    kind = MILL_ATTACK_LAND_KIND
    count = 3
    maximum = 1
    dependencies = ATTACK_LAND_DEPENDENCIES
    prompt = "Put a milled land card into your hand."

    def eligible(self, types, subtypes=(), keywords=()):
        return "land" in types


@dataclass(frozen=True, slots=True)
class MillRequiredCreatureToHand(MillCreatureLandToHand):
    schema_version = 3
    kind = MILL_REQUIRED_CREATURE_KIND
    count = 5
    minimum = 1
    maximum = 1
    dependencies = REQUIRED_CREATURE_DEPENDENCIES
    prompt = "Choose one creature card from the committed Mill to put into your hand."

    def eligible(self, types, subtypes=(), keywords=()):
        return "creature" in types


def _eligible_card(host, spec, card):
    data = host._effective_card_data(card)
    types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
    return spec.eligible(types, subtypes, data.get("keywords") or ())


@dataclass(frozen=True, slots=True, kw_only=True)
class FilteredMillHandChoice(MillCreatureLandToHand):
    schema_version = 4
    kind = "filtered_public_mill_to_hand"
    count: int
    minimum: int
    maximum: int
    selector: str

    def __post_init__(self):
        if (type(self.selector) is not str or any(type(n) is not int or not 0 <= n <= 5
                for n in (self.count, self.minimum, self.maximum))
                or not native.ScopedCommittedMill.valid_hand_filter(self.count, self.minimum, self.maximum, self.selector)):
            raise ValueError("Unsupported Mill count and hand selection")

    @property
    def attack_only(self):
        return self.selector == _ATTACK_HAND_SELECTOR

    @property
    def prompt(self):
        if self.attack_only:
            return "You may put one milled artifact creature card or Vehicle card into your hand."
        amount = "one" if self.minimum else f"up to {self.maximum}"
        noun = "card" if self.maximum == 1 else "cards"
        return f"Put {amount} milled {self.selector} {noun} into your hand."

    def to_dict(self):
        return {"schema_version": self.schema_version, "kind": self.kind, "count": self.count,
                "minimum": self.minimum, "maximum": self.maximum, "selector": self.selector}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("Missing Mill selection")
        result = cls(**{key: value.get(key) for key in ("count", "minimum", "maximum", "selector")})
        if type(value.get("schema_version")) is not int or dict(value) != result.to_dict():
            raise ValueError("Unrecognized Mill selection")
        return result

    def eligible(self, types, subtypes=(), keywords=()):
        return native.ScopedCommittedMill.hand_card_matches(self.selector, tuple(types), tuple(subtypes),
                                                     any(k.casefold() == "changeling" for k in keywords))

    def receipt(self, candidates):
        return {"schema_version": self.schema_version, "choice": self.to_dict(), "candidates": candidates}


_HAND_SPECS = (MillCreatureLandToHand, MillAttackLandToHand, MillRequiredCreatureToHand, FilteredMillHandChoice)
_HAND_SPECS_BY_KIND = {spec.kind: spec for spec in _HAND_SPECS}
_HAND_SPECS_BY_VERSION = {spec.schema_version: spec for spec in _HAND_SPECS}


def committed_mill_hand_followup(value):
    kind = value.get("kind") if isinstance(value, Mapping) else None
    if type(kind) is not str or kind not in _HAND_SPECS_BY_KIND:
        raise ValueError("Committed Mill hand subset has an unsupported result")
    return _HAND_SPECS_BY_KIND[kind].from_dict(value)


def uses_milled_creature_land_to_hand(effect):
    followup = effect.get("followup")
    kind = followup.get("kind") if isinstance(followup, Mapping) else None
    return effect.get("op") == "mill" and type(kind) is str and kind in _HAND_SPECS_BY_KIND


def mill_hand_node_capabilities(effects, target_schema):
    if len(effects) != 1 or target_schema is not None or not uses_milled_creature_land_to_hand(effects[0]):
        return ()
    effect, = effects
    try:
        spec = committed_mill_hand_followup(effect["followup"])
    except (TypeError, ValueError, KeyError):
        return ()
    return spec.dependencies if type(effect.get("count")) is int and FrozenMap(effect) == FrozenMap(spec.effect()) else ()


def _is_source_attack_mill(program, marked):
    return (tuple(program.effects) == marked and not program.handlers
            and program.target_schema is None and program.cost_schema is None and program.trigger_limit is None
            and (program.event, program.active_zone) == ("creature.attacks", "battlefield")
            and CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
            and program.event_condition == {"field": "card", "op": "eq", "value": "$source.ref"})


def mill_hand_program_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if uses_milled_creature_land_to_hand(effect) or MILL_HAND_CHOICE in effect or MILL_HAND_MOVE in effect)
    declared = set(program.capability_dependencies)
    if not marked and not declared.intersection({
        MILL_HAND_CAPABILITY, MILL_ATTACK_LAND_CAPABILITY, MILL_REQUIRED_CREATURE_CAPABILITY,
    }):
        return ()
    dependencies = mill_hand_node_capabilities(marked, None)
    if dependencies == DEPENDENCIES and marked[0]["followup"].get("kind") == FilteredMillHandChoice.kind:
        if marked[0]["followup"]["selector"] == _ATTACK_HAND_SELECTOR:
            if (not _is_source_attack_mill(program, marked)
                    or type(program.ability_id) is not str or not program.ability_id.startswith("trigger:")
                    or program.destination is not None or program.requires_arbiter
                    or declared.intersection({MILL_ATTACK_LAND_CAPABILITY, MILL_REQUIRED_CREATURE_CAPABILITY})):
                raise ValueError("Filtered attack Mill requires the original source attack trigger")
            return dependencies
        from ..shared_type_doors import DOOR_UNLOCKED_EVENT, ROOM_UNLOCK_EVENT_CAPABILITY

        site = (program.event, program.active_zone)
        door = site == (DOOR_UNLOCKED_EVENT, "battlefield")
        follow = tuple(program.effects)[1:]
        if (tuple(program.effects)[:1] != marked or program.target_schema is not None or program.trigger_limit is not None
                or (not door and program.event_condition is not None)):
            raise ValueError("A filtered Mill requires its original single, untargeted instruction")
        if follow:
            if (site != ("resolve", "stack") or marked[0]["followup"]["selector"] != "permanent"
                    or len(follow) != 1 or type(follow[0].get("delta")) is not int
                    or follow[0].get("delta") not in (1, 2)
                    or dict(follow[0]) != {"op": "life", "player": "$controller", "delta": follow[0]["delta"]}):
                raise ValueError("A filtered Mill supports only a separate fixed life gain")
            dependencies = (*dependencies, "life.change.effect")
        if door:
            from .room_unlock import room_runtime_dependencies

            if (program.handlers or program.cost_schema is not None or program.destination is not None
                    or ROOM_UNLOCK_EVENT_CAPABILITY not in room_runtime_dependencies(program)):
                raise ValueError("Mill requires the original door and its unlocking controller")
            return (*dependencies, ROOM_UNLOCK_EVENT_CAPABILITY)
        if site == ("activate", "battlefield"):
            if (not program.cost_schema or len(program.handlers) != 1
                    or program.handlers[0].get("handler_id") != "activation.catalog.pinned.v1"):
                raise ValueError("A Mill activation requires its original paid cost")
        elif (program.handlers or program.cost_schema is not None or not (
                site == ("resolve", "stack") and program.ability_id.startswith("spell:")
                or site == ("permanent.enter.self", "battlefield") and program.ability_id.startswith("trigger:"))):
            raise ValueError("Unsupported source for a filtered Mill")
        return dependencies
    if dependencies == ATTACK_LAND_DEPENDENCIES:
        if MILL_REQUIRED_CREATURE_CAPABILITY in declared or not _is_source_attack_mill(program, marked):
            raise ValueError("Committed Mill land selection requires its original source attack trigger")
        return dependencies
    if dependencies == REQUIRED_CREATURE_DEPENDENCIES:
        if (tuple(program.effects) != marked or program.target_schema is not None
                or not is_unconditional_direct_spell_program(program) or program.trigger_limit is not None):
            raise ValueError("Required creature return needs its complete untargeted resolving spell")
        return dependencies
    if (dependencies != DEPENDENCIES or declared.intersection({
        MILL_ATTACK_LAND_CAPABILITY, MILL_REQUIRED_CREATURE_CAPABILITY,
    })
            or program.handlers or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Committed Mill hand selection requires its complete nontargeted spell instruction")
    if tuple(program.effects) == marked and program.target_schema is None and program.cost_schema is None:
        return DEPENDENCIES
    schema = program.target_schema or {}
    modes = schema.get("modes") or {}
    if (not program.effects and isinstance(modes, Mapping) and any(
            tuple(mode.get("effects", ())) == marked and not mode.get("groups")
            for mode in modes.values() if isinstance(mode, Mapping))):
        return DEPENDENCIES
    raise ValueError("Committed Mill hand selection requires one original untargeted spell mode")


def decode_committed_mill_hand_candidates(value):
    filtered = isinstance(value, Mapping) and value.get("schema_version") == FilteredMillHandChoice.schema_version
    keys = {"schema_version", "candidates", "choice"} if filtered else {"schema_version", "candidates"}
    if (not isinstance(value, Mapping) or set(value) != keys
            or type(value["schema_version"]) is not int or value["schema_version"] not in _HAND_SPECS_BY_VERSION
            or not isinstance(value["candidates"], (tuple, list))):
        raise ValueError("Committed Mill hand candidates require their public occurrence receipt")
    spec = (FilteredMillHandChoice.from_dict(value["choice"]) if filtered
            else _HAND_SPECS_BY_VERSION[value["schema_version"]]())
    candidates = tuple(MilledPermanent.from_dict(row) for row in value["candidates"])
    # The mandatory form can receive extra public cards from Mill amount replacements.
    if (not candidates or (not filtered and not spec.minimum and len(candidates) > spec.count)
            or len({row.ref for row in candidates}) != len(candidates)
            or len({row.object_id for row in candidates}) != len(candidates)):
        raise ValueError("Committed Mill hand candidates require distinct actual moved cards")
    return spec, candidates


def mill_hand_choice(effect, *, actor):
    if (set(effect) != {"op", "player", MILL_HAND_CHOICE}
            or effect["op"] != "choose_option" or effect["player"] != actor):
        raise ValueError("Committed Mill hand choice belongs to the original resolving controller")
    return decode_committed_mill_hand_candidates(effect[MILL_HAND_CHOICE])


def mill_hand_choice_candidates(effect, *, actor):
    return mill_hand_choice(effect, actor=actor)[1]


def is_committed_mill_hand_subset_choice(effect):
    # The older paid return uses the same key with a list of public cards.
    return isinstance(effect.get(MILL_HAND_CHOICE), Mapping)


def _hand_move_requires_original_program(host, item, spec):
    if isinstance(spec, FilteredMillHandChoice):
        if spec.attack_only and (item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks"):
            return False
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        return (program is not None and host.semantic_program_is_current_trusted(program)
                and set(spec.dependencies) <= set(mill_hand_program_dependencies(program))
                and FrozenMap(program.effects[0]) == FrozenMap(spec.effect()))
    if isinstance(spec, MillRequiredCreatureToHand):
        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        return (item.kind in {"spell", "spell_copy"} and program is not None
                and host.semantic_program_is_current_trusted(program)
                and mill_hand_program_dependencies(program) == REQUIRED_CREATURE_DEPENDENCIES)
    if not isinstance(spec, MillAttackLandToHand):
        return item.kind in {"spell", "spell_copy"}
    if item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks":
        return False
    program = host.semantics.get(item.semantic_key)
    return (program is not None and host.semantic_program_is_current_trusted(program)
            and mill_hand_program_dependencies(program) == ATTACK_LAND_DEPENDENCIES)


def move_committed_mill_subset_to_hand(host, effect, *, actor, reason):
    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent

    item = host.state.stack[-1] if host.state.stack else None
    selections = effect.get("_replacement_selections", ())
    receipt = effect.get(MILL_HAND_MOVE)
    original_required = ("Committed Mill land movement requires its resolving attack trigger"
                         if isinstance(receipt, Mapping) and receipt.get("schema_version") == 2
                         else "Committed Mill hand movement requires its resolving spell")
    if (set(effect) - {"op", "player", MILL_HAND_MOVE, "reason", "_runtime_source", "_replacement_selections"}
            or effect.get("player") != actor or not isinstance(selections, (tuple, list))
            or item is None
            or item.controller != actor or item.context.get("currently_resolving") is not True):
        raise GameRuleError(original_required)
    try:
        spec, rows = decode_committed_mill_hand_candidates(receipt)
        if not _hand_move_requires_original_program(host, item, spec):
            raise ValueError(original_required)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if len(rows) > spec.maximum:
        raise GameRuleError("Committed Mill hand movement exceeds its permitted subset")
    cards = []
    for row in rows:
        card = host.state.cards.get(row.object_id)
        if (card is None or card.ref != row.ref or card.zone != row.zone or card.owner != actor
                or card.logical_object_id != row.logical_object_id or not card.is_card_object or card.face_down):
            raise GameRuleError("Committed Mill hand movement lost a selected public card")
        if not _eligible_card(host, spec, card):
            raise GameRuleError("Committed Mill hand movement lost the selected card type")
        cards.append(card)
    return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=tuple(card.ref for card in cards),
        expected_zones=tuple(dict.fromkeys(card.zone for card in cards)), destination="hand",
        reason=reason, owned_only=True, replacement_selections=tuple(selections),
    ))
