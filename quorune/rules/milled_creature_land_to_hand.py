from __future__ import annotations

"""Return a chosen public subset of one committed controller Mill."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from .committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects
from .milled_permanent_battlefield import MilledPermanent


MILL_HAND_CAPABILITY = "zone.mill.committed_creature_land_hand_choice"
MILL_HAND_KIND = "choose_up_to_two_creature_or_land_to_hand"
MILL_ATTACK_LAND_CAPABILITY = "zone.mill.committed_attack_land_hand_choice"
MILL_ATTACK_LAND_KIND = "attack_choose_one_land_to_hand"
MILL_ATTACK_LAND_TEMPLATE = "mill-committed-attack-land-hand-choice-v1"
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

    def eligible(self, types, subtypes=(), mana_value=None):
        return eligible_milled_hand_card(types)

    def receipt(self, candidates):
        return {"schema_version": self.schema_version, "candidates": candidates}

    def no_selection_effects(self):
        return ()

    def from_committed_result(self, host, result):
        from ..milling import current_public_milled_cards

        candidates = []
        for card in current_public_milled_cards(host, result):
            visible = host._effective_card_data(card)
            types, subtypes, _ = host._type_parts(str(visible.get("type_line") or ""))
            if self.eligible(types, subtypes, visible.get("mana_value")):
                candidates.append(MilledPermanent(
                    card.ref, card.object_id, card.logical_object_id, card.zone, card.zone_change_counter,
                ).to_dict())
        if not candidates:
            return CommittedQuantityFollowup(self.no_selection_effects())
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

    def eligible(self, types, subtypes=(), mana_value=None):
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

    def eligible(self, types, subtypes=(), mana_value=None):
        return "creature" in types


_HAND_SPECS = (MillCreatureLandToHand, MillAttackLandToHand, MillRequiredCreatureToHand)
_HAND_SPECS_BY_KIND = {spec.kind: spec for spec in _HAND_SPECS}
_HAND_SPECS_BY_VERSION = {spec.schema_version: spec for spec in _HAND_SPECS}


def committed_mill_hand_followup(value):
    from .qualified_mill_hand import KIND, QualifiedMillHandToHand
    from .mill_hand_choice_fallback import KIND as FALLBACK_KIND, MillHandChoiceWithFallback

    kind = value.get("kind") if isinstance(value, Mapping) else None
    if kind == FALLBACK_KIND:
        return MillHandChoiceWithFallback.from_dict(value)
    if kind == KIND:
        return QualifiedMillHandToHand.from_dict(value)
    if type(kind) is not str or kind not in _HAND_SPECS_BY_KIND:
        raise ValueError("Committed Mill hand subset has an unsupported result")
    return _HAND_SPECS_BY_KIND[kind].from_dict(value)


def uses_milled_creature_land_to_hand(effect):
    from .qualified_mill_hand import is_qualified_mill_effect
    from .mill_hand_choice_fallback import is_fallback_mill_effect

    if is_qualified_mill_effect(effect) or is_fallback_mill_effect(effect):
        return True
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


def mill_hand_program_dependencies(program):
    from .qualified_mill_hand import CAPABILITY as QUALIFIED, is_qualified_mill_effect, qualified_mill_program_dependencies
    from .mill_hand_choice_fallback import CAPABILITY as FALLBACK, is_fallback_mill_effect, mill_fallback_program_dependencies

    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers, program.target_schema))
                   if uses_milled_creature_land_to_hand(effect) or MILL_HAND_CHOICE in effect or MILL_HAND_MOVE in effect)
    declared = set(program.capability_dependencies)
    if FALLBACK in declared or any(is_fallback_mill_effect(effect) for effect in marked):
        return mill_fallback_program_dependencies(program, marked)
    if QUALIFIED in declared or any(is_qualified_mill_effect(effect) for effect in marked):
        return qualified_mill_program_dependencies(program, marked)
    if not marked and not declared.intersection({
        MILL_HAND_CAPABILITY, MILL_ATTACK_LAND_CAPABILITY, MILL_REQUIRED_CREATURE_CAPABILITY,
    }):
        return ()
    dependencies = mill_hand_node_capabilities(marked, None)
    if dependencies == ATTACK_LAND_DEPENDENCIES:
        if (MILL_REQUIRED_CREATURE_CAPABILITY in declared or tuple(program.effects) != marked
                or program.handlers or program.target_schema is not None
                or program.cost_schema is not None or program.trigger_limit is not None
                or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or program.event_condition != {"field": "card", "op": "eq", "value": "$source.ref"}):
            raise ValueError("Committed Mill land selection requires its original source attack trigger")
        return dependencies
    if dependencies == REQUIRED_CREATURE_DEPENDENCIES:
        if (tuple(program.effects) != marked or program.target_schema is not None or program.cost_schema is not None
                or program.handlers or program.event_condition is not None or program.trigger_limit is not None
                or (program.event, program.active_zone) != ("resolve", "stack")
                or not program.ability_id.startswith("spell:")):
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
    from .qualified_mill_hand import VERSION, QualifiedMillHandToHand
    from .mill_hand_choice_fallback import VERSION as FALLBACK_VERSION, MillHandChoiceWithFallback

    if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
            or not isinstance(value.get("candidates"), (tuple, list))):
        raise ValueError("Committed Mill hand candidates require their public occurrence receipt")
    version = value["schema_version"]
    if version == FALLBACK_VERSION and set(value) == {"schema_version", "candidates", "count", "selector", "fallback"}:
        spec = MillHandChoiceWithFallback(value["count"], value["selector"], value["fallback"])
    elif version == VERSION and set(value) == {"schema_version", "candidates", "count", "selector"}:
        spec = QualifiedMillHandToHand(value["count"], value["selector"])
    elif version in _HAND_SPECS_BY_VERSION and set(value) == {"schema_version", "candidates"}:
        spec = _HAND_SPECS_BY_VERSION[version]()
    else:
        raise ValueError("Committed Mill hand candidates require their exact receipt version")
    candidates = tuple(MilledPermanent.from_dict(row) for row in value["candidates"])
    if (not candidates or (version in {1, 2} and len(candidates) > spec.count)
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
    from .qualified_mill_hand import QualifiedMillHandToHand, qualified_move_requires_original_program
    from .mill_hand_choice_fallback import MillHandChoiceWithFallback, fallback_move_requires_original_program

    if isinstance(spec, MillHandChoiceWithFallback):
        return fallback_move_requires_original_program(host, item, spec)
    if isinstance(spec, QualifiedMillHandToHand):
        return qualified_move_requires_original_program(host, item, spec)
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
        visible = host._effective_card_data(card)
        types, subtypes, _ = host._type_parts(str(visible.get("type_line") or ""))
        if not spec.eligible(types, subtypes, visible.get("mana_value")):
            raise GameRuleError("Committed Mill hand movement lost the selected card type")
        cards.append(card)
    return host.move_objects_simultaneously_intent(MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=tuple(card.ref for card in cards),
        expected_zones=tuple(dict.fromkeys(card.zone for card in cards)), destination="hand",
        reason=reason, owned_only=True, replacement_selections=tuple(selections),
    ))
