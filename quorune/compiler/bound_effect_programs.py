from __future__ import annotations

"""Closed grammatical subject and single-target reference binding."""

from copy import deepcopy
from dataclasses import dataclass, replace
from . import regex_working_set as re
from typing import Any, Mapping

from ..basic_land_types import LAND_SUBTYPES
from ..target_controller_information import (
    TARGET_CONTROLLER_INFORMATION_MECHANIC, target_controller_reference,
)
from .closed_effect_programs import (
    CLOSED_EFFECT_PROGRAM_MECHANIC,
    ClosedEffectProgramTemplate,
    CompiledEffectTemplate,
    ComponentCompiler,
    _NESTED_SEQUENCE_MECHANICS,
    _UNSAFE_LINKAGE,
    _candidate_partitions,
    _partition,
    _sentence_partition,
)
from .library_search_templates import FixedLibrarySearchTemplate, fixed_library_search_effect_template
from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, OPTIONAL_EFFECT_OPERATION


BOUND_EFFECT_PROGRAM_MECHANIC = "bound-effect-program"
BOUND_EFFECT_PROGRAM_CAPABILITY = "resolution.effect_program.bound_references"
BOUND_EFFECT_PROGRAM_TEMPLATE_ID = "bound-effect-program-v1"
_SUBJECT = r"target player|target opponent|each player|each opponent|you"
_REFERENCE = r"it|that (?:player|permanent|artifact|battle|creature|enchantment|land|planeswalker)"
_TARGET_WORD = re.compile(r"\btarget\b", re.IGNORECASE)
_TARGET_CONTROLLER_DAMAGE = re.compile(
    r"(?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage to that "
    r"(?P<kind>permanent|artifact|battle|creature|enchantment|land|planeswalker)"
    r"['’]s controller\.",
    re.IGNORECASE,
)
_TARGET_CONTROLLER_SEARCH = re.compile(
    r"(?:Its controller|(?P<opponent>That player)|That "
    r"(?P<kind>permanent|artifact|battle|creature|enchantment|land|planeswalker)['’]s controller) "
    r"may search their library for (?P<body>.+)\.",
    re.IGNORECASE,
)
_TARGET_CONTROLLER_FIXED_RESULT = re.compile(
    r"(?:Then )?(?:Its controller|(?P<opponent>That player)|That "
    r"(?P<kind>permanent|artifact|battle|creature|enchantment|land|planeswalker)['’]s controller) "
    r"(?P<verb>draws|gains|loses) (?P<amount>(?:[1-9][0-9]*|[a-z]+) (?:cards?|life))"
    r"(?: and (?P<gain>you gain (?:[1-9][0-9]*|[a-z]+) life))?\.",
    re.IGNORECASE,
)
_TARGET_CONTROLLER_SACRIFICE = re.compile(
    r"Target artifact creature['’]s controller sacrifices it\.", re.IGNORECASE,
)
ARTIFACT_CREATURE_CONTROLLER_SACRIFICE_MECHANIC = "target-artifact-creature-controller-sacrifice"
ARTIFACT_CREATURE_CONTROLLER_SACRIFICE_CAPABILITY = "resolution.target_controller.sacrifice_artifact_creature_search"


def target_artifact_creature_controller_sacrifice():
    from .direct_target import direct_permanent_target_spec

    role = direct_permanent_target_spec("target artifact creature")
    return (
        "fixed-target-artifact-creature-controller-sacrifice-v1",
        ({"op": "sacrifice", "card": "$target.0"},),
        role.to_target_schema(),
        (ARTIFACT_CREATURE_CONTROLLER_SACRIFICE_MECHANIC, "cr-115-targets", "cr-701-sacrifice"),
    )


_CONTROLLER_PREFIX_OPS = frozenset({
    "destroy", "exile_permanent", "tap", "place_counters", "modify_stats_until_end_of_turn", "damage",
})


@dataclass(frozen=True, slots=True)
class BoundEffectProgramTemplate(ClosedEffectProgramTemplate):
    @property
    def template_id(self) -> str:
        return BOUND_EFFECT_PROGRAM_TEMPLATE_ID


def _public_single_target(schema: Mapping[str, Any] | None) -> bool:
    if schema is None or type(schema.get("count")) is not int or schema.get("count") != 1:
        return False
    return (
        schema.get("zones") == ["player"] and schema.get("categories") == ["player"]
    ) or (
        schema.get("zones") == ["battlefield"] and schema.get("categories") == ["permanent"]
    )


def _program(compiled, *, schema) -> BoundEffectProgramTemplate | None:
    if not 2 <= len(compiled) <= 4 or any(
        template is None or not effects or not mechanics
        or BOUND_EFFECT_PROGRAM_MECHANIC in mechanics
        or CLOSED_EFFECT_PROGRAM_MECHANIC in mechanics
        for template, effects, _schema, mechanics in compiled
    ):
        return None
    effects = tuple(deepcopy(effect) for _, components, _, _ in compiled for effect in components)
    if not 2 <= len(effects) <= 8:
        return None
    return BoundEffectProgramTemplate(
        component_template_ids=tuple(str(component[0]) for component in compiled),
        component_effect_counts=tuple(len(component[1]) for component in compiled),
        _effects=effects, _target_schema=schema,
        mechanic_ids=tuple(dict.fromkeys((
            CLOSED_EFFECT_PROGRAM_MECHANIC, BOUND_EFFECT_PROGRAM_MECHANIC,
            *(mechanic for _, _, _, mechanics in compiled for mechanic in mechanics
              if mechanic not in _NESTED_SEQUENCE_MECHANICS),
        ))),
    )


def _shared_player_subject(text: str, compile_component: ComponentCompiler):
    match = re.fullmatch(rf"(?P<subject>{_SUBJECT}) (?P<body>.+)", text, re.IGNORECASE)
    if match is None:
        return None
    subject = match.group("subject")
    body = match.group("body")
    comma_clauses = _partition(body, ", ")
    partitions = (*_candidate_partitions(body), *((comma_clauses,) if comma_clauses else ()))
    for clauses in partitions:
        compiled = []
        for index, clause in enumerate(clauses):
            clause = re.sub(r"^(?:Then|And) ", "", clause, flags=re.IGNORECASE)
            if index and re.match(r"^That player\b", clause, re.IGNORECASE):
                if not subject.casefold().startswith("target "):
                    break
                clause = re.sub(r"^That player\b", subject, clause, flags=re.IGNORECASE)
            elif not re.match(rf"^(?:{_SUBJECT})\b", clause, re.IGNORECASE):
                clause = f"{subject} {clause}"
            # A second explicit target is a different target occurrence, not
            # grammatical ellipsis. The outer production rejects it first.
            compiled.append(compile_component(clause))
        if len(compiled) != len(clauses):
            continue
        targeted = tuple(component[2] for component in compiled if component[2] is not None)
        if targeted and (
            not _public_single_target(targeted[0])
            or targeted[0].get("categories") != ["player"]
            or any(schema != targeted[0] for schema in targeted[1:])
        ):
            continue
        result = _program(compiled, schema=targeted[0] if targeted else None)
        if result is not None:
            return result
    return None


def target_controller_prefix_matches(effect: Mapping[str, Any]) -> bool:
    if not isinstance(effect, Mapping) or effect.get("op") not in _CONTROLLER_PREFIX_OPS:
        return False
    field = "target" if effect.get("op") == "damage" else "card"
    return effect.get(field) == "$target.0"


def target_controller_search_prefix_matches(effect: Mapping[str, Any]) -> bool:
    return (
        target_controller_prefix_matches(effect) and effect["op"] in {"destroy", "exile_permanent"}
        or effect == {"op": "sacrifice", "card": "$target.0"}
    )


def target_controller_zone_result_prefix_matches(effect: Mapping[str, Any]) -> bool:
    # A creature can remain on the battlefield for the controller result.
    # Only the ordinary single-target damage instruction establishes that link.
    if isinstance(effect, Mapping) and effect.get("op") == "damage":
        amount = effect.get("amount")
        return type(amount) is int and amount > 0 and effect == {
            "op": "damage", "source": "$source", "target": "$target.0", "amount": amount,
        }
    return (
        isinstance(effect, Mapping)
        and effect.get("card") == "$target.0"
        and (
            effect.get("op") in {"destroy", "exile_permanent", "bounce"}
            or effect.get("op") == "move" and effect.get("destination") == "library"
        )
    )


def _target_type_is_guaranteed(schema: Mapping[str, Any], kind: str) -> bool:
    if kind == "permanent" or kind in schema.get("types_all", ()):
        return True
    if kind == "creature" and schema.get("creature") is True:
        return True
    if tuple(schema.get("types_any", ())) == (kind,):
        return True
    land_choices = set(schema.get("subtypes_any", ()))
    return kind == "land" and (
        bool(LAND_SUBTYPES.intersection(schema.get("subtypes_all", ())))
        or bool(land_choices and land_choices <= LAND_SUBTYPES)
    )


def _target_controller_damage_tail(
    first: CompiledEffectTemplate,
    clause: str,
    compile_component: ComponentCompiler,
) -> CompiledEffectTemplate | None:
    schema = first[2]
    match = _TARGET_CONTROLLER_DAMAGE.fullmatch(clause)
    if (
        match is None or schema is None or schema["categories"] != ["permanent"]
        or schema.get("up_to") or len(first[1]) != 1
        or not target_controller_prefix_matches(first[1][0])
        or not _target_type_is_guaranteed(schema, match["kind"].casefold())
    ):
        return None
    damage = compile_component(f"{match['source']} deals {match['amount']} damage to you.")
    expected = {
        "op": "damage", "source": "$source", "target": "$controller", "amount": int(match["amount"]),
    }
    if damage[0] is None or damage[1] != (expected,) or damage[2] is not None:
        return None
    return (
        damage[0], ({**expected, "target": target_controller_reference()},), None,
        (*damage[3], TARGET_CONTROLLER_INFORMATION_MECHANIC),
    )


def _target_controller_search_program(
    clauses: tuple[str, ...] | None,
    compile_component: ComponentCompiler,
) -> BoundEffectProgramTemplate | None:
    if clauses is None or (match := _TARGET_CONTROLLER_SEARCH.fullmatch(clauses[1])) is None:
        return None
    is_controller_sacrifice = _TARGET_CONTROLLER_SACRIFICE.fullmatch(clauses[0]) is not None
    first = (target_artifact_creature_controller_sacrifice() if is_controller_sacrifice
             else compile_component(clauses[0]))
    schema = first[2]
    if (
        first[0] is None or schema is None or not _public_single_target(schema)
        or schema["categories"] != ["permanent"] or schema.get("up_to")
        or len(first[1]) != 1 or not target_controller_search_prefix_matches(first[1][0])
    ):
        return None
    if (match["opponent"] is not None and not is_controller_sacrifice
            and schema.get("controller_relation") != "opponent"):
        return None
    if match["kind"] is not None and not _target_type_is_guaranteed(schema, match["kind"].casefold()):
        return None
    search = fixed_library_search_effect_template(f"Search your library for {match['body']}.")
    if not isinstance(search, FixedLibrarySearchTemplate) or (
        search.destination != "battlefield" or search.count != 1 or search.optional_count
    ):
        return None
    if is_controller_sacrifice and (
        match["opponent"] is None or len(clauses) != 2 or search.enters_tapped
        or search.query.types_all != ("artifact",) or search.query.excluded_types != ("creature",)
    ):
        return None
    _, (search_effect,), _, mechanics = search.compiled()
    chooser = target_controller_reference()
    if is_controller_sacrifice:
        direct_search = {
            **search_effect, "searching_player": chooser,
            "count": {"minimum": 0, "maximum": 1}, "optional": True,
        }
        return _program((first, ("fixed-sacrifice-controller-artifact-search-v1", (direct_search,), None,
                                  (*mechanics, TARGET_CONTROLLER_INFORMATION_MECHANIC))), schema=schema)
    optional_search = (
        "fixed-target-controller-optional-library-search-v1",
        ({"op": OPTIONAL_EFFECT_OPERATION, "player": chooser,
          "effects": [{**search_effect, "searching_player": chooser}]},),
        None,
        (*mechanics, FIXED_OPTIONAL_EFFECT_MECHANIC, TARGET_CONTROLLER_INFORMATION_MECHANIC),
    )
    following = tuple(compile_component(clause) for clause in clauses[2:])
    if any(component[2] is not None for component in following):
        return None
    return _program((first, optional_search, *following), schema=schema)


def _target_controller_fixed_result_program(
    clauses: tuple[str, ...] | None,
    compile_component: ComponentCompiler,
    *,
    damage_prefix: bool = False,
) -> BoundEffectProgramTemplate | None:
    if clauses is None or (match := _TARGET_CONTROLLER_FIXED_RESULT.fullmatch(clauses[1])) is None:
        return None
    first = compile_component(clauses[0])
    schema = first[2]
    if (
        first[0] is None or not _public_single_target(schema)
        or schema["categories"] != ["permanent"] or schema.get("up_to")
        or len(first[1]) != 1 or not target_controller_zone_result_prefix_matches(first[1][0])
        or (first[1][0]["op"] == "damage") != damage_prefix
        or (match["opponent"] is not None and schema.get("controller_relation") != "opponent")
        or (match["kind"] and not _target_type_is_guaranteed(schema, match["kind"].casefold()))
    ):
        return None
    verb = match["verb"].casefold().removesuffix("s")
    result = compile_component(f"You {verb} {match['amount']}.")
    if result[0] is None or result[2] is not None or len(result[1]) != 1:
        return None
    effect, = result[1]
    if effect.get("op") not in {"draw", "life", "lose_life"} or effect.get("player") != "$controller":
        return None
    bound_result = (
        result[0], ({**effect, "player": target_controller_reference()},), None,
        (*result[3], TARGET_CONTROLLER_INFORMATION_MECHANIC),
    )
    following_text = clauses[2:]
    if match["gain"]:
        following_text = (match["gain"] + ".", *following_text)
    following = tuple(compile_component(clause) for clause in following_text)
    if any(component[2] is not None for component in following):
        return None
    return _program((first, bound_result, *following), schema=schema)


def _returned_creature_copy_tail(first, clause, compile_component):
    """Retain the established target's copiable values across the ordinary return."""
    from ..token_copy_recipes import TokenCopyRecipeSpec

    schema = {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"]}
    if (first[2] != schema or tuple(first[1]) != ({"op": "bounce", "card": "$target.0"},)
            or clause.replace("\u2019", "'").casefold() != "you create a token that's a copy of that creature."):
        return None
    component = _bound_object_followup(clause, schema, compile_component)
    if component is None:
        return None
    template, effects, rebound_schema, mechanics = component
    legacy = {"op": "create_token", "controller": "$controller", "quantity": 1, "copy_of": "$target.0"}
    if rebound_schema != schema or tuple(effects) != (legacy,):
        return None
    return template, ({"op": "create_token", "controller": "$controller", "quantity": 1,
                       "copy_spec": TokenCopyRecipeSpec("target").to_dict()},), rebound_schema, mechanics


def _shared_damage_controller_program(text: str, compile_component: ComponentCompiler):
    life_loss = re.fullmatch(
        r"(?P<first>.+? deals [1-9][0-9]* damage to target creature) and "
        r"(?P<result>that creature['’]s controller loses [1-9][0-9]* life\.)",
        text.strip(), re.IGNORECASE,
    )
    if life_loss is not None:
        return _target_controller_fixed_result_program(
            (life_loss["first"] + ".", life_loss["result"]), compile_component, damage_prefix=True,
        )
    match = re.fullmatch(
        r"(?P<source>.+?) deals (?P<first>[1-9][0-9]*) damage to (?P<target>target [^.]+?) "
        r"and (?P<second>[1-9][0-9]*) damage to that "
        r"(?P<kind>permanent|artifact|battle|creature|enchantment|land|planeswalker)['’]s controller\.",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    first = compile_component(f"{match['source']} deals {match['first']} damage to {match['target']}.")
    schema = first[2]
    if first[0] is None or not _public_single_target(schema) or schema.get("categories") != ["permanent"]:
        return None
    tail = _target_controller_damage_tail(
        first,
        f"{match['source']} deals {match['second']} damage to that {match['kind']}'s controller.",
        compile_component,
    )
    return _program((first, tail), schema=schema) if tail is not None else None


def _single_target_reference(text: str, compile_component: ComponentCompiler, *, conditional_tail=None):
    if conditional_tail is None and (shared_damage := _shared_damage_controller_program(text, compile_component)):
        return shared_damage
    for clauses in _candidate_partitions(text):
        first = compile_component(clauses[0])
        schema = first[2]
        if first[0] is None or not _public_single_target(schema):
            continue
        assert schema is not None
        if conditional_tail is not None:
            if clauses[-1] != conditional_tail[0] or schema.get("categories") != ["permanent"]:
                continue
            if not _target_type_is_guaranteed(schema, "creature"):
                from ..rules.temporary_target_interactions import TargetConditionSpec
                try:
                    conditions = tuple(TargetConditionSpec.from_dict(effect.get("target_condition"))
                                       for effect in conditional_tail[1][1])
                except (TypeError, ValueError):
                    continue
                if not conditions or not all(condition.guarantees_creature for condition in conditions):
                    continue
        if len(clauses) == 2:
            tail = (_returned_creature_copy_tail(first, clauses[1], compile_component)
                    or _target_controller_damage_tail(first, clauses[1], compile_component))
            if tail is not None:
                return _program((first, tail), schema=schema)
        compiled = [first]
        bound_reference_seen = False
        for index, clause in enumerate(clauses[1:], start=1):
            clause = re.sub(r"^Then ", "", clause, flags=re.IGNORECASE)
            followups = (
                (conditional_tail[1],)
                if conditional_tail is not None and index == len(clauses) - 1
                else _linked_followups(clause, schema, compile_component)
            )
            if not followups:
                break
            compiled.extend(followups)
            bound_reference_seen |= any(component[2] is not None for component in followups)
        else:
            if bound_reference_seen:
                result = _program(compiled, schema=schema)
                if result is not None:
                    return result
    return None


def _bound_object_followup(clause, schema, compile_component):
    references = tuple(re.finditer(rf"\b(?:{_REFERENCE})\b", clause, re.IGNORECASE))
    # The type-retention rider describes the same object, not a second
    # referent. Other possessives remain outside this binding.
    linkage = re.sub(r" in addition to its other types\b", "", clause, flags=re.IGNORECASE)
    if len(references) != 1 or re.search(r"\b(?:its|their|that much|this way)\b", linkage, re.IGNORECASE):
        return None
    reference, = references
    noun = reference.group().casefold()
    if noun == "that player":
        if schema["categories"] != ["player"]:
            return None
        subject = "target player"
    else:
        kind = "permanent" if noun == "it" else noun.removeprefix("that ")
        if schema["categories"] != ["permanent"] or not _target_type_is_guaranteed(schema, kind):
            return None
        subject = f"target {kind}"
    prefix, suffix = clause[:reference.start()], clause[reference.end():]
    component = compile_component(prefix + subject + suffix)
    if (
        component[0] is None and subject == "target permanent"
        and _target_type_is_guaranteed(schema, "creature")
    ):
        component = compile_component(prefix + "target creature" + suffix)
    if (
        component[0] is None or not _public_single_target(component[2])
        or component[2].get("categories") != schema.get("categories")
    ):
        return None
    return component


def _linked_followups(clause, schema, compile_component):
    original = compile_component(clause)
    if original[0] is not None:
        return (original,) if original[2] is None else ()
    bound = _bound_object_followup(clause, schema, compile_component)
    if bound is not None:
        return (bound,)
    conjunction = _partition(clause, " and ")
    if conjunction is None or len(conjunction) != 2:
        return ()
    components = tuple(_bound_object_followup(part, schema, compile_component) for part in conjunction)
    return components if all(component is not None for component in components) else ()


_CONTROL_HASTE_UNTAP_GOAD_TEXT = (
    "until end of turn, gain control of target creature and it gains haste. untap and goad that creature."
)
_GOAD_REMINDER = (
    "(until your next turn, that creature attacks each combat if able and attacks a player other than you if able.)"
)


def _rounded_third_player_rounds(text, compile_component):
    if text.casefold() != (
        "each player loses a third of their life, then discards a third of the cards in their hand, "
        "then sacrifices a third of the creatures they control of their choice, then sacrifices a third "
        "of the lands they control of their choice. round up each time."
    ):
        return None
    from ..rules.fixed_player_rounds import FIXED_PLAYER_ROUNDS_TEXT
    from ..rules.third_player_rounds import third_player_round_effects
    from ..third_quantity_model import THIRD_LIFE_MECHANIC

    fixed = _shared_player_subject(FIXED_PLAYER_ROUNDS_TEXT, compile_component)
    if fixed is None:
        return None
    try:
        effects = third_player_round_effects(fixed.effects)
    except (TypeError, ValueError):
        return None
    return replace(fixed, _effects=effects, mechanic_ids=(*fixed.mechanic_ids, THIRD_LIFE_MECHANIC))


def _qualified_creators_then_destroy(text, compile_component):
    match = re.fullmatch(
        r"Each player who controls an artifact or enchantment creates (?P<token>a [^.]+ creature token)\. "
        r"Then destroy all artifacts and enchantments\.",
        text, re.I,
    )
    if match is None:
        return None
    from ..fixed_token_production import FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID
    from ..rules.qualified_token_creators import qualified_creator_token_effect
    from .token_templates import fixed_token_creation_effect_template

    token = fixed_token_creation_effect_template("Create " + match["token"] + ".")
    if token is None:
        return None
    try:
        creation = qualified_creator_token_effect(token.effect)
    except (TypeError, ValueError):
        return None
    first = ("qualified-token-creators-v1", (creation,), None,
             (*token.mechanics, FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID))
    return _program((first, compile_component("Destroy all artifacts and enchantments.")), schema=None)


def _protect_creature_then_place_paired_counters(text, source_name, compile_component):
    match = re.fullmatch(
        r"(?P<grant>Another target creature gains indestructible until end of turn\.) "
        r"Put a \+1/\+1 counter and a lifelink counter on that creature and "
        r"a \+1/\+1 counter and a lifelink counter on (?P<source>[^.]+)\.",
        text, re.I,
    )
    if match is None:
        return None
    from ..counter_placement_sets import (
        SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD, SOURCE_TARGET_COUNTER_BATCH_VERSION_FIELD,
        source_target_counter_batch_projection,
    )
    from ..rules.source_references import SourceReferenceSpec

    if not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    grant = compile_component(match["grant"])
    template, effects, _slot, mechanics = compile_component("Put a +1/+1 counter and a lifelink counter on target creature.")
    if template is None or len(effects) != 1 or grant[2] is None:
        return None
    paired = {**effects[0], SOURCE_TARGET_COUNTER_BATCH_VERSION_FIELD: 1,
              SOURCE_TARGET_COUNTER_BATCH_CARD_FIELD: "$source.zone_object"}
    try:
        source_target_counter_batch_projection(paired)
    except (ValueError, TypeError, KeyError):
        return None
    return _program((grant, (template, (paired,), grant[2], mechanics)), schema=grant[2])


def bound_effect_program_template(
    text: str, *, compile_component: ComponentCompiler, source_name: str = ""
) -> BoundEffectProgramTemplate | None:
    """Lower one grammatical subject or one explicitly established target."""

    normalized = " ".join(text.strip().split())
    if rounded := _rounded_third_player_rounds(normalized, compile_component):
        return rounded
    if qualified := _qualified_creators_then_destroy(normalized, compile_component):
        return qualified
    if paired := _protect_creature_then_place_paired_counters(normalized, source_name, compile_component):
        return paired
    if normalized.casefold() in (
        _CONTROL_HASTE_UNTAP_GOAD_TEXT, f"{_CONTROL_HASTE_UNTAP_GOAD_TEXT} {_GOAD_REMINDER}",
    ):
        normalized = (
            "Gain control of target creature until end of turn. It gains haste until end of turn. "
            "Untap that creature. Goad it."
        )
    linkage_text = re.sub(r"\banother target\b", "target", normalized, flags=re.IGNORECASE)
    if not normalized or any(c in normalized for c in ('"', "(", ")")):
        return None
    target_count = len(_TARGET_WORD.findall(normalized))
    if target_count > 1:
        return None
    if target_count == 1:
        sentences = _sentence_partition(normalized)
        affected_search = _target_controller_search_program(sentences, compile_component)
        if affected_search is not None:
            return affected_search
        if " controller " in normalized.casefold() or "that player " in normalized.casefold():
            for clauses in (sentences, _partition(normalized, ", then ")):
                fixed_result = _target_controller_fixed_result_program(clauses, compile_component)
                if fixed_result is not None:
                    return fixed_result
        from .target_recipient_results import target_recipient_result_template
        recipient_result = target_recipient_result_template(normalized,compile_component=compile_component)
        if recipient_result is not None:
            return recipient_result
    if _UNSAFE_LINKAGE.search(linkage_text):
        clauses = _sentence_partition(normalized)
        if (
            target_count != 1 or clauses is None
            or any(_UNSAFE_LINKAGE.search(re.sub(r"\banother target\b", "target", clause, flags=re.IGNORECASE))
                   for clause in clauses[:-1])
        ):
            return None
        from .temporary_target_interactions import linked_creature_subtype_stats_template

        conditional = linked_creature_subtype_stats_template(clauses[-1])
        if conditional is None:
            return None
        return _single_target_reference(normalized, compile_component, conditional_tail=(clauses[-1], conditional))
    shared = _shared_player_subject(normalized, compile_component)
    if shared is not None:
        return shared
    return _single_target_reference(normalized, compile_component) if target_count == 1 else None


__all__ = [
    "BOUND_EFFECT_PROGRAM_CAPABILITY", "BOUND_EFFECT_PROGRAM_MECHANIC",
    "BOUND_EFFECT_PROGRAM_TEMPLATE_ID", "BoundEffectProgramTemplate", "bound_effect_program_template",
]
