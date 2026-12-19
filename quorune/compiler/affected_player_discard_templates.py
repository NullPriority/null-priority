from __future__ import annotations

"""Closed affected-player choices for fixed hand-card instructions."""

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from . import regex_working_set as re
from typing import Any, Mapping

from ..library_order_model import AFFECTED_HAND_TOP_MECHANIC, HAND_TOP_APNAP_RESULT
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..random_discard import random_discard_effect_template
from ..util import stable_json
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .effect_template_result import EffectTemplate


FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC = "fixed-affected-player-discard"
FIXED_AFFECTED_PLAYER_DISCARD_CAPABILITY = "choice.affected_player.fixed_discard"
FIXED_CONTROLLER_DISCARD_MECHANIC = "fixed-controller-card-discard"
FIXED_CONTROLLER_DISCARD_CAPABILITY = "choice.affected_player.fixed_controller_discard"
FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC = "fixed-context-player-discard"
FIXED_CONTEXT_PLAYER_DISCARD_CAPABILITY = "trigger.result.fixed_context_player_discard"
EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC = "equipped-combat-player-discard-untap"
FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC = "fixed-affected-player-hand-exile"
FIXED_AFFECTED_PLAYER_HAND_EXILE_CAPABILITY = "choice.affected_player.fixed_hand_exile"
_HAND_MECHANIC = "cr-402-hand"
_TARGETS_MECHANIC = "cr-115-targets"
_INSTRUCTION = re.compile(
    r"^(?P<subject>target player|target opponent|each player|each opponent) "
    r"discards (?:(?P<one>a|one) card|(?P<many>two|three) cards)\.?$",
    re.IGNORECASE,
)
_HAND_EXILE_INSTRUCTION = re.compile(
    r"^(?P<subject>target player|target opponent|each player|each opponent) "
    r"exiles (?:(?P<one>a|one) card|(?P<many>two|three) cards) from (?:their|his or her) hand\.?$",
    re.IGNORECASE,
)
_HAND_TOP_INSTRUCTION = re.compile(
    r"(?P<subject>target player|target opponent|each player|each opponent) "
    r"(?P<verb>puts|chooses) (?P<count>a|one|two|three) (?P<noun>cards?) from their hand"
    r"(?: and puts (?P<link>it|them))? on top of their library(?: in any order)?\.?",
    re.IGNORECASE,
)
_COUNTS = {"a": 1, "one": 1, "two": 2, "three": 3}
_HAND_PREDICATE = ObjectQuerySpec(zones=("hand",))
_CLOSED_PREDICATE = stable_json(_HAND_PREDICATE.to_dict())


class AffectedPlayerDiscardSubject(str, Enum):
    CONTROLLER = "controller"
    TARGET_PLAYER = "target_player"
    TARGET_OPPONENT = "target_opponent"
    EACH_PLAYER = "each_player"
    EACH_OPPONENT = "each_opponent"

    @property
    def targeted(self) -> bool:
        return self in {
            AffectedPlayerDiscardSubject.TARGET_PLAYER,
            AffectedPlayerDiscardSubject.TARGET_OPPONENT,
        }

    @property
    def opponent_only(self) -> bool:
        return self in {
            AffectedPlayerDiscardSubject.TARGET_OPPONENT,
            AffectedPlayerDiscardSubject.EACH_OPPONENT,
        }


_SUBJECTS = {
    "target player": AffectedPlayerDiscardSubject.TARGET_PLAYER,
    "target opponent": AffectedPlayerDiscardSubject.TARGET_OPPONENT,
    "each player": AffectedPlayerDiscardSubject.EACH_PLAYER,
    "each opponent": AffectedPlayerDiscardSubject.EACH_OPPONENT,
}


def fixed_affected_player_discard_predicate_is_closed(
    value: Mapping[str, Any],
) -> bool:
    try:
        predicate = ObjectQuerySpec.from_dict(value)
    except (TypeError, ValueError):
        return False
    return stable_json(predicate.to_dict()) == _CLOSED_PREDICATE


def _affected_player_hand_choice(
    subject: AffectedPlayerDiscardSubject, count: int, *, action: str, prompt: str,
) -> dict[str, Any]:
    players: str | list[str] = {
        AffectedPlayerDiscardSubject.CONTROLLER: ["$controller"],
        AffectedPlayerDiscardSubject.EACH_PLAYER: "all",
        AffectedPlayerDiscardSubject.EACH_OPPONENT: "opponents",
    }.get(subject, ["$target.0"])
    effect = {
        "op": "choose_cards_apnap",
        "actor": "$controller",
        "players": players,
        "zone": "hand",
        "predicate": _HAND_PREDICATE.to_dict(),
        "count": count,
        "then": action,
        "hidden": True,
        "prompt": prompt,
    }
    if subject.targeted:
        effect["target"] = "$target.0"
    return effect


def _affected_player_hand_target(subject: AffectedPlayerDiscardSubject) -> Mapping[str, Any] | None:
    if not subject.targeted:
        return None
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent" if subject.opponent_only else "any",
        "count": 1,
    }


@dataclass(frozen=True, slots=True)
class FixedAffectedPlayerDiscardTemplate(EffectTemplate[Mapping[str, Any] | None]):
    subject: AffectedPlayerDiscardSubject
    count: int

    def __post_init__(self) -> None:
        if not isinstance(self.subject, AffectedPlayerDiscardSubject):
            raise ValueError("Affected-player discard subject is malformed")
        supported_counts = (
            {1, 2, 3, 4}
            if self.subject in {AffectedPlayerDiscardSubject.CONTROLLER, AffectedPlayerDiscardSubject.TARGET_PLAYER}
            else {1, 2, 3}
        )
        if self.count not in supported_counts:
            raise ValueError("Affected-player discard count is unsupported")

    @property
    def template_id(self) -> str:
        return (
            f"fixed-affected-player-discard-{self.subject.value}-"
            f"{self.count}-v1"
        )

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        effect = _affected_player_hand_choice(
            self.subject, self.count, action="discard", prompt="Choose the required card(s) to discard.",
        )
        return (deepcopy(effect),)

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        return _affected_player_hand_target(self.subject)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC,
            _HAND_MECHANIC,
            *((_TARGETS_MECHANIC,) if self.subject.targeted else ()),
        )


def fixed_affected_player_discard_effect_template(
    text: str,
) -> FixedAffectedPlayerDiscardTemplate | None:
    """Lower one mandatory fixed affected-player discard instruction."""

    normalized = " ".join(text.strip().split())
    match = _INSTRUCTION.fullmatch(normalized)
    if match is None:
        return None
    count_word = (match.group("one") or match.group("many")).casefold()
    return FixedAffectedPlayerDiscardTemplate(
        subject=_SUBJECTS[match.group("subject").casefold()],
        count=_COUNTS[count_word],
    )


def fixed_affected_player_hand_exile_effect_template(text: str):
    """Lower a fixed face-up exile from each affected player's own hand."""
    match = _HAND_EXILE_INSTRUCTION.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    subject = _SUBJECTS[match["subject"].casefold()]
    count = _COUNTS[(match["one"] or match["many"]).casefold()]
    effect = _affected_player_hand_choice(
        subject, count, action="exile", prompt="Choose the required card(s) to exile.",
    )
    return (
        f"fixed-affected-player-hand-exile-{subject.value}-{count}-v1",
        (effect,),
        _affected_player_hand_target(subject),
        (FIXED_AFFECTED_PLAYER_HAND_EXILE_MECHANIC, _HAND_MECHANIC,
         *((_TARGETS_MECHANIC,) if subject.targeted else ())),
    )


def fixed_affected_player_hand_top_effect_template(text: str):
    match = _HAND_TOP_INSTRUCTION.fullmatch(" ".join(text.strip().split()))
    if match is None:
        return None
    count = _COUNTS[match["count"].casefold()]
    link = match["link"]
    if (
        (match["noun"].casefold() == "card") != (count == 1)
        or (match["verb"].casefold() == "chooses") != (link is not None)
        or (link is not None and (link.casefold() == "it") != (count == 1))
    ):
        return None
    subject = _SUBJECTS[match["subject"].casefold()]
    effect = _affected_player_hand_choice(
        subject, count, action=HAND_TOP_APNAP_RESULT,
        prompt="Choose cards from your hand to put on top of your library, top card first.",
    )
    return (
        "fixed-affected-player-hand-to-top-v1",
        (effect,),
        _affected_player_hand_target(subject),
        (AFFECTED_HAND_TOP_MECHANIC, _HAND_MECHANIC, *((_TARGETS_MECHANIC,) if subject.targeted else ())),
    )


def fixed_controller_discard_effect_template(
    text: str,
) -> FixedAffectedPlayerDiscardTemplate | None:
    """Lower one fixed controller discard only for closed effect sequences."""

    normalized = " ".join(text.strip().split())
    match = re.fullmatch(
        rf"(?:you )?discard (?P<count>{FIXED_COUNT_PATTERN}) cards?\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    count = fixed_number(match.group("count"))
    if count not in {1, 2, 3, 4}:
        return None
    return FixedAffectedPlayerDiscardTemplate(
        subject=AffectedPlayerDiscardSubject.CONTROLLER,
        count=count,
    )


def standalone_controller_discard_effect_template(text: str):
    """Expose the closed controller leaf through its own producer contract."""
    template = fixed_controller_discard_effect_template(text)
    if template is None:
        return None
    identity, effects, schema, mechanics = template.compiled()
    return identity, effects, schema, (*mechanics, FIXED_CONTROLLER_DISCARD_MECHANIC)


def casting_player_discard_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..native_rules import native

    if not native.is_casting_player_mandatory_discard_text(" ".join(material_line.split())):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.affected_player_discard_capability_shapes import (
        CASTING_PLAYER_DISCARD_TEMPLATE, casting_player_discard_dependencies, casting_player_discard_effect,
    )
    from .dependency_gate import explicit_capabilities_gate
    from .ir_model import OracleNode, append_residual

    gate = explicit_capabilities_gate(casting_player_discard_dependencies(),
        capability_registry=capability_registry, capability_profile=capability_profile)
    blocked = (append_residual(residuals, kind="dependency_contract", text=line, span=span,
        reason="Casting-player discard requires the committed spell and ordinary private discard authority",
        blockers=gate.blockers),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="spell.cast", effects=(casting_player_discard_effect(),), lowerable=True, exact=not blocked,
        residual_ids=blocked, mechanics=("cr-402-hand", "cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast"),
        template_id=CASTING_PLAYER_DISCARD_TEMPLATE, runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None, capability_fingerprint=closure.fingerprint if closure else None)


def damage_player_discard_result(binding, body: str):
    """Bind an untargeted discard to a normalized damaged-player occurrence."""
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("damage.dealt", "equipped_creature_combat_damage_a_player", "battlefield")
        and body == binding.body
        and body.casefold() == "that player discards a card and you untap all lands you control."
    ):
        from .public_tap_state_set_templates import fixed_public_tap_state_set_effect_template
        from ..rules.affected_player_discard_capability_shapes import EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD

        discard = damage_player_discard_result(binding, "That player discards a card.")
        untap = fixed_public_tap_state_set_effect_template("Untap all lands you control.")
        if discard is None or untap is None:
            return None
        _, (effect,), _, mechanics = discard[0]
        return (
            "equipped-damage-discard-untap-v1",
            ({**effect, EQUIPPED_DAMAGE_DISCARD_PLAYER_FIELD: 1}, *untap.effects), None,
            (*mechanics, *untap.mechanics, EQUIPPED_DAMAGE_DISCARD_UNTAP_MECHANIC),
        ), False
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        == ("damage.dealt.self", "source_combat_damage_player", "battlefield")
        and body == binding.body
        and body.casefold()
        == "that player discards a card and you create a tapped 2/2 black zombie creature token."
    ):
        from .token_templates import fixed_token_creation_effect_template

        discard = damage_player_discard_result(binding, "That player discards a card.")
        token = fixed_token_creation_effect_template("Create a tapped 2/2 black Zombie creature token.")
        if discard is None or token is None:
            return None
        _, (discard_effect,), _, mechanics = discard[0]
        return (
            "combat-player-discard-and-token-v1",
            (discard_effect, token.effect), None,
            (*mechanics, *token.mechanics),
        ), False
    if (binding.event.value == "damage.dealt.self" and binding.active_zone == "battlefield"
            and body == binding.body
            and (discard_first := native.DamageEventBindings.discard_draw_order(binding.variant, body)) is not None):
        from .draw_templates import fixed_draw_effect_template

        recipient = damage_player_discard_result(
            binding, "That player discards a card." if discard_first else "That opponent discards a card.")
        draw = fixed_draw_effect_template("Draw a card.")
        if recipient is None or draw is None:
            return None
        _, discard, _, mechanics = recipient[0]
        _, draws, _, draw_mechanics = draw
        if discard_first:
            return ("combat-player-discard-then-draw-v1", (*discard, *draws), None,
                    (*mechanics, *draw_mechanics)), False
        return ("draw-then-damaged-opponent-discard-v1", (*draws, *discard), None,
                (*draw_mechanics, *mechanics)), False
    match = re.fullmatch(r"(?P<subject>that player|that opponent|they) discards? (?P<body>.+)", body, re.I)
    if match is None:
        return None
    if match["subject"].casefold() == "that opponent" and binding.variant != "source_damage_opponent":
        return None
    player = native.DamageEventBindings.player_recipient(binding.event.value, binding.event_condition)
    if player is None:
        return None
    if (binding.event.value == "damage.dealt.self" and binding.variant == "source_damage_opponent"
            and binding.active_zone == "battlefield" and body == binding.body
            and match["body"].casefold() == "their hand."):
        from ..whole_hand_discard_model import WHOLE_HAND_DISCARD_OPERATION, WHOLE_HAND_DISCARD_MECHANIC

        discard = {"op": WHOLE_HAND_DISCARD_OPERATION, "actor": "$controller", "players": [player]}
        return ("damaged-opponent-whole-hand-discard-v1", (discard,), None,
                (WHOLE_HAND_DISCARD_MECHANIC, "cr-402-hand")), False
    if (binding.event.value == "damage.dealt.self" and binding.variant == "source_combat_damage_player"
            and binding.active_zone == "battlefield" and body == binding.body
            and match["body"].casefold() == "that many cards."):
        base = fixed_controller_discard_effect_template("Discard a card.")
        if base is None:
            return None
        effect = deepcopy(dict(base.effects[0]))
        effect["players"] = [player]
        effect["count"] = "$context.amount"
        effect["prompt"] = "Choose cards to discard."
        return (
            "combat-damage-player-discard-amount-v1", (effect,), None,
            (*base.mechanics, FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC),
        ), False
    instruction = "Discard " + match["body"]
    template = fixed_controller_discard_effect_template(instruction)
    if template is not None and template.count <= 3:
        effect = deepcopy(dict(template.effects[0]))
        effect["players"] = [player]
        return (
            "fixed-damage-player-discard-result-v1", (effect,), None,
            (*template.mechanics, FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC),
        ), False
    random_discard = random_discard_effect_template(instruction)
    if random_discard is None:
        return None
    _, (effect,), _, mechanics = random_discard
    return ("fixed-damage-player-random-discard-v1", ({**effect, "players": [player]},), None, mechanics), False


def defending_player_discard_result(binding,body):
    from .event_player_results import _event_player
    match=re.fullmatch(r'(?P<subject>defending player|its controller) discards? (?P<body>.+)',body,re.I)
    if match is None:return None
    subject=match['subject'].casefold()
    player=_event_player(binding,subject)
    if player is None or (subject=='its controller' and player!='$context.previous_controller'):return None
    template=fixed_controller_discard_effect_template('Discard '+match['body'])
    if template is None or template.count>3:return None
    effect=deepcopy(dict(template.effects[0]));effect['players']=[player]
    return ('fixed-defending-player-discard-v1',(effect,),None,
        (*template.mechanics,FIXED_CONTEXT_PLAYER_DISCARD_MECHANIC)),False


__all__ = [
    "AffectedPlayerDiscardSubject",
    "FIXED_AFFECTED_PLAYER_DISCARD_CAPABILITY",
    "FIXED_AFFECTED_PLAYER_DISCARD_MECHANIC",
    "FixedAffectedPlayerDiscardTemplate",
    "fixed_affected_player_discard_effect_template",
    "fixed_affected_player_discard_predicate_is_closed",
    "fixed_controller_discard_effect_template",
]
