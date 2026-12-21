"""The exact beginning-of-combat share of represented creature keyword variants."""

from collections.abc import Mapping

from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES, normalized_effective_keywords
from ..landwalk_vocabulary import LANDWALK_KEYWORDS
from ..object_predicate import ObjectQuerySpec
from ..qualified_hexproof import QUALIFIED_HEXPROOF_KEYWORDS
from ..replacement.immutable import FrozenMap


CAPABILITY = "continuous.resolution.combat_creature_keyword_share"
MECHANIC = "cr-611-continuous-effects"
TEMPLATE = "combat-creature-keyword-share-v1"
OPERATION = "modify_all_matching_permanents_until_end_of_turn"
VERSION = "combat_keyword_share_version"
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


def combat_keyword_share_result_dependencies(*, effects, target_schema, mechanic_ids):
    if (target_schema is not None or len(effects) != 1 or MECHANIC not in mechanic_ids
            or not combat_keyword_share_effect_is_exact(effects[0])):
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

    if not any(VERSION in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    required = combat_keyword_share_result_dependencies(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    expected = UPKEEP_CONDITION if required and program.effects[0][VERSION] == 2 else CONDITION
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
