"""Neutral compiler templates for variable-mana Kicker costs and linked results.

Matches strictly closed printed wordings (no card-name or Oracle-ID dispatch):
- ``Kicker {X}[fixed ordinary mana]`` (with optional sibling colored-unique X restriction)
- ``Spend only colored mana on X. No more than one mana of each color may be spent this way.``
- ``When <self> enters[ the battlefield], if (?:it|he|she) was kicked, put X <counter> counters on (?:it|<self>).``
- ``When <self> enters[ the battlefield], if (?:it|he|she) was kicked, create X <p>/<t> <colors> <subtypes> creature tokens.``
- ``If this (?:creature|permanent) was kicked, it enters with X <counter> counters on it.``

Reads ``printed_text`` strictly via ``printed_material_text(record)`` (never
``oracle_text``). Reuses strictly existing trusted capabilities.
"""

from __future__ import annotations

from typing import Any

from ..rules.capabilities import CapabilityRegistry
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from ..rules.variable_kicker_effects import (
    ACTIVE_ZONE,
    COST_ACTIVE_ZONE,
    COST_DEPENDENCIES,
    COST_EVENT,
    COST_TEMPLATE_ID,
    ENTRY_COUNTER_DEPENDENCIES,
    ENTRY_EVENT,
    ETB_COUNTER_DEPENDENCIES,
    ETB_TOKEN_DEPENDENCIES,
    MECHANIC_ENTRY_COUNTERS,
    MECHANIC_ETB_COUNTERS,
    MECHANIC_ETB_TOKENS,
    OP_ENTRY_COUNTERS,
    OP_ETB_COUNTERS,
    OP_ETB_TOKENS,
    REPLACEMENT_EVENT,
    RESTRICTION_TEMPLATE_ID,
    TEMPLATE_ENTRY_COUNTERS,
    TEMPLATE_ETB_COUNTERS,
    TEMPLATE_ETB_TOKENS,
    VariableKickerCounterSpec,
    VariableKickerTokenSpec,
    VariableManaKickerSpec,
    compile_variable_mana_kicker,
    is_colored_unique_x_restriction_line,
    variable_kicker_cost_handler_descriptor,
    variable_kicker_entry_condition,
    variable_kicker_entry_counters_effect,
    variable_kicker_etb_counters_effect,
    variable_kicker_etb_tokens_effect,
)
from . import regex_working_set as re
from .dependency_gate import dependency_gate, explicit_capabilities_gate
from .effect_template_result import CompiledEffectTemplate
from .ir_model import OracleNode, OracleResidual, SourceSpan


_COLOR_WORDS: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}

_ETB_TRIGGER_RE = re.compile(
    r"^When (?P<source>.+?) enters(?: the battlefield)?, (?P<body>.+)$",
    re.IGNORECASE,
)
_KICKED_COUNTERS_BODY_RE = re.compile(
    r"^if (?:it|he|she) was kicked, put X (?P<counter>\+1/\+1|-1/-1|[a-z][a-z0-9 -]{0,31}?) "
    r"counters on (?P<recipient>.+?)\.$",
    re.IGNORECASE,
)
_KICKED_TOKENS_BODY_RE = re.compile(
    r"^if (?:it|he|she) was kicked, create X (?P<power>0|[1-9][0-9]*)/(?P<toughness>0|[1-9][0-9]*) "
    r"(?P<colors>(?:white|blue|black|red|green)(?:(?:,\s*|\s+and\s+)(?:white|blue|black|red|green))*) "
    r"(?P<subtypes>[A-Z][A-Za-z'-]*(?: [A-Z][A-Za-z'-]*)*) creature tokens\.$",
    re.IGNORECASE,
)
_ENTRY_COUNTERS_RE = re.compile(
    r"^If this (?:creature|permanent) was kicked, it enters with X "
    r"(?P<counter>\+1/\+1|-1/-1|[a-z][a-z0-9 -]{0,31}?) counters on it\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def printed_material_text(record: Any) -> str:
    """Return printed text strictly when present, else empty string."""
    value = getattr(record, "printed_text", None)
    if isinstance(value, str) and value.strip():
        return value
    return ""


def _matches_self(reference: str, *, card_name: str | None) -> bool:
    normalized = reference.strip()
    if normalized.casefold() in {"it", "him", "her"}:
        return True
    if source_self_permanent_type(normalized) is not None:
        return True
    if card_name and card_name.strip():
        return SourceReferenceSpec(card_name).matches(normalized)
    return False


def _matches_trigger_source(reference: str, *, card_name: str | None) -> bool:
    normalized = reference.strip()
    if source_self_permanent_type(normalized) is not None:
        return True
    if card_name and card_name.strip():
        return SourceReferenceSpec(card_name).matches(normalized)
    return False


def _parse_color_words(raw_colors: str) -> tuple[str, ...] | None:
    parts = [
        piece.strip().casefold()
        for piece in re.split(r",|\band\b", raw_colors, flags=re.IGNORECASE)
        if piece.strip()
    ]
    if not parts:
        return None
    mapped: list[str] = []
    for word in parts:
        symbol = _COLOR_WORDS.get(word)
        if symbol is None or symbol in mapped:
            return None
        mapped.append(symbol)
    return tuple(mapped)


def _parse_counter_name(raw_counter: str) -> str | None:
    normalized = " ".join(raw_counter.strip().split())
    if normalized in {"+1/+1", "-1/-1"}:
        return normalized
    lowered = normalized.casefold()
    if lowered in {"p/t", "power", "toughness"}:
        return None
    try:
        return VariableKickerCounterSpec(counter_name=lowered).counter_name
    except ValueError:
        return None


def parse_variable_kicker_cost_lines(
    *,
    lines: tuple[str, ...] | list[str],
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> VariableManaKickerSpec | None:
    """Compile one printed variable-mana Kicker line using sibling lines for X rules."""
    colored_unique = any(is_colored_unique_x_restriction_line(sibling) for sibling in lines)
    return compile_variable_mana_kicker(
        material_line=material_line,
        oracle_line=oracle_line,
        line_index=line_index,
        colored_unique_x_only=colored_unique,
    )


def parse_variable_kicker_etb_counters(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
) -> VariableKickerCounterSpec | None:
    """Parse one closed kicked-ETB X-counters trigger sentence."""
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _ETB_TRIGGER_RE.fullmatch(_normalize(text))
    if match is None or not _matches_trigger_source(match.group("source"), card_name=card_name):
        return None
    body_match = _KICKED_COUNTERS_BODY_RE.fullmatch(match.group("body").strip())
    if body_match is None:
        return None
    if not _matches_self(body_match.group("recipient"), card_name=card_name):
        return None
    counter_name = _parse_counter_name(body_match.group("counter"))
    if counter_name is None:
        return None
    return VariableKickerCounterSpec(counter_name=counter_name)


def parse_variable_kicker_etb_tokens(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
) -> VariableKickerTokenSpec | None:
    """Parse one closed kicked-ETB X-creature-tokens trigger sentence."""
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _ETB_TRIGGER_RE.fullmatch(_normalize(text))
    if match is None or not _matches_trigger_source(match.group("source"), card_name=card_name):
        return None
    body_match = _KICKED_TOKENS_BODY_RE.fullmatch(match.group("body").strip())
    if body_match is None:
        return None
    colors = _parse_color_words(body_match.group("colors"))
    if colors is None:
        return None
    subtypes = tuple(part.title() for part in body_match.group("subtypes").split())
    try:
        return VariableKickerTokenSpec(
            power=int(body_match.group("power")),
            toughness=int(body_match.group("toughness")),
            colors=colors,
            subtypes=subtypes,
        )
    except ValueError:
        return None


def parse_variable_kicker_entry_counters(
    text: str,
    *,
    source_is_permanent: bool | None = True,
) -> VariableKickerCounterSpec | None:
    """Parse one closed kicked self-entry X-counters replacement sentence."""
    if source_is_permanent is not True or type(text) is not str:
        return None
    match = _ENTRY_COUNTERS_RE.fullmatch(_normalize(text))
    if match is None:
        return None
    counter_name = _parse_counter_name(match.group("counter"))
    if counter_name is None:
        return None
    return VariableKickerCounterSpec(counter_name=counter_name)


def variable_kicker_effect_template(
    text: str,
    *,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
) -> CompiledEffectTemplate | None:
    """Compile any of the three closed variable-kicker result clauses."""
    etb_counters = parse_variable_kicker_etb_counters(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if etb_counters is not None:
        return (
            TEMPLATE_ETB_COUNTERS,
            (variable_kicker_etb_counters_effect(etb_counters.counter_name),),
            None,
            (
                "cr-107-3-x-values",
                "cr-122-counters",
                "cr-603-handling-triggered-abilities",
                "cr-702-33a-kicker",
                MECHANIC_ETB_COUNTERS,
            ),
        )
    etb_tokens = parse_variable_kicker_etb_tokens(
        text,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if etb_tokens is not None:
        return (
            TEMPLATE_ETB_TOKENS,
            (variable_kicker_etb_tokens_effect(etb_tokens),),
            None,
            (
                "cr-107-3-x-values",
                "cr-111-tokens",
                "cr-603-handling-triggered-abilities",
                "cr-702-33a-kicker",
                MECHANIC_ETB_TOKENS,
            ),
        )
    entry_counters = parse_variable_kicker_entry_counters(
        text,
        source_is_permanent=source_is_permanent,
    )
    if entry_counters is not None:
        return (
            TEMPLATE_ENTRY_COUNTERS,
            (variable_kicker_entry_counters_effect(entry_counters.counter_name),),
            None,
            (
                "cr-107-3-x-values",
                "cr-122-counters",
                "cr-614-replacement-effects",
                "cr-702-33d-kicker-entry",
                MECHANIC_ENTRY_COUNTERS,
            ),
        )
    return None


def variable_kicker_keyword_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    record: Any = None,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    """Lower one printed ``Kicker {X}...`` keyword line to an exact OracleNode."""
    printed = printed_material_text(record) if record is not None else ""
    if not printed and record is not None:
        raw_oracle = getattr(record, "oracle_text", None)
        if isinstance(raw_oracle, str):
            printed = raw_oracle
    sibling_lines = tuple(ln.strip() for ln in printed.splitlines() if ln.strip())
    spec = parse_variable_kicker_cost_lines(
        lines=sibling_lines,
        material_line=material_line,
        oracle_line=line,
        line_index=span.line - 1,
    )
    if spec is None:
        return None
    gate = explicit_capabilities_gate(
        COST_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="Variable-mana Kicker lacks trusted capability closure",
    )
    return OracleNode(
        node_id=node_id,
        kind="keyword_ability",
        text=line,
        span=span,
        active_zone=COST_ACTIVE_ZONE,
        event=COST_EVENT,
        lowerable=True,
        exact=not residual_ids,
        template_id=COST_TEMPLATE_ID,
        handlers=(variable_kicker_cost_handler_descriptor(spec),),
        runtime_coverage=("optional_additional_variable_mana_cost", "kicked_cast_fact"),
        mechanics=("kicker", "cr-107-3a-variable-x", "cr-702-33a-kicker"),
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def colored_unique_x_restriction_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    **_unused: Any,
) -> OracleNode | None:
    """Lower the colored-only, unique-per-color X spending restriction line."""
    if not is_colored_unique_x_restriction_line(material_line):
        return None
    gate = explicit_capabilities_gate(
        COST_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason="Colored unique X restriction lacks trusted capability closure",
    )
    return OracleNode(
        node_id=node_id,
        kind="static_ability",
        text=line,
        span=span,
        active_zone=COST_ACTIVE_ZONE,
        event=COST_EVENT,
        lowerable=True,
        exact=not residual_ids,
        template_id=RESTRICTION_TEMPLATE_ID,
        runtime_coverage=("colored_unique_x_spend_restriction",),
        mechanics=("kicker", "cr-107-3a-variable-x", "cr-702-33a-kicker"),
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


def variable_kicker_effect_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    card_name: str | None = None,
    source_is_permanent: bool | None = True,
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
    trusted_mechanics: frozenset[str] = frozenset(),
    **_unused: Any,
) -> OracleNode | None:
    """Lower one closed variable-kicker trigger or entry-replacement sentence."""
    compiled = variable_kicker_effect_template(
        material_line,
        card_name=card_name,
        source_is_permanent=source_is_permanent,
    )
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    op = effects[0]["op"]
    if op == OP_ETB_COUNTERS:
        explicit = ETB_COUNTER_DEPENDENCIES
        kind = "triggered_ability"
        active_zone = ACTIVE_ZONE
        event = ENTRY_EVENT
        event_condition: dict[str, Any] | None = variable_kicker_entry_condition()
        reason = "Variable-kicker ETB counter trigger lacks trusted capability closure"
    elif op == OP_ETB_TOKENS:
        explicit = ETB_TOKEN_DEPENDENCIES
        kind = "triggered_ability"
        active_zone = ACTIVE_ZONE
        event = ENTRY_EVENT
        event_condition = variable_kicker_entry_condition()
        reason = "Variable-kicker ETB token trigger lacks trusted capability closure"
    else:
        assert op == OP_ENTRY_COUNTERS
        explicit = ENTRY_COUNTER_DEPENDENCIES
        kind = "replacement_effect"
        active_zone = COST_ACTIVE_ZONE
        event = REPLACEMENT_EVENT
        event_condition = None
        reason = "Variable-kicker entry counter replacement lacks trusted capability closure"

    gate = explicit_capabilities_gate(
        explicit,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = gate.blocked_residuals(
        residuals,
        text=line,
        span=span,
        reason=reason,
    )
    return OracleNode(
        node_id=node_id,
        kind=kind,
        text=line,
        span=span,
        active_zone=active_zone,
        event=event,
        event_condition=event_condition,
        lowerable=True,
        exact=not residual_ids,
        template_id=template_id,
        effects=effects,
        target_schema=target_schema,
        mechanics=mechanics,
        residual_ids=residual_ids,
        **gate.node_capabilities(closure_is_not_none=True),
    )


__all__ = [
    "colored_unique_x_restriction_node",
    "parse_variable_kicker_cost_lines",
    "parse_variable_kicker_entry_counters",
    "parse_variable_kicker_etb_counters",
    "parse_variable_kicker_etb_tokens",
    "printed_material_text",
    "variable_kicker_effect_node",
    "variable_kicker_effect_template",
    "variable_kicker_keyword_node",
]
