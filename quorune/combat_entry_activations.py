from __future__ import annotations

"""Typed fixed Ninjutsu activation and midcombat-entry ownership."""

from dataclasses import dataclass
import re
from typing import Any, Mapping, Protocol, Sequence

from .abilities import ActivatedAbility, CostChoice
from .additional_cost_vocabulary import RETURN_ONE_TO_OWNER_HAND_COST
from .banding_model import ninjutsu_band_retention_version
from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .combat_relationship_state import (
    AttackDeclarationAssignment,
    commit_attack_declaration,
)
from .cast_lifecycles import FIXED_CAST_LIFECYCLE_CAPABILITY_ID
from .errors import GameRuleError
from .object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .replacement.immutable import FrozenMap, freeze_value, thaw_value
from .trigger_processing import schedule_delayed_trigger
from .util import mana_cost_to_vector
from .zone_trigger_events import ZoneTransitionKind


NINJUTSU_ABILITY_HANDLER_ID = "ability.activated.ninjutsu.v1"
NINJUTSU_EFFECT_HANDLER_ID = "generic.ninjutsu-entry.v1"
NINJUTSU_EFFECT_OPERATION = "ninjutsu_entry"
NINJUTSU_MECHANICS = frozenset({"ninjutsu", "commander ninjutsu"})
NINJUTSU_ACTIVATED_EVENT = "ability.ninjutsu.activated"
NINJUTSU_ACTIVATED_CAPABILITY = "trigger.event.normalized_ninjutsu_activation"
ENCORE_ABILITY_HANDLER_ID = "ability.activated.encore.v1"
ENCORE_EFFECT_HANDLER_ID = "generic.encore-tokens.v1"
ENCORE_EFFECT_OPERATION = "encore_tokens"
ENCORE_MECHANIC_ID = "encore"
ENCORE_ATTACK_DESIGNATION = "encore_attack_if_able"
ENCORE_COPY_IDENTITY_FIELD = 'copy_source_logical_object_id'
ENCORE_COPY_IDENTITY_CONTEXT = 'encore_copy_source_logical_object_id'
FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID = (
    "combat.entry.lifecycle.fixed_public"
)
FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND = (
    "return_unblocked_attacker_to_owner_hand"
)
FIXED_COMBAT_RETURN_CONTEXT = "fixed_combat_return"
NINJUTSU_REVEAL_CONTEXT = "ninjutsu_reveal"

_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_ORDINARY_COST = r"(?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+"
_NINJUTSU = re.compile(
    rf"^(?P<commander>Commander )?Ninjutsu (?P<cost>{_ORDINARY_COST})"
    r"(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_ENCORE = re.compile(
    rf"^Encore (?P<cost>{_ORDINARY_COST})(?:\s+\(.*\))?\.?$",
    re.IGNORECASE,
)
_MANA_FIELDS = ("GENERIC", "W", "U", "B", "R", "G", "C")


class CombatEntryActivationError(ValueError):
    """A fixed combat-entry activation or intent is malformed."""


def ninjutsu_activation_controller_condition() -> dict[str, str]:
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def ninjutsu_activation_trigger_dependencies(program, subscriptions):
    nested = subscriptions is not None and subscriptions.subscription_for(NINJUTSU_ACTIVATED_EVENT) is not None
    if (program.event != NINJUTSU_ACTIVATED_EVENT and not nested
            and NINJUTSU_ACTIVATED_CAPABILITY not in program.capability_dependencies):
        return ()
    if (program.event != NINJUTSU_ACTIVATED_EVENT or program.active_zone != "battlefield"
            or program.event_condition != ninjutsu_activation_controller_condition()):
        raise CombatEntryActivationError("A ninjutsu activation observer requires its exact controller condition")
    from .rules.library_selection_capability_shapes import (
        PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION, private_one_hand_ordered_bottom_shape,
    )

    if (program.target_schema is not None or len(program.effects) != 1
            or program.effects[0].get("schema_version") != PRIVATE_ONE_HAND_ORDERED_BOTTOM_VERSION
            or not private_one_hand_ordered_bottom_shape(program.effects[0])):
        raise CombatEntryActivationError("A ninjutsu activation observer requires the private hand and bottom choice")
    return (NINJUTSU_ACTIVATED_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class FixedNinjutsuSpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap
    commander: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        match = _NINJUTSU.fullmatch(self.oracle_line.strip())
        if (
            type(self.schema_version) is not int
            or self.schema_version != 1
            or _ABILITY_ID.fullmatch(self.ability_id) is None
            or type(self.line_index) is not int
            or self.line_index < 0
            or self.ability_id != f"ab{self.line_index + 1}"
            or match is None
            or (match.group("commander") is not None) is not self.commander
            or match.group("cost").upper() != self.cost_text
        ):
            raise CombatEntryActivationError(
                "Fixed Ninjutsu declaration is malformed"
            )
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise CombatEntryActivationError(
                    "Fixed Ninjutsu mana cost must be an object"
                )
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        expected, complex_symbols = mana_cost_to_vector(self.cost_text)
        mana = thaw_value(self.mana_cost)
        if complex_symbols or set(mana) != set(_MANA_FIELDS) or mana != expected:
            raise CombatEntryActivationError(
                "Fixed Ninjutsu mana vector does not match its cost"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
            "commander": self.commander,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedNinjutsuSpec":
        fields = {
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
            "commander",
        }
        if not isinstance(value, Mapping) or set(value) != fields:
            raise CombatEntryActivationError(
                "Fixed Ninjutsu descriptor fields are closed"
            )
        mana = value["mana_cost"]
        if not isinstance(mana, Mapping):
            raise CombatEntryActivationError(
                "Fixed Ninjutsu mana cost must be an object"
            )
        return cls(
            schema_version=value["schema_version"],
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana),
            commander=value["commander"],
        )

    def to_activated_ability(self) -> ActivatedAbility:
        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=(
                f"{self.cost_text}, reveal this card, return an unblocked "
                "attacking creature you control to its owner's hand"
            ),
            effect_text=(
                "Put this card onto the battlefield tapped and attacking "
                "the same player or permanent."
            ),
            zones=("hand", "command") if self.commander else ("hand",),
            mana=thaw_value(self.mana_cost),
            choices=(
                CostChoice(
                    kind=FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND,
                    zone="battlefield",
                    predicate=FrozenMap(
                        ObjectQuerySpec(
                            zones=("battlefield",),
                            controller="$actor",
                            types_all=("creature",),
                            state_predicate=PermanentStatePredicateSpec(
                                attacking=True
                            ),
                            known_to_actor=True,
                        ).to_dict()
                    ),
                ),
            ),
        )


def compile_fixed_ninjutsu(
    *, material_line: str, oracle_line: str, line_index: int
) -> FixedNinjutsuSpec | None:
    match = _NINJUTSU.fullmatch(material_line.strip())
    if match is None:
        return None
    cost_text = match.group("cost").upper()
    mana, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return FixedNinjutsuSpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana),
        commander=match.group("commander") is not None,
    )


def fixed_ninjutsu_handler_descriptor(spec: FixedNinjutsuSpec) -> dict[str, Any]:
    return {
        "handler_id": NINJUTSU_ABILITY_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        "ability": spec.to_dict(),
    }


@dataclass(frozen=True, slots=True)
class FixedEncoreSpec:
    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    mana_cost: FrozenMap
    schema_version: int = 1

    def __post_init__(self) -> None:
        match = _ENCORE.fullmatch(self.oracle_line.strip())
        if (
            type(self.schema_version) is not int
            or self.schema_version != 1
            or _ABILITY_ID.fullmatch(self.ability_id) is None
            or type(self.line_index) is not int
            or self.line_index < 0
            or self.ability_id != f"ab{self.line_index + 1}"
            or match is None
            or match.group("cost").upper() != self.cost_text
        ):
            raise CombatEntryActivationError("Fixed Encore declaration is malformed")
        if not isinstance(self.mana_cost, FrozenMap):
            if not isinstance(self.mana_cost, Mapping):
                raise CombatEntryActivationError(
                    "Fixed Encore mana cost must be an object"
                )
            object.__setattr__(self, "mana_cost", FrozenMap(self.mana_cost))
        expected, complex_symbols = mana_cost_to_vector(self.cost_text)
        mana = thaw_value(self.mana_cost)
        if complex_symbols or set(mana) != set(_MANA_FIELDS) or mana != expected:
            raise CombatEntryActivationError(
                "Fixed Encore mana vector does not match its cost"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "mana_cost": thaw_value(self.mana_cost),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedEncoreSpec":
        fields = {
            "schema_version",
            "ability_id",
            "line_index",
            "oracle_line",
            "cost_text",
            "mana_cost",
        }
        if not isinstance(value, Mapping) or set(value) != fields:
            raise CombatEntryActivationError(
                "Fixed Encore descriptor fields are closed"
            )
        mana = value["mana_cost"]
        if not isinstance(mana, Mapping):
            raise CombatEntryActivationError(
                "Fixed Encore mana cost must be an object"
            )
        return cls(
            schema_version=value["schema_version"],
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            cost_text=value["cost_text"],
            mana_cost=FrozenMap(mana),
        )

    def to_activated_ability(self) -> ActivatedAbility:
        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=f"{self.cost_text}, exile this card from your graveyard",
            effect_text=(
                "Create one Haste copy token for each opponent with Encore's "
                "attack requirement and delayed sacrifice."
            ),
            zones=("graveyard",),
            mana=thaw_value(self.mana_cost),
            exile_source=True,
            sorcery_speed=True,
        )


def compile_fixed_encore(
    *, material_line: str, oracle_line: str, line_index: int
) -> FixedEncoreSpec | None:
    match = _ENCORE.fullmatch(material_line.strip())
    if match is None:
        return None
    cost_text = match.group("cost").upper()
    mana, complex_symbols = mana_cost_to_vector(cost_text)
    if complex_symbols:
        return None
    return FixedEncoreSpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        mana_cost=FrozenMap(mana),
    )


def fixed_encore_handler_descriptor(spec: FixedEncoreSpec) -> dict[str, Any]:
    return {
        "handler_id": ENCORE_ABILITY_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True,
        "ability": spec.to_dict(),
    }


@dataclass(frozen=True, slots=True)
class NinjutsuEntryIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    attack_target: FrozenMap
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.actor,
                self.stack_ref,
                self.source_object_id,
                self.source_ref,
                self.source_logical_object_id,
            )
        ):
            raise CombatEntryActivationError(
                "Ninjutsu entry requires complete source identity"
            )
        if not isinstance(self.attack_target, FrozenMap):
            if not isinstance(self.attack_target, Mapping):
                raise CombatEntryActivationError(
                    "Ninjutsu entry requires a typed attack recipient"
                )
            object.__setattr__(
                self, "attack_target", FrozenMap(self.attack_target)
            )
        self.assignment()  # Reject invalid snapshots before any zone mutation.
        frozen: list[str | FrozenMap] = []
        for value in self.replacement_selections:
            if isinstance(value, str):
                if not value:
                    raise CombatEntryActivationError(
                        "Ninjutsu replacement selections must be nonempty"
                    )
                frozen.append(value)
            else:
                selected = freeze_value(
                    value, field="ninjutsu.replacement_selection"
                )
                if not isinstance(selected, FrozenMap):
                    raise CombatEntryActivationError(
                        "Ninjutsu replacement selections are malformed"
                    )
                frozen.append(selected)
        object.__setattr__(self, "replacement_selections", tuple(frozen))

    def assignment(self) -> AttackDeclarationAssignment:
        return _paid_assignment(self.source_object_id, self.attack_target)


def _paid_assignment(object_id: str, target: Mapping[str, Any]) -> AttackDeclarationAssignment:
    """Use combat's identity rules both at paid disclosure and on stack resolution."""
    if not isinstance(target, Mapping):
        raise CombatEntryActivationError("Missing Ninjutsu attack recipient")
    try:
        assignment = AttackDeclarationAssignment(
            attacker_object_id=object_id,
            target=target["target"],
            target_kind=target["kind"],
            defending_player=target["defending_player"],
            target_logical_object_id=target.get("logical_object_id"),
        )
    except (KeyError, ValueError) as exc:
        raise CombatEntryActivationError("Invalid Ninjutsu attack recipient") from exc
    if set(target) != set(assignment.target_context):
        raise CombatEntryActivationError("Ninjutsu attack-recipient fields are closed")
    return assignment


class NinjutsuHost(Protocol):
    state: Any
    seats: Sequence[str]

    def move_card(self, object_id: str, zone: str, **kwargs: Any) -> Any: ...

    def create_token(self, controller: str, **kwargs: Any) -> list[str]: ...

    def _resolve_object(self, actor: str, ref: str, **kwargs: Any) -> Any: ...


def resolve_ninjutsu_entry(
    host: NinjutsuHost, intent: NinjutsuEntryIntent
) -> str | None:
    source = host.state.cards.get(intent.source_object_id)
    if (
        source is None
        or source.ref != intent.source_ref
        or source.logical_object_id != intent.source_logical_object_id
        or source.zone not in {"hand", "command"}
        or source.owner != intent.actor
        or host.state.combat is None
    ):
        return None
    from .rules.attacking_entry_copy import current_entry_copy_subscriber
    from .banding_model import entry_attack_publication_version

    publication = entry_attack_publication_version(getattr(host.state, "attacking_entry_publication_version", None))
    retention = ninjutsu_band_retention_version(getattr(host.state, "ninjutsu_band_retention_version", None))
    # Historical band-clearing games retain the subscriber-only publication path.
    if (
        (publication == 2 and retention == 1)
        or (publication is not None and current_entry_copy_subscriber(host))
    ):
        from .rules.attacking_card_entry import AttackingEntryRecipient
        from .zone_transitions import ZoneTransitionOwner

        assignment = intent.assignment()
        arrival = AttackingEntryRecipient(assignment.target, assignment.target_logical_object_id)
        ZoneTransitionOwner(host).move_cards_simultaneously(((source.object_id, "battlefield"),),
            reason="Ninjutsu resolved", log=True, tapped=True,
            destination_controllers={source.object_id: intent.actor}, putting_players={source.object_id: intent.actor},
            replacement_selections=intent.replacement_selections, attacking_entries={source.object_id: arrival})
        return source.ref if source.zone == "battlefield" and source.controller == intent.actor else None
    host.move_card(
        source.object_id,
        "battlefield",
        controller=intent.actor,
        putting_player=intent.actor,
        tapped=True,
        reason="Ninjutsu resolved",
        semantic_events=True,
        replacement_selections=intent.replacement_selections,
    )
    if source.zone != "battlefield" or source.controller != intent.actor:
        return None
    commit_attack_declaration(
        host.state.combat,
        host.state.cards,
        controller=intent.actor,
        preserve_bands=retention == 1,
        assignments=(intent.assignment(),),
    )
    return source.ref


@dataclass(frozen=True, slots=True)
class EncoreTokensIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_ref: str
    source_logical_object_id: str
    opponents: tuple[str, ...]
    source_zone: str | None = None
    copy_snapshot: FrozenMap | None = None
    replacement_selections: tuple[str | FrozenMap, ...] = ()

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (
                self.actor,
                self.stack_ref,
                self.source_object_id,
                self.source_ref,
                self.source_logical_object_id,
            )
        ):
            raise CombatEntryActivationError(
                "Encore tokens require complete source identity"
            )
        if (
            not isinstance(self.opponents, tuple)
            or any(type(value) is not str or not value for value in self.opponents)
            or len(self.opponents) != len(set(self.opponents))
            or self.actor in self.opponents
        ):
            raise CombatEntryActivationError(
                "Encore opponents must be unique nonactor seats"
            )
        if (self.source_zone is None) != (self.copy_snapshot is None):
            raise CombatEntryActivationError(
                "Encore source zone and copy snapshot must be paired"
            )
        if self.source_zone is not None:
            if self.source_zone not in {"command", "exile"}:
                raise CombatEntryActivationError(
                    "Encore copy source zone must be public"
                )
            snapshot = self.copy_snapshot
            if not isinstance(snapshot, FrozenMap):
                snapshot = freeze_value(
                    snapshot,
                    field="encore.copy_snapshot",
                )
            if (
                not isinstance(snapshot, FrozenMap)
                or set(snapshot)
                != {
                    "oracle_id",
                    "printed_name",
                    "annotations",
                    "characteristics",
                }
            ):
                raise CombatEntryActivationError(
                    "Encore copy snapshot is malformed"
                )
            object.__setattr__(self, "copy_snapshot", snapshot)


def resolve_encore_tokens(host: NinjutsuHost, intent: EncoreTokensIntent) -> tuple[str, ...]:
    from .token_creation import create_grouped_tokens, token_copy_snapshot

    source = host.state.cards.get(intent.source_object_id)
    if any(opponent not in host.state.players for opponent in intent.opponents):
        return ()
    if intent.copy_snapshot is None:
        if (
            source is None
            or source.ref != intent.source_ref
            or source.logical_object_id != intent.source_logical_object_id
            or source.zone != "exile"
            or source.owner != intent.actor
        ):
            return ()
        snapshot = token_copy_snapshot(host, source)
    elif (
        source is not None
        and source.ref == intent.source_ref
        and source.logical_object_id == intent.source_logical_object_id
        and source.zone == intent.source_zone
        and source.owner == intent.actor
    ):
        snapshot = token_copy_snapshot(host, source)
    else:
        snapshot = thaw_value(intent.copy_snapshot)
    result = create_grouped_tokens(
        host,
        intent.actor,
        groups=intent.opponents,
        copy_of=intent.source_ref,
        copy_source_zone="exile",
        copy_snapshot=snapshot,
        temporary_keywords=("Haste",),
        reason="Encore resolved",
        replacement_selections=intent.replacement_selections,
    )
    created: list[Any] = []
    for created_ref, opponent in result.grouped_refs:
        card = host._resolve_object(
            intent.actor,
            created_ref,
            zones={"battlefield"},
            controlled_only=True,
        )
        card.annotations[ENCORE_ATTACK_DESIGNATION] = {
            "logical_object_id": card.logical_object_id,
            "opponent": opponent,
        }
        created.append(card)
    if created:
        schedule_delayed_trigger(
            host,
            controller=intent.actor,
            label="Sacrifice Encore tokens",
            event_kind="step.begin",
            condition={"phase": "ending", "step": "end_step"},
            stack_template={
                "label": "Encore — sacrifice tokens",
                "context": {
                    "dynamic_effects": [
                        {
                            "op": "move_if_in_zone",
                            "cards": [
                                {
                                    "card": card.ref,
                                    "expected_zone_change_counter": (
                                        card.zone_change_counter
                                    ),
                                    "expected_object_identity": (
                                        card.logical_object_id
                                    ),
                                }
                                for card in created
                            ],
                            "from": "battlefield",
                            "destination": "graveyard",
                            "transition_kind": "sacrifice",
                            "required_controller": intent.actor,
                        }
                    ]
                },
            },
            referred_object_ids=tuple(card.object_id for card in created),
            once=True,
        )
    return tuple(card.ref for card in created)


def resolve_encore_cleanup_group(
    host: Any, effect: Mapping[str, Any], *, actor: str, operation: str, reason: str,
) -> tuple[str, ...]:
    """Retain the historical Encore entry point over the shared group owner."""
    from .zone_object_cleanup import resolve_zone_object_cleanup_group
    return resolve_zone_object_cleanup_group(host, effect, actor=actor, operation=operation, reason=reason)


def encore_attack_requirement(card: Any) -> str | None:
    raw = card.annotations.get(ENCORE_ATTACK_DESIGNATION)
    if (
        not isinstance(raw, Mapping)
        or raw.get("logical_object_id") != card.logical_object_id
        or type(raw.get("opponent")) is not str
    ):
        return None
    return str(raw["opponent"])


def _matching_ninjutsu_reveals(
    host: Any, object_id: str | None, logical_object_id: str | None
):
    for pending in host.state.stack:
        raw = pending.context.get(NINJUTSU_REVEAL_CONTEXT)
        if (
            isinstance(raw, Mapping)
            and raw.get("source_object_id") == object_id
            and raw.get("source_logical_object_id") == logical_object_id
            and isinstance(raw.get("previous_revealed_to"), list)
        ):
            yield pending, raw


def _ninjutsu_reveal_activation_ref(item: Any, reveal: Mapping[str, Any]) -> str:
    return reveal.get(
        "activation_stack_ref", item.context.get("copied_from_stack", item.ref)
    )


def _is_granted_ninjutsu_reveal(host: Any, item: Any) -> bool:
    from .card_programs.admission import program_has_complete_card_program_admission

    program = host.semantics.get(item.semantic_key)
    if (
        program is None
        or program.event != "activate"
        or program.active_zone != "hand"
        or program.provenance.get("granted_only") is not True
        or not program_has_complete_card_program_admission(program)
        or not host.semantic_program_is_current_trusted(program)
    ):
        return False
    from .semantic_runtime.combat_entry_activations import (
        fixed_ninjutsu_specs_from_descriptors,
    )

    specs = fixed_ninjutsu_specs_from_descriptors(program.handlers)
    return len(specs) == 1 and not specs[0].commander


def begin_ninjutsu_reveal(host: Any, source: Any, item: Any) -> None:
    if FIXED_COMBAT_RETURN_CONTEXT not in item.context:
        return
    try:
        _paid_assignment(item.source_object_id, item.context[FIXED_COMBAT_RETURN_CONTEXT])
    except CombatEntryActivationError as exc:
        raise GameRuleError(str(exc)) from exc
    # Validate the paid recipient even when announcement already disclosed
    # this source. A second snapshot would lose the preannouncement audience.
    if NINJUTSU_REVEAL_CONTEXT not in item.context:
        _open_ninjutsu_reveal(host, source, item)


def announce_ninjutsu_reveal(host, source, item, ability):
    """CR 702.49b. No returned-attacker receipt exists at announcement."""
    from .semantic_runtime.combat_entry_activations import is_fixed_ninjutsu_activation

    if not is_fixed_ninjutsu_activation(host.semantics.get(item.semantic_key), ability):
        return False
    _open_ninjutsu_reveal(host, source, item)
    return True


def _open_ninjutsu_reveal(host, source, item):
    announced_incarnation = item.context.get("source_logical_object_id")
    siblings = tuple(_matching_ninjutsu_reveals(
        host, item.source_object_id, announced_incarnation
    ))
    # A copy may outlive its paid original. Historical records only
    # tracked individual activations for granted abilities.
    from .ninjutsu_reveal_version import reveal_version
    scoped = (
        (source.zone == "hand" and reveal_version(getattr(host.state, "ninjutsu_reveal_version", None)) == 1)
        or any("activation_stack_ref" in raw for _, raw in siblings)
        or _is_granted_ninjutsu_reveal(host, item)
    )
    # A cost replacement can move the source. Never reveal its new incarnation.
    if (
        source.zone not in {"hand", "command"}
        or (scoped and source.zone != "hand")
        or source.object_id != item.source_object_id
        or source.logical_object_id != announced_incarnation
    ):
        return
    reveal = {
        "source_object_id": source.object_id,
        "source_logical_object_id": source.logical_object_id,
        "previous_revealed_to": list(source.revealed_to),
    }
    item.context[NINJUTSU_REVEAL_CONTEXT] = reveal
    source.revealed_to = list(host.seats)
    if not scoped:
        return
    earliest = next(
        (
            raw for pending, raw in siblings
            if _ninjutsu_reveal_activation_ref(pending, raw) == pending.ref
        ),
        reveal,
    )
    prior = earliest["previous_revealed_to"]
    for pending, raw in (*siblings, (item, reveal)):
        pending.context[NINJUTSU_REVEAL_CONTEXT] = {
            **raw,
            "activation_stack_ref": _ninjutsu_reveal_activation_ref(pending, raw),
            "previous_revealed_to": list(prior),
        }


def cleanup_ninjutsu_reveal(host: Any, item: Any) -> None:
    raw = item.context.get(NINJUTSU_REVEAL_CONTEXT)
    if not isinstance(raw, Mapping):
        return
    source = host.state.cards.get(str(raw.get("source_object_id") or ""))
    if (
        source is None
        or source.logical_object_id != raw.get("source_logical_object_id")
        or source.zone not in {"hand", "command"}
        or not isinstance(raw.get("previous_revealed_to"), list)
    ):
        return
    if "activation_stack_ref" in raw:
        # The end-turn owner visits each item before clearing the whole stack.
        item.context.pop(NINJUTSU_REVEAL_CONTEXT)
        if raw["activation_stack_ref"] != item.ref or any(
            other.get("activation_stack_ref") == pending.ref
            for pending, other in _matching_ninjutsu_reveals(
                host, source.object_id, source.logical_object_id
            )
        ):
            return
    source.revealed_to = list(raw["previous_revealed_to"])


__all__ = [
    "begin_ninjutsu_reveal",
    "cleanup_ninjutsu_reveal",
    "CombatEntryActivationError",
    "compile_fixed_encore",
    "compile_fixed_ninjutsu",
    "FIXED_COMBAT_RETURN_CONTEXT",
    "FIXED_COMBAT_ENTRY_LIFECYCLE_CAPABILITY_ID",
    "FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND",
    "FixedNinjutsuSpec",
    "FixedEncoreSpec",
    "fixed_encore_handler_descriptor",
    "fixed_ninjutsu_handler_descriptor",
    "NINJUTSU_ABILITY_HANDLER_ID",
    "NINJUTSU_EFFECT_HANDLER_ID",
    "NINJUTSU_EFFECT_OPERATION",
    "NINJUTSU_MECHANICS",
    "ENCORE_ABILITY_HANDLER_ID",
    "ENCORE_EFFECT_HANDLER_ID",
    "ENCORE_EFFECT_OPERATION",
    "ENCORE_COPY_IDENTITY_FIELD",
    "ENCORE_COPY_IDENTITY_CONTEXT",
    "ENCORE_MECHANIC_ID",
    "EncoreTokensIntent",
    "encore_attack_requirement",
    "NinjutsuEntryIntent",
    "resolve_ninjutsu_entry",
    "resolve_encore_tokens",
]
