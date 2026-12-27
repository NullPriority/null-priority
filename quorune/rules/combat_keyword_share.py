"""The exact beginning-of-combat share of represented creature keyword variants."""

from collections.abc import Mapping

from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES, normalized_effective_keywords
from ..landwalk_vocabulary import LANDWALK_KEYWORDS
from ..object_predicate import ObjectQuerySpec
from ..qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS
from ..replacement.immutable import FrozenMap, immutable_fingerprint, thaw_value


CAPABILITY = "continuous.resolution.combat_creature_keyword_share"
MECHANIC = "cr-611-continuous-effects"
TEMPLATE = "combat-creature-keyword-share-v1"
OPERATION = "modify_all_matching_permanents_until_end_of_turn"
VERSION = "combat_keyword_share_version"
CHOICE_VERSION = 3
CHOICE_TEMPLATE = "combat-creature-keyword-choice-v1"
CHOICE_CAPABILITY = "continuous.resolution.combat_creature_keyword_choice"
CHOICE_KEYWORDS = ("First Strike", "Vigilance", "Lifelink")
CONDITION = FrozenMap({"all": [{"field": "step", "op": "eq", "value": "beginning_combat"}]})
UPKEEP_CONDITION = FrozenMap({"all": [{"field": "step", "op": "eq", "value": "upkeep"}]})
UPKEEP_CAPABILITY = "trigger.upkeep.share_keywords_until_eot"
UPKEEP_KEYWORDS = ("Flying", "Fear", "First Strike", "Double Strike", "Trample", "Vigilance",
                   *(word.title() for word in sorted(LANDWALK_KEYWORDS)))
# Ordered as printed. The compiler and dependency walk must agree with
# resolution about which families this one instruction actually directs.
DIRECTED_KEYWORDS = (
    "First Strike", "Flying", "Deathtouch", "Double Strike", "Haste", "Hexproof",
    "Indestructible", "Lifelink", "Menace", "Reach", "Skulk", "Trample", "Vigilance",
)
_KEYWORDS = DIRECTED_KEYWORDS + tuple(
    keyword.title() for keyword in sorted(QUALIFIED_HEXPROOF_KEYWORDS)
    if "Hexproof" in DIRECTED_KEYWORDS
)


def combat_keyword_share_query(controller):
    return ObjectQuerySpec(zones=("battlefield",), controller=controller, types_all=("creature",))


def combat_keyword_share_effect(controller="$controller", *, version=1):
    return {"op": OPERATION, VERSION: version, "predicate": combat_keyword_share_query(controller).to_dict()}


def combat_keyword_share_effect_is_exact(effect, *, controller="$controller"):
    return (isinstance(effect, Mapping) and type(effect.get(VERSION)) is int
            and effect[VERSION] in (1, 2)
            and FrozenMap(effect) == FrozenMap(combat_keyword_share_effect(controller, version=effect[VERSION])))


def combat_keyword_choice(branches, *, controller="$controller"):
    """One mandatory scalar choice, never a mode or a target on the stack."""
    return {
        "op": "choose_option", VERSION: CHOICE_VERSION, "player": controller,
        "prompt": "Choose an ability for creatures you control.",
        "options": [{"id": word, "label": word} for word in CHOICE_KEYWORDS],
        "then_by_choice": branches,
    }


def _expected_keyword_choice(controller):
    branches = {
        word: [{"op": OPERATION, "predicate": combat_keyword_share_query(controller).to_dict(),
                "power": 0, "toughness": 0, "keywords": [word]}]
        for word in CHOICE_KEYWORDS
    }
    return combat_keyword_choice(branches, controller=controller)


def validate_combat_keyword_choice(continuation, response, query):
    """Check the suspended version-three choice before scheduling any branch."""
    from ..semantic_choices.model import ScalarChoice, SemanticChoiceError

    controller = continuation.semantic_frame.controller
    stack = query.stack_object(continuation.stack_ref)
    if (stack is None or stack.kind not in {"triggered_ability", "triggered_ability_copy"}
            or stack.targets or stack.modes or stack.controller != controller or controller not in query.active_seats):
        raise SemanticChoiceError("The combat keyword choice lost its untargeted trigger or controller")
    supplied = [response[key] for key in ("choice", "option") if key in response]
    if (len(supplied) != 1 or type(supplied[0]) is not str or supplied[0] not in CHOICE_KEYWORDS
            or set(response) - {"action", "choice", "option", "choice_schema"}
            or ("choice_schema" in response and immutable_fingerprint(response["choice_schema"])
                != immutable_fingerprint(ScalarChoice("choice", CHOICE_KEYWORDS).choice_schema()))):
        raise SemanticChoiceError("Choose exactly one offered combat keyword")
    expected = _expected_keyword_choice(controller)
    expected.update(_choice_actor=controller, _legal_values=CHOICE_KEYWORDS, _stack_label=stack.label,
                    _source_ref=continuation.effect.get("_source_ref"))
    if immutable_fingerprint(continuation.effect) != immutable_fingerprint(expected):
        raise SemanticChoiceError("The combat keyword options or their grants changed")


def _choice_dependencies(effect, mechanic_ids):
    from .fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities

    choice = thaw_value(effect)
    if type(choice.get(VERSION)) is not int or choice != _expected_keyword_choice("$controller"):
        return ()
    required = {CHOICE_CAPABILITY}
    for word, branch in choice["then_by_choice"].items():
        owners = fixed_resolution_characteristic_set_node_capabilities(
            effects=branch, target_schema=None, mechanic_ids=mechanic_ids,
        )
        if not owners:
            return ()
        required.update(owners)
        required.update(FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[word])
    return tuple(sorted(required))


def combat_keyword_share_result_dependencies(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1 or MECHANIC not in mechanic_ids:
        return ()
    if isinstance(effects[0], Mapping) and effects[0].get(VERSION) == CHOICE_VERSION:
        return _choice_dependencies(effects[0], mechanic_ids)
    if not combat_keyword_share_effect_is_exact(effects[0]):
        return ()
    if effects[0][VERSION] == 2:
        return tuple(sorted({
            UPKEEP_CAPABILITY, "protection.typed.debt", "continuous.ability.fixed_query_keyword_grant",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            *(cap for keyword in UPKEEP_KEYWORDS for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
        }))
    return tuple(sorted({
        CAPABILITY, "continuous.resolution.fixed_characteristics_until_end_of_turn",
        *(capability for keyword in _KEYWORDS for capability in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]),
    }))


def combat_keyword_share_program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    choice = CHOICE_CAPABILITY in getattr(program, "capability_dependencies", ())
    if not choice and not any(VERSION in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = combat_keyword_share_result_dependencies(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    expected = UPKEEP_CONDITION if required and program.effects[0][VERSION] == 2 else CONDITION
    if choice or CHOICE_CAPABILITY in required:
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        span = program.provenance.get("source_span")
        if (CHOICE_CAPABILITY not in required or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or not isinstance(span, Mapping)
                or any(type(span.get(key)) is not int for key in ("line", "start", "end"))
                or span["line"] < 1 or not 0 <= span["start"] < span["end"]):
            raise ValueError("The combat keyword choice requires the complete source-spanned, unlimited trigger")
    if (not required or program.event != "step.begin" or program.active_zone != "battlefield"
            or FrozenMap(program.event_condition or {}) != expected or program.handlers or program.cost_schema is not None):
        raise ValueError("The combat keyword share requires its exact unconditional battlefield schedule")
    return required


def shared_creature_keywords(host, creatures):
    """Capture actual keyword labels once, keeping each Hexproof quality distinct."""
    current = set().union(*(normalized_effective_keywords(host, creature) for creature in creatures))
    if "trample over planeswalkers" in current:
        raise ValueError("Trample over planeswalkers needs its own admitted combat assignment owner")
    if any(label.startswith("hexproof from ") and label not in QUALIFIED_HEXPROOF_KEYWORDS
           for label in current):
        raise ValueError("Unsupported Hexproof variant in combat keyword share")
    # The query expansion includes 'hexproof' for qualified labels. It must
    # never be used as the grant set, which consists only of actual labels.
    return tuple(keyword for keyword in _KEYWORDS if keyword.casefold() in current)

def upkeep_share_operations(host, creatures):
    """Copy the current protection qualities as fragments, independent of their display labels."""
    from ..ability_fragments import ability_fragment_to_dict, canonical_ability_fragments, protection_specs
    from ..continuous_effect_model import ContinuousOperation

    labels = set()
    protections = {}
    for creature in creatures:
        labels.update(normalized_effective_keywords(host, creature))
        data = host._effective_card_data(creature)
        for spec in protection_specs(canonical_ability_fragments(data.get("ability_fragments", ()))):
            protections[spec.fingerprint] = ability_fragment_to_dict(spec)
    operations = [ContinuousOperation("add_ability", word) for word in UPKEEP_KEYWORDS
                  if word.casefold() in labels]
    if protections:
        operations.append(ContinuousOperation("add_ability", "Protection"))
        operations.extend(ContinuousOperation("add_ability_fragment", protections[key]) for key in sorted(protections))
    return tuple(operations)
