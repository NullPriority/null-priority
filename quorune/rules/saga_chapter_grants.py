from __future__ import annotations

"""Closed Saga grants to the source or a resolution-time creature set."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..native_rules import native
native_saga_combat_loss_label = native.native_saga_combat_loss_label
native_validate_saga_grant_structure = native.native_validate_saga_grant_structure
from ..ability_fragments import GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, ability_fragment_from_dict, ability_fragment_to_dict
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


SAGA_CHAPTER_GRANT_CAPABILITY = "continuous.ability.battlefield_incarnation_grant"
SAGA_CHAPTER_GRANT_MECHANIC = "fixed-saga-chapter-activation-grant"
SAGA_CHAPTER_GRANT_VERSION = 2
SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION = 3
_SOURCE = "$source.zone_object"
_OP = "grant_ability_fragment"


def validate_saga_chapter_grant(effect: Mapping, *, resolved: bool = False):
    if not isinstance(effect, Mapping):
        raise ValueError("A chapter grant requires one typed ability and its original battlefield source.")
    version = native_validate_saga_grant_structure(effect, resolved)
    fragment = ability_fragment_from_dict(effect["fragment"])
    if version == SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION:
        if (not isinstance(fragment, GrantedTriggeredAbilitySpec) or fragment.schema_version != 1
                or fragment.event != "damage.dealt.self" or not native_saga_combat_loss_label(fragment.label)):
            raise ValueError("A creature Saga combat grant requires its exact committed player-damage trigger.")
        return fragment
    if (
        not isinstance(fragment, GrantedActivatedAbilitySpec)
        or fragment.schema_version != 1
        or not fragment.tap_source
        or fragment.sorcery_speed
        or set(symbol for symbol, _ in fragment.mana) - {"GENERIC"}
    ):
        raise ValueError("A chapter grant requires a fixed tap activation with an optional generic mana cost.")
    return fragment


def saga_chapter_grant_effect(fragment: Mapping, *, version=SAGA_CHAPTER_GRANT_VERSION) -> dict:
    effect = {"op": _OP, "schema_version": version, "source": _SOURCE, "fragment": fragment}
    typed = validate_saga_chapter_grant(effect)
    return {**effect, "fragment": ability_fragment_to_dict(typed)}


def saga_chapter_grant_node_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if (
        SAGA_CHAPTER_GRANT_MECHANIC not in mechanic_ids or target_schema is not None
        or cost_schema is not None or len(effects) != 1
    ):
        return ()
    try:
        validate_saga_chapter_grant(effects[0])
    except (TypeError, ValueError):
        return ()
    return (SAGA_CHAPTER_GRANT_CAPABILITY,)


def saga_chapter_grant_runtime_dependencies(program):
    if (getattr(program, "provenance", {}).get("template_id") == OPPONENT_TOKEN_TEMPLATE
            or (ARTIFACT_CHAPTER_CAPABILITY in getattr(program, "capability_dependencies", ())
                and program.event != "saga.chapter.3")):
        return opponent_token_dependencies(program)
    nodes = tuple(nested_effects(program.effects))
    marked = tuple(node for node in nodes
                   if node.get("op") == COHORT_OPERATION or COHORT_FIELD in node)
    if (marked or COHORT_CAPABILITY in getattr(program, "capability_dependencies", ())
            or ARTIFACT_CHAPTER_CAPABILITY in getattr(program, "capability_dependencies", ())):
        if len(marked) != 1 or marked != tuple(program.effects):
            raise ValueError("A creature grant requires one complete chapter instruction")
        return _cohort_program_dependencies(program)
    versioned_grants = tuple(
        effect for effect in nodes if effect.get("op") == _OP and "schema_version" in effect
    )
    if not versioned_grants:
        return ()
    prefix, _, chapter_number = program.event.rpartition(".")
    if (
        tuple(program.effects) != versioned_grants or len(versioned_grants) != 1
        or prefix != "saga.chapter" or not chapter_number.isascii() or not chapter_number.isdecimal()
        or chapter_number.startswith("0") or program.active_zone != "battlefield"
        or program.target_schema is not None or program.cost_schema is not None
        or program.event_condition is not None or program.handlers
    ):
        raise ValueError("A battlefield-incarnation grant requires one original untargeted Saga chapter.")
    validate_saga_chapter_grant(versioned_grants[0])
    return (SAGA_CHAPTER_GRANT_CAPABILITY, "counter.producer.saga_lore", "trigger.placement.apnap")


def saga_combat_loss_child_is_closed(child):
    from .event_player_targets import is_source_combat_damage_player_binding

    return (child.active_zone == "battlefield" and child.target_schema is None and child.trigger_limit is None
            and not getattr(child, "handlers", ()) and getattr(child, "cost_schema", getattr(child, "cost", None)) is None
            and is_source_combat_damage_player_binding(child.event, child.event_condition)
            and tuple(thaw_value(effect) for effect in child.effects) == ({"op": "lose_game", "player": "$context.target"},))



def require_saga_combat_loss_grant(host, effect, source, fragment, actor):
    from .scope_store_common import resolving_stack_item

    runtime, item = resolving_stack_item(host, effect)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    child = host.semantics.get(fragment.semantic_key)
    if (item is None or program is None or child is None or not host.semantic_program_is_current_trusted(program)
            or not host.semantic_program_is_current_trusted(child) or not saga_chapter_grant_runtime_dependencies(program)
            or not child.provenance.get("granted_only") or child.ability_id != fragment.ability_id
            or not saga_combat_loss_child_is_closed(child)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.controller != actor
            or item.context.get("currently_resolving") is not True or source.phased_out
            or (source.object_id, source.logical_object_id) != (runtime.object_id, runtime.logical_object_id)
            or thaw_value(program.effects[0]) != saga_chapter_grant_effect(
                ability_fragment_to_dict(fragment), version=SAGA_CHAPTER_COMBAT_LOSS_GRANT_VERSION)):
        raise ValueError("Creature Saga combat grant lost its original source or registered child.")


COHORT_CAPABILITY = "saga.result.controlled_creature_grant"
COHORT_OPERATION = "grant_saga_creature_cohort"
COHORT_FIELD = "retained_saga_creatures"
_CHAPTER_DEPS = (COHORT_CAPABILITY, "counter.producer.saga_lore", "state_based.saga_final_chapter",
                 "trigger.placement.apnap")
_MANA_DEPS = (*_CHAPTER_DEPS, "continuous.resolution.until_controller_next_turn", "mana.activated.fixed_output")
_FINAL_DEPS = (*_CHAPTER_DEPS, "counter.producer.fixed_permanent_set_effect",
               "counter.placement.quantity_replacement", "continuous.resolution.fixed_characteristics_until_end_of_turn",
               "combat.attack.vigilance", "combat.damage.assignment.trample", "permanent.indestructible.ordinary")
_KEYWORDS = ("Vigilance", "Trample", "Indestructible")


ARTIFACT_CHAPTER_CAPABILITY = "saga.age_of_ultron.robot_villain_tokens_and_artifact_buff"
OPPONENT_TOKEN_TEMPLATE = "saga-opponent-count-artifact-creature-token-v1"
_ARTIFACT_DEPS = (*_CHAPTER_DEPS, ARTIFACT_CHAPTER_CAPABILITY, "combat.damage.assignment.deathtouch",
                  "damage.result.deathtouch", "continuous.resolution.fixed_characteristics_until_end_of_turn",
                  "counter.producer.fixed_permanent_set_effect", "counter.placement.quantity_replacement")


def opponent_token_instruction():
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..fixed_token_production import fixed_creature_token_characteristics, fixed_ordinary_token_name
    from ..query_effect_amount_model import PublicQueryAmountSpec

    amount = PublicQueryAmountSpec(CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT, schema_version=2,
    ))
    subtypes = "Robot Villain"
    return {"op": "create_token", "controller": "$controller", "quantity": amount.to_dict(),
            "name": fixed_ordinary_token_name(subtypes),
            "characteristics": fixed_creature_token_characteristics(
                ("Artifact", "Creature"), subtypes, [], "2", "2",
            )}


def opponent_token_capabilities():
    from ..query_effect_amount_model import PUBLIC_QUERY_AMOUNT_CAPABILITY
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    fixed = {**opponent_token_instruction(), "quantity": 1}
    owned = fixed_token_creation_node_capabilities(
        effects=(fixed,), target_schema=None, mechanic_ids={"cr-111-tokens"},
    )
    if not owned:
        raise ValueError("The chapter requires an independently closed artifact creature token")
    return (*owned, ARTIFACT_CHAPTER_CAPABILITY, "counter.producer.saga_lore", "trigger.placement.apnap",
            "state_based.saga_final_chapter", PUBLIC_QUERY_AMOUNT_CAPABILITY, "quantity_expression.public_player_count")


def opponent_token_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .dependency_validators import require_exact_trigger_effects

    if getattr(program, "provenance", {}).get("template_id") != OPPONENT_TOKEN_TEMPLATE:
        raise ValueError("An opponent-count chapter requires its original token definition")
    require_exact_trigger_effects(
        program, "saga.chapter.2", None, (opponent_token_instruction(),),
        "The token chapter requires a live opponent count and the original artifact creature",
        required_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
    )
    return opponent_token_capabilities()


def is_closed_opponent_token_chapter(program):
    from .rdup_5_common import is_closed_native_program

    return (getattr(program, "provenance", {}).get("template_id") == OPPONENT_TOKEN_TEMPLATE
            and is_closed_native_program(opponent_token_dependencies, program))


def artifact_creature_grant_instruction(player="$controller"):
    from ..object_predicate import ObjectQuerySpec

    query = ObjectQuerySpec(zones=("battlefield",), controller=player, types_all=("artifact", "creature"))
    return {"op": COHORT_OPERATION, "schema_version": 2, "player": player, "query": query.canonical_dict(),
            "duration": "until_end_of_turn", "keywords": ["Deathtouch"], "counter": {"+1/+1": 1}}


def _mana_fragment(raw):
    grant = ability_fragment_from_dict(thaw_value(raw))
    if (not isinstance(grant, GrantedActivatedAbilitySpec) or grant.schema_version != 1
            or not grant.tap_source or grant.mana_bundle or grant.sorcery_speed or not grant.mana_ability
            or not grant.ability_id.startswith("ability:granted:")
            or not grant.semantic_key.endswith(":" + grant.ability_id)
            or set(grant.fixed_mana_outputs) != {((color, 1),) for color in "WUBRG"}):
        raise ValueError("A creature chapter requires a tap-only choice of one colored mana")
    return grant


def saga_cohort_instruction(fragment=None, *, player="$controller"):
    from ..object_predicate import ObjectQuerySpec

    query = ObjectQuerySpec(zones=("battlefield",), controller=player, types_all=("creature",))
    common = {"op": COHORT_OPERATION, "schema_version": 1, "player": player, "query": query.canonical_dict()}
    if fragment is not None:
        return {**common, "duration": "until_controller_next_turn",
                "fragment": ability_fragment_to_dict(_mana_fragment(fragment))}
    return {**common, "duration": "until_end_of_turn", "counter": {"+1/+1": 1}, "keywords": list(_KEYWORDS)}


def saga_cohort_dependencies(effect, *, player="$controller"):
    if isinstance(effect, Mapping) and effect.get("schema_version") == 2:
        if (type(effect["schema_version"]) is not int
                or FrozenMap(effect) != FrozenMap(artifact_creature_grant_instruction(player))
                or type(effect["counter"]["+1/+1"]) is not int):
            raise ValueError("An artifact cohort requires the exact turn grant followed by one counter")
        return _ARTIFACT_DEPS
    if (not isinstance(effect, Mapping) or type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(saga_cohort_instruction(effect.get("fragment"), player=player))):
        raise ValueError("Invalid creature chapter recipients, duration or result")
    return _MANA_DEPS if "fragment" in effect else _FINAL_DEPS


def _cohort_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .dependency_validators import require_exact_trigger_effects

    effect, = program.effects
    required = saga_cohort_dependencies(effect)
    if (ARTIFACT_CHAPTER_CAPABILITY in getattr(program, "capability_dependencies", ())) != (effect["schema_version"] == 2):
        raise ValueError("The creature chapter lost its printed grant and placement order")
    valid = ("saga.chapter.1", "saga.chapter.2") if "fragment" in effect else ("saga.chapter.3",)
    span = program.provenance.get("source_span")
    face = program.provenance.get("face_id")
    if (program.event not in valid or program.event_condition is not None or program.destination is not None
            or program.requires_arbiter or program.provenance.get("granted_only")
            or not isinstance(span, Mapping) or any(type(span.get(k)) is not int for k in ("line", "start", "end"))
            or span["line"] < 1 or not 0 <= span["start"] < span["end"]
            or not face or program.provenance.get("template_id") != f"ordinary-saga-chapter-{program.event[-1]}-v1"):
        raise ValueError("Creature grants require their original printed chapter")
    suffix = ":chapter:2" if program.event == "saga.chapter.2" else ""
    if program.ability_id != f"trigger:{face}:n{span['line']}{suffix}":
        raise ValueError("A chapter grant cannot be rebound to another printed ability")
    if "fragment" in effect:
        fragment = _mana_fragment(effect["fragment"])
        if fragment.semantic_key != f"{program.oracle_id}:ability:granted:{face}:n{span['line']}":
            raise ValueError("The granted mana child must belong to this chapter")
    require_exact_trigger_effects(
        program, program.event, None, (effect,), "An untargeted chapter cannot carry extra conditions",
        required_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "saga_chapter_dispatch", "apnap_trigger_placement"),
    )
    return required


@dataclass(frozen=True, slots=True)
class SagaCreatureCohortHandler:
    """Capture once and preserve the printed order across counter replacements."""

    operation: str = COHORT_OPERATION
    handler_id: str = "choice.saga.creature-cohort.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1a", "608.2c", "608.2h", "611.2c", "702.2a", "715.2")
    capability_dependencies: tuple[str, ...] = (COHORT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("schema_version", "player", "query", "duration", "fragment", "counter", "keywords")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("PlaceCountersIntent", "DomainEffectIntent",
                                      "create_resolution_continuous_effect_components")
    replay_fixture: str = "saga-chapter-grants"
    test_modules: tuple[str, ...] = ("tests.test_saga_chapter_grants", "tests.test_final_saga_chapter_native",
                                     "tests.test_saga_controlled_keyword_counter")

    def prepare(self, effect, context):
        from ..object_predicate import ObjectQuerySpec
        from ..semantic_choices.captured_draw_keyword_grant import _captured_identities, _captured_rows
        from ..semantic_choices.model import SemanticChoiceError, automatic_preparation
        from ..semantic_runtime.intents import PlaceCountersIntent
        from .captured_draw_keyword_grant import retained_keyword_grant_effect

        actor = context.actor
        if actor != context.stack_controller or actor not in context.query.active_seats:
            raise SemanticChoiceError("Only the resolving chapter controller may capture creatures")
        try:
            saga_cohort_dependencies(effect, player=actor)
            rows = _captured_rows(context, ObjectQuerySpec.from_dict(effect["query"]))
            identities = _captured_identities(rows)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticChoiceError(str(exc)) from exc
        intents = ()
        if identities and "counter" in effect:
            intents = (PlaceCountersIntent(
                actor=actor, object_refs=tuple(row.ref for row in rows), counter_name="+1/+1", amount=1,
                reason=context.stack_label, source_ref=context.source_ref,
            ),)
        retained = retained_keyword_grant_effect(player=actor, identities=identities, field=COHORT_FIELD)
        if identities and effect["schema_version"] == 2:
            from ..semantic_runtime.domain_intent import DomainEffectIntent

            # CR 608.2c. Use the same captured identities for both instructions,
            # committing the keyword before counter replacement choices are made.
            source = context.query.resolution_source
            if source is None or source.stack_ref != context.stack_ref:
                raise SemanticChoiceError("The artifact grant needs its original resolving chapter")
            grant = DomainEffectIntent(actor=actor, operation=retained["op"], reason=context.stack_label,
                                       effect=FrozenMap({**retained, "_runtime_source": source.to_dict()}))
            return automatic_preparation(
                continuation_effect=FrozenMap(effect), reason="Grant deathtouch, then place counters",
                intents=(grant, *intents),
            )
        return automatic_preparation(
            continuation_effect=FrozenMap(effect), reason="Grant abilities to the captured creatures",
            intents=intents, prepend_effects=(FrozenMap(retained),) if identities else (),
        )

    def complete(self, continuation, response, query):
        from ..semantic_choices.model import SemanticChoiceError

        raise SemanticChoiceError("Capturing a chapter's creatures issues no player decision")


def _validate_mana_child(host, program, fragment):
    child = host.semantics.get(fragment.semantic_key)
    if (child is None or child.ability_id != fragment.ability_id or child.event != "activate"
            or child.active_zone != "battlefield" or child.provenance.get("granted_only") is not True
            or child.target_schema is not None or child.event_condition is not None or child.effects
            or child.oracle_id != program.oracle_id or not host.semantic_program_is_current_trusted(child)):
        raise ValueError("Creature grants require their independently trusted mana ability")
    parent = program.provenance["source_span"]
    span = child.provenance.get("source_span")
    if (not isinstance(span, Mapping) or any(type(span.get(k)) is not int for k in ("line", "start", "end"))
            or span["line"] != parent["line"] or not parent["start"] < span["start"] < span["end"] < parent["end"]
            or any(not program.provenance.get(key) or program.provenance[key] != child.provenance.get(key)
                   for key in ("face_id", "source_oracle_hash", "source_rulings_hash"))):
        raise ValueError("The granted ability must come from its original chapter's quotation")


def apply_saga_cohort_grant(host, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionContinuousComponent, create_resolution_continuous_effect_components
    from ..errors import GameRuleError
    from .captured_draw_keyword_grant import decode_retained_keyword_grant
    from .scope_store_common import resolving_stack_item

    try:
        subjects = decode_retained_keyword_grant(effect, player=actor, field=COHORT_FIELD)
        source, item = resolving_stack_item(host, effect)
        program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
        if (program is None or item.controller != actor or actor not in host.active_seats
                or item.kind not in {"triggered_ability", "triggered_ability_copy"}
                or item.context.get("currently_resolving") is not True
                or not host.semantic_program_is_current_trusted(program)
                or not set(_cohort_program_dependencies(program)) <= set(program.capability_dependencies)):
            raise ValueError("Creature grants require their original trusted resolving chapter")
        raw = program.effects[0].get("fragment")
        if raw is not None:
            _validate_mana_child(host, program, _mana_fragment(raw))
            operations = (ContinuousOperation("add_ability_fragment", thaw_value(raw)),)
        else:
            operations = tuple(ContinuousOperation("add_ability", word) for word in program.effects[0]["keywords"])
        targets = tuple(
            card for subject in subjects
            if (card := host.state.cards.get(subject.object_id)) is not None
            and card.zone == "battlefield" and not card.phased_out and card.logical_object_id == subject.logical_object_id
        )
        if not targets:
            return ()
        create_resolution_continuous_effect_components(
            host, source=source, targets=targets, expires_on_next_turn_of=actor if raw is not None else None,
            components=(ResolutionContinuousComponent(Layer.ABILITY, "6", operations),),
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    refs = tuple(card.ref for card in targets)
    host._log(actor, "permanent.characteristics", reason, {"objects": list(refs)},
              importance=1, changed_objects=[card.object_id for card in targets])
    return refs
