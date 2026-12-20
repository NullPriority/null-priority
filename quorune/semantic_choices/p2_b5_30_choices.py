"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-210``
(``p2-b5-30``).

1. ``MurdocksCrusadeKeywordChoiceHandler`` — Auto-continues for the ``Teamwork 4``
   keyword node (actual declaration/payment uses ``TeamworkDeclaration``).
2. ``MurdocksCrusadeChoiceHandler`` — Modal sorcery: chooses Street Justice
   (exile target creature with toughness 4 or greater) or Legal Justice (exile
   target enchantment with mana value 4 or greater), or both if cast using
   teamwork.
3. ``PickUpThePaceTriggerChoiceHandler`` — Auto-continues attack trigger to
   exile the top card of controller's library.
4. ``PickUpThePacePlayChoiceHandler`` — Auto-continues static play-permission
   check for cards exiled with Pick Up the Pace.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_30_runtime import (
    MURDOCKS_CRUSADE_CAPABILITY,
    MURDOCKS_CRUSADE_HANDLER_ID,
    MURDOCKS_CRUSADE_KEYWORD_HANDLER_ID,
    MURDOCKS_CRUSADE_KEYWORD_OP,
    MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE,
    MURDOCKS_CRUSADE_MODE_STREET_JUSTICE,
    MURDOCKS_CRUSADE_MODES,
    MURDOCKS_CRUSADE_NAME,
    MURDOCKS_CRUSADE_OP,
    MURDOCKS_CRUSADE_THRESHOLD,
    PICK_UP_THE_PACE_PLAY_CAPABILITY,
    PICK_UP_THE_PACE_PLAY_HANDLER_ID,
    PICK_UP_THE_PACE_PLAY_OP,
    PICK_UP_THE_PACE_TRIGGER_CAPABILITY,
    PICK_UP_THE_PACE_TRIGGER_HANDLER_ID,
    PICK_UP_THE_PACE_TRIGGER_OP,
    TEAMWORK_KEYWORD_CAPABILITY,
    MurdocksCrusadeIntent,
    PickUpThePacePlayPermissionIntent,
    PickUpThePaceTriggerIntent,
    _current_turn_sequence,
    legal_legal_justice_targets,
    legal_street_justice_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_teamwork_fields(
    effect: Mapping[str, Any],
    default_threshold: int,
) -> tuple[int, bool, tuple[str, ...], bool]:
    threshold = int(effect.get("threshold", default_threshold))
    used_teamwork = bool(effect.get("used_teamwork", False))
    raw_refs = effect.get("teamwork_refs") or ()
    teamwork_refs = tuple(str(r) for r in raw_refs if r)
    already_paid = bool(effect.get("teamwork_already_paid", False))
    return threshold, used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# 1. Murdock's Crusade keyword node (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MurdocksCrusadeKeywordChoiceHandler:
    operation: str = MURDOCKS_CRUSADE_KEYWORD_OP
    handler_id: str = MURDOCKS_CRUSADE_KEYWORD_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork"
    rule_references: tuple[str, ...] = ("702.194",)
    capability_dependencies: tuple[str, ...] = (TEAMWORK_KEYWORD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "murdocks_crusade_keyword"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason="teamwork_keyword_cast_time_cost",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Murdock's Crusade modal exile (Street Justice / Legal Justice / both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MurdocksCrusadeChoiceHandler:
    operation: str = MURDOCKS_CRUSADE_OP
    handler_id: str = MURDOCKS_CRUSADE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_exile_teamwork"
    rule_references: tuple[str, ...] = ("406.1", "608.2b", "700.2", "702.194")
    capability_dependencies: tuple[str, ...] = (MURDOCKS_CRUSADE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_30_version",
        "_actor",
        "_source_ref",
        "threshold",
        "used_teamwork",
        "teamwork_refs",
        "teamwork_already_paid",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "murdocks_crusade_modal_exile"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_30_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_30_version for {MURDOCKS_CRUSADE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, MURDOCKS_CRUSADE_THRESHOLD
        )
        legal_creatures = tuple(
            effect.get("legal_creature_refs") or legal_street_justice_targets(context)
        )
        legal_enchantments = tuple(
            effect.get("legal_enchantment_refs") or legal_legal_justice_targets(context)
        )
        all_legal = tuple(sorted(set(legal_creatures) | set(legal_enchantments)))

        continuation = FrozenMap(
            {
                "op": MURDOCKS_CRUSADE_OP,
                "p2_b5_30_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "threshold": threshold,
                "used_teamwork": used_teamwork,
                "teamwork_refs": teamwork_refs,
                "teamwork_already_paid": already_paid,
            }
        )

        if not all_legal:
            modes = MURDOCKS_CRUSADE_MODES if used_teamwork else ()
            intent = MurdocksCrusadeIntent(
                source_ref=source_ref,
                controller=actor,
                modes=modes,
                teamwork_threshold=threshold,
                used_teamwork=used_teamwork,
                teamwork_refs=teamwork_refs,
                teamwork_already_paid=already_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        max_targets = 2 if used_teamwork else 1
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose both targets for {MURDOCKS_CRUSADE_NAME} (teamwork)."
                if used_teamwork
                else f"Choose one target mode for {MURDOCKS_CRUSADE_NAME}."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=all_legal,
                zones=("battlefield",),
                minimum=1,
                maximum=min(max_targets, len(all_legal)),
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MURDOCKS_CRUSADE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_creature_refs": legal_creatures,
                    "legal_enchantment_refs": legal_enchantments,
                    "threshold": threshold,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_30_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_30_version for {MURDOCKS_CRUSADE_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        threshold, used_teamwork, teamwork_refs, already_paid = _extract_teamwork_fields(
            effect, MURDOCKS_CRUSADE_THRESHOLD
        )
        legal_creatures = set(
            effect.get("legal_creature_refs") or legal_street_justice_targets(context)
        )
        legal_enchantments = set(
            effect.get("legal_enchantment_refs") or legal_legal_justice_targets(context)
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{MURDOCKS_CRUSADE_NAME}: expected mapping response, got {type(response).__name__}"
            )

        raw_mode = str(response.get("mode") or "")
        creature_ref = str(response.get("creature_target_ref") or "")
        ench_ref = str(response.get("enchantment_target_ref") or "")

        if used_teamwork:
            modes: tuple[str, ...] = MURDOCKS_CRUSADE_MODES
        elif raw_mode in MURDOCKS_CRUSADE_MODES:
            modes = (raw_mode,)
        else:
            chosen_modes: list[str] = []
            if creature_ref:
                chosen_modes.append(MURDOCKS_CRUSADE_MODE_STREET_JUSTICE)
            if ench_ref:
                chosen_modes.append(MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE)
            if len(chosen_modes) != 1:
                raise SemanticChoiceError(
                    f"{MURDOCKS_CRUSADE_NAME}: without teamwork, must choose exactly one mode"
                )
            modes = tuple(chosen_modes)

        if MURDOCKS_CRUSADE_MODE_STREET_JUSTICE in modes and creature_ref:
            if creature_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"{MURDOCKS_CRUSADE_NAME}: illegal Street Justice target {creature_ref!r}"
                )
        if MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE in modes and ench_ref:
            if ench_ref not in legal_enchantments:
                raise SemanticChoiceError(
                    f"{MURDOCKS_CRUSADE_NAME}: illegal Legal Justice target {ench_ref!r}"
                )

        if not used_teamwork:
            if modes == (MURDOCKS_CRUSADE_MODE_STREET_JUSTICE,) and not creature_ref:
                raise SemanticChoiceError(
                    f"{MURDOCKS_CRUSADE_NAME}: Street Justice requires creature_target_ref"
                )
            if modes == (MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE,) and not ench_ref:
                raise SemanticChoiceError(
                    f"{MURDOCKS_CRUSADE_NAME}: Legal Justice requires enchantment_target_ref"
                )

        intent = MurdocksCrusadeIntent(
            source_ref=source_ref,
            controller=actor,
            modes=modes,
            creature_target_ref=creature_ref if MURDOCKS_CRUSADE_MODE_STREET_JUSTICE in modes else "",
            enchantment_target_ref=ench_ref if MURDOCKS_CRUSADE_MODE_LEGAL_JUSTICE in modes else "",
            teamwork_threshold=threshold,
            used_teamwork=used_teamwork,
            teamwork_refs=teamwork_refs,
            teamwork_already_paid=already_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Pick Up the Pace — attack trigger & static play permission (auto-continue)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PickUpThePaceTriggerChoiceHandler:
    operation: str = PICK_UP_THE_PACE_TRIGGER_OP
    handler_id: str = PICK_UP_THE_PACE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_impulse_exile"
    rule_references: tuple[str, ...] = ("406.1", "508.1m", "603.2")
    capability_dependencies: tuple[str, ...] = (PICK_UP_THE_PACE_TRIGGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_30_version",
        "_actor",
        "_source_ref",
        "attacker_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.library", "players.zones.battlefield")
    replay_fixture: str = "pick_up_the_pace_trigger"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        intent = PickUpThePaceTriggerIntent(
            source_ref=source_ref,
            controller=actor,
            attacker_ref=attacker_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="pick_up_the_pace_exile_top_card",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


@dataclass(frozen=True, slots=True)
class PickUpThePacePlayChoiceHandler:
    operation: str = PICK_UP_THE_PACE_PLAY_OP
    handler_id: str = PICK_UP_THE_PACE_PLAY_HANDLER_ID
    schema_version: int = 1
    family: str = "static.exile_play_permission"
    rule_references: tuple[str, ...] = ("400.7", "406.1", "601.2", "611.3")
    capability_dependencies: tuple[str, ...] = (PICK_UP_THE_PACE_PLAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_30_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.exile", "players.stats")
    replay_fixture: str = "pick_up_the_pace_play_permission"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        intent = PickUpThePacePlayPermissionIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="pick_up_the_pace_play_permission_check",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


P2_B5_30_CHOICE_HANDLERS = (
    MurdocksCrusadeKeywordChoiceHandler(),
    MurdocksCrusadeChoiceHandler(),
    PickUpThePaceTriggerChoiceHandler(),
    PickUpThePacePlayChoiceHandler(),
)
