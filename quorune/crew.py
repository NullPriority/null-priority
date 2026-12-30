from __future__ import annotations
from .value_codec import record_to_dict as _value_record_to_dict

"""Typed ordinary Crew descriptors and aggregate-power cost coordination.

The represented grammar is the printed ``Crew N`` family from CR 702.122a.
This owner consumes effective Crew restrictions and payment snapshots.
Compiler admission for restrictions, grants and triggers is separate.
"""

from dataclasses import dataclass, replace
import re
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

from .ability_fragment_primitives import (
    CANT_CREW_VEHICLES_KIND, CrewProhibitionSpec,
    CREW_POWER_BONUS_KIND, CREW_TOUGHNESS_KIND, CrewPowerBonusSpec, CrewToughnessSpec,
)
from .object_query import exact_numeric_characteristic
from .replacement.immutable import FrozenMap
from .tap_state import dispatch_tapped_cost_group, set_permanent_tapped
from .util import normalize_mana_bundle

if TYPE_CHECKING:
    from .abilities import ActivatedAbility


CREW_HANDLER_ID = "ability.activated.crew.v1"
CREW_MECHANIC_ID = "crew"
CREW_PROHIBITION_HANDLER = "ability.static.cant-crew-vehicles.v1"
CREW_PROHIBITION_CAPABILITY = "activation.crew.prohibition"
RESOLVED_CREW_EVENT = "vehicle.crewed"
RESOLVED_CREW_CAPABILITY = "trigger.event.resolved_vehicle_crew"
RESOLVED_CREW_VARIANT = "fixed_source_crew_resolution"
CREWED_SOURCE_TARGET_PREDICATE = "crewed_source_this_turn"
CREW_RESOLVED_COPY_CAPABILITY = "continuous.resolution.temporary_first_crew_copy"
FIRST_CREW_COPY_VARIANT = "first_source_crew_copy"

CREW_CAPABILITY_ID = "activation.crew.fixed_power"
_ABILITY_ID = re.compile(r"^ab[1-9][0-9]*$")
_ORDINARY_CREW = re.compile(
    r"^Crew\s+(?P<threshold>0|[1-9]\d*)\.?$",
    re.IGNORECASE,
)
_ORDINARY_CREW_ONCE = re.compile(
    r"^Crew\s+(?P<threshold>0|[1-9]\d*)\.\s+Activate only once each turn\.?$",
    re.IGNORECASE,
)


class CrewAbilityError(ValueError):
    """A Crew descriptor or submitted aggregate-power cost is invalid."""


def _exact_fields(
    value: Mapping[str, Any], expected: set[str], *, field: str
) -> None:
    missing = sorted(expected - set(value))
    unknown = sorted(set(value) - expected)
    if missing:
        raise CrewAbilityError(
            f"{field} is missing required fields: {', '.join(missing)}"
        )
    if unknown:
        raise CrewAbilityError(
            f"{field} has unknown fields: {', '.join(unknown)}"
        )


@dataclass(frozen=True, slots=True)
class OrdinaryCrewAbilitySpec:
    ability_id: str
    line_index: int
    oracle_line: str
    threshold: int
    once_each_turn: bool = False

    def __post_init__(self) -> None:
        if (
            not isinstance(self.ability_id, str)
            or _ABILITY_ID.fullmatch(self.ability_id) is None
        ):
            raise CrewAbilityError("Crew ability ID must be abN")
        if type(self.line_index) is not int or self.line_index < 0:
            raise CrewAbilityError(
                "Crew ability line_index must be nonnegative"
            )
        if not isinstance(self.oracle_line, str) or not self.oracle_line:
            raise CrewAbilityError("Crew oracle_line must be nonempty")
        if type(self.threshold) is not int or self.threshold < 0:
            raise CrewAbilityError(
                "Crew threshold must be an exact nonnegative integer"
            )
        if type(self.once_each_turn) is not bool:
            raise CrewAbilityError("Crew once_each_turn must be a boolean")

    @property
    def cost_text(self) -> str:
        return f"Crew {self.threshold}"

    def to_dict(self) -> dict[str, Any]:
        payload = _value_record_to_dict(self, __class__)
        if not self.once_each_turn:
            payload.pop("once_each_turn", None)
        return payload

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "OrdinaryCrewAbilitySpec":
        allowed = {"ability_id", "line_index", "oracle_line", "threshold", "once_each_turn"}
        required = {"ability_id", "line_index", "oracle_line", "threshold"}
        missing = sorted(required - set(value))
        unknown = sorted(set(value) - allowed)
        if missing:
            raise CrewAbilityError(f"ordinary Crew ability is missing required fields: {', '.join(missing)}")
        if unknown:
            raise CrewAbilityError(f"ordinary Crew ability has unknown fields: {', '.join(unknown)}")
        if not isinstance(value["ability_id"], str) or not isinstance(
            value["oracle_line"], str
        ):
            raise CrewAbilityError("Crew text fields must be strings")
        return cls(
            ability_id=value["ability_id"],
            line_index=value["line_index"],
            oracle_line=value["oracle_line"],
            threshold=value["threshold"],
            once_each_turn=value.get("once_each_turn", False),
        )

    def to_activated_ability(self) -> Any:
        from .abilities import ActivatedAbility
        from .activation_usage import ActivationLimit

        return ActivatedAbility(
            ability_id=self.ability_id,
            line_index=self.line_index,
            oracle_line=self.oracle_line,
            cost_text=self.cost_text,
            effect_text=(
                "This permanent becomes an artifact creature until end of turn."
            ),
            zones=("battlefield",),
            mana=normalize_mana_bundle(None),
            crew_threshold=self.threshold,
            activation_limit=(ActivationLimit.ONCE_PER_TURN if self.once_each_turn else None),
        )


def compile_ordinary_crew_ability(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> OrdinaryCrewAbilitySpec | None:
    """Compile one closed printed Crew line or return ``None``."""

    stripped = material_line.strip()
    match = _ORDINARY_CREW.fullmatch(stripped)
    once_each_turn = False
    if match is None:
        match = _ORDINARY_CREW_ONCE.fullmatch(stripped)
        once_each_turn = match is not None
    if match is None:
        return None
    return OrdinaryCrewAbilitySpec(
        ability_id=f"ab{line_index + 1}",
        line_index=line_index,
        oracle_line=oracle_line,
        threshold=int(match.group("threshold")),
        once_each_turn=once_each_turn,
    )


def ordinary_crew_handler_descriptor(
    spec: OrdinaryCrewAbilitySpec,
) -> dict[str, Any]:
    return {
        "handler_id": CREW_HANDLER_ID,
        "schema_version": 1,
        "event": "activate",
        "ability": spec.to_dict(),
    }


def legacy_crew_keyword_ability(line: str, line_index: int) -> ActivatedAbility | None:
    """Decode historical Game Record v3 Crew text after typed lines are masked."""
    from .abilities import ActivatedAbility

    match = re.fullmatch(r"Crew\s+(?P<power>\d+)", line, re.IGNORECASE)
    if match is None:
        return None
    threshold = int(match.group("power"))
    return ActivatedAbility(
        ability_id="crew",
        line_index=line_index,
        oracle_line=line,
        cost_text=f"Crew {threshold}",
        effect_text=(
            "This Vehicle becomes an artifact creature until end of turn. "
            f"Crew {threshold}."
        ),
        zones=("battlefield",),
        mana=normalize_mana_bundle(None),
        crew_threshold=threshold,
    )


class CrewCostHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: list[str] | None = None,
        changed_players: list[str] | None = None,
    ) -> Any: ...


@dataclass(frozen=True, slots=True)
class CrewCandidate:
    """A candidate and its signed contribution to this Crew cost."""

    object_id: str
    object_ref: str
    logical_object_id: str
    power: int

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (
                self.object_id,
                self.object_ref,
                self.logical_object_id,
            )
        ):
            raise CrewAbilityError("Crew candidate identity is required")
        if type(self.power) is not int:
            raise CrewAbilityError("Crew candidate power must be an integer")

    def to_dict(self) -> dict[str, Any]:
        return _value_record_to_dict(self, __class__)

    @classmethod
    def from_dict(cls, row: Mapping[str, Any]) -> CrewCandidate:
        _exact_fields(row, {"object_id", "object_ref", "logical_object_id", "power"},
                      field="Crew payer")
        return cls(**row)

    @property
    def ref(self) -> str:
        """Compatibility projection for the existing action-offer facade."""

        return self.object_ref


@dataclass(frozen=True, slots=True)
class CrewCostPlan:
    seat: str
    source_object_id: str
    source_logical_object_id: str
    threshold: int
    selected: tuple[CrewCandidate, ...]
    total_power: int
    kind: str = "crew"

    def __post_init__(self) -> None:
        if type(self.kind) is not str or self.kind not in {"crew", "saddle"}:
            raise CrewAbilityError("Unknown power tap cost")
        label = self.kind.title()
        if not isinstance(self.seat, str) or not self.seat:
            raise CrewAbilityError(f"{label} cost seat is required")
        if not isinstance(self.source_object_id, str) or not self.source_object_id:
            raise CrewAbilityError(f"{label} source identity is required")
        if (
            not isinstance(self.source_logical_object_id, str)
            or not self.source_logical_object_id
        ):
            raise CrewAbilityError(f"{label} source logical identity is required")
        if type(self.threshold) is not int or self.threshold < 0:
            raise CrewAbilityError(f"{label} threshold must be nonnegative")
        if type(self.total_power) is not int:
            raise CrewAbilityError(f"{label} total power must be an integer")
        identities = [candidate.object_id for candidate in self.selected]
        if self.source_object_id in identities:
            raise CrewAbilityError(f"{label} cannot pay for itself")
        if (len(identities) != len(set(identities))
                or len({payer.object_ref for payer in self.selected}) != len(identities)
                or len({payer.logical_object_id for payer in self.selected}) != len(identities)):
            raise CrewAbilityError(f"{label} candidates must be distinct")
        if self.total_power != sum(
            candidate.power for candidate in self.selected
        ):
            raise CrewAbilityError(f"{label} total power does not match candidates")
        if self.total_power < self.threshold:
            raise CrewAbilityError(f"Selected creatures do not meet {label} power")
        if not self.selected and self.threshold > 0:
            raise CrewAbilityError(f"Positive {label} costs require a creature")

    def context_dict(self) -> dict[str, Any]:
        return {
            "threshold": self.threshold,
            "total_power": self.total_power,
            "source_logical_object_id": self.source_logical_object_id,
            ("crewed_by" if self.kind == "crew" else "saddled_by"): [
                candidate.to_dict() for candidate in self.selected
            ],
        }


@dataclass(frozen=True, slots=True)
class CrewPaymentReceipt:
    """Read one activation's paid identities without consulting live permanents.

    The stack context already stores both the Crew plan and the independent
    selected-cost snapshots. Keep those wire records intact for replay. Neither
    the turn-wide payment relation nor a copied activation is a new payment.
    """

    activation_ref: str
    source_incarnation: str
    payers: tuple[CrewCandidate, ...]

    @classmethod
    def from_activation(cls, item: Any) -> CrewPaymentReceipt:
        source = item.context.get("source_logical_object_id")
        if not all(type(value) is str and value for value in (source, item.ref)):
            raise CrewAbilityError("Crew resolution requires its activation and source")
        # Both saved source fields can agree while belonging to another object.
        # Bind to the stack item's physical source even after it has left play.
        physical, _, generation = source.rpartition("@")
        if (not physical or physical != item.source_object_id
                or re.fullmatch(r"0|[1-9][0-9]*", generation) is None):
            raise CrewAbilityError("Crew source incarnation differs from its activation")
        if item.kind == "activated_ability_copy":
            return cls(item.ref, source, ())
        raw = item.context.get("crew")
        if item.kind != "activated_ability" or not isinstance(raw, Mapping):
            raise CrewAbilityError("Missing original Crew payment")
        _exact_fields(raw, {"threshold", "total_power", "source_logical_object_id", "crewed_by"},
                      field="Crew payment")
        if source != raw["source_logical_object_id"]:
            raise CrewAbilityError("Crew payment belongs to a different source")
        rows = raw["crewed_by"]
        refs = item.context.get("cost_objects")
        snapshots = item.context.get("cost_object_snapshots")
        if (not all(isinstance(values, (list, tuple)) for values in (rows, refs, snapshots))
                or len(rows) != len(refs) or len(rows) != len(snapshots)):
            raise CrewAbilityError("Crew payment must match the selected objects")
        selected = []
        for row, ref, snapshot in zip(rows, refs, snapshots, strict=True):
            if not isinstance(row, Mapping) or not isinstance(snapshot, Mapping):
                raise CrewAbilityError("Crew payment requires a payer and snapshot")
            candidate = CrewCandidate.from_dict(row)
            counter = snapshot.get("zone_change_counter")
            if (candidate.object_ref != ref or snapshot.get("ref") != ref
                    or candidate.object_id != snapshot.get("object_id")
                    or snapshot.get("category") != "permanent"
                    or snapshot.get("zone") != "battlefield"
                    or snapshot.get("controller") != item.controller
                    or type(counter) is not int or counter < 0
                    or candidate.logical_object_id != f"{candidate.object_id}@{counter}"):
                raise CrewAbilityError("Crew payer differs from the cost snapshot")
            selected.append(candidate)
        plan = CrewCostPlan(
            seat=item.controller, source_object_id=item.source_object_id,
            source_logical_object_id=source, threshold=raw["threshold"],
            selected=tuple(selected), total_power=raw["total_power"],
        )
        return cls(item.ref, source, plan.selected)


def crew_contribution_allowed(
    fragments: Sequence[Mapping[str, Any]],
) -> bool:
    """Can this creature crew Vehicles under its effective abilities (CR 702.122d)?"""
    allowed = True
    for fragment in fragments:
        if fragment["kind"] == CANT_CREW_VEHICLES_KIND:
            # A second grant must validate independently, in either layer order.
            CrewProhibitionSpec.from_dict(fragment["value"])
            allowed = False
    return allowed


def crew_candidates(
    host: CrewCostHost,
    seat: str,
    source: Any,
    *,
    kind: str = "crew",
) -> tuple[CrewCandidate, ...]:
    """Return current Crew or Saddle cost candidates in zone order."""

    if kind not in {"crew", "saddle"}:
        raise CrewAbilityError("Unknown power tap cost")
    if not isinstance(seat, str) or seat not in host.state.players:
        raise CrewAbilityError(f"{kind.title()} seat is unavailable")
    if (
        getattr(source, "zone", None) != "battlefield"
        or bool(getattr(source, "phased_out", False))
    ):
        return ()
    result: list[CrewCandidate] = []
    source_has_cost_subtype = None
    crew = kind == "crew"
    for object_id in host.state.players[seat].zones["battlefield"]:
        card = host.state.cards[object_id]
        if (
            object_id == source.object_id
            or card.controller != seat
            or card.phased_out
            or card.tapped
        ):
            continue
        effective = host._effective_card_data(card)
        card_types = host._type_parts(
            str(effective.get("type_line") or "")
        )[0]
        if "creature" not in card_types:
            continue
        fragments = effective.get("ability_fragments", ())
        toughness_specs = (
            CrewToughnessSpec.from_dict(fragment["value"])
            for fragment in fragments if fragment["kind"] == CREW_TOUGHNESS_KIND
        )
        substitutes_toughness = any(crew or spec.saddle_mounts for spec in toughness_specs)
        bonuses = (
            CrewPowerBonusSpec.from_dict(fragment["value"])
            for fragment in fragments if fragment["kind"] == CREW_POWER_BONUS_KIND
        )
        bonus = sum(spec.amount for spec in bonuses if crew or spec.saddle_mounts)
        prohibited = crew and not crew_contribution_allowed(fragments)
        if (bonus or substitutes_toughness or prohibited) and source_has_cost_subtype is None:
            source_data = host._effective_card_data(source)
            _, source_subtypes, _ = host._type_parts(str(source_data.get("type_line") or ""))
            source_has_cost_subtype = ("vehicle" if crew else "mount") in source_subtypes
        if prohibited and source_has_cost_subtype:
            continue
        characteristic = "toughness" if source_has_cost_subtype and substitutes_toughness else "power"
        contribution = exact_numeric_characteristic(card, effective, characteristic)
        if contribution is None:
            raise CrewAbilityError(f"Effective {kind.title()} {characteristic} is unresolved")
        if characteristic == "power" and source_has_cost_subtype:
            contribution += bonus
        result.append(
            CrewCandidate(
                object_id=card.object_id,
                object_ref=card.ref,
                logical_object_id=card.logical_object_id,
                power=contribution,
            )
        )
    return tuple(result)


def has_crewed_source_this_turn(state, *, crew_member, source_incarnation) -> bool:
    from .turn_history_model import CREW_PAYMENT_HISTORY

    history = state.turn_history
    return (
        getattr(history, "crew_history_version", None) == 1
        and history.turn_sequence == state.turn_sequence
        and type(crew_member) is str and type(source_incarnation) is str
        and any(event.kind == CREW_PAYMENT_HISTORY and event.object_incarnation == crew_member
            and event.target_object_incarnation == source_incarnation for event in history.events)
    )


def _record_crew_payment(host, plan) -> None:
    from .turn_history_model import CREW_PAYMENT_HISTORY

    if plan.kind != "crew" or getattr(host.state.turn_history, "crew_history_version", None) != 1:
        return
    for candidate in plan.selected:
        host._record_turn_history(CREW_PAYMENT_HISTORY, actor=plan.seat,
            object_incarnation=candidate.logical_object_id, target_kind="permanent",
            target_object_incarnation=plan.source_logical_object_id)


def _record_crew_resolution(host, item) -> dict[str, object]:
    from .turn_history_model import CREW_RESOLVED_HISTORY

    if getattr(host.state.turn_history, "crew_history_version", None) != 1:
        return {}
    receipt = CrewPaymentReceipt.from_activation(item)
    count = len(receipt.payers)
    incarnation = receipt.source_incarnation
    first = not any(event.object_incarnation == incarnation
                    for event in host._current_turn_history(CREW_RESOLVED_HISTORY))
    host._record_turn_history(CREW_RESOLVED_HISTORY, actor=item.controller,
                              object_incarnation=incarnation, amount=count)
    # Only the public, activation-local count enters the existing trigger wire.
    return {"resolved_ability": receipt.activation_ref,
            "first_crew_this_turn": first, "crew_paid_creature_count": count}


def dispatch_resolved_crew(host, item) -> None:
    """Publish a current original source after its actual Crew ability resolves."""
    if item.kind not in {"activated_ability", "activated_ability_copy"} or not item.semantic_key:
        return
    from .rules.event_subscriptions import event_has_capability_subscriber

    program = host.semantics.get(item.semantic_key)
    if (program is None
            or not any(handler.get("handler_id") == CREW_HANDLER_ID for handler in program.handlers)):
        return
    source = host.state.cards.get(item.source_object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != item.context.get("source_logical_object_id")):
        return
    history = _record_crew_resolution(host, item)
    from .rules.crew_capability_shapes import FIRST_CREW_DRAW_CAPABILITY

    subscriptions = (
        RESOLVED_CREW_CAPABILITY,
        *((FIRST_CREW_DRAW_CAPABILITY, CREW_RESOLVED_COPY_CAPABILITY) if history else ()),
    )
    if any(event_has_capability_subscriber(host, RESOLVED_CREW_EVENT, capability) for capability in subscriptions):
        host._dispatch_semantic_event(RESOLVED_CREW_EVENT, {
            "card": source.ref, "controller": source.controller,
            **(history or {"resolved_ability": item.ref}),
        })


def available_crew_power(candidates: Sequence[CrewCandidate]) -> int:
    """Return the maximum payable total by omitting negative-power objects."""

    return sum(max(0, candidate.power) for candidate in candidates)


def activation_power_tap_cost(host: Any, seat: str, source: Any, ability: Any):
    """Read the same cost and candidate set for the catalog and availability."""
    saddle = getattr(ability, "saddle_threshold", None)
    if saddle is not None:
        return "saddle", saddle, crew_candidates(host, seat, source, kind="saddle")
    crew = host._crew_threshold(ability)
    if crew is None:
        return None
    return "crew", crew, host._crew_candidates(seat, source)


def activation_power_tap_hint(host: Any, seat: str, source: Any, ability: Any):
    cost = activation_power_tap_cost(host, seat, source, ability)
    if cost is None:
        return None
    kind, threshold, candidates = cost
    return {
        "k": kind, "z": "battlefield", "minimum": 0 if threshold == 0 else 1,
        "minimum_total_power": threshold, "legal_refs": [candidate.ref for candidate in candidates],
    }


def _submitted_refs(response: Mapping[str, Any], *, label: str) -> tuple[str, ...]:
    has_cards = "cost_cards" in response
    has_objects = "cost_objects" in response
    if has_cards and has_objects:
        raise CrewAbilityError(f"Submit only one {label} cost-object field")
    raw = (
        response.get("cost_cards")
        if has_cards
        else response.get("cost_objects") if has_objects else ()
    )
    if raw is None:
        raw = ()
    if not isinstance(raw, (list, tuple)) or any(
        not isinstance(value, str) or not value for value in raw
    ):
        raise CrewAbilityError(f"{label} cost objects must be nonempty references")
    values = tuple(raw)
    if len(values) != len(set(values)):
        raise CrewAbilityError(f"{label} cost objects must be distinct")
    return values


def prepare_crew_cost(
    host: CrewCostHost,
    *,
    seat: str,
    source: Any,
    threshold: int,
    response: Mapping[str, Any],
    kind: str = "crew",
) -> CrewCostPlan:
    """Validate one submitted Crew or Saddle cost before mutation."""

    if kind not in {"crew", "saddle"}:
        raise CrewAbilityError("Unknown power tap cost")
    label = kind.title()
    if type(threshold) is not int or threshold < 0:
        raise CrewAbilityError(f"{label} threshold is not compiled")
    if (
        source.zone != "battlefield"
        or source.controller != seat
        or source.phased_out
    ):
        raise CrewAbilityError(f"{label} source is no longer available")
    refs = _submitted_refs(response, label=label)
    candidates = crew_candidates(host, seat, source, kind=kind)
    available = {candidate.object_ref: candidate for candidate in candidates}
    if any(ref not in available for ref in refs):
        raise CrewAbilityError(
            f"{label} cost objects must be other untapped creatures you control"
        )
    selected_refs = frozenset(refs)
    selected = tuple(
        candidate
        for candidate in candidates
        if candidate.object_ref in selected_refs
    )
    total_power = sum(candidate.power for candidate in selected)
    return CrewCostPlan(
        seat=seat,
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        threshold=threshold,
        selected=selected,
        total_power=total_power,
        kind=kind,
    )


def _contribution_digest(kind, actor, paid_ref, paid_identity, payer_id, payer_ref, payer_identity,
                         controller, main_phase, anchor, phase):
    from .replacement.immutable import immutable_fingerprint

    return immutable_fingerprint((kind, actor, paid_ref, paid_identity, payer_id, payer_ref, payer_identity,
                                  controller, main_phase, anchor, phase))


def _power_cost_main_phase_members(state) -> frozenset[str]:
    """CR 805.4 and 805.4a. Seal the current turn group after tap-related control changes."""
    from .rules.team_combat import TeamCombat

    anchor = state.active_player
    if (type(anchor) is not str or anchor not in state.players
            or state.phase not in {"precombat_main", "postcombat_main"}):
        return frozenset()
    return frozenset(seat for seat in TeamCombat.turn_members(state, anchor) if state.players[seat].in_game)


@dataclass(frozen=True, slots=True)
class PowerTapOccurrence:
    plan: CrewCostPlan
    recipient: str
    event_id: int | None = None
    main_phase_members: frozenset[str] = frozenset()

    def publish(self, host):
        if self.event_id is not None:
            raise CrewAbilityError("A payment receipt cannot be reused")
        captured = replace(self, main_phase_members=_power_cost_main_phase_members(host.state))
        event = _log_power_cost(host, self.plan, self.recipient, captured.receipts(host))
        return replace(captured, event_id=event.event_id)

    def receipts(self, host):
        receipts = []
        for member in self.plan.selected:
            controller = host.state.cards[member.object_id].controller
            receipts.append(_contribution_digest(
                self.plan.kind, self.plan.seat, self.recipient, self.plan.source_logical_object_id,
                member.object_id, member.object_ref, member.logical_object_id, controller,
                controller in self.main_phase_members, host.state.active_player, host.state.phase,
            ))
        return receipts

    def context_for(self, card, state):
        if (state.cards.get(card.object_id) is not card or type(self.event_id) is not int
                or self.event_id <= 0 or self.plan.kind not in ("crew", "saddle")
                or not any((card.object_id, card.ref, card.logical_object_id)
                           == (c.object_id, c.object_ref, c.logical_object_id) for c in self.plan.selected)):
            raise CrewAbilityError("Contributor was not in this payment")
        return {
            "power_cost_event_id": self.event_id,
            "power_cost_actor": self.plan.seat,
            "power_cost_kind": self.plan.kind,
            "power_cost_permanent": {"reference": self.recipient, "logical_object_id": self.plan.source_logical_object_id},
            "main_phase_power_cost": card.controller in self.main_phase_members,
        }


def _power_tap_occurrence(host, plan: CrewCostPlan, source) -> PowerTapOccurrence | None:
    """Only a payment to the matching subtype can create a contributor grant."""
    from .rules.crew_capability_shapes import CONTRIBUTOR_BONUS_CAPABILITY, CONTRIBUTOR_BONUS_EVENT
    from .rules.event_subscriptions import event_has_capability_subscriber

    if (not plan.selected or getattr(host.state, "tap_state_event_version", None) != 1
            or not event_has_capability_subscriber(host, CONTRIBUTOR_BONUS_EVENT, CONTRIBUTOR_BONUS_CAPABILITY)):
        return None
    from .trigger_discovery import _event_programs_for_source, _program_trigger_ability_is_present

    for payer in plan.selected:
        _, current, observers = _event_programs_for_source(
            host, host.state.cards[payer.object_id], CONTRIBUTOR_BONUS_EVENT,
            source_zones=None, source_characteristics=None,
        )
        if any(CONTRIBUTOR_BONUS_CAPABILITY in program.capability_dependencies
               and _program_trigger_ability_is_present(program, current, grant=grant)
               for program, grant in observers):
            break
    else:
        return None
    _, subtypes, _ = host._type_parts(str(host._effective_card_data(source).get("type_line") or ""))
    if ("vehicle" if plan.kind == "crew" else "mount") not in subtypes:
        return None
    return PowerTapOccurrence(plan, source.ref)


def validated_power_cost_recipient(host, item):
    """Check a trigger against its committed payment, even after the activation disappears."""
    from .rules.crew_capability_shapes import contributor_bonus_condition

    context = item.context
    kind = context.get("power_cost_kind")
    event_id = context.get("power_cost_event_id")
    paid = context.get("power_cost_permanent")
    payer_id = context.get("card_object_id")
    payer_ref = context.get("card")
    payer_identity = context.get("card_object_identity")
    if (item.kind not in ("triggered_ability", "triggered_ability_copy") or item.targets
            or context.get("event") != "permanent.tap" or kind not in ("crew", "saddle")
            or type(event_id) is not int or event_id <= 0 or payer_id != item.source_object_id
            or context.get("source_logical_object_id", payer_identity) != payer_identity
            or not isinstance(paid, Mapping) or set(paid) != {"reference", "logical_object_id"}
            or any(type(value) is not str or not value for value in (
                payer_id, payer_ref, payer_identity, paid["reference"], paid["logical_object_id"]))
            or paid["reference"] == payer_ref or paid["logical_object_id"] == payer_identity):
        raise ValueError("Expected the distinct permanent paid for by this contributor")
    payment = next((event for event in reversed(host.state.events) if event.event_id == event_id), None)
    if (payment is None or payment.code != "cost." + kind or context.get("power_cost_actor") != payment.actor
            or payment.active_player != context.get("active_player") or payment.phase != context.get("phase")
            or payment.step != context.get("step") or payment.details.get("source") != paid["reference"]):
        raise ValueError("Contribution lost its original cost event")
    members = payment.changed_objects
    refs = payment.details.get("objects")
    receipts = payment.details.get("contributor_receipts")
    if (not isinstance(receipts, (tuple, list)) or not isinstance(refs, (tuple, list))
            or len(receipts) != len(members) or len(refs) != len(members) or members.count(payer_id) != 1):
        raise ValueError("Expected one receipt per committed payer")
    index = members.index(payer_id)
    # This is a trigger restriction, not an intervening condition. A departed
    # team member must not change eligibility of an already-paid trigger.
    main = context.get("main_phase_power_cost")
    if type(main) is not bool or refs[index] != payer_ref or receipts[index] != _contribution_digest(
        kind, payment.actor, paid["reference"], paid["logical_object_id"], payer_id, payer_ref, payer_identity,
        context.get("controller"), main, payment.active_player, payment.phase,
    ):
        raise ValueError("Contribution identities differ from the payment")
    program = host.semantics.get(item.semantic_key)
    if (program is None
            or not ((kind == "crew" and program.event_condition == contributor_bonus_condition(include_saddle=False))
                    or (main and program.event_condition == contributor_bonus_condition(include_saddle=True)))):
        raise ValueError("Power cost does not satisfy this trigger")
    return paid


def _log_power_cost(host, plan, recipient, receipts=None):
    return host._log(
        plan.seat,
        f"cost.{plan.kind}",
        (
            f"{plan.seat} tapped {len(plan.selected)} creature(s) with "
            f"{plan.total_power} total power to {plan.kind} {recipient}."
        ),
        {
            "source": recipient,
            **({"contributor_receipts": receipts} if receipts is not None else {}),
            "threshold": plan.threshold,
            "total_power": plan.total_power,
            "objects": [
                candidate.object_ref for candidate in plan.selected
            ],
        },
        importance=1,
        changed_objects=[
            candidate.object_id for candidate in plan.selected
        ],
        changed_players=[plan.seat],
    )


def commit_crew_cost(
    host: CrewCostHost,
    plan: CrewCostPlan,
) -> list[str]:
    """Revalidate and atomically commit a prepared power tap cost."""

    source = host.state.cards.get(plan.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.controller != plan.seat
        or source.phased_out
        or source.logical_object_id != plan.source_logical_object_id
    ):
        raise CrewAbilityError(f"{plan.kind.title()} source changed before cost commitment")
    current = {
        candidate.object_id: candidate
        for candidate in crew_candidates(host, plan.seat, source, kind=plan.kind)
    }
    for expected in plan.selected:
        actual = current.get(expected.object_id)
        if actual != expected:
            raise CrewAbilityError(
                f"A selected {plan.kind.title()} creature changed before cost commitment"
            )
    reason = f"{plan.kind.title()} {plan.threshold} activation cost"
    for candidate in plan.selected:
        set_permanent_tapped(
            host,
            candidate.object_ref,
            actor=plan.seat,
            tapped=True,
            reason=reason,
            logical_object_id=candidate.logical_object_id,
            log=False,
            semantic_events=False,
        )
    _record_crew_payment(host, plan)
    members = tuple(host.state.cards[candidate.object_id] for candidate in plan.selected)
    payment = _power_tap_occurrence(host, plan, source)
    dispatch_tapped_cost_group(host, members, reason=reason, power_cost=payment)
    # Preserve the old event order for games without a contribution observer.
    if plan.selected and payment is None:
        _log_power_cost(host, plan, source.ref)
    return [candidate.object_id for candidate in plan.selected]


def pay_crew_cost(
    host: CrewCostHost,
    *,
    seat: str,
    source: Any,
    threshold: int,
    response: Mapping[str, Any],
    kind: str = "crew",
) -> tuple[list[str], FrozenMap]:
    plan = prepare_crew_cost(
        host,
        seat=seat,
        source=source,
        threshold=threshold,
        response=response,
        kind=kind,
    )
    paid = commit_crew_cost(host, plan)
    return paid, FrozenMap(plan.context_dict())


__all__ = [
    "CREW_CAPABILITY_ID",
    "CREW_HANDLER_ID",
    "CREW_MECHANIC_ID",
    "CrewAbilityError",
    "CANT_CREW_VEHICLES_KIND",
    "CrewPaymentReceipt",
    "CrewCandidate",
    "CrewCostHost",
    "CrewCostPlan",
    "OrdinaryCrewAbilitySpec",
    "available_crew_power",
    "commit_crew_cost",
    "compile_ordinary_crew_ability",
    "crew_candidates",
    "crew_contribution_allowed",
    "ordinary_crew_handler_descriptor",
    "pay_crew_cost",
    "prepare_crew_cost",
]
