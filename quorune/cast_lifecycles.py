from __future__ import annotations
from .entry_copy import copiable_oracle_id

"""Typed fixed casting lifecycles and their post-resolution transitions."""

import copy
from dataclasses import dataclass
from enum import Enum
import hashlib
import re
from typing import Any, Mapping, Protocol, Sequence

from .native_rules import native
native_hybrid_warp_price = native.native_hybrid_warp_price

from .ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from .additional_cost_vocabulary import (
    DISCARD_ONE_COST,
    EXILE_ONE_FROM_GRAVEYARD_COST,
    RETURN_ONE_TO_OWNER_HAND_COST,
)
from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .continuous_effect_state import ResolutionEffectSource
from .continuous_effect_model import ContinuousEffectDuration
from .impulse_access_model import (
    ImpulseAccessDuration,
    TemporaryCastPermissionGrant,
)
from .model import CardInstance, StackItem
from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .replacement.immutable import FrozenMap, thaw_value
from .replacement.model import ReplacementClass, ReplacementEffect
from .replacement.operations import SetField
from .rules.casting_additional_costs import FixedZoneChangeAdditionalCost
from .trigger_processing import schedule_delayed_trigger
from .util import mana_cost_to_vector, stable_json
from .zone_object_keyword_grants import commit_zone_object_keyword_grant
from .zone_object_keyword_model import normalized_zone_object_keyword
from .zone_trigger_events import ZoneTransitionKind


FIXED_CAST_LIFECYCLE_MECHANICS = ("buyback", "dash", "retrace", "warp")
FIXED_CAST_LIFECYCLE_CAPABILITY_ID = "casting.lifecycle.fixed_public"
FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID = "casting.lifecycle.fixed_zone_cast"
FIXED_CAST_LIFECYCLE_HANDLER_ID = "casting.lifecycle.fixed-public.v1"
FIXED_CAST_LIFECYCLE_HANDLER_CAPABILITIES = (
    FIXED_CAST_LIFECYCLE_CAPABILITY_ID,
    FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID,
)
FIXED_CAST_LIFECYCLE_RUNTIME_EVENT = "cast.cost"
FIXED_CAST_LIFECYCLE_CONTEXT_FIELD = "fixed_cast_lifecycle"
FIXED_CAST_LIFECYCLE_STACK_ANNOTATION = "fixed_cast_lifecycle_stack"
FIXED_ZONE_CAST_DESIGNATION_FIELD = "fixed_zone_cast_designation"
SUSPEND_HASTE_CONTEXT_FIELD = "suspend_haste"
REBOUND_CAST_SEMANTIC_KEY = "builtin:rebound-cast-choice"
REBOUND_EXILE_CAST_PRODUCER = "rebound"


class FixedCastLifecycleKind(str, Enum):
    AFTERMATH = "aftermath"
    BLITZ = "blitz"
    BUYBACK = "buyback"
    DASH = "dash"
    ESCAPE = "escape"
    FORETELL = "foretell"
    JUMP_START = "jump-start"
    MADNESS = "madness"
    MAYHEM = "mayhem"
    PLOT = "plot"
    REBOUND = "rebound"
    WARP = "warp"
    RETRACE = "retrace"
    SUSPEND = "suspend"
    SNEAK = "sneak"
    WEB_SLINGING = "web-slinging"


_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_MANA_FIELDS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_ORDINARY_COST = r"(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+"
_FIXED_LIFECYCLE = re.compile(
    rf"^(?P<mechanic>Blitz|Buyback|Dash|Madness|Sneak|Web-slinging|Warp) "
    rf"(?P<cost>{_ORDINARY_COST})"
    r"(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_RETRACE = re.compile(
    r"^Retrace(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_MAYHEM = re.compile(
    rf"^Mayhem(?: (?P<cost>{_ORDINARY_COST}))?(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_SUSPEND = re.compile(
    rf"^Suspend (?P<count>[1-9][0-9]*)[\-\u2013\u2014\ufffd]"
    rf"(?P<cost>{_ORDINARY_COST})(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_FORETELL = re.compile(
    rf"^Foretell (?P<cost>{_ORDINARY_COST})(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_PLOT = re.compile(
    rf"^Plot (?P<cost>{_ORDINARY_COST})(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_ESCAPE = re.compile(
    rf"^Escape[\-\u2013\u2014\ufffd](?P<cost>{_ORDINARY_COST}),\s*"
    r"Exile (?P<count>one|two|three|four|five|six|seven|eight|nine|ten|"
    r"[1-9][0-9]*) other cards from your graveyard\."
    r"(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_REBOUND = re.compile(
    r"^Rebound(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_JUMP_START = re.compile(
    r"^Jump-start(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_AFTERMATH = re.compile(r"^Aftermath(?:\s+\(.*\))?\.?$",re.IGNORECASE)
_FIXED_COUNTS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


class FixedCastLifecycleError(ValueError):
    """A fixed casting-lifecycle descriptor or transition is malformed."""


def _validate_fixed_lifecycle_mana(spec: Any, match: re.Match[str]) -> None:
    if (
        type(spec.cost_text) is not str
        or re.fullmatch(_ORDINARY_COST, spec.cost_text) is None
        or match.group("cost").upper() != spec.cost_text
    ):
        raise FixedCastLifecycleError(
            "Fixed cast lifecycle requires matching ordinary mana"
        )
    if not isinstance(spec.mana_cost, FrozenMap):
        if not isinstance(spec.mana_cost, Mapping):
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle mana cost must be an object"
            )
        object.__setattr__(spec, "mana_cost", FrozenMap(spec.mana_cost))
    mana = thaw_value(spec.mana_cost)
    expected, complex_symbols = mana_cost_to_vector(spec.cost_text)
    if (
        set(mana) != set(_MANA_FIELDS)
        or any(type(value) is not int or value < 0 for value in mana.values())
        or complex_symbols
        or mana != expected
    ):
        raise FixedCastLifecycleError(
            "Fixed cast-lifecycle mana vector does not match its cost"
        )


def _validate_fixed_zone_cast_spec(spec: Any) -> None:
    from .rules.casting.fixed_zone_validation import validate_fixed_zone_cast_spec
    validate_fixed_zone_cast_spec(spec)


GRANTED_ESCAPE_LIFECYCLE_VERSION = 6
EXTERNAL_PLOT_LIFECYCLE_VERSION = 7
HYBRID_WARP_LIFECYCLE_VERSION = 8
LIFE_MADNESS_VERSION = 9
GRANTED_ESCAPE_EXILE_COUNT = 3
GRANTED_ESCAPE_CAPABILITY = "casting.lifecycle.source_granted_escape"
GRANTED_ESCAPE_HANDLER_ID = "permission.cast.source-granted-escape.v1"
GRANTED_ESCAPE_USE_FIELD = "source_escape_grant"


def granted_escape_descriptor(*, enchantment_only=False) -> dict[str, Any]:
    return {
        **({"required_card_type": "enchantment"} if enchantment_only else {}),
        "handler_id": GRANTED_ESCAPE_HANDLER_ID, "schema_version": 1, "event": "cast.cost",
        "requires_complete_card_program": True, "exile_other_cards": GRANTED_ESCAPE_EXILE_COUNT,
    }


@dataclass(frozen=True, slots=True)
class FixedCastLifecycleSpec:
    ability_id: str | None
    line_index: int | None
    oracle_line: str | None
    kind: FixedCastLifecycleKind
    cost_text: str | None
    mana_cost: FrozenMap | None
    counter_count: int | None = None
    exile_count: int | None = None
    schema_version: int = 1
    additional_costs: tuple[FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if type(self.schema_version) is int and self.schema_version == EXTERNAL_PLOT_LIFECYCLE_VERSION:
            if self.kind is not FixedCastLifecycleKind.PLOT or self.additional_costs or any(
                field is not None for field in (
                    self.ability_id, self.line_index, self.oracle_line, self.cost_text,
                    self.mana_cost, self.counter_count, self.exile_count,
                )
            ):
                raise FixedCastLifecycleError("External Plot requires a designation without a printed price")
            return
        if type(self.schema_version) is int and self.schema_version == GRANTED_ESCAPE_LIFECYCLE_VERSION:
            if (self.kind is not FixedCastLifecycleKind.ESCAPE or type(self.exile_count) is not int
                    or self.exile_count != GRANTED_ESCAPE_EXILE_COUNT or self.additional_costs
                    or any(field is not None for field in (
                        self.ability_id, self.line_index, self.oracle_line, self.cost_text,
                        self.mana_cost, self.counter_count,
                    ))):
                raise FixedCastLifecycleError("Granted Escape requires the printed spell price and three other cards")
            return
        if type(self.schema_version) is not int or self.schema_version not in {
            1,
            2,
            3,
            4,
            5,
            HYBRID_WARP_LIFECYCLE_VERSION, LIFE_MADNESS_VERSION,
        }:
            raise FixedCastLifecycleError(
                "Unsupported fixed cast-lifecycle schema version"
            )
        if type(self.ability_id) is not str or _ABILITY_ID.fullmatch(self.ability_id) is None:
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle ability ID must be abN"
            )
        if type(self.line_index) is not int or self.line_index < 0:
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle line index must be nonnegative"
            )
        if self.ability_id != f"ab{self.line_index + 1}":
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle ability ID does not match its source line"
            )
        if type(self.oracle_line) is not str or not self.oracle_line:
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle Oracle line is required"
            )
        if not isinstance(self.kind, FixedCastLifecycleKind):
            raise FixedCastLifecycleError(
                "Fixed cast lifecycle kind is unsupported"
            )
        if self.schema_version == LIFE_MADNESS_VERSION:
            from .madness import life_madness_cost
            match = life_madness_cost(self.oracle_line)
            if (not match or self.kind is not FixedCastLifecycleKind.MADNESS
                    or self.counter_count is not None or self.exile_count is not None
                    or self.additional_costs != (match[1],)):
                raise FixedCastLifecycleError("Life Madness requires its exact printed mana and life price")
            _validate_fixed_lifecycle_mana(self, match[0])
            return
        if self.schema_version == 5:
            from .rules.nonmana_buyback_costs import validate_nonmana_buyback_spec
            try:validate_nonmana_buyback_spec(self)
            except (ValueError,TypeError) as exc:raise FixedCastLifecycleError(str(exc)) from exc
            return
        if self.additional_costs:
            raise FixedCastLifecycleError('Legacy lifecycle variants cannot carry nonmana prices')
        if self.schema_version == HYBRID_WARP_LIFECYCLE_VERSION:
            printed = native_hybrid_warp_price(self.oracle_line)
            if (self.kind is not FixedCastLifecycleKind.WARP or printed is None
                    or self.cost_text != printed[0] or self.mana_cost is not None
                    or self.counter_count is not None or self.exile_count is not None):
                raise FixedCastLifecycleError("Hybrid Warp requires its original two-color symbol")
            return
        if self.kind is FixedCastLifecycleKind.MAYHEM:
            match = _MAYHEM.fullmatch(self.oracle_line.strip())
            if match is None or self.schema_version != 4 or self.counter_count is not None or self.exile_count is not None:
                raise FixedCastLifecycleError("Mayhem requires one closed fixed or bare lifecycle declaration")
            if match.group('cost') is None:
                if self.cost_text is not None or self.mana_cost is not None:
                    raise FixedCastLifecycleError("Bare Mayhem uses the printed cost")
            else:
                _validate_fixed_lifecycle_mana(self, match)
            return
        if self.kind in {
            FixedCastLifecycleKind.AFTERMATH,
            FixedCastLifecycleKind.ESCAPE,
            FixedCastLifecycleKind.FORETELL,
            FixedCastLifecycleKind.JUMP_START,
            FixedCastLifecycleKind.PLOT,
            FixedCastLifecycleKind.REBOUND,
        }:
            _validate_fixed_zone_cast_spec(self)
            return
        if self.kind is FixedCastLifecycleKind.RETRACE:
            if _RETRACE.fullmatch(self.oracle_line.strip()) is None:
                raise FixedCastLifecycleError(
                    "Retrace Oracle line is outside the closed grammar"
                )
            if (
                self.cost_text is not None
                or self.mana_cost is not None
                or self.counter_count is not None
                or self.exile_count is not None
                or self.schema_version != 1
            ):
                raise FixedCastLifecycleError(
                    "Retrace uses the printed cost and has no fixed mana field"
                )
            return
        if self.kind is FixedCastLifecycleKind.SUSPEND:
            match = _SUSPEND.fullmatch(self.oracle_line.strip())
            if (
                match is None
                or self.schema_version != 2
                or type(self.counter_count) is not int
                or self.counter_count <= 0
                or int(match.group("count")) != self.counter_count
                or self.exile_count is not None
            ):
                raise FixedCastLifecycleError(
                    "Suspend requires a positive fixed counter count"
                )
        else:
            match = _FIXED_LIFECYCLE.fullmatch(self.oracle_line.strip())
        if (
            match is None
            or (
                self.kind is not FixedCastLifecycleKind.SUSPEND
                and match.group("mechanic").casefold() != self.kind.value
            )
        ):
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle Oracle line does not match its kind"
            )
        if (
            self.kind is not FixedCastLifecycleKind.SUSPEND
            and (
                self.counter_count is not None
                or self.exile_count is not None
                or self.schema_version != 1
            )
        ):
            raise FixedCastLifecycleError(
                "Only Suspend carries a counter count"
            )
        _validate_fixed_lifecycle_mana(self, match)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode()).hexdigest()

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "FixedCastLifecycleSpec":
        if isinstance(value, Mapping) and value.get("schema_version") == EXTERNAL_PLOT_LIFECYCLE_VERSION:
            if (set(value) != {"schema_version", "kind"} or type(value["schema_version"]) is not int
                    or value["kind"] != FixedCastLifecycleKind.PLOT.value):
                raise FixedCastLifecycleError("External Plot has a closed designation-only receipt")
            return externally_plotted_cast_spec()
        if isinstance(value, Mapping) and value.get("schema_version") == GRANTED_ESCAPE_LIFECYCLE_VERSION:
            if (set(value) != {"schema_version", "kind", "exile_count"}
                    or type(value["schema_version"]) is not int or value["kind"] != FixedCastLifecycleKind.ESCAPE.value):
                raise FixedCastLifecycleError("Granted Escape has a closed printed-price receipt")
            return cls(None, None, None, FixedCastLifecycleKind.ESCAPE, None, None,
                       exile_count=value["exile_count"], schema_version=value["schema_version"])
        legacy = {
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "kind",
            "cost_text",
            "mana_cost",
        }
        current = legacy | {"counter_count"}
        staged = current | {"exile_count"}
        nonmana = staged | {"additional_costs"}
        if not isinstance(value, Mapping) or set(value) not in {
            frozenset(legacy),
            frozenset(current),
            frozenset(staged),
            frozenset(nonmana),
        }:
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle descriptors have a closed schema"
            )
        raw_mana = value["mana_cost"]
        raw_additional = value.get('additional_costs', ())
        if ('additional_costs' in value and (type(value['schema_version']) is not int or value['schema_version'] not in (5, LIFE_MADNESS_VERSION))
                or not isinstance(raw_additional,(list,tuple)) or any(not isinstance(cost,Mapping) for cost in raw_additional)):
            raise FixedCastLifecycleError('Nonmana lifecycle price arrays require their closed typed schema')
        if raw_mana is not None and not isinstance(raw_mana, Mapping):
            raise FixedCastLifecycleError(
                "Fixed cast-lifecycle mana cost must be an object or null"
            )
        try:
            kind = FixedCastLifecycleKind(value["kind"])
        except (TypeError, ValueError) as exc:
            raise FixedCastLifecycleError(
                "Fixed cast lifecycle kind is unsupported"
            ) from exc
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            kind=kind,
            cost_text=value["cost_text"],
            mana_cost=(FrozenMap(raw_mana) if raw_mana is not None else None),
            counter_count=value.get("counter_count"),
            exile_count=value.get("exile_count"),
            schema_version=value["schema_version"],
            additional_costs=tuple(FrozenMap(cost) for cost in raw_additional),
        )

    def to_dict(self) -> dict[str, Any]:
        if self.schema_version == EXTERNAL_PLOT_LIFECYCLE_VERSION:
            return {"schema_version": self.schema_version, "kind": self.kind.value}
        if self.schema_version == GRANTED_ESCAPE_LIFECYCLE_VERSION:
            return {"schema_version": self.schema_version, "kind": self.kind.value, "exile_count": self.exile_count}
        value = {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "kind": self.kind.value,
            "cost_text": self.cost_text,
            "mana_cost": (
                thaw_value(self.mana_cost)
                if self.mana_cost is not None
                else None
            ),
        }
        if self.schema_version >= 2:
            value["counter_count"] = self.counter_count
        if self.schema_version in {3, 4, 5, LIFE_MADNESS_VERSION}:
            value["exile_count"] = self.exile_count
        if self.schema_version in (5, LIFE_MADNESS_VERSION):
            value['additional_costs'] = [thaw_value(cost) for cost in self.additional_costs]
        return value

    def hybrid_warp_colors(self) -> tuple[str, ...]:
        if self.schema_version != HYBRID_WARP_LIFECYCLE_VERSION:
            return ()
        _, colors = native_hybrid_warp_price(self.oracle_line)
        return tuple(colors)

    def fixed_cost_options(self) -> tuple[dict[str, Any], ...]:
        colors = self.hybrid_warp_colors()
        if colors:
            return tuple(self.fixed_cost_option(hybrid_color=color) for color in colors)
        return (self.fixed_cost_option(),)

    def fixed_cost_option(self, *, hybrid_color: str | None = None) -> dict[str, Any]:
        external_plot = self.schema_version == EXTERNAL_PLOT_LIFECYCLE_VERSION
        hybrid = self.schema_version == HYBRID_WARP_LIFECYCLE_VERSION
        if hybrid and hybrid_color not in self.hybrid_warp_colors():
            raise FixedCastLifecycleError("Hybrid Warp requires a color from its original symbol")
        if not hybrid and hybrid_color is not None:
            raise FixedCastLifecycleError("A fixed lifecycle does not take a hybrid color")
        if self.schema_version == GRANTED_ESCAPE_LIFECYCLE_VERSION:
            raise FixedCastLifecycleError("Granted Escape uses the current selected spell's printed price")
        if self.kind in {
            FixedCastLifecycleKind.AFTERMATH,
            FixedCastLifecycleKind.RETRACE,
            FixedCastLifecycleKind.SUSPEND,
            FixedCastLifecycleKind.JUMP_START,
            FixedCastLifecycleKind.REBOUND,
        } or (self.mana_cost is None and not (external_plot or hybrid)):
            raise FixedCastLifecycleError(
                "This lifecycle does not define a fixed-mana cast option"
            )
        option = {
            "id": self.kind.value,
            "kind": (
                "optional_additional"
                if self.kind is FixedCastLifecycleKind.BUYBACK
                else "alternate"
            ),
            "label": "Plot" if external_plot else f"{self.kind.value.title()} {self.cost_text}",
            "requirements": (
                {field: 0 for field in _MANA_FIELDS}
                if self.kind is FixedCastLifecycleKind.PLOT
                else thaw_value(self.mana_cost)
            ),
            FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: self.to_dict(),
            "fixed_cast_lifecycle_fingerprint": self.fingerprint,
        }
        if self.kind is FixedCastLifecycleKind.WARP:
            option["source_zone"] = "hand"
            if hybrid:
                option["id"] = f"warp:{hybrid_color}"
                option["label"] += f" — {hybrid_color}"
                option["requirements"] = {field: int(field == hybrid_color) for field in _MANA_FIELDS}
        if self.kind in {
            FixedCastLifecycleKind.FORETELL,
            FixedCastLifecycleKind.PLOT,
        }:
            option["source_zone"] = "exile"
        if self.kind is FixedCastLifecycleKind.ESCAPE:
            option["source_zone"] = "graveyard"
            option["_additional_option_costs"] = [
                escape_other_card_cost_descriptor(self.exile_count or 0)
            ]
        if self.kind is FixedCastLifecycleKind.SNEAK:
            option["_additional_option_costs"] = [
                combat_return_cost_descriptor(unblocked_attacker=True)
            ]
        if self.kind is FixedCastLifecycleKind.WEB_SLINGING:
            option["_additional_option_costs"] = [
                combat_return_cost_descriptor(tapped=True)
            ]
        if self.kind in {
            FixedCastLifecycleKind.BLITZ,
            FixedCastLifecycleKind.DASH,
            FixedCastLifecycleKind.ESCAPE,
            FixedCastLifecycleKind.FORETELL,
            FixedCastLifecycleKind.MADNESS,
            FixedCastLifecycleKind.PLOT,
            FixedCastLifecycleKind.WARP,
            FixedCastLifecycleKind.SNEAK,
            FixedCastLifecycleKind.WEB_SLINGING,
        }:
            option["x_value_policy"] = "zero"
        if self.kind is FixedCastLifecycleKind.MADNESS:
            option["source_zone"] = "exile"
        if self.kind is FixedCastLifecycleKind.MAYHEM:
            option["source_zone"] = "graveyard"
            option["x_value_policy"] = "zero"
        if self.schema_version == LIFE_MADNESS_VERSION:
            option["label"] += f", Pay {self.additional_costs[0]['amount']} life"
        if self.schema_version in (5, LIFE_MADNESS_VERSION):
            option['_additional_option_costs'] = [thaw_value(cost) for cost in self.additional_costs]
        return option

    def printed_zone_cost_option(
        self,
        base_option: Mapping[str, Any],
    ) -> dict[str, Any]:
        if self.kind not in {
            FixedCastLifecycleKind.AFTERMATH,
            FixedCastLifecycleKind.JUMP_START,
            FixedCastLifecycleKind.RETRACE,
            FixedCastLifecycleKind.MAYHEM,
        }:
            raise FixedCastLifecycleError(
                "This lifecycle does not decorate a printed cost"
            )
        if self.kind is FixedCastLifecycleKind.MAYHEM and self.mana_cost is not None:
            raise FixedCastLifecycleError("Fixed Mayhem cannot decorate a printed cost")
        option = copy.deepcopy(dict(base_option))
        base_id = str(option.get("id") or "normal")
        option.update(
            {
                "id": (
                    self.kind.value
                    if base_id == "normal"
                    else f"{self.kind.value}:{base_id}"
                ),
                "kind": "zone_cast",
                "label": self.kind.value.title(),
                "base_cost_option": base_id,
                FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: self.to_dict(),
                "fixed_cast_lifecycle_fingerprint": self.fingerprint,
                "source_zone": "graveyard",
                "_additional_option_costs": [] if self.kind in {FixedCastLifecycleKind.MAYHEM,FixedCastLifecycleKind.AFTERMATH} else [
                    retrace_land_discard_cost_descriptor()
                    if self.kind is FixedCastLifecycleKind.RETRACE
                    else jump_start_discard_cost_descriptor()
                ],
            }
        )
        return option

    def retrace_cost_option(
        self,
        base_option: Mapping[str, Any],
    ) -> dict[str, Any]:
        if self.kind is not FixedCastLifecycleKind.RETRACE:
            raise FixedCastLifecycleError(
                "Only Retrace decorates a printed cost option"
            )
        return self.printed_zone_cost_option(base_option)


def externally_plotted_cast_spec() -> FixedCastLifecycleSpec:
    """The shared later-turn Plot cast without a hand-staging ability."""
    return FixedCastLifecycleSpec(
        None, None, None, FixedCastLifecycleKind.PLOT, None, None, schema_version=EXTERNAL_PLOT_LIFECYCLE_VERSION,
    )


def _fixed_count(value: str) -> int | None:
    normalized = value.casefold()
    if normalized.isdecimal():
        return int(normalized)
    return _FIXED_COUNTS.get(normalized)


def compile_fixed_cast_lifecycle(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> FixedCastLifecycleSpec | None:
    """Compile a fixed-mana public lifecycle or ordinary Retrace."""

    normalized = " ".join(material_line.strip().split())
    if normalized[:5].casefold() == "warp " and (hybrid := native_hybrid_warp_price(normalized)):
        return FixedCastLifecycleSpec(
            ability_id=f"ab{line_index + 1}", line_index=line_index, oracle_line=oracle_line,
            kind=FixedCastLifecycleKind.WARP, cost_text=hybrid[0], mana_cost=None,
            schema_version=HYBRID_WARP_LIFECYCLE_VERSION,
        )
    mayhem = _MAYHEM.fullmatch(normalized)
    if mayhem is not None:
        cost = mayhem.group('cost')
        mana_cost = None
        if cost is not None:
            mana, complex_symbols = mana_cost_to_vector(cost.upper())
            if complex_symbols:
                return None
            mana_cost = FrozenMap(mana)
        return FixedCastLifecycleSpec(
            ability_id=f'ab{line_index + 1}', line_index=line_index, oracle_line=oracle_line,
            kind=FixedCastLifecycleKind.MAYHEM, cost_text=cost.upper() if cost is not None else None,
            mana_cost=mana_cost, schema_version=4,
        )
    for pattern, kind in (
        (_FORETELL, FixedCastLifecycleKind.FORETELL),
        (_PLOT, FixedCastLifecycleKind.PLOT),
        (_ESCAPE, FixedCastLifecycleKind.ESCAPE),
    ):
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        cost_text = match.group("cost").upper()
        mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
        if complex_symbols:
            return None
        return FixedCastLifecycleSpec(
            ability_id=f"ab{line_index + 1}",
            line_index=line_index,
            oracle_line=oracle_line,
            kind=kind,
            cost_text=cost_text,
            mana_cost=FrozenMap(mana_cost),
            exile_count=(
                _fixed_count(match.group("count"))
                if kind is FixedCastLifecycleKind.ESCAPE
                else None
            ),
            schema_version=3,
        )
    for pattern, kind in (
        (_AFTERMATH, FixedCastLifecycleKind.AFTERMATH),
        (_JUMP_START, FixedCastLifecycleKind.JUMP_START),
        (_REBOUND, FixedCastLifecycleKind.REBOUND),
    ):
        if pattern.fullmatch(normalized) is not None:
            return FixedCastLifecycleSpec(
                ability_id=f"ab{line_index + 1}",
                line_index=line_index,
                oracle_line=oracle_line,
                kind=kind,
                cost_text=None,
                mana_cost=None,
                schema_version=3,
            )
    suspended = _SUSPEND.fullmatch(normalized)
    if suspended is not None:
        cost_text = suspended.group("cost").upper()
        mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
        if complex_symbols:
            return None
        return FixedCastLifecycleSpec(
            ability_id=f"ab{line_index + 1}",
            line_index=line_index,
            oracle_line=oracle_line,
            kind=FixedCastLifecycleKind.SUSPEND,
            cost_text=cost_text,
            mana_cost=FrozenMap(mana_cost),
            counter_count=int(suspended.group("count")),
            schema_version=2,
        )
    fixed = _FIXED_LIFECYCLE.fullmatch(normalized)
    if fixed is not None:
        cost_text = fixed.group("cost").upper()
        mana_cost, complex_symbols = mana_cost_to_vector(cost_text)
        if complex_symbols:
            return None
        return FixedCastLifecycleSpec(
            ability_id=f"ab{line_index + 1}",
            line_index=line_index,
            oracle_line=oracle_line,
            kind=FixedCastLifecycleKind(
                fixed.group("mechanic").casefold()
            ),
            cost_text=cost_text,
            mana_cost=FrozenMap(mana_cost),
        )
    if _RETRACE.fullmatch(normalized) is not None:
        return FixedCastLifecycleSpec(
            ability_id=f"ab{line_index + 1}",
            line_index=line_index,
            oracle_line=oracle_line,
            kind=FixedCastLifecycleKind.RETRACE,
            cost_text=None,
            mana_cost=None,
        )
    return None


def fixed_cast_lifecycle_handler_descriptor(
    spec: FixedCastLifecycleSpec,
) -> dict[str, Any]:
    return {
        "handler_id": FIXED_CAST_LIFECYCLE_HANDLER_ID,
        "schema_version": 1,
        "event": FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        "lifecycle": spec.to_dict(),
    }


def retrace_land_discard_cost_descriptor() -> dict[str, Any]:
    return FixedZoneChangeAdditionalCost(
        operation=DISCARD_ONE_COST,
        choice_field="discard_cards",
        predicate=ObjectQuerySpec(
            zones=("hand",),
            owner="$actor",
            types_all=("land",),
            known_to_actor=True,
        ),
    ).to_descriptor()


def jump_start_discard_cost_descriptor() -> dict[str, Any]:
    return FixedZoneChangeAdditionalCost(
        operation=DISCARD_ONE_COST,
        choice_field="discard_cards",
        predicate=ObjectQuerySpec(
            zones=("hand",),
            owner="$actor",
            known_to_actor=True,
        ),
    ).to_descriptor()


def escape_other_card_cost_descriptor(count: int) -> dict[str, Any]:
    return FixedZoneChangeAdditionalCost(
        operation=EXILE_ONE_FROM_GRAVEYARD_COST,
        choice_field="exile_cards",
        predicate=ObjectQuerySpec(
            zones=("graveyard",),
            owner="$actor",
            known_to_actor=True,
        ),
        count=count,
    ).to_descriptor()


def combat_return_cost_descriptor(
    *,
    tapped: bool | None = None,
    unblocked_attacker: bool = False,
) -> dict[str, Any]:
    """Return the closed public creature-return cost for Sneak/Web-slinging."""

    return FixedZoneChangeAdditionalCost(
        operation=RETURN_ONE_TO_OWNER_HAND_COST,
        choice_field="return_cards",
        predicate=ObjectQuerySpec(
            zones=("battlefield",),
            controller="$actor",
            types_all=("creature",),
            tapped=tapped,
            state_predicate=(
                PermanentStatePredicateSpec(attacking=True)
                if unblocked_attacker
                else None
            ),
            known_to_actor=True,
        ),
        unblocked_attacker=unblocked_attacker,
        schema_version=2,
    ).to_descriptor()


@dataclass(frozen=True, slots=True)
class FixedZoneCastDesignation:
    """One identity-pinned Foretell or Plot designation in exile."""

    lifecycle: FixedCastLifecycleSpec | None
    logical_object_id: str
    created_turn_sequence: int
    schema_version: int = 1

    @property
    def kind(self) -> FixedCastLifecycleKind:
        # Version 2 records an effect designation with no granted price.
        return FixedCastLifecycleKind.FORETELL if self.lifecycle is None else self.lifecycle.kind

    def __post_init__(self) -> None:
        expected_version = 2 if self.lifecycle is None else 1
        if type(self.schema_version) is not int or self.schema_version != expected_version:
            raise FixedCastLifecycleError(
                "Fixed zone-cast designation version is unsupported"
            )
        if self.kind not in {
            FixedCastLifecycleKind.FORETELL,
            FixedCastLifecycleKind.PLOT,
        }:
            raise FixedCastLifecycleError(
                "Only Foretell or Plot may create a staged designation"
            )
        if type(self.logical_object_id) is not str or not self.logical_object_id:
            raise FixedCastLifecycleError(
                "Fixed zone-cast designation requires a logical object"
            )
        if (
            type(self.created_turn_sequence) is not int
            or self.created_turn_sequence < 0
        ):
            raise FixedCastLifecycleError(
                "Fixed zone-cast designation requires a turn sequence"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "lifecycle": self.lifecycle.to_dict() if self.lifecycle is not None else None,
            "logical_object_id": self.logical_object_id,
            "created_turn_sequence": self.created_turn_sequence,
        }

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "FixedZoneCastDesignation":
        expected = {
            "schema_version",
            "lifecycle",
            "logical_object_id",
            "created_turn_sequence",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise FixedCastLifecycleError(
                "Fixed zone-cast designation fields are closed"
            )
        lifecycle = value["lifecycle"]
        if lifecycle is not None and not isinstance(lifecycle, Mapping):
            raise FixedCastLifecycleError(
                "Fixed zone-cast designation lifecycle is malformed"
            )
        return cls(
            schema_version=value["schema_version"],
            lifecycle=FixedCastLifecycleSpec.from_dict(lifecycle) if lifecycle is not None else None,
            logical_object_id=value["logical_object_id"],
            created_turn_sequence=value["created_turn_sequence"],
        )


def current_fixed_zone_cast_designation(card: CardInstance) -> FixedZoneCastDesignation | None:
    """Read the current exile designation, including during the turn it was created."""
    raw = card.annotations.get(FIXED_ZONE_CAST_DESIGNATION_FIELD)
    if not isinstance(raw, Mapping):
        return None
    try:
        designation = FixedZoneCastDesignation.from_dict(raw)
    except (FixedCastLifecycleError, TypeError, ValueError):
        return None
    if (
        card.zone != "exile"
        or card.object_kind != "card"
        or designation.logical_object_id != card.logical_object_id
        or (
            designation.kind is FixedCastLifecycleKind.FORETELL
            and (not card.face_down or card.known_to != [card.owner])
        )
        or (
            designation.kind is FixedCastLifecycleKind.PLOT
            and card.face_down
        )
    ):
        return None
    return designation


def current_foretell(card: CardInstance) -> FixedZoneCastDesignation | None:
    """A current foretell designation need not grant a price."""
    designation = current_fixed_zone_cast_designation(card)
    if designation is not None and designation.kind is FixedCastLifecycleKind.FORETELL:
        return designation
    return None


def was_foretold(item: StackItem) -> bool:
    """Only the original spell can use the pre-move history marker."""
    return (
        item.kind == "spell" and item.card_object_id is not None
        and item.context.get("was_foretold") is True
    )


def eligible_zone_designation(
    state: Any,
    card: CardInstance,
    *,
    actor: str,
) -> FixedZoneCastDesignation | None:
    designation = current_fixed_zone_cast_designation(card)
    if (designation is None or card.owner != actor
            or state.turn_sequence <= designation.created_turn_sequence):
        return None
    return designation


def fixed_zone_cast_designation(
    state: Any, card: CardInstance, *, actor: str,
) -> FixedZoneCastDesignation | None:
    designation = eligible_zone_designation(state, card, actor=actor)
    return designation if designation and designation.lifecycle is not None else None


def fixed_zone_cast_timing_is_legal(
    state: Any,
    designation: FixedZoneCastDesignation,
    *,
    actor: str,
) -> bool:
    if designation.lifecycle is None:
        return False
    if designation.kind is not FixedCastLifecycleKind.PLOT:
        return True
    return bool(
        state.active_player == actor
        and (state.phase, state.step)
        in {("precombat_main", "main"), ("postcombat_main", "main")}
        and not state.stack
    )


class FixedCastLifecycleHost(Protocol):
    state: Any
    seats: Sequence[str]
    semantics: Any

    def move_card(self, object_id: str, zone: str, **kwargs: Any) -> Any: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...


def fixed_cast_lifecycle_resolution_destination(
    item: StackItem,
    destination: str | None,
    *,
    replacement_prepared: bool = False,
) -> str | None:
    """Apply lifecycle destinations that are not replacement choices."""

    from .adventure import adventure_resolution_destination
    from .rules.casting.beam_me_up import beam_me_up_leave_stack_destination
    from .omen import omen_resolution_destination

    destination = beam_me_up_leave_stack_destination(
        item,
        omen_resolution_destination(item, adventure_resolution_destination(item, destination)),
    )
    raw = item.context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        return destination
    spec = FixedCastLifecycleSpec.from_dict(raw)
    if spec.kind in {FixedCastLifecycleKind.JUMP_START,FixedCastLifecycleKind.AFTERMATH}:
        return "exile"
    if (
        spec.kind is FixedCastLifecycleKind.BUYBACK
        # The prepared event must be committed against its original request.
        # A second redirect here would invalidate even a successful choice.
        and not replacement_prepared
        and destination in {None, "graveyard"}
    ):
        return "hand"
    return destination


def fixed_cast_lifecycle_stack_fields(
    selected_option: Mapping[str, Any],
    destination: str | None,
    *,
    rebound: FixedCastLifecycleSpec | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Return the initial destination and immutable stack lifecycle context."""

    from .semantic_runtime.battlefield_blitz import GRANTED_BLITZ_FIELD

    if GRANTED_BLITZ_FIELD in selected_option:
        from dataclasses import asdict
        from .rules.casting.blitz import GrantedBlitzPrice

        return destination, {GRANTED_BLITZ_FIELD: asdict(GrantedBlitzPrice.from_dict(selected_option[GRANTED_BLITZ_FIELD]))}
    raw = selected_option.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        if rebound is None:
            return destination, {}
        if rebound.kind is not FixedCastLifecycleKind.REBOUND:
            raise FixedCastLifecycleError(
                "Intrinsic stack lifecycle is not Rebound"
            )
        return destination, {
            FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: rebound.to_dict(),
            "rebound_from_hand": True,
        }
    spec = FixedCastLifecycleSpec.from_dict(raw)
    if (
        spec.kind is FixedCastLifecycleKind.BUYBACK
        and destination == "graveyard"
    ):
        destination = "hand"
    return destination, {
        FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: spec.to_dict()
    }


def fixed_cast_lifecycle_replacement_effect_id(
    kind: FixedCastLifecycleKind,
    logical_object_id: str,
) -> str:
    if kind not in {
        FixedCastLifecycleKind.AFTERMATH,
        FixedCastLifecycleKind.JUMP_START,
        FixedCastLifecycleKind.REBOUND,
    }:
        raise FixedCastLifecycleError(
            "This cast lifecycle has no stack replacement identity"
        )
    if type(logical_object_id) is not str or not logical_object_id:
        raise FixedCastLifecycleError(
            "A cast-lifecycle replacement requires a logical object"
        )
    return f"rule:{kind.value}:{logical_object_id}"


def fixed_cast_lifecycle_stack_replacement(
    card: CardInstance | None,
) -> ReplacementEffect | None:
    """Return a represented lifecycle's stack-zone replacement."""

    if (
        not isinstance(card, CardInstance)
        or card.zone != "stack"
        or card.object_kind != "card"
    ):
        return None
    raw = card.annotations.get(FIXED_CAST_LIFECYCLE_STACK_ANNOTATION)
    if not isinstance(raw, Mapping):
        return None
    try:
        spec = FixedCastLifecycleSpec.from_dict(raw)
    except (FixedCastLifecycleError, TypeError, ValueError):
        return None
    if spec.kind not in {
        FixedCastLifecycleKind.AFTERMATH,
        FixedCastLifecycleKind.JUMP_START,
        FixedCastLifecycleKind.REBOUND,
    }:
        return None
    rebound = spec.kind is FixedCastLifecycleKind.REBOUND
    return ReplacementEffect(
        effect_id=fixed_cast_lifecycle_replacement_effect_id(
            spec.kind,
            card.logical_object_id,
        ),
        source_id=card.ref,
        event_kind="zone.change",
        replacement_class=(
            ReplacementClass.OTHER
            if rebound
            else ReplacementClass.SELF_REPLACEMENT
        ),
        conditions={
            "origin": {"eq": "stack"},
            "destination": (
                {"eq": "graveyard"}
                if rebound
                else {"not_in": ["exile"]}
            ),
            "object_ref": {"eq": card.ref},
            "logical_object_id": {"eq": card.logical_object_id},
            **(
                {
                    "transition_kind": {
                        "eq": ZoneTransitionKind.ORDINARY.value
                    }
                }
                if rebound
                else {}
            ),
        },
        operations=(SetField("destination", "exile"),),
        label=(
            f"{card.ref}: exile the resolving spell with Rebound"
            if rebound
            else f"{card.ref}: exile the {spec.kind.value} spell instead"
        ),
    )


def fixed_cast_lifecycle_subject_replacements(
    cards: Mapping[str, CardInstance],
    object_ids: Sequence[str],
) -> tuple[ReplacementEffect, ...]:
    from .rules.casting.beam_me_up import beam_me_up_stack_replacement

    replacements: list[ReplacementEffect] = []
    for object_id in object_ids:
        card = cards.get(object_id)
        beam_replacement = beam_me_up_stack_replacement(card)
        if beam_replacement is not None:
            replacements.append(beam_replacement)
        replacement = fixed_cast_lifecycle_stack_replacement(card)
        if replacement is not None:
            replacements.append(replacement)
    return tuple(replacements)


def _grant_lifecycle_haste(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
    duration: ContinuousEffectDuration | None = None,
) -> None:
    normalized_zone_object_keyword("Haste")
    commit_zone_object_keyword_grant(
        host,
        card=card,
        source=ResolutionEffectSource(
            stack_ref=item.ref,
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            card_ref=card.ref,
        ),
        keyword="Haste",
        **({"duration": duration} if duration is not None else {}),
    )


def _complete_rebound_resolution(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
    spec: FixedCastLifecycleSpec,
    resolved_logical_object_id: str | None,
    applied_replacement_effect_ids: Sequence[str],
) -> None:
    applied = bool(
        resolved_logical_object_id
        and fixed_cast_lifecycle_replacement_effect_id(
            spec.kind, resolved_logical_object_id
        )
        in applied_replacement_effect_ids
    )
    if not (
        item.context.get("rebound_from_hand") is True
        and applied
        and card.zone == "exile"
        and card.object_kind == "card"
    ):
        return
    # The replacement belonged to the spell. The exiled card is a
    # different incarnation, tracked separately for the optional recast.
    from .trigger_processing import DelayedTriggerOrigin

    origin = DelayedTriggerOrigin("replacement", item.controller, card.object_id, resolved_logical_object_id)
    schedule_delayed_trigger(
        host,
        controller=origin.controller,
        label=f"{card.printed_name} — cast from Rebound",
        event_kind="step.begin",
        condition={
            "phase": "beginning",
            "step": "upkeep",
            "player": item.controller,
        },
        stack_template={
            "label": f"{card.printed_name} — cast from Rebound",
            "semantic_key": REBOUND_CAST_SEMANTIC_KEY,
            "context": {
                "source_logical_object_id": origin.logical_id,
                "rebound_exile_identity": card.logical_object_id,
                "rebound_spec": spec.to_dict(),
            },
        },
        source_object_id=card.object_id,
        referred_object_ids=(card.object_id,),
        once=True,
    )


def _complete_sneak_resolution(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
) -> None:
    if card.zone != "battlefield" or card.object_kind != "card":
        return
    raw_contexts = item.context.get("fixed_cast_lifecycle_cost_objects")
    contexts = raw_contexts if isinstance(raw_contexts, list) else []
    context = contexts[0] if len(contexts) == 1 else None
    target = (
        context.get("attack_target_context")
        if isinstance(context, Mapping)
        else None
    )
    if not isinstance(target, Mapping) or host.state.combat is None:
        raise FixedCastLifecycleError(
            "Sneak resolution requires its paid attack recipient"
        )
    from .combat_relationship_state import AttackDeclarationAssignment
    from .rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry

    # Validate the paid assignment, but refresh the defender at entry. An
    # earlier incarnation no longer qualifies and unrelated bands must survive.
    paid = AttackDeclarationAssignment(
        attacker_object_id=card.object_id,
        target=target.get("target"),
        target_kind=target.get("kind"),
        defending_player=target.get("defending_player"),
        target_logical_object_id=target.get("logical_object_id"),
    )
    if card.controller == item.controller:
        commit_attacking_entry(host, card, AttackingEntryRecipient(paid.target, paid.target_logical_object_id))


def _complete_blitz_resolution(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
    spec: FixedCastLifecycleSpec | None,
    schedule_cleanup: bool = True,
) -> None:
    if spec is None:
        from .rules.casting.blitz import grant_paid_battlefield_blitz

        ability_key = grant_paid_battlefield_blitz(host, item, card)
    else:
        _grant_lifecycle_haste(host, item=item, card=card)
        ability_key = _intrinsic_blitz_ability_key(host, card, spec)
    card.annotations["fixed_blitz_designation"] = {
        "schema_version": 3 if spec is None else 2,
        "logical_object_id": card.logical_object_id,
        "controller": item.controller,
        "ability_semantic_key": ability_key,
    }
    if not schedule_cleanup:
        return
    schedule_delayed_trigger(
        host,
        controller=item.controller,
        label=f"Sacrifice {card.ref} at the next end step",
        event_kind="step.begin",
        condition={"phase": "ending", "step": "end_step"},
        stack_template={
            "label": f"Blitz — sacrifice {card.ref}",
            "context": {
                "dynamic_effects": [
                    {
                        "op": "move_if_in_zone",
                        "card": card.ref,
                        "from": "battlefield",
                        "destination": "graveyard",
                        "transition_kind": "sacrifice",
                        "expected_zone_change_counter": card.zone_change_counter,
                        "expected_object_identity": card.logical_object_id,
                        "required_controller": item.controller,
                    }
                ]
            },
        },
        source_object_id=card.object_id,
        referred_object_ids=(card.object_id,),
        once=True,
    )


def _intrinsic_blitz_ability_key(host, card, spec):
    registered_programs = tuple(
        host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(card),
            active_zone="all",
            event=FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
        )
    )
    ability_programs: list[Any] = []
    for program in registered_programs:
        if CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage:
            continue
        for descriptor in program.handlers:
            raw_lifecycle = descriptor.get("lifecycle")
            if (
                descriptor.get("handler_id")
                != FIXED_CAST_LIFECYCLE_HANDLER_ID
                or not isinstance(raw_lifecycle, Mapping)
            ):
                continue
            owned_spec = FixedCastLifecycleSpec.from_dict(raw_lifecycle)
            if (
                owned_spec.kind is spec.kind
                and owned_spec.ability_id == spec.ability_id
            ):
                ability_programs.append(program)
                break
    if len(ability_programs) != 1:
        raise FixedCastLifecycleError(
            "Blitz resolution requires one current typed ability owner"
        )
    return ability_programs[0].key


def warp_exile_grant(card: CardInstance, turn_sequence: int) -> TemporaryCastPermissionGrant:
    return TemporaryCastPermissionGrant(
        player=card.owner,
        duration=ImpulseAccessDuration.UNTIL_USED,
        not_before_turn_sequence=turn_sequence + 1,
        without_mana_cost=False,
        source=f"warp:{card.logical_object_id}",
    )


def is_warped_in_exile(card: CardInstance) -> bool:
    return (card.zone == "exile" and card.object_kind == "card"
            and card.annotations.get("warped_exile_identity") == card.logical_object_id)


def _complete_dash_or_warp_resolution(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
    spec: FixedCastLifecycleSpec,
) -> None:
    if spec.kind is FixedCastLifecycleKind.DASH:
        _grant_lifecycle_haste(host, item=item, card=card)
    destination = "hand" if spec.kind is FixedCastLifecycleKind.DASH else "exile"
    move_effect = {
        "op": "move_if_in_zone",
        "card": card.ref,
        "from": "battlefield",
        "destination": destination,
        "expected_zone_change_counter": card.zone_change_counter,
        "expected_object_identity": card.logical_object_id,
    }
    if spec.kind is FixedCastLifecycleKind.WARP:
        # A trigger copy can have a different controller. Authenticate its
        # origin with the paid permanent incarnation, independently of actor.
        card.annotations["pending_warp_identity"] = card.logical_object_id
        move_effect["then_cast_permission"] = warp_exile_grant(
            card, host.state.turn_sequence,
        ).to_dict()
    schedule_delayed_trigger(
        host,
        controller=item.controller,
        label=(
            f"Return {card.ref} at the next end step"
            if destination == "hand"
            else f"Exile {card.ref} at the next end step"
        ),
        event_kind="step.begin",
        condition={"phase": "ending", "step": "end_step"},
        stack_template={
            "label": f"{spec.kind.value.title()} — move {card.ref} to {destination}",
            "context": {"dynamic_effects": [move_effect]},
        },
        source_object_id=card.object_id,
        referred_object_ids=(card.object_id,),
        once=True,
    )


def _validate_resolving_suspend_haste(item: StackItem, card: CardInstance, suspended: Mapping[str, Any]) -> None:
    if "grants_suspend" in suspended:
        from .rules.cast_spell_suspend import CastSuspendedExile

        marker = CastSuspendedExile.from_dict(suspended)
        if (not marker.grants_suspend or item.kind != "spell" or item.card_object_id != card.object_id
                or item.controller != card.owner or not marker.logical_object_id.startswith(card.object_id + "@")
                or marker.logical_object_id == card.logical_object_id):
            raise FixedCastLifecycleError("Suspend Haste lost its original granted exile incarnation")
        return
    spec = FixedCastLifecycleSpec.from_dict(suspended)
    if spec.kind is not FixedCastLifecycleKind.SUSPEND:
        raise FixedCastLifecycleError("Suspend Haste context has the wrong lifecycle")


def expire_granted_suspend_haste(item: StackItem) -> None:
    # CR 702.62a ends haste on the first control break regardless of
    # how the card acquired suspend. Returning control cannot restore it.
    item.context.pop(SUSPEND_HASTE_CONTEXT_FIELD, None)


def complete_fixed_cast_lifecycle_resolution(
    host: FixedCastLifecycleHost,
    *,
    item: StackItem,
    card: CardInstance,
    resolved_logical_object_id: str | None = None,
    applied_replacement_effect_ids: Sequence[str] = (),
    granted_blitz_cleanup: bool = False,
) -> None:
    """Apply the chosen lifecycle only after a stack object resolves."""

    from .semantic_runtime.battlefield_blitz import GRANTED_BLITZ_FIELD

    # CR 608.3g. Every entry-bound lifecycle uses the committed zone,
    # including granted Blitz. Rebound below instead checks exile.
    entered = card.zone == "battlefield" and card.object_kind == "card"
    if GRANTED_BLITZ_FIELD in item.context:
        if entered:
            _complete_blitz_resolution(host, item=item, card=card, spec=None, schedule_cleanup=granted_blitz_cleanup)
        return
    suspended = item.context.get(SUSPEND_HASTE_CONTEXT_FIELD)
    if isinstance(suspended, Mapping):
        _validate_resolving_suspend_haste(item, card, suspended)
        if card.zone == "battlefield" and card.object_kind == "card":
            _grant_lifecycle_haste(
                host,
                item=item,
                card=card,
                duration=ContinuousEffectDuration.UNTIL_CONTROL_CHANGE,
            )
        return
    raw = item.context.get(FIXED_CAST_LIFECYCLE_CONTEXT_FIELD)
    if not isinstance(raw, Mapping):
        return
    spec = FixedCastLifecycleSpec.from_dict(raw)
    if spec.kind is FixedCastLifecycleKind.REBOUND:
        _complete_rebound_resolution(
            host,
            item=item,
            card=card,
            spec=spec,
            resolved_logical_object_id=resolved_logical_object_id,
            applied_replacement_effect_ids=applied_replacement_effect_ids,
        )
        return
    if spec.kind is FixedCastLifecycleKind.SNEAK:
        _complete_sneak_resolution(host, item=item, card=card)
        return
    if spec.kind not in {
        FixedCastLifecycleKind.BLITZ,
        FixedCastLifecycleKind.DASH,
        FixedCastLifecycleKind.WARP,
    }:
        return
    if not entered:
        return
    if spec.kind is FixedCastLifecycleKind.BLITZ:
        _complete_blitz_resolution(host, item=item, card=card, spec=spec)
        return
    _complete_dash_or_warp_resolution(host, item=item, card=card, spec=spec)


__all__ = [
    "combat_return_cost_descriptor",
    "compile_fixed_cast_lifecycle",
    "complete_fixed_cast_lifecycle_resolution",
    "current_fixed_zone_cast_designation",
    "current_foretell",
    "was_foretold",
    "FixedCastLifecycleError",
    "FixedCastLifecycleHost",
    "FixedCastLifecycleKind",
    "FixedCastLifecycleSpec",
    "FixedZoneCastDesignation",
    "escape_other_card_cost_descriptor",
    "fixed_cast_lifecycle_stack_replacement",
    "fixed_cast_lifecycle_subject_replacements",
    "fixed_cast_lifecycle_handler_descriptor",
    "fixed_cast_lifecycle_resolution_destination",
    "fixed_cast_lifecycle_stack_fields",
    "fixed_cast_lifecycle_replacement_effect_id",
    "FIXED_CAST_LIFECYCLE_CAPABILITY_ID",
    "FIXED_ZONE_CAST_LIFECYCLE_CAPABILITY_ID",
    "FIXED_CAST_LIFECYCLE_CONTEXT_FIELD",
    "FIXED_CAST_LIFECYCLE_HANDLER_ID",
    "FIXED_CAST_LIFECYCLE_HANDLER_CAPABILITIES",
    "FIXED_CAST_LIFECYCLE_RUNTIME_EVENT",
    "FIXED_CAST_LIFECYCLE_STACK_ANNOTATION",
    "FIXED_ZONE_CAST_DESIGNATION_FIELD",
    "fixed_zone_cast_designation",
    "fixed_zone_cast_timing_is_legal",
    "jump_start_discard_cost_descriptor",
    "REBOUND_CAST_SEMANTIC_KEY",
    "REBOUND_EXILE_CAST_PRODUCER",
    "SUSPEND_HASTE_CONTEXT_FIELD",
    "retrace_land_discard_cost_descriptor",
]
