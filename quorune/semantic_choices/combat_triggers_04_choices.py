"""Consolidated P2 Stage B choices module: combat_triggers_04_choices.

Bundles: p2_b2_39_choices, p2_b3_50_choices, p2_b5_53_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_bronzebeak_strax_runtime import (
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
from ..semantic_runtime.combat_triggers_protection_sizzling_runtime import (
    PROTECTION_RACKET_CAPABILITY,
    PROTECTION_RACKET_HANDLER_ID,
    PROTECTION_RACKET_NAME,
    PROTECTION_RACKET_OP,
    SIZZLING_SOLOIST_CAPABILITY,
    SIZZLING_SOLOIST_HANDLER_ID,
    SIZZLING_SOLOIST_NAME,
    SIZZLING_SOLOIST_OP,
    ProtectionRacketIntent,
    SizzlingSoloistIntent,
    card_mana_value,
    legal_opponent_creatures,
    protection_racket_opponents_in_turn_order,
    top_library_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_08_runtime import (
    BISON_WHISTLE_CAPABILITY,
    BISON_WHISTLE_DEST_DECLINE,
    BISON_WHISTLE_HANDLER_ID,
    BISON_WHISTLE_NAME,
    BISON_WHISTLE_OP,
    CHONG_AND_LILY_CAPABILITY,
    CHONG_AND_LILY_HANDLER_ID,
    CHONG_AND_LILY_MODE_LORE,
    CHONG_AND_LILY_MODE_PUMP,
    CHONG_AND_LILY_MODES,
    CHONG_AND_LILY_NAME,
    CHONG_AND_LILY_OP,
    CHONG_AND_LILY_SAGA_TARGETS_HANDLER_ID,
    CHONG_AND_LILY_SAGA_TARGETS_OP,
    BisonWhistleIntent,
    ChongAndLilyNomadsLoreIntent,
    ChongAndLilyNomadsPumpIntent,
    _current_turn_sequence,
    bison_whistle_legal_destinations,
    bison_whistle_top_card,
    legal_chong_and_lily_sagas,
)
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from .semantic_choice_helpers_01 import shared_extract_str_tuple_3b3656ea as _extract_str_tuple


# === p2_b2_39_choices ===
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


# === p2_b3_50_choices ===
def _player_life(context_or_query: Any, player: str) -> int:
    state = getattr(context_or_query, "state", context_or_query)
    ps = state.players.get(player)
    return int(getattr(ps, "life", 0)) if ps is not None else 0


def _library_len(context_or_query: Any, player: str) -> int:
    state = getattr(context_or_query, "state", context_or_query)
    ps = state.players.get(player)
    if ps is None:
        return 0
    return len(ps.zones.get("library", ()))


# ---------------------------------------------------------------------------
# 1. Protection Racket — upkeep reveal & opponent pay-life choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProtectionRacketChoiceHandler:
    operation: str = PROTECTION_RACKET_OP
    handler_id: str = PROTECTION_RACKET_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_reveal_pay_life_or_hand"
    rule_references: tuple[str, ...] = ("119.4", "603.2", "701.16")
    capability_dependencies: tuple[str, ...] = (PROTECTION_RACKET_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_50_version",
        "_actor",
        "_source_ref",
        "_opponent",
        "_revealed_card_ref",
        "_mana_value",
        "_remaining_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent",
        "controller",
        "revealed_card_ref",
        "revealed_card_name",
        "mana_value",
        "remaining_opponents",
    )
    mutation_path: tuple[str, ...] = ("life", "zones.library", "zones.exile", "zones.hand")
    replay_fixture: str = "protection-racket-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_110",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b3_50_version") != 1:
            raise SemanticChoiceError("Protection Racket effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Protection Racket requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Protection Racket requires a valid source_ref")

        if "_remaining_opponents" in effect and effect.get("_remaining_opponents") is not None:
            opponents = tuple(effect["_remaining_opponents"])
        else:
            opponents = protection_racket_opponents_in_turn_order(context, actor)

        if not opponents:
            return AutoContinue(
                reason=f"{PROTECTION_RACKET_NAME}: no opponents",
                prepend_effects=(),
            )

        top_card = top_library_card(context, actor)
        if top_card is None:
            return AutoContinue(
                reason=f"{PROTECTION_RACKET_NAME}: controller library is empty",
                prepend_effects=(),
            )

        current_opponent = opponents[0]
        remaining = opponents[1:]
        mv = card_mana_value(context, top_card)
        opp_life = _player_life(context, current_opponent)

        can_pay = mv == 0 or opp_life >= mv
        legal_values: tuple[str, ...] = ("pay", "decline") if can_pay else ("decline",)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_opponent": current_opponent,
                "_revealed_card_ref": top_card.ref,
                "_mana_value": mv,
                "_remaining_opponents": tuple(remaining),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PROTECTION_RACKET_NAME}: {current_opponent}, pay {mv} life to exile "
                    f"{top_card.printed_name}? Otherwise put it into {actor}'s hand."
                    if can_pay
                    else (
                        f"{PROTECTION_RACKET_NAME}: {current_opponent} cannot pay {mv} life "
                        f"(life {opp_life}); {top_card.printed_name} must go into {actor}'s hand."
                    )
                ),
                choice=ScalarChoice(
                    field_name="pay_life",
                    legal_values=legal_values,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PROTECTION_RACKET_NAME,
                        "source_ref": source_ref,
                        "opponent": current_opponent,
                        "controller": actor,
                        "revealed_card_ref": top_card.ref,
                        "revealed_card_name": top_card.printed_name,
                        "mana_value": mv,
                        "remaining_opponents": remaining,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "pay_life" not in response:
            raise SemanticChoiceError("Protection Racket requires a 'pay_life' response")
        decision = response["pay_life"]
        if decision not in ("pay", "decline"):
            raise SemanticChoiceError(
                f"Protection Racket 'pay_life' must be 'pay' or 'decline', got {decision!r}"
            )

        actor = continuation["_actor"]
        source_ref = continuation["_source_ref"]
        opponent = continuation["_opponent"]
        revealed_card_ref = continuation["_revealed_card_ref"]
        mv = int(continuation["_mana_value"])
        remaining = tuple(continuation.get("_remaining_opponents") or ())

        pay = decision == "pay"
        if pay and mv > 0 and _player_life(query, opponent) < mv:
            raise SemanticChoiceError(
                f"{opponent} does not have enough life ({_player_life(query, opponent)}) to pay {mv}"
            )

        intent = ProtectionRacketIntent(
            actor=actor,
            source_ref=source_ref,
            opponent=opponent,
            pay_life=pay,
            revealed_card_ref=revealed_card_ref,
            mana_value=mv,
        )

        prepend: tuple[dict[str, Any], ...] = ()
        if remaining and _library_len(query, actor) > 1:
            prepend = (
                {
                    "op": PROTECTION_RACKET_OP,
                    "p2_b3_50_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_remaining_opponents": list(remaining),
                },
            )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Sizzling Soloist — Alliance trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SizzlingSoloistChoiceHandler:
    operation: str = SIZZLING_SOLOIST_OP
    handler_id: str = SIZZLING_SOLOIST_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.alliance_cant_block_and_goad_second"
    rule_references: tuple[str, ...] = ("508.1d", "509.1b", "603.2")
    capability_dependencies: tuple[str, ...] = (SIZZLING_SOLOIST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_50_version",
        "_actor",
        "_source_ref",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("continuous_effects", "annotations")
    replay_fixture: str = "sizzling-soloist-alliance"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_110",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b3_50_version") != 1:
            raise SemanticChoiceError("Sizzling Soloist effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sizzling Soloist requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sizzling Soloist requires a valid source_ref")

        legal_refs = legal_opponent_creatures(context, actor)
        if not legal_refs:
            return AutoContinue(
                reason=f"{SIZZLING_SOLOIST_NAME}: no legal opponent creature",
                prepend_effects=(),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SIZZLING_SOLOIST_NAME}: Choose target creature an opponent controls "
                    "(can't block this turn; must attack next combat if second resolution this turn)."
                ),
                choice=ObjectChoice(
                    field_name="target_creature",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SIZZLING_SOLOIST_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "target_creature" not in response:
            raise SemanticChoiceError("Sizzling Soloist requires a 'target_creature' response")
        raw = response["target_creature"]
        if isinstance(raw, (list, tuple)):
            if len(raw) != 1:
                raise SemanticChoiceError("Sizzling Soloist requires exactly one target creature")
            chosen = raw[0]
        else:
            chosen = raw
        if type(chosen) is not str or not chosen:
            raise SemanticChoiceError("Sizzling Soloist target_creature must be a non-empty ref string")

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        if chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Sizzling Soloist target {chosen!r} is not in legal refs {legal_refs!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                SizzlingSoloistIntent(
                    actor=continuation["_actor"],
                    source_ref=continuation["_source_ref"],
                    target_ref=chosen,
                ),
            )
        )


P2_B3_50_CHOICE_HANDLERS = (
    ProtectionRacketChoiceHandler(),
    SizzlingSoloistChoiceHandler(),
)


# === p2_b5_53_choices ===
def _saga_targets_followup(
    *,
    actor: str,
    source_ref: str,
    saga_refs: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": CHONG_AND_LILY_SAGA_TARGETS_OP,
        "p2_b5_53_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
    }
    if saga_refs is not None:
        followup["saga_refs"] = list(saga_refs)
    return followup


# ---------------------------------------------------------------------------
# 1. Bison Whistle — look at top card, optional move to BF / hand / GY
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BisonWhistleChoiceHandler:
    operation: str = BISON_WHISTLE_OP
    handler_id: str = BISON_WHISTLE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.look_top_bison_bf_creature_hand_else_gy"
    rule_references: tuple[str, ...] = ("602.1", "608.2", "701.16")
    capability_dependencies: tuple[str, ...] = (BISON_WHISTLE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_53_version",
        "_actor",
        "_source_ref",
        "destination",
    )
    private_data: tuple[str, ...] = ("top_card_ref",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_destinations",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.graveyard",
    )
    replay_fixture: str = "bison_whistle_look_top_card"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {BISON_WHISTLE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        top_card = bison_whistle_top_card(context, actor)
        if top_card is None:
            intent = BisonWhistleIntent(
                actor=actor,
                source_ref=source_ref,
                top_card_oid="",
                destination=BISON_WHISTLE_DEST_DECLINE,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BISON_WHISTLE_OP,
                        "p2_b5_53_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "destination": BISON_WHISTLE_DEST_DECLINE,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_library",
                    prepend_effects=(),
                ),
            )

        legal = bison_whistle_legal_destinations(context, top_card)
        top_oid = str(getattr(top_card, "object_id", "") or "")

        if "destination" in effect:
            dest = _extract_str(effect, "destination").strip().lower()
            if dest not in legal:
                raise SemanticChoiceError(
                    f"Illegal destination for {BISON_WHISTLE_NAME}: {dest!r} "
                    f"(expected one of {', '.join(legal)})"
                )
            intent = BisonWhistleIntent(
                actor=actor,
                source_ref=source_ref,
                top_card_oid=top_oid,
                destination=dest,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BISON_WHISTLE_OP,
                        "p2_b5_53_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "destination": dest,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_destination",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{BISON_WHISTLE_NAME}: choose what to do with the top card of your library."
            ),
            choice=ScalarChoice(
                field_name="destination",
                legal_values=legal,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BISON_WHISTLE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_destinations": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BISON_WHISTLE_OP,
                    "p2_b5_53_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {BISON_WHISTLE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        top_card = bison_whistle_top_card(context, actor)
        if top_card is None:
            intent = BisonWhistleIntent(
                actor=actor,
                source_ref=source_ref,
                top_card_oid="",
                destination=BISON_WHISTLE_DEST_DECLINE,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        legal = bison_whistle_legal_destinations(context, top_card)
        dest = _extract_str(response, "destination", "value", "choice").strip().lower()
        if dest not in legal:
            raise SemanticChoiceError(
                f"Illegal destination for {BISON_WHISTLE_NAME}: {dest!r} "
                f"(expected one of {', '.join(legal)})"
            )
        intent = BisonWhistleIntent(
            actor=actor,
            source_ref=source_ref,
            top_card_oid=str(getattr(top_card, "object_id", "") or ""),
            destination=dest,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Chong and Lily, Nomads — modal choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsChoiceHandler:
    operation: str = CHONG_AND_LILY_OP
    handler_id: str = CHONG_AND_LILY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.bards_modal_saga_lore_or_team_pump"
    rule_references: tuple[str, ...] = ("508.3a", "603.2", "700.2", "714.3")
    capability_dependencies: tuple[str, ...] = (CHONG_AND_LILY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_53_version",
        "_actor",
        "_source_ref",
        "mode",
        "saga_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "cards.annotations",
    )
    replay_fixture: str = "chong_and_lily_nomads_choose_mode"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {CHONG_AND_LILY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "mode" in effect:
            mode = _extract_str(effect, "mode").strip().lower()
            if mode not in CHONG_AND_LILY_MODES:
                raise SemanticChoiceError(
                    f"Illegal mode for {CHONG_AND_LILY_NAME}: {mode!r} "
                    f"(expected one of {', '.join(CHONG_AND_LILY_MODES)})"
                )
            if mode == CHONG_AND_LILY_MODE_PUMP:
                intent = ChongAndLilyNomadsPumpIntent(
                    actor=actor,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHONG_AND_LILY_OP,
                            "p2_b5_53_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_mode_pump",
                        prepend_effects=(),
                    ),
                )

            saga_refs_opt = (
                _extract_str_tuple(effect, "saga_refs", "target_refs")
                if "saga_refs" in effect or "target_refs" in effect
                else None
            )
            if saga_refs_opt is not None:
                legal_sagas = legal_chong_and_lily_sagas(context, actor)
                for ref in saga_refs_opt:
                    if ref not in legal_sagas:
                        raise SemanticChoiceError(
                            f"Illegal Saga target for {CHONG_AND_LILY_NAME}: {ref}"
                        )
                intent = ChongAndLilyNomadsLoreIntent(
                    actor=actor,
                    source_ref=source_ref,
                    saga_refs=tuple(dict.fromkeys(saga_refs_opt)),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHONG_AND_LILY_OP,
                            "p2_b5_53_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "saga_refs": list(dict.fromkeys(saga_refs_opt)),
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_mode_lore",
                        prepend_effects=(),
                    ),
                )

            followup = _saga_targets_followup(actor=actor, source_ref=source_ref)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHONG_AND_LILY_OP,
                        "p2_b5_53_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_mode_lore_select_sagas",
                    prepend_effects=(followup,),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{CHONG_AND_LILY_NAME}: choose one — put a lore counter on each of "
                f"any number of target Sagas you control, or creatures you control get "
                f"+1/+0 until end of turn for each lore counter among Sagas you control."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=CHONG_AND_LILY_MODES,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHONG_AND_LILY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": CHONG_AND_LILY_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHONG_AND_LILY_OP,
                    "p2_b5_53_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {CHONG_AND_LILY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        mode = _extract_str(response, "mode", "value", "choice").strip().lower()
        if mode not in CHONG_AND_LILY_MODES:
            raise SemanticChoiceError(
                f"Illegal mode for {CHONG_AND_LILY_NAME}: {mode!r} "
                f"(expected one of {', '.join(CHONG_AND_LILY_MODES)})"
            )
        if mode == CHONG_AND_LILY_MODE_PUMP:
            intent = ChongAndLilyNomadsPumpIntent(
                actor=actor,
                source_ref=source_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        if isinstance(response, Mapping) and ("saga_refs" in response or "target_refs" in response):
            saga_refs = _extract_str_tuple(response, "saga_refs", "target_refs")
            legal_sagas = legal_chong_and_lily_sagas(context, actor)
            for ref in saga_refs:
                if ref not in legal_sagas:
                    raise SemanticChoiceError(
                        f"Illegal Saga target for {CHONG_AND_LILY_NAME}: {ref}"
                    )
            intent = ChongAndLilyNomadsLoreIntent(
                actor=actor,
                source_ref=source_ref,
                saga_refs=tuple(dict.fromkeys(saga_refs)),
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        followup = _saga_targets_followup(actor=actor, source_ref=source_ref)
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 3. Chong and Lily, Nomads — select target Sagas for mode 1
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChongAndLilyNomadsSagaTargetsChoiceHandler:
    operation: str = CHONG_AND_LILY_SAGA_TARGETS_OP
    handler_id: str = CHONG_AND_LILY_SAGA_TARGETS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.bards_modal_saga_lore_or_team_pump"
    rule_references: tuple[str, ...] = ("115.1", "714.3")
    capability_dependencies: tuple[str, ...] = (CHONG_AND_LILY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_53_version",
        "_actor",
        "_source_ref",
        "saga_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "chong_and_lily_nomads_select_sagas"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {CHONG_AND_LILY_NAME} (saga targets)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_sagas = legal_chong_and_lily_sagas(context, actor)

        if "saga_refs" in effect or "target_refs" in effect:
            saga_refs = _extract_str_tuple(effect, "saga_refs", "target_refs")
            for ref in saga_refs:
                if ref not in legal_sagas:
                    raise SemanticChoiceError(
                        f"Illegal Saga target for {CHONG_AND_LILY_NAME}: {ref}"
                    )
            intent = ChongAndLilyNomadsLoreIntent(
                actor=actor,
                source_ref=source_ref,
                saga_refs=tuple(dict.fromkeys(saga_refs)),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHONG_AND_LILY_SAGA_TARGETS_OP,
                        "p2_b5_53_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "saga_refs": list(dict.fromkeys(saga_refs)),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_saga_targets",
                    prepend_effects=(),
                ),
            )

        if not legal_sagas:
            intent = ChongAndLilyNomadsLoreIntent(
                actor=actor,
                source_ref=source_ref,
                saga_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHONG_AND_LILY_SAGA_TARGETS_OP,
                        "p2_b5_53_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "saga_refs": [],
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_sagas",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{CHONG_AND_LILY_NAME}: choose any number of target Sagas you control "
                f"to put a lore counter on."
            ),
            choice=ObjectChoice(
                field_name="saga_refs",
                legal_refs=legal_sagas,
                zones=("battlefield",),
                minimum=0,
                maximum=len(legal_sagas),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CHONG_AND_LILY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_sagas,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHONG_AND_LILY_SAGA_TARGETS_OP,
                    "p2_b5_53_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_53_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_53_version for {CHONG_AND_LILY_NAME} (saga targets)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_sagas = legal_chong_and_lily_sagas(context, actor)

        saga_refs = _extract_str_tuple(
            response, "saga_refs", "target_refs", "selected_refs", "refs"
        )
        for ref in saga_refs:
            if ref not in legal_sagas:
                raise SemanticChoiceError(
                    f"Illegal Saga target for {CHONG_AND_LILY_NAME}: {ref}"
                )
        intent = ChongAndLilyNomadsLoreIntent(
            actor=actor,
            source_ref=source_ref,
            saga_refs=tuple(dict.fromkeys(saga_refs)),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_53_CHOICE_HANDLERS = (
    BisonWhistleChoiceHandler(),
    ChongAndLilyNomadsChoiceHandler(),
    ChongAndLilyNomadsSagaTargetsChoiceHandler(),
)


__all__ = [
    "BronzebeakForagersActivateChoiceHandler",
    "BronzebeakForagersEtbChoiceHandler",
    "P2_B2_39_CHOICE_HANDLERS",
    "StraxGrenadesChoiceHandler",
]
