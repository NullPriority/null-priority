"""Consolidated P2 Stage B choices module: tokens_counters_09_choices.

Bundles: p2_b1_15_choices, p2_b3_45_choices, p2_b4_19_choices, p2_b6_35_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ZoneMoveIntent
from ..semantic_runtime.tokens_counters_08_runtime import (
    SYNTH_ATTACK_DEPS,
    SYNTH_ATTACK_HANDLER_ID,
    SYNTH_ATTACK_OP,
    SynthAttackExileChoiceIntent,
)
from .model import (
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_denry_exotic_runtime import (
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
from ..semantic_runtime.tokens_counters_13_runtime import (
    GEOMETRIC_NEXUS_CHARGE_CAPABILITY,
    GEOMETRIC_NEXUS_CHARGE_HANDLER_ID,
    GEOMETRIC_NEXUS_CHARGE_OP,
    GEOMETRIC_NEXUS_FRACTAL_CAPABILITY,
    GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID,
    GEOMETRIC_NEXUS_FRACTAL_OP,
    WILD_ENDEAVOR_CAPABILITY,
    WILD_ENDEAVOR_HANDLER_ID,
    WILD_ENDEAVOR_NAME,
    WILD_ENDEAVOR_OP,
    GeometricNexusChargeTriggerIntent,
    GeometricNexusFractalIntent,
    WildEndeavorIntent,
    legal_basic_land_library_refs,
    roll_wild_endeavor_two_d4,
)
from ..semantic_runtime.tokens_counters_unseal_elrond_runtime import (
    ELROND_NAME,
    ELROND_SCRY_CAPABILITY,
    ELROND_SCRY_HANDLER_ID,
    ELROND_SCRY_OP,
    ELROND_TARGET_CAPABILITY,
    ELROND_TARGET_HANDLER_ID,
    ELROND_TARGET_OP,
    UNSEAL_MAX_RETURN,
    UNSEAL_MILL_COUNT,
    UNSEAL_THE_NECROPOLIS_CAPABILITY,
    UNSEAL_THE_NECROPOLIS_HANDLER_ID,
    UNSEAL_THE_NECROPOLIS_NAME,
    UNSEAL_THE_NECROPOLIS_OP,
    UNSEAL_THE_NECROPOLIS_RETURN_HANDLER_ID,
    UNSEAL_THE_NECROPOLIS_RETURN_OP,
    ElrondScryCountersIntent,
    ElrondTargetDrawIntent,
    UnsealTheNecropolisMillIntent,
    UnsealTheNecropolisReturnIntent,
    _card_by_ref,
    _current_turn_sequence,
    _extract_scry_count,
    _is_creature_card,
    _is_phased_out,
    _nonneg_int,
    _plus_one_counter_count,
    legal_battlefield_creatures,
    legal_graveyard_creature_cards,
)


# === p2_b1_15_choices ===
@dataclass(frozen=True, slots=True)
class SynthAttackExileChoiceHandler:
    operation: str = SYNTH_ATTACK_OP
    handler_id: str = SYNTH_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.14", "508.1", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = SYNTH_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_15_version",
        "energy",
        "_exiled_card_ref",
        "_exiled_logical_object_id",
        "_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "exiled_card_ref",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneMoveIntent(library->exile)",
        "SynthAttackExileChoiceIntent(get_energy|play_card)",
    )
    replay_fixture: str = "synth-eradicator"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_10",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = context.actor
        if type(actor) is not str or actor not in context.query.active_seats:
            raise SemanticChoiceError("Synth Eradicator trigger requires an active controller")
        energy = effect.get("energy", 2)
        if type(energy) is not int or energy < 1:
            raise SemanticChoiceError("Synth Eradicator energy amount must be positive")

        lib_refs = context.query.library_refs(actor, top_first=True)
        pre_intents: list[ZoneMoveIntent] = []
        exiled_ref: str | None = None
        exiled_logical: str | None = None
        if lib_refs:
            top_ref = lib_refs[0]
            top = context.query.object(top_ref, zones=("library",))
            if top is not None:
                exiled_ref = top.ref
                exiled_logical = top.logical_object_id
                pre_intents.append(
                    ZoneMoveIntent(
                        actor=actor,
                        object_ref=top.ref,
                        expected_zones=("library",),
                        destination="exile",
                        reason="Synth Eradicator",
                        optional_if_missing=True,
                    )
                )

        continuation_effect = FrozenMap(
            {
                **dict(effect),
                "p2_b1_15_version": 1,
                "energy": energy,
                "_exiled_card_ref": exiled_ref,
                "_exiled_logical_object_id": exiled_logical,
                "_player": actor,
            }
        )
        prompt = (
            f"Get {{E}}{{E}} ({energy} energy counters)? "
            "If you don't, you may play the exiled card this turn following normal costs and timing rules."
            if exiled_ref is not None
            else f"Your library was empty. Get {{E}}{{E}} ({energy} energy counters)?"
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ScalarChoice(
                    "get_energy",
                    legal_values=(True, False),
                ),
                public_context=FrozenMap(
                    {
                        "energy": energy,
                        "exiled_card_ref": exiled_ref,
                    }
                ),
            ),
            continuation_effect=continuation_effect,
            preparation_intents=tuple(pre_intents),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_player")
        energy = effect.get("energy", 2)
        if type(actor) is not str or actor not in query.active_seats or type(energy) is not int or energy < 1:
            raise SemanticChoiceError("Synth Eradicator continuation is invalid")

        raw_choice = response.get("get_energy")
        if type(raw_choice) is not bool:
            raise SemanticChoiceError("Synth Eradicator choice must provide boolean 'get_energy'")

        exiled_ref = effect.get("_exiled_card_ref")
        exiled_logical = effect.get("_exiled_logical_object_id")
        if exiled_ref is not None and type(exiled_ref) is not str:
            raise SemanticChoiceError("Malformed exiled_card_ref in Synth Eradicator continuation")
        if exiled_logical is not None and type(exiled_logical) is not str:
            raise SemanticChoiceError("Malformed exiled_logical_object_id in Synth Eradicator continuation")

        intent = SynthAttackExileChoiceIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            choice="get_energy" if raw_choice else "play_card",
            exiled_card_ref=exiled_ref,
            exiled_logical_object_id=exiled_logical,
            energy_amount=energy,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Synth Eradicator"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b3_45_choices ===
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


# === p2_b4_19_choices ===
def _extract_selected_refs(response: Any, field_name: str = "selected_land_refs") -> tuple[str, ...]:
    if isinstance(response, Mapping):
        for key in (field_name, "land_refs", "selected_refs", "refs"):
            if key in response:
                raw = response[key]
                break
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,) if response else ()
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported land choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def _resolve_die_results(effect: Mapping[str, Any], context: Any, actor: str, source_ref: str) -> tuple[int, int]:
    raw = effect.get("_die_results")
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        r0, r1 = int(raw[0]), int(raw[1])
        if 1 <= r0 <= 4 and 1 <= r1 <= 4:
            return (r0, r1)
    return roll_wild_endeavor_two_d4(context, seat=actor, source_ref=source_ref)


# ---------------------------------------------------------------------------
# 1. Wild Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WildEndeavorChoiceHandler:
    operation: str = WILD_ENDEAVOR_OP
    handler_id: str = WILD_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d4_beasts_and_basic_lands"
    rule_references: tuple[str, ...] = ("111.1", "701.19", "701.20", "706.2")
    capability_dependencies: tuple[str, ...] = (WILD_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_die_results",
        "_chosen_index",
    )
    private_data: tuple[str, ...] = ("zones.library",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "die_results",
        "stage",
        "beast_count",
        "land_limit",
        "candidate_land_refs",
    )
    mutation_path: tuple[str, ...] = (
        "annotations",
        "zones.battlefield",
        "zones.library",
    )
    replay_fixture: str = "wild-endeavor-two-d4"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Wild Endeavor")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Wild Endeavor requires an actor")

        r0, r1 = _resolve_die_results(effect, context, actor, source_ref)
        chosen_index = effect.get("_chosen_index")

        if chosen_index is None:
            # Stage 1: choose which d4 result creates Beast tokens.
            # If both dice rolled the same value, auto-continue to land selection.
            if r0 == r1:
                continuation = dict(effect)
                continuation["_die_results"] = (r0, r1)
                continuation["_chosen_index"] = 0
                return self._prepare_land_stage(continuation, context, actor, source_ref, (r0, r1), 0)

            continuation = dict(effect)
            continuation["_die_results"] = (r0, r1)
            options = (
                f"0:{r0} Beast(s), search up to {r1} basic land(s)",
                f"1:{r1} Beast(s), search up to {r0} basic land(s)",
            )
            request = SemanticChoiceRequest(
                prompt="Choose one d4 result for Beast tokens (the other is for basic lands).",
                choice=ScalarChoice(
                    field_name="chosen_index",
                    legal_values=(0, 1),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": WILD_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "die_results": (r0, r1),
                        "stage": "choose_die_result",
                        "options": options,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        idx = int(chosen_index)
        if idx not in (0, 1):
            raise SemanticChoiceError(f"Invalid Wild Endeavor chosen_index: {idx}")
        continuation = dict(effect)
        continuation["_die_results"] = (r0, r1)
        continuation["_chosen_index"] = idx
        return self._prepare_land_stage(continuation, context, actor, source_ref, (r0, r1), idx)

    def _prepare_land_stage(
        self,
        continuation: dict[str, Any],
        context: Any,
        actor: str,
        source_ref: str,
        die_results: tuple[int, int],
        chosen_index: int,
    ) -> SemanticChoicePreparation:
        land_limit = die_results[1 - chosen_index]
        candidates = legal_basic_land_library_refs(context, actor)
        if not candidates or land_limit <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(continuation),
                auto_continue=AutoContinue(reason="no_basic_lands_to_find"),
            )
        maximum = min(land_limit, len(candidates))
        request = SemanticChoiceRequest(
            prompt=f"Search your library for up to {land_limit} basic land card(s) to put onto the battlefield tapped.",
            choice=ObjectChoice(
                field_name="selected_land_refs",
                legal_refs=candidates,
                zones=("library",),
                minimum=0,
                maximum=maximum,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WILD_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "die_results": die_results,
                    "stage": "choose_basic_lands",
                    "beast_count": die_results[chosen_index],
                    "land_limit": land_limit,
                    "candidate_land_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Wild Endeavor")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        r0, r1 = _resolve_die_results(effect, context, actor, source_ref)
        chosen_index = effect.get("_chosen_index")

        if chosen_index is None:
            # Completing stage 1: parse chosen_index.
            idx = _parse_chosen_index(response)
            next_effect = dict(effect)
            next_effect["_die_results"] = (r0, r1)
            next_effect["_chosen_index"] = idx
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        idx = int(chosen_index)
        if idx not in (0, 1):
            raise SemanticChoiceError(f"Invalid Wild Endeavor chosen_index: {idx}")
        land_limit = (r0, r1)[1 - idx]
        candidates = set(legal_basic_land_library_refs(context, actor))
        selected = _extract_selected_refs(response, "selected_land_refs")
        if len(selected) > land_limit:
            raise SemanticChoiceError(
                f"Wild Endeavor allows at most {land_limit} basic land(s); got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Wild Endeavor land selections must be unique")
        for ref in selected:
            if ref not in candidates:
                raise SemanticChoiceError(
                    f"Wild Endeavor selected ref is not a legal basic land in library: {ref}"
                )
        return SemanticChoiceCompletion(
            intents=(
                WildEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    die_results=(r0, r1),
                    chosen_index=idx,
                    selected_land_refs=selected,
                ),
            ),
        )


def _parse_chosen_index(response: Any) -> int:
    raw: Any = response
    if isinstance(response, Mapping):
        for key in ("chosen_index", "option", "choice", "index", "selected"):
            if key in response:
                raw = response[key]
                break
    if isinstance(raw, bool):
        raise SemanticChoiceError("chosen_index must be 0 or 1")
    if isinstance(raw, int):
        if raw in (0, 1):
            return raw
        raise SemanticChoiceError(f"chosen_index must be 0 or 1; got {raw}")
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("0"):
            return 0
        if text.startswith("1"):
            return 1
    raise SemanticChoiceError(f"Invalid chosen_index response: {response!r}")


# ---------------------------------------------------------------------------
# 2. Geometric Nexus — charge counters trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GeometricNexusChargeTriggerChoiceHandler:
    operation: str = GEOMETRIC_NEXUS_CHARGE_OP
    handler_id: str = GEOMETRIC_NEXUS_CHARGE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cast_instant_sorcery_charge_counters"
    rule_references: tuple[str, ...] = ("122.1", "202.3", "603.2")
    capability_dependencies: tuple[str, ...] = (GEOMETRIC_NEXUS_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_spell_ref",
        "_mana_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_ref", "spell_ref", "mana_value")
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "geometric-nexus-charge-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="geometric_nexus_charge_counters"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("_spell_ref") or "")
        mana_value = max(0, int(effect.get("_mana_value") or 0))
        return SemanticChoiceCompletion(
            intents=(
                GeometricNexusChargeTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mana_value=mana_value,
                    spell_ref=spell_ref,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Geometric Nexus — Fractal token activation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GeometricNexusFractalChoiceHandler:
    operation: str = GEOMETRIC_NEXUS_FRACTAL_OP
    handler_id: str = GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.remove_all_charge_create_fractal"
    rule_references: tuple[str, ...] = ("111.1", "122.1", "602.2", "608.2")
    capability_dependencies: tuple[str, ...] = (GEOMETRIC_NEXUS_FRACTAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_removed_charge_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "source_ref",
        "removed_charge_counters",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "cards.counters")
    replay_fixture: str = "geometric-nexus-fractal-activation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="geometric_nexus_fractal_token"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        removed = max(0, int(effect.get("_removed_charge_counters") or 0))
        return SemanticChoiceCompletion(
            intents=(
                GeometricNexusFractalIntent(
                    actor=actor,
                    source_ref=source_ref,
                    removed_charge_counters=removed,
                ),
            ),
        )


P2_B4_19_CHOICE_HANDLERS = (
    WildEndeavorChoiceHandler(),
    GeometricNexusChargeTriggerChoiceHandler(),
    GeometricNexusFractalChoiceHandler(),
)


# === p2_b6_35_choices ===
def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "decline", "none"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "return_refs",
            "target_refs",
            "selected_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_yes_no(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in ("yes", "true", "draw", "accept"):
            return True
        if norm in ("no", "false", "decline", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "draw", "accept", "value", "choice"):
            if key in response:
                return _extract_yes_no(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported yes/no response: {type(response).__name__}"
    )


@dataclass(frozen=True)
class UnsealTheNecropolisChoiceHandler:
    handler_id: str = UNSEAL_THE_NECROPOLIS_HANDLER_ID
    operation: str = UNSEAL_THE_NECROPOLIS_OP
    capability: str = UNSEAL_THE_NECROPOLIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (UNSEAL_THE_NECROPOLIS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        mill_count = _nonneg_int(effect.get("mill_count"), UNSEAL_MILL_COUNT)
        request = SemanticChoiceRequest(
            prompt=f"{UNSEAL_THE_NECROPOLIS_NAME}: Each player mills {mill_count} cards.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSEAL_THE_NECROPOLIS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mill_count": mill_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        mill_count = _nonneg_int(effect.get("mill_count"), UNSEAL_MILL_COUNT)
        intent = UnsealTheNecropolisMillIntent(
            source_ref=source_ref,
            controller=controller,
            mill_count=mill_count,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        followup = FrozenMap(
            {
                "op": UNSEAL_THE_NECROPOLIS_RETURN_OP,
                "p2_b6_35_version": 1,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(followup,),
        )


@dataclass(frozen=True)
class UnsealTheNecropolisReturnChoiceHandler:
    handler_id: str = UNSEAL_THE_NECROPOLIS_RETURN_HANDLER_ID
    operation: str = UNSEAL_THE_NECROPOLIS_RETURN_OP
    capability: str = UNSEAL_THE_NECROPOLIS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (UNSEAL_THE_NECROPOLIS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        legal_refs = legal_graveyard_creature_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_cards_in_graveyard"),
                continuation_effect=FrozenMap({}),
            )
        max_return = min(UNSEAL_MAX_RETURN, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Return up to {max_return} creature "
                "card(s) from your graveyard to your hand."
            ),
            choice=ObjectChoice(
                field_name="return_refs",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=0,
                maximum=max_return,
                optional=True,
                distinct=True,
                owner_relation="you",
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSEAL_THE_NECROPOLIS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "max_return": max_return,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        legal_refs = set(legal_graveyard_creature_cards(host_or_query, controller))
        selected = _extract_multi_refs(response, "return_refs")
        if len(selected) > UNSEAL_MAX_RETURN:
            raise SemanticChoiceError(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Select at most {UNSEAL_MAX_RETURN} creature cards."
            )
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(
                f"{UNSEAL_THE_NECROPOLIS_NAME}: Selected creature refs must be distinct."
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{UNSEAL_THE_NECROPOLIS_NAME}: Illegal graveyard creature ref: {ref}"
                )
        intent = UnsealTheNecropolisReturnIntent(
            source_ref=source_ref,
            controller=controller,
            return_refs=selected,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class ElrondScryCountersChoiceHandler:
    handler_id: str = ELROND_SCRY_HANDLER_ID
    operation: str = ELROND_SCRY_OP
    capability: str = ELROND_SCRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 603.2", "CR 608.2b", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (ELROND_SCRY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        scry_count = _extract_scry_count(effect, item)
        if scry_count <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_looked_at_while_scrying"),
                continuation_effect=FrozenMap({}),
            )
        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )
        max_targets = min(scry_count, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{ELROND_NAME}: Put a +1/+1 counter on each of up to {max_targets} "
                "target creature(s)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=max_targets,
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": scry_count,
                    "max_targets": max_targets,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "scry_count": scry_count}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        scry_count = _extract_scry_count(effect, item)
        legal_refs = set(legal_battlefield_creatures(host_or_query))
        selected = _extract_multi_refs(response, "target_refs")
        if len(selected) > scry_count:
            raise SemanticChoiceError(
                f"{ELROND_NAME}: Select at most {scry_count} target creatures."
            )
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(
                f"{ELROND_NAME}: Selected creature refs must be distinct."
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{ELROND_NAME}: Illegal creature target ref: {ref}"
                )
        intent = ElrondScryCountersIntent(
            source_ref=source_ref,
            controller=controller,
            scry_count=scry_count,
            target_refs=selected,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


@dataclass(frozen=True)
class ElrondTargetDrawChoiceHandler:
    handler_id: str = ELROND_TARGET_HANDLER_ID
    operation: str = ELROND_TARGET_OP
    capability: str = ELROND_TARGET_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 122.1a", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (ELROND_TARGET_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        targeting_controller = str(effect.get("targeting_controller") or "")

        if targeting_controller and targeting_controller == controller:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="targeting_controller_not_opponent"),
                continuation_effect=FrozenMap({}),
            )
        if target_ref:
            card = _card_by_ref(host_or_query, target_ref)
            if (
                card is None
                or getattr(card, "zone", None) != "battlefield"
                or _is_phased_out(card)
                or getattr(card, "controller", None) != controller
                or not _is_creature_card(host_or_query, card)
                or _plus_one_counter_count(card) <= 0
            ):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="target_not_controlled_creature_with_plus_one_counter"
                    ),
                    continuation_effect=FrozenMap({}),
                )

        request = SemanticChoiceRequest(
            prompt=f"{ELROND_NAME}: You may draw a card.",
            choice=ScalarChoice(
                field_name="draw",
                legal_values=("yes", "no"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ELROND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "targeting_controller": targeting_controller,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        targeting_controller = str(effect.get("targeting_controller") or "")
        draw = _extract_yes_no(response, "draw")
        intent = ElrondTargetDrawIntent(
            source_ref=source_ref,
            controller=controller,
            target_ref=target_ref,
            targeting_controller=targeting_controller,
            draw=draw,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B6_35_CHOICE_HANDLERS: tuple[Any, ...] = (
    UnsealTheNecropolisChoiceHandler(),
    UnsealTheNecropolisReturnChoiceHandler(),
    ElrondScryCountersChoiceHandler(),
    ElrondTargetDrawChoiceHandler(),
)


__all__ = [
    "SynthAttackExileChoiceHandler",
    "GeometricNexusChargeTriggerChoiceHandler",
    "GeometricNexusFractalChoiceHandler",
    "P2_B4_19_CHOICE_HANDLERS",
    "WildEndeavorChoiceHandler",
]
