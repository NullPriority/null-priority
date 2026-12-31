"""Lower the numbered Hideaway keyword into its ordinary entry trigger."""

from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..hideaway_model import (
    HIDEAWAY_ATTACK_MECHANIC, HIDEAWAY_ATTACK_TEMPLATE, hideaway_attack_condition, hideaway_attack_effect,
    HIDEAWAY_MECHANIC, HIDEAWAY_PLAY_MECHANIC, HIDEAWAY_PLAY_TEMPLATE, HIDEAWAY_REQUIRED_POWER,
    HideawaySelection, hideaway_play_effect,
)
from . import regex_working_set as re
from .fixed_numbers import fixed_number
from .gated_node import build_gated_triggered_node


_PRINTED_HIDEAWAY = re.compile(
    r"Hideaway (?P<count>[1-9][0-9]*)(?: \(When this (?P<subject>[a-z]+) enters, look at the top "
    r"(?P<reminder>[a-z]+) cards of your library, "
    r"exile one face down, then put the rest on the bottom in a random order\.\))?\.?$", re.I,
)
_PRINTED_PLAY = re.compile(
    r"You may play the exiled card without paying its mana cost if (?P<condition>.+)\.", re.I,
)


def hideaway_play_template(text, *, source_name="source"):
    from .public_characteristic_aggregates import public_creature_power_threshold

    from ..hideaway_model import LINKED_SPELL_TEMPLATE, LINKED_SPELL_TEXT, linked_spell_effect

    if text.casefold() == LINKED_SPELL_TEXT:
        return LINKED_SPELL_TEMPLATE, (linked_spell_effect(),), None, (HIDEAWAY_PLAY_MECHANIC,)
    match = _PRINTED_PLAY.fullmatch(text)
    if match is None:
        return None
    if match["condition"].casefold() == "you control four or more legendary creatures":
        from ..hideaway_model import HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE, hideaway_legendary_creatures_effect

        return HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE, (hideaway_legendary_creatures_effect(),), None, (HIDEAWAY_PLAY_MECHANIC,)
    if match["condition"].casefold() == "an opponent was dealt 7 or more damage this turn":
        from ..hideaway_model import HIDEAWAY_DAMAGE_MECHANIC, HIDEAWAY_DAMAGE_TEMPLATE, hideaway_damage_effect

        return HIDEAWAY_DAMAGE_TEMPLATE, (hideaway_damage_effect(),), None, (HIDEAWAY_DAMAGE_MECHANIC,)
    if match["condition"].casefold() == "you attacked with three or more creatures this turn":
        from .public_state_fact_queries import fixed_public_fact_condition

        if fixed_public_fact_condition(match["condition"], source_name=source_name) != hideaway_attack_condition():
            return None
        return HIDEAWAY_ATTACK_TEMPLATE, (hideaway_attack_effect(),), None, (HIDEAWAY_ATTACK_MECHANIC,)
    condition = public_creature_power_threshold(match["condition"])
    if (condition is None or condition.amount != HIDEAWAY_REQUIRED_POWER or condition.aggregate.reduction != "sum"):
        return None
    return HIDEAWAY_PLAY_TEMPLATE, (hideaway_play_effect(),), None, (HIDEAWAY_PLAY_MECHANIC,)


def hideaway_keyword_node(*, node_id, line, material_line, span, capability_registry,
                          capability_profile, residuals, printed_card_types, mechanics=()):
    permanent_types = PERMANENT_CARD_TYPES.intersection(printed_card_types)
    match = _PRINTED_HIDEAWAY.fullmatch(line)
    if not permanent_types or not match or material_line.casefold().removesuffix(".") != f"hideaway {match['count']}":
        return None
    nonland = "land" not in permanent_types
    if match["subject"]:
        subject = match["subject"].casefold()
        # The registered land template only covers its original reminder wording.
        if subject not in (permanent_types | {"permanent"} if nonland else {"land"}):
            return None
    try:
        count = fixed_number(match["count"])
        if match["reminder"] and fixed_number(match["reminder"]) != count:
            return None
    except (ValueError, KeyError):
        return None
    selection = HideawaySelection(count, nonland)
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=selection.capabilities,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="permanent.enter.self",
        reason="Hideaway needs the private selection and exact linked exile authorities",
        template_id=selection.template_id,
        effects=(selection.effect(),),
        mechanics=(HIDEAWAY_MECHANIC, "fixed-library-selection"),
    )


_UPKEEP_MILL_PLAY = re.compile(
    r"At the beginning of your upkeep, you may mill three cards\. "
    r"Then if there are twenty or more cards in your graveyard, "
    r"you may play the exiled card without paying its mana cost\.?",
    re.I,
)


def hideaway_upkeep_mill_play_node(*, node_id, line, material_line, span, capability_registry,
                                   capability_profile, residuals, **_ignored):
    from ..hideaway_model import (
        HIDEAWAY_GRAVEYARD_MECHANIC, HIDEAWAY_GRAVEYARD_TEMPLATE, hideaway_graveyard_effect,
    )
    from ..rules.hideaway_play import (
        HIDEAWAY_GRAVEYARD_CAPABILITIES, _GRAVEYARD_MILL_EFFECT, _GRAVEYARD_UPKEEP_CONDITION,
    )

    if _UPKEEP_MILL_PLAY.fullmatch(" ".join(material_line.split())) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=HIDEAWAY_GRAVEYARD_CAPABILITIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="step.begin",
        event_condition=_GRAVEYARD_UPKEEP_CONDITION,
        reason="Hideaway upkeep mill-and-play needs the numbered nonland exile and graveyard-count authorities",
        template_id=HIDEAWAY_GRAVEYARD_TEMPLATE,
        effects=(_GRAVEYARD_MILL_EFFECT, hideaway_graveyard_effect()),
        mechanics=(HIDEAWAY_GRAVEYARD_MECHANIC, "cr-603-handling-triggered-abilities", "fixed-optional-effect-choice", "mill"),
    )


def concealed_linked_cast_node(*, node_id, line, material_line, span, source_name, capability_registry,
                               capability_profile, residuals):
    from ..rules.source_references import SourceReferenceSpec
    from ..concealed_linked_cast_model import REQUIRED, TEMPLATE, cast_effect, exile_effect
    from .fixed_public_event_trigger_bindings import source_damage_incarnation_condition

    if "exile them face down" not in material_line.casefold():
        return None
    name = SourceReferenceSpec(source_name).regex_pattern
    if not re.fullmatch(
        rf"Whenever {name} deals combat damage to a player, look at the top two cards of your library, "
        r"then exile them face down\. Then you may cast a Hero or noncreature spell from among cards "
        rf"exiled with {name} without paying its mana cost\.", " ".join(material_line.split()), re.I,
    ):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=REQUIRED, capability_registry=capability_registry,
        capability_profile=capability_profile, residuals=residuals, event="damage.dealt.self",
        event_condition={"all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            source_damage_incarnation_condition(),
        ]},
        reason="Combat damage needs a private linked library batch and a single resolving cast",
        template_id=TEMPLATE, effects=(exile_effect(), cast_effect()),
        mechanics=("cr-603-handling-triggered-abilities", "combat-private-linked-spell-cast"),
    )
