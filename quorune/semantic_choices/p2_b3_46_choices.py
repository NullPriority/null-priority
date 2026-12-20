"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-106``
(``p2-b3-46``).

1. ``FamilysFavorAttackChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose a target attacking creature to receive a shield counter and the
   end-of-turn combat-damage-to-player draw trigger.
2. ``IdentityThiefAttackChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` (``minimum=0, maximum=1``) to choose another nontoken
   creature to exile (or decline). If exiled, Identity Thief becomes a copy
   until end of turn and the exiled card returns at the beginning of the next
   end step.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_46_runtime import (
    FAMILYS_FAVOR_ATTACK_HANDLER_ID,
    FAMILYS_FAVOR_ATTACK_OP,
    FAMILYS_FAVOR_CAPABILITY,
    FAMILYS_FAVOR_NAME,
    IDENTITY_THIEF_ATTACK_HANDLER_ID,
    IDENTITY_THIEF_ATTACK_OP,
    IDENTITY_THIEF_CAPABILITY,
    IDENTITY_THIEF_NAME,
    FamilysFavorAttackIntent,
    IdentityThiefAttackIntent,
    legal_familys_favor_targets,
    legal_identity_thief_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    raw = response.get(field_name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    raise SemanticChoiceError(f"Choice field {field_name!r} must be a ref string or sequence")


# ---------------------------------------------------------------------------
# 1. Family's Favor — attack trigger target choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FamilysFavorAttackChoiceHandler:
    operation: str = FAMILYS_FAVOR_ATTACK_OP
    handler_id: str = FAMILYS_FAVOR_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.shield_and_draw_grant"
    rule_references: tuple[str, ...] = ("118.12", "122.1c", "508.3c", "603.2")
    capability_dependencies: tuple[str, ...] = (FAMILYS_FAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_46_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("counters", "annotations")
    replay_fixture: str = "familys-favor-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_106",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_46_version") != 1:
            raise SemanticChoiceError("Family's Favor effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Family's Favor requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")

        preset = effect.get("_legal_refs")
        if isinstance(preset, (list, tuple)):
            legal_refs = tuple(str(r) for r in preset if r)
        elif hasattr(context, "state") and hasattr(context.state, "cards"):
            legal_refs = legal_familys_favor_targets(context, actor)
        else:
            legal_refs = ()

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_attacking_creatures"),
                continuation_effect=FrozenMap(dict(effect)),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_source_object_id": source_oid,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FAMILYS_FAVOR_NAME}: Choose a target attacking creature "
                    "to put a shield counter on."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FAMILYS_FAVOR_NAME,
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
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_oid = str(continuation.get("_source_object_id") or "")
        legal_refs = tuple(str(r) for r in (continuation.get("_legal_refs") or ()))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Family's Favor target_ref must be one of {legal_refs!r}"
            )
        intent = FamilysFavorAttackIntent(
            actor=actor,
            target_ref=selected[0],
            source_ref=source_ref,
            source_object_id=source_oid,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Identity Thief — attack trigger optional exile + copy + delayed return
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class IdentityThiefAttackChoiceHandler:
    operation: str = IDENTITY_THIEF_ATTACK_OP
    handler_id: str = IDENTITY_THIEF_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.exile_copy_delayed_return"
    rule_references: tuple[str, ...] = ("508.3a", "603.7", "610.3", "707.2")
    capability_dependencies: tuple[str, ...] = (IDENTITY_THIEF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_46_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("zones", "annotations")
    replay_fixture: str = "identity-thief-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_106",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_46_version") != 1:
            raise SemanticChoiceError("Identity Thief effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Identity Thief requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        source_lid = str(effect.get("_source_logical_object_id") or "")

        preset = effect.get("_legal_refs")
        if isinstance(preset, (list, tuple)):
            legal_refs = tuple(str(r) for r in preset if r)
        elif hasattr(context, "state") and hasattr(context.state, "cards"):
            legal_refs = legal_identity_thief_targets(context, actor, source_oid)
        else:
            legal_refs = ()

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_nontoken_creatures"),
                continuation_effect=FrozenMap(dict(effect)),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_lid,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IDENTITY_THIEF_NAME}: You may exile another target nontoken "
                    "creature to become a copy of it until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=0,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": IDENTITY_THIEF_NAME,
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
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_oid = str(continuation.get("_source_object_id") or "")
        source_lid = str(continuation.get("_source_logical_object_id") or "")
        legal_refs = tuple(str(r) for r in (continuation.get("_legal_refs") or ()))

        selected = _extract_selected_refs(response, "target_ref")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    IdentityThiefAttackIntent(
                        actor=actor,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        source_ref=source_ref,
                        target_ref="",
                        may_exile=False,
                    ),
                )
            )
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Identity Thief target_ref must be empty or one of {legal_refs!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                IdentityThiefAttackIntent(
                    actor=actor,
                    source_object_id=source_oid,
                    source_logical_object_id=source_lid,
                    source_ref=source_ref,
                    target_ref=selected[0],
                    may_exile=True,
                ),
            )
        )


P2_B3_46_CHOICE_HANDLERS = (
    FamilysFavorAttackChoiceHandler(),
    IdentityThiefAttackChoiceHandler(),
)

__all__ = [
    "FamilysFavorAttackChoiceHandler",
    "IdentityThiefAttackChoiceHandler",
    "P2_B3_46_CHOICE_HANDLERS",
]
