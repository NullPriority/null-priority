from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..echo import (
    DISCARD_ECHO_CAPABILITY,
    DISCARD_ECHO_TEMPLATE,
    ECHO_MECHANIC_ID,
    EchoError,
    compile_discard_echo,
    compile_fixed_mana_echo,
    echo_upkeep_condition,
)
from ..fixed_mana_abilities import MANA_COST_KEYS
from ..rules.capabilities import CapabilityRegistry
from ..rules.keyword_meta import (
    GrantedKeywordVariableSpec,
    KeywordCostSpec,
    KeywordMetaError,
    evaluate_granted_keyword_variable,
    extract_keyword_variable_cost,
    reevaluate_granted_keyword_instance,
)
from ..util import mana_cost_to_vector
from .dependency_gate import explicit_capability_gate
from .ir_model import append_residual, OracleNode, OracleResidual, SourceSpan


VARIABLE_ECHO_CAPABILITY = "trigger.keyword.echo.variable_cost"
VARIABLE_ECHO_TEMPLATE = "variable-echo-v1"
VARIABLE_ECHO_VERSION = 1

_ORDINARY_OR_X_COST = r"(?:\{(?:0|[1-9]\d*|[WUBRGC]|X)\})+"
_VARIABLE_MANA_ECHO = re.compile(
    rf"^Echo\s+(?P<cost>{_ORDINARY_OR_X_COST})\s*,\s*where\s+X\s+is\s+(?P<binding>.+?)\.?$",
    re.IGNORECASE,
)
_VARIABLE_LIFE_WHERE_ECHO = re.compile(
    r"^Echo\s*[—–-]\s*Pay\s+X\s+life\s*,\s*where\s+X\s+is\s+(?P<binding>.+?)\.?$",
    re.IGNORECASE,
)
_VARIABLE_LIFE_EQUAL_ECHO = re.compile(
    r"^Echo\s*[—–-]\s*Pay\s+an\s+amount\s+of\s+life\s+equal\s+to\s+(?P<binding>.+?)\.?$",
    re.IGNORECASE,
)
_BINDING_FORBIDDEN = re.compile(r"[\r\n\x00-\x1f]")
_DISALLOWED_BINDING_CLAUSE = re.compile(r"\b(?:or|and/or)\b", re.IGNORECASE)
_ECHO_X_TOKEN = re.compile(r"\{X\}", re.IGNORECASE)


def _normalize_binding(raw: str) -> str:
    if type(raw) is not str:
        raise EchoError("Variable Echo binding must be a string")
    if _BINDING_FORBIDDEN.search(raw):
        raise EchoError("Variable Echo binding contains control characters")
    cleaned = " ".join(raw.strip().rstrip(".").split())
    if not cleaned:
        raise EchoError("Variable Echo binding must not be empty")
    if _DISALLOWED_BINDING_CLAUSE.search(cleaned):
        raise EchoError("Variable Echo binding must define a single quantity")
    return cleaned


@dataclass(frozen=True, slots=True)
class VariableEchoCostSpec:
    """Closed descriptor for a bounded variable Echo cost (CR 702.1b / 702.30a)."""

    cost_kind: str
    cost_template: str
    variable_binding: str
    source_text: str
    x_multiplier: int = 1
    schema_version: int = VARIABLE_ECHO_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != VARIABLE_ECHO_VERSION:
            raise EchoError("Unsupported variable Echo schema version")
        if self.cost_kind not in ("mana", "life"):
            raise EchoError(f"Unsupported variable Echo cost kind: {self.cost_kind!r}")
        if type(self.source_text) is not str or not self.source_text.strip():
            raise EchoError("Variable Echo source text must be non-empty")
        normalized_binding = _normalize_binding(self.variable_binding)
        object.__setattr__(self, "variable_binding", normalized_binding)
        if type(self.x_multiplier) is not int or self.x_multiplier <= 0:
            raise EchoError("Variable Echo X multiplier must be a positive integer")
        if self.cost_kind == "mana":
            if (
                type(self.cost_template) is not str
                or re.fullmatch(_ORDINARY_OR_X_COST, self.cost_template, re.IGNORECASE) is None
            ):
                raise EchoError("Variable mana Echo must use ordinary mana symbols and {X}")
            normalized_cost = self.cost_template.upper()
            x_count = len(_ECHO_X_TOKEN.findall(normalized_cost))
            if x_count == 0:
                raise EchoError("Variable mana Echo cost must include at least one {X}")
            if self.x_multiplier != x_count:
                raise EchoError("Variable Echo X multiplier does not match {X} occurrences")
            object.__setattr__(self, "cost_template", normalized_cost)
            try:
                extract_keyword_variable_cost(
                    ECHO_MECHANIC_ID,
                    variable_cost=normalized_cost,
                    source_text=self.source_text,
                )
            except KeywordMetaError as exc:
                raise EchoError(str(exc)) from exc
        else:
            if self.cost_template != "Pay X life" or self.x_multiplier != 1:
                raise EchoError("Variable life Echo must use template 'Pay X life' with multiplier 1")
            try:
                extract_keyword_variable_cost(
                    ECHO_MECHANIC_ID,
                    variable_cost="Pay X life",
                    source_text=self.source_text,
                )
            except KeywordMetaError as exc:
                raise EchoError(str(exc)) from exc

    def keyword_cost_spec(self) -> KeywordCostSpec:
        """Return the CR 702.1a variable-only KeywordCostSpec for this Echo cost."""
        return extract_keyword_variable_cost(
            ECHO_MECHANIC_ID,
            variable_cost=self.cost_template,
            source_text=self.source_text,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "cost_kind": self.cost_kind,
            "cost_template": self.cost_template,
            "variable_binding": self.variable_binding,
            "x_multiplier": self.x_multiplier,
            "source_text": self.source_text,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "VariableEchoCostSpec":
        expected = {
            "schema_version",
            "cost_kind",
            "cost_template",
            "variable_binding",
            "x_multiplier",
            "source_text",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise EchoError("Variable Echo descriptors have a closed schema")
        return cls(
            cost_kind=value["cost_kind"],
            cost_template=value["cost_template"],
            variable_binding=value["variable_binding"],
            source_text=value["source_text"],
            x_multiplier=value["x_multiplier"],
            schema_version=value["schema_version"],
        )

    def effect_descriptor(
        self,
        *,
        player: str = "$controller",
        source: str = "$source",
    ) -> dict[str, Any]:
        return {
            "op": "echo_upkeep",
            "schema_version": self.schema_version,
            "player": player,
            "source": source,
            "variable_cost": True,
            "cost_kind": self.cost_kind,
            "cost_template": self.cost_template,
            "variable_binding": self.variable_binding,
            "x_multiplier": self.x_multiplier,
        }


def parse_variable_echo_cost(material_line: str) -> VariableEchoCostSpec | None:
    """Parse a bounded variable Echo cost line, returning None for non-matching or unbounded forms."""
    if type(material_line) is not str:
        return None
    stripped = material_line.strip()
    if not stripped or _BINDING_FORBIDDEN.search(stripped):
        return None

    mana_match = _VARIABLE_MANA_ECHO.fullmatch(stripped)
    if mana_match is not None:
        cost_text = mana_match.group("cost").upper()
        x_count = len(_ECHO_X_TOKEN.findall(cost_text))
        if x_count == 0:
            return None
        try:
            return VariableEchoCostSpec(
                cost_kind="mana",
                cost_template=cost_text,
                variable_binding=mana_match.group("binding"),
                source_text=stripped,
                x_multiplier=x_count,
            )
        except EchoError:
            return None

    life_match = _VARIABLE_LIFE_WHERE_ECHO.fullmatch(stripped) or _VARIABLE_LIFE_EQUAL_ECHO.fullmatch(stripped)
    if life_match is not None:
        try:
            return VariableEchoCostSpec(
                cost_kind="life",
                cost_template="Pay X life",
                variable_binding=life_match.group("binding"),
                source_text=stripped,
                x_multiplier=1,
            )
        except EchoError:
            return None

    return None


def variable_echo_keyword_spec(
    spec: VariableEchoCostSpec,
    *,
    grant_id: str,
    evaluator: Callable[[Any], int],
) -> GrantedKeywordVariableSpec:
    """Build a live CR 702.1b GrantedKeywordVariableSpec for a variable Echo cost."""
    if not isinstance(spec, VariableEchoCostSpec):
        raise EchoError("Expected a VariableEchoCostSpec")

    def _format_value(value: int) -> str:
        if spec.cost_kind == "mana":
            return _ECHO_X_TOKEN.sub(f"{{{value}}}", spec.cost_template)
        return f"Pay {value} life"

    return GrantedKeywordVariableSpec(
        keyword="Echo",
        grant_id=grant_id,
        evaluator=evaluator,
        formatter=_format_value,
        require_nonnegative_int=True,
    )


def reevaluate_variable_echo_instance(
    spec: VariableEchoCostSpec,
    state: Any,
    *,
    grant_id: str,
    evaluator: Callable[[Any], int],
) -> str:
    """Render the current effective Echo text against live ``state`` without caching (CR 702.1b)."""
    kw_spec = variable_echo_keyword_spec(spec, grant_id=grant_id, evaluator=evaluator)
    if spec.cost_kind == "life":
        value = evaluate_granted_keyword_variable(kw_spec, state)
        return f"Echo—Pay {value} life"
    return reevaluate_granted_keyword_instance(kw_spec, state)


def resolve_variable_echo_effect(
    spec: VariableEchoCostSpec,
    state: Any,
    *,
    grant_id: str,
    evaluator: Callable[[Any], int],
    player: str = "$controller",
    source: str = "$source",
) -> dict[str, Any]:
    """Evaluate a variable Echo upkeep cost live against ``state`` (no caching)."""
    kw_spec = variable_echo_keyword_spec(spec, grant_id=grant_id, evaluator=evaluator)
    value = evaluate_granted_keyword_variable(kw_spec, state)
    rendered = (
        f"Echo—Pay {value} life"
        if spec.cost_kind == "life"
        else f"Echo {kw_spec.formatter(value)}"
    )
    effect = spec.effect_descriptor(player=player, source=source)
    effect["grant_id"] = grant_id
    effect["resolved_value"] = value
    effect["rendered_keyword"] = rendered
    if spec.cost_kind == "mana":
        base_template = _ECHO_X_TOKEN.sub("", spec.cost_template)
        if base_template:
            mana, complex_symbols = mana_cost_to_vector(base_template)
            if complex_symbols:
                raise EchoError("Variable mana Echo base contains unsupported symbols")
        else:
            mana = dict.fromkeys(MANA_COST_KEYS, 0)
        mana["GENERIC"] += value * spec.x_multiplier
        effect["cost"] = mana
    else:
        effect["life_cost"] = value
    return effect


def fixed_mana_echo_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: SourceSpan,
    mechanics: tuple[str, ...],
    capability_registry: CapabilityRegistry | None,
    capability_profile: str,
    residuals: list[OracleResidual],
) -> OracleNode | None:
    """Lower one of the closed fixed Echo payments or gated variable Echo forms."""

    if mechanics != (ECHO_MECHANIC_ID,):
        return None
    spec = compile_fixed_mana_echo(material_line)
    discard = compile_discard_echo(material_line) if spec is None else None
    variable = (
        parse_variable_echo_cost(material_line)
        if spec is None and discard is None
        else None
    )
    if variable is not None:
        gate = explicit_capability_gate(
            VARIABLE_ECHO_CAPABILITY,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        residual_ids = (
            (
                append_residual(
                    residuals,
                    kind="dependency_contract",
                    text=line,
                    span=span,
                    reason="variable Echo lacks a trusted capability closure",
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        is_closed = not residual_ids
        return OracleNode(
            node_id=node_id,
            kind="triggered_ability",
            text=line,
            span=span,
            active_zone="battlefield",
            event="step.begin",
            event_condition=echo_upkeep_condition(),
            lowerable=is_closed,
            exact=is_closed,
            template_id=VARIABLE_ECHO_TEMPLATE,
            effects=(variable.effect_descriptor(),),
            runtime_coverage=("intervening_condition",),
            mechanics=mechanics,
            residual_ids=residual_ids,
            capability_dependencies=gate.capabilities,
            capability_closure=(
                gate.closure.reachable if gate.closure is not None else ()
            ),
            capability_profile=(
                gate.closure.profile if gate.closure is not None else None
            ),
            capability_fingerprint=(
                gate.closure.fingerprint if gate.closure is not None else None
            ),
        )
    if spec is None and discard is None:
        residual_id = append_residual(
            residuals,
            kind="unsupported_echo_cost",
            text=line,
            span=span,
            reason="Echo cost is outside the closed ordinary mana and one-card discard grammar",
            blockers=(
                "alternative, snow, hybrid, Phyrexian, and variable costs",
                "other nonmana costs, modifiers, and compound keyword wording",
            ),
        )
        return OracleNode(
            node_id=node_id,
            kind="triggered_ability",
            text=line,
            span=span,
            active_zone="battlefield",
            event="step.begin",
            lowerable=False,
            exact=False,
            template_id="fixed-mana-echo-residual-v1",
            mechanics=mechanics,
            residual_ids=(residual_id,),
        )
    gate = explicit_capability_gate(
        DISCARD_ECHO_CAPABILITY if discard is not None else "trigger.keyword.echo.fixed_mana",
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )
    residual_ids = (
        (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=line,
                span=span,
                reason=("discard Echo lacks a trusted capability closure" if discard is not None
                        else "fixed-mana Echo lacks a trusted capability closure"),
                blockers=gate.blockers,
            ),
        )
        if gate.blockers
        else ()
    )
    return OracleNode(
        node_id=node_id,
        kind="triggered_ability",
        text=line,
        span=span,
        active_zone="battlefield",
        event="step.begin",
        event_condition=echo_upkeep_condition(),
        lowerable=True,
        exact=not residual_ids,
        template_id=DISCARD_ECHO_TEMPLATE if discard is not None else "fixed-mana-echo-v1",
        effects=(discard if discard is not None else spec.effect_descriptor(),),
        runtime_coverage=("intervening_condition",),
        mechanics=mechanics,
        residual_ids=residual_ids,
        capability_dependencies=gate.capabilities,
        capability_closure=(
            gate.closure.reachable if gate.closure is not None else ()
        ),
        capability_profile=(
            gate.closure.profile if gate.closure is not None else None
        ),
        capability_fingerprint=(
            gate.closure.fingerprint if gate.closure is not None else None
        ),
    )


__all__ = [
    "VARIABLE_ECHO_CAPABILITY",
    "VARIABLE_ECHO_TEMPLATE",
    "VARIABLE_ECHO_VERSION",
    "VariableEchoCostSpec",
    "fixed_mana_echo_node",
    "parse_variable_echo_cost",
    "reevaluate_variable_echo_instance",
    "resolve_variable_echo_effect",
    "variable_echo_keyword_spec",
]
