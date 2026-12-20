"""Stage B semantic choice handlers for P2 Bundles ``p2-b2-39`` & ``p2-b2-40`` (``p2-sb-53``).

1. ``BronzebeakForagersEtbChoiceHandler`` — sequential APNAP per-opponent selection
   of up to one target nonland permanent controlled by each opponent to exile until
   Bronzebeak Foragers leaves the battlefield (CR 610.3).
2. ``BronzebeakForagersActivateChoiceHandler`` — selects one linked exiled card with
   mana value X to put into its owner's graveyard and gain X life (CR 107.3, 608.2b).
3. ``StraxGrenadesChoiceHandler`` — selects another target creature controlled by the
   randomly chosen player for Strax to fight (CR 603.12, 701.14).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_39_runtime import (
    BRONZEBEAK_ACTIVATE_DEPS,
    BRONZEBEAK_ACTIVATE_HANDLER_ID,
    BRONZEBEAK_ACTIVATE_OP,
    BRONZEBEAK_ETB_DEPS,
    BRONZEBEAK_ETB_HANDLER_ID,
    BRONZEBEAK_ETB_OP,
    BRONZEBEAK_NAME,
    BronzebeakActivateIntent,
    BronzebeakEtbExileIntent,
    STRAX_GRENADES_DEPS,
    STRAX_GRENADES_HANDLER_ID,
    STRAX_GRENADES_OP,
    STRAX_NAME,
    StraxGrenadesFightIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _legal_opponent_nonland_rows(query: Any, opponent: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "land" in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords or "hexproof" in keywords:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _legal_strax_creature_rows(
    query: Any,
    *,
    actor: str,
    chosen_player: str,
    source_object_id: str,
) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=chosen_player)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        if str(getattr(row, "object_id", "")) == source_object_id:
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords:
            continue
        if "hexproof" in keywords and chosen_player != actor:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _parse_selected_triples(raw: Any) -> list[tuple[str, str, str]]:
    result: list[tuple[str, str, str]] = []
    if not raw:
        return result
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            result.append((str(entry[0]), str(entry[1]), str(entry[2])))
    return result


# ---------------------------------------------------------------------------
# 1. Bronzebeak Foragers ETB choice handler
# ---------------------------------------------------------------------------

def _build_etb_intent(effect: Mapping[str, Any], selected: list[tuple[str, str, str]]) -> BronzebeakEtbExileIntent:
    return BronzebeakEtbExileIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        targets=tuple(selected),
        reason=BRONZEBEAK_NAME,
    )


@dataclass(frozen=True, slots=True)
class BronzebeakForagersEtbChoiceHandler:
    requires_round_responder: bool = False
    operation: str = BRONZEBEAK_ETB_OP
    handler_id: str = BRONZEBEAK_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1", "603.2", "608.2b", "610.3")
    capability_dependencies: tuple[str, ...] = BRONZEBEAK_ETB_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_39_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "remaining_opponents",
        "current_opponent",
        "selected_targets",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("BronzebeakEtbExileIntent",)
    replay_fixture: str = "bronzebeak-foragers-etb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_53",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller chooses Bronzebeak Foragers targets")

        prebound = effect.get("prebound_targets")
        if prebound:
            selected: list[tuple[str, str, str]] = []
            seen_opp: set[str] = set()
            all_rows = {r.ref: r for r in context.query.objects(zones=("battlefield",))}
            for ref in prebound:
                row = all_rows.get(str(ref))
                if row is None or row.controller == controller or row.controller in seen_opp:
                    continue
                seen_opp.add(row.controller)
                selected.append((row.ref, str(row.logical_object_id), str(row.controller)))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Resolved Bronzebeak Foragers pre-bound targets."),
                preparation_intents=(_build_etb_intent({**dict(effect), "controller": controller}, selected),),
            )

        selected = _parse_selected_triples(effect.get("selected_targets"))
        if "remaining_opponents" not in effect:
            remaining = tuple(p for p in context.query.apnap_order if p != controller and p in context.query.active_seats)
        else:
            remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))

        while remaining:
            opp = remaining[0]
            rest = remaining[1:]
            if opp not in context.query.active_seats:
                remaining = rest
                continue
            rows = _legal_opponent_nonland_rows(context.query, opp)
            if not rows:
                remaining = rest
                continue
            candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
            cont = FrozenMap({
                "op": self.operation,
                "p2_b2_39_version": 1,
                "controller": controller,
                "stack_ref": str(effect["stack_ref"]),
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "source_ref": str(effect.get("source_ref") or ""),
                "remaining_opponents": rest,
                "current_opponent": opp,
                "selected_targets": tuple(selected),
                "_candidate_pairs": candidate_pairs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{BRONZEBEAK_NAME}: Choose up to one target nonland permanent controlled by {opp} to exile until {BRONZEBEAK_NAME} leaves the battlefield.",
                    choice=ObjectChoice(
                        "cards",
                        tuple(ref for ref, _ in candidate_pairs),
                        ("battlefield",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="public",
                        owner_relation="opponent",
                    ),
                ),
                continuation_effect=cont,
            )

        intent = _build_etb_intent({**dict(effect), "controller": controller}, selected)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({**dict(effect), "controller": controller, "selected_targets": tuple(selected)}),
            auto_continue=AutoContinue(reason="All opponents resolved for Bronzebeak Foragers."),
            preparation_intents=(intent,),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        current_opponent = str(effect["current_opponent"])
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = _parse_selected_triples(effect.get("selected_targets"))

        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if chosen_raw is None:
            chosen_raw = ()
        if not isinstance(chosen_raw, (list, tuple)):
            raise SemanticChoiceError("Bronzebeak Foragers target response must be a sequence")
        if len(chosen_raw) > 1:
            raise SemanticChoiceError("Bronzebeak Foragers allows at most one target per opponent")
        for ref in chosen_raw:
            ref_s = str(ref)
            if ref_s not in candidate_map:
                raise SemanticChoiceError(f"Illegal Bronzebeak Foragers target: {ref_s}")
            selected.append((ref_s, candidate_map[ref_s], current_opponent))

        remaining = tuple(str(p) for p in (effect.get("remaining_opponents") or ()))
        if not remaining:
            return SemanticChoiceCompletion(intents=(_build_etb_intent(effect, selected),))

        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    "op": self.operation,
                    "p2_b2_39_version": 1,
                    "controller": str(effect["controller"]),
                    "stack_ref": str(effect["stack_ref"]),
                    "source_object_id": str(effect.get("source_object_id") or ""),
                    "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                    "source_ref": str(effect.get("source_ref") or ""),
                    "remaining_opponents": remaining,
                    "selected_targets": tuple(selected),
                }),
            )
        )


# ---------------------------------------------------------------------------
# 2. Bronzebeak Foragers activated ability choice handler
# ---------------------------------------------------------------------------

def _build_activate_intent(
    effect: Mapping[str, Any],
    *,
    card_ref: str,
    logical_id: str,
    owner: str,
) -> BronzebeakActivateIntent:
    return BronzebeakActivateIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        source_ref=str(effect.get("source_ref") or ""),
        card_ref=card_ref,
        expected_logical_object_id=logical_id,
        expected_owner=owner,
        x_value=int(effect.get("x_value", 0)),
        reason=BRONZEBEAK_NAME,
    )


@dataclass(frozen=True, slots=True)
class BronzebeakForagersActivateChoiceHandler:
    requires_round_responder: bool = False
    operation: str = BRONZEBEAK_ACTIVATE_OP
    handler_id: str = BRONZEBEAK_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.3", "602.2", "608.2b", "610.3")
    capability_dependencies: tuple[str, ...] = BRONZEBEAK_ACTIVATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_39_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "x_value",
        "candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("BronzebeakActivateIntent",)
    replay_fixture: str = "bronzebeak-foragers-activate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_53",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the ability controller chooses Bronzebeak Foragers exiled card")

        candidates = _parse_selected_triples(effect.get("candidates"))
        cand_map = {ref: (lid, owner) for ref, lid, owner in candidates}

        prebound = effect.get("prebound_targets")
        if prebound:
            ref_s = str(prebound[0])
            if ref_s in cand_map:
                lid, owner = cand_map[ref_s]
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                    auto_continue=AutoContinue(reason="Resolved Bronzebeak Foragers pre-bound exiled target."),
                    preparation_intents=(_build_activate_intent(effect, card_ref=ref_s, logical_id=lid, owner=owner),),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Bronzebeak Foragers pre-bound target is not legal."),
                preparation_intents=(_build_activate_intent(effect, card_ref="", logical_id="", owner=""),),
            )

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="No exiled card matches mana value X."),
                preparation_intents=(_build_activate_intent(effect, card_ref="", logical_id="", owner=""),),
            )

        x_val = int(effect.get("x_value", 0))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BRONZEBEAK_NAME}: Choose an exiled card with mana value {x_val} to put into its owner's graveyard (gain {x_val} life).",
                choice=ObjectChoice(
                    "cards",
                    tuple(ref for ref, _, _ in candidates),
                    ("exile",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    owner_relation="any",
                ),
            ),
            continuation_effect=FrozenMap({
                "op": self.operation,
                "p2_b2_39_version": 1,
                "controller": controller,
                "stack_ref": str(effect["stack_ref"]),
                "source_object_id": str(effect.get("source_object_id") or ""),
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "source_ref": str(effect.get("source_ref") or ""),
                "x_value": x_val,
                "candidates": tuple(candidates),
            }),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidates = _parse_selected_triples(effect.get("candidates"))
        cand_map = {ref: (lid, owner) for ref, lid, owner in candidates}
        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if not isinstance(chosen_raw, (list, tuple)) or len(chosen_raw) != 1:
            raise SemanticChoiceError("Bronzebeak Foragers requires exactly one exiled card target")
        ref_s = str(chosen_raw[0])
        if ref_s not in cand_map:
            raise SemanticChoiceError(f"Illegal Bronzebeak Foragers exiled card target: {ref_s}")
        lid, owner = cand_map[ref_s]
        return SemanticChoiceCompletion(
            intents=(_build_activate_intent(effect, card_ref=ref_s, logical_id=lid, owner=owner),)
        )


# ---------------------------------------------------------------------------
# 3. Strax, Sontaran Nurse — Grenades! choice handler
# ---------------------------------------------------------------------------

def _build_strax_intent(
    effect: Mapping[str, Any],
    *,
    target_ref: str,
    target_logical_id: str,
) -> StraxGrenadesFightIntent:
    return StraxGrenadesFightIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        chosen_player=str(effect["chosen_player"]),
        target_ref=target_ref,
        target_logical_object_id=target_logical_id,
        reason=STRAX_NAME,
    )


@dataclass(frozen=True, slots=True)
class StraxGrenadesChoiceHandler:
    requires_round_responder: bool = False
    operation: str = STRAX_GRENADES_OP
    handler_id: str = STRAX_GRENADES_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "603.12", "608.2b", "701.14a", "701.14b")
    capability_dependencies: tuple[str, ...] = STRAX_GRENADES_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_39_version",
        "controller",
        "stack_ref",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "chosen_player",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("StraxGrenadesFightIntent",)
    replay_fixture: str = "strax-grenades-fight"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_53",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only Strax's controller chooses the Grenades! fight target")

        chosen_player = str(effect.get("chosen_player") or "")
        source_oid = str(effect.get("source_object_id") or "")
        rows = _legal_strax_creature_rows(
            context.query,
            actor=controller,
            chosen_player=chosen_player,
            source_object_id=source_oid,
        )
        candidate_pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
        cand_map = {ref: lid for ref, lid in candidate_pairs}

        prebound = effect.get("prebound_targets")
        if prebound:
            ref_s = str(prebound[0])
            if ref_s in cand_map:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                    auto_continue=AutoContinue(reason="Resolved Strax Grenades! pre-bound target."),
                    preparation_intents=(_build_strax_intent(effect, target_ref=ref_s, target_logical_id=cand_map[ref_s]),),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Strax Grenades! pre-bound target is illegal."),
                preparation_intents=(_build_strax_intent(effect, target_ref="", target_logical_id=""),),
            )

        if not candidate_pairs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason=f"Player {chosen_player} controls no other legal creature for Strax to fight."),
                preparation_intents=(_build_strax_intent(effect, target_ref="", target_logical_id=""),),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{STRAX_NAME} (Grenades!): Player {chosen_player} was chosen at random. Choose another target creature they control for Strax to fight.",
                choice=ObjectChoice(
                    "cards",
                    tuple(ref for ref, _ in candidate_pairs),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    owner_relation="any",
                ),
            ),
            continuation_effect=FrozenMap({
                "op": self.operation,
                "p2_b2_39_version": 1,
                "controller": controller,
                "stack_ref": str(effect["stack_ref"]),
                "source_object_id": source_oid,
                "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                "source_ref": str(effect.get("source_ref") or ""),
                "chosen_player": chosen_player,
                "_candidate_pairs": candidate_pairs,
            }),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidate_map = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        chosen_raw = response.get("cards")
        if chosen_raw is None:
            chosen_raw = response.get("refs")
        if not isinstance(chosen_raw, (list, tuple)) or len(chosen_raw) != 1:
            raise SemanticChoiceError("Strax Grenades! requires exactly one creature target")
        ref_s = str(chosen_raw[0])
        if ref_s not in candidate_map:
            raise SemanticChoiceError(f"Illegal Strax Grenades! target: {ref_s}")
        return SemanticChoiceCompletion(
            intents=(_build_strax_intent(effect, target_ref=ref_s, target_logical_id=candidate_map[ref_s]),)
        )


P2_B2_39_CHOICE_HANDLERS = (
    BronzebeakForagersEtbChoiceHandler(),
    BronzebeakForagersActivateChoiceHandler(),
    StraxGrenadesChoiceHandler(),
)

__all__ = [
    "BronzebeakForagersActivateChoiceHandler",
    "BronzebeakForagersEtbChoiceHandler",
    "P2_B2_39_CHOICE_HANDLERS",
    "StraxGrenadesChoiceHandler",
]
