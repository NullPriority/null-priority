"""Semantic choice handler for Mishra, Claimed by Gix partner/attack-recipient selection."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..meld_model import MELD_PAIR_FIELD
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.attacking_card_entry import AttackingEntryRecipient
from ..rules.mishra_claimed_by_gix import (
    CAPABILITY,
    CHOICE_HANDLER_ID,
    CHOICE_OPERATION,
    MARKER_FIELD,
    MELD_PAIR,
    OPERATION,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _partner_rows(effect: Mapping) -> tuple[dict[str, str], ...]:
    raw = effect.get("partners") or ()
    rows = []
    for row in raw:
        if not isinstance(row, Mapping):
            raise SemanticChoiceError("Mishra meld partner list is malformed")
        ref = row.get("ref")
        oid = row.get("object_id")
        lid = row.get("logical_object_id")
        if any(type(v) is not str or not v for v in (ref, oid, lid)):
            raise SemanticChoiceError("Mishra meld partner identity is malformed")
        rows.append({"ref": ref, "object_id": oid, "logical_object_id": lid})
    if not rows:
        raise SemanticChoiceError("Mishra meld choice requires at least one eligible partner")
    return tuple(rows)


def _recipient_rows(effect: Mapping) -> tuple[AttackingEntryRecipient, ...]:
    raw = effect.get("recipients") or ()
    try:
        return tuple(AttackingEntryRecipient.from_dict(thaw_value(row)) for row in raw)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError("Mishra meld attack recipient list is malformed") from exc


def _live_recipients(query, actor: str) -> dict[str, AttackingEntryRecipient]:
    from .token_destination_plans import attacking_opponents

    opponents = set(attacking_opponents(query, actor))
    live = {seat: AttackingEntryRecipient(seat, None) for seat in opponents}
    for row in query.objects(zones=("battlefield",)):
        types = {str(t).casefold() for t in row.types}
        if "planeswalker" in types and row.controller in opponents:
            live[row.ref] = AttackingEntryRecipient(row.ref, row.logical_object_id)
        elif "battle" in types and row.battle_protector in opponents:
            live[row.ref] = AttackingEntryRecipient(row.ref, row.logical_object_id)
    return live


def _commit_effect(partner_ref: str, recipient: AttackingEntryRecipient | None) -> FrozenMap:
    return FrozenMap({
        "op": OPERATION,
        MARKER_FIELD: 1,
        "stage": "commit",
        "partner_ref": partner_ref,
        "recipient": recipient.to_dict() if recipient is not None else None,
        MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
    })


@dataclass(frozen=True, slots=True)
class MishraMeldChoiceHandler:
    operation: str = CHOICE_OPERATION
    handler_id: str = CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "713.2d", "713.4")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "schema_version",
        "player",
        "partners",
        "recipients",
        "meld_pair",
        "_selected_partner",
        "_step",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("partners", "recipients")
    mutation_path: tuple[str, ...] = ("meld",)
    replay_fixture: str = "mishra-claimed-by-gix-attack-meld"
    test_modules: tuple[str, ...] = ("tests.test_p1_w2_mishra_storm",)

    def prepare(self, effect, context):
        actor = effect.get("player")
        if type(actor) is not str or not actor or actor != context.actor:
            raise SemanticChoiceError("Mishra meld choice belongs to the trigger controller")
        if thaw_value(effect.get(MELD_PAIR_FIELD)) != MELD_PAIR.to_dict():
            raise SemanticChoiceError("Mishra meld choice requires its exact printed pair")
        partners = _partner_rows(effect)
        recipients = _recipient_rows(effect)
        selected_partner = effect.get("_selected_partner")
        if selected_partner is None and len(partners) == 1:
            selected_partner = partners[0]["ref"]
        if selected_partner is None:
            partner_refs = tuple(row["ref"] for row in partners)
            continuation = FrozenMap({
                "op": CHOICE_OPERATION,
                "schema_version": 1,
                "player": actor,
                "partners": partners,
                "recipients": tuple(r.to_dict() for r in recipients),
                MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
                "_selected_partner": None,
                "_step": "partner",
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose an attacking Phyrexian Dragon Engine you own and control to meld.",
                    choice=ScalarChoice(field_name="partner", value_type="str", legal_values=partner_refs),
                    public_context=FrozenMap({"partners": partner_refs}),
                ),
                continuation_effect=continuation,
            )
        if len(recipients) <= 1:
            recipient = recipients[0] if recipients else None
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="Mishra meld partner and defending recipient are determined",
                    prepend_effects=(_commit_effect(selected_partner, recipient),),
                ),
            )
        recipient_refs = tuple(r.reference for r in recipients)
        continuation = FrozenMap({
            "op": CHOICE_OPERATION,
            "schema_version": 1,
            "player": actor,
            "partners": partners,
            "recipients": tuple(r.to_dict() for r in recipients),
            MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
            "_selected_partner": selected_partner,
            "_step": "recipient",
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose who or what Mishra, Lost to Phyrexia enters attacking.",
                choice=ScalarChoice(field_name="attacking", value_type="str", legal_values=recipient_refs),
                public_context=FrozenMap({"recipients": recipient_refs, "partner": selected_partner}),
            ),
            continuation_effect=continuation,
        )

    def complete(self, continuation, response, query):
        eff = continuation.effect
        actor = eff["player"]
        if continuation.semantic_frame.controller != actor:
            raise SemanticChoiceError("Only the trigger controller may choose for Mishra's meld")
        partners = _partner_rows(eff)
        recipients = _recipient_rows(eff)
        step = eff.get("_step")
        if step == "partner":
            chosen = response.get("partner")
            by_ref = {row["ref"]: row for row in partners}
            if type(chosen) is not str or chosen not in by_ref:
                raise SemanticChoiceError("Must choose an eligible attacking Phyrexian Dragon Engine")
            expected = by_ref[chosen]
            live_partner = query.object(chosen, zones=("battlefield",))
            if (
                live_partner is None
                or live_partner.object_id != expected["object_id"]
                or live_partner.logical_object_id != expected["logical_object_id"]
                or live_partner.owner != actor
                or live_partner.controller != actor
                or not live_partner.attacking
                or live_partner.phased_out
            ):
                raise SemanticChoiceError("Chosen Phyrexian Dragon Engine is no longer eligible to meld")
            if len(recipients) <= 1:
                recipient = recipients[0] if recipients else None
                return SemanticChoiceCompletion(prepend_effects=(_commit_effect(chosen, recipient),))
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap({
                    "op": CHOICE_OPERATION,
                    "schema_version": 1,
                    "player": actor,
                    "partners": partners,
                    "recipients": tuple(r.to_dict() for r in recipients),
                    MELD_PAIR_FIELD: MELD_PAIR.to_dict(),
                    "_selected_partner": chosen,
                }),)
            )
        if step == "recipient":
            partner_ref = eff.get("_selected_partner")
            if type(partner_ref) is not str or not partner_ref:
                raise SemanticChoiceError("Missing selected Mishra meld partner")
            chosen = response.get("attacking")
            offered = {r.reference: r for r in recipients}
            if type(chosen) is not str or chosen not in offered:
                raise SemanticChoiceError("Must choose a legal defending recipient for Mishra, Lost to Phyrexia")
            live = _live_recipients(query, actor)
            target = live.get(chosen)
            if target is None or target.logical_object_id != offered[chosen].logical_object_id:
                raise SemanticChoiceError("Chosen defending recipient is no longer legal")
            return SemanticChoiceCompletion(prepend_effects=(_commit_effect(partner_ref, target),))
        raise SemanticChoiceError(f"Unknown Mishra meld choice step: {step!r}")
