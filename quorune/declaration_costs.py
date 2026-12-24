from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any
from .combat_constraints import selected_options
from .errors import GameRuleError
from .declaration_fragments import (
    DECLARATION_MANA_KEYS as _MANA_KEYS,
    DeclarationCostScope,
    DeclarationCostTemplate,
    DeclarationKind,
    ENCHANTMENT_COUNT_ATTACK_TAX_ID,
    PHYREXIAN_DEFENDER_TAX_TEMPLATE,
    single_phyrexian_declaration_cost,
)
from .rules.source_references import SourceReferenceSpec
from .util import mana_cost_to_vector


_SELF_COST = re.compile(
    r"this creature can't (?P<kind>attack|block|attack or block) unless "
    r"(?:its controller pays|you pay) "
    r"(?P<cost>(?:\{[^{}]+\})+)\."
)
_SELF_COST_PREFIX = re.compile(
    r"this creature can't (?P<kind>attack|block|attack or block) unless "
    r"(?:its controller pays|you pay)"
)
_ATTACHED_COST = re.compile(
    r"enchanted creature can't (?P<kind>attack|block|attack or block) "
    r"unless its controller pays (?P<cost>(?:\{[^{}]+\})+)\."
)
_ATTACHED_COST_PREFIX = re.compile(
    r"enchanted creature can't (?P<kind>attack|block|attack or block) "
    r"unless its controller pays"
)
_ATTACK_TAX = re.compile(
    r"(?:(?P<untapped>as long as this creature is untapped), )?"
    r"creatures can't attack you"
    r"(?P<planeswalkers> or planeswalkers you control)? unless their "
    r"controller pays (?P<cost>(?:\{[^{}]+\})+) for each "
    r"(?P<object>creature they control that's attacking you|of those creatures)\."
)
_ENCHANTMENT_COUNT_ATTACK_TAX = (
    "creatures can't attack you or planeswalkers you control unless their controller "
    "pays {x} for each of those creatures, where x is the number of enchantments you control."
)
_ATTACK_TAX_PREFIX = re.compile(
    r"(?:as long as this creature is untapped, )?"
    r"creatures can't attack you(?: or planeswalkers you control)? unless "
    r"their controller pays"
)
_PLANESWALKER_ATTACK_TAX = re.compile(
    r"creatures can't attack planeswalkers you control unless their "
    r"controller pays (?P<cost>(?:\{[^{}]+\})+) for each creature they "
    r"control that's attacking a planeswalker you control\."
)
_BLOCK_TAX = re.compile(
    r"(?:(?P<attacking>as long as this creature is attacking), )?"
    r"creatures can't block unless their controller pays "
    r"(?P<cost>(?:\{[^{}]+\})+) for each of those creatures\."
)
_BLOCK_TAX_PREFIX = re.compile(
    r"(?:as long as this creature is attacking, )?"
    r"creatures can't block unless their controller pays"
)
_ABILITY_WORD_PREFIX = re.compile(
    r"^[a-z][a-z '-]+ [—-] (?P<body>.+)$"
)
_BROADER_ATTACK_COST = re.compile(
    r"^(?:as long as .+, )?(?:each |non[a-z]+ |[a-z]+ )?creatures? "
    r".*can't attack(?: .+)? unless .*(?:pay|pays)\b.*$"
)
_BROADER_BLOCK_COST = re.compile(
    r"^(?:as long as .+, )?(?:each |non[a-z]+ |[a-z]+ )?creatures? "
    r".*can't block(?: .+)? unless .*(?:pay|pays)\b.*$"
)
_BROADER_SELF_ATTACK_COST = re.compile(
    r"^this creature can't attack(?: .+)? unless .*(?:pay|pays)\b.*$"
)
_BROADER_SELF_BLOCK_COST = re.compile(
    r"^this creature can't (?:attack or )?block(?: .+)? unless "
    r".*(?:pay|pays)\b.*$"
)


def normalized_oracle_line(text: str, *, card_name: str = "") -> str:
    """Normalize one Oracle line without erasing sentence boundaries."""

    line = " ".join(str(text).casefold().split())
    if not str(card_name).strip():
        return line
    source = SourceReferenceSpec(card_name)
    line = line.replace(source.normalized_names[0], "this creature")
    # Oracle commonly shortens a legendary permanent's self-reference to its
    # leading proper name (for example, a title is omitted). Restrict this
    # normalization to the beginning of the ability sentence so an unrelated
    # named object elsewhere in the text cannot be mistaken for the source.
    leading_name = (
        source.normalized_names[1]
        if len(source.normalized_names) == 2
        else ""
    )
    shortened_suffix = (
        line[len(leading_name) + 1 :]
        if line.startswith(f"{leading_name} ")
        else ""
    )
    if (
        len(leading_name) >= 3
        and leading_name not in {"the", "a", "an"}
        and shortened_suffix.startswith(
            ("can't ", "can ", "attacks ", "blocks ", "has ", "gets ")
        )
    ):
        line = "this creature " + shortened_suffix
    return line


def fixed_declaration_mana(
    cost_text: str,
) -> tuple[tuple[str, int], ...] | None:
    """Return an ordinary fixed mana vector, or ``None`` if unresolved."""

    requirements, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    fixed = tuple(
        (key, int(requirements.get(key, 0)))
        for key in _MANA_KEYS
        if int(requirements.get(key, 0)) > 0
    )
    return fixed or None


@dataclass(frozen=True, slots=True)
class DeclarationCostParse:
    """Result that distinguishes unrelated text from unresolved cost text."""

    recognized: bool
    template: DeclarationCostTemplate | None = None
    reason: str | None = None
    declarations: tuple[DeclarationKind, ...] = ()
    scope: DeclarationCostScope | None = None

    @property
    def exact(self) -> bool:
        return self.template is not None and self.reason is None


@dataclass(frozen=True, slots=True)
class DeclarationCost:
    """One server-derived required cost for one declaration selection."""

    cost_id: str
    variable: str
    option: str
    payer: str
    mana: tuple[tuple[str, int], ...]
    source: str | None = None
    label: str = ""
    phyrexian_life: int | None = None

    def __post_init__(self) -> None:
        if not self.cost_id:
            raise ValueError("Declaration cost id is required")
        if not self.variable or not self.option or not self.payer:
            raise ValueError(
                "Declaration cost selection and payer are required"
            )
        allowed = set(_MANA_KEYS)
        seen: set[str] = set()
        for raw_key, raw_amount in self.mana:
            key = str(raw_key).upper()
            amount = int(raw_amount)
            if key not in allowed or key in seen or amount <= 0:
                raise ValueError(
                    "Declaration mana costs must be unique positive "
                    "requirements"
                )
            seen.add(key)
        if self.phyrexian_life is not None:
            if (len(self.mana) != 1 or self.mana[0][0] not in ('W', 'U', 'B', 'R', 'G')
                    or type(self.phyrexian_life) is not int
                    or (self.mana, self.phyrexian_life) != single_phyrexian_declaration_cost('{' + self.mana[0][0] + '/P}')):
                raise ValueError('A declaration Phyrexian alternative requires its complete colored symbol')

    @property
    def selection(self) -> tuple[str, str]:
        return self.variable, self.option

    def mana_requirements(self) -> dict[str, int]:
        requirements = {key: 0 for key in _MANA_KEYS}
        for key, amount in self.mana:
            requirements[str(key).upper()] = int(amount)
        return requirements

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.cost_id,
            "variable": self.variable,
            "option": self.option,
            "payer": self.payer,
            "kind": 'phyrexian' if self.phyrexian_life is not None else 'mana',
            "mana": dict(self.mana),
            **({'life': self.phyrexian_life} if self.phyrexian_life is not None else {}),
            "source": self.source,
            "label": self.label,
        }


def _parse_source_controller_attack_cost(line: str) -> DeclarationCostParse | None:
    if line == _ENCHANTMENT_COUNT_ATTACK_TAX:
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id=ENCHANTMENT_COUNT_ATTACK_TAX_ID,
                declarations=("attack",),
                scope="source_controller",
                mana=(),
                printed_cost="{x}",
                includes_planeswalkers=True,
                mana_calculation="source_controller_enchantment_count",
            ),
            declarations=("attack",),
            scope="source_controller",
        )

    match = _ATTACK_TAX.fullmatch(line)
    if match:
        expected_object = (
            "of those creatures"
            if match.group("planeswalkers")
            else "creature they control that's attacking you"
        )
        if match.group("object") != expected_object:
            return DeclarationCostParse(
                True,
                reason="attack tax object binding is unresolved",
                declarations=("attack",),
                scope="source_controller",
            )
        printed = match.group('cost')
        if match.group('planeswalkers') and not match.group('untapped'):
            if phyrexian := single_phyrexian_declaration_cost(printed):
                mana, life = phyrexian
                return DeclarationCostParse(True, DeclarationCostTemplate(
                    template_id=PHYREXIAN_DEFENDER_TAX_TEMPLATE, declarations=('attack',), scope='source_controller',
                    mana=mana, printed_cost=printed, includes_planeswalkers=True, phyrexian_life=life,
                ), declarations=('attack',), scope='source_controller')
        mana = fixed_declaration_mana(printed)
        if mana is None:
            return DeclarationCostParse(
                True,
                reason="attack tax uses non-fixed mana symbols",
                declarations=("attack",),
                scope="source_controller",
            )
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id=(
                    "source-controller-fixed-mana-attack-tax-"
                    + (
                        "player-planeswalker"
                        if match.group("planeswalkers")
                        else "player"
                    )
                    + "-v1"
                ),
                declarations=("attack",),
                scope="source_controller",
                mana=mana,
                printed_cost=match.group("cost"),
                source_condition=(
                    "source_untapped" if match.group("untapped") else None
                ),
                includes_planeswalkers=bool(match.group("planeswalkers")),
            ),
            declarations=("attack",),
            scope="source_controller",
        )
    if _ATTACK_TAX_PREFIX.match(line):
        return DeclarationCostParse(
            True,
            reason="attack tax grammar is unresolved",
            declarations=("attack",),
            scope="source_controller",
        )

    match = _PLANESWALKER_ATTACK_TAX.fullmatch(line)
    if match:
        mana = fixed_declaration_mana(match.group("cost"))
        if mana is None:
            return DeclarationCostParse(
                True,
                reason="planeswalker attack tax uses non-fixed mana symbols",
                declarations=("attack",),
                scope="source_planeswalkers",
            )
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id=(
                    "source-controller-fixed-mana-attack-tax-"
                    "planeswalker-v1"
                ),
                declarations=("attack",),
                scope="source_planeswalkers",
                mana=mana,
                printed_cost=match.group("cost"),
                includes_planeswalkers=True,
            ),
            declarations=("attack",),
            scope="source_planeswalkers",
        )
    return None


KNOWN_DECLARATION_PAYMENT_KINDS: tuple[str, ...] = ("mana", "life", "enlist", "exert")


@dataclass(frozen=True, slots=True)
class DeclarationPaymentStep:
    """One typed payable step in a declaration (mana, life, enlist, exert, or custom)."""

    payment_id: str
    kind: str
    payer: str
    optional: bool = False
    source: str | None = None
    label: str = ""

    def __post_init__(self) -> None:
        if type(self.payment_id) is not str or not self.payment_id.strip():
            raise ValueError("Declaration payment step id must be a non-empty string")
        if type(self.kind) is not str or not self.kind.strip():
            raise ValueError("Declaration payment step kind must be a non-empty string")
        if type(self.payer) is not str or not self.payer.strip():
            raise ValueError("Declaration payment step payer must be a non-empty string")
        if type(self.optional) is not bool:
            raise ValueError("Declaration payment step optional flag must be boolean")

    def to_dict(self) -> dict[str, object]:
        return _value_record_to_dict(
            self, __class__,
            order=('id', 'kind', 'payer', 'optional', 'source', 'label'),
            rename={'id': 'payment_id'},
        )


@dataclass(frozen=True, slots=True)
class DeclarationPaymentExecution:
    """Deterministic record of an atomically executed declaration payment order."""

    order: tuple[str, ...]
    results: tuple[tuple[str, Any], ...]

    def as_dict(self) -> dict[str, Any]:
        return dict(self.results)


@dataclass(frozen=True, slots=True)
class LockedDeclarationCostTotal:
    """Immutable CR 508.1h / 509.1d snapshot of total locked declaration costs."""

    declaration: DeclarationKind
    payer: str
    mana: tuple[tuple[str, int], ...]
    life: int
    nonmana_steps: tuple[DeclarationPaymentStep, ...]
    selected_costs: tuple[DeclarationCost, ...]
    methods: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if self.declaration not in {"attack", "block"}:
            raise ValueError("Locked declaration kind must be 'attack' or 'block'")
        if type(self.payer) is not str or not self.payer:
            raise ValueError("Locked declaration total requires a payer")
        if type(self.life) is not int or self.life < 0:
            raise ValueError("Locked declaration life must be a non-negative integer")
        seen_ids: set[str] = set()
        if any(amount > 0 for _, amount in self.mana):
            seen_ids.add("mana")
        if self.life > 0:
            seen_ids.add("life")
        for step in self.nonmana_steps:
            if step.payer != self.payer:
                raise ValueError("Locked non-mana declaration step named a different payer")
            if step.payment_id in seen_ids:
                raise ValueError(f"Duplicate locked declaration payment id {step.payment_id!r}")
            seen_ids.add(step.payment_id)

    @property
    def has_mana(self) -> bool:
        return any(amount > 0 for _, amount in self.mana)

    @property
    def payment_ids(self) -> tuple[str, ...]:
        ids: list[str] = []
        if self.has_mana:
            ids.append("mana")
        if self.life > 0:
            ids.append("life")
        ids.extend(step.payment_id for step in self.nonmana_steps)
        return tuple(ids)

    def mana_requirements(self) -> dict[str, int]:
        requirements = {key: 0 for key in _MANA_KEYS}
        for key, amount in self.mana:
            requirements[str(key).upper()] = int(amount)
        return requirements

    def to_dict(self) -> dict[str, object]:
        return {
            "declaration": self.declaration,
            "payer": self.payer,
            "mana": {key: amount for key, amount in self.mana if amount > 0},
            "life": self.life,
            "nonmana_steps": [step.to_dict() for step in self.nonmana_steps],
            "selected_costs": [cost.cost_id for cost in self.selected_costs],
            "methods": dict(self.methods),
            "payment_ids": list(self.payment_ids),
        }


def declaration_payment_order(
    response: Mapping[str, Any] | None,
    *,
    required: Sequence[str] = (),
    mana: bool = False,
    life: int | bool = False,
    enlist: bool = False,
    exert: bool = False,
    nonmana: Sequence[str] = (),
) -> tuple[str, ...]:
    """Validate and return the player-chosen order across mana and non-mana declaration costs.

    Preserves deterministic default ordering when ``declaration_payment_order`` is omitted.
    Every required cost ID (including ``mana``, ``life``, ``enlist``, ``exert``, and any
    custom non-mana IDs) must appear exactly once.
    """
    if isinstance(required, (str, bytes)) or not isinstance(required, Sequence):
        raise GameRuleError("Required declaration payments must be a sequence of ids")
    if isinstance(nonmana, (str, bytes)) or not isinstance(nonmana, Sequence):
        raise GameRuleError("Non-mana declaration payments must be a sequence of ids")

    due: list[str] = []
    seen: set[str] = set()

    def _add_due(raw_id: object) -> None:
        if type(raw_id) is not str or not raw_id.strip():
            raise GameRuleError("Declaration payment id must be a non-empty string")
        if raw_id in seen:
            raise GameRuleError("Duplicate required declaration payment id")
        seen.add(raw_id)
        due.append(raw_id)

    for item in required:
        _add_due(item)
    for kind, needed in (
        ("mana", bool(mana)),
        ("life", bool(life)),
        ("enlist", bool(enlist)),
        ("exert", bool(exert)),
    ):
        if needed and kind not in seen:
            _add_due(kind)
    for item in nonmana:
        _add_due(item)

    due_tuple = tuple(due)
    if response is None:
        return due_tuple
    if not isinstance(response, Mapping):
        raise GameRuleError("Declaration payment response must be a mapping")
    if "declaration_payment_order" not in response:
        return due_tuple
    raw = response["declaration_payment_order"]
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != len(due_tuple)
        or any(type(kind) is not str or not kind.strip() for kind in raw)
        or len(set(raw)) != len(raw)
        or set(raw) != set(due_tuple)
    ):
        raise GameRuleError("Order each required declaration payment exactly once")
    return tuple(raw)


def select_optional_attack_costs(
    offered: Sequence[DeclarationPaymentStep],
    chosen_ids: Sequence[str] | None = None,
    *,
    payer: str | None = None,
) -> tuple[DeclarationPaymentStep, ...]:
    """Select an exact subset of offered optional 'as attacks' costs (CR 508.1g)."""
    if isinstance(offered, (str, bytes)) or not isinstance(offered, Sequence):
        raise GameRuleError("Offered optional attack costs must be a sequence")
    by_id: dict[str, DeclarationPaymentStep] = {}
    for step in offered:
        if not isinstance(step, DeclarationPaymentStep) or not step.optional:
            raise GameRuleError("Optional attack cost selection requires optional payment steps")
        if payer is not None and step.payer != payer:
            raise GameRuleError("An optional attack cost named a different payer")
        if step.payment_id in by_id:
            raise GameRuleError("Duplicate offered optional attack cost id")
        by_id[step.payment_id] = step
    if chosen_ids is None:
        return ()
    if isinstance(chosen_ids, (str, bytes)) or not isinstance(chosen_ids, (list, tuple)):
        raise GameRuleError("Chosen optional attack costs must be a list or tuple of ids")
    selected_ids: set[str] = set()
    for raw_id in chosen_ids:
        if type(raw_id) is not str or not raw_id.strip():
            raise GameRuleError("Optional attack cost id must be a non-empty string")
        if raw_id not in by_id:
            raise GameRuleError(f"Optional attack cost {raw_id!r} was not offered")
        if raw_id in selected_ids:
            raise GameRuleError(f"Optional attack cost {raw_id!r} cannot be chosen twice")
        selected_ids.add(raw_id)
    return tuple(step for step in offered if step.payment_id in selected_ids)


def lock_declaration_total(
    *,
    declaration: DeclarationKind,
    payer: str,
    costs: Sequence[DeclarationCost],
    assignments: Mapping,
    response: Mapping | None = None,
    optional_steps: Sequence[DeclarationPaymentStep] = (),
    nonmana_steps: Sequence[DeclarationPaymentStep] = (),
) -> LockedDeclarationCostTotal:
    """Determine and freeze the total cost to attack or block (CR 508.1h / 509.1d)."""
    if declaration not in {"attack", "block"}:
        raise GameRuleError("Declaration kind must be 'attack' or 'block'")
    if declaration == "block" and optional_steps:
        raise GameRuleError("Optional 'as attacks' costs cannot be attached to block declarations")
    methods_input = response.get("phyrexian_payments") if isinstance(response, Mapping) else None
    requirements, selected, life, methods = lock_declaration_payment(
        costs, assignments, payer=payer, phyrexian_payments=methods_input,
    )
    combined_nonmana = (*optional_steps, *nonmana_steps)
    mana_vec = tuple(
        (key, int(requirements.get(key, 0)))
        for key in _MANA_KEYS
        if int(requirements.get(key, 0)) > 0
    )
    try:
        return LockedDeclarationCostTotal(
            declaration=declaration,
            payer=payer,
            mana=mana_vec,
            life=life,
            nonmana_steps=combined_nonmana,
            selected_costs=selected,
            methods=tuple(sorted(methods.items())),
        )
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc


def execute_declaration_payments(
    host: Any,
    steps: Mapping[str, Callable[[], Any]],
    *,
    response: Mapping[str, Any] | None = None,
    order: Sequence[str] | None = None,
    rollback: Callable[[], None] | None = None,
) -> DeclarationPaymentExecution:
    """Execute mana and non-mana declaration payments in player order with atomic rollback.

    Uses ``host.transaction()`` when available so partial payments never commit on error.
    """
    if not isinstance(steps, Mapping):
        raise GameRuleError("Declaration payment steps must be a mapping")
    for key, fn in steps.items():
        if type(key) is not str or not key.strip():
            raise GameRuleError("Declaration payment id must be a non-empty string")
        if not callable(fn):
            raise GameRuleError(f"Declaration payment handler for {key!r} is not callable")
    required = tuple(steps.keys())
    effective_response = (
        {"declaration_payment_order": list(order)}
        if order is not None
        else response
    )
    resolved_order = declaration_payment_order(effective_response, required=required)
    results: list[tuple[str, Any]] = []
    transaction = getattr(host, "transaction", None)
    if callable(transaction):
        with transaction():
            for payment_id in resolved_order:
                results.append((payment_id, steps[payment_id]()))
    else:
        try:
            for payment_id in resolved_order:
                results.append((payment_id, steps[payment_id]()))
        except Exception:
            if rollback is not None:
                rollback()
            raise
    return DeclarationPaymentExecution(order=resolved_order, results=tuple(results))


def lock_declaration_payment(
    costs: Sequence[DeclarationCost], declaration: Mapping, *, payer: str, phyrexian_payments=None,
):
    """Lock the cost due for the selected assignments and each chosen method."""
    selected_list: list[DeclarationCost] = []
    seen_per_blocker: set[str] = set()
    for cost in costs:
        if cost.option not in selected_options(declaration.get(cost.variable)):
            continue
        option_suffix = f":{cost.option}"
        if (
            cost.cost_id.startswith(
                ("block-cost:self:", "block-cost:attached:", "block-cost:global:")
            )
            and cost.cost_id.endswith(f":{cost.variable}{option_suffix}")
        ):
            per_blocker_key = cost.cost_id[: -len(option_suffix)]
            if per_blocker_key in seen_per_blocker:
                continue
            seen_per_blocker.add(per_blocker_key)
        selected_list.append(cost)
    selected = tuple(selected_list)
    if any(cost.payer != payer for cost in selected):
        raise GameRuleError('A declaration cost named a different payer')
    alternatives = {cost.cost_id for cost in selected if cost.phyrexian_life is not None}
    methods = {} if phyrexian_payments is None else phyrexian_payments
    if (not isinstance(methods, Mapping) or set(methods) != alternatives
            or any(not isinstance(method, str) or method not in {'mana', 'life'} for method in methods.values())):
        raise GameRuleError('Choose mana or life for each selected Phyrexian attack cost')
    requirements = {key: 0 for key in _MANA_KEYS}
    life = 0
    for cost in selected:
        if methods.get(cost.cost_id) == 'life':
            life += cost.phyrexian_life
        else:
            for color, value in cost.mana_requirements().items():
                requirements[color] += value
    return requirements, selected, life, {cost.cost_id: methods[cost.cost_id] for cost in selected if cost.cost_id in methods}


def parse_declaration_cost_line(
    text: str,
    *,
    card_name: str = "",
) -> DeclarationCostParse:
    """Parse the reviewed attack and block cost sentence families.

    Prefix matches are deliberately reported as unresolved. This keeps a new
    or mutated member of the family from silently losing a mandatory cost.
    """

    line = normalized_oracle_line(text, card_name=card_name)
    ability_word = _ABILITY_WORD_PREFIX.fullmatch(line)
    if ability_word:
        line = ability_word.group("body")
    match = _SELF_COST.fullmatch(line)
    if match:
        kinds = {
            "attack": ("attack",),
            "block": ("block",),
            "attack or block": ("attack", "block"),
        }[match.group("kind")]
        mana = fixed_declaration_mana(match.group("cost"))
        if mana is None:
            return DeclarationCostParse(
                True,
                reason="declaration cost uses non-fixed mana symbols",
                declarations=kinds,
                scope="self",
            )
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id=(
                    "intrinsic-fixed-mana-"
                    + "-".join(kinds)
                    + "-cost-v1"
                ),
                declarations=kinds,
                scope="self",
                mana=mana,
                printed_cost=match.group("cost"),
            ),
            declarations=kinds,
            scope="self",
        )
    prefix = _SELF_COST_PREFIX.match(line)
    if prefix:
        kinds = {
            "attack": ("attack",),
            "block": ("block",),
            "attack or block": ("attack", "block"),
        }[prefix.group("kind")]
        return DeclarationCostParse(
            True,
            reason="intrinsic declaration cost grammar is unresolved",
            declarations=kinds,
            scope="self",
        )

    match = _ATTACHED_COST.fullmatch(line)
    if match:
        kinds = {
            "attack": ("attack",),
            "block": ("block",),
            "attack or block": ("attack", "block"),
        }[match.group("kind")]
        mana = fixed_declaration_mana(match.group("cost"))
        if mana is None:
            return DeclarationCostParse(
                True,
                reason="attached declaration cost uses non-fixed mana symbols",
                declarations=kinds,
                scope="attached",
            )
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id=(
                    "attached-fixed-mana-"
                    + "-".join(kinds)
                    + "-cost-v1"
                ),
                declarations=kinds,
                scope="attached",
                mana=mana,
                printed_cost=match.group("cost"),
            ),
            declarations=kinds,
            scope="attached",
        )
    prefix = _ATTACHED_COST_PREFIX.match(line)
    if prefix:
        kinds = {
            "attack": ("attack",),
            "block": ("block",),
            "attack or block": ("attack", "block"),
        }[prefix.group("kind")]
        return DeclarationCostParse(
            True,
            reason="attached declaration cost grammar is unresolved",
            declarations=kinds,
            scope="attached",
        )

    if attack_tax := _parse_source_controller_attack_cost(line):
        return attack_tax

    match = _BLOCK_TAX.fullmatch(line)
    if match:
        mana = fixed_declaration_mana(match.group("cost"))
        if mana is None:
            return DeclarationCostParse(
                True,
                reason="block tax uses non-fixed mana symbols",
                declarations=("block",),
                scope="global",
            )
        return DeclarationCostParse(
            True,
            DeclarationCostTemplate(
                template_id="global-fixed-mana-block-tax-v1",
                declarations=("block",),
                scope="global",
                mana=mana,
                printed_cost=match.group("cost"),
                source_condition=(
                    "source_attacking" if match.group("attacking") else None
                ),
            ),
            declarations=("block",),
            scope="global",
        )
    if _BLOCK_TAX_PREFIX.match(line):
        return DeclarationCostParse(
            True,
            reason="block tax grammar is unresolved",
            declarations=("block",),
            scope="global",
        )
    if _BROADER_SELF_ATTACK_COST.fullmatch(line):
        return DeclarationCostParse(
            True,
            reason="intrinsic conditional attack cost grammar is unresolved",
            declarations=("attack",),
            scope="self",
        )
    if _BROADER_SELF_BLOCK_COST.fullmatch(line):
        declarations: tuple[DeclarationKind, ...] = (
            ("attack", "block")
            if "attack or block" in line
            else ("block",)
        )
        return DeclarationCostParse(
            True,
            reason="intrinsic conditional block cost grammar is unresolved",
            declarations=declarations,
            scope="self",
        )
    if _BROADER_ATTACK_COST.fullmatch(line):
        scope: DeclarationCostScope = (
            "source_planeswalkers"
            if "can't attack planeswalkers you control" in line
            and "can't attack you" not in line
            else "source_controller"
        )
        return DeclarationCostParse(
            True,
            reason="conditional attack tax grammar is unresolved",
            declarations=("attack",),
            scope=scope,
        )
    if _BROADER_BLOCK_COST.fullmatch(line):
        return DeclarationCostParse(
            True,
            reason="conditional block tax grammar is unresolved",
            declarations=("block",),
            scope="global",
        )
    return DeclarationCostParse(False)
