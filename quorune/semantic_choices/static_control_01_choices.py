"""Consolidated P2 Stage B choices module: static_control_01_choices.

Bundles: p2_b1_16_choices, p2_b3_29_choices, p2_b4_41_choices, p2_b5_18_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from typing import Any

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_01_runtime import (
    BIGGER_MANA_COLORS,
    BIGGER_ON_THE_INSIDE_HANDLER_ID,
    BIGGER_ON_THE_INSIDE_OP,
    BIGGER_ON_THE_INSIDE_RUNTIME_DEPS,
    OVERENCUMBERED_COMBAT_HANDLER_ID,
    OVERENCUMBERED_COMBAT_OP,
    OVERENCUMBERED_COMBAT_RUNTIME_DEPS,
    OVERENCUMBERED_NO_ATTACKS_OP,
    BiggerOnTheInsideResolveIntent,
    OverencumberedCombatTaxIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_gwafa_oath_runtime import (
    GWAFA_BRIBE_CAPABILITY,
    GWAFA_BRIBE_HANDLER_ID,
    GWAFA_BRIBE_OP,
    GWAFA_HAZID_NAME,
    GWAFA_RESTRICTION_CAPABILITY,
    GWAFA_RESTRICTION_HANDLER_ID,
    GWAFA_RESTRICTION_OP,
    OATH_OF_DRUIDS_CAPABILITY,
    OATH_OF_DRUIDS_HANDLER_ID,
    OATH_OF_DRUIDS_NAME,
    OATH_OF_DRUIDS_OP,
    OATH_OF_DRUIDS_REVEAL_CHOICES,
    GwafaHazidBribeIntent,
    GwafaHazidRestrictionIntent,
    OathOfDruidsIntent,
    bribery_counter_creature_refs,
    gwafa_hazid_legal_target_refs,
    oath_of_druids_legal_targets,
    oath_of_druids_target_is_legal,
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
from .semantic_choice_helpers_01 import shared_host_from_context_29cd3880 as _host_from_context
from ..connive import CONNIVE_CAPABILITY
from ..semantic_runtime.static_control_06_runtime import (
    UNSTABLE_EXPERIMENT_CAPABILITY,
    UNSTABLE_EXPERIMENT_HANDLER_ID,
    UNSTABLE_EXPERIMENT_NAME,
    UNSTABLE_EXPERIMENT_OP,
    WE_SAY_THEE_NAY_CAPABILITY,
    WE_SAY_THEE_NAY_HANDLER_ID,
    WE_SAY_THEE_NAY_NAME,
    WE_SAY_THEE_NAY_OP,
    WE_SAY_THEE_NAY_TAX_HANDLER_ID,
    WE_SAY_THEE_NAY_TAX_OP,
    WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY,
    WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID,
    WE_SAY_THEE_NAY_TEAMWORK_OP,
    WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
    UnstableExperimentIntent,
    WeSayTheeNayIntent,
    WeSayTheeNayTaxIntent,
    WeSayTheeNayTeamworkIntent,
    _current_turn_sequence,
    legal_creatures_for_unstable_experiment,
    legal_players_for_unstable_experiment,
    legal_target_spells_on_stack,
    we_say_thee_nay_tax,
)


# === p2_b1_16_choices ===
@dataclass(frozen=True, slots=True)
class OverencumberedCombatTaxChoiceHandler:
    operation: str = OVERENCUMBERED_COMBAT_OP
    handler_id: str = OVERENCUMBERED_COMBAT_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("303.4", "507", "508.1c", "603.2", "608.2g")
    capability_dependencies: tuple[str, ...] = OVERENCUMBERED_COMBAT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_16_version",
        "player",
        "artifact_count",
        "can_pay",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "artifact_count",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("OverencumberedCombatTaxIntent",)
    replay_fixture: str = "overencumbered"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_11",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        artifact_count = effect.get("artifact_count")
        if (
            type(player) is not str
            or player not in context.query.active_seats
            or type(artifact_count) is not int
            or artifact_count < 0
        ):
            raise SemanticChoiceError("Overencumbered combat tax effect is malformed")

        can_pay = bool(effect.get("can_pay", False))

        if not can_pay:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=(
                        f"{player} cannot pay {{{artifact_count}}} for Overencumbered; "
                        f"creatures can't attack this combat."
                    ),
                    prepend_effects=(
                        FrozenMap({
                            "op": OVERENCUMBERED_NO_ATTACKS_OP,
                            "player": player,
                            "artifact_count": artifact_count,
                        }),
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Pay {{{artifact_count}}} for Overencumbered "
                    f"({artifact_count} artifact(s) controlled)? If you don't, "
                    f"creatures can't attack this combat."
                ),
                choice=ScalarChoice("pay", ("yes", "no")),
                public_context=FrozenMap({"artifact_count": artifact_count, "player": player}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        artifact_count = effect.get("artifact_count")
        if type(player) is not str or not player or type(artifact_count) is not int or artifact_count < 0:
            raise SemanticChoiceError("Overencumbered combat tax continuation is invalid")

        choice = response.get("pay", "no")
        if choice not in ("yes", "no"):
            raise SemanticChoiceError(f"Overencumbered payment choice must be 'yes' or 'no', got {choice!r}")

        intent = OverencumberedCombatTaxIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            paid=(choice == "yes"),
            artifact_count=artifact_count,
            reason="Overencumbered",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class BiggerOnTheInsideColorChoiceHandler:
    operation: str = BIGGER_ON_THE_INSIDE_OP
    handler_id: str = BIGGER_ON_THE_INSIDE_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("105.1", "605.1a", "702.85a")
    capability_dependencies: tuple[str, ...] = BIGGER_ON_THE_INSIDE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_16_version",
        "player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "player",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("BiggerOnTheInsideResolveIntent",)
    replay_fixture: str = "bigger-on-the-inside"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_11",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player not in context.query.active_seats:
            raise SemanticChoiceError("Bigger on the Inside effect requires an active target player")

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a color to add two mana of that color. "
                    "The next spell you cast this turn has cascade."
                ),
                choice=ScalarChoice("color", BIGGER_MANA_COLORS),
                public_context=FrozenMap({"player": player}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or not player:
            raise SemanticChoiceError("Bigger on the Inside continuation is invalid")

        color = response.get("color")
        if color not in BIGGER_MANA_COLORS:
            raise SemanticChoiceError(f"Choose one color from W, U, B, R, G; got {color!r}")

        intent = BiggerOnTheInsideResolveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            color=color,
            amount=2,
            reason="Bigger on the Inside",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B1_16_CHOICE_HANDLERS = (
    OverencumberedCombatTaxChoiceHandler(),
    BiggerOnTheInsideColorChoiceHandler(),
)


# === p2_b3_29_choices ===
P2_B3_29_CHOICE_HANDLERS: tuple[Any, ...] = ()


# === p2_b4_41_choices ===
def _extract_single_ref(response: Mapping[str, Any], field_name: str) -> str:
    raw = response.get(field_name)
    if isinstance(raw, (list, tuple)):
        if len(raw) != 1:
            raise SemanticChoiceError(f"{field_name} must contain exactly one ref")
        raw = raw[0]
    if type(raw) is not str or not raw:
        raise SemanticChoiceError(f"{field_name} must be a non-empty string ref")
    return raw


# ---------------------------------------------------------------------------
# 1. Gwafa Hazid, Profiteer — Activated bribe ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GwafaHazidBribeChoiceHandler:
    operation: str = GWAFA_BRIBE_OP
    handler_id: str = GWAFA_BRIBE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.bribery_counter_draw"
    rule_references: tuple[str, ...] = ("115.1a", "121.1", "122.1", "602.2", "608.2b")
    capability_dependencies: tuple[str, ...] = (GWAFA_BRIBE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_41_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("target_ref",)
    mutation_path: tuple[str, ...] = ("cards", "players")
    replay_fixture: str = "gwafa_hazid_bribe"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_161",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_41_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_41_version for Gwafa Hazid bribe")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Gwafa Hazid bribe requires a valid controller")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Gwafa Hazid bribe requires a game host")

        source_ref = str(effect.get("_source_ref") or "")
        source_object_id = str(effect.get("_source_object_id") or "") or None
        legal_targets = gwafa_hazid_legal_target_refs(host, controller)

        preset_target = effect.get("target_ref")
        if isinstance(preset_target, str) and preset_target:
            if preset_target not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal target {preset_target!r} for {GWAFA_HAZID_NAME}"
                )
            intent = GwafaHazidBribeIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=preset_target,
                no_target=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="gwafa_hazid_target_preset"),
                continuation_effect=None,
                preparation_intents=(intent,),
            )

        if not legal_targets:
            intent = GwafaHazidBribeIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=None,
                no_target=True,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="gwafa_hazid_no_legal_target"),
                continuation_effect=None,
                preparation_intents=(intent,),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "player": controller,
                "_actor": controller,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{GWAFA_HAZID_NAME}: Choose target creature you don't control.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_targets,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GWAFA_HAZID_NAME,
                        "legal_refs": legal_targets,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Gwafa Hazid bribe response must be a mapping")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Gwafa Hazid bribe completion requires a game host")
        controller = continuation.get("_actor") or continuation.get("player")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Gwafa Hazid bribe completion missing controller")
        target_ref = _extract_single_ref(response, "target_ref")
        legal_targets = set(gwafa_hazid_legal_target_refs(host, controller))
        if target_ref not in legal_targets:
            raise SemanticChoiceError(f"Illegal target {target_ref!r} for {GWAFA_HAZID_NAME}")
        intent = GwafaHazidBribeIntent(
            controller=controller,
            source_ref=str(continuation.get("_source_ref") or ""),
            source_object_id=str(continuation.get("_source_object_id") or "") or None,
            target_ref=target_ref,
            no_target=False,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Gwafa Hazid, Profiteer — Static attack/block restriction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GwafaHazidRestrictionChoiceHandler:
    operation: str = GWAFA_RESTRICTION_OP
    handler_id: str = GWAFA_RESTRICTION_HANDLER_ID
    schema_version: int = 1
    family: str = "static.bribery_counter_cant_attack_or_block"
    rule_references: tuple[str, ...] = ("508.1c", "509.1b", "604.1", "611.3b")
    capability_dependencies: tuple[str, ...] = (GWAFA_RESTRICTION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_41_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("players",)
    replay_fixture: str = "gwafa_hazid_restriction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_161",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_41_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_41_version for Gwafa Hazid restriction")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Gwafa Hazid restriction requires a valid controller")
        host = _host_from_context(context)
        affected = bribery_counter_creature_refs(host) if host is not None else ()
        intent = GwafaHazidRestrictionIntent(
            controller=controller,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or "") or None,
            affected_refs=affected,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="gwafa_hazid_restriction_recorded"),
            continuation_effect=None,
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Gwafa Hazid restriction handler does not expect a choice response"
        )


# ---------------------------------------------------------------------------
# 3. Oath of Druids — Upkeep trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class OathOfDruidsChoiceHandler:
    operation: str = OATH_OF_DRUIDS_OP
    handler_id: str = OATH_OF_DRUIDS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_reveal_creature_to_battlefield"
    rule_references: tuple[str, ...] = (
        "115.1d",
        "400.7",
        "503.1a",
        "603.2",
        "608.2b",
        "701.16",
    )
    capability_dependencies: tuple[str, ...] = (OATH_OF_DRUIDS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_41_version",
        "_actor",
        "player",
        "upkeep_player",
        "target_player",
        "_phase",
        "_source_ref",
        "_source_object_id",
        "decision",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("upkeep_player", "target_player", "decision")
    mutation_path: tuple[str, ...] = ("cards", "players")
    replay_fixture: str = "oath_of_druids_upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_161",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_41_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_41_version for Oath of Druids")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Oath of Druids requires a game host")

        controller = effect.get("player") or effect.get("_actor") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Oath of Druids requires a valid controller")
        first_player = effect.get("upkeep_player") or effect.get("_actor") or controller
        if type(first_player) is not str or not first_player:
            raise SemanticChoiceError("Oath of Druids requires a valid upkeep player")

        source_ref = str(effect.get("_source_ref") or "")
        source_object_id = str(effect.get("_source_object_id") or "") or None
        phase = str(effect.get("_phase") or "init")

        if phase in ("init", "target"):
            legal_targets = oath_of_druids_legal_targets(host, first_player)
            preset_target = effect.get("target_player")
            if isinstance(preset_target, str) and preset_target:
                if preset_target not in legal_targets:
                    raise SemanticChoiceError(
                        f"Illegal target {preset_target!r} for {OATH_OF_DRUIDS_NAME}"
                    )
                next_effect = FrozenMap(
                    {
                        **dict(effect),
                        "player": controller,
                        "_actor": first_player,
                        "upkeep_player": first_player,
                        "target_player": preset_target,
                        "_phase": "may_reveal",
                    }
                )
                return self.prepare(next_effect, context)

            if not legal_targets:
                intent = OathOfDruidsIntent(
                    actor=first_player,
                    controller=controller,
                    first_player=first_player,
                    target_player=None,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    do_reveal=False,
                    no_target=True,
                )
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="oath_of_druids_no_legal_target"),
                    continuation_effect=None,
                    preparation_intents=(intent,),
                )

            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": first_player,
                    "upkeep_player": first_player,
                    "_phase": "target",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{OATH_OF_DRUIDS_NAME}: Choose target opponent who controls "
                        "more creatures than you."
                    ),
                    choice=ScalarChoice(
                        field_name="target_player",
                        legal_values=legal_targets,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": OATH_OF_DRUIDS_NAME,
                            "phase": "target",
                            "upkeep_player": first_player,
                            "legal_targets": legal_targets,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "may_reveal":
            target_player = effect.get("target_player")
            if type(target_player) is not str or not target_player:
                raise SemanticChoiceError("Oath of Druids may_reveal phase requires target_player")
            if not oath_of_druids_target_is_legal(host, first_player, target_player):
                intent = OathOfDruidsIntent(
                    actor=first_player,
                    controller=controller,
                    first_player=first_player,
                    target_player=target_player,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    do_reveal=False,
                    no_target=False,
                )
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="oath_of_druids_target_illegal_on_resolution"),
                    continuation_effect=None,
                    preparation_intents=(intent,),
                )

            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": first_player,
                    "upkeep_player": first_player,
                    "target_player": target_player,
                    "_phase": "may_reveal",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{OATH_OF_DRUIDS_NAME}: Reveal cards from the top of your library "
                        "until you reveal a creature card?"
                    ),
                    choice=ScalarChoice(
                        field_name="decision",
                        legal_values=OATH_OF_DRUIDS_REVEAL_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": OATH_OF_DRUIDS_NAME,
                            "phase": "may_reveal",
                            "upkeep_player": first_player,
                            "target_player": target_player,
                            "options": OATH_OF_DRUIDS_REVEAL_CHOICES,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Oath of Druids phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Oath of Druids response must be a mapping")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Oath of Druids completion requires a game host")

        controller = continuation.get("player") or continuation.get("_actor")
        first_player = continuation.get("upkeep_player") or continuation.get("_actor") or controller
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Oath of Druids completion missing controller")
        if type(first_player) is not str or not first_player:
            raise SemanticChoiceError("Oath of Druids completion missing upkeep player")
        source_ref = str(continuation.get("_source_ref") or "")
        source_object_id = str(continuation.get("_source_object_id") or "") or None
        phase = str(continuation.get("_phase") or "target")

        if phase == "target":
            target_player = response.get("target_player")
            if type(target_player) is not str or not target_player:
                raise SemanticChoiceError("target_player must be a non-empty string")
            legal_targets = oath_of_druids_legal_targets(host, first_player)
            if target_player not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal target {target_player!r} for {OATH_OF_DRUIDS_NAME}"
                )
            next_effect = FrozenMap(
                {
                    **dict(continuation),
                    "player": controller,
                    "_actor": first_player,
                    "upkeep_player": first_player,
                    "target_player": target_player,
                    "_phase": "may_reveal",
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if phase == "may_reveal":
            target_player = continuation.get("target_player")
            if type(target_player) is not str or not target_player:
                raise SemanticChoiceError("Oath of Druids may_reveal completion missing target_player")
            decision = response.get("decision")
            if decision not in OATH_OF_DRUIDS_REVEAL_CHOICES:
                raise SemanticChoiceError(
                    f"Invalid decision {decision!r}; expected one of {OATH_OF_DRUIDS_REVEAL_CHOICES}"
                )
            intent = OathOfDruidsIntent(
                actor=first_player,
                controller=controller,
                first_player=first_player,
                target_player=target_player,
                source_ref=source_ref,
                source_object_id=source_object_id,
                do_reveal=(decision == "reveal"),
                no_target=False,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        raise SemanticChoiceError(f"Unknown Oath of Druids phase: {phase!r}")


P2_B4_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    GwafaHazidBribeChoiceHandler(),
    GwafaHazidRestrictionChoiceHandler(),
    OathOfDruidsChoiceHandler(),
)


# === p2_b5_18_choices ===
def _extract_optional_str(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (*field_names, "value", "choice", "selected", "selected_refs", "target_refs", "refs"):
            if key in response:
                return _extract_optional_str(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, *field_names: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        low = response.strip().lower()
        if low in ("true", "yes", "1", "pay", "teamwork"):
            return True
        if low in ("false", "no", "0", "decline", "skip"):
            return False
    if isinstance(response, Mapping):
        for key in (*field_names, "value", "choice"):
            if key in response:
                return _extract_bool(response[key], *field_names)
    raise SemanticChoiceError(f"Unsupported boolean response: {response!r}")


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (field_name, "tap_refs", "selected_refs", "refs"):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
    return ()


# ---------------------------------------------------------------------------
# 1. Unstable Experiment — target player draws, up to one creature connives
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UnstableExperimentChoiceHandler:
    operation: str = UNSTABLE_EXPERIMENT_OP
    handler_id: str = UNSTABLE_EXPERIMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_draw_optional_connive"
    rule_references: tuple[str, ...] = ("121.1", "608.2c", "701.50a", "701.50b")
    capability_dependencies: tuple[str, ...] = (
        UNSTABLE_EXPERIMENT_CAPABILITY,
        CONNIVE_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_player",
        "target_creature_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_players",
        "legal_creatures",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.zones.graveyard",
        "state.cards.counters",
    )
    replay_fixture: str = "unstable_experiment_draw_connive"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {UNSTABLE_EXPERIMENT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_players = legal_players_for_unstable_experiment(context, actor)
        legal_creatures = legal_creatures_for_unstable_experiment(context, actor)

        raw_creature = effect.get("target_creature_ref")
        target_creature_ref = str(raw_creature) if raw_creature else None
        if target_creature_ref is not None and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {UNSTABLE_EXPERIMENT_NAME}: {target_creature_ref}"
            )
        raw_discard = effect.get("discard_ref")
        discard_ref = str(raw_discard) if raw_discard else None

        if "target_player" in effect:
            raw_player = effect.get("target_player")
            target_player = str(raw_player) if raw_player else None
            if target_player is not None and legal_players and target_player not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal player target for {UNSTABLE_EXPERIMENT_NAME}: {target_player}"
                )
            intent = UnstableExperimentIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=target_player,
                target_creature_ref=target_creature_ref,
                discard_ref=discard_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": UNSTABLE_EXPERIMENT_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "target_creature_ref": target_creature_ref,
                        "discard_ref": discard_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_player",
                    prepend_effects=(),
                ),
            )

        if not legal_players:
            intent = UnstableExperimentIntent(
                actor=actor,
                source_ref=source_ref,
                target_player=None,
                target_creature_ref=target_creature_ref,
                discard_ref=discard_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": UNSTABLE_EXPERIMENT_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_player": None,
                        "target_creature_ref": target_creature_ref,
                        "discard_ref": discard_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_players",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target player to draw a card for {UNSTABLE_EXPERIMENT_NAME}.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": UNSTABLE_EXPERIMENT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_players": legal_players,
                    "legal_creatures": legal_creatures,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": UNSTABLE_EXPERIMENT_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_creature_ref": target_creature_ref,
                    "discard_ref": discard_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {UNSTABLE_EXPERIMENT_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_players = legal_players_for_unstable_experiment(context, actor)
        legal_creatures = legal_creatures_for_unstable_experiment(context, actor)

        target_player = _extract_optional_str(response, "target_player", "player", "seat")
        if target_player is None or (legal_players and target_player not in legal_players):
            raise SemanticChoiceError(
                f"Illegal player target for {UNSTABLE_EXPERIMENT_NAME}: {target_player}"
            )

        if isinstance(response, Mapping) and "target_creature_ref" in response:
            raw_creature = response.get("target_creature_ref")
        else:
            raw_creature = effect.get("target_creature_ref")
        target_creature_ref = str(raw_creature) if raw_creature else None
        if target_creature_ref is not None and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {UNSTABLE_EXPERIMENT_NAME}: {target_creature_ref}"
            )

        discard_ref = (
            str(response["discard_ref"])
            if isinstance(response, Mapping) and response.get("discard_ref")
            else (str(effect["discard_ref"]) if effect.get("discard_ref") else None)
        )
        turn_seq = _current_turn_sequence(context)
        intent = UnstableExperimentIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            discard_ref=discard_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. We Say Thee Nay! — Teamwork 2 declaration
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayTeamworkChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_TEAMWORK_OP
    handler_id: str = WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "cast.teamwork_declaration"
    rule_references: tuple[str, ...] = ("601.2f", "601.2h")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "declared",
        "tap_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.tapped",
    )
    replay_fixture: str = "we_say_thee_nay_teamwork"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (teamwork)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "declared" in effect and effect["declared"] is not None:
            declared = bool(effect["declared"])
            raw_taps = effect.get("tap_refs") or ()
            tap_refs = tuple(str(r) for r in raw_taps if r)
            intent = WeSayTheeNayTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                declared=declared,
                tap_refs=tap_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_TEAMWORK_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "declared": declared,
                        "tap_refs": tap_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_teamwork_declaration",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Declare Teamwork {WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD} for "
                f"{WE_SAY_THEE_NAY_NAME}?"
            ),
            choice=ScalarChoice(
                field_name="declared",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "threshold": WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_TEAMWORK_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (teamwork)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        declared = _extract_bool(response, "declared", "used_teamwork")
        tap_refs = _extract_ref_tuple(response, "tap_refs") if declared else ()
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayTeamworkIntent(
            actor=actor,
            source_ref=source_ref,
            declared=declared,
            tap_refs=tap_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. We Say Thee Nay! — counter target spell unless controller pays {2} / {4}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_OP
    handler_id: str = WE_SAY_THEE_NAY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_unless_pay_teamwork"
    rule_references: tuple[str, ...] = ("115.1", "608.2", "701.5a")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_spell_ref",
        "used_teamwork",
        "tax_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_spells",
        "used_teamwork",
        "tax",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.mana_pool",
    )
    replay_fixture: str = "we_say_thee_nay_counter"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        used_teamwork = bool(effect.get("used_teamwork", False))
        raw_paid = effect.get("tax_paid")
        tax_paid = bool(raw_paid) if raw_paid is not None else None
        legal_spells = legal_target_spells_on_stack(context, exclude_source_ref=source_ref)

        if "target_spell_ref" in effect:
            raw_target = effect.get("target_spell_ref")
            target_spell_ref = str(raw_target) if raw_target else None
            if target_spell_ref is not None and legal_spells and target_spell_ref not in legal_spells:
                raise SemanticChoiceError(
                    f"Illegal spell target for {WE_SAY_THEE_NAY_NAME}: {target_spell_ref}"
                )
            intent = WeSayTheeNayIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=target_spell_ref,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": target_spell_ref,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_spell_target",
                    prepend_effects=(),
                ),
            )

        if not legal_spells:
            intent = WeSayTheeNayIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=None,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": None,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_spell_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target spell for {WE_SAY_THEE_NAY_NAME}.",
            choice=ObjectChoice(
                field_name="target_spell_ref",
                legal_refs=legal_spells,
                zones=("stack",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_spells": legal_spells,
                    "used_teamwork": used_teamwork,
                    "tax": we_say_thee_nay_tax(used_teamwork),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "used_teamwork": used_teamwork,
                    "tax_paid": tax_paid,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_spells = legal_target_spells_on_stack(context, exclude_source_ref=source_ref)
        target_spell_ref = _extract_optional_str(response, "target_spell_ref", "target_ref")
        if target_spell_ref is None or (legal_spells and target_spell_ref not in legal_spells):
            raise SemanticChoiceError(
                f"Illegal spell target for {WE_SAY_THEE_NAY_NAME}: {target_spell_ref}"
            )
        used_teamwork = bool(
            response.get("used_teamwork")
            if isinstance(response, Mapping) and "used_teamwork" in response
            else effect.get("used_teamwork", False)
        )
        raw_paid = (
            response.get("tax_paid")
            if isinstance(response, Mapping) and "tax_paid" in response
            else effect.get("tax_paid")
        )
        tax_paid = bool(raw_paid) if raw_paid is not None else None
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayIntent(
            actor=actor,
            source_ref=source_ref,
            target_spell_ref=target_spell_ref,
            used_teamwork=used_teamwork,
            tax_paid=tax_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. We Say Thee Nay! — target spell controller optional tax payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WeSayTheeNayTaxChoiceHandler:
    operation: str = WE_SAY_THEE_NAY_TAX_OP
    handler_id: str = WE_SAY_THEE_NAY_TAX_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_unless_pay_decision"
    rule_references: tuple[str, ...] = ("608.2", "701.5a")
    capability_dependencies: tuple[str, ...] = (WE_SAY_THEE_NAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_18_version",
        "_actor",
        "_source_ref",
        "target_spell_ref",
        "used_teamwork",
        "tax_paid",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_spell_ref",
        "tax",
        "used_teamwork",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.mana_pool",
    )
    replay_fixture: str = "we_say_thee_nay_tax_decision"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (tax)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_spell_ref = str(effect.get("target_spell_ref") or "") or None
        used_teamwork = bool(effect.get("used_teamwork", False))
        tax = we_say_thee_nay_tax(used_teamwork)
        turn_seq = _current_turn_sequence(context)

        if "tax_paid" in effect and effect["tax_paid"] is not None:
            tax_paid = bool(effect["tax_paid"])
            intent = WeSayTheeNayTaxIntent(
                actor=actor,
                source_ref=source_ref,
                target_spell_ref=target_spell_ref,
                used_teamwork=used_teamwork,
                tax_paid=tax_paid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WE_SAY_THEE_NAY_TAX_OP,
                        "p2_b5_18_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_spell_ref": target_spell_ref,
                        "used_teamwork": used_teamwork,
                        "tax_paid": tax_paid,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_tax_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay {{{tax}}} to prevent {WE_SAY_THEE_NAY_NAME} from countering your spell?",
            choice=ScalarChoice(
                field_name="tax_paid",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": WE_SAY_THEE_NAY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_spell_ref": target_spell_ref,
                    "tax": tax,
                    "used_teamwork": used_teamwork,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WE_SAY_THEE_NAY_TAX_OP,
                    "p2_b5_18_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_spell_ref": target_spell_ref,
                    "used_teamwork": used_teamwork,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_18_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_18_version for {WE_SAY_THEE_NAY_NAME} (tax)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_spell_ref = str(effect.get("target_spell_ref") or "") or None
        used_teamwork = bool(effect.get("used_teamwork", False))
        tax_paid = _extract_bool(response, "tax_paid", "paid")
        turn_seq = _current_turn_sequence(context)
        intent = WeSayTheeNayTaxIntent(
            actor=actor,
            source_ref=source_ref,
            target_spell_ref=target_spell_ref,
            used_teamwork=used_teamwork,
            tax_paid=tax_paid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_18_CHOICE_HANDLERS = (
    UnstableExperimentChoiceHandler(),
    WeSayTheeNayTeamworkChoiceHandler(),
    WeSayTheeNayChoiceHandler(),
    WeSayTheeNayTaxChoiceHandler(),
)


__all__ = [
    "BiggerOnTheInsideColorChoiceHandler",
    "OverencumberedCombatTaxChoiceHandler",
    "P2_B1_16_CHOICE_HANDLERS",
]
