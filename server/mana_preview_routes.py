"""Stateless, read-only, revision-pinned mana auto-tap preview endpoint."""

from __future__ import annotations

from hashlib import sha256
import json
from typing import TYPE_CHECKING, Any, Literal, Mapping, Protocol

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import Field

from quorune.cost_payments import _plan_funding
from quorune.mana import ManaPlanError, auto_plan_payment
from quorune.mana_followup import build_solver_followups, extort_followup_specs
from quorune.mana_restrictions import is_spell_mana_spend_context
from quorune.mana_source_counter_payment_model import MANA_AUTO_PAYMENT_PREFERENCE_VERSION
from quorune.mana_source_discovery import available_mana_sources
from quorune.mana_undo import mana_tag_for_ability
from quorune.protocol import PROTOCOL_VERSION
from quorune.runtime import GameActor, GameActorUnavailable, GameLifecycleConflict
from quorune.util import normalize_mana_bundle

from .request_auth import RequestRuntime, StrictModel, _bearer, _csrf, _guest, _runtime, _translate_store_error
from .store import StoreForbidden, StoreNotFound

if TYPE_CHECKING:
    from .native_game import NativeGames

class _PreviewRuntime(RequestRuntime, Protocol):
    native_games: NativeGames

    async def actor(self, game_id: str) -> GameActor: ...


class OptionalPaymentToggle(StrictModel):
    id: str
    enabled: bool = Field(strict=True)


class ManaPreviewRequest(StrictModel):
    protocol_version: Literal["3.0"] = PROTOCOL_VERSION
    game_id: str
    decision_id: str
    action_id: str
    capability: str
    expected_view_revision: int = Field(strict=True, ge=0)
    choices: dict[str, Any] = Field(default_factory=dict)
    optional_payments: list[OptionalPaymentToggle] = Field(default_factory=list)
    preferred_sources: list[str] = Field(default_factory=list)
    excluded_sources: list[str] = Field(default_factory=list)


def _nonzero_bundle(bundle: Mapping[str, int]) -> dict[str, int]:
    return {c: int(v) for c, v in bundle.items() if v}


def _plan_id(steps: list[dict[str, Any]], pool_spent: Mapping[str, int], optional_ids: list[str]) -> str:
    payload = json.dumps(
        {"steps": steps, "pool_spent": dict(pool_spent), "optional": sorted(optional_ids)},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return sha256(payload).hexdigest()[:16]


def _extract_requirements_for_offer(host: Any, seat: str, offer: Mapping[str, Any], choices: Mapping[str, Any]) -> tuple[dict[str, int], str | None, int]:
    cost_options = offer.get("cost_options") or ()
    selected_id = choices.get("cost_option")
    chosen = None
    if selected_id and cost_options:
        chosen = next((opt for opt in cost_options if isinstance(opt, Mapping) and opt.get("id") == selected_id), None)
    if chosen is None and cost_options:
        chosen = cost_options[0] if isinstance(cost_options[0], Mapping) else None
    raw_reqs = chosen.get("requirements") if isinstance(chosen, Mapping) else offer.get("requirements")
    if not isinstance(raw_reqs, Mapping):
        return {}, None, 0
    reqs = {str(k): int(v) for k, v in raw_reqs.items() if isinstance(v, int) and v > 0}
    snow_req = int(chosen.get("snow", 0)) if isinstance(chosen, Mapping) else 0
    spend_ctx = offer.get("spend_context") if isinstance(offer.get("spend_context"), str) else None
    return reqs, spend_ctx, snow_req


def _build_optional_costs(host: Any, seat: str, enabled_map: Mapping[str, bool], payable_extort: bool) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, spec in enumerate(extort_followup_specs(host, seat)):
        opt_id = f"extort:{spec.source_ref}:{index}"
        result.append({
            "id": opt_id,
            "kind": "extort",
            "source_ref": spec.source_ref,
            "label": f"Extort ({spec.source_name})",
            "mana_cost_text": "{W/B}",
            "payable": payable_extort,
            "selected": bool(enabled_map.get(opt_id, True)),
            "requires_separate_trigger_resolution": True,
        })
    return result


_NATIVE_QUOTE_ERROR_CODES = {
    "stale_revision": "stale_revision",
    "stale_view": "stale_revision",
    "stale_decision": "stale_revision",
    "stale_action": "stale_revision",
    "invalid_selection": "unpayable",
    "illegal_action": "unpayable",
}


def _capability_matches(host: Any, seat: str, capability: str) -> bool:
    expected_cap = host.permissions.capability_for(f"pilot:{seat}", actor=seat)
    return expected_cap is not None and expected_cap.token == capability


def _preview_response(
    ok: bool,
    code: str,
    expected_view_revision: int,
    decision_id: str,
    action_id: str,
    *,
    plans: list[dict[str, Any]] | None = None,
    optional_costs: list[dict[str, Any]] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "ok": ok,
        "code": code,
        "expected_view_revision": expected_view_revision,
        "decision_id": decision_id,
        "action_id": action_id,
        "plans": plans if plans is not None else [],
        "available_optional_costs": optional_costs if optional_costs is not None else [],
    }
    if reason is not None:
        payload["reason"] = reason
    return payload


def _preview_error(
    code: str,
    expected_view_revision: int,
    decision_id: str,
    action_id: str,
    reason: str,
    optional_costs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return _preview_response(
        False, code, expected_view_revision, decision_id, action_id,
        optional_costs=optional_costs, reason=reason,
    )


def _validate_preview_offer(
    host: Any,
    seat: str,
    decision_id: str,
    action_id: str,
    expected_view_revision: int,
    capability: str | None,
) -> tuple[Mapping[str, Any] | None, dict[str, Any] | None]:
    state = host.state
    if state.revision != expected_view_revision:
        return None, _preview_error(
            "stale_revision",
            expected_view_revision,
            decision_id,
            action_id,
            f"Expected revision {expected_view_revision}, current revision is {state.revision}",
        )
    decision = state.pending_decision
    if decision is None or decision.decision_id != decision_id:
        return None, _preview_error(
            "stale_revision", state.revision, decision_id, action_id, "The decision is no longer active.",
        )
    if capability is not None and not _capability_matches(host, seat, capability):
        return None, _preview_error(
            "unsupported",
            state.revision,
            decision_id,
            action_id,
            "Capability token does not match the active decision.",
        )
    legal_actions = decision.payload_by_actor.get(seat, {}).get("legal", {}).get("actions", ())
    offer = next((row for row in legal_actions if isinstance(row, Mapping) and row.get("id") == action_id), None)
    if offer is None:
        return None, _preview_error(
            "unsupported", state.revision, decision_id, action_id, "Action is not currently offered to this seat.",
        )
    return offer, None


def _build_preview_step(
    host: Any,
    state: Any,
    cards_by_ref: Mapping[str, Any],
    idx: int,
    step: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, int], dict[str, int], int, bool, bool, bool]:
    src_ref = str(step.get("source_ref") or step.get("source") or "")
    card = cards_by_ref.get(src_ref)
    src_name = host.display_name(card.object_id) if card is not None else src_ref
    spends = _nonzero_bundle(step.get("input", {}).get("payment", {}))
    bundle = _nonzero_bundle(step.get("bundle", {}))
    side_effects = step.get("side_effects", ())
    life_cost = sum(int(eff.get("amount", 0)) for eff in side_effects if eff.get("op") in {"damage_self", "pay_life"})
    life_kind = None
    requires_confirm = False
    if life_cost > 0:
        life_kind = "pay_life" if any(eff.get("op") == "pay_life" for eff in side_effects) else "damage"
        requires_confirm = True
    taps_source = step.get("tap_source", True) is not False
    consumes_source = any(eff.get("op") in {"sacrifice_self", "exile_self"} for eff in side_effects)
    if consumes_source:
        requires_confirm = True
    ability_id = str(step.get("input", {}).get("ability_id") or "")
    mana_tag = None
    if card is not None:
        abilities = host._activated_abilities(card)
        ab = next((a for a in abilities if a.ability_id == ability_id), None)
        if ab is None:
            ab = next((a for a in abilities if a.mana_ability), None)
        if ab is not None:
            mana_tag = mana_tag_for_ability(ab, state=state, side_effects=side_effects)
    if mana_tag is None:
        mana_tag = {
            "cr_rule": "605.3a",
            "kind": "filtered_tap" if spends else ("pure_tap" if taps_source else "costed_other"),
            "self_funding": not spends,
            "spends_mana": bool(spends),
            "reversible_if_unspent": bool(taps_source and not side_effects and not consumes_source),
            "has_side_effect": bool(side_effects),
            "fixed_output": True,
        }
    breaks_undo = bool(not mana_tag["reversible_if_unspent"])
    if breaks_undo:
        requires_confirm = True
    step_wire = {
        "step_index": idx,
        "source_ref": src_ref,
        "source_name": src_name,
        "ability_id": ability_id,
        "mana_tag": mana_tag,
        "spends_pool": spends,
        "produces": bundle,
        "life_cost": life_cost,
        **({"life_cost_kind": life_kind} if life_kind else {}),
        "taps_source": taps_source,
        "consumes_source": consumes_source,
        "triggers_mana_ability": bool(step.get("triggered_mana_option")),
        "breaks_undo_chain": breaks_undo,
        **({"breaks_undo_reason": "side_effect" if side_effects else "restriction_or_special"} if breaks_undo else {}),
    }
    return step_wire, spends, bundle, life_cost, taps_source, consumes_source, requires_confirm


def _check_extort_payable(
    extort_specs: Any,
    sources: tuple[Any, ...],
    tapped_refs: set[str],
    floating_after: Mapping[str, int],
) -> bool:
    if not extort_specs:
        return False
    rem_sources = tuple(src for src in sources if src.ref not in tapped_refs)
    for col in ("W", "B"):
        try:
            auto_plan_payment({col: 1}, rem_sources, starting_pool=floating_after, prefer_lower_life_cost=True)
            return True
        except ManaPlanError:
            continue
    return False


def _assemble_preview_plan(
    host: Any,
    seat: str,
    state: Any,
    plan: Any,
    starting_pool: Any,
    sources: tuple[Any, ...],
    extort_specs: Any,
    enabled_map: Mapping[str, bool],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    cards_by_ref = {card.ref: card for card in state.cards.values()}
    pool_after = normalize_mana_bundle(starting_pool)
    produced_total = normalize_mana_bundle(None)
    pool_spent = normalize_mana_bundle(plan.payment)
    steps_wire: list[dict[str, Any]] = []
    total_life = 0
    tapped_count = 0
    consumed_count = 0
    requires_confirm = False

    for idx, step in enumerate(plan.activations):
        step_wire, spends, bundle, life_cost, taps_source, consumes_source, step_confirm = _build_preview_step(
            host, state, cards_by_ref, idx, step,
        )
        for color, amt in spends.items():
            pool_after[color] -= amt
        for color, amt in bundle.items():
            pool_after[color] += amt
            produced_total[color] += amt
        total_life += life_cost
        tapped_count += int(taps_source)
        consumed_count += int(consumes_source)
        requires_confirm = requires_confirm or step_confirm
        steps_wire.append(step_wire)

    for color, amt in plan.payment.items():
        pool_after[color] -= amt
    for color, amt in plan.snow_payment.items():
        pool_after[color] -= amt
    floating_after = _nonzero_bundle({k: max(0, v) for k, v in pool_after.items()})

    # Check whether Extort ({W} OR {B}) stays payable from remaining sources + floating.
    tapped_refs = {s["source_ref"] for s in steps_wire}
    payable_extort = _check_extort_payable(extort_specs, sources, tapped_refs, floating_after)
    opt_costs = _build_optional_costs(host, seat, enabled_map, payable_extort)
    selected_opt_ids = [o["id"] for o in opt_costs if o["selected"]]
    label = f"Lowest pain ({total_life} life)" if total_life > 0 else "0 life cost"
    plan_wire = {
        "plan_id": _plan_id(steps_wire, _nonzero_bundle(pool_spent), selected_opt_ids),
        "label": label,
        "steps": steps_wire,
        "pool_spent": _nonzero_bundle(pool_spent),
        "produced": _nonzero_bundle(produced_total),
        "floating_after": floating_after,
        "total_life_cost": total_life,
        "tapped_count": tapped_count,
        "consumed_count": consumed_count,
        "is_default": True,
        "requires_confirmation": requires_confirm,
        "optional_costs": opt_costs,
    }
    return plan_wire, opt_costs


def _resolve_preview_solver_inputs(
    host: Any,
    seat: str,
    state: Any,
    offer: Mapping[str, Any],
    action_id: str,
    spend_ctx: str | None,
    excluded_sources: list[str] | None,
) -> tuple[tuple[Any, ...], Any, Any, Any, bool, Any, Any, bool]:
    excluded = set(excluded_sources or ())
    all_sources = tuple(available_mana_sources(host, seat, spend_context=spend_ctx))
    exclude_oids = {
        src.object_id for src in all_sources
        if src.ref in excluded or src.object_id in excluded
    }
    sources = tuple(
        src for src in all_sources
        if src.ref not in excluded and src.object_id not in excluded
    )
    starting_pool = host._spendable_mana_pool(seat, spend_ctx)
    starting_snow = host._snow_mana_pool(seat, spend_ctx)
    extort_specs = extort_followup_specs(host, seat)
    preference_version = getattr(state, "mana_auto_payment_preference_version", None)
    use_unified = bool(
        preference_version is not None
        and preference_version >= MANA_AUTO_PAYMENT_PREFERENCE_VERSION
    )
    is_spell = is_spell_mana_spend_context(spend_ctx) or offer.get("action") == "cast" or action_id.startswith("cast:")
    followups = build_solver_followups(host, seat, exclude_oids, ()) if (use_unified and is_spell) else ()
    funding = _plan_funding(host, seat, sources, spend_ctx)
    prefer_lower_life = preference_version in (1, 2, MANA_AUTO_PAYMENT_PREFERENCE_VERSION)
    return sources, starting_pool, starting_snow, extort_specs, use_unified, followups, funding, prefer_lower_life


def compute_mana_preview(
    host: Any,
    seat: str,
    *,
    decision_id: str,
    action_id: str,
    expected_view_revision: int,
    capability: str | None = None,
    choices: Mapping[str, Any] | None = None,
    optional_payments: Mapping[str, bool] | None = None,
    preferred_sources: list[str] | None = None,
    excluded_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Read-only, zero-mutation mana auto-tap preview matching the live solver."""
    state = host.state
    offer, error = _validate_preview_offer(
        host, seat, decision_id, action_id, expected_view_revision, capability,
    )
    if error is not None or offer is None:
        return error

    reqs, spend_ctx, snow_req = _extract_requirements_for_offer(host, seat, offer, choices or {})
    if not reqs and not snow_req:
        return _preview_response(True, "ok", state.revision, decision_id, action_id)

    enabled_map = dict(optional_payments or {})
    (
        sources, starting_pool, starting_snow, extort_specs,
        use_unified, followups, funding, prefer_lower_life,
    ) = _resolve_preview_solver_inputs(host, seat, state, offer, action_id, spend_ctx, excluded_sources)

    try:
        plan = auto_plan_payment(
            reqs, sources, starting_pool=starting_pool,
            snow_required=snow_req, starting_snow_pool=starting_snow,
            funding=funding, prefer_lower_life_cost=prefer_lower_life,
            use_unified_solver=use_unified, followups=followups,
            preferred_sources=preferred_sources or (),
        )
    except ManaPlanError as exc:
        return _preview_error(
            "unpayable", state.revision, decision_id, action_id,
            str(exc), _build_optional_costs(host, seat, enabled_map, False),
        )

    plan_wire, opt_costs = _assemble_preview_plan(
        host, seat, state, plan, starting_pool, sources, extort_specs, enabled_map,
    )
    return _preview_response(
        True, "ok", state.revision, decision_id, action_id,
        plans=[plan_wire], optional_costs=opt_costs,
    )


def register_mana_preview_routes(app: FastAPI) -> None:
    @app.post("/api/v1/games/{game_id}/mana-preview", dependencies=[Depends(_csrf)])
    async def mana_preview(
        game_id: str,
        body: ManaPreviewRequest,
        request: Request,
        guest: dict[str, Any] = Depends(_guest),
        runtime: _PreviewRuntime = Depends(_runtime),
    ) -> dict[str, Any]:
        try:
            guest_id = guest["guest_id"]
            _, seat = runtime.store.game_access(game_id, guest_id)
            if seat is None:
                raise HTTPException(status_code=403, detail="Only a seated player can preview payments")
            if body.game_id != game_id:
                raise HTTPException(status_code=422, detail="game_id does not match route")
            if game_id in runtime.native_games:
                if body.optional_payments or body.preferred_sources or body.excluded_sources:
                    raise HTTPException(status_code=422, detail="Use only the issued native payment fields.")
                quote = await runtime.native_games.quote_payment(
                    game_id, _bearer(request) or "", guest_id, seat,
                    revision=body.expected_view_revision, decision=body.decision_id, action=body.action_id,
                    capability=body.capability, choices=body.choices,
                )
                return _native_quote_response(body, quote)
            actor = await runtime.actor(game_id)
        except (StoreForbidden, StoreNotFound) as exc:
            raise _translate_store_error(exc) from exc
        except GameLifecycleConflict as exc:
            raise HTTPException(status_code=409, detail="Payment preview is unavailable for this match state") from exc
        except GameActorUnavailable as exc:
            raise HTTPException(status_code=503, detail="Native payment preview is unavailable") from exc
        session = getattr(actor, "session", None)
        host = getattr(session, "engine", None)
        if host is None:
            raise HTTPException(status_code=503, detail="Game session is unavailable")
        if not _capability_matches(host, seat, body.capability):
            raise HTTPException(status_code=403, detail="Invalid capability token")
        opt_map = {item.id: item.enabled for item in body.optional_payments}
        return compute_mana_preview(
            host,
            seat,
            decision_id=body.decision_id,
            action_id=body.action_id,
            expected_view_revision=body.expected_view_revision,
            capability=body.capability,
            choices=body.choices,
            optional_payments=opt_map,
            preferred_sources=body.preferred_sources,
            excluded_sources=body.excluded_sources,
        )


def _native_quote_response(body: ManaPreviewRequest, quote: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(quote, Mapping) or not isinstance(quote.get("ok"), bool):
        raise HTTPException(status_code=503, detail="Native payment quote is unavailable")
    if not quote["ok"]:
        raw_code = quote.get("code")
        if raw_code in {"unauthorized_capability", "foreign_pilot"}:
            raise HTTPException(status_code=403, detail="Invalid capability token")
        code = _NATIVE_QUOTE_ERROR_CODES.get(raw_code, "unsupported") if isinstance(raw_code, str) else "unsupported"
        return _preview_error(
            code, body.expected_view_revision, body.decision_id, body.action_id,
            "The native rules cannot extend this payment.",
        )
    can_finish = quote.get("can_finish")
    fields = quote.get("fields")
    if not isinstance(can_finish, bool) or not isinstance(fields, list):
        raise HTTPException(status_code=503, detail="Native payment quote is unavailable")
    response = _preview_response(True, "ok", body.expected_view_revision, body.decision_id, body.action_id)
    response["native_quote"] = {
        "can_finish": can_finish,
        "fields": fields,
        **({"price": quote["price"]} if "price" in quote else {}),
        **({"updates": quote["updates"]} if "updates" in quote else {}),
    }
    return response
