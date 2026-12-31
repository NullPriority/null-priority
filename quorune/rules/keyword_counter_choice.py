"""Neutral N-way keyword counter choice model, parser, and reanimation follow-up."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from ..effect_contracts import REANIMATE_OPERATION
from ..errors import GameRuleError
from ..keyword_counters import KEYWORD_COUNTER_MECHANICS, KeywordCounterError, keyword_counter_mechanic
from ..replacement.immutable import FrozenMap
from .committed_quantity_followups import CommittedQuantityFollowup
from .rdup_5_common import is_closed_node_capabilities_program

REANIMATION_KEYWORD_COUNTER_CHOICE_CAPABILITY = "zone.reanimate.keyword_counter_choice"
REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC = "fixed-target-keyword-counter-choice-reanimation"
REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD = "keyword_counter_choice"
REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION = 122
REANIMATION_KEYWORD_COUNTER_CHOICE_SCHEMA_VERSION = 1
REANIMATION_KEYWORD_COUNTER_CHOICE_TEMPLATE = "fixed-target-reanimation-keyword-counter-choice-v1"

STAT_COUNTER_NAMES: frozenset[str] = frozenset({"+1/+1", "-1/-1"})
_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_RUNTIME_FIELDS = frozenset({"_runtime_source", "_replacement_selections", "_aura_target_ref", "reason", "target_snapshot"})
_REQUIRED_BASE_FIELDS = frozenset({
    "op", "card", "controller", "tapped", "schema_version", "source", REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD,
})
_SPEC_FIELDS = frozenset({"schema_version", "counter_names", "amount"})


def _normalize_counter_name(value: object) -> str:
    if type(value) is not str:
        raise KeywordCounterError("Keyword counter choice names must be strings")
    return " ".join(value.casefold().split())


def _expected_article(counter_name: str) -> str:
    return "an" if counter_name[:1] in {"a", "e", "i", "o", "u"} else "a"


def _parse_single_counter_item(raw: str, *, allow_stat_counters: bool, expect_counter_word: bool) -> str | None:
    text = " ".join(raw.split())
    if not text:
        return None
    if expect_counter_word:
        match = re.fullmatch(r"(?P<article>a|an) (?P<name>.+?) counter", text, re.IGNORECASE)
        if match is None:
            return None
        article = match.group("article").casefold()
        name = _normalize_counter_name(match.group("name"))
        if article != _expected_article(name):
            return None
    else:
        name = _normalize_counter_name(text)
    if name in KEYWORD_COUNTER_MECHANICS:
        return name
    if allow_stat_counters and name in STAT_COUNTER_NAMES:
        return name
    return None


def _split_or_list(text: str) -> list[str] | None:
    """Split a closed English 'or' list with strict Oxford comma for N >= 3."""
    if "," not in text:
        parts = re.split(r"\s+or\s+", text, flags=re.IGNORECASE)
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            return None
        if re.search(r"\band\b", text, re.IGNORECASE):
            return None
        return [part.strip() for part in parts]
    if re.search(r"\band\b", text, re.IGNORECASE):
        return None
    segments = [segment.strip() for segment in text.split(",")]
    if len(segments) < 3 or any(not segment for segment in segments):
        return None
    if any(re.search(r"\bor\b", segment, re.IGNORECASE) for segment in segments[:-1]):
        return None
    last_match = re.fullmatch(r"or\s+(?P<item>.+)", segments[-1], re.IGNORECASE)
    if last_match is None:
        return None
    last_item = last_match.group("item").strip()
    if not last_item or re.search(r"\bor\b", last_item, re.IGNORECASE):
        return None
    return [*segments[:-1], last_item]


def parse_keyword_counter_choice_clause(text: str, *, allow_stat_counters: bool = False) -> tuple[str, ...] | None:
    """Parse 'a X, Y, or Z counter' or 'a X counter, a Y counter, or a Z counter'."""
    if type(text) is not str:
        return None
    normalized = " ".join(text.split())
    if not normalized:
        return None

    # Compact form: "a <c1>, <c2>, or <c3> counter" / "a <c1> or <c2> counter"
    compact = re.fullmatch(r"(?P<article>a|an) (?P<items>.+?) counter", normalized, re.IGNORECASE)
    if compact is not None and not re.search(r"\bcounters?\b", compact.group("items"), re.IGNORECASE):
        raw_items = _split_or_list(compact.group("items"))
        if raw_items is not None:
            names = [
                _parse_single_counter_item(item, allow_stat_counters=allow_stat_counters, expect_counter_word=False)
                for item in raw_items
            ]
            if (
                len(names) >= 2
                and all(name is not None for name in names)
                and compact.group("article").casefold() == _expected_article(names[0])  # type: ignore[arg-type]
                and len(set(names)) == len(names)
            ):
                return tuple(names)  # type: ignore[arg-type]

    # Repeated form: "a <c1> counter, a <c2> counter, or a <c3> counter" / "a <c1> counter or a <c2> counter"
    raw_items = _split_or_list(normalized)
    if raw_items is None:
        return None
    names = [
        _parse_single_counter_item(item, allow_stat_counters=allow_stat_counters, expect_counter_word=True)
        for item in raw_items
    ]
    if len(names) < 2 or any(name is None for name in names) or len(set(names)) != len(names):
        return None
    return tuple(names)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class KeywordCounterChoiceSpec:
    """Typed N-way choice of distinct canonical keyword (or optional stat) counters."""

    counter_names: tuple[str, ...]
    amount: int = 1
    allow_stat_counters: bool = False

    def __post_init__(self) -> None:
        if type(self.allow_stat_counters) is not bool:
            raise KeywordCounterError("allow_stat_counters must be a boolean")
        if type(self.amount) is not int or not 1 <= self.amount <= 10:
            raise KeywordCounterError("Keyword counter choice amount must be an integer from 1 through 10")
        if not isinstance(self.counter_names, (tuple, list)) or len(self.counter_names) < 2:
            raise KeywordCounterError("Keyword counter choice requires at least two distinct counters")
        names = tuple(_normalize_counter_name(name) for name in self.counter_names)
        if len(set(names)) != len(names):
            raise KeywordCounterError("Keyword counter choice requires distinct counter names")
        for name in names:
            if name in KEYWORD_COUNTER_MECHANICS:
                continue
            if self.allow_stat_counters and name in STAT_COUNTER_NAMES:
                continue
            raise KeywordCounterError(f"Unsupported counter in keyword counter choice: {name!r}")
        object.__setattr__(self, "counter_names", names)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return tuple(
            mech for name in self.counter_names if (mech := keyword_counter_mechanic(name)) is not None
        )

    @property
    def capability_dependencies(self) -> tuple[str, ...]:
        from .capabilities import MECHANIC_CAPABILITY_DEPENDENCIES

        required = {"counter.producer.fixed_effect", "counter.placement.quantity_replacement"}
        keyword_mechs = self.mechanics
        if keyword_mechs:
            required.add("counter.characteristic.keyword")
        for mech in keyword_mechs:
            gameplay = MECHANIC_CAPABILITY_DEPENDENCIES.get(mech, ())
            if not gameplay:
                raise KeywordCounterError(f"Keyword counter mechanic {mech!r} lacks gameplay capabilities")
            required.update(gameplay)
        return tuple(sorted(required))

    def format_choice_list(self) -> str:
        if len(self.counter_names) == 2:
            return f"{self.counter_names[0]} or {self.counter_names[1]}"
        return f"{', '.join(self.counter_names[:-1])}, or {self.counter_names[-1]}"

    def options(self) -> list[dict[str, str]]:
        return [{"id": name, "label": name.capitalize()} for name in self.counter_names]

    def prompt(self, subject_phrase: str = "it") -> str:
        article = _expected_article(self.counter_names[0])
        return f"Choose {article} {self.format_choice_list()} counter to put on {subject_phrase}."

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": REANIMATION_KEYWORD_COUNTER_CHOICE_SCHEMA_VERSION,
            "counter_names": list(self.counter_names),
            "amount": self.amount,
        }

    @classmethod
    def from_dict(cls, value: Any, *, allow_stat_counters: bool = False) -> "KeywordCounterChoiceSpec":
        if not isinstance(value, Mapping) or set(value) != _SPEC_FIELDS:
            raise KeywordCounterError("Keyword counter choice descriptor requires exact closed fields")
        if (
            type(value["schema_version"]) is not int
            or value["schema_version"] != REANIMATION_KEYWORD_COUNTER_CHOICE_SCHEMA_VERSION
        ):
            raise KeywordCounterError("Unsupported keyword counter choice schema version")
        return cls(
            counter_names=value["counter_names"],
            amount=value["amount"],
            allow_stat_counters=allow_stat_counters,
        )

    def build_choice_effect(
        self,
        *,
        player: str,
        card_ref: str,
        source_ref: str,
        subject_phrase: str = "it",
    ) -> dict[str, Any]:
        if any(type(v) is not str or not v for v in (player, card_ref, source_ref)):
            raise KeywordCounterError("Counter choice follow-up requires player, card_ref, and source_ref")
        return {
            "op": "choose_option",
            "player": player,
            "prompt": self.prompt(subject_phrase=subject_phrase),
            "options": self.options(),
            "then_by_choice": {
                name: [
                    {
                        "op": "place_counters",
                        "card": card_ref,
                        "source": source_ref,
                        "counter": name,
                        "amount": self.amount,
                    }
                ]
                for name in self.counter_names
            },
        }


def reanimation_keyword_counter_choice_effect(
    choice: KeywordCounterChoiceSpec,
    *,
    card: str = "$target.0",
    controller: str = "$controller",
    tapped: bool = False,
    source: str = "$stack",
) -> dict[str, Any]:
    if not isinstance(choice, KeywordCounterChoiceSpec):
        raise ValueError("Reanimation keyword counter choice requires a KeywordCounterChoiceSpec")
    if choice.allow_stat_counters:
        raise ValueError("Reanimation keyword counter choice only permits canonical keyword counters")
    if type(tapped) is not bool:
        raise ValueError("Reanimation tapped flag must be a boolean")
    return {
        "op": REANIMATE_OPERATION,
        "card": card,
        "controller": controller,
        "tapped": tapped,
        "schema_version": REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION,
        "source": source,
        REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD: choice.to_dict(),
    }


def uses_reanimation_keyword_counter_choice(effect: Any) -> bool:
    return (
        isinstance(effect, Mapping)
        and effect.get("op") == REANIMATE_OPERATION
        and (
            REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD in effect
            or effect.get("schema_version") == REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION
        )
    )


def validate_reanimation_keyword_counter_choice(
    effect: Any,
    *,
    materialized: bool = False,
) -> KeywordCounterChoiceSpec:
    if not isinstance(effect, Mapping):
        raise ValueError("Reanimation keyword counter choice effect must be a mapping")
    allowed = _REQUIRED_BASE_FIELDS | (_RUNTIME_FIELDS if materialized else set())
    if (
        not _REQUIRED_BASE_FIELDS <= set(effect) <= allowed
        or effect.get("op") != REANIMATE_OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION
        or type(effect.get("tapped")) is not bool
    ):
        raise ValueError("Reanimation keyword counter choice effect has an invalid versioned shape")
    spec = KeywordCounterChoiceSpec.from_dict(
        effect[REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD],
        allow_stat_counters=False,
    )
    if not materialized:
        if (
            effect["card"] != "$target.0"
            or effect["controller"] not in {"$controller", "$target.owner.0"}
            or effect["source"] != "$stack"
        ):
            raise ValueError("Reanimation keyword counter choice requires bound target, controller, and stack source")
        return spec
    if any(
        type(effect[key]) is not str or not effect[key] or effect[key].startswith("$")
        for key in ("card", "controller", "source")
    ):
        raise ValueError("Materialized reanimation keyword counter choice requires resolved identities")
    if "target_snapshot" in effect:
        snapshot = effect["target_snapshot"]
        if (
            not isinstance(snapshot, Mapping)
            or set(snapshot) != {"ref", "object_id", "zone_change_counter"}
            or snapshot["ref"] != effect["card"]
            or type(snapshot["object_id"]) is not str
            or not snapshot["object_id"]
            or type(snapshot["zone_change_counter"]) is not int
            or snapshot["zone_change_counter"] < 0
        ):
            raise ValueError("Reanimation keyword counter choice target_snapshot is malformed")
    if not isinstance(effect.get("_replacement_selections", ()), (list, tuple)):
        raise ValueError("Reanimation keyword counter choice replacement selections must be a sequence")
    return spec


def reanimation_keyword_counter_choice_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Any,
) -> tuple[str, ...]:
    if len(effects) != 1:
        return ()
    effect = effects[0]
    try:
        spec = validate_reanimation_keyword_counter_choice(effect)
        choice_caps = spec.capability_dependencies
    except (TypeError, ValueError, KeyError, KeywordCounterError):
        return ()
    if REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC not in mechanic_ids:
        return ()
    from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities

    base = {
        key: value
        for key, value in effect.items()
        if key not in {"schema_version", REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD, "source"}
    }
    owned = fixed_target_reanimation_node_capabilities(
        effects=(base,),
        target_schema=target_schema,
        mechanic_ids=mechanic_ids,
    )
    if not owned:
        return ()
    return tuple(sorted({*owned, REANIMATION_KEYWORD_COUNTER_CHOICE_CAPABILITY, *choice_caps}))


def is_closed_reanimation_keyword_counter_choice_program(program: Any) -> bool:
    return is_closed_node_capabilities_program(reanimation_keyword_counter_choice_node_capabilities, program)


def reanimation_keyword_counter_choice_runtime_dependencies(program: Any) -> tuple[str, ...]:
    from .reanimation_capability_shapes import FIXED_TARGET_REANIMATION_MECHANIC

    required: set[str] = set()

    def visit(value: Any) -> None:
        if isinstance(value, Mapping):
            if uses_reanimation_keyword_counter_choice(value):
                mechanics = (
                    FIXED_TARGET_REANIMATION_MECHANIC,
                    "cr-115-targets",
                    REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC,
                )
                owned = reanimation_keyword_counter_choice_node_capabilities(
                    effects=(value,),
                    target_schema=program.target_schema,
                    mechanic_ids=mechanics,
                )
                if not owned:
                    raise ValueError(
                        "Reanimation keyword counter choice lacks its closed target and counter-choice shape"
                    )
                required.update(owned)
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    visit(program.effects)
    return tuple(sorted(required))


def apply_reanimate_keyword_counter_choice(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> CommittedQuantityFollowup:
    from ..zone_transitions import ZoneTransitionOwner

    try:
        spec = validate_reanimation_keyword_counter_choice(effect, materialized=True)
    except (TypeError, ValueError, KeywordCounterError) as exc:
        raise GameRuleError(str(exc)) from exc
    controller = effect["controller"]
    host._require_seat(controller, in_game=True)
    host._require_seat(actor, in_game=True)
    snapshot = effect.get("target_snapshot")
    card = host._resolve_object(actor, effect["card"], zones={"graveyard"})
    if snapshot is not None and (
        card.object_id != snapshot["object_id"]
        or card.zone_change_counter != snapshot["zone_change_counter"]
    ):
        return CommittedQuantityFollowup(())
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if not types.intersection(_PERMANENT_TYPES):
        raise GameRuleError("Reanimation keyword counter choice requires a permanent card")
    previous_counter = card.zone_change_counter
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id,
        "battlefield",
        reason=reason,
        controller=controller,
        tapped=effect["tapped"],
        putting_player=actor,
        replacement_selections=tuple(effect.get("_replacement_selections") or ()),
    )
    entered = (
        moved is not None
        and moved.zone == "battlefield"
        and not moved.phased_out
        and moved.zone_change_counter == previous_counter + 1
    )
    if not entered:
        return CommittedQuantityFollowup(())
    choice_effect = spec.build_choice_effect(
        player=actor,
        card_ref=moved.ref,
        source_ref=effect["source"],
        subject_phrase="it",
    )
    return CommittedQuantityFollowup((FrozenMap(choice_effect),))


def dispatch_reanimation_keyword_counter_choice(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> CommittedQuantityFollowup | None:
    if not uses_reanimation_keyword_counter_choice(effect):
        return None
    return apply_reanimate_keyword_counter_choice(host, effect, actor=actor, reason=reason)


def dispatch_reanimation_special_handler(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> Any:
    """Dispatch subtype-counter or keyword-counter-choice reanimation handlers."""
    from .reanimation_subtype_counters import (
        apply_reanimation_subtype_counters,
        uses_reanimation_subtype_counters,
    )

    if uses_reanimation_subtype_counters(effect):
        return apply_reanimation_subtype_counters(host, effect, actor=actor, reason=reason)
    return dispatch_reanimation_keyword_counter_choice(host, effect, actor=actor, reason=reason)


__all__ = [
    "KeywordCounterChoiceSpec",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_CAPABILITY",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_SCHEMA_VERSION",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_TEMPLATE",
    "REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION",
    "STAT_COUNTER_NAMES",
    "apply_reanimate_keyword_counter_choice",
    "dispatch_reanimation_keyword_counter_choice",
    "dispatch_reanimation_special_handler",
    "is_closed_reanimation_keyword_counter_choice_program",
    "parse_keyword_counter_choice_clause",
    "reanimation_keyword_counter_choice_effect",
    "reanimation_keyword_counter_choice_node_capabilities",
    "reanimation_keyword_counter_choice_runtime_dependencies",
    "uses_reanimation_keyword_counter_choice",
    "validate_reanimation_keyword_counter_choice",
]
