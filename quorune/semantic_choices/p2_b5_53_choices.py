"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-233``
(``p2-b5-53``).

1. ``BisonWhistleChoiceHandler`` — Looks at the top card of the controller's
   library and lets them put a Bison card onto the battlefield, reveal and put
   a creature card into hand, otherwise put it into the graveyard, or leave it
   on top of the library.
2. ``ChongAndLilyNomadsChoiceHandler`` — Modal choice when one or more Bards
   you control attack: put a lore counter on each of any number of target Sagas
   you control, OR give creatures you control +1/+0 until end of turn for each
   lore counter among Sagas you control.
3. ``ChongAndLilyNomadsSagaTargetsChoiceHandler`` — Selects any number of
   target Sagas you control for mode 1 of Chong and Lily, Nomads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_53_runtime import (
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
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_str(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_str_tuple(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x)
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ()
                if isinstance(val, str):
                    return (val,) if val else ()
                if isinstance(val, (list, tuple)):
                    return tuple(str(x) for x in val if x)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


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
        top_ref = str(getattr(top_card, "ref", "") or "")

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
            private_context=FrozenMap(
                {
                    "top_card_ref": top_ref,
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
