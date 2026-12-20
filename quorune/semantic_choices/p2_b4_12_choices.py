"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-132``
(``p2-b4-12``).

1. ``BerserkersFrenzyChoiceHandler`` — Rolls two d20 ignoring the lower roll.
   - On 1-14: prompts controller via ``ObjectChoice`` to choose any number of
     creatures on the battlefield; they block this turn if able.
   - On 15-20: auto-continues to emit ``BerserkersFrenzyIntent`` granting the
     controller authority to choose which creatures block this turn and how
     those creatures block.
2. ``ChaosChannelerAttackChoiceHandler`` — Auto-continues to emit
   ``ChaosChannelerAttackIntent``, rolling a d20 and exiling 1 (1-9),
   2 (10-19), or 3 (20) top cards of the controller's library with impulse
   play permission this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_12_runtime import (
    BERSERKERS_FRENZY_CAPABILITY,
    BERSERKERS_FRENZY_HANDLER_ID,
    BERSERKERS_FRENZY_NAME,
    BERSERKERS_FRENZY_OP,
    CHAOS_CHANNELER_CAPABILITY,
    CHAOS_CHANNELER_HANDLER_ID,
    CHAOS_CHANNELER_NAME,
    CHAOS_CHANNELER_OP,
    BerserkersFrenzyIntent,
    ChaosChannelerAttackIntent,
    berserkers_frenzy_mode,
    berserkers_frenzy_roll,
    chaos_channeler_exile_count,
    chaos_channeler_roll,
    legal_battlefield_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Berserker's Frenzy — roll 2d20 drop lowest, block control
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BerserkersFrenzyChoiceHandler:
    operation: str = BERSERKERS_FRENZY_OP
    handler_id: str = BERSERKERS_FRENZY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_2d20_block_control"
    rule_references: tuple[str, ...] = ("509.1b", "509.1c", "706.2", "706.6")
    capability_dependencies: tuple[str, ...] = (BERSERKERS_FRENZY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_12_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_samples",
        "_ignored_indices",
        "_result",
        "_mode",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "samples",
        "ignored_indices",
        "result",
        "mode",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("annotations", "players.stats")
    replay_fixture: str = "berserkers-frenzy-roll-2d20"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_132",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_12_version") != 1:
            raise SemanticChoiceError("Berserker's Frenzy effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Berserker's Frenzy requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Berserker's Frenzy requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        roll = berserkers_frenzy_roll(
            context,
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        result = roll.single_result
        mode = berserkers_frenzy_mode(result)

        if mode == "must_block":
            candidates = legal_battlefield_creatures(context)
            candidate_refs = tuple(c.ref for c in candidates)
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "_samples": roll.samples,
                    "_ignored_indices": roll.ignored_indices,
                    "_result": result,
                    "_mode": mode,
                    "_candidate_refs": candidate_refs,
                }
            )
            if not candidate_refs:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{BERSERKERS_FRENZY_NAME}: rolled {result} "
                            "(no creatures on battlefield)."
                        ),
                        choice=AutoContinue(
                            reason="berserkers_frenzy_no_creatures",
                            prepend_effects=(),
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": BERSERKERS_FRENZY_NAME,
                                "source_ref": source_ref,
                                "samples": roll.samples,
                                "ignored_indices": roll.ignored_indices,
                                "result": result,
                                "mode": mode,
                                "candidate_refs": (),
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BERSERKERS_FRENZY_NAME}: rolled {result} "
                        "(1-14). Choose any number of creatures to block this turn if able."
                    ),
                    choice=ObjectChoice(
                        field_name="selected_refs",
                        legal_refs=candidate_refs,
                        zones=("battlefield",),
                        minimum=0,
                        maximum=len(candidate_refs),
                        optional=True,
                        distinct=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BERSERKERS_FRENZY_NAME,
                            "source_ref": source_ref,
                            "samples": roll.samples,
                            "ignored_indices": roll.ignored_indices,
                            "result": result,
                            "mode": mode,
                            "candidate_refs": candidate_refs,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        # 15-20: controller chooses which creatures block this turn and how they block.
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_samples": roll.samples,
                "_ignored_indices": roll.ignored_indices,
                "_result": result,
                "_mode": mode,
                "_candidate_refs": (),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{BERSERKERS_FRENZY_NAME}: rolled {result} "
                    "(15-20). You choose which creatures block this turn and how they block."
                ),
                choice=AutoContinue(
                    reason="berserkers_frenzy_controller_chooses_blocks",
                    prepend_effects=(),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BERSERKERS_FRENZY_NAME,
                        "source_ref": source_ref,
                        "samples": roll.samples,
                        "ignored_indices": roll.ignored_indices,
                        "result": result,
                        "mode": mode,
                        "candidate_refs": (),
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
        source_ref = effect.get("_source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")
        samples = tuple(effect.get("_samples") or ())
        ignored_indices = tuple(effect.get("_ignored_indices") or ())
        result = effect.get("_result")
        mode = effect.get("_mode")
        candidate_refs = tuple(effect.get("_candidate_refs") or ())

        if mode == "must_block" and candidate_refs:
            raw_selected = response.get("selected_refs")
            if raw_selected is None:
                raw_selected = response.get("object_refs", ())
            if not isinstance(raw_selected, (list, tuple)):
                raise SemanticChoiceError(
                    "Berserker's Frenzy selection must be a sequence of creature refs"
                )
            selected: list[str] = []
            seen: set[str] = set()
            allowed = set(candidate_refs)
            for ref in raw_selected:
                if type(ref) is not str or ref not in allowed:
                    raise SemanticChoiceError(
                        f"Illegal creature selection for Berserker's Frenzy: {ref!r}"
                    )
                if ref not in seen:
                    seen.add(ref)
                    selected.append(ref)
            selected_refs = tuple(selected)
        else:
            selected_refs = ()

        intent = BerserkersFrenzyIntent(
            actor=actor,
            source_ref=source_ref,
            samples=samples,
            ignored_indices=ignored_indices,
            result=result,
            mode=mode,
            selected_refs=selected_refs,
            stack_ref=stack_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Chaos Channeler — Wild Magic Surge attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChaosChannelerAttackChoiceHandler:
    operation: str = CHAOS_CHANNELER_OP
    handler_id: str = CHAOS_CHANNELER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_d20_impulse_exile"
    rule_references: tuple[str, ...] = ("400.7", "508.1", "603.2", "706.2")
    capability_dependencies: tuple[str, ...] = (CHAOS_CHANNELER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_12_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_result",
        "_exile_count",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "result",
        "exile_count",
    )
    mutation_path: tuple[str, ...] = (
        "zones.library",
        "zones.exile",
        "annotations",
        "players.stats",
    )
    replay_fixture: str = "chaos-channeler-attack-d20"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_132",)

    def prepare(
        self, effect: Mapping[str, Any], context: Any
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_12_version") != 1:
            raise SemanticChoiceError("Chaos Channeler effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Chaos Channeler requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Chaos Channeler requires a valid source_ref")
        stack_ref = str(effect.get("_stack_ref") or "")

        roll = chaos_channeler_roll(
            context,
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
        )
        result = roll.single_result
        exile_count = chaos_channeler_exile_count(result)

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_result": result,
                "_exile_count": exile_count,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CHAOS_CHANNELER_NAME}: rolled {result} — "
                    f"exile the top {exile_count} card(s) of your library."
                ),
                choice=AutoContinue(
                    reason="chaos_channeler_d20_roll",
                    prepend_effects=(),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CHAOS_CHANNELER_NAME,
                        "source_ref": source_ref,
                        "result": result,
                        "exile_count": exile_count,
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
        del response, query
        effect = continuation.effect
        intent = ChaosChannelerAttackIntent(
            actor=effect.get("_actor"),
            source_ref=effect.get("_source_ref"),
            result=effect.get("_result"),
            exile_count=effect.get("_exile_count"),
            stack_ref=str(effect.get("_stack_ref") or ""),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_12_CHOICE_HANDLERS: tuple[Any, ...] = (
    BerserkersFrenzyChoiceHandler(),
    ChaosChannelerAttackChoiceHandler(),
)
