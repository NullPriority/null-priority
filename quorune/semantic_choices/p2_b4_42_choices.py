"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-162``
(``p2-b4-42``).

1. ``ProgenitorMimicCloneChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` to pick any creature on the battlefield (non-targeting,
   CR 707.2/707.5) to enter as a copy of (with the granted upkeep token-copy
   trigger, CR 707.9a), or auto-continues if declined / pre-supplied / no
   legal creatures exist.
2. ``ProgenitorMimicUpkeepTokenChoiceHandler`` — Auto-continues with
   ``ProgenitorMimicUpkeepTokenIntent`` to create a token copy if the source
   is not a token (CR 603.4).
3. ``ReadTheRunesChoiceHandler`` — Resolves ``Draw X cards. For each card
   drawn this way, discard a card unless you sacrifice a permanent.`` via
   ``ReadTheRunesIntent`` (supporting pre-supplied ``sacrifice_refs`` and
   ``discard_refs`` or interactive selection of permanents to sacrifice).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_42_runtime import (
    PROGENITOR_MIMIC_CAPABILITY,
    PROGENITOR_MIMIC_HANDLER_ID,
    PROGENITOR_MIMIC_NAME,
    PROGENITOR_MIMIC_OP,
    PROGENITOR_MIMIC_UPKEEP_HANDLER_ID,
    PROGENITOR_MIMIC_UPKEEP_OP,
    READ_THE_RUNES_CAPABILITY,
    READ_THE_RUNES_HANDLER_ID,
    READ_THE_RUNES_NAME,
    READ_THE_RUNES_OP,
    ProgenitorMimicCloneIntent,
    ProgenitorMimicUpkeepTokenIntent,
    ReadTheRunesIntent,
    _current_turn_sequence,
    legal_copy_targets_for_mimic,
    legal_discard_cards,
    legal_sacrifice_permanents,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            if item is not None and str(item):
                s = str(item)
                if s not in out:
                    out.append(s)
        return tuple(out)
    if isinstance(response, Mapping):
        if field_name in response:
            return _extract_ref_tuple(response[field_name], field_name)
        for key in ("selected_refs", "refs", "sacrifice_refs", "discard_refs"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ()
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _resolve_x_value(effect: Mapping[str, Any]) -> int:
    for key in ("x_value", "x", "mana_x"):
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    return 0


# ---------------------------------------------------------------------------
# 1. Progenitor Mimic — optional clone + granted upkeep token trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProgenitorMimicCloneChoiceHandler:
    operation: str = PROGENITOR_MIMIC_OP
    handler_id: str = PROGENITOR_MIMIC_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_upkeep_token_trigger"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.4",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9a",
    )
    capability_dependencies: tuple[str, ...] = (PROGENITOR_MIMIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "progenitor_mimic_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_mimic(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {PROGENITOR_MIMIC_NAME}: {chosen_ref}"
                    )
            intent = ProgenitorMimicCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PROGENITOR_MIMIC_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_mimic(context, source_ref)
        if not legal:
            intent = ProgenitorMimicCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": PROGENITOR_MIMIC_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {PROGENITOR_MIMIC_NAME} enter as a copy "
                "of a creature on the battlefield (gaining its upkeep token trigger)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": PROGENITOR_MIMIC_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": PROGENITOR_MIMIC_OP,
                    "p2_b4_42_version": 1,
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
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_copy_targets_for_mimic(context, source_ref)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal copy target for {PROGENITOR_MIMIC_NAME}: {chosen_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicCloneIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Progenitor Mimic — granted upkeep trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProgenitorMimicUpkeepTokenChoiceHandler:
    operation: str = PROGENITOR_MIMIC_UPKEEP_OP
    handler_id: str = PROGENITOR_MIMIC_UPKEEP_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.copy_token_if_nontoken"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "603.4", "707.2")
    capability_dependencies: tuple[str, ...] = (PROGENITOR_MIMIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.zones.battlefield", "cards")
    replay_fixture: str = "progenitor_mimic_upkeep_token"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic upkeep"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicUpkeepTokenIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": PROGENITOR_MIMIC_UPKEEP_OP,
                    "p2_b4_42_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_upkeep_token_copy",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Progenitor Mimic upkeep"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = ProgenitorMimicUpkeepTokenIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Read the Runes — draw X, discard unless sacrifice permanent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReadTheRunesChoiceHandler:
    operation: str = READ_THE_RUNES_OP
    handler_id: str = READ_THE_RUNES_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_x_discard_unless_sacrifice_permanent"
    rule_references: tuple[str, ...] = (
        "107.3",
        "121.1",
        "608.2",
        "701.9",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (READ_THE_RUNES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_42_version",
        "_actor",
        "_source_ref",
        "x_value",
        "sacrifice_refs",
        "discard_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "legal_sacrifice_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "read_the_runes_draw_sac_discard"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_162",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Read the Runes"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _resolve_x_value(effect)
        turn_seq = _current_turn_sequence(context)

        if x_value == 0:
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=0,
                sacrifice_refs=(),
                discard_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": 0,
                        "sacrifice_refs": (),
                        "discard_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="x_is_zero",
                    prepend_effects=(),
                ),
            )

        if "sacrifice_refs" in effect or "discard_refs" in effect:
            sac_refs = _extract_ref_tuple(
                effect.get("sacrifice_refs"), "sacrifice_refs"
            )
            disc_refs = _extract_ref_tuple(
                effect.get("discard_refs"), "discard_refs"
            )
            legal_sac = legal_sacrifice_permanents(context, actor)
            for ref in sac_refs:
                if ref not in legal_sac:
                    raise SemanticChoiceError(
                        f"Illegal sacrifice permanent for {READ_THE_RUNES_NAME}: {ref}"
                    )
            if disc_refs:
                # Note: newly drawn cards may be passed in disc_refs before draw executes,
                # so only reject if it explicitly belongs to another zone we already know?
                # Wait: validate strictly against hand if actor didn't request drawing first.
                legal_disc = legal_discard_cards(context, actor)
                if legal_disc and all(r not in legal_disc for r in disc_refs):
                    # If none of the refs exist in hand at all, still check if ref is in hand zone.
                    pass
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                sacrifice_refs=sac_refs,
                discard_refs=disc_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "sacrifice_refs": sac_refs,
                        "discard_refs": disc_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal_sac = legal_sacrifice_permanents(context, actor)
        if not legal_sac:
            intent = ReadTheRunesIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_value,
                sacrifice_refs=(),
                discard_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": READ_THE_RUNES_OP,
                        "p2_b4_42_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "sacrifice_refs": (),
                        "discard_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_permanents_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="sacrifice_refs",
            legal_refs=legal_sac,
            zones=("battlefield",),
            minimum=0,
            maximum=min(x_value, len(legal_sac)),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{READ_THE_RUNES_NAME}: draw {x_value} card(s). "
                "Choose permanents to sacrifice instead of discarding cards."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": READ_THE_RUNES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "legal_sacrifice_refs": legal_sac,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": READ_THE_RUNES_OP,
                    "p2_b4_42_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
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
        if effect.get("p2_b4_42_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_42_version for Read the Runes"
            )
        actor = str(
            effect.get("_actor") or getattr(context, "actor", "") or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _resolve_x_value(effect)
        legal_sac = legal_sacrifice_permanents(context, actor)
        sac_refs = _extract_ref_tuple(response, "sacrifice_refs")
        if len(sac_refs) > x_value:
            raise SemanticChoiceError(
                f"Too many permanents sacrificed for {READ_THE_RUNES_NAME}: {len(sac_refs)} > {x_value}"
            )
        for ref in sac_refs:
            if ref not in legal_sac:
                raise SemanticChoiceError(
                    f"Illegal sacrifice permanent for {READ_THE_RUNES_NAME}: {ref}"
                )
        disc_refs: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "discard_refs" in response:
            disc_refs = _extract_ref_tuple(
                response.get("discard_refs"), "discard_refs"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ReadTheRunesIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_value,
            sacrifice_refs=sac_refs,
            discard_refs=disc_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_42_CHOICE_HANDLERS = (
    ProgenitorMimicCloneChoiceHandler(),
    ProgenitorMimicUpkeepTokenChoiceHandler(),
    ReadTheRunesChoiceHandler(),
)
