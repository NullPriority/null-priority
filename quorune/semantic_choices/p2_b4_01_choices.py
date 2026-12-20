"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-121``
(``p2-b4-01``).

1. ``SmokeSpiritsAidChoiceHandler`` — Auto-continues to emit
   ``SmokeSpiritsAidIntent`` (creates up to X red Smoke Blessing Aura tokens
   attached to the targeted creatures).
2. ``SmokeBlessingDeathChoiceHandler`` — Auto-continues to emit
   ``SmokeBlessingDeathIntent`` (deals 1 damage to enchanted creature's
   controller and creates a Treasure token for the Aura's controller).
3. ``DonalHeraldOfWingsChoiceHandler`` — Asks the controller whether to copy
   the qualifying flying nonlegendary creature spell (yes/no) as a 1/1 Spirit
   token copy (once each turn).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_01_runtime import (
    DONAL_CAPABILITY,
    DONAL_HANDLER_ID,
    DONAL_NAME,
    DONAL_OP,
    SMOKE_BLESSING_DEATH_HANDLER_ID,
    SMOKE_BLESSING_DEATH_OP,
    SMOKE_BLESSING_TOKEN_NAME,
    SMOKE_SPIRITS_AID_CAPABILITY,
    SMOKE_SPIRITS_AID_HANDLER_ID,
    SMOKE_SPIRITS_AID_NAME,
    SMOKE_SPIRITS_AID_OP,
    DonalHeraldOfWingsCopyIntent,
    SmokeBlessingDeathIntent,
    SmokeSpiritsAidIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


@dataclass(frozen=True, slots=True)
class SmokeSpiritsAidChoiceHandler:
    operation: str = SMOKE_SPIRITS_AID_OP
    handler_id: str = SMOKE_SPIRITS_AID_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.create_attached_aura_tokens"
    rule_references: tuple[str, ...] = ("111.10a", "303.4f", "608.2b")
    capability_dependencies: tuple[str, ...] = (SMOKE_SPIRITS_AID_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_source_ref",
        "_x_value",
        "_target_refs",
        "_target_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "x_value")
    mutation_path: tuple[str, ...] = ("zones", "battlefield", "annotations")
    replay_fixture: str = "smoke-spirits-aid"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Smoke Spirits' Aid effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Smoke Spirits' Aid requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = max(0, int(effect.get("_x_value", effect.get("x_value", 0)) or 0))
        target_refs = tuple(str(r) for r in (effect.get("_target_refs") or ()))
        target_loids = tuple(str(l) for l in (effect.get("_target_logical_ids") or ()))
        intent = SmokeSpiritsAidIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=target_refs,
            target_logical_ids=target_loids,
            x_value=x_value,
            reason=SMOKE_SPIRITS_AID_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{SMOKE_SPIRITS_AID_NAME}: create up to {x_value} {SMOKE_BLESSING_TOKEN_NAME} Aura token(s)",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Smoke Spirits' Aid resolves with already-declared targets")


@dataclass(frozen=True, slots=True)
class SmokeBlessingDeathChoiceHandler:
    operation: str = SMOKE_BLESSING_DEATH_OP
    handler_id: str = SMOKE_BLESSING_DEATH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.aura_enchanted_creature_dies"
    rule_references: tuple[str, ...] = ("603.2", "111.10a")
    capability_dependencies: tuple[str, ...] = (SMOKE_SPIRITS_AID_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_aura_ref",
        "_enchanted_ref",
        "_enchanted_controller",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("aura_ref", "enchanted_ref")
    mutation_path: tuple[str, ...] = ("life", "zones", "battlefield")
    replay_fixture: str = "smoke-blessing-death"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Smoke Blessing death trigger version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Smoke Blessing death trigger requires a valid actor")
        enchanted_controller = str(effect.get("_enchanted_controller") or "")
        intent = SmokeBlessingDeathIntent(
            actor=actor,
            aura_ref=str(effect.get("_aura_ref") or ""),
            enchanted_ref=str(effect.get("_enchanted_ref") or ""),
            enchanted_controller=enchanted_controller,
            reason=SMOKE_BLESSING_TOKEN_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{SMOKE_BLESSING_TOKEN_NAME}: deal 1 damage to {enchanted_controller} and create a Treasure token",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Smoke Blessing death trigger does not pause for a player choice")


@dataclass(frozen=True, slots=True)
class DonalHeraldOfWingsChoiceHandler:
    operation: str = DONAL_OP
    handler_id: str = DONAL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.copy_creature_spell_once_per_turn"
    rule_references: tuple[str, ...] = ("603.2", "707.10")
    capability_dependencies: tuple[str, ...] = (DONAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_01_version",
        "_actor",
        "_source_object_id",
        "_source_stack_ref",
        "_spell_snapshot",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_stack_ref",)
    mutation_path: tuple[str, ...] = ("stack", "stats")
    replay_fixture: str = "donal-herald-of-wings"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_121",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_01_version") != 1:
            raise SemanticChoiceError("Donal, Herald of Wings effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Donal, Herald of Wings requires a valid actor")
        source_oid = str(effect.get("_source_object_id") or "")
        source_stack_ref = str(effect.get("_source_stack_ref") or "")
        snap = dict(effect.get("_spell_snapshot") or {})

        # Support direct auto-continue when caller explicitly sets _copy_chosen.
        if "_copy_chosen" in effect:
            chosen = bool(effect["_copy_chosen"])
            intent = DonalHeraldOfWingsCopyIntent(
                actor=actor,
                source_object_id=source_oid,
                source_stack_ref=source_stack_ref,
                copy_chosen=chosen,
                spell_snapshot=snap,
                reason=DONAL_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{DONAL_NAME}: {'copy' if chosen else 'decline to copy'} {source_stack_ref}",
                ),
            )

        cont = FrozenMap(
            {
                "op": self.operation,
                "p2_b4_01_version": 1,
                "_actor": actor,
                "_source_object_id": source_oid,
                "_source_stack_ref": source_stack_ref,
                "_spell_snapshot": FrozenMap(snap),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DONAL_NAME}: Copy {snap.get('label') or source_stack_ref} "
                    "as a 1/1 Spirit in addition to its other types?"
                ),
                choice=ScalarChoice(
                    field_name="copy",
                    legal_values=("yes", "no"),
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        actor = str(eff["_actor"])
        raw_choice = response.get("copy")
        if raw_choice not in ("yes", "no", True, False):
            raise SemanticChoiceError(f"Invalid Donal copy choice: {raw_choice!r}")
        chosen = raw_choice in ("yes", True)
        intent = DonalHeraldOfWingsCopyIntent(
            actor=actor,
            source_object_id=str(eff.get("_source_object_id") or ""),
            source_stack_ref=str(eff.get("_source_stack_ref") or ""),
            copy_chosen=chosen,
            spell_snapshot=dict(eff.get("_spell_snapshot") or {}),
            reason=DONAL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_01_CHOICE_HANDLERS = (
    SmokeSpiritsAidChoiceHandler(),
    SmokeBlessingDeathChoiceHandler(),
    DonalHeraldOfWingsChoiceHandler(),
)
