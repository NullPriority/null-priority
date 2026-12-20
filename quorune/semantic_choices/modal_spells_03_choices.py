"""Consolidated P2 Stage B choices module: modal_spells_03_choices.

Bundles: p2_b2_11_choices, p2_b3_49_choices, p2_b5_41_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_spells_01_runtime import (
    DAY_OF_THE_MOON_HANDLER_ID,
    DAY_OF_THE_MOON_OP,
    DAY_OF_THE_MOON_RUNTIME_DEPS,
    DayOfTheMoonChapterIntent,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.modal_spells_01_runtime import (
    OBSCURA_CHARM_CAPABILITY,
    OBSCURA_CHARM_HANDLER_ID,
    OBSCURA_CHARM_MODES,
    OBSCURA_CHARM_NAME,
    OBSCURA_CHARM_OP,
    OBSCURA_MODE_COUNTER,
    OBSCURA_MODE_DESTROY,
    OBSCURA_MODE_RETURN,
    PARNESSE_COPY_CAPABILITY,
    PARNESSE_COPY_HANDLER_ID,
    PARNESSE_COPY_OP,
    PARNESSE_LIFE_TAX,
    PARNESSE_NAME,
    PARNESSE_TAX_CAPABILITY,
    PARNESSE_TAX_HANDLER_ID,
    PARNESSE_TAX_OP,
    ObscuraCharmIntent,
    ParnesseCopyIntent,
    ParnesseTaxIntent,
    collect_obscura_counter_targets,
    collect_obscura_destroy_targets,
    collect_obscura_legal_modes,
    collect_obscura_return_targets,
    collect_parnesse_opponents,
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
from ..semantic_runtime.modal_spells_splinter_study_runtime import (
    SPLINTER_ALL_MODES,
    SPLINTER_LEO_CAPABILITY,
    SPLINTER_LEO_COUNTERS_HANDLER_ID,
    SPLINTER_LEO_COUNTERS_OP,
    SPLINTER_LEO_HANDLER_ID,
    SPLINTER_LEO_NAME,
    SPLINTER_LEO_OP,
    SPLINTER_LEO_TOKEN_HANDLER_ID,
    SPLINTER_LEO_TOKEN_OP,
    SPLINTER_MODE_BOTH,
    SPLINTER_MODE_COUNTERS_ONLY,
    SPLINTER_MODE_TOKEN_ONLY,
    SPLINTER_SINGLE_MODES,
    STUDY_CLASSICS_CAPABILITY,
    STUDY_CLASSICS_HANDLER_ID,
    STUDY_CLASSICS_NAME,
    STUDY_CLASSICS_OP,
    SplinterLeoCountersIntent,
    SplinterLeoTokenIntent,
    StudyTheClassicsIntent,
    _current_turn_sequence,
    legal_creatures_on_battlefield,
    legal_players_in_game,
)


# === p2_b2_11_choices ===
@dataclass(frozen=True, slots=True)
class DayOfTheMoonChoiceHandler:
    operation: str = DAY_OF_THE_MOON_OP
    handler_id: str = DAY_OF_THE_MOON_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("201.3", "608.2d", "701.38", "714.3")
    capability_dependencies: tuple[str, ...] = DAY_OF_THE_MOON_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_11_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.type",
    )
    mutation_path: tuple[str, ...] = (
        "DayOfTheMoonChapterIntent",
        "execute_day_of_the_moon_intent",
        "_apply_goad",
    )
    replay_fixture: str = "day-of-the-moon"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_26",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
        ):
            raise SemanticChoiceError("Day of the Moon chapter effect is malformed")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a creature card name, then goad all creatures "
                    "with a name chosen for Day of the Moon."
                ),
                choice=ScalarChoice(
                    field_name="card_name",
                    value_type="card_name",
                    nonempty=True,
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        source_oid = effect.get("_source_object_id")
        source_logical = effect.get("_source_logical_object_id")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
        ):
            raise SemanticChoiceError("Day of the Moon continuation is invalid")
        raw_name = str(response.get("card_name") or "").strip()
        if not raw_name:
            raise SemanticChoiceError("Choose a creature card name")
        canonical = query.canonical_card_name(raw_name)
        if canonical is None:
            raise SemanticChoiceError(f"{raw_name!r} is not a recognized Magic card name")
        intent = DayOfTheMoonChapterIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            chosen_name=canonical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Day of the Moon"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b3_49_choices ===
def _query_obj(context: Any) -> Any:
    return getattr(context, "query", None) or context


def _player_life(obj: Any, player_id: str) -> int:
    st = getattr(obj, "state", obj)
    players = getattr(st, "players", None)
    if isinstance(players, Mapping):
        p = players.get(player_id)
        if p is not None:
            return int(getattr(p, "life", 0))
    return 0


# ---------------------------------------------------------------------------
# 1. Obscura Charm — modal instant
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ObscuraCharmChoiceHandler:
    operation: str = OBSCURA_CHARM_OP
    handler_id: str = OBSCURA_CHARM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_three_mode"
    rule_references: tuple[str, ...] = ("700.2", "601.2b", "701.5", "701.7")
    capability_dependencies: tuple[str, ...] = (OBSCURA_CHARM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_49_version",
        "_actor",
        "_source_ref",
        "_step",
        "_chosen_mode",
        "_legal_modes",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "step", "legal_modes", "legal_targets")
    mutation_path: tuple[str, ...] = ("zones", "stack")
    replay_fixture: str = "obscura-charm"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_109",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_49_version") != 1:
            raise SemanticChoiceError("Obscura Charm effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Obscura Charm requires a valid actor")
        source_ref = effect.get("_source_ref")
        qobj = _query_obj(context)

        chosen_mode = effect.get("_chosen_mode")
        if chosen_mode is None:
            legal_modes = collect_obscura_legal_modes(qobj, actor, exclude_ref=source_ref)
            if not legal_modes:
                legal_modes = OBSCURA_CHARM_MODES
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref or "",
                    "_step": "choose_mode",
                    "_legal_modes": legal_modes,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{OBSCURA_CHARM_NAME}: Choose one mode.",
                    choice=ScalarChoice(
                        field_name="mode",
                        legal_values=legal_modes,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": OBSCURA_CHARM_NAME,
                            "step": "choose_mode",
                            "legal_modes": legal_modes,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if chosen_mode not in OBSCURA_CHARM_MODES:
            raise SemanticChoiceError(f"Invalid Obscura Charm mode: {chosen_mode!r}")

        if chosen_mode == OBSCURA_MODE_RETURN:
            legal_targets = collect_obscura_return_targets(qobj, actor)
            zones = ("graveyard",)
        elif chosen_mode == OBSCURA_MODE_COUNTER:
            legal_targets = collect_obscura_counter_targets(qobj, exclude_ref=source_ref)
            zones = ("stack",)
        else:
            legal_targets = collect_obscura_destroy_targets(qobj)
            zones = ("battlefield",)

        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="obscura_charm_no_legal_targets"),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_source_ref": source_ref or "",
                        "_step": "fizzle",
                        "_chosen_mode": chosen_mode,
                        "_legal_targets": (),
                    }
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref or "",
                "_step": "choose_target",
                "_chosen_mode": chosen_mode,
                "_legal_targets": legal_targets,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{OBSCURA_CHARM_NAME}: Choose a target for {chosen_mode}.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_targets,
                    zones=zones,
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": OBSCURA_CHARM_NAME,
                        "step": "choose_target",
                        "chosen_mode": chosen_mode,
                        "legal_targets": legal_targets,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref") or None
        step = effect.get("_step")
        if effect.get("p2_b3_49_version") != 1 or type(actor) is not str or not actor:
            raise SemanticChoiceError("Obscura Charm continuation is invalid")

        if step == "choose_mode":
            legal_modes = tuple(effect.get("_legal_modes") or OBSCURA_CHARM_MODES)
            chosen_mode = response.get("mode")
            if type(chosen_mode) is not str or chosen_mode not in legal_modes:
                raise SemanticChoiceError(
                    f"Invalid mode {chosen_mode!r}; must be one of {legal_modes}"
                )
            next_effect = FrozenMap(
                {
                    **dict(effect),
                    "_chosen_mode": chosen_mode,
                    "_step": "choose_target",
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(dict(next_effect),),
            )

        if step == "fizzle":
            chosen_mode = str(effect.get("_chosen_mode") or OBSCURA_MODE_DESTROY)
            return SemanticChoiceCompletion(
                intents=(
                    ObscuraCharmIntent(
                        actor=actor,
                        controller=actor,
                        mode=chosen_mode,
                        target_ref=None,
                        source_ref=source_ref,
                        reason=OBSCURA_CHARM_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        if step == "choose_target":
            chosen_mode = str(effect.get("_chosen_mode") or "")
            legal_targets = tuple(effect.get("_legal_targets") or ())
            raw_target = response.get("target_ref")
            if isinstance(raw_target, (list, tuple)):
                if len(raw_target) != 1:
                    raise SemanticChoiceError("Obscura Charm requires exactly 1 target")
                target_ref = str(raw_target[0])
            elif isinstance(raw_target, str):
                target_ref = raw_target
            else:
                raise SemanticChoiceError(f"Invalid target_ref: {raw_target!r}")
            if target_ref not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal target {target_ref!r}; must be one of {legal_targets}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ObscuraCharmIntent(
                        actor=actor,
                        controller=actor,
                        mode=chosen_mode,
                        target_ref=target_ref,
                        source_ref=source_ref,
                        reason=OBSCURA_CHARM_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Unknown Obscura Charm step: {step!r}")


# ---------------------------------------------------------------------------
# 2. Parnesse, the Subtle Brush — pay 4 life or counter trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ParnesseTaxTriggerChoiceHandler:
    operation: str = PARNESSE_TAX_OP
    handler_id: str = PARNESSE_TAX_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.target_tax_pay_life"
    rule_references: tuple[str, ...] = ("119.4", "603.2", "701.5")
    capability_dependencies: tuple[str, ...] = (PARNESSE_TAX_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_49_version",
        "_actor",
        "_opponent_id",
        "_spell_or_ability_ref",
        "_source_ref",
        "_legal_decisions",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "opponent_id",
        "spell_or_ability_ref",
        "life_cost",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = ("life", "stack")
    replay_fixture: str = "parnesse-tax-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_109",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_49_version") != 1:
            raise SemanticChoiceError("Parnesse tax effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Parnesse tax requires a valid actor")
        opponent_id = effect.get("_opponent_id")
        if type(opponent_id) is not str or not opponent_id:
            raise SemanticChoiceError("Parnesse tax requires a valid opponent_id")
        spell_ref = effect.get("_spell_or_ability_ref")
        if type(spell_ref) is not str or not spell_ref:
            raise SemanticChoiceError("Parnesse tax requires a valid spell_or_ability_ref")
        source_ref = effect.get("_source_ref") or ""

        qobj = _query_obj(context)
        opp_life = _player_life(qobj, opponent_id)
        if opp_life >= PARNESSE_LIFE_TAX:
            legal_decisions: tuple[str, ...] = ("pay_life", "decline")
        else:
            legal_decisions = ("decline",)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_opponent_id": opponent_id,
                "_spell_or_ability_ref": spell_ref,
                "_source_ref": source_ref,
                "_legal_decisions": legal_decisions,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PARNESSE_NAME}: {opponent_id}, pay {PARNESSE_LIFE_TAX} life "
                    f"or {spell_ref} is countered."
                ),
                choice=ScalarChoice(
                    field_name="decision",
                    legal_values=legal_decisions,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PARNESSE_NAME,
                        "opponent_id": opponent_id,
                        "spell_or_ability_ref": spell_ref,
                        "life_cost": PARNESSE_LIFE_TAX,
                        "legal_decisions": legal_decisions,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        opponent_id = effect.get("_opponent_id")
        spell_ref = effect.get("_spell_or_ability_ref")
        source_ref = effect.get("_source_ref") or None
        legal_decisions = tuple(effect.get("_legal_decisions") or ("decline",))

        if (
            effect.get("p2_b3_49_version") != 1
            or type(actor) is not str
            or not actor
            or type(opponent_id) is not str
            or not opponent_id
            or type(spell_ref) is not str
            or not spell_ref
        ):
            raise SemanticChoiceError("Parnesse tax continuation is invalid")

        decision = response.get("decision")
        if type(decision) is not str or decision not in legal_decisions:
            raise SemanticChoiceError(
                f"Invalid decision {decision!r}; must be one of {legal_decisions}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ParnesseTaxIntent(
                    actor=opponent_id,
                    controller=actor,
                    opponent_id=opponent_id,
                    spell_or_ability_ref=spell_ref,
                    paid=(decision == "pay_life"),
                    source_ref=source_ref,
                    reason=PARNESSE_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Parnesse, the Subtle Brush — share spell copy with opponent trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ParnesseCopyTriggerChoiceHandler:
    operation: str = PARNESSE_COPY_OP
    handler_id: str = PARNESSE_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.copy_spell_share_opponent"
    rule_references: tuple[str, ...] = ("603.2", "707.10")
    capability_dependencies: tuple[str, ...] = (PARNESSE_COPY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_49_version",
        "_actor",
        "_copied_spell_ref",
        "_source_ref",
        "_step",
        "_opponent_id",
        "_legal_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "step",
        "copied_spell_ref",
        "opponent_id",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("stack",)
    replay_fixture: str = "parnesse-copy-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_109",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_49_version") != 1:
            raise SemanticChoiceError("Parnesse copy effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Parnesse copy requires a valid actor")
        copied_ref = effect.get("_copied_spell_ref")
        if type(copied_ref) is not str or not copied_ref:
            raise SemanticChoiceError("Parnesse copy requires a valid copied_spell_ref")
        source_ref = effect.get("_source_ref") or ""
        qobj = _query_obj(context)

        opponent_id = effect.get("_opponent_id")
        if opponent_id is None:
            opponents = collect_parnesse_opponents(qobj, actor)
            legal_values = tuple(opponents) + ("none",)
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_copied_spell_ref": copied_ref,
                    "_source_ref": source_ref,
                    "_step": "choose_opponent",
                    "_legal_opponents": legal_values,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{PARNESSE_NAME}: Choose up to one opponent to offer a copy "
                        f"of {copied_ref} (or 'none')."
                    ),
                    choice=ScalarChoice(
                        field_name="opponent_id",
                        legal_values=legal_values,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": PARNESSE_NAME,
                            "step": "choose_opponent",
                            "copied_spell_ref": copied_ref,
                            "legal_opponents": legal_values,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_copied_spell_ref": copied_ref,
                "_source_ref": source_ref,
                "_step": "opponent_decide",
                "_opponent_id": opponent_id,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PARNESSE_NAME}: {opponent_id}, would you like to copy {copied_ref}?"
                ),
                choice=ScalarChoice(
                    field_name="decision",
                    legal_values=("copy", "decline"),
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PARNESSE_NAME,
                        "step": "opponent_decide",
                        "copied_spell_ref": copied_ref,
                        "opponent_id": opponent_id,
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        copied_ref = effect.get("_copied_spell_ref")
        source_ref = effect.get("_source_ref") or None
        step = effect.get("_step")

        if (
            effect.get("p2_b3_49_version") != 1
            or type(actor) is not str
            or not actor
            or type(copied_ref) is not str
            or not copied_ref
        ):
            raise SemanticChoiceError("Parnesse copy continuation is invalid")

        if step == "choose_opponent":
            legal_opponents = tuple(effect.get("_legal_opponents") or ("none",))
            chosen = response.get("opponent_id")
            if type(chosen) is not str or chosen not in legal_opponents:
                raise SemanticChoiceError(
                    f"Invalid opponent choice {chosen!r}; must be one of {legal_opponents}"
                )
            if chosen == "none":
                return SemanticChoiceCompletion(
                    intents=(
                        ParnesseCopyIntent(
                            actor=actor,
                            controller=actor,
                            opponent_id=None,
                            copied_spell_ref=copied_ref,
                            accepted=False,
                            source_ref=source_ref,
                            reason=PARNESSE_NAME,
                        ),
                    ),
                    prepend_effects=(),
                )
            next_effect = FrozenMap(
                {
                    **dict(effect),
                    "_opponent_id": chosen,
                    "_step": "opponent_decide",
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(dict(next_effect),),
            )

        if step == "opponent_decide":
            opponent_id = str(effect.get("_opponent_id") or "")
            decision = response.get("decision")
            if type(decision) is not str or decision not in ("copy", "decline"):
                raise SemanticChoiceError(
                    f"Invalid decision {decision!r}; must be 'copy' or 'decline'"
                )
            raw_targets = response.get("new_targets") or ()
            if isinstance(raw_targets, (list, tuple)):
                new_targets = tuple(str(t) for t in raw_targets)
            else:
                new_targets = ()
            return SemanticChoiceCompletion(
                intents=(
                    ParnesseCopyIntent(
                        actor=opponent_id,
                        controller=actor,
                        opponent_id=opponent_id,
                        copied_spell_ref=copied_ref,
                        accepted=(decision == "copy"),
                        new_targets=new_targets,
                        source_ref=source_ref,
                        reason=PARNESSE_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Unknown Parnesse copy step: {step!r}")


P2_B3_49_CHOICE_HANDLERS = (
    ObscuraCharmChoiceHandler(),
    ParnesseTaxTriggerChoiceHandler(),
    ParnesseCopyTriggerChoiceHandler(),
)


# === p2_b5_41_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option", "target_player", "player"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


def _token_followup(
    *,
    actor: str,
    source_ref: str,
    then_counters: bool,
    turn_sequence: int,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": SPLINTER_LEO_TOKEN_OP,
            "p2_b5_41_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "then_counters": bool(then_counters),
            "turn_sequence": turn_sequence,
        }
    )


def _counters_followup(
    *,
    actor: str,
    source_ref: str,
    excluded_players: tuple[str, ...],
    turn_sequence: int,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": SPLINTER_LEO_COUNTERS_OP,
            "p2_b5_41_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "excluded_players": tuple(excluded_players),
            "turn_sequence": turn_sequence,
        }
    )


# ---------------------------------------------------------------------------
# 1. Splinter & Leo, Father & Son — modal ETB choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoChoiceHandler:
    operation: str = SPLINTER_LEO_OP
    handler_id: str = SPLINTER_LEO_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("603.1", "603.3", "608.2b", "700.2", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "splinter_leo_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_players",
                    prepend_effects=(),
                ),
            )
        legal_modes = SPLINTER_ALL_MODES if len(players) >= 2 else SPLINTER_SINGLE_MODES
        continuation = FrozenMap(
            {
                "op": SPLINTER_LEO_OP,
                "p2_b5_41_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{SPLINTER_LEO_NAME}: choose one or both modes (each mode must target a different player).",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": legal_modes,
                    "legal_players": players,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        legal_modes = set(SPLINTER_ALL_MODES if len(players) >= 2 else SPLINTER_SINGLE_MODES)

        mode = _extract_scalar_value(response, "mode")
        if mode not in legal_modes:
            raise SemanticChoiceError(f"{SPLINTER_LEO_NAME}: invalid mode {mode!r}")

        if mode == SPLINTER_MODE_TOKEN_ONLY:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    _token_followup(
                        actor=actor,
                        source_ref=source_ref,
                        then_counters=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        if mode == SPLINTER_MODE_COUNTERS_ONLY:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    _counters_followup(
                        actor=actor,
                        source_ref=source_ref,
                        excluded_players=(),
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        # both: pick token target first, then chain counters target excluding it
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                _token_followup(
                    actor=actor,
                    source_ref=source_ref,
                    then_counters=True,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Splinter & Leo mode 1 — target player creates a 2/2 red Mutant token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoTokenChoiceHandler:
    operation: str = SPLINTER_LEO_TOKEN_OP
    handler_id: str = SPLINTER_LEO_TOKEN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("111.2", "608.2b", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "then_counters",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "splinter_leo_token_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        then_counters = bool(effect.get("then_counters", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_players_for_token",
                    prepend_effects=(),
                ),
            )
        continuation = _token_followup(
            actor=actor,
            source_ref=source_ref,
            then_counters=then_counters,
            turn_sequence=turn_seq,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target player to create a 2/2 red Mutant creature token ({SPLINTER_LEO_NAME}).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "mode": "token",
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                    "then_counters": then_counters,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        then_counters = bool(effect.get("then_counters", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_players_in_game(context)
        )
        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: illegal token target player {target_player!r}"
            )
        intent = SplinterLeoTokenIntent(
            source_ref=source_ref,
            controller=actor,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        prepend: tuple[FrozenMap, ...] = ()
        if then_counters:
            prepend = (
                _counters_followup(
                    actor=actor,
                    source_ref=source_ref,
                    excluded_players=(target_player,),
                    turn_sequence=turn_seq,
                ),
            )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 3. Splinter & Leo mode 2 — put a +1/+1 counter on each other creature target player controls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SplinterLeoCountersChoiceHandler:
    operation: str = SPLINTER_LEO_COUNTERS_OP
    handler_id: str = SPLINTER_LEO_COUNTERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_distinct_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2b", "700.2d")
    capability_dependencies: tuple[str, ...] = (SPLINTER_LEO_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "excluded_players",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players", "players.zones.battlefield")
    replay_fixture: str = "splinter_leo_counters_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_legal = (
            tuple(effect.get("legal_players"))
            if "legal_players" in effect
            else legal_players_in_game(context, excluded_players=excluded)
        )
        legal = tuple(s for s in raw_legal if s not in excluded)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_distinct_legal_players_for_counters",
                    prepend_effects=(),
                ),
            )
        continuation = _counters_followup(
            actor=actor,
            source_ref=source_ref,
            excluded_players=excluded,
            turn_sequence=turn_seq,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a different target player to put a +1/+1 counter on each other creature they control ({SPLINTER_LEO_NAME}).",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPLINTER_LEO_NAME,
                    "mode": "counters",
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal,
                    "excluded_players": excluded,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {SPLINTER_LEO_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_legal = (
            tuple(effect.get("legal_players"))
            if "legal_players" in effect
            else legal_players_in_game(context, excluded_players=excluded)
        )
        legal = {s for s in raw_legal if s not in excluded}
        target_player = _extract_scalar_value(response, "target_player")
        if target_player in excluded:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: each mode must target a different player (got {target_player!r})"
            )
        if target_player not in legal:
            raise SemanticChoiceError(
                f"{SPLINTER_LEO_NAME}: illegal counters target player {target_player!r}"
            )
        intent = SplinterLeoCountersIntent(
            source_ref=source_ref,
            controller=actor,
            target_player=target_player,
            excluded_players=excluded,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Study the Classics — +1/+1 counter, double counters, gain life equal to count
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StudyTheClassicsChoiceHandler:
    operation: str = STUDY_CLASSICS_OP
    handler_id: str = STUDY_CLASSICS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_double_gain_life"
    rule_references: tuple[str, ...] = ("119.3", "122.1a", "608.2b", "701.10e")
    capability_dependencies: tuple[str, ...] = (STUDY_CLASSICS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_41_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "study_the_classics_target"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {STUDY_CLASSICS_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )
        continuation = FrozenMap(
            {
                "op": STUDY_CLASSICS_OP,
                "p2_b5_41_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {STUDY_CLASSICS_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STUDY_CLASSICS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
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
        if effect.get("p2_b5_41_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_41_version for {STUDY_CLASSICS_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{STUDY_CLASSICS_NAME}: illegal target creature {target_ref!r}"
            )
        intent = StudyTheClassicsIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_41_CHOICE_HANDLERS = (
    SplinterLeoChoiceHandler(),
    SplinterLeoTokenChoiceHandler(),
    SplinterLeoCountersChoiceHandler(),
    StudyTheClassicsChoiceHandler(),
)


__all__ = [
    "DayOfTheMoonChoiceHandler",
]
