from __future__ import annotations

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..fractional_quantity_model import HALF_MILL_MECHANIC, HalfQuantitySpec
from ..query_effect_amount_model import OPPONENT_HAND_MILL_MECHANIC, OpponentHandMillCount
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


MILL_MECHANIC_ID = "mill"
MILL_CAPABILITY_ID = "zone.mill.fixed"
_LARGE_NUMBER_WORDS = {
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
}
_MILL_COUNT_PATTERN = (
    rf"{FIXED_COUNT_PATTERN}|" + "|".join(_LARGE_NUMBER_WORDS)
)
_MILL_SUBJECT = r"(?:(?P<subject>you|target player|target opponent|each player|each opponent) )?"
_FIXED_MILL = re.compile(
    _MILL_SUBJECT
    + rf"(?P<verb>mill|mills) (?P<count>{_MILL_COUNT_PATTERN}) "
    rf"(?P<card_word>cards?)\.?$",
    re.IGNORECASE,
)
_HALF_MILL = re.compile(
    _MILL_SUBJECT + r"(?P<verb>mill|mills) half (?P<possessive>your|their|his or her) library, "
    r"rounded (?P<rounding>up|down)\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FixedMillEffectTemplate:
    template_id: str
    effect: Mapping[str, Any]
    target_schema: Mapping[str, Any] | None = None
    mechanic_ids: tuple[str, ...] = (MILL_MECHANIC_ID,)

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            (self.effect,),
            self.target_schema,
            self.mechanic_ids,
        )


def _mill_count(value: str) -> int:
    normalized = value.casefold()
    return (
        _LARGE_NUMBER_WORDS[normalized]
        if normalized in _LARGE_NUMBER_WORDS
        else fixed_number(normalized)
    )


def _target_schema(relation: str) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
    }
    if relation == "opponent":
        schema["player_relation"] = "opponent"
    return schema


def _mill_template(subject, count, *, count_kind="fixed", extra_mechanics=()):
    mechanics = (MILL_MECHANIC_ID, *extra_mechanics)
    if subject in {"each player", "each opponent"}:
        return FixedMillEffectTemplate(
            template_id=f"mill-{count_kind}-{subject.replace(' ', '-')}-v1",
            effect={"op": "mill", "scope": "all_active_players" if subject == "each player" else "controller_opponents", "count": count},
            mechanic_ids=mechanics,
        )
    targeted = subject.startswith("target ")
    relation = "opponent" if subject == "target opponent" else "any"
    suffix = f"target-{relation}" if targeted else "controller"
    return FixedMillEffectTemplate(
        template_id=f"mill-{count_kind}-{suffix}-v1",
        effect={"op": "mill", "player": "$target.0" if targeted else "$controller", "count": count},
        target_schema=_target_schema(relation) if targeted else None,
        mechanic_ids=(*mechanics, "cr-115-targets") if targeted else mechanics,
    )


_COMMITTED_MILLED_CREATURE_TOKENS = re.compile(
    r"Each player mills X cards\. For each creature card put into a graveyard this way, "
    r"you create a tapped (?P<definition>[^.,]+) creature token\.",
    re.IGNORECASE,
)


def committed_milled_creature_token_template(text):
    match = _COMMITTED_MILLED_CREATURE_TOKENS.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    from .declared_effect_amounts import DECLARED_EFFECT_AMOUNT_MECHANIC
    from ..rules.milled_creature_tokens import MilledCreatureTokens
    from .token_templates import fixed_token_creation_effect_template

    token = fixed_token_creation_effect_template("Create a tapped " + match["definition"] + " creature token.")
    if token is None:
        return None
    try:
        result = MilledCreatureTokens(token.effect)
    except (TypeError, ValueError):
        return None
    return ("announced-x-mill-committed-creature-tokens-v1", (result.effect(),), None,
            (MILL_MECHANIC_ID, DECLARED_EFFECT_AMOUNT_MECHANIC, *token.mechanics))


def committed_mill_card_template(text):
    normalized = " ".join(text.split()).casefold()
    if normalized.startswith("mill ") and normalized.endswith(" life."):
        body, separator, tail = normalized.partition(". you gain ")
        if separator and tail in {"1 life.", "2 life."}:
            from ..rules.closed_effect_program_shapes import CLOSED_EFFECT_PROGRAM_MECHANIC

            if result := committed_mill_card_template(body + "."):
                first = result[1][0]
                if first.get("followup", {}).get("selector") == "permanent":
                    life = {"op": "life", "player": "$controller", "delta": int(tail[0])}
                    return ("mill-filtered-hand-then-life-v1", (first, life), None,
                            (CLOSED_EFFECT_PROGRAM_MECHANIC, MILL_MECHANIC_ID, "cr-119-life"))
    if normalized.startswith("mill ") and normalized.endswith("your hand."):
        from _quorune_rules_native import ScopedCommittedMill

        if matched := ScopedCommittedMill.filtered_hand(normalized):
            from ..rules.milled_creature_land_to_hand import FilteredMillHandChoice

            count, minimum, maximum, selector = matched
            result = FilteredMillHandChoice(count=count, minimum=minimum, maximum=maximum, selector=selector)
            return "mill-filtered-public-hand-choice-v1", (result.effect(),), None, (MILL_MECHANIC_ID,)
    paid = re.fullmatch(
        rf"mill (?P<count>{_MILL_COUNT_PATTERN}) (?P<card_word>cards?)\. then you may pay "
        r"\{(?P<generic>[1-9][0-9]?)\} and (?P<life>[1-9][0-9]?) life\. "
        r"if you do, put a card from among those cards into your hand\.",
        normalized,
    )
    if paid is not None:
        from ..rules.mill_paid_hand_return import MillPaidHandReturn

        try:
            result = MillPaidHandReturn(_mill_count(paid["count"]), int(paid["generic"]), int(paid["life"]))
        except ValueError:
            return None
        if (result.count == 1) != (paid["card_word"] == "card"):
            return None
        return "mill-committed-paid-one-card-to-hand-v1", (result.effect(),), None, (MILL_MECHANIC_ID,)
    if normalized == (
        "mill four cards. you may put up to two creature and/or land cards "
        "from among the milled cards into your hand."
    ):
        from ..rules.milled_creature_land_to_hand import MillCreatureLandToHand

        return ("mill-committed-creature-land-hand-choice-v1", (MillCreatureLandToHand().effect(),),
                None, (MILL_MECHANIC_ID,))
    if normalized == "mill five cards, then return a creature card milled this way to your hand.":
        from ..rules.milled_creature_land_to_hand import MILL_REQUIRED_CREATURE_TEMPLATE, MillRequiredCreatureToHand

        return (MILL_REQUIRED_CREATURE_TEMPLATE, (MillRequiredCreatureToHand().effect(),), None, (MILL_MECHANIC_ID,))
    if normalized == "mill three cards. you may put a land card from among them into your hand.":
        from ..rules.milled_creature_land_to_hand import MILL_ATTACK_LAND_TEMPLATE, MillAttackLandToHand

        return (MILL_ATTACK_LAND_TEMPLATE, (MillAttackLandToHand().effect(),),
                None, (MILL_MECHANIC_ID,))
    if normalized == (
        "mill seven cards. then put all cards that have an adventure "
        "from among the milled cards into your hand."
    ):
        from ..rules.committed_mill_cards import MillAdventuresToHand

        result = MillAdventuresToHand()
        return "mill-committed-adventures-to-hand-v1", (result.effect(),), None, (MILL_MECHANIC_ID,)
    if normalized == (
        "mill seven cards. then put a creature, enchantment, or land card "
        "from among the milled cards onto the battlefield."
    ):
        from ..rules.milled_permanent_battlefield import MillOnePermanentToBattlefield

        result = MillOnePermanentToBattlefield()
        return "mill-committed-one-permanent-to-battlefield-v1", (result.effect(),), None, (MILL_MECHANIC_ID,)
    return None


SELECTED_GRAVEYARD_MILL_TEMPLATE = "mill-selected-player-graveyard-count-v1"
SELECTED_GRAVEYARD_MILL_MECHANIC = "selected-player-graveyard-mill"


def selected_player_graveyard_mill_template(text: str) -> FixedMillEffectTemplate | None:
    """Lower one mandatory target-player mill equal to that player's graveyard size."""
    normalized = " ".join(text.strip().split())
    if re.fullmatch(
        r"Target player mills X cards, where X is the number of cards in that player['’]s graveyard\.?",
        normalized,
        re.IGNORECASE,
    ) is None:
        return None
    from ..selected_graveyard_mill_count import SelectedGraveyardMillCount

    return FixedMillEffectTemplate(
        template_id=SELECTED_GRAVEYARD_MILL_TEMPLATE,
        effect={"op": "mill", "player": "$target.0", "count": SelectedGraveyardMillCount().to_dict()},
        target_schema=_target_schema("any"),
        mechanic_ids=(MILL_MECHANIC_ID, SELECTED_GRAVEYARD_MILL_MECHANIC, "cr-115-targets"),
    )


def fixed_mill_effect_template(text: str) -> FixedMillEffectTemplate | None:
    """Lower one mandatory Mill through a closed count and recipient shape."""
    if selected_graveyard := selected_player_graveyard_mill_template(text):
        return selected_graveyard
    if re.fullmatch(r"Each opponent mills cards equal to the number of cards in their hand\.?$",
                    text.strip(), re.IGNORECASE):
        return _mill_template(
            "each opponent", OpponentHandMillCount().to_dict(), count_kind="current-hand",
            extra_mechanics=(OPPONENT_HAND_MILL_MECHANIC,),
        )
    fixed = _FIXED_MILL.fullmatch(text.strip())
    match = fixed or _HALF_MILL.fullmatch(text.strip())
    if match is None:
        return None
    subject = str(match.group("subject") or "controller").casefold()
    controller = subject in {"controller", "you"}
    if controller != (match["verb"].casefold() == "mill"):
        return None
    if fixed is not None:
        count = _mill_count(match["count"])
        if (count == 1) != (match["card_word"].casefold() == "card"):
            return None
        return _mill_template(subject, count)
    if controller != (match["possessive"].casefold() == "your"):
        return None
    half = HalfQuantitySpec(match["rounding"].casefold())
    return _mill_template(subject, half.to_dict(), count_kind="half", extra_mechanics=(HALF_MILL_MECHANIC,))


__all__ = [
    "fixed_mill_effect_template",
    "FixedMillEffectTemplate",
    "linked_milled_cards_binding_template",
    "LinkedMillBindingTemplate",
    "MILL_CAPABILITY_ID",
    "MILL_MECHANIC_ID",
]


EVENT_MILL_RECIPIENT_CAPABILITY='zone.mill.event_recipient'
EVENT_MILL_RECIPIENT_MECHANIC='fixed-event-recipient-mill'
ATTACKER_CONTROLLER_MILL_MECHANIC = "fixed-attacker-controller-mill"


EQUIPPED_WOLF_MILL_MECHANIC = "equipped-combat-wolf-and-mill"


def event_recipient_mill_result(binding,body,*,compile_fixed,source_name):
    """One mandatory mill bound to an independently guaranteed event player."""
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        and body == binding.body
        and body.casefold() == "you create a 2/2 green wolf creature token and that player mills ten cards."
    ):
        token = compile_fixed("Create a 2/2 green Wolf creature token.")
        mill = event_recipient_mill_result(binding, "That player mills ten cards.",
                                           compile_fixed=compile_fixed, source_name=source_name)
        if token[0] is None or token[2] is not None or len(token[1]) != 1 or mill is None:
            return None
        _, effects, _, mechanics = mill[0]
        return (
            "equipped-combat-wolf-and-mill-v1", (*token[1], *effects), None,
            (*token[3], *mechanics, EQUIPPED_WOLF_MILL_MECHANIC),
        ), False
    match = re.fullmatch(
        r"(?P<subject>that player|they|defending player|that creature['’]s controller) mills? (?P<body>.+)",
        body, re.I,
    )
    if match is None:
        return None
    subject = match["subject"].casefold()
    attacker_controller = subject in {"that creature's controller", "that creature’s controller"}
    player = None
    if attacker_controller:
        from ..qualified_attack_model import defended_player_or_planeswalker_condition
        from ..target_controller_information import occurrence_controller_reference

        if ((binding.event.value, binding.variant, binding.active_zone)
                != ("creature.attacks", "public_attack_a_creature", "battlefield")
                or binding.event_condition != defended_player_or_planeswalker_condition()):
            return None
        player = occurrence_controller_reference()
    elif subject == 'defending player':
        from .event_player_results import _event_player
        player=_event_player(binding,'defending player')
    elif binding.event.value=='spell.cast':player='$context.player'
    else:
        from ..native_rules import native
        player = native.DamageEventBindings.player_recipient(binding.event.value, binding.event_condition)
    if player is None:return None
    amount = match["body"]
    if re.match(r"^half\b", amount, re.IGNORECASE):
        half = re.fullmatch(r"half (?:their|his or her) library, rounded (up|down)\.?", amount, re.IGNORECASE)
        if half is None:
            return None
        amount = f"half your library, rounded {half[1]}."
    normalized='Mill '+amount
    from .scalar_effect_amounts import scalar_effect_amount_template
    scalar=scalar_effect_amount_template(normalized,source_name=source_name,event=binding.event.value,
        source_event=binding.event.value.endswith('.self'),compile_fixed=compile_fixed)
    fixed=fixed_mill_effect_template(normalized)
    compiled=scalar or (fixed.compiled() if fixed is not None else None)
    if compiled is None or compiled[2] is not None or len(compiled[1])!=1:return None
    effect=compiled[1][0]
    if effect.get('op')!='mill' or effect.get('player')!='$controller':return None
    if attacker_controller and type(effect.get("count")) is not int:
        return None
    mechanics = (*compiled[3], EVENT_MILL_RECIPIENT_MECHANIC)
    if attacker_controller:
        mechanics += (ATTACKER_CONTROLLER_MILL_MECHANIC,)
    return ('fixed-event-recipient-mill-v1',({**effect,'player':player},),None,mechanics),False


@dataclass(frozen=True, slots=True)
class LinkedMillBindingTemplate:
    """CR 701.17c binding linking a follow-up reference to a MillResult."""

    template_id: str
    binding_key: str
    public_zones_only: bool = True
    quantifier: str | None = None
    effect: Mapping[str, Any] | None = None


_LINKED_MILLED_CARD_REF = re.compile(
    r"(?P<phrase>the cards? milled this way|cards? milled this way|the milled cards?|that milled card|a milled card)",
    re.IGNORECASE,
)


def linked_milled_cards_binding_template(
    text: str,
    *,
    binding_key: str = "mill_result",
) -> LinkedMillBindingTemplate | None:
    """Bind 'cards milled this way' / 'the milled card' phrases to a typed MillResult."""
    if type(binding_key) is not str or not binding_key:
        raise ValueError("Linked mill binding requires a non-empty binding_key")
    match = _LINKED_MILLED_CARD_REF.fullmatch(" ".join(text.strip().split()).rstrip("."))
    if match is None:
        return None
    phrase = match["phrase"].casefold()
    quantifier = "a" if phrase == "a milled card" else "the"
    return LinkedMillBindingTemplate(
        template_id="mill-linked-public-result-binding-v1",
        binding_key=binding_key,
        public_zones_only=True,
        quantifier=quantifier,
        effect={
            "op": "resolve_milled_cards",
            "binding": f"${binding_key}",
            "public_zones_only": True,
            "quantifier": quantifier,
        },
    )


def entry_mill_land_reflexive_template(text):
    from ..reflexive_trigger_model import REFLEXIVE_PAYMENT_MECHANIC
    from ..rules.mill_land_return_reflexive import MILL_LAND_REFLEXIVE_TEMPLATE, mill_land_reflexive_effect

    match = re.fullmatch(
        r"(Mill [^.]+\.) When you do, return target land card from your graveyard to the battlefield tapped\.",
        " ".join(text.split()), re.IGNORECASE,
    )
    if match is None:
        return None
    parent = fixed_mill_effect_template(match[1])
    if parent is None or parent.target_schema is not None:
        return None
    count = parent.effect.get("count")
    if (set(parent.effect) != {"op", "player", "count"} or parent.effect["player"] != "$controller"
            or type(count) is not int or not 1 <= count <= 20):
        return None
    return MILL_LAND_REFLEXIVE_TEMPLATE, (mill_land_reflexive_effect(count),), None, (
        *parent.mechanic_ids, REFLEXIVE_PAYMENT_MECHANIC,
    )
