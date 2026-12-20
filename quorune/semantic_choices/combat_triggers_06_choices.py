"""Consolidated P2 Stage B choices module: combat_triggers_06_choices.

Bundles: p2_b2_27_choices, p2_b4_12_choices, p2_b5_48_choices, p2_b6_31_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_03_runtime import (
    ME_IMMORTAL_COMBAT_CHOICES,
    ME_IMMORTAL_COMBAT_DEPS,
    ME_IMMORTAL_COMBAT_HANDLER_ID,
    ME_IMMORTAL_COMBAT_OP,
    MeImmortalCombatCounterIntent,
    OptionalPlaneswalkIntent,
    START_TARDIS_DEPS,
    START_TARDIS_PLANESWALK_HANDLER_ID,
    START_TARDIS_PLANESWALK_OP,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_berserker_chaos_runtime import (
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
from ..semantic_runtime.combat_triggers_06_runtime import (
    EARTH_RUMBLE_AMOUNT,
    EARTH_RUMBLE_CAPABILITY,
    EARTH_RUMBLE_HANDLER_ID,
    EARTH_RUMBLE_NAME,
    EARTH_RUMBLE_OP,
    JET_LOOK_COUNT,
    JET_MAX_MANA_VALUE,
    JET_REBEL_LEADER_CAPABILITY,
    JET_REBEL_LEADER_HANDLER_ID,
    JET_REBEL_LEADER_NAME,
    JET_REBEL_LEADER_OP,
    EarthRumbleIntent,
    JetRebelLeaderIntent,
    legal_controlled_creature_refs,
    legal_controlled_land_refs,
    legal_jet_creature_refs,
    legal_opponent_creature_refs,
    top_library_cards,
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
from ..semantic_runtime.combat_triggers_ent_gollum_runtime import (
    ENTS_FURY_CAPABILITY,
    ENTS_FURY_HANDLER_ID,
    ENTS_FURY_NAME,
    ENTS_FURY_OP,
    ENTS_FURY_OPPONENT_HANDLER_ID,
    ENTS_FURY_OPPONENT_OP,
    GOLLUM_CAPABILITY,
    GOLLUM_CHOOSE_KIND_HANDLER_ID,
    GOLLUM_CHOOSE_KIND_OP,
    GOLLUM_HANDLER_ID,
    GOLLUM_NAME,
    GOLLUM_OP,
    GOLLUM_OPPONENT_GUESS_HANDLER_ID,
    GOLLUM_OPPONENT_GUESS_OP,
    EntsFuryIntent,
    GollumGuessResolveIntent,
    GollumReorderIntent,
    _current_turn_sequence,
    choose_opponent_seat,
    legal_controlled_creatures,
    legal_opponent_creatures,
    top_two_library_refs,
)


# === p2_b2_27_choices ===
@dataclass(frozen=True, slots=True)
class MeImmortalCombatCounterChoiceHandler:
    operation: str = ME_IMMORTAL_COMBAT_OP
    handler_id: str = ME_IMMORTAL_COMBAT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "507.1", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = ME_IMMORTAL_COMBAT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_27_version",
        "player",
        "_stack_ref",
        "_source_object_id",
        "_source_ref",
        "_expected_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("MeImmortalCombatCounterIntent",)
    replay_fixture: str = "me-the-immortal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_40",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("_source_object_id")
        source_ref = str(effect.get("_source_ref") or "")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
        ):
            raise SemanticChoiceError("Me, the Immortal counter choice effect is malformed")
        row = context.query.object(source_ref, zones=("battlefield",)) if source_ref else None
        if (
            row is None
            or (expected_logical and row.logical_object_id != expected_logical)
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Me, the Immortal is no longer on the battlefield.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a +1/+1, first strike, vigilance, or menace counter "
                    "to put on Me, the Immortal."
                ),
                choice=ScalarChoice(
                    "counter",
                    legal_values=ME_IMMORTAL_COMBAT_CHOICES,
                ),
                public_context=FrozenMap({"source_ref": source_ref}),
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
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        source_object_id = effect.get("_source_object_id")
        expected_logical = str(effect.get("_expected_logical_object_id") or "")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_object_id) is not str
            or not source_object_id
        ):
            raise SemanticChoiceError("Me, the Immortal counter continuation is invalid")
        chosen = response.get("counter")
        if type(chosen) is not str or chosen not in ME_IMMORTAL_COMBAT_CHOICES:
            raise SemanticChoiceError(
                f"Counter {chosen!r} is not one of {ME_IMMORTAL_COMBAT_CHOICES!r}"
            )
        intent = MeImmortalCombatCounterIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_object_id,
            expected_logical_object_id=expected_logical,
            counter_name=chosen,
            reason=f"Me, the Immortal — put a {chosen} counter on Me",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class OptionalPlaneswalkChoiceHandler:
    operation: str = START_TARDIS_PLANESWALK_OP
    handler_id: str = START_TARDIS_PLANESWALK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("311.7", "608.2c", "901.7", "901.14")
    capability_dependencies: tuple[str, ...] = START_TARDIS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_27_version",
        "player",
        "_stack_ref",
        "_has_planar_table",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("OptionalPlaneswalkIntent",)
    replay_fixture: str = "start-the-tardis"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_40",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Optional planeswalk effect is malformed")
        # Scryfall ruling 15740: outside Planechase, planeswalk does nothing.
        if not effect.get("_has_planar_table", False):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Not a Planechase game; planeswalk does nothing.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may planeswalk.",
                choice=ScalarChoice(
                    "planeswalk",
                    legal_values=("planeswalk", "decline"),
                ),
                public_context=FrozenMap({}),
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
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Optional planeswalk continuation is invalid")
        choice = response.get("planeswalk")
        if choice not in ("planeswalk", "decline"):
            raise SemanticChoiceError(
                f"Planeswalk choice {choice!r} must be 'planeswalk' or 'decline'"
            )
        intent = OptionalPlaneswalkIntent(
            actor=player,
            stack_ref=stack_ref,
            planeswalk=(choice == "planeswalk"),
            reason="Start the TARDIS — optional planeswalk",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_27_CHOICE_HANDLERS: tuple[Any, ...] = (
    MeImmortalCombatCounterChoiceHandler(),
    OptionalPlaneswalkChoiceHandler(),
)


# === p2_b4_12_choices ===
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


# === p2_b5_48_choices ===
# ---------------------------------------------------------------------------
# 1. Earth Rumble (earthbend 2 + reflexive fight)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EarthRumbleChoiceHandler:
    operation: str = EARTH_RUMBLE_OP
    handler_id: str = EARTH_RUMBLE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.earthbend_reflexive_fight"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "603.12", "701.14", "701.66a")
    capability_dependencies: tuple[str, ...] = (EARTH_RUMBLE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_48_version",
        "_actor",
        "_source_ref",
        "earthbend_amount",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "earth_rumble_earthbend_fight"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {EARTH_RUMBLE_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        amount = int(effect.get("earthbend_amount", EARTH_RUMBLE_AMOUNT))

        raw_lands = effect.get("legal_land_refs")
        if raw_lands is not None:
            legal_lands = tuple(str(r) for r in raw_lands if r)
        else:
            legal_lands = legal_controlled_land_refs(context, actor)

        legal_ctrl_creatures = tuple(
            str(r)
            for r in (
                effect.get("legal_controller_creature_refs")
                if effect.get("legal_controller_creature_refs") is not None
                else legal_controlled_creature_refs(context, actor)
            )
            if r
        )
        legal_opp_creatures = tuple(
            str(r)
            for r in (
                effect.get("legal_opponent_creature_refs")
                if effect.get("legal_opponent_creature_refs") is not None
                else legal_opponent_creature_refs(context, actor)
            )
            if r
        )

        continuation = FrozenMap(
            {
                "op": EARTH_RUMBLE_OP,
                "p2_b5_48_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "earthbend_amount": amount,
            }
        )

        if not legal_lands:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_legal_land_to_earthbend",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a land you control to earthbend {amount} for {EARTH_RUMBLE_NAME}. "
                "Optionally choose a creature you control and an opponent's creature to fight."
            ),
            choice=ObjectChoice(
                field_name="target_land_ref",
                zones=("battlefield",),
                legal_refs=legal_lands,
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EARTH_RUMBLE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "earthbend_amount": amount,
                    "legal_land_refs": legal_lands,
                    "legal_controller_creature_refs": legal_ctrl_creatures,
                    "legal_opponent_creature_refs": legal_opp_creatures,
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
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {EARTH_RUMBLE_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        amount = int(effect.get("earthbend_amount", EARTH_RUMBLE_AMOUNT))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{EARTH_RUMBLE_NAME}: expected mapping response, got {type(response).__name__}"
            )

        legal_lands = set(legal_controlled_land_refs(context, actor))
        target_land_ref = str(response.get("target_land_ref") or "")
        if not target_land_ref or target_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"{EARTH_RUMBLE_NAME}: target_land_ref {target_land_ref!r} is not a legal land you control"
            )

        fighter_ref = str(response.get("fighter_ref") or "")
        opponent_creature_ref = str(response.get("opponent_creature_ref") or "")

        if fighter_ref:
            legal_fighters = set(legal_controlled_creature_refs(context, actor))
            # Newly earthbent land becomes a creature before the reflexive fight resolves.
            legal_fighters.add(target_land_ref)
            if fighter_ref not in legal_fighters:
                raise SemanticChoiceError(
                    f"{EARTH_RUMBLE_NAME}: fighter_ref {fighter_ref!r} is not a legal creature you control"
                )
        if opponent_creature_ref:
            legal_opps = set(legal_opponent_creature_refs(context, actor))
            if opponent_creature_ref not in legal_opps:
                raise SemanticChoiceError(
                    f"{EARTH_RUMBLE_NAME}: opponent_creature_ref {opponent_creature_ref!r} "
                    "is not a legal creature an opponent controls"
                )

        if not fighter_ref:
            opponent_creature_ref = ""

        intent = EarthRumbleIntent(
            source_ref=source_ref,
            controller=actor,
            target_land_ref=target_land_ref,
            earthbend_amount=amount,
            fighter_ref=fighter_ref,
            opponent_creature_ref=opponent_creature_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Jet, Rebel Leader (attack trigger: look 5, put creature MV <= 3 attacking)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JetRebelLeaderChoiceHandler:
    operation: str = JET_REBEL_LEADER_OP
    handler_id: str = JET_REBEL_LEADER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_look_put_attacking"
    rule_references: tuple[str, ...] = ("401.3", "508.2", "508.4", "603.2", "701.16")
    capability_dependencies: tuple[str, ...] = (JET_REBEL_LEADER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_48_version",
        "_actor",
        "_source_ref",
        "look_count",
        "max_mana_value",
        "defending_player",
    )
    reads_paths: tuple[str, ...] = ("players.zones.library", "players.zones.battlefield")
    replay_fixture: str = "jet_rebel_leader_attack_trigger"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {JET_REBEL_LEADER_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        look_count = int(effect.get("look_count", JET_LOOK_COUNT))
        max_mv = int(effect.get("max_mana_value", JET_MAX_MANA_VALUE))
        defending_player = str(effect.get("defending_player") or "")

        looked_cards = top_library_cards(context, actor, look_count)
        looked_refs = tuple(str(getattr(c, "ref", "") or "") for c in looked_cards)
        raw_eligible = effect.get("eligible_creature_refs")
        if raw_eligible is not None:
            eligible_refs = tuple(str(r) for r in raw_eligible if r)
        else:
            eligible_refs = legal_jet_creature_refs(
                context,
                actor,
                look_count=look_count,
                max_mana_value=max_mv,
            )

        continuation = FrozenMap(
            {
                "op": JET_REBEL_LEADER_OP,
                "p2_b5_48_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "look_count": look_count,
                "max_mana_value": max_mv,
                "defending_player": defending_player,
            }
        )

        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="empty_library",
                    prepend_effects=(),
                ),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_eligible_creature_mv_le_3",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose a creature card with mana value {max_mv} or less "
                f"from the top {look_count} cards of your library to put onto the "
                "battlefield tapped and attacking (or leave blank to decline)."
            ),
            choice=ScalarChoice(
                field_name="chosen_ref",
                legal_values=("", *eligible_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JET_REBEL_LEADER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "look_count": look_count,
                    "max_mana_value": max_mv,
                    "defending_player": defending_player,
                    "looked_refs": looked_refs,
                    "eligible_creature_refs": eligible_refs,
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
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {JET_REBEL_LEADER_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        look_count = int(effect.get("look_count", JET_LOOK_COUNT))
        max_mv = int(effect.get("max_mana_value", JET_MAX_MANA_VALUE))
        defending_player = str(effect.get("defending_player") or "")

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{JET_REBEL_LEADER_NAME}: expected mapping response, got {type(response).__name__}"
            )

        chosen_ref = str(response.get("chosen_ref") or "")
        if chosen_ref:
            eligible = set(
                legal_jet_creature_refs(
                    context,
                    actor,
                    look_count=look_count,
                    max_mana_value=max_mv,
                )
            )
            if chosen_ref not in eligible:
                raise SemanticChoiceError(
                    f"{JET_REBEL_LEADER_NAME}: chosen_ref {chosen_ref!r} is not an eligible "
                    f"creature card with mana value {max_mv} or less in the top {look_count} cards"
                )

        intent = JetRebelLeaderIntent(
            source_ref=source_ref,
            controller=actor,
            chosen_ref=chosen_ref,
            defending_player=defending_player,
            look_count=look_count,
            max_mana_value=max_mv,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_48_CHOICE_HANDLERS = (
    EarthRumbleChoiceHandler(),
    JetRebelLeaderChoiceHandler(),
)


# === p2_b6_31_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "selected_ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    raise SemanticChoiceError(
        f"Expected single ref for '{field_name}', got {type(response).__name__}"
    )


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response.lower()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val.lower()
    raise SemanticChoiceError(
        f"Expected scalar string for '{field_name}', got {type(response).__name__}"
    )


@dataclass(frozen=True)
class EntsFuryChoiceHandler:
    handler_id: str = ENTS_FURY_HANDLER_ID
    operation: str = ENTS_FURY_OP
    capability: str = ENTS_FURY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (ENTS_FURY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        own_refs = legal_controlled_creatures(host_or_query, controller)
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not own_refs or not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ENTS_FURY_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                field_name="target_own_ref",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(own_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENTS_FURY_NAME,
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
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = _extract_single_ref(response, "target_own_ref")
        legal = set(legal_controlled_creatures(host_or_query, controller))
        if target_own_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal controlled creature target for {ENTS_FURY_NAME}: {target_own_ref}"
            )
        next_effect = FrozenMap(
            {
                "op": ENTS_FURY_OPPONENT_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_own_ref": target_own_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class EntsFuryOpponentChoiceHandler:
    handler_id: str = ENTS_FURY_OPPONENT_HANDLER_ID
    operation: str = ENTS_FURY_OPPONENT_OP
    capability: str = ENTS_FURY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (ENTS_FURY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = str(effect.get("target_own_ref") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ENTS_FURY_NAME}: Choose target creature you don't control to fight.",
            choice=ObjectChoice(
                field_name="target_opp_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(opp_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENTS_FURY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_own_ref": target_own_ref,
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
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = str(effect.get("target_own_ref") or "")
        target_opp_ref = _extract_single_ref(response, "target_opp_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_opp_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {ENTS_FURY_NAME}: {target_opp_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                EntsFuryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_own_ref=target_own_ref,
                    target_opp_ref=target_opp_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


@dataclass(frozen=True)
class GollumSchemingGuideChoiceHandler:
    handler_id: str = GOLLUM_HANDLER_ID
    operation: str = GOLLUM_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        top_refs = top_two_library_refs(host_or_query, controller)
        legal_orders = ("keep", "swap") if len(top_refs) >= 2 else ("keep",)
        request = SemanticChoiceRequest(
            prompt=f"{GOLLUM_NAME}: Put the top two cards of your library back in any order.",
            choice=ScalarChoice(
                field_name="order",
                legal_values=legal_orders,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "top_count": len(top_refs),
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
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        order = _extract_scalar(response, "order")
        if order not in ("keep", "swap"):
            raise SemanticChoiceError(f"Illegal order for {GOLLUM_NAME}: {order}")
        turn_seq = _current_turn_sequence(host_or_query)
        next_effect_dict: dict[str, Any] = {
            "op": GOLLUM_CHOOSE_KIND_OP,
            "controller": controller,
            "source_ref": source_ref,
        }
        explicit_opp = effect.get("opponent_seat")
        if isinstance(explicit_opp, str) and explicit_opp:
            next_effect_dict["opponent_seat"] = explicit_opp
        return SemanticChoiceCompletion(
            intents=(
                GollumReorderIntent(
                    controller=controller,
                    source_ref=source_ref,
                    order=order,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(FrozenMap(next_effect_dict),),
        )


@dataclass(frozen=True)
class GollumChooseKindChoiceHandler:
    handler_id: str = GOLLUM_CHOOSE_KIND_HANDLER_ID
    operation: str = GOLLUM_CHOOSE_KIND_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        request = SemanticChoiceRequest(
            prompt=f"{GOLLUM_NAME}: Choose land or nonland.",
            choice=ScalarChoice(
                field_name="chosen_kind",
                legal_values=("land", "nonland"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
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
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = _extract_scalar(response, "chosen_kind")
        if chosen_kind not in ("land", "nonland"):
            raise SemanticChoiceError(
                f"Illegal chosen_kind for {GOLLUM_NAME}: {chosen_kind}"
            )
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        next_effect = FrozenMap(
            {
                "op": GOLLUM_OPPONENT_GUESS_OP,
                "controller": controller,
                "opponent_seat": opponent_seat,
                "source_ref": source_ref,
                "chosen_kind": chosen_kind,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class GollumOpponentGuessChoiceHandler:
    handler_id: str = GOLLUM_OPPONENT_GUESS_HANDLER_ID
    operation: str = GOLLUM_OPPONENT_GUESS_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = str(effect.get("chosen_kind") or "nonland")
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        if not opponent_seat:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponent_available"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GOLLUM_NAME}: Does {opponent_seat} guess the top card of "
                f"{controller}'s library is {chosen_kind}?"
            ),
            choice=ScalarChoice(
                field_name="guess",
                legal_values=("yes", "no"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "opponent_seat": opponent_seat,
                    "source_ref": source_ref,
                    "chosen_kind": chosen_kind,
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
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = str(effect.get("chosen_kind") or "nonland").lower()
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        guess = _extract_scalar(response, "guess")
        if guess not in ("yes", "no"):
            raise SemanticChoiceError(f"Illegal guess for {GOLLUM_NAME}: {guess}")
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                GollumGuessResolveIntent(
                    controller=controller,
                    opponent_seat=opponent_seat,
                    source_ref=source_ref,
                    chosen_kind=chosen_kind,
                    guess=guess,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B6_31_CHOICE_HANDLERS: tuple[Any, ...] = (
    EntsFuryChoiceHandler(),
    EntsFuryOpponentChoiceHandler(),
    GollumSchemingGuideChoiceHandler(),
    GollumChooseKindChoiceHandler(),
    GollumOpponentGuessChoiceHandler(),
)


__all__ = [
    "MeImmortalCombatCounterChoiceHandler",
    "OptionalPlaneswalkChoiceHandler",
    "P2_B2_27_CHOICE_HANDLERS",
]
