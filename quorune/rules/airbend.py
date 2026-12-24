"""Airbend permanents and spells in one batch and bind each arriving card's exile price."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import ResolutionEffectSource, matching_battlefield_objects
from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..target_cardinality import ANY_NUMBER_TARGET_CAPABILITY, AnnouncedTargetCardinality
from ..temporary_cast_rule_model import MECHANIC as CAST_RULE_MECHANIC, opponents_nonhand_until_next_turn_effect
from ..util import mana_cost_to_vector
from .effect_shape_walkers import nested_effects


FIELD = "airbend_other_creatures"
TARGETED_FIELD = "airbend_selected_permanents"
TARGETED_CREATURE_VERSION = 2
OTHER_CREATURE_VERSION = 3
SINGLE_NONLAND_DRAW_VERSION = 4
MODAL_CONTROLLED_CREATURE_VERSION = 5
MODAL_CONTROLLED_CREATURE_CAPABILITY = "keyword_action.airbend_modal_controlled_creature"
MODAL_CONTROLLED_CREATURE_TEMPLATE = "airbend-required-modal-controlled-creature-v1"
CAPABILITY = "keyword_action.airbend_creature_set"
TARGETED_CAPABILITY = "keyword_action.airbend_targeted_permanent_set"
SINGLE_CREATURE_CAPABILITY = "keyword_action.airbend_optional_creature_entry"
OTHER_CREATURE_CAPABILITY = "keyword_action.airbend_other_creature_entry"
TARGETED_TEMPLATE = "airbend-targeted-controlled-nonlands-entry-v1"
SINGLE_CREATURE_TEMPLATE = "airbend-optional-creature-entry-v1"
OTHER_CREATURE_TEMPLATE = "airbend-required-other-creature-entry-v1"
CAST_CAPABILITY = "casting.lifecycle.airbend_exile_incarnation"
PERMISSION_FIELD = "airbend_exile_permission"
AIRBEND_EVENT = "player.airbends"
TEMPLATE = "airbend-except-optional-creature-next-turn-cast-rule-v1"
_EXCEPTED = "airbend_excepted_incarnation"
_CREATURES = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))


@dataclass(frozen=True, slots=True)
class AirbendCastPermission:
    owner: str
    logical_object_id: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.owner, self.logical_object_id)):
            raise ValueError("Airbend cast permission requires an owner and exact exile incarnation")

    def to_dict(self):
        return {"schema_version": 1, "owner": self.owner, "logical_object_id": self.logical_object_id}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "owner", "logical_object_id"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Airbend exile permission has a closed identity record")
        return cls(value["owner"], value["logical_object_id"])


def current_airbend_cast_permission(card, actor):
    return _current_exile_permission(card, actor, PERMISSION_FIELD)


def _current_exile_permission(card, actor, permission_field):
    if card.zone != "exile" or card.owner != actor or card.face_down or not card.is_card_object:
        return None
    try:
        permission = AirbendCastPermission.from_dict(card.annotations.get(permission_field))
    except (TypeError, ValueError):
        return None
    return permission if (permission.owner, permission.logical_object_id) == (actor, card.logical_object_id) else None


def airbend_cast_option(card, actor):
    if current_airbend_cast_permission(card, actor) is None:
        return None
    requirements, _ = mana_cost_to_vector("{2}")
    return {"id": "airbend", "kind": "alternate", "label": "Airbend {2}", "requirements": requirements,
            "source_zone": "exile", "x_value_policy": "zero"}


def airbend_optional_creature_schema():
    return {"groups": [{"id": "target", "zones": ["battlefield"], "categories": ["permanent"],
                        "types_any": ["creature"], "min": 0, "max": 1}]}


def airbend_excluding_optional_creature_effect():
    return {"op": "exile_all", FIELD: 1}


def airbend_targeted_nonland_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"],
        "controller_relation": "you", "source_exclusion": True,
        "count_parameter": AnnouncedTargetCardinality(selection="up_to", parameter="any_number", schema_version=2).to_dict(),
    }


def airbend_targeted_nonland_effect():
    return {"op": "exile_all", TARGETED_FIELD: 1, "cards": "$targets"}


def airbend_targeted_creature_effect():
    return {"op": "exile_all", TARGETED_FIELD: TARGETED_CREATURE_VERSION, "cards": "$targets"}


def airbend_targeted_creature_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "up_to": 1}


def airbend_other_creature_effect():
    return {"op": "exile_all", TARGETED_FIELD: OTHER_CREATURE_VERSION, "cards": "$targets"}


def airbend_other_creature_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "source_exclusion": True, "count": 1}


def airbend_modal_controlled_creature_effect():
    return {"op": "exile_all", TARGETED_FIELD: MODAL_CONTROLLED_CREATURE_VERSION, "cards": "$targets"}


def airbend_modal_controlled_creature_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
            "controller_relation": "you", "count": 1}


def airbend_nonland_draw_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_none": ["land"], "count": 1}


def airbend_nonland_draw_effects():
    return (
        {"op": "exile_all", TARGETED_FIELD: SINGLE_NONLAND_DRAW_VERSION, "cards": "$targets"},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    )


def uses_airbend_creature_set(effect):
    return isinstance(effect, Mapping) and (FIELD in effect or TARGETED_FIELD in effect)


def airbend_effect_payload_dependencies(effect):
    if not uses_airbend_creature_set(effect):
        return ()
    targeted = TARGETED_FIELD in effect
    field = TARGETED_FIELD if targeted else FIELD
    from .owner_cast_exile import (
        OWNER_VERSION,
        SOUL_PARTITION_VERSION,
        owner_payload_dependencies,
        soul_partition_payload_dependencies,
    )
    if targeted and effect[field] == OWNER_VERSION:
        return owner_payload_dependencies(effect)
    if targeted and effect[field] == SOUL_PARTITION_VERSION:
        return soul_partition_payload_dependencies(effect)
    if targeted and effect[field] == OTHER_CREATURE_VERSION:
        expected, capability = airbend_other_creature_effect(), OTHER_CREATURE_CAPABILITY
    elif targeted and effect[field] == TARGETED_CREATURE_VERSION:
        expected, capability = airbend_targeted_creature_effect(), SINGLE_CREATURE_CAPABILITY
    elif targeted and effect[field] == MODAL_CONTROLLED_CREATURE_VERSION:
        expected, capability = airbend_modal_controlled_creature_effect(), MODAL_CONTROLLED_CREATURE_CAPABILITY
    elif targeted and effect[field] == SINGLE_NONLAND_DRAW_VERSION:
        expected, capability = airbend_nonland_draw_effects()[0], TARGETED_CAPABILITY
    elif targeted:
        expected, capability = airbend_targeted_nonland_effect(), TARGETED_CAPABILITY
    else:
        expected, capability = airbend_excluding_optional_creature_effect(), CAPABILITY
    if type(effect[field]) is not int or FrozenMap(effect) != FrozenMap(expected):
        raise ValueError("Airbend requires an exact closed set instruction")
    return capability, CAST_CAPABILITY, "zone.move.fixed_public_set", "zone.change.destination_replacement"


def _targeted_airbend_dependencies(effect, target_schema, cost_schema):
    from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

    if cost_schema is not None or not isinstance(target_schema, Mapping):
        return ()
    version = effect.get(TARGETED_FIELD)
    from .owner_cast_exile import (
        OWNER_VERSION,
        SOUL_PARTITION_VERSION,
        owner_node_dependencies,
        soul_partition_node_dependencies,
    )
    if version == OWNER_VERSION:
        return owner_node_dependencies(effect, target_schema)
    if version == SOUL_PARTITION_VERSION:
        return soul_partition_node_dependencies(effect, target_schema)
    if version == MODAL_CONTROLLED_CREATURE_VERSION:
        if (type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != FrozenMap(airbend_modal_controlled_creature_schema())):
            return ()
        try:
            required = airbend_effect_payload_dependencies(effect)
            return (*required, "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema))
        except (TypeError, ValueError, KeyError):
            return ()
    if version == OTHER_CREATURE_VERSION:
        if (type(target_schema.get("count")) is not int or target_schema.get("source_exclusion") is not True
                or FrozenMap(target_schema) != FrozenMap(airbend_other_creature_schema())):
            return ()
        try:
            required = airbend_effect_payload_dependencies(effect)
            return (*required, "target.revalidate_resolution", *direct_target_predicate_capabilities(target_schema))
        except (TypeError, ValueError, KeyError):
            return ()
    single = version == TARGETED_CREATURE_VERSION
    expected = airbend_targeted_creature_schema() if single else airbend_targeted_nonland_schema()
    if FrozenMap(target_schema) != FrozenMap(expected):
        return ()
    if single and type(target_schema["up_to"]) is not int:
        return ()
    if not single and target_schema["source_exclusion"] is not True:
        return ()
    try:
        required = airbend_effect_payload_dependencies(effect)
        if not single:
            AnnouncedTargetCardinality.from_dict(target_schema["count_parameter"])
        cardinality = () if single else (ANY_NUMBER_TARGET_CAPABILITY,)
        field = "up_to" if single else "count_parameter"
        singular = {key: value for key, value in target_schema.items() if key != field}
        singular["count"] = 1
        predicates = direct_target_predicate_capabilities(singular)
    except (TypeError, ValueError, KeyError):
        return ()
    return (*required, *cardinality, "target.revalidate_resolution", *predicates)


def airbend_node_capabilities(effects, target_schema, cost_schema):
    if not any(uses_airbend_creature_set(effect) for effect in effects):
        return None
    if any(effect.get(TARGETED_FIELD) == SINGLE_NONLAND_DRAW_VERSION for effect in effects):
        from .node_capability_shapes import fixed_draw_node_capabilities
        from .permanent_predicate_capability_shapes import direct_target_predicate_capabilities

        if (len(effects) != 2 or cost_schema is not None
                or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
                or FrozenMap(target_schema) != FrozenMap(airbend_nonland_draw_schema())
                or type(effects[0].get(TARGETED_FIELD)) is not int
                or tuple(FrozenMap(effect) for effect in effects) != tuple(map(FrozenMap, airbend_nonland_draw_effects()))):
            return ()
        draw = fixed_draw_node_capabilities(
            effects=effects[1:], target_schema=None, mechanic_ids=("cr-121-drawing-a-card",),
        )
        return (*airbend_effect_payload_dependencies(effects[0]), *draw, "target.revalidate_resolution",
                *direct_target_predicate_capabilities(target_schema)) if draw else ()
    if any(TARGETED_FIELD in effect for effect in effects):
        return _targeted_airbend_dependencies(effects[0], target_schema, cost_schema) if len(effects) == 1 else ()
    if (len(effects) != 2 or cost_schema is not None
            or FrozenMap(target_schema or {}) != FrozenMap(airbend_optional_creature_schema())
            or any(type(target_schema["groups"][0][key]) is not int for key in ("min", "max"))
            or not uses_airbend_creature_set(effects[0])
            or FrozenMap(effects[1]) != FrozenMap(opponents_nonhand_until_next_turn_effect())):
        return ()
    from .temporary_cast_restrictions import temporary_cast_node_capabilities

    try:
        body = airbend_effect_payload_dependencies(effects[0])
        restriction = temporary_cast_node_capabilities(effects=(effects[1],), target_schema=None, mechanic_ids=(CAST_RULE_MECHANIC,))
    except (TypeError, ValueError, KeyError):
        return ()
    return (*body, "target.revalidate_resolution", *restriction) if restriction else ()


def _modal_controlled_airbend_branch(program):
    schema = program.target_schema or {}
    modes = schema.get("modes")
    if not isinstance(modes, Mapping):
        return None
    marked = [
        (mode, row) for mode, row in modes.items() if isinstance(row, Mapping)
        and any(effect.get(TARGETED_FIELD) == MODAL_CONTROLLED_CREATURE_VERSION
                for effect in nested_effects(row.get("effects", ())))
    ]
    if not marked and MODAL_CONTROLLED_CREATURE_CAPABILITY not in program.capability_dependencies:
        return None
    if (len(marked) != 1 or set(schema) != {"mode_count", "modes"} or type(schema["mode_count"]) is not int
            or schema["mode_count"] != 1 or len(modes) != 2
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.effects or program.handlers
            or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("Controlled modal Airbend requires one ordinary choose-one spell branch")
    mode, branch = marked[0]
    target = {key: value for key, value in branch.items() if key not in {"effects", "mechanics"}}
    required = airbend_node_capabilities(branch["effects"], target, None)
    if not required or tuple(branch["mechanics"]) != ("cr-115-targets",):
        raise ValueError("Controlled modal Airbend requires the original creature target and exact result")
    return mode, required


def airbend_creature_set_program_dependencies(program):
    if modal := _modal_controlled_airbend_branch(program):
        return modal[1]
    if not any(uses_airbend_creature_set(effect) for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = airbend_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    from .owner_cast_exile import OWNER_CAPABILITY, SOUL_PARTITION_VERSION, owner_program_dependencies
    if OWNER_CAPABILITY in required or OWNER_CAPABILITY in program.capability_dependencies:
        if (
            len(program.effects) == 1
            and program.effects[0].get(TARGETED_FIELD) == SOUL_PARTITION_VERSION
            and (program.event, program.active_zone) == ("resolve", "stack")
            and program.ability_id.startswith("spell:")
            and not program.handlers
            and program.cost_schema is None
            and program.event_condition is None
        ):
            return required
        return owner_program_dependencies(program, required)
    targeted_entry = ({TARGETED_CAPABILITY, SINGLE_CREATURE_CAPABILITY, OTHER_CREATURE_CAPABILITY}
                      .intersection(required)
                      and program.effects[0].get(TARGETED_FIELD) != SINGLE_NONLAND_DRAW_VERSION)
    expected = ("permanent.enter.self", "battlefield") if targeted_entry else ("resolve", "stack")
    if (not required or (program.event, program.active_zone) != expected
            or program.event_condition is not None or program.handlers):
        raise ValueError("Airbend requires the exact resolution kind and announced target shape")
    return required


def is_closed_airbend_creature_set_program(program):
    try:
        required = airbend_creature_set_program_dependencies(program)
    except (TypeError, ValueError):
        return False
    return bool(required) and set(required).issubset(program.capability_dependencies)


def _excluded_incarnation(host, item, actor):
    if _EXCEPTED not in item.context:
        card = host._resolve_object(actor, item.targets[0], zones={"battlefield"}) if item.targets else None
        item.context[_EXCEPTED] = (ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict()
                                   if card is not None else None)
    value = item.context[_EXCEPTED]
    if bool(item.targets) != (value is not None):
        raise ValueError("Airbend's captured exclusion disagrees with the original target choice")
    if value is None:
        return None
    identity = ContinuousObjectIdentity.from_dict(value)
    card = host.state.cards.get(identity.object_id)
    if card is not None and card.ref != item.targets[0]:
        raise ValueError("Airbend's captured exclusion changed its original object")
    return identity


def _targeted_airbend_cards(host, item, body, *, actor):
    from .owner_cast_exile import SOUL_PARTITION_VERSION

    kinds = ({"spell", "spell_copy"} if body.get(TARGETED_FIELD) in {
        SINGLE_NONLAND_DRAW_VERSION, MODAL_CONTROLLED_CREATURE_VERSION, SOUL_PARTITION_VERSION,
    } else {"triggered_ability"})
    if item.kind not in kinds or item.context.get("targets_revalidated") is not True:
        raise ValueError("Selected Airbend requires its original resolving stack kind and revalidated targets")
    refs = tuple(target for target in item.targets if target is not None)
    if not isinstance(body.get("cards"), (tuple, list)) or tuple(body["cards"]) != refs:
        raise ValueError("Selected Airbend requires exactly its still-legal chosen objects")
    return tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs)


def _airbend_resolution_cards(host, effect, *, actor):
    body = {key: value for key, value in effect.items()
            if key not in {"reason", "_runtime_source", "_replacement_selections"}}
    targeted = TARGETED_FIELD in body
    required = airbend_effect_payload_dependencies({**body, "cards": "$targets"} if targeted else body)
    source = ResolutionEffectSource.from_effect(effect)
    item = host.state.stack[-1] if host.state.stack else None
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.ref != source.stack_ref or item.controller != actor
            or item.context.get("currently_resolving") is not True or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not is_closed_airbend_creature_set_program(program)
            or not set(required) <= set(airbend_creature_set_program_dependencies(program))):
        raise ValueError("Airbend lost its original trusted resolving stack frame")
    if targeted:
        if body[TARGETED_FIELD] == MODAL_CONTROLLED_CREATURE_VERSION:
            modal = _modal_controlled_airbend_branch(program)
            if modal is None or tuple(item.modes) != (modal[0],):
                raise ValueError("Controlled Airbend requires the originally selected spell branch")
        elif program.effects[0].get(TARGETED_FIELD) != body[TARGETED_FIELD]:
            # The nonland entry and draw instructions share a capability.
            # A dependency match alone cannot authorize a different version.
            raise ValueError("Airbend lost its original selected instruction")
        cards = _targeted_airbend_cards(host, item, body, actor=actor)
        if body[TARGETED_FIELD] == MODAL_CONTROLLED_CREATURE_VERSION and (
            len(cards) != 1 or cards[0].controller != actor
        ):
            raise ValueError("Controlled Airbend requires its original current creature you control")
        return cards
    if item.kind not in {"spell", "spell_copy"} or len(item.targets) > 1:
        raise ValueError("Creature-set Airbend requires its resolving spell and one optional target")
    excluded = _excluded_incarnation(host, item, actor)
    return tuple(card for card in matching_battlefield_objects(host, _CREATURES)
                 if ContinuousObjectIdentity(card.object_id, card.logical_object_id) != excluded)


@dataclass(frozen=True, slots=True)
class AirbendSubject:
    """A permanent or spell selected by the resolving instruction."""

    object_id: str
    logical_object_id: str
    stack_ref: str | None = None

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in (self.object_id, self.logical_object_id))
                or self.stack_ref is not None and (type(self.stack_ref) is not str or not self.stack_ref)):
            raise GameRuleError("Airbend requires an exact object identity")

    @classmethod
    def permanent(cls, state, card):
        if (card is None or state.cards.get(card.object_id) is not card or card.zone != "battlefield"
                or card.phased_out):
            raise GameRuleError("Airbend requires a current permanent")
        return cls(card.object_id, card.logical_object_id)

    @classmethod
    def spell(cls, state, ref):
        matches = [item for item in state.stack if item.ref == ref]
        item = matches[0] if len(matches) == 1 else None
        if (type(ref) is not str or not ref or item is None
                or item.kind not in {"spell", "spell_copy"}
                or item.context.get("currently_resolving")):
            raise GameRuleError("Airbend requires another current spell")
        card = state.cards.get(item.card_object_id)
        if (card is None or card.zone != "stack" or card.object_id != item.card_object_id
                or card.controller != item.controller
                or any(other is not item and other.kind in {"spell", "spell_copy"}
                       and other.card_object_id == item.card_object_id for other in state.stack)
                or (item.kind == "spell_copy") != card.is_spell_copy):
            raise GameRuleError("Airbend lost the spell's stack object")
        return cls(card.object_id, card.logical_object_id, ref)

    def current(self, state):
        card = state.cards.get(self.object_id)
        if card is None:
            raise GameRuleError("Airbend lost a selected object")
        actual = (self.permanent(state, card) if self.stack_ref is None
                  else self.spell(state, self.stack_ref))
        if actual != self:
            raise GameRuleError("Airbend lost the selected incarnation")
        return card


@dataclass(frozen=True, slots=True)
class AirbendBatch:
    """One instruction, after targeting, before any replacements or zone moves."""

    actor: str
    subjects: tuple[AirbendSubject, ...]

    def __post_init__(self):
        if (type(self.actor) is not str or not self.actor or type(self.subjects) is not tuple
                or any(type(row) is not AirbendSubject for row in self.subjects)
                or len({row.object_id for row in self.subjects}) != len(self.subjects)):
            raise GameRuleError("Airbend requires an actor and distinct selected objects")

    @classmethod
    def select(cls, state, *, actor, permanents=(), spell_refs=()):
        """Adapt legal subjects without broadening any card's target schema."""
        return cls(actor, (
            *(AirbendSubject.permanent(state, card) for card in permanents),
            *(AirbendSubject.spell(state, ref) for ref in spell_refs),
        ))

    def snapshot(self):
        # Compare the retry against the resolving frame. Never accept targets
        # supplied by the chooser in place of the authoritative selection.
        return {"actor": self.actor, "subjects": [
            {"object_id": row.object_id, "logical_object_id": row.logical_object_id,
             "stack_ref": row.stack_ref} for row in self.subjects
        ]}

    def resolve(self, host, *, item, reason, replacement_selections=()):
        """Keep the original selection across replacement-order suspension."""
        from ..replacement import ReplacementChoiceRequired

        if (not host.state.stack or host.state.stack[-1] is not item
                or item.controller != self.actor or item.context.get("currently_resolving") is not True):
            raise GameRuleError("Airbend requires the original resolving actor")
        context = item.context
        if _PENDING_BATCH in context and context[_PENDING_BATCH] != self.snapshot():
            raise GameRuleError("The pending Airbend selection changed")
        try:
            # The resolving command already owns rollback and must retain
            # its frame identity when replacement ordering suspends.
            refs = self._commit(host, reason=reason, replacement_selections=replacement_selections)
        except ReplacementChoiceRequired:
            context[_PENDING_BATCH] = self.snapshot()
            raise
        context.pop(_PENDING_BATCH, None)
        return refs

    def apply(self, host, *, reason, replacement_selections=()):
        """Direct callers own no resolving frame. Include publication in rollback."""
        with host.transaction():
            return self._commit(host, reason=reason, replacement_selections=replacement_selections)

    def _commit(self, host, *, reason, replacement_selections):
        from ..zone_transitions import ZoneTransitionOwner

        if self.actor not in host.active_seats:
            raise GameRuleError("Airbend requires an active player")
        cards = tuple(row.current(host.state) for row in self.subjects)
        if not cards:
            if replacement_selections:
                raise GameRuleError("An empty Airbend has no replacement choices")
            return ()
        # A merged permanent may yield multiple physical cards. Conversely,
        # costs added by a replacement aren't subjects of the instruction.
        selected = {
            oid for card in cards
            for oid in (card.permanent_composition.physical_object_ids
                        if card.permanent_composition is not None else (card.object_id,))
        }
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            [(card.object_id, "exile") for card in cards], reason=reason, log=True,
            replacement_selections=replacement_selections,
        )
        exiled = tuple(card for card in moved if card.object_id in selected and card.zone == "exile"
                       and host.state.cards.get(card.object_id) is card)
        return _publish_airbend(host, self.actor, exiled)


def _publish_airbend(host, actor, exiled):
    from ..zone_object_state import mark_airbend_exile_permission

    if not exiled:
        return ()
    # Validate the entire publication before granting any permissions or
    # exposing references. A private replacement cannot be logged as public.
    if (len({card.object_id for card in exiled}) != len(exiled)
            or any(card.face_down for card in exiled)):
        raise GameRuleError("Airbend requires distinct public exile arrivals")
    for card in exiled:
        if card.is_card_object:
            mark_airbend_exile_permission(card)
    refs = tuple(card.ref for card in exiled)
    details = {"player": actor, "objects": list(refs), "count": len(refs)}
    host._log(actor, AIRBEND_EVENT, f"{actor} airbent {len(refs)} object(s).",
              details, changed_objects=[card.object_id for card in exiled])
    host._dispatch_semantic_event(AIRBEND_EVENT, {**details, "objects": list(refs)})
    return refs


_PENDING_BATCH = "pending_airbend_batch"


def apply_airbend_creature_set(host, effect, *, actor, reason):
    try:
        cards = _airbend_resolution_cards(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    from .owner_cast_exile import OWNER_VERSION, SOUL_PARTITION_VERSION
    from ..zone_transitions import ZoneTransitionOwner
    if effect.get(TARGETED_FIELD) in {OWNER_VERSION, SOUL_PARTITION_VERSION}:
        changes = [(card.object_id, "exile") for card in cards]
        if not changes:
            return ()
        moved = ZoneTransitionOwner(host).move_cards_simultaneously(
            changes, reason=reason, log=True, replacement_selections=tuple(effect.get("_replacement_selections", ())),
        )
        exiled = tuple(card for card in moved if card.zone == "exile")
        from .owner_cast_exile import grant_owner_cast, grant_soul_partition_play
        is_partition = effect.get(TARGETED_FIELD) == SOUL_PARTITION_VERSION
        for card in exiled:
            if card.is_card_object and not card.face_down:
                if is_partition:
                    grant_soul_partition_play(card, caster=actor)
                else:
                    grant_owner_cast(card)
        return tuple(card.ref for card in exiled)
    batch = AirbendBatch.select(host.state, actor=actor, permanents=cards)
    return batch.resolve(host, item=host.state.stack[-1], reason=reason,
                         replacement_selections=tuple(effect.get("_replacement_selections", ())))
