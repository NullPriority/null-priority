from __future__ import annotations

from ...target_source import spell_targeting_source

import copy
from collections.abc import Mapping
from dataclasses import dataclass, replace
from .face_queries import (
    prospective_cast_card, cast_resolution_is_trusted, cast_offer_id, selected_cast_program,
    selected_cast_card_view, face_down_library_top_cast_permission,
)
from .aftermath import aftermath_cast_prohibition_reason
from .public_conditions import legendary_spell_cast_is_legal
from .disturb_costs import (
    current_exile_view_allowed, cast_view_zone_permission, disturb_back_cast_permission, more_than_meets_the_eye_back_face,
)
from ..prototype import compiled_prototype_spec
from .characteristic_methods import characteristic_cast_view,characteristic_program_key,characteristic_offer_fields
from ..fuse import fuse_source_cast_is_complete
from ..temporary_cast_timing import temporary_cast_timing_permissions
from typing import Any, Literal, Protocol

from ...aura import EnchantSpec, enchant_spec_to_dict, is_aura_type_line
from ...cast_lifecycles import (
    fixed_zone_cast_designation,
    fixed_zone_cast_timing_is_legal,
)
from ...cast_timing import commander_target_cast_requirement, type_line_has_card_type
from ...compiled_cast_timing import compiled_cast_timing_permissions, compiled_self_cast_restriction_reason
from ...compiled_cast_lifecycles import compiled_sneak_timing_permissions
from ...compiled_morph import compiled_fixed_mana_face_down_method_spec
from ...convoke import ConvokeError
from ...errors import GameRuleError
from ...morph import FACE_DOWN_CAST_METHODS, MORPH_CAST_METHOD
from ...printed_mana_cost_model import (
    PHYREXIAN_MANA_COST_VERSION, PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION, cast_snow_mana_required,
)
from ...semantic_runtime.static_cast_rules import (
    static_cast_prohibition_reason,
    static_cast_timing_permissions,
)
from ...targets import available_modes
from ..action_proposals import (
    ActionOffer,
    CastCostOption,
    CastProposal,
    freeze_json,
    thaw_json,
)
from ..casting_additional_costs import AdditionalCostError, CostXBinding
from ..modal_selection import (
    COMMANDER_CAST_MODE_LIMIT_FIELD, canonical_modes, commander_cast_mode_limit_matches,
    controls_wizard, wizard_cast_mode_limit_matches,
)
from .costs import CastCostHost, revalidate_convoke_payment
from .model import CastProposalError, CastProposalRequest, CastProposalResult


@dataclass(frozen=True, slots=True)
class AnnouncementRole:
    """Server-owned steps for CR 601.7 and 602.3. Never deserialize from a pilot.

    The scheduler retains only the current immutable cursor and supplies the
    authenticated seat separately. Steps are (field, delegated) in rules order.
    A joint step collects the controller's portion first, then the opponent's.
    """

    request: Any
    incarnation: str
    checkpoint: str
    eligible: tuple[str, ...]
    steps: tuple[tuple[str, bool], ...]
    opponent: str | None = None
    answers: tuple[Any, ...] = ()

    @classmethod
    def begin(cls, request, source, checkpoint, eligible, steps):
        from ..activation.model import ActivationProposalRequest

        if not isinstance(request, (CastProposalRequest, ActivationProposalRequest)):
            raise ValueError("Expected an announcement request")
        seats = cls._active_snapshot(eligible)
        if not seats or request.actor in seats:
            raise ValueError("Expected distinct eligible opponents")
        if not isinstance(checkpoint, str) or not checkpoint:
            raise ValueError("Missing announcement checkpoint")
        if isinstance(steps, (Mapping, set, frozenset, str, bytes)):
            raise ValueError("Expected ordered announcement steps")
        try:
            plan = tuple((key, delegated) for key, delegated in steps)
        except TypeError as exc:
            raise ValueError("Malformed announcement steps") from exc
        if (not any(delegated for _, delegated in plan)
                or any(type(key) is not str or key not in ("modes", "targets") or type(d) is not bool for key, d in plan)
                or len(set(plan)) != len(plan)
                or plan != tuple(sorted(plan, key=lambda step: (step[0], step[1])))):
            raise ValueError("Invalid announcement order")
        ref = request.card_ref if isinstance(request, CastProposalRequest) else request.source_ref
        if not source.logical_object_id or source.ref != ref:
            raise ValueError("Missing or mismatched source incarnation")
        response = request.response()
        for key, _ in plan:
            if key in response or (request.modes if key == "modes" else thaw_json(request.targets)):
                raise ValueError("Cannot precommit a pending choice")
        if any(key == "modes" for key, _ in plan) and (
            response.get("targets") or thaw_json(request.targets)
        ):
            raise ValueError("Targets must follow mode selection")
        return cls(request, source.logical_object_id, checkpoint, seats, plan,
                   seats[0] if len(seats) == 1 else None)

    @staticmethod
    def _active_snapshot(active):
        if active is None or isinstance(active, (str, bytes, Mapping, set, frozenset)):
            raise ValueError("Missing active seats")
        try:
            seats = tuple(active)
        except TypeError as exc:
            raise ValueError("Invalid active seats") from exc
        if any(type(s) is not str or not s or s != s.strip() for s in seats) or len(set(seats)) != len(seats):
            raise ValueError("Invalid active seats")
        return seats

    def prompt(self, viewer, *, active=None):
        if active is not None:
            active = self._active_snapshot(active)
        from types import SimpleNamespace
        source = SimpleNamespace(logical_object_id=self.incarnation,
                                 ref=getattr(self.request, "card_ref", getattr(self.request, "source_ref", None)))
        self._replay(self.request, source, self.checkpoint, active)
        return self._prompt(viewer, active=active)

    def _prompt(self, viewer, *, active=None):
        if active is not None:
            self._check(self.checkpoint, active)
        if self.opponent is not None and self.opponent not in self.eligible:
            raise ValueError("Ineligible announcing opponent")
        if self.opponent is None:
            if viewer != self.request.actor:
                return None
            seats = self.eligible if active is None else tuple(s for s in self.eligible if s in active)
            if not seats:
                raise ValueError("No remaining eligible opponent")
            return ("opponent", seats)
        if len(self.answers) == len(self.steps):
            return None
        field, delegated = self.steps[len(self.answers)]
        if viewer != (self.opponent if delegated else self.request.actor):
            return None
        return (field, ())

    def _check(self, checkpoint, active):
        if (checkpoint != self.checkpoint or self.request.actor not in active
                or (self.opponent is not None and self.opponent not in active)):
            raise ValueError("Stale announcement")

    @property
    def cursor(self):
        return (self.checkpoint, len(self.answers), self.opponent)

    def answer(self, seat, cursor, active, field, value):
        active = self._active_snapshot(active)
        self.prompt(seat, active=active)
        return self._answer(seat, cursor, active, field, value)

    def _answer(self, seat, cursor, active, field, value):
        if (type(seat) is not str or type(cursor) is not tuple or len(cursor) != 3
                or type(cursor[1]) is not int or cursor != self.cursor):
            raise ValueError("Stale announcement cursor")
        prompt = self._prompt(seat, active=active)
        if prompt is None or prompt[0] != field:
            raise ValueError("Not this seat's announcement")
        if field == "opponent":
            if type(value) is not str or value not in prompt[1]:
                raise ValueError("Ineligible opponent")
            return replace(self, opponent=value)
        if field == "modes":
            if not isinstance(value, list) or not all(type(v) is str and v for v in value):
                raise ValueError("Expected mode identifiers")
        else:
            # Do not coerce numbers to refs or accept nested pilot instructions.
            # The normal proposal target owner validates legality after binding.
            def refs(values):
                return type(values) is list and all(type(v) is str and v for v in values)

            if not refs(value) and not (
                type(value) is dict and all(
                    type(group) is str and group and refs(values)
                    for group, values in value.items()
                )
            ):
                raise ValueError("Expected explicit target references")
        if any(key == field for key, _ in self.steps[:len(self.answers)]):
            prior = thaw_json(self.answers[-1])
            if type(prior) is not type(value) or (isinstance(value, dict) and prior.keys() & value.keys()):
                raise ValueError("Ambiguous joint choice")
        return replace(self, answers=(*self.answers, freeze_json(value)))

    def _replay(self, request, source, checkpoint, active):
        from ..action_proposals import FrozenObject, FrozenArray

        if (type(self.steps) is not tuple or type(self.eligible) is not tuple
                or type(self.answers) is not tuple or len(self.answers) > len(self.steps)
                or any(type(step) is not tuple or len(step) != 2 for step in self.steps)):
            raise ValueError("Malformed announcement cursor")
        if active is None:
            active = (request.actor, *self.eligible)
        replay = type(self).begin(request, source, checkpoint, self.eligible, self.steps)
        if self.opponent is None:
            if replay.opponent is not None or self.answers:
                raise ValueError("Missing announcing opponent")
            return
        if replay.opponent is None:
            replay = replay._answer(request.actor, replay.cursor, active, "opponent", self.opponent)
        if type(self.opponent) is not str or replay.opponent != self.opponent:
            raise ValueError("Mismatched announcing opponent")
        for (key, delegated), answer in zip(self.steps[:len(self.answers)], self.answers, strict=True):
            seat = self.opponent if delegated else request.actor
            if type(answer) not in (FrozenObject, FrozenArray):
                raise ValueError("Expected frozen announcement answer")
            # Rebuild before thawing so duplicate restored group names cannot
            # silently overwrite the controller's portion of a joint choice.
            try:
                canonical = freeze_json(answer)
            except (TypeError, ValueError) as exc:
                raise ValueError("Malformed announcement answer") from exc
            if canonical != answer:
                raise ValueError("Noncanonical announcement answer")
            replay = replay._answer(seat, replay.cursor, active, key, thaw_json(answer))

    def bind(self, request, source, checkpoint, active):
        from ...util import stable_json

        active = self._active_snapshot(active)
        self._check(checkpoint, active)
        # Frozen dataclass equality alone treats 1, True and 1.0 as equivalent.
        from dataclasses import fields

        if (request != self.request
                or any(type(getattr(request, field.name)) is not type(getattr(self.request, field.name))
                       for field in fields(self.request))
                or source.logical_object_id != self.incarnation
                or source.ref != getattr(request, "card_ref", getattr(request, "source_ref", None))
                or any(stable_json(thaw_json(getattr(request, field.name))) !=
                       stable_json(thaw_json(getattr(self.request, field.name)))
                       for field in fields(self.request)
                       if field.name in {"submission", "targets", "authorized_cost_option"})
                or len(self.steps) != len(self.answers) or self.opponent is None):
            raise ValueError("Incomplete or mismatched announcement")
        # A restored checkpoint must satisfy the same order, shape and joint
        # choice constraints as live answers before either proposal consumes it.
        self._replay(request, source, checkpoint, active)
        submission = request.response()
        for (key, _), answer in zip(self.steps, self.answers, strict=True):
            part = thaw_json(answer)
            if key not in submission:
                submission[key] = part
            elif isinstance(part, list):
                submission[key].extend(part)
            else:
                submission[key].update(part)
        return replace(request, submission=freeze_json(submission),
                       modes=tuple(submission.get("modes") or ()),
                       targets=freeze_json(submission.get("targets") or {}))


def bind_announcement(host, request, source, error):
    return _bound_announcement(host, request, source, error)[0]


def _bound_announcement(host, request, source, error):
    """Resolve trusted scheduler state before either proposal reads its choices."""
    lookup = getattr(host, "pending_announcement", None)
    pending = lookup(request, source) if lookup is not None else None
    if pending is None:
        return request, None
    try:
        if (type(pending) is not tuple or len(pending) != 2
                or type(pending[0]) is not AnnouncementRole):
            raise ValueError("Malformed pending announcement")
        role, checkpoint = pending
        return role.bind(request, source, checkpoint, host.active_seats), role
    except ValueError as exc:
        raise error(str(exc), reason="invalid_announcement") from exc


@dataclass(frozen=True, slots=True)
class _CastXBinding(CostXBinding):
    """The stack, target count and additional payments share the quoted X."""

    @classmethod
    def from_request(cls, request):
        response = request.response()
        try:
            binding = cls(response.get("x"))
        except AdditionalCostError as exc:
            raise CastProposalError("Cast X must be a nonnegative integer", reason="invalid_cast_x") from exc
        if not binding.matches(request.x_value):
            raise CastProposalError("Changed cast X", reason="invalid_cast_x")
        option = response.get("cost_option")
        if (option is not None and (type(option) is not str or not option)
                or request.cost_option_id != option):
            raise CastProposalError("Specify one casting cost", reason="invalid_cast_option")
        return binding

    def validate(self, selected):
        from .additional_zone_costs import ANNOUNCED_PITCH_X
        from ...public_alternative_costs import ANNOUNCED_X_PITCH_POLICY

        policy = selected.get("x_value_policy")
        if policy == "zero" and self.declared:
            raise CastProposalError("Free mana X must be zero", reason="invalid_cast_x")
        if policy == ANNOUNCED_X_PITCH_POLICY and (
            self.value is None or not self.matches(selected.get(ANNOUNCED_PITCH_X))
        ):
            raise CastProposalError("Changed alternative price X", reason="invalid_cast_x")
        for field in ("announced_target_x", "announced_additional_x", "library_top_announced_x"):
            if field in selected and (type(selected[field]) is not int or selected[field] != self.declared):
                raise CastProposalError("Conflicting cast X", reason="invalid_cast_x")


def _strict_cast_declaration(state):
    return getattr(state, PRINTED_MANA_COST_VERSION_FIELD, None) in (
        STRICT_ANNOUNCED_CAST_X_VERSION, PHYREXIAN_MANA_COST_VERSION,
    )


def _submitted_choices(response: Mapping[str, Any]) -> str | None:
    """Seal pilot choices separately from resolved defaults and joint answers."""
    from hashlib import sha256
    from ...announced_damage import DAMAGE_ALLOCATION_FIELD
    from ...replicate_model import REPLICATE_COUNT_FIELD, REPLICATE_FIELD
    from ...util import stable_json

    fields = {"x", "y", "y_value", "cost_option", "declared_cost", "cast_method",
              "face", "targets", "modes", DAMAGE_ALLOCATION_FIELD,
              REPLICATE_COUNT_FIELD, REPLICATE_FIELD}
    values = {key: value for key, value in response.items()
              if key in fields or key.startswith(REPLICATE_COUNT_FIELD + "_")}
    return sha256(stable_json(values).encode()).hexdigest() if values else None


def _validate_spell_variables(response):
    # The printed compiler and effect reader currently bind only X. Never
    # acknowledge a second variable which the quote cannot account for.
    from ...activation_x import has_unbound_cost_variable

    if has_unbound_cost_variable(response):
        raise CastProposalError("Unsupported spell variable", reason="unsupported_spell_variable")


def validate_cast_commit_x(proposal: CastProposal, response: Mapping[str, Any], *, state) -> None:
    """Recheck the original declaration before reserving or paying anything."""
    _validate_spell_variables(response)
    details = thaw_json(proposal.details)
    if details.get("submitted_cast_choices") != _submitted_choices(response):
        raise CastProposalError("Changed cast submission", reason="stale_cast_declaration")
    if not _strict_cast_declaration(state):
        if "cast_declaration" in details:
            raise CastProposalError("Cast version changed", reason="stale_cast_declaration")
        return
    seal = details.get("cast_declaration")
    selected = details.get("selected_cost_option")
    if (not isinstance(seal, Mapping) or set(seal) != {"x", "cost_option", "version"}
            or type(seal["version"]) is not int or seal["version"] != getattr(state, PRINTED_MANA_COST_VERSION_FIELD)
            or not isinstance(selected, Mapping) or selected.get("id") != proposal.cost_option_id):
        raise CastProposalError("Missing or stale cast declaration", reason="stale_cast_declaration")
    try:
        binding = _CastXBinding(seal["x"])
    except AdditionalCostError as exc:
        raise CastProposalError("Malformed cast X", reason="invalid_cast_x") from exc
    if not binding.matches(response.get("x")):
        raise CastProposalError("Changed cast X", reason="invalid_cast_x")
    # A default selection or a legacy alias may differ from the resolved ID.
    option = seal["cost_option"]
    if (option is not None and (type(option) is not str or not option)
            or option != response.get("cost_option")):
        raise CastProposalError("Changed casting cost", reason="stale_cast_declaration")
    binding.validate(selected)


class CastProposalHost(CastCostHost, Protocol):
    semantics: Any
    state: Any

    def _check_priority(self, seat: str) -> None: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        owned_only: bool = False,
    ) -> Any: ...

    def _compiled_zone_cast_permission(self, seat: str, card: Any) -> bool: ...

    def _select_cast_face(
        self, record: Any, requested_face: str | None
    ) -> Mapping[str, Any] | None: ...
    def _sorcery_timing(self, seat: str) -> None: ...

    def _normalize_target_submission(self, value: Any) -> Any: ...

    def _validate_semantic_targets(
        self,
        seat: str,
        program: Any,
        submission: Any,
        *,
        modes: list[str],
        source_ref: str,
        acting_source: Any = None,
        target_schema: Mapping[str, Any] | None = None,
        announcing_targets: bool = False,
    ) -> tuple[list[str], Any]: ...

    def _target_snapshot(self, ref: str) -> Mapping[str, Any]: ...

    def _public_target_schema(
        self,
        seat: str,
        schema: Mapping[str, Any],
        *,
        source_ref: str,
        acting_source: Any = None,
        announcing_targets: bool = False,
    ) -> Mapping[str, Any] | None: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _compiled_enchant_spec(
        self,
        card: Any,
        *,
        face_name: str | None = None,
    ) -> EnchantSpec | None: ...

    def _trusted_generic_spell(self, record: Any) -> bool: ...

    def _cast_cost_options(
        self,
        seat: str,
        card: Any,
        program: Any,
        *,
        response: Mapping[str, Any] | None = None,
        hint: bool,
        force_without_mana_cost: bool = False,
        alternative_base: Mapping[str, Any] | None = None,
        cast_type_line: str | None = None,
        suppress_source_costs: bool = False,
        resolving_paid_zone: str | None = None,
        resolving_library_authority: bool = False,
        ignore_timing: bool = False,
    ) -> list[dict[str, Any]]: ...


def _zone_lifecycle_cast_timing_is_legal(
    host: CastProposalHost,
    seat: str,
    card: Any,
) -> bool:
    designation = fixed_zone_cast_designation(
        host.state,
        card,
        actor=seat,
    )
    return designation is None or fixed_zone_cast_timing_is_legal(
        host.state,
        designation,
        actor=seat,
    )


def _resolve_cast_source(host: CastProposalHost, request: CastProposalRequest) -> Any:
    if request.authorized_from_zone == "outside":
        if (not request.during_resolution or not request.ignore_priority or not request.ignore_timing
                or request.force_without_mana_cost or request.authorized_cost_option is not None
                or request.zones != ("outside",)):
            raise CastProposalError("An outside copy requires its ordinary resolving cast", reason="zone_permission")
        from ..named_card_copy import require_outside_cast_copy

        return require_outside_cast_copy(host, request.actor, request.card_ref)
    card = host._resolve_object(
        request.actor,
        request.card_ref,
        zones=set(request.zones),
        owned_only=False,
    )
    if not current_exile_view_allowed(host, request.actor, card):
        raise CastProposalError("Unavailable cast source", reason="zone_permission")
    if request.authorized_hand_incarnation is not None and (
        card.zone != "hand" or card.logical_object_id != request.authorized_hand_incarnation
    ):
        raise CastProposalError("The selected hand card changed incarnation", reason="stale_source")
    resolving_hand_authority = (
        card.zone == "hand" and request.authorized_from_zone == "hand"
        and request.during_resolution
        and (request.authorized_cost_option is not None or request.authorized_hand_incarnation is not None)
    )
    if card.zone in {"hand", "command"} and card.owner != request.actor and not resolving_hand_authority:
        raise CastProposalError(
            "A player may cast only their own cards from this zone",
            reason="wrong_owner",
        )
    if card.zone == "command" and not card.is_commander:
        raise CastProposalError(
            "Only this seat's commander cards may be cast from the command zone",
            reason="not_commander",
        )
    internally_authorized = (
        request.authorized_from_zone is not None
        and card.zone == request.authorized_from_zone
    )
    if (
        card.zone not in {"hand", "command"}
        and not internally_authorized
        and not face_down_library_top_cast_permission(host, request.actor, card, request.cast_method)
        and not cast_view_zone_permission(host,request.actor,selected_cast_card_view(host,card,request.required_face or request.face,request.cast_method))
    ):
        raise CastProposalError(
            f"Casting {card.printed_name} from {card.zone} is not authorized by a compiled zone permission.",
            reason="zone_permission",
        )
    return card


def _intrinsic_back_face_cast_allowed(host, request, card, face_name):
    if disturb_back_cast_permission(host, request.actor, card, face_name):
        return True
    return (
        request.cast_method is None
        and not request.force_without_mana_cost
        and request.authorized_cost_option is None
        and more_than_meets_the_eye_back_face(host, card, face_name) is not None
    )


def _cast_face(
    host: CastProposalHost,
    request: CastProposalRequest,
    record: Any,
    card: Any,
) -> Mapping[str, Any] | None:
    if request.cast_method=='fuse':
        if request.face is not None or request.required_face is not None:
            raise CastProposalError('Fuse selects both halves and cannot select a single face',reason='fuse_single_face')
        return None
    requested_face = request.required_face or request.face
    from ...preparation import preparation_cast_face
    requested_face=preparation_cast_face(card,record,requested_face)
    face = host._select_cast_face(record, requested_face)
    if (
        request.required_face is None
        and record.layout == "transform"
        and face is not None
        and record.faces
        and str(face.get("name") or "").casefold()
        != str(record.faces[0].get("name") or "").casefold()
        and not _intrinsic_back_face_cast_allowed(host, request, card, str(face.get('name') or ''))
    ):
        raise CastProposalError(
            "A transforming double-faced card's back face cannot be cast without a rules effect that specifically allows it",
            reason="transform_back_face",
        )
    if request.required_face is not None and (
        face is None
        or str(face.get("name") or "").casefold()
        != request.required_face.casefold()
    ):
        raise CastProposalError(
            "The rules effect no longer identifies that cast face",
            reason="stale_face_permission",
        )
    return face


def _validate_declared_cost(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    commander_tax: int,
    *,
    selected: Mapping[str, Any] | None = None,
) -> None:
    response = request.response()
    declared = response.get("declared_cost")
    if not declared or not host.state.config.strict_mana:
        return
    if selected is None:
        options, _ = host._compiled_printed_cost_options(
            request.actor, card, x_value=request.x_value, hint=False,
        )
    else:
        if cast_snow_mana_required(selected):
            raise CastProposalError("Snow costs require a server-offered cost option.", reason="declared_cost_mismatch")
        options = [selected]
    supplied = {
        "GENERIC": int(declared.get("GENERIC", 0)) + commander_tax,
        **{color: int(declared.get(color, 0)) for color in "WUBRGC"},
    }
    authoritative = [
        host._mana_vector(option["requirements"]) for option in options
    ]
    if supplied not in authoritative:
        expected = authoritative if selected is None else authoritative[0]
        raise CastProposalError(
            f"Pilot-declared casting cost {supplied} does not match authoritative cost {expected}.",
            reason="declared_cost_mismatch",
        )


def _legacy_commander_free_option(options):
    """Resolve the previous option ID through an exact currently payable typed price."""
    from ...public_alternative_costs import FixedPublicAlternativeCostSpec

    matches = []
    for option in options:
        value = option.to_dict().get("fixed_public_alternative_cost")
        if option.kind != "alternate" or not isinstance(value, Mapping):
            continue
        spec = FixedPublicAlternativeCostSpec.from_dict(value)
        if spec.condition.kind.value == "controlled_commander" and spec.cost_text == "{0}":
            matches.append(option)
    return matches[0] if len(matches) == 1 else None


@dataclass(frozen=True, slots=True)
class _AnnouncedPrice:
    """A legal declaration can still have an unpayable printed base (CR 118.6)."""

    printed: str | None
    option_id: str | None

    def require_payable_base(self, card_name: str) -> None:
        if not (self.printed or "").strip() and self.option_id in (None, "normal"):
            raise CastProposalError(
                f"{card_name} has no mana cost to pay.",
                status="unpayable",
                reason="absent_mana_cost",
            )


def _selected_cost_option(
    request: CastProposalRequest,
    options: tuple[Any, ...],
    *,
    card_name: str,
    mana_cost: str,
    strict_mana: bool,
    enforce_absent_cost: bool = True,
) -> Any:
    from .spree_costs import default_cast_cost_option_id

    option_id = request.cost_option_id or (default_cast_cost_option_id(options) if options else None)
    announced = _AnnouncedPrice(mana_cost, option_id)
    if strict_mana and enforce_absent_cost:
        announced.require_payable_base(card_name)
    if not options:
        if strict_mana:
            raise CastProposalError(
                f"{card_name} has no currently payable compiled casting cost ({mana_cost}).",
                status="unpayable",
                reason="mandatory_cost_unpayable",
            )
        raise CastProposalError(
            f"Supply declared_cost for {card_name} in non-strict mode.",
            status="unresolved",
            reason="unresolved_cost_semantics",
        )
    matches = [option for option in options if option.option_id == option_id]
    if len(matches) > 1:
        raise CastProposalError("Ambiguous casting price", reason="invalid_cast_option")
    selected = matches[0] if matches else None
    if selected is None and option_id == "commander_free":
        selected = _legacy_commander_free_option(options)
    if selected is None:
        raise CastProposalError(
            "The selected casting-cost option is not currently legal and payable",
            status="unpayable",
            reason="cost_option_unpayable",
        )
    return selected


def _validate_offer_fingerprint(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
) -> None:
    response = request.response()
    supplied = response.get("proposal_fingerprint")
    if not supplied:
        return
    advertised = build_cast_offer(
        host,
        request.actor,
        card,
        cast_method=request.cast_method,
        face_name=request.required_face or request.face,
    )
    expiry_revision = int(
        response.get(
            "expiry_revision",
            advertised.offer.expiry_revision if advertised.offer else -1,
        )
    )
    if (
        advertised.offer is None
        or host.state.revision not in {expiry_revision, expiry_revision + 1}
        or str(supplied)
        != replace(advertised.offer, expiry_revision=expiry_revision).fingerprint
    ):
        raise CastProposalError(
            "The advertised casting proposal is stale",
            reason="stale_proposal",
        )


def _spell_semantic_key(
    record: Any,
    face: Mapping[str, Any] | None,
) -> str:
    face_key = str(face.get("name") or "") if face else "front"
    return f"{record.oracle_id}:spell:{face_key}"


def _required_face_down_method_spec(
    host: CastProposalHost,
    card: Any,
    cast_method: str | None,
) -> Any | None:
    if cast_method is None or cast_method in {'prototype','fuse'}:
        return None
    method_spec = compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=cast_method,
    )
    if method_spec is None:
        raise CastProposalError(
            "This card has no current trusted fixed-mana face-down contract",
            reason=(
                "morph_contract_unavailable"
                if cast_method == MORPH_CAST_METHOD
                else "face_down_method_contract_unavailable"
            ),
        )
    return method_spec


def _rules_authorized_cost_base(
    request: CastProposalRequest,
    method_spec: Any | None,
) -> tuple[dict[str, Any] | None, bool]:
    from .face_queries import conflicting_cast_bases

    if conflicting_cast_bases(
        free=getattr(request, "force_without_mana_cost", False),
        fixed=request.authorized_cost_option is not None,
        face_down=method_spec is not None,
    ):
        raise CastProposalError(
            "A scoped cast cannot combine alternative bases",
            reason="conflicting_authorized_cost",
        )
    if request.authorized_cost_option is not None:
        # A resolving alternative replaces the mana base, while the spell's
        # additional costs and payment abilities remain applicable.
        return dict(thaw_json(request.authorized_cost_option)), False
    if method_spec is None:
        return None, False
    return _face_down_price(request.cast_method), True


def _face_down_price(method):
    return {
        "id": str(method),
        "kind": "alternate",
        "label": f"Cast face down using {str(method).title()}",
        "requirements": {"GENERIC": 3, **{color: 0 for color in "WUBRGC"}},
    }


def _bestow_rule_face(host, card, face):
    from ...compiled_bestow import compiled_fixed_mana_bestow_spec

    spec = compiled_fixed_mana_bestow_spec(host, card)
    if spec is None:
        return None
    # The static and temporary permission owners each apply continuous
    # effects. Give them the alternative base, never an already layered type.
    return {**(face or {}), "type_line": spec.cast_cost_option()["cast_type_line"]}


def _ordinary_branch(record, method_spec, prohibition, requirement):
    """Return ordinary timing and whether a separate Aura check is possible."""
    alternative = method_spec is None and any(
        str(keyword).casefold() == "bestow" for keyword in getattr(record, "keywords", ())
    )
    return (None if prohibition is not None else requirement), alternative


def _branch_prices(host, seat, card, face, options, ordinary, *, masked, ignore, x=None, hint=False):
    """Filter payable alternatives by their own qualities in offer and proposal."""
    from .turn_cast_grants import _bestow_type

    result = []
    for option in options:
        data = option.to_dict()
        if "bestow_fingerprint" not in data:
            if ordinary is not None:
                result.append(option)
            continue
        branch = None if masked else _bestow_rule_face(host, card, face)
        if branch is None:
            continue
        line = _bestow_type(host, seat, card, branch["type_line"])
        if line != data.get("cast_type_line") or type_line_has_card_type(line, "land"):
            continue
        blocked, permissions = _static_cast_rule_state(
            host, seat, card, face=branch, face_name=None, face_down=False,
            x_value=x, x_unannounced=hint, selected_price=data,
        )
        # Bestow's Aura target cannot satisfy a commander-spell target condition.
        if blocked is None and commander_target_cast_requirement(
                host.state, seat, line, permissions, ignore_timing=ignore) is False:
            result.append(option)
    return tuple(result)


def _eligible_prices(host, seat, card, face, line, options, ordinary, *, masked, ignore, x=None, hint=False):
    """Count and quote only choices that survive the same projection as the offer."""
    timed = _timed_prices(host, seat, card, face, line, options, skip=ignore or masked)
    return _branch_prices(host, seat, card, face, timed, ordinary,
                          masked=masked, ignore=ignore, x=x, hint=hint)


def _timed_prices(host, seat, card, face, type_line, options, *, skip):
    """Two conditional permissions cannot authorize each other's unpaid branch."""
    if skip or not options:
        return options
    from ...compiled_cast_timing import compiled_mana_surcharge_flash_spec
    from ...cast_timing import cast_timing_is_legal
    from .offering_costs import compiled_offering_spec

    surcharge = compiled_mana_surcharge_flash_spec(host, card) is not None
    offering = compiled_offering_spec(host, card) is not None
    # Match the provisional permission in _combined_cast_timing_permissions.
    # Zone authority is independent of the price supplying this timing.
    sneak = bool(compiled_sneak_timing_permissions(host, card, actor=seat))
    if not (surcharge or offering or sneak):
        return options
    independent = _combined_cast_timing_permissions(
        host, seat, card, face=face, face_down=False,
        face_name=str(face.get("name") or "") if face else None,
        include_surcharge=False, include_offering=False, include_sneak=False,
    )
    if cast_timing_is_legal(host.state, seat, type_line, independent):
        return options
    def eligible(option):
        data = option.to_dict()
        # The Aura has different characteristics. _branch_prices checks it
        # against its own permissions, including the selected payment.
        if "bestow_fingerprint" in data:
            return True
        paid = _paid_timing_sources(data)
        return ((surcharge and paid["include_surcharge"])
                or (offering and paid["include_offering"])
                or (sneak and paid["include_sneak"]))

    return tuple(option for option in options if eligible(option))


def _temporary_spell_permissions(host, actor, card, face, face_down):
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    selected = face.get("type_line") if face is not None else None
    projected = prospective_cross_zone_spell_type_line(
        host, card, actor, selected, include_self_characteristics=not face_down,
    )
    if projected is not None:
        face = {**(face or {}), "type_line": projected}
    return temporary_cast_timing_permissions(host, actor, card, face=face)


def _static_rule_face(
    face: Mapping[str, Any] | None,
    *,
    face_down: bool,
    host: CastProposalHost,
    card: Any,
    actor: str,
    face_down_method: str | None,
) -> Mapping[str, Any] | None:
    if not face_down:
        return face
    from ...compiled_cast_timing import prospective_mask_face
    return prospective_mask_face(host, card, actor, face_down_method)


def _combined_cast_timing_permissions(
    host: CastProposalHost,
    actor: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None,
    face_name: str | None,
    face_down: bool,
    face_down_method: str | None = None,
    include_classic: bool=True,
    include_surcharge: bool=True,
    include_offering: bool=True,
    include_sneak: bool=True,
) -> tuple[Any, ...]:
    from ...cast_timing import CLASSIC_FLASH_HANDLER,SURCHARGE_FLASH_HANDLER
    from ...compiled_cast_timing import owned_off_battlefield_flash_permissions
    from .offering_costs import offering_timing_permissions
    printed = (
        ()
        if face_down
        else compiled_cast_timing_permissions(
            host,
            card,
            face_name=face_name,
            actor=actor,
            exclude_handler_ids=(() if include_classic else (CLASSIC_FLASH_HANDLER,))
                +(() if include_surcharge else (SURCHARGE_FLASH_HANDLER,)),
        )
    )
    from ...cast_timing import canonical_cast_timing_permissions

    return canonical_cast_timing_permissions((
        *printed,
        *owned_off_battlefield_flash_permissions(host, card, actor, face_down_method=face_down_method),
        *(
            ()
            if face_down or not include_sneak
            else compiled_sneak_timing_permissions(host, card, actor=actor)
        ),
        *(() if face_down or not include_offering else offering_timing_permissions(host, actor, card)),
        *static_cast_timing_permissions(host, actor, card, face=face),
        *_temporary_spell_permissions(host, actor, card, face, face_down),
    ))


def _paid_timing_sources(option):
    from ...cast_timing import SURCHARGE_FLASH_OPTION_FIELD
    from .offering_costs import OFFERING_FIELD

    from ...compiled_cast_lifecycles import selected_sneak_cost

    return dict(include_sneak=selected_sneak_cost(option),
                include_surcharge=SURCHARGE_FLASH_OPTION_FIELD in option,
                include_offering=OFFERING_FIELD in option)


def _static_cast_rule_state(
    host: CastProposalHost,
    actor: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None,
    face_name: str | None,
    face_down: bool,
    face_down_method: str | None = None,
    x_value: int | None = None,
    x_unannounced: bool = False,
    selected_price=None,
) -> tuple[str | None, tuple[Any, ...]]:
    rule_face = _static_rule_face(
        face, face_down=face_down, host=host, card=card, actor=actor, face_down_method=face_down_method,
    )
    return (
        aftermath_cast_prohibition_reason(host,card)
        or (None if face_down else compiled_self_cast_restriction_reason(
            host, actor, card, face_name=face_name))
        or static_cast_prohibition_reason(host, actor, card, face=rule_face, x_value=x_value,
                                          x_unannounced=x_unannounced, face_down=face_down),
        _combined_cast_timing_permissions(
            host,
            actor,
            card,
            face=rule_face,
            face_name=face_name,
            face_down=face_down,
            face_down_method=face_down_method,
            **(_paid_timing_sources(selected_price) if selected_price is not None else {}),
        ),
    )


def _classic_flash_proposal_details(host,request,card,face):
    from ..classic_flash import classic_flash_proposal_details
    return classic_flash_proposal_details(host,request,card,face,permission_query=_combined_cast_timing_permissions)


def _offered_face_down_method_spec(
    host: CastProposalHost,
    card: Any,
    cast_method: str | None,
) -> tuple[Any | None, str | None]:
    if cast_method not in FACE_DOWN_CAST_METHODS:
        return None, None
    specification = compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=cast_method,
    )
    if specification is not None:
        return specification, None
    return (
        None,
        "morph_contract_unavailable"
        if cast_method == MORPH_CAST_METHOD
        else "face_down_method_contract_unavailable",
    )


def _require_cast_window(host, request, card, type_line):
    if not legendary_spell_cast_is_legal(host, request.actor, type_line):
        raise CastProposalError(
            "Casting a legendary instant or sorcery requires a legendary creature or planeswalker you control",
            reason="legendary_spell_cast_restriction",
        )
    if (
        not request.ignore_timing
        and not _zone_lifecycle_cast_timing_is_legal(
            host, request.actor, card
        )
    ):
        raise CastProposalError(
            "This staged card cannot be cast in the current timing window",
            reason="zone_lifecycle_timing",
        )


def _cast_program_and_cost(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    record: Any,
    face: Mapping[str, Any] | None,
    binding: _CastXBinding | None,
) -> tuple[str, str, int, str, Any, CastCostOption, bool]:
    card=prospective_cast_card(host,card,str(face.get('name')) if face else None)
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    response = request.response()
    method_spec = _required_face_down_method_spec(
        host,
        card,
        request.cast_method,
    )
    type_line = (
        "Creature"
        if method_spec is not None
        else str(face.get("type_line") or "") if face else record.type_line
    )
    type_line = prospective_cross_zone_spell_type_line(
        host, card, request.actor, type_line, include_self_characteristics=method_spec is None,
    ) or type_line
    if method_spec is not None:
        mana_cost = "{3}"
    else:
        from .face_queries import current_printed_cast_mana_cost
        mana_cost = current_printed_cast_mana_cost(host, card, record)
    face_name = str(face.get("name") or "") if face else None
    static_prohibition, timing_permissions = _static_cast_rule_state(
        host,
        request.actor,
        card,
        face=face,
        face_name=face_name,
        face_down=method_spec is not None,
        face_down_method=request.cast_method if method_spec is not None else None,
        x_value=response.get("x"),
    )
    if response.get("protector") is not None:
        raise CastProposalError(
            "A Battle protector is chosen as the Battle enters, not while its spell is cast",
            reason="battle_protector_timing",
        )
    if type_line_has_card_type(type_line, "land"):
        raise CastProposalError(
            "A land card cannot be cast as a spell",
            reason="land_not_spell",
        )
    _require_cast_window(host, request, card, type_line)
    needs_commander = commander_target_cast_requirement(
        host.state, request.actor, type_line, timing_permissions, ignore_timing=request.ignore_timing,
    )
    needs_commander, alternative = _ordinary_branch(record, method_spec, static_prohibition, needs_commander)
    if needs_commander is None and not alternative:
        if static_prohibition is not None:
            raise CastProposalError("A current static rule prohibits casting this spell", reason=static_prohibition)
        host._sorcery_timing(request.actor)
        raise CastProposalError("Illegal cast timing", reason="timing")
    from ...commander_cast_counts import command_zone_tax
    commander_tax = command_zone_tax(host.state, request.actor, card)
    if method_spec is None:
        _validate_declared_cost(host, request, card, commander_tax)
    elif response.get("declared_cost") is not None:
        raise CastProposalError(
            "Face-down casting uses only its server-authored alternative cost",
            reason=(
                "morph_declared_cost"
                if request.cast_method == MORPH_CAST_METHOD
                else "face_down_method_declared_cost"
            ),
        )
    semantic_key,program=selected_cast_program(host,request,record,face,method_spec,card)
    raw_x = response.get("x")
    if raw_x is not None and type(raw_x) is not int and program is not None:
        from ...query_effect_amount_model import cast_x_runtime_dependencies
        from ...resolution_characteristic_model import DERIVED_CHARACTERISTIC_CAPABILITY

        if (DERIVED_CHARACTERISTIC_CAPABILITY in program.capability_dependencies
                and cast_x_runtime_dependencies(program.effects)):
            raise CastProposalError("Cast X must be a nonnegative integer", reason="invalid_cast_x")
    alternative_base, suppress_source_costs = _rules_authorized_cost_base(
        request,
        method_spec,
    )
    cost_query = dict(response=response, force_without_mana_cost=request.force_without_mana_cost,
        alternative_base=alternative_base, cast_type_line=type_line if method_spec is not None else None,
        suppress_source_costs=suppress_source_costs)
    if request.ignore_timing:cost_query['ignore_timing']=True
    resolving_library=(request.during_resolution and request.authorized_from_zone=='library'
        and request.force_without_mana_cost and request.ignore_timing)
    if resolving_library:cost_query['resolving_library_authority']=True
    if (request.during_resolution and request.authorized_from_zone in {"exile", "graveyard", "outside"}
            and request.authorized_cost_option is None and not request.force_without_mana_cost):
        cost_query["resolving_paid_zone"] = request.authorized_from_zone
    if request.cost_option_id is None:
        advertised = tuple(
            CastCostOption.from_dict(value)
            for value in host._cast_cost_options(request.actor, card, program, hint=True, **cost_query)
        )
        advertised = _eligible_prices(
            host, request.actor, card, face, type_line, advertised, needs_commander,
            masked=method_spec is not None, ignore=request.ignore_timing, x=response.get("x"),
        )
        if sum(
            option.kind == "additional_alternative"
            for option in advertised
        ) > 1:
            raise CastProposalError(
                "Select one of the advertised additional-cost branches",
                reason="cost_option_required",
            )
    options = tuple(
        CastCostOption.from_dict(value)
        for value in host._cast_cost_options(request.actor, card, program, hint=False, **cost_query)
    )
    options = _eligible_prices(host, request.actor, card, face, type_line, options, needs_commander,
        masked=method_spec is not None, ignore=request.ignore_timing, x=response.get("x"))
    if not options and static_prohibition is not None:
        raise CastProposalError("A current static rule prohibits casting this spell", reason=static_prohibition)
    if not options and needs_commander is None:
        raise CastProposalError("Illegal cast timing", reason="timing")
    selected = _selected_cost_option(
        request,
        options,
        card_name=card.printed_name,
        mana_cost=mana_cost,
        strict_mana=host.state.config.strict_mana,
        enforce_absent_cost=getattr(host.state, PRINTED_MANA_COST_VERSION_FIELD, None) is not None,
    )
    selected_cost = selected.to_dict()
    if "bestow_fingerprint" in selected_cost:
        needs_commander = False  # _branch_prices required independent timing.
    if binding is not None:
        binding.validate(selected_cost)
    _validate_declared_cost(host, request, card, commander_tax, selected=selected_cost)
    from .fixed_text_variant_costs import select_text_variant_proposal_program
    program = select_text_variant_proposal_program(host, card, program, selected_cost)
    semantic_key = program.key if program is not None else semantic_key
    return type_line, mana_cost, commander_tax, semantic_key, program, selected, needs_commander


def _cast_mode_selection_schema(host, seat, card, schema):
    """Use the same live 601.2b bounds for offers and accepted commands."""
    if not isinstance(schema, Mapping) or COMMANDER_CAST_MODE_LIMIT_FIELD not in schema:
        return schema
    if wizard_cast_mode_limit_matches(schema):
        return {**schema, "max_modes": 2 if controls_wizard(host, seat) else 1}
    if not commander_cast_mode_limit_matches(schema):
        raise ValueError("Malformed cast mode condition")

    from ...public_alternative_costs import (
        FixedPublicAlternativeCondition, FixedPublicAlternativeConditionKind,
        fixed_public_alternative_condition_met,
    )

    condition = FixedPublicAlternativeCondition(FixedPublicAlternativeConditionKind.CONTROLLED_COMMANDER, schema_version=2)
    maximum = 2 if fixed_public_alternative_condition_met(host, seat, card, condition.to_dict()) else 1
    return {**schema, "max_modes": maximum}


_CHOICE_DEPENDENCY_KEYS = frozenset({
    "enables_modes",
    "enables_cost_options",
    "requires_modes",
    "requires_any_mode",
    "requires_cost_options",
    "requires_additional_cost_kinds",
})


def _string_tuple_field(mapping: Mapping[str, Any], key: str, *, error_reason: str) -> tuple[str, ...]:
    if key not in mapping:
        return ()
    raw = mapping[key]
    if not isinstance(raw, (list, tuple)) or any(type(v) is not str or not v for v in raw):
        raise CastProposalError(f"Malformed dependency field {key!r}", reason=error_reason)
    return tuple(raw)


def _selected_additional_cost_kinds(option: Mapping[str, Any]) -> frozenset[str]:
    kinds: set[str] = set()
    for field in ("selected_additional_costs", "additional_costs"):
        entries = option.get(field)
        if isinstance(entries, (list, tuple)):
            for entry in entries:
                if isinstance(entry, Mapping) and type(entry.get("kind")) is str and entry["kind"]:
                    kinds.add(entry["kind"])
    return frozenset(kinds)


def _option_has_choice_dependencies(option: Mapping[str, Any]) -> bool:
    return bool(_CHOICE_DEPENDENCY_KEYS.intersection(option))


def solve_cast_choice_dependencies(
    selected_option: Mapping[str, Any],
    selected_modes: tuple[str, ...] | list[str],
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
) -> tuple[frozenset[str], frozenset[str]]:
    """Solve CR 601.4 mutually enabling step-601.2b choice dependencies.

    Returns ``(active_option_ids, active_mode_ids)`` for a self-consistent joint
    assignment where later choices (modes, alternative costs, optional
    additional costs) may enable earlier ones. Raises ``CastProposalError`` if
    any selected choice has an unsatisfied dependency or malformed descriptor.
    """
    option_id = selected_option.get("id")
    if type(option_id) is not str or not option_id:
        raise CastProposalError("Missing cost option id for dependency check", reason="unsatisfied_choice_dependency")
    all_options: dict[str, Mapping[str, Any]] = {option_id: selected_option}
    for peer in peer_options:
        if isinstance(peer, Mapping) and type(peer.get("id")) is str and peer["id"]:
            all_options.setdefault(peer["id"], peer)
    chosen_modes = frozenset(selected_modes)
    chosen_kinds = _selected_additional_cost_kinds(selected_option)
    # Fixed-point closure of enabled choices contributed by the selected option
    # (and any option it enables via CR 601.4 forward/mutual enabling).
    active_options: set[str] = {option_id}
    enabled_modes: set[str] = set()
    changed = True
    while changed:
        changed = False
        for oid in list(active_options):
            opt = all_options.get(oid)
            if opt is None:
                continue
            for mode_id in _string_tuple_field(opt, "enables_modes", error_reason="unsatisfied_choice_dependency"):
                if mode_id not in enabled_modes:
                    enabled_modes.add(mode_id)
                    changed = True
            for peer_id in _string_tuple_field(opt, "enables_cost_options", error_reason="unsatisfied_choice_dependency"):
                if peer_id not in active_options:
                    active_options.add(peer_id)
                    changed = True
    # Validate preconditions of every selected option in the joint assignment.
    for oid in active_options:
        opt = all_options.get(oid)
        if opt is None:
            continue
        req_modes = _string_tuple_field(opt, "requires_modes", error_reason="unsatisfied_choice_dependency")
        if req_modes and not set(req_modes) <= chosen_modes:
            raise CastProposalError(
                f"Cost option {oid!r} requires modes {list(req_modes)}",
                reason="unsatisfied_choice_dependency",
            )
        req_any_mode = _string_tuple_field(opt, "requires_any_mode", error_reason="unsatisfied_choice_dependency")
        if req_any_mode and not chosen_modes.intersection(req_any_mode):
            raise CastProposalError(
                f"Cost option {oid!r} requires one of modes {list(req_any_mode)}",
                reason="unsatisfied_choice_dependency",
            )
        req_opts = _string_tuple_field(opt, "requires_cost_options", error_reason="unsatisfied_choice_dependency")
        if req_opts and not set(req_opts) <= active_options:
            raise CastProposalError(
                f"Cost option {oid!r} requires cost options {list(req_opts)}",
                reason="unsatisfied_choice_dependency",
            )
        req_kinds = _string_tuple_field(
            opt, "requires_additional_cost_kinds", error_reason="unsatisfied_choice_dependency",
        )
        if req_kinds and not set(req_kinds) <= chosen_kinds:
            raise CastProposalError(
                f"Cost option {oid!r} requires additional cost kinds {list(req_kinds)}",
                reason="unsatisfied_choice_dependency",
            )
    return frozenset(active_options), frozenset(enabled_modes)


def _validate_choice_dependencies_601_4(
    selected_option: Mapping[str, Any],
    selected_modes: tuple[str, ...] | list[str],
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
    target_schema: Mapping[str, Any] | None = None,
) -> None:
    has_deps = _option_has_choice_dependencies(selected_option) or any(
        _option_has_choice_dependencies(opt) for opt in peer_options if isinstance(opt, Mapping)
    )
    mode_deps: dict[str, tuple[str, ...]] = {}
    if isinstance(target_schema, Mapping):
        for entry in target_schema.get("modes") or ():
            if isinstance(entry, Mapping) and type(entry.get("id")) is str and "requires_cost_options" in entry:
                mode_deps[entry["id"]] = _string_tuple_field(
                    entry, "requires_cost_options", error_reason="unsatisfied_choice_dependency",
                )
    if not has_deps and not mode_deps:
        return
    active_options, enabled_modes = solve_cast_choice_dependencies(
        selected_option, selected_modes, peer_options=peer_options,
    )
    for mode_id in selected_modes:
        if mode_id in mode_deps:
            required = set(mode_deps[mode_id])
            if not (required <= active_options) and mode_id not in enabled_modes:
                raise CastProposalError(
                    f"Mode {mode_id!r} requires one of cost options {sorted(required)}",
                    reason="unsatisfied_choice_dependency",
                )


def offer_choice_dependency_feasible(
    option: Mapping[str, Any],
    all_options: tuple[Mapping[str, Any], ...],
    available_mode_ids: frozenset[str],
) -> bool:
    """Return whether at least one CR 601.4 joint step-601.2b choice enables ``option``."""
    if not _option_has_choice_dependencies(option):
        return True
    try:
        solve_cast_choice_dependencies(
            option,
            tuple(sorted(available_mode_ids)),
            peer_options=all_options,
        )
        return True
    except CastProposalError:
        return False


def extract_proposal_cost_object_refs(selected_dict: Mapping[str, Any]) -> tuple[str, ...]:
    """Collect every explicitly chosen cost object ref in a cast proposal (CR 601.5)."""
    refs: list[str] = []

    def add(value: Any) -> None:
        if type(value) is str and value and value not in refs:
            refs.append(value)

    add(selected_dict.get("selected_exile_card"))
    for field in ("selected_tap_cost_cards", "delve_cards"):
        values = selected_dict.get(field)
        if isinstance(values, (list, tuple)):
            for value in values:
                add(value)
    convoke = selected_dict.get("convoke_payment")
    if isinstance(convoke, Mapping):
        for key in ("selected_refs", "cards"):
            values = convoke.get(key)
            if isinstance(values, (list, tuple)):
                for value in values:
                    add(value)
    waterbend = selected_dict.get("waterbend_payment")
    if isinstance(waterbend, Mapping):
        for key in ("selected_refs", "tap_refs", "cards"):
            values = waterbend.get(key)
            if isinstance(values, (list, tuple)):
                for value in values:
                    add(value)
    additional = selected_dict.get("selected_additional_costs")
    if isinstance(additional, (list, tuple)):
        for entry in additional:
            if not isinstance(entry, Mapping):
                continue
            add(entry.get("card"))
            cards = entry.get("cards")
            if isinstance(cards, (list, tuple)):
                for value in cards:
                    add(value)
    return tuple(refs)


def _validate_proposal_object_dependencies_601_5(
    host: CastProposalHost,
    seat: str,
    selected_dict: Mapping[str, Any],
    targets: list[str],
    target_schema: Mapping[str, Any] | None,
    response: Mapping[str, Any],
) -> tuple[str, ...]:
    """Validate proposal-wide CR 601.5 dependencies between targets/divisions and cost objects."""
    from ...announced_damage import DAMAGE_ALLOCATION_FIELD
    from ...object_query import exact_numeric_characteristic

    spec: Mapping[str, Any] | None = None
    if isinstance(selected_dict.get("object_dependencies"), Mapping):
        spec = selected_dict["object_dependencies"]
    elif isinstance(target_schema, Mapping) and isinstance(target_schema.get("object_dependencies"), Mapping):
        spec = target_schema["object_dependencies"]
    cost_refs = extract_proposal_cost_object_refs(selected_dict)
    if spec is None:
        return cost_refs
    allowed_keys = {
        "require_disjoint_from_cost_objects",
        "require_cost_object_target",
        "all_targets_in_cost_objects",
        "requires_cost_object_types",
        "target_count_bounded_by_cost_objects",
        "division_requires_cost_object_power",
    }
    if set(spec) - allowed_keys:
        raise CastProposalError("Malformed object_dependencies specification", reason="unsatisfied_object_dependency")
    cost_ref_set = set(cost_refs)
    target_set = set(targets)
    if spec.get("require_disjoint_from_cost_objects"):
        if not isinstance(spec["require_disjoint_from_cost_objects"], bool):
            raise CastProposalError("Invalid disjoint dependency flag", reason="unsatisfied_object_dependency")
        if target_set.intersection(cost_ref_set):
            raise CastProposalError(
                "Chosen target collides with a cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("require_cost_object_target"):
        if not isinstance(spec["require_cost_object_target"], bool):
            raise CastProposalError("Invalid cost-object target flag", reason="unsatisfied_object_dependency")
        if not cost_ref_set or not target_set.intersection(cost_ref_set):
            raise CastProposalError(
                "Targets must include a chosen cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("all_targets_in_cost_objects"):
        if not isinstance(spec["all_targets_in_cost_objects"], bool):
            raise CastProposalError("Invalid all-targets dependency flag", reason="unsatisfied_object_dependency")
        if not (target_set <= cost_ref_set):
            raise CastProposalError(
                "Every chosen target must be a chosen cost object",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("target_count_bounded_by_cost_objects"):
        if not isinstance(spec["target_count_bounded_by_cost_objects"], bool):
            raise CastProposalError("Invalid target-count bound flag", reason="unsatisfied_object_dependency")
        if len(targets) > len(cost_refs):
            raise CastProposalError(
                "Target count exceeds chosen cost objects",
                reason="unsatisfied_object_dependency",
            )
    resolved_cost_objects = []
    if spec.get("requires_cost_object_types") is not None or spec.get("division_requires_cost_object_power"):
        for ref in cost_refs:
            try:
                obj = host._resolve_object(
                    seat, ref, zones={"battlefield", "hand", "graveyard", "exile"}, owned_only=False,
                )
            except GameRuleError as exc:
                raise CastProposalError(
                    f"Cost object {ref!r} is unavailable for dependency check",
                    reason="unsatisfied_object_dependency",
                ) from exc
            resolved_cost_objects.append(obj)
    req_types = spec.get("requires_cost_object_types")
    if req_types is not None:
        if not isinstance(req_types, (list, tuple)) or not req_types or any(type(t) is not str or not t for t in req_types):
            raise CastProposalError("Invalid requires_cost_object_types", reason="unsatisfied_object_dependency")
        wanted = {t.casefold() for t in req_types}
        matched_type = False
        for obj in resolved_cost_objects:
            effective = host._effective_card_data(obj)
            types, _, _ = host._type_parts(str(effective.get("type_line") or ""))
            if wanted.intersection(t.casefold() for t in types):
                matched_type = True
                break
        if not matched_type:
            raise CastProposalError(
                f"No chosen cost object matches required types {sorted(wanted)}",
                reason="unsatisfied_object_dependency",
            )
    if spec.get("division_requires_cost_object_power"):
        if not isinstance(spec["division_requires_cost_object_power"], bool):
            raise CastProposalError("Invalid division power bound flag", reason="unsatisfied_object_dependency")
        allocation = response.get(DAMAGE_ALLOCATION_FIELD)
        if not isinstance(allocation, Mapping):
            raise CastProposalError("Missing division allocation for cost-object check", reason="unsatisfied_object_dependency")
        total_alloc = 0
        for value in allocation.values():
            if type(value) is not int or value < 0:
                raise CastProposalError("Malformed division allocation value", reason="unsatisfied_object_dependency")
            total_alloc += value
        total_power = 0
        for obj in resolved_cost_objects:
            effective = host._effective_card_data(obj)
            try:
                power = exact_numeric_characteristic(obj, effective, "power")
            except ValueError as exc:
                raise CastProposalError("Indeterminate cost object power", reason="unsatisfied_object_dependency") from exc
            total_power += max(0, int(power))
        if total_alloc > total_power:
            raise CastProposalError(
                f"Distributed amount {total_alloc} exceeds cost-object power {total_power}",
                reason="unsatisfied_object_dependency",
            )
    return cost_refs


def _cast_targets_and_tap_costs(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    program: Any,
    selected: CastCostOption,
    aura_target_schema: Mapping[str, Any] | None,
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
) -> tuple[
    dict[str, Any],
    list[str],
    Any,
    dict[str, Any],
    list[str],
    Mapping[str, Any] | None,
    list[str],
]:
    selected_dict = selected.to_dict()
    from .additional_tap_costs import reject_unbound_teamwork
    try:
        reject_unbound_teamwork(selected_dict)
        reject_unbound_teamwork(request.response())
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="unbound_teamwork") from exc
    try:
        revalidate_convoke_payment(host, request.actor, selected_dict)
    except ConvokeError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="stale_convoke_payment",
        ) from exc
    target_schema = (
        copy.deepcopy(dict(selected_dict["target_schema"]))
        if isinstance(selected_dict.get("target_schema"), Mapping)
        else copy.deepcopy(dict(aura_target_schema))
        if aura_target_schema is not None
        else None
    )
    from ...pawprint_modes import PAWPRINT_RESULT_MODES, REPEATABLE_MODE_RESULT
    requested_modes = selected_dict.get(REPEATABLE_MODE_RESULT, selected_dict.get(PAWPRINT_RESULT_MODES, request.modes))
    announced_schema = _cast_mode_selection_schema(
        host, request.actor, card, target_schema if target_schema is not None else getattr(program, "target_schema", None),
    )
    targets, target_groups = host._validate_semantic_targets(
        request.actor,
        program,
        host._normalize_target_submission(request.response().get("targets")),
        modes=list(requested_modes),
        acting_source=spell_targeting_source(host, card, reserve_graveyard_departure=True), source_ref=card.ref,
        target_schema=announced_schema,
        announcing_targets=True,
    )
    selected_modes = (
        list(
            canonical_modes(
                announced_schema,
                requested_modes,
                require_modes=bool(available_modes(announced_schema)),
            )
        )
        if announced_schema is not None
        else []
    )
    if "splice_modes" in selected_dict:
        selected_modes = selected_dict["splice_modes"]
    _validate_choice_dependencies_601_4(
        selected_dict,
        selected_modes,
        peer_options=peer_options,
        target_schema=announced_schema,
    )
    _validate_proposal_object_dependencies_601_5(
        host,
        request.actor,
        selected_dict,
        targets,
        announced_schema,
        request.response(),
    )
    snapshots = {ref: host._target_snapshot(ref) for ref in targets}
    from .additional_tap_costs import validate_fixed_tap_payment
    try:validate_fixed_tap_payment(host,request.actor,card,selected_dict)
    except ValueError as exc:raise CastProposalError(str(exc),status='unpayable',reason='stale_fixed_tap_cost') from exc
    tap_refs: list[str] = []
    for tap_ref in selected_dict.get("selected_tap_cost_cards", []):
        tap_card = host._resolve_object(
            request.actor,
            str(tap_ref),
            zones={"battlefield"},
            owned_only=False,
        )
        if tap_card.controller != request.actor or tap_card.tapped or tap_card.ref in tap_refs:
            raise CastProposalError(
                f"{tap_card.ref} is no longer available for a tap cost",
                status="unpayable",
                reason="tap_cost_unpayable",
            )
        tap_refs.append(tap_card.ref)
    return (
        selected_dict,
        targets,
        target_groups,
        snapshots,
        tap_refs,
        target_schema,
        selected_modes,
    )


def _aura_spell_target_schema(
    *,
    type_line: str,
    enchant_spec: EnchantSpec | None,
) -> Mapping[str, Any] | None:
    if not is_aura_type_line(type_line):
        return None
    if enchant_spec is None:
        raise CastProposalError(
            "This Aura lacks one trusted compiled Enchant descriptor",
            status="unresolved",
            reason="unresolved_aura_enchant_descriptor",
        )
    return enchant_spec.target_schema()


def _commander_flash_target_schema(schema, selected):
    from ...enchant_spec import SimpleEnchantSpec

    if schema != SimpleEnchantSpec("creature").target_schema() or isinstance(
        selected.to_dict().get("target_schema"), Mapping,
    ):
        raise CastProposalError("Commander-target timing requires one ordinary creature Aura target",
                                reason="commander_target_timing")
    return {**schema, "commander": True}


def _verify_commander_flash_target(host, seat, source, selected, schema, targets):
    scoped = _commander_flash_target_schema(schema, selected)
    offered = host._public_target_schema(
        seat, scoped, acting_source=spell_targeting_source(host, source, reserve_graveyard_departure=True),
        source_ref=source.ref, announcing_targets=True,
    )
    if len(targets) != 1 or offered is None or targets[0] not in offered.get("legal_refs", ()):
        raise CastProposalError("Casting at this time requires a legal commander target",
                                reason="commander_target_timing")


def _cast_actor(card, seat):
    from ...object_query import ObjectQueryError, contextual_you

    try:
        return contextual_you(card, attempting_player=seat)
    except ObjectQueryError as exc:
        raise CastProposalError("Invalid would-be caster", reason="invalid_actor") from exc


def _cast_identity(card):
    return card.object_id, card.logical_object_id, card.zone


def _recheck_cast_source(host, request, identity):
    # Re-resolve the physical source, including conditional grants. A projected
    # face is never itself authorization to move that object to the stack.
    if _cast_identity(_resolve_cast_source(host, request)) != identity:
        raise CastProposalError("The cast source changed", reason="stale_source")


def build_cast_proposal(
    host: CastProposalHost,
    request: CastProposalRequest,
) -> CastProposal:
    """Build a complete immutable executable cast plan without mutation."""

    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(request.actor, host.state)
    except ObjectQueryError as exc:
        raise CastProposalError("Invalid attempting player", reason="invalid_actor") from exc
    if not request.ignore_priority:
        host._check_priority(request.actor)
    response = request.response()
    _validate_spell_variables(response)
    submitted = _submitted_choices(response)
    binding = None
    if _strict_cast_declaration(host.state):
        binding = _CastXBinding.from_request(request)
    if response.get("semantic_key") is not None:
        raise CastProposalError(
            "Pilots cannot select semantic program identifiers",
            reason="pilot_semantic_key",
        )
    if "prepare_splice" in response and response["prepare_splice"] is not False:
        raise CastProposalError("Splice requires its offered announcement choice", reason="splice_announcement_required")
    card = _resolve_cast_source(host, request)
    identity = _cast_identity(card)
    caster = _cast_actor(card, request.actor)
    request, role = _bound_announcement(host, request, card, CastProposalError)
    _validate_spell_variables(request.response())
    if request.actor != caster:
        raise CastProposalError("Announcement changed player", reason="invalid_actor")
    response = request.response()
    record = host.card_record(card)
    if not record:
        raise CastProposalError("Cannot cast a custom token", reason="custom_token")
    card,record=characteristic_cast_view(host,card,record,request.cast_method)
    face = (
        None
        if request.cast_method in FACE_DOWN_CAST_METHODS
        else _cast_face(host, request, record, card)
    )
    _validate_offer_fingerprint(host, request, card)
    (
        type_line,
        mana_cost,
        commander_tax,
        semantic_key,
        program,
        selected,
        needs_commander,
    ) = _cast_program_and_cost(host, request, card, record, face, binding)
    enchant_spec = host._compiled_enchant_spec(
        card,
        face_name=(str(face.get("name") or "") if face else None),
    )
    aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    cast_view = prospective_cast_card(host, card, str(face.get("name")) if face else None)
    (
        selected_dict,
        targets,
        target_groups,
        snapshots,
        tap_refs,
        target_schema,
        selected_modes,
    ) = _cast_targets_and_tap_costs(
        host,
        request,
        cast_view,
        program,
        selected,
        aura_target_schema,
    )
    from ...announced_damage import cast_allocation_details
    from .face_queries import typed_mana_spend_details
    allocation = cast_allocation_details(
        target_schema if target_schema is not None else getattr(program, "target_schema", None), targets, response,
    )
    requirements = host._mana_vector(selected_dict["requirements"])
    if selected_dict.get("cast_type_line"):
        type_line = str(selected_dict["cast_type_line"])
    # CR 601.6 ends the legality window after division and before payment.
    # Reuse the selected face and X. Never reopen timing during payment.
    _recheck_cast_source(host, request, identity)
    _require_cast_window(host, request, card, type_line)
    if role is not None:
        # A delegated answer cannot survive the chosen opponent leaving
        # during target validation. The scheduler must restart the decision.
        try:
            role._check(role.checkpoint, role._active_snapshot(host.active_seats))
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="invalid_announcement") from exc
    masked = request.cast_method in FACE_DOWN_CAST_METHODS
    rule_face = face
    if "bestow_fingerprint" in selected_dict:
        rule_face = _bestow_rule_face(host, cast_view, face)
        if rule_face is None:
            raise CastProposalError("Bestow authority expired", reason="stale_source")
    prohibition, permissions = _static_cast_rule_state(
        host, caster, cast_view, face=rule_face,
        face_name=str(face.get("name") or "") if face else None,
        face_down=masked, face_down_method=request.cast_method if masked else None,
        x_value=response.get("x"), selected_price=selected_dict,
    )
    if prohibition is not None:
        raise CastProposalError("A current static rule prohibits casting this spell", reason=prohibition)
    final_requirement = commander_target_cast_requirement(
        host.state, caster, type_line, permissions, ignore_timing=request.ignore_timing,
    )
    if final_requirement is None or type_line_has_card_type(type_line, "land"):
        raise CastProposalError("Illegal final cast timing", reason="timing")
    if needs_commander or final_requirement:
        _verify_commander_flash_target(host, caster, cast_view, selected, aura_target_schema, targets)
    from ..fixed_payment_groups import FIXED_DISCARD_SACRIFICE_ORDER
    from ...adventure import adventure_cast_permission
    adventure_recast = card.zone == "exile" and adventure_cast_permission(host, caster, cast_view)
    proposal = CastProposal(
        seat=caster,
        card_ref=card.ref,
        object_id=card.object_id,
        origin=card.zone,
        face=str(face.get("name")) if face else None,
        type_line=type_line,
        semantic_key=semantic_key,
        cost_option_id=selected.option_id,
        requirements=freeze_json(requirements),
        targets=tuple(targets),
        target_groups=freeze_json(target_groups),
        target_snapshots=freeze_json(snapshots),
        tap_cost_refs=tuple(tap_refs),
        details=freeze_json(
            {
                **({"submitted_cast_choices": submitted} if submitted else {}),
                **_classic_flash_proposal_details(host,request,card,face),
                **typed_mana_spend_details(host, cast_view, type_line, actor=caster,
                    use_selected_type=bool(selected_dict.get("cast_type_line")) or request.cast_method in FACE_DOWN_CAST_METHODS),
                **allocation,
                **({"cast_declaration": {
                    "version": getattr(host.state, PRINTED_MANA_COST_VERSION_FIELD),
                    "x": binding.value,
                    "cost_option": request.cost_option_id,
                }} if binding is not None else {}),
                **({"adventure_recast": True} if adventure_recast else {}),
                "cast_authority": {
                    "actor": caster,
                    "incarnation": identity[1],
                    "payment_order": selected_dict.get(FIXED_DISCARD_SACRIFICE_ORDER),
                },
                "selected_cost_option": selected_dict,
                "selected_modes": selected_modes,
                "target_schema_override": target_schema,
                "aura_spell": aura_target_schema is not None,
                "aura_enchant_spec": (
                    enchant_spec_to_dict(enchant_spec)
                    if enchant_spec is not None
                    else None
                ),
                "commander_tax": commander_tax,
                "mana_cost": mana_cost,
                "during_resolution": request.during_resolution,
                **({'resolving_library_authority':True} if request.during_resolution
                    and request.authorized_from_zone=='library' and request.force_without_mana_cost
                    and request.ignore_timing else {}),
                "cast_method": request.cast_method,
                **({'prototype':compiled_prototype_spec(host,card).to_dict()} if request.cast_method=='prototype' else {}),
                **({'fuse':card.annotations['fused_spell_characteristics']} if request.cast_method=='fuse' else {}),
                **(
                    {
                        (
                            "morph"
                            if request.cast_method == MORPH_CAST_METHOD
                            else "face_down_method"
                        ): compiled_fixed_mana_face_down_method_spec(
                            host,
                            card,
                            method=request.cast_method,
                        ).to_dict()
                    }
                    if request.cast_method in FACE_DOWN_CAST_METHODS
                    else {}
                ),
            }
        ),
    )
    # Seal the same canonical proposal consumed by commit, including the
    # announced vector, modes, grouped targets, division and payment order.
    details = thaw_json(proposal.details)
    details["announcement_fingerprint"] = proposal.fingerprint
    return replace(proposal, details=freeze_json(details))


def _cast_offer_payload(
    host: CastProposalHost,
    seat: str,
    card: Any,
    record: Any,
    face: Mapping[str, Any] | None,
    options: tuple[Any, ...],
    program: Any,
    aura_target_schema: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], tuple[Any, ...]]:
    public_options = []
    legal_options = []
    all_raw_options = tuple(option.to_dict() for option in options)
    for option, raw in zip(options, all_raw_options, strict=True):
        target_spec = (
            dict(raw["target_schema"])
            if isinstance(raw.get("target_schema"), Mapping)
            else dict(aura_target_schema)
            if aura_target_schema is not None
            else program.target_schema if program is not None else None
        )
        mode_ids = frozenset(
            entry["id"]
            for entry in (target_spec.get("modes") or () if isinstance(target_spec, Mapping) else ())
            if isinstance(entry, Mapping) and type(entry.get("id")) is str
        )
        if not offer_choice_dependency_feasible(raw, all_raw_options, mode_ids):
            continue
        public_schema = None
        if target_spec is not None:
            from ...announced_damage import preview_cast_allocation_schema
            announcement_spec = _cast_mode_selection_schema(host, seat, card, target_spec)
            target_spec = preview_cast_allocation_schema(announcement_spec, raw)
            public_schema = host._public_target_schema(
                seat, target_spec, acting_source=spell_targeting_source(host, card, reserve_graveyard_departure=True), source_ref=card.ref,
                announcing_targets=True,
            )
            if public_schema is None:
                continue
        projected = {
            key: copy.deepcopy(value)
            for key, value in raw.items()
            if key in {"id", "kind", "requirements", "snow", "choice_schema", "label", "permission_source"}
        }
        from ..optional_life_cost_model import optional_life_cost_amount
        from ...printed_mana_cost_model import printed_phyrexian_life_payment
        from .optional_life_costs import alternate_cast_life_amount
        life_payment = optional_life_cost_amount(raw) + printed_phyrexian_life_payment(raw) + alternate_cast_life_amount(raw)
        if life_payment:
            projected['additional_life']=life_payment
        if public_schema is not None:
            from .targeted_costs import public_payable_target_schema
            public_schema=public_payable_target_schema(public_schema,raw)
            from .announced_mana_value_targets import with_announced_target_ranges
            from .target_cardinality import public_target_count_schema
            public_schema = public_target_count_schema(public_schema, raw)
            public_schema = with_announced_target_ranges(host, public_schema, raw)
            projected["target_schema"] = public_schema
            from .targeted_costs import public_target_costs
            prices=public_target_costs(host,seat,raw,card=card,spell_program=program)
            if prices is not None:projected['target_costs']=prices
        public_options.append(projected)
        legal_options.append(option)
    cast_name = str(face.get("name") or "") if face else record.name
    cast_cost = str(face.get("mana_cost") or "") if face else record.mana_cost
    payload: dict[str, Any] = {
        "kind": "cast",
        "card": card.ref,
        "from": card.zone,
        "cost": cast_cost,
        "auto_pay": True,
        "cost_options": public_options,
    }
    from ..classic_flash import classic_flash_offer_fields
    payload.update(classic_flash_offer_fields(host,seat,card,face,permission_query=_combined_cast_timing_permissions))
    if face is not None:
        payload["face"] = cast_name
    if len(public_options) == 1 and public_options[0].get("target_schema"):
        payload["target_schema"] = copy.deepcopy(
            public_options[0]["target_schema"]
        )
    return payload, tuple(legal_options)


def _cast_offer_costs(host, seat, card, program, *, cast_method, face_down, type_line, declaration,
                      resolving_payment, resolving_origin):
    if resolving_payment == "free" and not face_down and more_than_meets_the_eye_back_face(host, card) is not None:
        return ()
    alternative = _face_down_price(cast_method) if face_down else None
    authority = {"force_without_mana_cost": True} if resolving_payment == "free" else (
        {"resolving_paid_zone": resolving_origin} if resolving_payment == "paid" else {})
    if resolving_payment is not None:authority['ignore_timing']=True
    if resolving_payment=='free' and resolving_origin=='library':authority['resolving_library_authority']=True
    return tuple(
        CastCostOption.from_dict(value)
        for value in host._cast_cost_options(
            seat, card, program, response=declaration, hint=True, alternative_base=alternative,
            cast_type_line=type_line if face_down else None, suppress_source_costs=face_down, **authority,
        )
    )


def _cast_offer_window_rejection(host, seat, card, resolving_payment, resolving_origin) -> CastProposalResult | None:
    """Check the resolving window and outside-copy authority before catalog lookup."""
    if not current_exile_view_allowed(host, seat, card):
        return CastProposalResult("unavailable", "zone_permission")
    if resolving_payment is not None and (
        card.zone != resolving_origin
        or resolving_payment not in ("free", "paid")
        or resolving_origin not in {"exile", "graveyard", "hand", "library", "outside", "command"}
        or resolving_origin == "command" and (card.owner != seat or not card.is_commander)
        or resolving_payment == "paid" and resolving_origin not in {"exile", "graveyard", "outside"}
    ):
        return CastProposalResult("unavailable", "zone_permission")
    if card.zone == "outside":
        if resolving_payment != "paid":
            return CastProposalResult("unavailable", "zone_permission")
        from ..named_card_copy import require_outside_cast_copy

        try:
            require_outside_cast_copy(host, seat, card.ref)
        except GameRuleError:
            return CastProposalResult("unavailable", "zone_permission")
    return None


def build_cast_offer(
    host: CastProposalHost,
    seat: str,
    card: Any,
    *,
    cast_method: str | None = None,
    face_name: str | None = None,
    splice_declaration: Mapping[str, Any] | None = None,
    resolving_payment: Literal["free", "paid"] | None = None,
    resolving_origin: Literal["exile", "graveyard", "hand", "library", "outside"] = "exile",
) -> CastProposalResult:
    """Use the casting proposal queries to advertise one executable action."""

    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(seat, host.state)
    except ObjectQueryError:
        return CastProposalResult("unavailable", "invalid_actor")
    try:
        seat = _cast_actor(card, seat)
    except CastProposalError as exc:
        return CastProposalResult(exc.status, exc.reason)
    rejection = _cast_offer_window_rejection(host, seat, card, resolving_payment, resolving_origin)
    if rejection is not None:
        return rejection
    record = host.card_record(card)
    if not record:
        return CastProposalResult("unavailable", "custom_token")
    try:card,record=characteristic_cast_view(host,card,record,cast_method)
    except CastProposalError as exc:return CastProposalResult(exc.status,exc.reason)
    method_spec, method_error = _offered_face_down_method_spec(
        host,
        card,
        cast_method,
    )
    if method_error is not None:
        return CastProposalResult("unavailable", method_error)
    from ...preparation import preparation_cast_face
    try:face_name=preparation_cast_face(card,record,face_name)
    except (ValueError,GameRuleError) as exc:return CastProposalResult('unavailable',str(exc))
    if cast_method=='fuse' and face_name is not None:return CastProposalResult('unavailable','fuse_single_face')
    front = host._select_cast_face(record,face_name) if record.faces and cast_method!='fuse' else None
    card=prospective_cast_card(host,card,face_name)
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    if (resolving_payment is None and card.zone not in {'hand', 'command'}
            and not face_down_library_top_cast_permission(host, seat, card, cast_method)
            and not cast_view_zone_permission(host, seat, card)):
        return CastProposalResult('unavailable','zone_permission')
    type_line = (
        "Creature"
        if method_spec is not None
        else str(front.get("type_line") or "") if front else record.type_line
    )
    type_line = prospective_cross_zone_spell_type_line(
        host, card, seat, type_line, include_self_characteristics=method_spec is None,
    ) or type_line
    if type_line_has_card_type(type_line, "land"):
        return CastProposalResult("unavailable", "land_not_spell")
    if resolving_payment is None and not _zone_lifecycle_cast_timing_is_legal(host, seat, card):
        return CastProposalResult("unavailable", "zone_lifecycle_timing")
    face_name = str(front.get("name") or "") if front else None
    static_prohibition, timing_permissions = _static_cast_rule_state(
        host,
        seat,
        card,
        face=front,
        face_name=face_name,
        face_down=method_spec is not None,
        face_down_method=cast_method if method_spec is not None else None,
        x_unannounced=True,
    )
    if not legendary_spell_cast_is_legal(host, seat, type_line):
        return CastProposalResult("unavailable", "legendary_spell_cast_restriction")
    needs_commander = commander_target_cast_requirement(
        host.state, seat, type_line, timing_permissions, ignore_timing=resolving_payment is not None,
    )
    needs_commander, alternative = _ordinary_branch(record, method_spec, static_prohibition, needs_commander)
    if needs_commander is None and not alternative:
        return CastProposalResult("unavailable", static_prohibition or "timing")
    semantic_key = (
        f"builtin:{cast_method}-face-down"
        if method_spec is not None
        else _spell_semantic_key(record, front)
    )
    semantic_key=characteristic_program_key(record,card,cast_method,semantic_key)
    program = None if method_spec is not None else host.semantics.get(semantic_key)
    if not fuse_source_cast_is_complete(host,card,program):return CastProposalResult('unresolved','fuse_source_incomplete')
    enchant_spec = host._compiled_enchant_spec(
        card,
        face_name=(
            None
            if method_spec is not None
            else str(front.get("name") or "") if front else None
        ),
    )
    try:
        aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    except CastProposalError as exc:
        return CastProposalResult(exc.status, exc.reason)
    if method_spec is None and host.state.config.semantic_policy == "trusted_only" and not cast_resolution_is_trusted(host,record,front,program):
        return CastProposalResult("unresolved", "semantic_policy_requires_trusted")
    options = _cast_offer_costs(host, seat, card, program, cast_method=cast_method, face_down=method_spec is not None,
        type_line=type_line, declaration=splice_declaration, resolving_payment=resolving_payment,resolving_origin=resolving_origin)
    options = _eligible_prices(host, seat, card, front, type_line, options, needs_commander,
        masked=method_spec is not None, ignore=resolving_payment is not None, hint=True)
    if not options and needs_commander is None:
        return CastProposalResult("unavailable", static_prohibition or "timing")
    if not options:
        return CastProposalResult("unpayable", "mandatory_cost_unpayable")
    if needs_commander:
        options = tuple(option for option in options
                        if "bestow_fingerprint" in option.to_dict()
                        or not isinstance(option.to_dict().get("target_schema"), Mapping))
        if not options:
            return CastProposalResult("unavailable", "commander_target_timing")
        try:
            ordinary = next((option for option in options if "bestow_fingerprint" not in option.to_dict()), None)
            if ordinary is not None:
                aura_target_schema = _commander_flash_target_schema(aura_target_schema, ordinary)
        except CastProposalError as exc:
            options = tuple(option for option in options if "bestow_fingerprint" in option.to_dict())
            if not options:
                return CastProposalResult(exc.status, exc.reason)
    payload, legal = _cast_offer_payload(
        host,
        seat,
        card,
        record,
        None if method_spec is not None else front,
        options,
        program,
        aura_target_schema,
    )
    if not legal:
        return CastProposalResult("unavailable", "mandatory_target_unavailable")
    if method_spec is not None:
        payload["cost"] = "{3}"
        payload["cast_method"] = cast_method
    from .splice_costs import splice_offer_fields
    payload.update(splice_offer_fields(host, seat, card, program, type_line=type_line,
        enabled=splice_declaration is None and method_spec is None))
    payload.update(characteristic_offer_fields(record,cast_method))
    cast_name = str(front.get("name") or "") if front else record.name
    cast_cost = str(front.get("mana_cost") or "") if front else record.mana_cost
    offer = ActionOffer(
        action_id=cast_offer_id(card,record,front,cast_method),
        action="cast",
        seat=seat,
        label=(
            f"Cast {cast_name} face down — {{3}}"
            if method_spec is not None
            else f"Cast {cast_name} — {cast_cost}"
            if cast_cost
            else f"Cast {cast_name}"
        ),
        expiry_revision=host.state.revision,
        payload=freeze_json(payload),
    )
    return CastProposalResult(
        status="payable",
        reason="payable",
        offer=offer,
        cost_options=legal,
    )


__all__ = [
    "CastProposalHost",
    "build_cast_offer",
    "build_cast_proposal",
]
