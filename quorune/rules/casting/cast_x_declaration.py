from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ...printed_mana_cost_model import (
    PHYREXIAN_MANA_COST_VERSION,
    PRINTED_MANA_COST_VERSION_FIELD,
    STRICT_ANNOUNCED_CAST_X_VERSION,
)
from ..action_proposals import CastProposal, thaw_json
from ..casting_additional_costs import AdditionalCostError, CostXBinding
from .model import CastProposalError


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


__all__ = [
    "_CastXBinding",
    "_strict_cast_declaration",
    "_submitted_choices",
    "_validate_spell_variables",
    "validate_cast_commit_x",
]
