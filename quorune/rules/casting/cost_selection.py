from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ...printed_mana_cost_model import cast_snow_mana_required
from ..action_proposals import thaw_json
from .model import CastProposalError, CastProposalRequest

if TYPE_CHECKING:
    from .proposal import CastProposalHost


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


__all__ = [
    "_AnnouncedPrice",
    "_face_down_price",
    "_legacy_commander_free_option",
    "_rules_authorized_cost_base",
    "_selected_cost_option",
    "_validate_declared_cost",
]
