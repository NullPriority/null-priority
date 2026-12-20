"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-105``
(``p2-b3-45``).

1. ``DenryKlinEntersWithChoiceHandler`` — Prompts controller via
   ``ScalarChoice`` to choose one of ``"+1/+1"``, ``"first strike"``, or
   ``"vigilance"`` counter for Denry Klin, Editor in Chief to enter with.
2. ``DenryKlinEtbTriggerChoiceHandler`` — Auto-continues to emit
   ``DenryKlinEtbTriggerIntent`` copying the same number of each kind of
   counter from Denry Klin onto the entering nontoken creature.
3. ``ExoticPetsChoiceHandler`` — Creates two 1/1 blue unblockable Fish
   creature tokens, then for each distinct kind of counter among creatures
   controlled by the actor, prompts via ``ObjectChoice`` to choose which of
   those two tokens receives a counter of that kind.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_45_runtime import (
    DENRY_KLIN_COUNTER_CHOICES,
    DENRY_KLIN_ENTERS_WITH_CAPABILITY,
    DENRY_KLIN_ENTERS_WITH_HANDLER_ID,
    DENRY_KLIN_ENTERS_WITH_OP,
    DENRY_KLIN_ETB_TRIGGER_CAPABILITY,
    DENRY_KLIN_ETB_TRIGGER_HANDLER_ID,
    DENRY_KLIN_ETB_TRIGGER_OP,
    DENRY_KLIN_NAME,
    EXOTIC_PETS_CAPABILITY,
    EXOTIC_PETS_HANDLER_ID,
    EXOTIC_PETS_NAME,
    EXOTIC_PETS_OP,
    DenryKlinEntersWithIntent,
    DenryKlinEtbTriggerIntent,
    ExoticPetsIntent,
    collect_counter_kinds_among_creatures,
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


# ---------------------------------------------------------------------------
# 1. Denry Klin, Editor in Chief — enters-with counter choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DenryKlinEntersWithChoiceHandler:
    operation: str = DENRY_KLIN_ENTERS_WITH_OP
    handler_id: str = DENRY_KLIN_ENTERS_WITH_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.enters_with_counter_choice"
    rule_references: tuple[str, ...] = ("122.1", "122.1b", "614.1c")
    capability_dependencies: tuple[str, ...] = (DENRY_KLIN_ENTERS_WITH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_45_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_counters")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "denry-klin-enters-with"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_105",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_45_version") != 1:
            raise SemanticChoiceError("Denry Klin enters-with effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Denry Klin enters-with requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Denry Klin enters-with requires a valid source_ref")

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{DENRY_KLIN_NAME}: Choose a counter kind to enter with "
                    "(+1/+1, first strike, or vigilance)."
                ),
                choice=ScalarChoice(
                    field_name="counter_kind",
                    legal_values=DENRY_KLIN_COUNTER_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DENRY_KLIN_NAME,
                        "source_ref": source_ref,
                        "legal_counters": DENRY_KLIN_COUNTER_CHOICES,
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
        if (
            effect.get("p2_b3_45_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
        ):
            raise SemanticChoiceError("Denry Klin enters-with continuation is invalid")

        chosen = response.get("counter_kind")
        if type(chosen) is not str or chosen not in DENRY_KLIN_COUNTER_CHOICES:
            raise SemanticChoiceError(
                f"Invalid counter choice {chosen!r}; must be one of {DENRY_KLIN_COUNTER_CHOICES}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DenryKlinEntersWithIntent(
                    actor=actor,
                    source_ref=source_ref,
                    counter_kind=chosen,
                    reason=DENRY_KLIN_NAME,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Denry Klin, Editor in Chief — nontoken creature ETB counter copy trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DenryKlinEtbTriggerChoiceHandler:
    operation: str = DENRY_KLIN_ETB_TRIGGER_OP
    handler_id: str = DENRY_KLIN_ETB_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.nontoken_etb_copy_counters"
    rule_references: tuple[str, ...] = ("122.1", "603.2", "603.4")
    capability_dependencies: tuple[str, ...] = (DENRY_KLIN_ETB_TRIGGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_45_version",
        "_actor",
        "_source_ref",
        "_target_creature_ref",
        "_lki_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "target_creature_ref")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "denry-klin-etb-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_105",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_45_version") != 1:
            raise SemanticChoiceError("Denry Klin ETB trigger effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        target_creature_ref = effect.get("_target_creature_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Denry Klin ETB trigger requires a valid actor")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Denry Klin ETB trigger requires a valid source_ref")
        if type(target_creature_ref) is not str or not target_creature_ref:
            raise SemanticChoiceError("Denry Klin ETB trigger requires a valid target_creature_ref")

        raw_lki = effect.get("_lki_counters") or ()
        lki_counters: list[tuple[str, int]] = []
        if isinstance(raw_lki, Mapping):
            for k, v in sorted(raw_lki.items()):
                if int(v) > 0:
                    lki_counters.append((str(k), int(v)))
        elif isinstance(raw_lki, (list, tuple)):
            for item in raw_lki:
                if isinstance(item, (list, tuple)) and len(item) == 2 and int(item[1]) > 0:
                    lki_counters.append((str(item[0]), int(item[1])))

        intent = DenryKlinEtbTriggerIntent(
            actor=actor,
            source_ref=source_ref,
            target_creature_ref=target_creature_ref,
            lki_counters=tuple(lki_counters),
            reason=DENRY_KLIN_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{DENRY_KLIN_NAME}: copy each kind and number of counters "
                    f"onto entering nontoken creature {target_creature_ref}."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Denry Klin ETB trigger does not accept a manual choice response")


# ---------------------------------------------------------------------------
# 3. Exotic Pets — two unblockable Fish tokens + counter placement choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExoticPetsChoiceHandler:
    operation: str = EXOTIC_PETS_OP
    handler_id: str = EXOTIC_PETS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.fish_tokens_and_counters"
    rule_references: tuple[str, ...] = ("111.2", "122.1", "509.1b")
    capability_dependencies: tuple[str, ...] = (EXOTIC_PETS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_45_version",
        "_actor",
        "_token_refs",
        "_remaining_counter_kinds",
        "_assignments",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "token_refs", "counter_kind")
    mutation_path: tuple[str, ...] = ("create_tokens", "counters")
    replay_fixture: str = "exotic-pets"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_105",)

    def _build_request(
        self,
        effect: Mapping[str, Any],
        actor: str,
        token_refs: tuple[str, ...],
        remaining: tuple[str, ...],
        assignments: tuple[tuple[str, str], ...],
    ) -> SemanticChoicePreparation:
        next_kind = remaining[0]
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_token_refs": token_refs,
                "_remaining_counter_kinds": remaining,
                "_assignments": assignments,
            }
        )
        if token_refs:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{EXOTIC_PETS_NAME}: Choose which Fish token receives "
                        f"a {next_kind} counter."
                    ),
                    choice=ObjectChoice(
                        "token",
                        token_refs,
                        ("battlefield",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": EXOTIC_PETS_NAME,
                            "token_refs": token_refs,
                            "counter_kind": next_kind,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXOTIC_PETS_NAME}: Choose which Fish token (fish_1 or fish_2) "
                    f"receives a {next_kind} counter."
                ),
                choice=ScalarChoice(
                    field_name="token_slot",
                    legal_values=("fish_1", "fish_2"),
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": EXOTIC_PETS_NAME,
                        "token_refs": ("fish_1", "fish_2"),
                        "counter_kind": next_kind,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_45_version") != 1:
            raise SemanticChoiceError("Exotic Pets effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Exotic Pets requires a valid actor")

        raw_token_refs = effect.get("_token_refs")
        if isinstance(raw_token_refs, (list, tuple)) and len(raw_token_refs) > 0:
            token_refs = tuple(str(r) for r in raw_token_refs)
        else:
            token_refs = ()

        raw_remaining = effect.get("_remaining_counter_kinds")
        if isinstance(raw_remaining, (list, tuple)):
            remaining = tuple(str(k) for k in raw_remaining)
        else:
            remaining = collect_counter_kinds_among_creatures(context.query, actor)

        raw_assignments = effect.get("_assignments")
        assignments: tuple[tuple[str, str], ...] = (
            tuple((str(k), str(r)) for k, r in raw_assignments)
            if isinstance(raw_assignments, (list, tuple))
            else ()
        )

        # If there are no counter kinds among creatures you control,
        # auto-continue directly (creating the two tokens with no counters).
        if not remaining:
            intent = ExoticPetsIntent(
                actor=actor,
                token_refs=token_refs,
                counter_assignments=assignments,
                reason=EXOTIC_PETS_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{EXOTIC_PETS_NAME}: create two 1/1 blue unblockable Fish tokens.",
                ),
            )

        return self._build_request(effect, actor, token_refs, remaining, assignments)

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        token_refs = effect.get("_token_refs")
        remaining = effect.get("_remaining_counter_kinds")
        raw_assignments = effect.get("_assignments") or ()
        if (
            effect.get("p2_b3_45_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(remaining, (list, tuple))
            or not remaining
        ):
            raise SemanticChoiceError("Exotic Pets continuation is invalid")

        if isinstance(token_refs, (list, tuple)) and len(token_refs) > 0:
            raw_selected = response.get("token", ())
            if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
                raise SemanticChoiceError("Choose exactly one Fish token to receive the counter")
            selected = raw_selected[0]
            if type(selected) is not str or selected not in token_refs:
                raise SemanticChoiceError(f"Object {selected!r} is not one of the created Fish tokens")
            out_token_refs = tuple(str(r) for r in token_refs)
        else:
            selected = response.get("token_slot")
            if type(selected) is not str or selected not in ("fish_1", "fish_2"):
                raise SemanticChoiceError(
                    f"Invalid Fish token slot {selected!r}; must be 'fish_1' or 'fish_2'"
                )
            out_token_refs = ()

        current_kind = str(remaining[0])
        rest = tuple(str(k) for k in remaining[1:])
        updated_assignments = tuple((str(k), str(r)) for k, r in raw_assignments) + (
            (current_kind, selected),
        )

        if rest:
            follow_up = {
                "op": EXOTIC_PETS_OP,
                "p2_b3_45_version": 1,
                "_actor": actor,
                "_token_refs": out_token_refs,
                "_remaining_counter_kinds": rest,
                "_assignments": updated_assignments,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(follow_up),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ExoticPetsIntent(
                    actor=actor,
                    token_refs=out_token_refs,
                    counter_assignments=updated_assignments,
                    reason=EXOTIC_PETS_NAME,
                ),
            ),
            prepend_effects=(),
        )


P2_B3_45_CHOICE_HANDLERS = (
    DenryKlinEntersWithChoiceHandler(),
    DenryKlinEtbTriggerChoiceHandler(),
    ExoticPetsChoiceHandler(),
)
