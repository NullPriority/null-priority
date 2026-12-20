"""Consolidated P2 Stage B choices module: combat_triggers_11_choices.

Bundles: p2_b2_41_choices, p2_b3_11_choices, p2_b3_38_choices, p2_b5_50_choices, p2_b6_25_choices, p2_b6_30_choices, p2_b6_48_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_otherworldly_lunar_runtime import (
    LUNAR_LANDCYCLING_DEPS,
    LUNAR_LANDCYCLING_HANDLER_ID,
    LUNAR_LANDCYCLING_OP,
    LUNAR_NAME,
    LunarHatchlingBasicLandcyclingIntent,
    is_basic_land_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_17_runtime import (
    SPARKSHAPER_ANIMATE_DEPS,
    SPARKSHAPER_ANIMATE_HANDLER_ID,
    SPARKSHAPER_ANIMATE_OP,
    SparkshaperVisionaryAnimateIntent,
)
from ..semantic_runtime.combat_triggers_15_runtime import (
    ASHLING_THE_PILGRIM_CAPABILITY,
    ASHLING_THE_PILGRIM_HANDLER_ID,
    ASHLING_THE_PILGRIM_NAME,
    ASHLING_THE_PILGRIM_OP,
    AshlingThePilgrimIntent,
    TRIARCH_STALKER_NAME,
    TRIARCH_STALKER_RELAY_CAPABILITY,
    TRIARCH_STALKER_RELAY_HANDLER_ID,
    TRIARCH_STALKER_RELAY_OP,
    TriarchStalkerRelayIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_05_runtime import (
    MOKU_CAPABILITY,
    MOKU_HANDLER_ID,
    MOKU_NAME,
    MOKU_OP,
    MOKU_OPTION_DECLINE,
    MOKU_OPTION_PAY,
    RECKLESS_BLAZE_CAPABILITY,
    RECKLESS_BLAZE_HANDLER_ID,
    RECKLESS_BLAZE_NAME,
    RECKLESS_BLAZE_OP,
    MokuMeanderingDrummerIntent,
    RecklessBlazeIntent,
    can_pay_moku_generic_1,
)
from ..semantic_runtime.combat_triggers_12_runtime import (
    BOROS_STRIKE_CAPTAIN_CAPABILITY,
    BOROS_STRIKE_CAPTAIN_HANDLER_ID,
    BOROS_STRIKE_CAPTAIN_OP,
    TRIBUNE_OF_ROT_CAPABILITY,
    TRIBUNE_OF_ROT_HANDLER_ID,
    TRIBUNE_OF_ROT_MILL_COUNT,
    TRIBUNE_OF_ROT_OP,
    BorosStrikeCaptainIntent,
    TribuneOfRotIntent,
    current_turn_attacker_count,
    is_battalion_met,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_storm_foray_runtime import (
    FORAY_CREATE_ARMY_OPTION,
    FORAY_OF_ORCS_CAPABILITY,
    FORAY_OF_ORCS_DAMAGE_HANDLER_ID,
    FORAY_OF_ORCS_DAMAGE_OP,
    FORAY_OF_ORCS_HANDLER_ID,
    FORAY_OF_ORCS_NAME,
    FORAY_OF_ORCS_OP,
    STORM_SEEDCORE_CAPABILITY,
    STORM_SEEDCORE_HANDLER_ID,
    STORM_SEEDCORE_MAX_TARGETS,
    STORM_SEEDCORE_NAME,
    STORM_SEEDCORE_OP,
    STORM_SEEDCORE_TOTAL_COUNTERS,
    ForayOfOrcsAmassIntent,
    ForayOfOrcsDamageIntent,
    StormTheSeedcoreIntent,
    _current_turn_sequence,
    latest_foray_amass_record,
    legal_controlled_armies,
    legal_controlled_creatures,
    legal_opponent_creatures,
    predict_amassed_army_power,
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
from ..semantic_runtime.combat_triggers_goblin_interpret_runtime import (
    GOBLIN_CAPABILITY,
    GOBLIN_COIN_OUTCOMES,
    GOBLIN_HANDLER_ID,
    GOBLIN_NAME,
    GOBLIN_OP,
    INTERPRET_CAPABILITY,
    INTERPRET_HANDLER_ID,
    INTERPRET_NAME,
    INTERPRET_OP,
    INTERPRET_SCRY_COUNT,
    GoblinPsychopathCoinFlipIntent,
    InterpretTheSignsRevealDrawIntent,
    InterpretTheSignsScryIntent,
    _library_top_refs,
)


# === p2_b2_41_choices ===
def _basic_land_rows(query: Any, controller: str) -> list[Any]:
    rows = query.objects(zones=("library",), owner=controller)
    found: list[Any] = []
    for row in rows:
        tl = str(getattr(row, "type_line", "") or "")
        if not tl:
            types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
            supers = {str(s).casefold() for s in (getattr(row, "supertypes", ()) or ())}
            if "basic" in supers and "land" in types:
                found.append(row)
            continue
        if is_basic_land_card(tl):
            found.append(row)
    return sorted(found, key=lambda r: r.ref)


@dataclass(frozen=True, slots=True)
class LunarHatchlingBasicLandcyclingChoiceHandler:
    requires_round_responder: bool = False
    operation: str = LUNAR_LANDCYCLING_OP
    handler_id: str = LUNAR_LANDCYCLING_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.23a", "701.24a", "702.29e")
    capability_dependencies: tuple[str, ...] = LUNAR_LANDCYCLING_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_41_version",
        "controller",
        "stack_ref",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ("_candidate_pairs",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("LunarHatchlingBasicLandcyclingIntent",)
    replay_fixture: str = "lunar-hatchling-basic-landcycling"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_54",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the controller may search for a basic land")

        rows = _basic_land_rows(context.query, controller)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller, "stack_ref": stack_ref}),
                auto_continue=AutoContinue(reason="No basic land cards found in library; shuffling."),
                preparation_intents=(
                    LunarHatchlingBasicLandcyclingIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_card_ref=None,
                        reason=LUNAR_NAME,
                    ),
                ),
            )

        pairs = tuple((r.ref, str(r.logical_object_id)) for r in rows)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                actor=controller,
                kind="choose_objects",
                prompt="Search your library for a basic land card to reveal and put into your hand.",
                legal_refs=tuple(r.ref for r in rows),
                min_count=0,
                max_count=1,
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "stack_ref": stack_ref,
                "_candidate_pairs": pairs,
            }),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        choice: ObjectChoice,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or context.stack_controller)
        stack_ref = str(effect.get("stack_ref") or context.stack_ref)
        pairs = {str(ref): str(lid) for ref, lid in (effect.get("_candidate_pairs") or ())}
        selected = tuple(str(r) for r in (choice.selected_refs or ()))
        if len(selected) > 1:
            raise SemanticChoiceError("Basic landcycling selects at most one basic land card")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    LunarHatchlingBasicLandcyclingIntent(
                        actor=controller,
                        stack_ref=stack_ref,
                        selected_card_ref=None,
                        reason=LUNAR_NAME,
                    ),
                )
            )
        chosen = selected[0]
        if chosen not in pairs:
            raise SemanticChoiceError("Chosen card is not a legal basic land candidate")
        return SemanticChoiceCompletion(
            intents=(
                LunarHatchlingBasicLandcyclingIntent(
                    actor=controller,
                    stack_ref=stack_ref,
                    selected_card_ref=chosen,
                    expected_logical_object_id=pairs[chosen],
                    reason=LUNAR_NAME,
                ),
            )
        )


P2_B2_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    LunarHatchlingBasicLandcyclingChoiceHandler(),
)


# === p2_b3_11_choices ===
def _eligible_planeswalkers(query: Any, controller: str) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != controller:
            continue
        types = {str(t).casefold() for t in row.types}
        if "planeswalker" in types:
            refs.append(row.ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class SparkshaperVisionaryAnimateChoiceHandler:
    operation: str = SPARKSHAPER_ANIMATE_OP
    handler_id: str = SPARKSHAPER_ANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "507.1",
        "603.2",
        "606.2",
        "611.2c",
        "613.1d",
        "613.1e",
        "613.1f",
        "613.4b",
        "701.18",
        "702.9",
        "702.11",
    )
    capability_dependencies: tuple[str, ...] = SPARKSHAPER_ANIMATE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_11_version",
        "power",
        "toughness",
        "colors",
        "card_types",
        "subtypes",
        "keywords",
        "scry_count",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("create_resolution_continuous_effect_components",)
    replay_fixture: str = "sparkshaper-visionary"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_71",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = context.actor
        if actor not in context.query.active_seats:
            raise SemanticChoiceError("Sparkshaper Visionary requires an active controller")
        candidates = _eligible_planeswalkers(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": ()}),
                auto_continue=AutoContinue(
                    reason="No planeswalkers you control to animate with Sparkshaper Visionary.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose any number of target planeswalkers you control to become "
                    "3/3 blue Bird creatures with flying, hexproof, and combat-damage scry 1 until end of turn."
                ),
                kind="choose_objects",
                actor=actor,
                choice=ObjectChoice(
                    legal_refs=candidates,
                    min_count=0,
                    max_count=len(candidates),
                    ordered=False,
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        selection: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if context.source is None or not context.source.stack_ref:
            raise SemanticChoiceError("Sparkshaper Visionary requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        candidates = set(effect.get("_candidates") or ())
        if selection is None:
            chosen: tuple[str, ...] = ()
        elif isinstance(selection, Mapping):
            raw = selection.get("refs", selection.get("targets", selection.get("selected", ())))
            chosen = tuple(str(r) for r in raw) if isinstance(raw, (list, tuple)) else ()
        elif isinstance(selection, (list, tuple)):
            chosen = tuple(str(r) for r in selection)
        else:
            raise SemanticChoiceError(f"Unsupported Sparkshaper Visionary selection {selection!r}")

        if len(chosen) != len(set(chosen)):
            raise SemanticChoiceError("Sparkshaper Visionary target selection must not contain duplicates")
        invalid = [ref for ref in chosen if ref not in candidates]
        if invalid:
            raise SemanticChoiceError(f"Illegal Sparkshaper Visionary target(s): {invalid!r}")

        power = effect.get("power", 3)
        toughness = effect.get("toughness", 3)
        colors = tuple(str(c) for c in (effect.get("colors") or ("U",)))
        card_types = tuple(str(t) for t in (effect.get("card_types") or ("Creature",)))
        subtypes = tuple(str(t) for t in (effect.get("subtypes") or ("Bird",)))
        keywords = tuple(str(k) for k in (effect.get("keywords") or ("Flying", "Hexproof")))
        scry_count = effect.get("scry_count", 1)
        raw_src_oid = effect.get("_source_object_id")
        raw_src_lid = effect.get("_source_logical_object_id")
        intent = SparkshaperVisionaryAnimateIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=raw_src_oid if isinstance(raw_src_oid, str) and raw_src_oid else None,
            source_logical_object_id=raw_src_lid if isinstance(raw_src_lid, str) and raw_src_lid else None,
            target_refs=chosen,
            power=power,
            toughness=toughness,
            colors=colors,
            card_types=card_types,
            subtypes=subtypes,
            keywords=keywords,
            scry_count=scry_count,
            reason=context.default_reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_11_CHOICE_HANDLERS: tuple[Any, ...] = (
    SparkshaperVisionaryAnimateChoiceHandler(),
)


# === p2_b3_38_choices ===
@dataclass(frozen=True, slots=True)
class TriarchStalkerRelayChoiceHandler:
    operation: str = TRIARCH_STALKER_RELAY_OP
    handler_id: str = TRIARCH_STALKER_RELAY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.choose_opponent_mark"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "702.111")
    capability_dependencies: tuple[str, ...] = (TRIARCH_STALKER_RELAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_38_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_opponent_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "opponent_candidates")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "triarch-stalker-relay"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_98",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_38_version") != 1:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay requires a valid actor")

        raw_candidates = effect.get("_opponent_candidates")
        if raw_candidates is None:
            candidates: tuple[str, ...] = ()
        else:
            candidates = tuple(str(p) for p in raw_candidates if isinstance(p, str) and p and p != actor)

        source_object_id = effect.get("_source_object_id")
        source_logical_id = effect.get("_source_logical_object_id")

        if len(candidates) <= 1:
            chosen = candidates[0] if candidates else None
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    TriarchStalkerRelayIntent(
                        actor=actor,
                        source_object_id=source_object_id,
                        source_logical_object_id=source_logical_id,
                        chosen_opponent=chosen,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=(
                        f"{TRIARCH_STALKER_NAME} — Targeting Relay: "
                        + (f"only opponent is {chosen}." if chosen else "no active opponent.")
                    ),
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_object_id": source_object_id,
                "_source_logical_object_id": source_logical_id,
                "_opponent_candidates": candidates,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{TRIARCH_STALKER_NAME} — Targeting Relay: choose an opponent.",
                choice=ScalarChoice(
                    field_name="opponent",
                    legal_values=candidates,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": TRIARCH_STALKER_NAME,
                        "opponent_candidates": candidates,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        effect = getattr(continuation, "effect", continuation)
        actor = effect.get("_actor")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Triarch Stalker Targeting Relay continuation requires a valid actor")
        candidates = tuple(effect.get("_opponent_candidates") or ())
        if isinstance(response, Mapping):
            chosen = response.get("opponent")
        else:
            chosen = response
        if not isinstance(chosen, str) or chosen not in candidates:
            raise SemanticChoiceError(f"Invalid opponent choice {chosen!r} for Triarch Stalker Targeting Relay")
        return SemanticChoiceCompletion(
            intents=(
                TriarchStalkerRelayIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    chosen_opponent=chosen,
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class AshlingThePilgrimChoiceHandler:
    operation: str = ASHLING_THE_PILGRIM_OP
    handler_id: str = ASHLING_THE_PILGRIM_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.counter_and_third_resolution_sweep"
    rule_references: tuple[str, ...] = ("120.3", "122.1", "602.2")
    capability_dependencies: tuple[str, ...] = (ASHLING_THE_PILGRIM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_38_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("counters", "marked_damage", "life", "annotations")
    replay_fixture: str = "ashling-the-pilgrim"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_98",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_38_version") != 1:
            raise SemanticChoiceError("Ashling the Pilgrim effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Ashling the Pilgrim requires a valid actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                AshlingThePilgrimIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{ASHLING_THE_PILGRIM_NAME}: add +1/+1 counter and check third resolution this turn.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Ashling the Pilgrim does not expect a manual choice")


P2_B3_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    TriarchStalkerRelayChoiceHandler(),
    AshlingThePilgrimChoiceHandler(),
)


# === p2_b5_50_choices ===
def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "decision", "option"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported scalar response: {type(response).__name__}")


@dataclass(frozen=True)
class MokuMeanderingDrummerChoiceHandler:
    handler_id: str = MOKU_HANDLER_ID
    operation: str = MOKU_OP
    capability: str = MOKU_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.12",
        "CR 613.4c",
        "CR 613.6",
        "CR 702.10",
    )
    capability_dependencies: tuple[str, ...] = (MOKU_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        if not can_pay_moku_generic_1(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_mana_for_optional_cost"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{MOKU_NAME}: You may pay {{1}}.",
            choice=ScalarChoice(
                field_name="pay_generic_1",
                legal_values=(MOKU_OPTION_PAY, MOKU_OPTION_DECLINE),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MOKU_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        decision = _extract_scalar_value(response, "pay_generic_1")
        if decision not in (MOKU_OPTION_PAY, MOKU_OPTION_DECLINE):
            raise SemanticChoiceError(f"Illegal Moku payment decision: {decision}")
        paid = decision == MOKU_OPTION_PAY
        if paid and not can_pay_moku_generic_1(host_or_query, controller):
            raise SemanticChoiceError("Controller cannot pay {1} for Moku, Meandering Drummer")
        intent = MokuMeanderingDrummerIntent(
            controller=controller,
            source_ref=source_ref,
            paid=paid,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class RecklessBlazeChoiceHandler:
    handler_id: str = RECKLESS_BLAZE_HANDLER_ID
    operation: str = RECKLESS_BLAZE_OP
    capability: str = RECKLESS_BLAZE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 603.7",
        "CR 608.2",
        "CR 700.4",
        "CR 704.5g",
    )
    capability_dependencies: tuple[str, ...] = (RECKLESS_BLAZE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_choice_required"),
            continuation_effect=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        intent = RecklessBlazeIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B5_50_CHOICE_HANDLERS: tuple[Any, ...] = (
    MokuMeanderingDrummerChoiceHandler(),
    RecklessBlazeChoiceHandler(),
)


# === p2_b6_25_choices ===
@dataclass(frozen=True)
class TribuneOfRotChoiceHandler:
    handler_id: str = TRIBUNE_OF_ROT_HANDLER_ID
    operation: str = TRIBUNE_OF_ROT_OP
    capability: str = TRIBUNE_OF_ROT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.1", "CR 603.2", "CR 608.2", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (TRIBUNE_OF_ROT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mill_two_create_saprolings"),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        mill_count = int(effect.get("mill_count", TRIBUNE_OF_ROT_MILL_COUNT))
        intent = TribuneOfRotIntent(
            controller=controller,
            source_ref=source_ref,
            mill_count=mill_count,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class BorosStrikeCaptainChoiceHandler:
    handler_id: str = BOROS_STRIKE_CAPTAIN_HANDLER_ID
    operation: str = BOROS_STRIKE_CAPTAIN_OP
    capability: str = BOROS_STRIKE_CAPTAIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 406.3", "CR 508.1", "CR 603.2", "CR 603.4")
    capability_dependencies: tuple[str, ...] = (BOROS_STRIKE_CAPTAIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if not is_battalion_met(host_or_query, controller, source_ref=source_ref, effect=effect):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="battalion_condition_not_met"),
                continuation_effect=FrozenMap({}),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="battalion_exile_top_card"),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "ref", "")
            or getattr(item, "source_object_id", "")
            or ""
        )
        raw_refs = effect.get("attacker_refs")
        attacker_refs = (
            tuple(str(r) for r in raw_refs)
            if isinstance(raw_refs, (list, tuple, set, frozenset))
            else ()
        )
        count = current_turn_attacker_count(host_or_query, controller, effect=effect)
        intent = BorosStrikeCaptainIntent(
            controller=controller,
            source_ref=source_ref,
            attacker_count=count if count > 0 else None,
            attacker_refs=attacker_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_25_CHOICE_HANDLERS: tuple[Any, ...] = (
    TribuneOfRotChoiceHandler(),
    BorosStrikeCaptainChoiceHandler(),
)


# === p2_b6_30_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "army_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _parse_counter_allocations(response: Any) -> tuple[tuple[str, int], ...]:
    """Parse counter distribution response into ``((ref, count), ...)``."""
    raw_map: Mapping[str, Any] | None = None
    raw_refs: list[str] | None = None

    if isinstance(response, Mapping):
        for key in ("allocations", "distribution", "counters"):
            if key in response and isinstance(response[key], Mapping):
                raw_map = response[key]
                break
        if raw_map is None:
            for key in ("target_refs", "selected_refs", "refs", "value", "choice"):
                if key in response:
                    val = response[key]
                    if isinstance(val, Mapping):
                        raw_map = val
                    elif isinstance(val, (list, tuple)):
                        raw_refs = [str(r) for r in val]
                    elif isinstance(val, str):
                        raw_refs = [val] if val else []
                    break
    elif isinstance(response, (list, tuple)):
        raw_refs = [str(r) for r in response]
    elif isinstance(response, str):
        raw_refs = [response] if response else []
    else:
        raise SemanticChoiceError(
            f"Unsupported Storm the Seedcore response: {type(response).__name__}"
        )

    if raw_map is not None:
        if not raw_map:
            return ()
        items: list[tuple[str, int]] = []
        total = 0
        for ref, count in raw_map.items():
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise SemanticChoiceError(
                    f"Invalid counter count for {ref}: {count!r} (must be positive int)"
                )
            items.append((str(ref), count))
            total += count
        if len(items) > STORM_SEEDCORE_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
            )
        if total != STORM_SEEDCORE_TOTAL_COUNTERS:
            raise SemanticChoiceError(
                f"Storm the Seedcore must distribute exactly {STORM_SEEDCORE_TOTAL_COUNTERS} counters (got {total})"
            )
        return tuple(items)

    if raw_refs is None:
        raise SemanticChoiceError("Could not parse Storm the Seedcore targets")
    if not raw_refs:
        return ()

    # If the caller repeated refs (total == 4), treat repeats as explicit allocations.
    if len(raw_refs) == STORM_SEEDCORE_TOTAL_COUNTERS:
        counts: dict[str, int] = {}
        for r in raw_refs:
            counts[r] = counts.get(r, 0) + 1
        if len(counts) > STORM_SEEDCORE_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
            )
        return tuple(counts.items())

    # Otherwise deduplicate and distribute 4 counters evenly (round-robin).
    unique_refs = list(dict.fromkeys(raw_refs))
    if len(unique_refs) > STORM_SEEDCORE_MAX_TARGETS:
        raise SemanticChoiceError(
            f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
        )
    base, rem = divmod(STORM_SEEDCORE_TOTAL_COUNTERS, len(unique_refs))
    return tuple(
        (ref, base + (1 if idx < rem else 0))
        for idx, ref in enumerate(unique_refs)
    )


@dataclass(frozen=True)
class StormTheSeedcoreChoiceHandler:
    handler_id: str = STORM_SEEDCORE_HANDLER_ID
    operation: str = STORM_SEEDCORE_OP
    capability: str = STORM_SEEDCORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 601.2d", "CR 608.2b", "CR 613.6")
    capability_dependencies: tuple[str, ...] = (STORM_SEEDCORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_controlled_creatures(host_or_query, controller)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{STORM_SEEDCORE_NAME}: Distribute {STORM_SEEDCORE_TOTAL_COUNTERS} +1/+1 counters "
                f"among up to {STORM_SEEDCORE_MAX_TARGETS} target creatures you control."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(STORM_SEEDCORE_MAX_TARGETS, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": STORM_SEEDCORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "total_counters": STORM_SEEDCORE_TOTAL_COUNTERS,
                    "max_targets": STORM_SEEDCORE_MAX_TARGETS,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        allocations = _parse_counter_allocations(response)
        legal = set(legal_controlled_creatures(host_or_query, controller))
        for ref, _ in allocations:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Storm the Seedcore target: {ref}"
                )
        intent = StormTheSeedcoreIntent(
            controller=controller,
            source_ref=source_ref,
            allocations=allocations,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class ForayOfOrcsAmassChoiceHandler:
    handler_id: str = FORAY_OF_ORCS_HANDLER_ID
    operation: str = FORAY_OF_ORCS_OP
    capability: str = FORAY_OF_ORCS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 603.12", "CR 701.44")
    capability_dependencies: tuple[str, ...] = (FORAY_OF_ORCS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        armies = legal_controlled_armies(host_or_query, controller)
        if not armies:
            request = SemanticChoiceRequest(
                prompt=f"{FORAY_OF_ORCS_NAME}: Amass Orcs 2 (create a 0/0 black Orc Army token).",
                choice=ScalarChoice(
                    field_name="army_ref",
                    legal_values=(FORAY_CREATE_ARMY_OPTION,),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FORAY_OF_ORCS_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "will_create_token": True,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FORAY_OF_ORCS_NAME}: Choose an Army you control to amass Orcs 2.",
            choice=ObjectChoice(
                field_name="army_ref",
                legal_refs=armies,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FORAY_OF_ORCS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "will_create_token": False,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_choice = _extract_single_ref(response, "army_ref")
        armies = set(legal_controlled_armies(host_or_query, controller))
        if raw_choice == FORAY_CREATE_ARMY_OPTION:
            if armies:
                raise SemanticChoiceError(
                    "Cannot create a new Orc Army token when you already control an Army"
                )
            chosen_army_ref = ""
        else:
            if raw_choice not in armies:
                raise SemanticChoiceError(
                    f"Illegal Army choice for Foray of Orcs: {raw_choice}"
                )
            chosen_army_ref = raw_choice

        turn_seq = _current_turn_sequence(host_or_query)
        predicted_power = predict_amassed_army_power(host_or_query, controller, chosen_army_ref)
        intent = ForayOfOrcsAmassIntent(
            controller=controller,
            source_ref=source_ref,
            army_ref=chosen_army_ref,
            turn_sequence=turn_seq,
        )
        reflexive_effect = FrozenMap(
            {
                "op": FORAY_OF_ORCS_DAMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "army_ref": chosen_army_ref,
                "amassed_power": predicted_power,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(reflexive_effect,),
        )


@dataclass(frozen=True)
class ForayOfOrcsDamageChoiceHandler:
    handler_id: str = FORAY_OF_ORCS_DAMAGE_HANDLER_ID
    operation: str = FORAY_OF_ORCS_DAMAGE_OP
    capability: str = FORAY_OF_ORCS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.12", "CR 608.2h", "CR 701.44")
    capability_dependencies: tuple[str, ...] = (FORAY_OF_ORCS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creatures"),
                continuation_effect=FrozenMap({}),
            )
        rec = latest_foray_amass_record(host_or_query, controller, source_ref)
        army_ref = str(effect.get("army_ref") or (rec.get("army_ref", "") if rec else ""))
        amassed_power = int(
            rec.get("amassed_power") if (rec and isinstance(rec.get("amassed_power"), int))
            else (effect.get("amassed_power", 0) or 0)
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FORAY_OF_ORCS_NAME}: Choose target creature an opponent controls "
                f"to deal {amassed_power} damage to."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FORAY_OF_ORCS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "army_ref": army_ref,
                    "amassed_power": amassed_power,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for Foray of Orcs: {target_ref}"
            )
        rec = latest_foray_amass_record(host_or_query, controller, source_ref)
        army_ref = str(effect.get("army_ref") or (rec.get("army_ref", "") if rec else ""))
        damage = int(
            rec.get("amassed_power") if (rec and isinstance(rec.get("amassed_power"), int))
            else (effect.get("amassed_power", 0) or 0)
        )
        intent = ForayOfOrcsDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            army_ref=army_ref,
            damage=damage,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_30_CHOICE_HANDLERS: tuple[Any, ...] = (
    StormTheSeedcoreChoiceHandler(),
    ForayOfOrcsAmassChoiceHandler(),
    ForayOfOrcsDamageChoiceHandler(),
)


# === p2_b6_48_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "outcome"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class GoblinPsychopathCoinFlipHandler:
    handler_id: str = GOBLIN_HANDLER_ID
    operation: str = GOBLIN_OP
    capability: str = GOBLIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 614.1a", "CR 705.1")
    capability_dependencies: tuple[str, ...] = (GOBLIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        request = SemanticChoiceRequest(
            prompt=f"{GOBLIN_NAME}: flip a coin (win or lose).",
            choice=ScalarChoice(
                field_name="outcome",
                legal_values=GOBLIN_COIN_OUTCOMES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOBLIN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        outcome = _extract_scalar(response, "outcome").strip().lower()
        if outcome not in GOBLIN_COIN_OUTCOMES:
            raise SemanticChoiceError(
                f"Illegal coin flip outcome for {GOBLIN_NAME}: {outcome!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                GoblinPsychopathCoinFlipIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    outcome=outcome,
                ),
            ),
        )


class InterpretTheSignsChoiceHandler:
    handler_id: str = INTERPRET_HANDLER_ID
    operation: str = INTERPRET_OP
    capability: str = INTERPRET_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 202.3", "CR 608.2", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (INTERPRET_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        top_refs = _library_top_refs(host_or_query, controller, INTERPRET_SCRY_COUNT)
        if not top_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{INTERPRET_NAME}: scry {len(top_refs)} — choose cards to put on the bottom of your library.",
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=top_refs,
                minimum=0,
                maximum=min(len(top_refs), len(top_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": INTERPRET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": len(top_refs),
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
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_multi_refs(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(f"Duplicate scry bottom refs: {bottom_refs!r}")
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry bottom ref for {INTERPRET_NAME}: {ref!r}"
                )
        top_order: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "top_order" in response:
            top_order = _extract_multi_refs(response["top_order"], "top_order")
            if len(set(top_order)) != len(top_order):
                raise SemanticChoiceError(f"Duplicate scry top_order refs: {top_order!r}")
            for ref in top_order:
                if ref not in legal_refs or ref in bottom_refs:
                    raise SemanticChoiceError(
                        f"Illegal scry top_order ref for {INTERPRET_NAME}: {ref!r}"
                    )
        return SemanticChoiceCompletion(
            intents=(
                InterpretTheSignsScryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    bottom_refs=bottom_refs,
                    top_order=top_order,
                ),
                InterpretTheSignsRevealDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )


P2_B6_48_CHOICE_HANDLERS = (
    GoblinPsychopathCoinFlipHandler(),
    InterpretTheSignsChoiceHandler(),
)


__all__ = [
    "LunarHatchlingBasicLandcyclingChoiceHandler",
    "P2_B2_41_CHOICE_HANDLERS",
    "P2_B3_11_CHOICE_HANDLERS",
    "SparkshaperVisionaryAnimateChoiceHandler",
    "AshlingThePilgrimChoiceHandler",
    "P2_B3_38_CHOICE_HANDLERS",
    "TriarchStalkerRelayChoiceHandler",
]
