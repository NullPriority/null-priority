from __future__ import annotations

"""Cross-keyword meta-rule helpers for CR 702.1a, 702.1b, and 702.1c.

- CR 702.1a: Referring to a "[keyword ability] cost" refers only to the
  variable cost component for that keyword, excluding fixed activation costs.
- CR 702.1b: Variables defined inside a granted keyword ability are
  continuously reevaluated from current object characteristics / game state.
- CR 702.1c: "The same is true for ..." propagation preserves every exact
  keyword variant and variable parameter rather than collapsing to base names.
"""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any


class KeywordMetaError(ValueError):
    """Malformed keyword cost reference, variable grant, or propagation clause."""


# CR 702.1a: Fixed non-variable activation cost components attached to specific
# keyword abilities. A "[keyword] cost" reference must exclude all of these.
KEYWORD_FIXED_ACTIVATION_COSTS: dict[str, tuple[str, ...]] = {
    "cycling": ("discard this card",),
    "typecycling": ("discard this card",),
    "transmute": ("discard this card",),
    "reinforce": ("discard this card",),
    "bloodrush": ("discard this card",),
    "channel": ("discard this card",),
    "transfigure": ("sacrifice this permanent",),
    "scavenge": ("exile this card from your graveyard",),
    "embalm": ("exile this card from your graveyard",),
    "eternalize": ("exile this card from your graveyard",),
    "encore": ("exile this card from your graveyard",),
    "outlast": ("{t}",),
    "ninjutsu": (
        "reveal this card from your hand",
        "return an unblocked attacking creature you control to its owner's hand",
        "return an unblocked attacker you control to hand",
    ),
    "commander ninjutsu": (
        "reveal this card from your hand",
        "return an unblocked attacking creature you control to its owner's hand",
        "return an unblocked attacker you control to hand",
    ),
}

_KEYWORD_COST_LINE = re.compile(
    r"^(?P<keyword>[A-Za-z][A-Za-z' -]*?)"
    r"(?:\s+\d+)?"
    r"(?:\s*[\u2013\u2014-]\s*|\s+)"
    r"(?P<cost>(?:\{[^}]+\})+.*|Pay\s+.+)$",
    re.IGNORECASE,
)

_REINFORCE_LINE = re.compile(
    r"^Reinforce\s+(?P<n>\d+|X)\s*[\u2013\u2014-]\s*(?P<cost>.+)$",
    re.IGNORECASE,
)

_SAME_IS_TRUE_FOR_LINE = re.compile(
    r"^The same is true for\s+(?P<items>[^.]+?)\.?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class KeywordCostSpec:
    """CR 702.1a variable-only keyword cost separated from fixed costs."""

    keyword: str
    variable_cost: str
    fixed_costs: tuple[str, ...]
    source_text: str

    def __post_init__(self) -> None:
        if type(self.keyword) is not str or not self.keyword.strip():
            raise KeywordMetaError("Keyword name must be a non-empty string")
        if type(self.variable_cost) is not str or not self.variable_cost.strip():
            raise KeywordMetaError("Variable keyword cost must be a non-empty string")
        if not isinstance(self.fixed_costs, tuple) or any(
            type(cost) is not str or not cost.strip() for cost in self.fixed_costs
        ):
            raise KeywordMetaError("Fixed costs must be a tuple of non-empty strings")
        lowered_var = self.variable_cost.replace("\u2019", "'").casefold()
        for fixed in self.fixed_costs:
            if fixed.replace("\u2019", "'").casefold() in lowered_var:
                raise KeywordMetaError(
                    f"Variable {self.keyword!r} cost must exclude fixed cost {fixed!r}"
                )


def _normalize_label(text: str) -> str:
    return " ".join(text.strip().split()).casefold()


def extract_keyword_variable_cost(
    keyword: str,
    *,
    variable_cost: str,
    fixed_costs: Sequence[str] | None = None,
    source_text: str = "",
) -> KeywordCostSpec:
    """Build a strict CR 702.1a variable-only cost reference for a keyword."""
    if type(keyword) is not str or not keyword.strip():
        raise KeywordMetaError("Keyword name must be a non-empty string")
    norm_key = _normalize_label(keyword)
    if fixed_costs is None:
        if norm_key.endswith("cycling") and norm_key != "cycling":
            resolved_fixed = KEYWORD_FIXED_ACTIVATION_COSTS["typecycling"]
        else:
            resolved_fixed = KEYWORD_FIXED_ACTIVATION_COSTS.get(norm_key, ())
    else:
        resolved_fixed = tuple(
            cost.strip() for cost in fixed_costs if type(cost) is str and cost.strip()
        )
        if len(resolved_fixed) != len(fixed_costs):
            raise KeywordMetaError("Fixed costs must contain only non-empty strings")
    if type(variable_cost) is not str or not variable_cost.strip():
        raise KeywordMetaError("Variable keyword cost must be a non-empty string")
    cleaned_cost = variable_cost.strip().rstrip(".")
    return KeywordCostSpec(
        keyword=norm_key,
        variable_cost=cleaned_cost,
        fixed_costs=resolved_fixed,
        source_text=source_text or f"{keyword.strip()} {cleaned_cost}",
    )


def parse_keyword_variable_cost(keyword_line: str) -> KeywordCostSpec:
    """Parse a printed keyword cost line, failing closed on embedded fixed costs."""
    if type(keyword_line) is not str or not keyword_line.strip():
        raise KeywordMetaError("Keyword line must be a non-empty string")
    text = " ".join(keyword_line.strip().split()).rstrip(".")
    reinforce_match = _REINFORCE_LINE.fullmatch(text)
    if reinforce_match is not None:
        return extract_keyword_variable_cost(
            "reinforce",
            variable_cost=reinforce_match.group("cost"),
            source_text=text,
        )
    match = _KEYWORD_COST_LINE.fullmatch(text)
    if match is None:
        raise KeywordMetaError(f"Unsupported keyword cost line: {keyword_line!r}")
    keyword = _normalize_label(match.group("keyword"))
    cost = match.group("cost").strip()
    if keyword.endswith("cycling") and keyword != "cycling":
        fixed = KEYWORD_FIXED_ACTIVATION_COSTS["typecycling"]
    else:
        fixed = KEYWORD_FIXED_ACTIVATION_COSTS.get(keyword, ())
    return extract_keyword_variable_cost(
        keyword,
        variable_cost=cost,
        fixed_costs=fixed,
        source_text=text,
    )


def cycling_variable_cost_from_activation(activation: Any) -> KeywordCostSpec:
    """Bridge an existing CyclingActivation to its CR 702.1a variable-only cost."""
    kw_cost = getattr(activation, "keyword_cost", None)
    text = getattr(kw_cost, "text", None)
    spec = getattr(activation, "spec", None)
    label = getattr(spec, "label", None)
    keyword = f"{label}cycling" if isinstance(label, str) and label else "cycling"
    if type(text) is not str or not text.strip():
        raise KeywordMetaError("Activation does not expose a cycling keyword_cost.text")
    return extract_keyword_variable_cost(
        keyword,
        variable_cost=text,
        fixed_costs=KEYWORD_FIXED_ACTIVATION_COSTS["cycling"],
        source_text=f"{keyword} {text}",
    )


@dataclass(frozen=True, slots=True)
class GrantedKeywordVariableSpec:
    """CR 702.1b live-evaluated variable binding for a granted keyword ability."""

    keyword: str
    grant_id: str
    evaluator: Callable[[Any], Any]
    formatter: Callable[[Any], str] | None = None
    require_nonnegative_int: bool = False

    def __post_init__(self) -> None:
        if type(self.keyword) is not str or not self.keyword.strip():
            raise KeywordMetaError("Granted keyword name must be a non-empty string")
        if type(self.grant_id) is not str or not self.grant_id.strip():
            raise KeywordMetaError("Grant identifier must be a non-empty string")
        if not callable(self.evaluator):
            raise KeywordMetaError("Granted keyword evaluator must be callable")
        if self.formatter is not None and not callable(self.formatter):
            raise KeywordMetaError("Granted keyword formatter must be callable")


def evaluate_granted_keyword_variable(
    spec: GrantedKeywordVariableSpec,
    state: Any,
) -> Any:
    """Reevaluate a granted keyword's variable against current state (no caching)."""
    if not isinstance(spec, GrantedKeywordVariableSpec):
        raise KeywordMetaError("Expected a GrantedKeywordVariableSpec")
    value = spec.evaluator(state)
    if value is None:
        raise KeywordMetaError(
            f"Granted keyword variable for {spec.keyword!r} evaluated to None"
        )
    if spec.require_nonnegative_int and (type(value) is not int or value < 0):
        raise KeywordMetaError(
            f"Granted keyword variable for {spec.keyword!r} must be a nonnegative int"
        )
    return value


def reevaluate_granted_keyword_instance(
    spec: GrantedKeywordVariableSpec,
    state: Any,
) -> str:
    """Render the current effective text of a granted keyword ability (CR 702.1b)."""
    value = evaluate_granted_keyword_variable(spec, state)
    rendered = spec.formatter(value) if spec.formatter is not None else str(value)
    if type(rendered) is not str or not rendered.strip():
        raise KeywordMetaError("Rendered granted keyword parameter must be non-empty")
    return f"{spec.keyword.strip()} {rendered.strip()}"


# CR 702.1c: Families whose parameterized/variant instances must each be kept
# distinct when propagated by "the same is true for ...".
VARIANT_KEYWORD_FAMILIES: frozenset[str] = frozenset({
    "absorb",
    "affinity",
    "annihilator",
    "aura swap",
    "bushido",
    "cumulative upkeep",
    "cycling",
    "echo",
    "enchant",
    "equip",
    "fading",
    "hexproof",
    "kicker",
    "landwalk",
    "modular",
    "poisonous",
    "protection",
    "rampage",
    "reinforce",
    "renown",
    "soulshift",
    "suspend",
    "toxic",
    "transfigure",
    "tribute",
    "typecycling",
    "vanishing",
    "ward",
})


def parse_same_is_true_for_list(clause: str) -> tuple[str, ...]:
    """Parse a 'The same is true for ...' keyword list without losing entries."""
    if type(clause) is not str or not clause.strip():
        raise KeywordMetaError("Propagation clause must be a non-empty string")
    match = _SAME_IS_TRUE_FOR_LINE.fullmatch(" ".join(clause.strip().split()))
    if match is None:
        raise KeywordMetaError(f"Expected 'The same is true for ...' clause: {clause!r}")
    raw = match.group("items").strip()
    if "," in raw:
        head, sep, tail = raw.rpartition(", and ")
        if not sep:
            raise KeywordMetaError(f"Malformed Oxford-comma list in {clause!r}")
        parts = [item.strip() for item in head.split(",")] + [tail.strip()]
    elif " and " in raw:
        parts = [item.strip() for item in raw.split(" and ")]
    else:
        parts = [raw]
    normalized: list[str] = []
    seen: set[str] = set()
    for part in parts:
        key = _normalize_label(part)
        if not key or key in seen:
            raise KeywordMetaError(f"Empty or duplicate keyword entry {part!r} in {clause!r}")
        seen.add(key)
        normalized.append(key)
    return tuple(normalized)


def _matches_keyword_entry(label_cf: str, target_cf: str) -> bool:
    if label_cf == target_cf:
        return True
    if target_cf == "landwalk":
        return label_cf.endswith("walk") and label_cf != "walk"
    if target_cf == "typecycling":
        return label_cf.endswith("cycling") and label_cf != "cycling"
    if target_cf in VARIANT_KEYWORD_FAMILIES:
        return (
            label_cf.startswith(f"{target_cf} ")
            or label_cf.startswith(f"{target_cf}\u2013")
            or label_cf.startswith(f"{target_cf}\u2014")
            or label_cf.startswith(f"{target_cf}:")
        )
    return False


def propagate_same_is_true_for_keywords(
    base_keyword: str,
    also_keywords: Sequence[str],
    donor_keyword_sets: Iterable[Iterable[str]],
) -> tuple[str, ...]:
    """Propagate exact keyword labels, variants, and variables (CR 702.1c).

    Never synthesizes a bare family keyword (e.g. 'hexproof' or 'protection')
    when donors only have qualified/variable instances (e.g. 'hexproof from
    black' or 'protection from red').
    """
    if type(base_keyword) is not str or not base_keyword.strip():
        raise KeywordMetaError("Base keyword must be a non-empty string")
    targets: list[str] = [_normalize_label(base_keyword)]
    seen_targets = {targets[0]}
    for item in also_keywords:
        if type(item) is not str or not item.strip():
            raise KeywordMetaError("Each propagated keyword entry must be non-empty")
        key = _normalize_label(item)
        if key not in seen_targets:
            seen_targets.add(key)
            targets.append(key)

    collected: dict[str, str] = {}
    for donor in donor_keyword_sets:
        for raw_label in donor:
            if type(raw_label) is not str or not raw_label.strip():
                raise KeywordMetaError("Donor keyword label must be a non-empty string")
            cleaned = " ".join(raw_label.strip().split())
            label_cf = cleaned.casefold()
            if any(_matches_keyword_entry(label_cf, target) for target in targets):
                collected.setdefault(label_cf, cleaned)
    return tuple(collected[key] for key in sorted(collected))


def propagate_same_is_true_for_clause(
    base_keyword: str,
    clause: str,
    donor_keyword_sets: Iterable[Iterable[str]],
) -> tuple[str, ...]:
    """Parse a 'The same is true for ...' clause and propagate matching labels."""
    return propagate_same_is_true_for_keywords(
        base_keyword,
        parse_same_is_true_for_list(clause),
        donor_keyword_sets,
    )


__all__ = [
    "evaluate_granted_keyword_variable",
    "extract_keyword_variable_cost",
    "GrantedKeywordVariableSpec",
    "KEYWORD_FIXED_ACTIVATION_COSTS",
    "KeywordCostSpec",
    "KeywordMetaError",
    "parse_keyword_variable_cost",
    "parse_same_is_true_for_list",
    "propagate_same_is_true_for_clause",
    "propagate_same_is_true_for_keywords",
    "reevaluate_granted_keyword_instance",
    "VARIANT_KEYWORD_FAMILIES",
    "cycling_variable_cost_from_activation",
]
