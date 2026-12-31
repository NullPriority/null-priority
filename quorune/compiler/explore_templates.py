from __future__ import annotations

"""Explore instructions, including ordered source actions and simultaneous sets."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping
from .effect_template_result import EffectTemplate


EXPLORE_MECHANIC_ID = "explore"
ORDERED_SOURCE_EXPLORE_TEMPLATE = "ordered-source-explore-pair-v1"


@dataclass(frozen=True, slots=True)
class ExploreEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    template_id: str
    effects: tuple[Mapping[str, Any], ...]
    target_schema: Mapping[str, Any] | None
    mechanics: tuple[str, ...]


def single_explore_effect_template(
    text: str,
    *,
    allow_source_pronoun: bool = False,
) -> ExploreEffectTemplate | None:
    """Lower one Explore action or an explicitly ordered pair on the same source.

    ``it explores`` is accepted only when the caller has already bound the
    pronoun to the source permanent through a closed trigger grammar.
    """

    normalized = " ".join(text.strip().split())
    repeated = allow_source_pronoun and normalized.casefold() == "it explores, then it explores again."
    if re.fullmatch(
        r"this (?:artifact|creature|enchantment|land|permanent) explores\.?",
        normalized,
        re.IGNORECASE,
    ) or (
        allow_source_pronoun
        and (repeated or re.fullmatch(r"it explores\.?", normalized, re.IGNORECASE))
    ):
        single = ExploreEffectTemplate(
            template_id="explore-source-permanent-once-v1",
            effects=(
                {
                    "op": EXPLORE_MECHANIC_ID,
                    "player": "$source.controller",
                    "card": "$source",
                },
            ),
            target_schema=None,
            mechanics=(EXPLORE_MECHANIC_ID,),
        )
        if not repeated:
            return single
        from .fixed_effect_clause_sequences import (
            FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, FixedEffectClauseSequenceTemplate,
        )

        # Each instruction must read the library after the preceding choice commits.
        sequence = FixedEffectClauseSequenceTemplate(
            component_template_ids=(single.template_id, single.template_id),
            _effects=(single.effects[0], dict(single.effects[0])),
            _target_schema=None,
            mechanic_ids=(FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC, *single.mechanics),
        )
        return ExploreEffectTemplate(
            ORDERED_SOURCE_EXPLORE_TEMPLATE, sequence.effects, sequence.target_schema, sequence.mechanic_ids,
        )
    if re.fullmatch(
        r"target creature you control explores\.?",
        normalized,
        re.IGNORECASE,
    ):
        return ExploreEffectTemplate(
            template_id="explore-target-controlled-creature-once-v1",
            effects=(
                {
                    "op": EXPLORE_MECHANIC_ID,
                    "player": "$target.controller.0",
                    "card": "$target.0",
                },
            ),
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "you",
                "count": 1,
            },
            mechanics=(
                EXPLORE_MECHANIC_ID,
                "cr-115-targets",
            ),
        )
    return None


def multi_explore_effect_template(
    text: str,
) -> ExploreEffectTemplate | None:
    """Lower closed simultaneous multi-permanent Explore instructions (CR 701.44d)."""
    normalized = " ".join(text.strip().split())
    if re.fullmatch(
        r"each (?P<noun>creature|permanent) you control explores\.?",
        normalized,
        re.IGNORECASE,
    ):
        noun = normalized.split()[1].casefold()
        return ExploreEffectTemplate(
            template_id=f"explore-each-controlled-{noun}-simultaneous-v1",
            effects=(
                {
                    "op": EXPLORE_MECHANIC_ID,
                    "scope": f"controlled_{noun}s",
                    "simultaneous": True,
                    "order": "apnap",
                },
            ),
            target_schema=None,
            mechanics=(EXPLORE_MECHANIC_ID, "cr-701-44d-apnap"),
        )
    if re.fullmatch(
        r"each (?P<noun>creature|permanent) explores\.?",
        normalized,
        re.IGNORECASE,
    ):
        noun = normalized.split()[1].casefold()
        return ExploreEffectTemplate(
            template_id=f"explore-each-{noun}-simultaneous-v1",
            effects=(
                {
                    "op": EXPLORE_MECHANIC_ID,
                    "scope": f"all_{noun}s",
                    "simultaneous": True,
                    "order": "apnap",
                },
            ),
            target_schema=None,
            mechanics=(EXPLORE_MECHANIC_ID, "cr-701-44d-apnap"),
        )
    target_match = re.fullmatch(
        r"(?P<up_to>up to )?two target creatures you control explore\.?",
        normalized,
        re.IGNORECASE,
    )
    if target_match is not None:
        optional_count = bool(target_match.group("up_to"))
        return ExploreEffectTemplate(
            template_id=(
                "explore-up-to-two-target-controlled-creatures-v1"
                if optional_count
                else "explore-two-target-controlled-creatures-v1"
            ),
            effects=(
                {
                    "op": EXPLORE_MECHANIC_ID,
                    "scope": "targets",
                    "simultaneous": True,
                    "order": "apnap",
                },
            ),
            target_schema={
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "controller_relation": "you",
                "count": 2,
                "min_count": 0 if optional_count else 2,
            },
            mechanics=(EXPLORE_MECHANIC_ID, "cr-115-targets", "cr-701-44d-apnap"),
        )
    return None


@dataclass(frozen=True, slots=True)
class ExploreExplorerEntry:
    """One permanent instructed to explore, keyed by its controller or last controller (CR 701.44c/d)."""

    object_id: str
    logical_object_id: str
    ref: str
    controller: str

    def __post_init__(self) -> None:
        for field_name in ("object_id", "logical_object_id", "ref", "controller"):
            value = getattr(self, field_name)
            if type(value) is not str or not value:
                raise ValueError(f"ExploreExplorerEntry requires non-empty {field_name}")

    def to_dict(self) -> dict[str, str]:
        return {
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "ref": self.ref,
            "controller": self.controller,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ExploreExplorerEntry:
        expected = {"object_id", "logical_object_id", "ref", "controller"}
        if not isinstance(raw, Mapping) or set(raw) != expected:
            raise ValueError("Malformed ExploreExplorerEntry snapshot")
        return cls(
            object_id=raw["object_id"],
            logical_object_id=raw["logical_object_id"],
            ref=raw["ref"],
            controller=raw["controller"],
        )


@dataclass(frozen=True, slots=True)
class SimultaneousExploreCoordinator:
    """CR 701.44d APNAP process-order decision coordinator for simultaneous Explore."""

    apnap_order: tuple[str, ...]
    remaining: tuple[ExploreExplorerEntry, ...]
    completed: tuple[ExploreExplorerEntry, ...] = ()

    def __post_init__(self) -> None:
        order = tuple(self.apnap_order)
        remaining = tuple(self.remaining)
        completed = tuple(self.completed)
        if not order or any(type(seat) is not str or not seat for seat in order) or len(set(order)) != len(order):
            raise ValueError("SimultaneousExploreCoordinator requires a unique non-empty apnap_order")
        if any(not isinstance(entry, ExploreExplorerEntry) for entry in (*remaining, *completed)):
            raise ValueError("SimultaneousExploreCoordinator requires ExploreExplorerEntry records")
        all_entries = (*remaining, *completed)
        all_refs = [entry.ref for entry in all_entries]
        if len(set(all_refs)) != len(all_refs):
            raise ValueError("SimultaneousExploreCoordinator requires unique explorer refs")
        all_object_ids = [entry.object_id for entry in all_entries]
        if len(set(all_object_ids)) != len(all_object_ids):
            raise ValueError("SimultaneousExploreCoordinator requires unique explorer object_ids")
        all_logical_ids = [entry.logical_object_id for entry in all_entries]
        if len(set(all_logical_ids)) != len(all_logical_ids):
            raise ValueError("SimultaneousExploreCoordinator requires unique explorer logical_object_ids")
        order_set = set(order)
        if any(entry.controller not in order_set for entry in all_entries):
            raise ValueError("Every explorer controller must appear in apnap_order")
        object.__setattr__(self, "apnap_order", order)
        object.__setattr__(self, "remaining", remaining)
        object.__setattr__(self, "completed", completed)

    @property
    def done(self) -> bool:
        return not self.remaining

    def current_chooser(self) -> str | None:
        remaining_controllers = {entry.controller for entry in self.remaining}
        for seat in self.apnap_order:
            if seat in remaining_controllers:
                return seat
        return None

    def legal_choices(self) -> tuple[ExploreExplorerEntry, ...]:
        chooser = self.current_chooser()
        if chooser is None:
            return ()
        return tuple(entry for entry in self.remaining if entry.controller == chooser)

    def choose_next(
        self,
        chooser: str,
        ref: str,
    ) -> tuple[SimultaneousExploreCoordinator, ExploreExplorerEntry]:
        expected = self.current_chooser()
        if expected is None:
            raise ValueError("No remaining permanents to explore")
        if chooser != expected:
            raise ValueError(f"Expected APNAP chooser {expected!r}, got {chooser!r}")
        selected = next(
            (entry for entry in self.remaining if entry.controller == chooser and entry.ref == ref),
            None,
        )
        if selected is None:
            raise ValueError(f"Explorer ref {ref!r} is not a legal choice for {chooser!r}")
        next_remaining = tuple(entry for entry in self.remaining if entry.ref != ref)
        next_coordinator = SimultaneousExploreCoordinator(
            apnap_order=self.apnap_order,
            remaining=next_remaining,
            completed=(*self.completed, selected),
        )
        return next_coordinator, selected

    def to_dict(self) -> dict[str, Any]:
        return {
            "apnap_order": list(self.apnap_order),
            "remaining": [entry.to_dict() for entry in self.remaining],
            "completed": [entry.to_dict() for entry in self.completed],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SimultaneousExploreCoordinator:
        if not isinstance(raw, Mapping) or set(raw) != {"apnap_order", "remaining", "completed"}:
            raise ValueError("Malformed SimultaneousExploreCoordinator snapshot")
        for field_name in ("apnap_order", "remaining", "completed"):
            if not isinstance(raw[field_name], (list, tuple)):
                raise ValueError(f"SimultaneousExploreCoordinator field {field_name} must be a list or tuple")
        return cls(
            apnap_order=tuple(raw["apnap_order"]),
            remaining=tuple(ExploreExplorerEntry.from_dict(item) for item in raw["remaining"]),
            completed=tuple(ExploreExplorerEntry.from_dict(item) for item in raw["completed"]),
        )


__all__ = [
    "EXPLORE_MECHANIC_ID",
    "ExploreEffectTemplate",
    "ExploreExplorerEntry",
    "multi_explore_effect_template",
    "SimultaneousExploreCoordinator",
    "single_explore_effect_template",
]
