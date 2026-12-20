"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-109``
(``p2-b3-49``).

1. ``ObscuraCharmChoiceHandler`` — Two-step modal instant:
   - Step 1: Choose one mode via ``ScalarChoice`` (only modes with legal
     targets are offered when at least one mode has a legal target).
   - Step 2: Choose one legal target via ``ObjectChoice``. Emits
     ``ObscuraCharmIntent``.
2. ``ParnesseTaxTriggerChoiceHandler`` — Prompts the opposing controller of
   the targeting spell/ability via ``ScalarChoice`` to either pay 4 life or
   decline (counter). If the opponent has fewer than 4 life, only ``decline``
   is offered. Emits ``ParnesseTaxIntent``.
3. ``ParnesseCopyTriggerChoiceHandler`` — Two-step copy-sharing trigger:
   - Step 1: Parnesse's controller chooses up to one opponent via
     ``ScalarChoice`` (opponent IDs plus ``"none"``).
   - Step 2: If an opponent is chosen, that opponent decides whether to copy
     the spell (``"copy"`` / ``"decline"``). Emits ``ParnesseCopyIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_49_runtime import (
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
