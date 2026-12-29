"""Neutral compiler template for opening-hand battlefield entry permanents.

Pairs the existing opening-hand battlefield entry clause with one of three
closed second clauses, reusing strictly existing trusted capabilities:
1. Opponent target announcement on controller and/or controlled permanent -> fixed damage.
2. Static continuous effect making all nonland permanents legendary.
3. Cast trigger copying an instant/sorcery targeting only a single controlled creature.
"""

from __future__ import annotations

from typing import Any

from ..rules.leyline_opening_hand_enter import (
    ACTIVE_ZONE,
    CONTINUOUS_EVENT,
    CORE_MECHANICS_BY_KIND,
    COVERAGE,
    LeylineOpeningHandKind,
    LeylineOpeningHandSpec,
    NONLAND_LEGENDARY_STATIC_TEMPLATE,
    OPENING_HAND_LINE_TEMPLATE,
    PROTECTED_TARGET_DAMAGE_TEMPLATE,
    SINGLE_CREATURE_SPELL_COPY_TEMPLATE,
    SPELL_CAST_EVENT,
    leyline_opening_hand_dependencies,
    nonland_legendary_static_descriptor,
    opening_hand_battlefield_handler_descriptor,
    protected_target_damage_condition,
    protected_target_damage_effect,
    single_controlled_creature_spell_copy_condition,
    single_controlled_creature_spell_copy_effect,
)
from ..rules.source_references import SourceReferenceSpec
from ..rules.target_announcements import PROTECTED_TARGET_ANNOUNCEMENT_EVENT
from . import regex_working_set as re
from .dependency_gate import dependency_gate
from .ir_model import OracleNode, SourceSpan


_NON_PERMANENT_TYPES = frozenset({"instant", "sorcery"})

_PROTECTED_TARGET_DAMAGE_RE = re.compile(
    r"^Whenever you and/or at least one permanent you control becomes the target "
    r"of a spell or ability an opponent controls, "
    r"(?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage to that player\.$",
    re.IGNORECASE,
)

_NONLAND_LEGENDARY_RE = re.compile(
    r"^All nonland permanents are legendary\.$",
    re.IGNORECASE,
)

_SINGLE_CREATURE_COPY_RE = re.compile(
    r"^Whenever you cast an instant or sorcery spell that targets only a single "
    r"creature you control, copy that spell\."
    r"(?: (?P<retarget>You may choose new targets for the copy\.))?$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _source_pattern(source_name: str | None) -> str:
    if not source_name:
        return "this card"
    return rf"(?:this card|{SourceReferenceSpec(source_name).regex_pattern})"


def _matches_enchantment_source(subject: str, *, source_name: str | None) -> bool:
    normalized = _normalize(subject).casefold()
    if normalized in {"this enchantment", "this permanent"}:
        return True
    if not source_name:
        return False
    return SourceReferenceSpec(source_name).matches(subject)


def parse_leyline_opening_hand_line(
    text: str,
    *,
    source_name: str | None = None,
) -> bool:
    """Return True iff the line exactly matches the opening-hand battlefield entry clause."""
    if type(text) is not str:
        return False
    normalized = _normalize(text)
    if not normalized:
        return False
    pattern = (
        rf"^If {_source_pattern(source_name)} is in your opening hand, "
        r"you may begin the game with (?:it|him|her|them) on the battlefield\.$"
    )
    return re.fullmatch(pattern, normalized, re.IGNORECASE) is not None


def _parse_second_clause(
    text: str,
    *,
    source_name: str | None,
) -> LeylineOpeningHandSpec | None:
    normalized = _normalize(text)
    if not normalized:
        return None

    dmg_match = _PROTECTED_TARGET_DAMAGE_RE.fullmatch(normalized)
    if dmg_match is not None:
        if not _matches_enchantment_source(dmg_match["source"], source_name=source_name):
            return None
        amount = int(dmg_match["amount"])
        return LeylineOpeningHandSpec(
            kind=LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE,
            damage_amount=amount,
        )

    if _NONLAND_LEGENDARY_RE.fullmatch(normalized) is not None:
        return LeylineOpeningHandSpec(
            kind=LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC,
        )

    copy_match = _SINGLE_CREATURE_COPY_RE.fullmatch(normalized)
    if copy_match is not None:
        return LeylineOpeningHandSpec(
            kind=LeylineOpeningHandKind.SINGLE_CREATURE_SPELL_COPY,
            spell_types=("instant", "sorcery"),
            retarget=bool(copy_match["retarget"]),
        )

    return None


def parse_leyline_opening_hand_enter_oracle(
    text: str,
    *,
    source_name: str | None = None,
    printed_types: tuple[str, ...] = (),
) -> LeylineOpeningHandSpec | None:
    """Parse exact two-line oracle text into a closed ``LeylineOpeningHandSpec``."""
    if type(text) is not str:
        return None
    if {t.casefold() for t in printed_types}.intersection(_NON_PERMANENT_TYPES):
        return None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    if not parse_leyline_opening_hand_line(lines[0], source_name=source_name):
        return None
    return _parse_second_clause(lines[1], source_name=source_name)


def leyline_opening_hand_enter_template(
    text: str,
    *,
    source_name: str | None = None,
    printed_types: tuple[str, ...] = (),
) -> tuple[str, tuple[dict[str, Any], ...], tuple[dict[str, Any], ...], tuple[str, ...]] | None:
    """Compile a two-line opening-hand entry permanent into template payloads."""
    spec = parse_leyline_opening_hand_enter_oracle(
        text,
        source_name=source_name,
        printed_types=printed_types,
    )
    if spec is None:
        return None
    opening_handler = opening_hand_battlefield_handler_descriptor()
    mechanics = CORE_MECHANICS_BY_KIND[spec.kind.value]
    if spec.kind is LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE:
        assert spec.damage_amount is not None
        return (
            PROTECTED_TARGET_DAMAGE_TEMPLATE,
            (protected_target_damage_effect(spec.damage_amount),),
            (opening_handler,),
            mechanics,
        )
    if spec.kind is LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC:
        return (
            NONLAND_LEGENDARY_STATIC_TEMPLATE,
            (),
            (opening_handler, nonland_legendary_static_descriptor()),
            mechanics,
        )
    if spec.kind is LeylineOpeningHandKind.SINGLE_CREATURE_SPELL_COPY:
        return (
            SINGLE_CREATURE_SPELL_COPY_TEMPLATE,
            (single_controlled_creature_spell_copy_effect(retarget=spec.retarget),),
            (opening_handler,),
            mechanics,
        )
    return None


def leyline_opening_hand_enter_node(
    *,
    node_id: str,
    line: str,
    span: SourceSpan,
    source_name: str | None = None,
    printed_types: tuple[str, ...] = (),
    capability_registry: Any,
    capability_profile: str | None = None,
    residuals: list[str] | None = None,
) -> OracleNode | None:
    """Build a gated ``OracleNode`` for a matching two-line opening-hand entry card."""
    spec = parse_leyline_opening_hand_enter_oracle(
        line,
        source_name=source_name,
        printed_types=printed_types,
    )
    if spec is None:
        return None
    compiled = leyline_opening_hand_enter_template(
        line,
        source_name=source_name,
        printed_types=printed_types,
    )
    if compiled is None:
        return None
    template_id, effects, handlers, mechanics = compiled
    dependencies = leyline_opening_hand_dependencies(spec.kind)
    gate = dependency_gate(
        mechanics=mechanics,
        effects=effects,
        target_schema=None,
        trusted_mechanics=frozenset(mechanics),
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        explicit_capabilities=dependencies,
    )
    if gate.blockers:
        if residuals is not None:
            residuals.append(f"{node_id}:{template_id}:blocked")
        return None

    if spec.kind is LeylineOpeningHandKind.PROTECTED_TARGET_DAMAGE:
        event = PROTECTED_TARGET_ANNOUNCEMENT_EVENT
        condition = protected_target_damage_condition()
        node_kind = "triggered"
    elif spec.kind is LeylineOpeningHandKind.NONLAND_LEGENDARY_STATIC:
        event = CONTINUOUS_EVENT
        condition = {}
        node_kind = "static"
    else:
        event = SPELL_CAST_EVENT
        condition = single_controlled_creature_spell_copy_condition(spec.spell_types)
        node_kind = "triggered"

    return OracleNode(
        node_id=node_id,
        kind=node_kind,
        text=line,
        span=span,
        active_zone=ACTIVE_ZONE,
        event=event,
        lowerable=True,
        exact=True,
        template_id=template_id,
        event_condition=condition,
        effects=effects,
        handlers=handlers,
        mechanics=mechanics,
        runtime_coverage=COVERAGE,
        **gate.node_capabilities(closure_is_not_none=True),
    )
