"""Consolidated P2 Stage B choices module: modal_spells_01_choices.

Bundles: p2_b3_20_choices, p2_b5_40_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_spells_brimaz_dromoka_runtime import (
    BRIMAZ_INCUBATE_CAPABILITY,
    BRIMAZ_INCUBATE_HANDLER_ID,
    BRIMAZ_INCUBATE_OP,
    BRIMAZ_NAME,
    BRIMAZ_PROLIFERATE_CAPABILITY,
    BRIMAZ_PROLIFERATE_HANDLER_ID,
    BRIMAZ_PROLIFERATE_OP,
    BrimazIncubateIntent,
    BrimazProliferateIntent,
    DROMOKAS_COMMAND_CAPABILITY,
    DROMOKAS_COMMAND_HANDLER_ID,
    DROMOKAS_COMMAND_MODAL_OP,
    DROMOKAS_COMMAND_MODE_COUNTER_OP,
    DROMOKAS_COMMAND_MODE_FIGHT_OP,
    DROMOKAS_COMMAND_MODE_PREVENT_OP,
    DROMOKAS_COMMAND_MODE_SACRIFICE_OP,
    DROMOKAS_COMMAND_NAME,
    DROMOKAS_MODE_ORDER,
    DROMOKAS_MODE_SACRIFICE,
    DromokasCommandIntent,
    is_enchantment_permanent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.modal_spells_manhole_mikey_runtime import (
    MANHOLE_MISSILE_CAPABILITY,
    MANHOLE_MISSILE_DAMAGE,
    MANHOLE_MISSILE_HANDLER_ID,
    MANHOLE_MISSILE_NAME,
    MANHOLE_MISSILE_OP,
    MANHOLE_MISSILE_TUCK_HANDLER_ID,
    MANHOLE_MISSILE_TUCK_OP,
    MIKEY_MONA_ALL_MODES,
    MIKEY_MONA_CAPABILITY,
    MIKEY_MONA_COUNTER_COUNT,
    MIKEY_MONA_COUNTERS_HANDLER_ID,
    MIKEY_MONA_COUNTERS_OP,
    MIKEY_MONA_COUNTERS_PICK_HANDLER_ID,
    MIKEY_MONA_COUNTERS_PICK_OP,
    MIKEY_MONA_ETB_HANDLER_ID,
    MIKEY_MONA_ETB_OP,
    MIKEY_MONA_MODE_BOTH,
    MIKEY_MONA_MODE_COUNTERS,
    MIKEY_MONA_MODE_REGROW,
    MIKEY_MONA_NAME,
    MIKEY_MONA_REGROW_HANDLER_ID,
    MIKEY_MONA_REGROW_OP,
    MIKEY_MONA_REGROW_PICK_HANDLER_ID,
    MIKEY_MONA_REGROW_PICK_OP,
    MIKEY_MONA_SINGLE_MODES,
    ManholeMissileDamageIntent,
    ManholeMissileTuckDrawIntent,
    MikeyMonaCountersIntent,
    MikeyMonaRegrowIntent,
    _current_turn_sequence,
    legal_creatures_controlled_by,
    legal_creatures_on_battlefield,
    legal_graveyard_creature_or_land_refs,
    legal_hand_card_refs,
    legal_in_game_players,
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


# === p2_b3_20_choices ===
def _eligible_counter_permanents(query: Any) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "phased_out", False):
            continue
        counters = getattr(row, "counters", None) or {}
        if any(int(v) > 0 for v in counters.values()):
            refs.append(str(row.ref))
    return tuple(sorted(refs))


def _sacrificable_enchantment_refs(query: Any, seat: str) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "phased_out", False):
            continue
        if getattr(row, "controller", None) != seat:
            continue
        if is_enchantment_permanent(row):
            refs.append(str(row.ref))
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# 1. Brimaz, Blight of Oreskos — incubate X
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BrimazIncubateChoiceHandler:
    operation: str = BRIMAZ_INCUBATE_OP
    handler_id: str = BRIMAZ_INCUBATE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.incubate"
    rule_references: tuple[str, ...] = ("122.1", "202.3", "603.2", "701.53a")
    capability_dependencies: tuple[str, ...] = (BRIMAZ_INCUBATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_20_version",
        "_actor",
        "_source_ref",
        "_mana_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("execute_incubate_intent",)
    replay_fixture: str = "tests.test_p2_sb_80.P2Sb80BrimazTests.test_brimaz_incubates_mana_value_for_phyrexian_and_artifact_creature_p2_sb_80"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_80",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_20_version") != 1:
            raise SemanticChoiceError("Brimaz incubate effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Brimaz incubate requires a valid actor")
        amount = max(0, int(effect.get("_mana_value", 0) or 0))
        source_ref = str(effect.get("_source_ref") or BRIMAZ_NAME)
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                BrimazIncubateIntent(
                    actor=actor,
                    amount=amount,
                    source_ref=source_ref,
                    reason=BRIMAZ_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{BRIMAZ_NAME}: incubate {amount}.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Brimaz incubate auto-continues and takes no selection")


# ---------------------------------------------------------------------------
# 2. Brimaz, Blight of Oreskos — end step proliferate
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BrimazProliferateChoiceHandler:
    operation: str = BRIMAZ_PROLIFERATE_OP
    handler_id: str = BRIMAZ_PROLIFERATE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.proliferate"
    rule_references: tuple[str, ...] = ("603.4", "700.4", "701.27a")
    capability_dependencies: tuple[str, ...] = (BRIMAZ_PROLIFERATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_20_version",
        "_actor",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "optional")
    mutation_path: tuple[str, ...] = ("proliferate_counters",)
    replay_fixture: str = "tests.test_p2_sb_80.P2Sb80BrimazTests.test_brimaz_end_step_proliferate_when_phyrexian_died_p2_sb_80"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_80",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_20_version") != 1:
            raise SemanticChoiceError("Brimaz proliferate effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Brimaz proliferate requires a valid actor")
        candidates = _eligible_counter_permanents(context.query)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    BrimazProliferateIntent(actor=actor, reason=BRIMAZ_NAME),
                ),
                auto_continue=AutoContinue(
                    reason="No permanents with counters to proliferate.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BRIMAZ_NAME}: Choose any number of permanents with counters to proliferate.",
                choice=ObjectChoice(
                    "permanents",
                    candidates,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(candidates),
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BRIMAZ_NAME,
                        "optional": True,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_candidates": candidates,
                }
            ),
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
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b3_20_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, (tuple, list))
        ):
            raise SemanticChoiceError("Brimaz proliferate continuation is invalid")
        allowed = set(str(r) for r in candidates)
        raw_selected = response.get("permanents", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Brimaz proliferate expects a sequence of permanent refs")
        chosen: list[str] = []
        for ref in raw_selected:
            if type(ref) is not str or ref not in allowed:
                raise SemanticChoiceError(f"Permanent {ref!r} is not eligible to proliferate")
            if ref not in chosen:
                chosen.append(ref)
        return SemanticChoiceCompletion(
            intents=(
                BrimazProliferateIntent(
                    actor=actor,
                    permanent_refs=tuple(chosen),
                    reason=BRIMAZ_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 3. Dromoka's Command — choose two modes
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DromokasCommandChoiceHandler:
    operation: str = DROMOKAS_COMMAND_MODAL_OP
    handler_id: str = DROMOKAS_COMMAND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_choose_two"
    rule_references: tuple[str, ...] = ("608.2c", "615.1", "700.2", "701.12", "701.17a")
    capability_dependencies: tuple[str, ...] = (DROMOKAS_COMMAND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_20_version",
        "_actor",
        "_source_object_id",
        "_modes",
        "_prevent_spell_stack_id",
        "_sacrifice_player",
        "_sacrifice_enchantment_ref",
        "_counter_creature_ref",
        "_fight_own_creature_ref",
        "_fight_opposing_creature_ref",
        "_enchantment_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "modes")
    mutation_path: tuple[str, ...] = (
        "append_damage_prevention_shield",
        "move_object_intent",
        "add_counter",
        "fight_damage",
    )
    replay_fixture: str = "tests.test_p2_sb_80.P2Sb80DromokasCommandTests.test_dromokas_command_counter_then_fight_order_p2_sb_80"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_80",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_20_version") != 1:
            raise SemanticChoiceError("Dromoka's Command effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Dromoka's Command requires a valid actor")
        raw_modes = tuple(str(m) for m in (effect.get("_modes") or ()))
        if len(raw_modes) != 2 or len(set(raw_modes)) != 2 or any(m not in DROMOKAS_MODE_ORDER for m in raw_modes):
            raise SemanticChoiceError(
                f"Dromoka's Command requires exactly two distinct modes from {DROMOKAS_MODE_ORDER}, got {raw_modes!r}"
            )
        ordered_modes = tuple(m for m in DROMOKAS_MODE_ORDER if m in raw_modes)

        sacrifice_player = effect.get("_sacrifice_player")
        sacrifice_ench_ref = effect.get("_sacrifice_enchantment_ref")
        if (
            DROMOKAS_MODE_SACRIFICE in ordered_modes
            and sacrifice_player
            and not sacrifice_ench_ref
        ):
            candidates = _sacrificable_enchantment_refs(context.query, str(sacrifice_player))
            if len(candidates) > 1:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=f"{DROMOKAS_COMMAND_NAME}: Choose an enchantment you control to sacrifice.",
                        choice=ObjectChoice(
                            "enchantment",
                            candidates,
                            ("battlefield",),
                            minimum=1,
                            maximum=1,
                            optional=False,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": DROMOKAS_COMMAND_NAME,
                                "modes": ordered_modes,
                            }
                        ),
                    ),
                    continuation_effect=FrozenMap(
                        {
                            **dict(effect),
                            "_actor": actor,
                            "_modes": ordered_modes,
                            "_enchantment_candidates": candidates,
                        }
                    ),
                )
            if len(candidates) == 1:
                sacrifice_ench_ref = candidates[0]

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                DromokasCommandIntent(
                    actor=actor,
                    modes=ordered_modes,
                    prevent_spell_stack_id=effect.get("_prevent_spell_stack_id"),
                    sacrifice_player=sacrifice_player,
                    sacrifice_enchantment_ref=sacrifice_ench_ref,
                    counter_creature_ref=effect.get("_counter_creature_ref"),
                    fight_own_creature_ref=effect.get("_fight_own_creature_ref"),
                    fight_opposing_creature_ref=effect.get("_fight_opposing_creature_ref"),
                    source_object_id=effect.get("_source_object_id"),
                    reason=DROMOKAS_COMMAND_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{DROMOKAS_COMMAND_NAME}: resolving modes {', '.join(ordered_modes)}.",
            ),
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
        raw_modes = tuple(str(m) for m in (effect.get("_modes") or ()))
        candidates = effect.get("_enchantment_candidates")
        if (
            effect.get("p2_b3_20_version") != 1
            or type(actor) is not str
            or not actor
            or len(raw_modes) != 2
            or not isinstance(candidates, (tuple, list))
        ):
            raise SemanticChoiceError("Dromoka's Command continuation is invalid")
        selected = response.get("enchantment", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Must choose exactly one enchantment to sacrifice")
        ref = selected[0]
        if type(ref) is not str or ref not in set(candidates):
            raise SemanticChoiceError(f"Enchantment {ref!r} is not a valid sacrifice choice")
        ordered_modes = tuple(m for m in DROMOKAS_MODE_ORDER if m in raw_modes)
        return SemanticChoiceCompletion(
            intents=(
                DromokasCommandIntent(
                    actor=actor,
                    modes=ordered_modes,
                    prevent_spell_stack_id=effect.get("_prevent_spell_stack_id"),
                    sacrifice_player=effect.get("_sacrifice_player"),
                    sacrifice_enchantment_ref=ref,
                    counter_creature_ref=effect.get("_counter_creature_ref"),
                    fight_own_creature_ref=effect.get("_fight_own_creature_ref"),
                    fight_opposing_creature_ref=effect.get("_fight_opposing_creature_ref"),
                    source_object_id=effect.get("_source_object_id"),
                    reason=DROMOKAS_COMMAND_NAME,
                ),
            )
        )


@dataclass(frozen=True, slots=True)
class DromokasCommandModeDescriptorChoiceHandler:
    operation: str = DROMOKAS_COMMAND_MODE_PREVENT_OP
    handler_id: str = "choice.p2_b3_20.dromokas_command_mode_prevent.v1"
    schema_version: int = 1
    family: str = "spell.modal_mode_descriptor"
    rule_references: tuple[str, ...] = ("700.2",)
    capability_dependencies: tuple[str, ...] = (DROMOKAS_COMMAND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("op", "p2_b3_20_version")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "tests.test_p2_sb_80.P2Sb80DromokasCommandTests.test_dromokas_command_counter_then_fight_order_p2_sb_80"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_80",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b3_20_version") != 1:
            raise SemanticChoiceError("Dromoka's Command mode descriptor version is invalid")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(),
            auto_continue=AutoContinue(
                reason=f"{DROMOKAS_COMMAND_NAME}: mode descriptor executed via modal handler.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Dromoka's Command mode descriptor takes no selection")


P2_B3_20_CHOICE_HANDLERS: tuple[Any, ...] = (
    BrimazIncubateChoiceHandler(),
    BrimazProliferateChoiceHandler(),
    DromokasCommandChoiceHandler(),
    DromokasCommandModeDescriptorChoiceHandler(
        operation=DROMOKAS_COMMAND_MODE_PREVENT_OP,
        handler_id="choice.p2_b3_20.dromokas_command_mode_prevent.v1",
    ),
    DromokasCommandModeDescriptorChoiceHandler(
        operation=DROMOKAS_COMMAND_MODE_SACRIFICE_OP,
        handler_id="choice.p2_b3_20.dromokas_command_mode_sacrifice.v1",
    ),
    DromokasCommandModeDescriptorChoiceHandler(
        operation=DROMOKAS_COMMAND_MODE_COUNTER_OP,
        handler_id="choice.p2_b3_20.dromokas_command_mode_counter.v1",
    ),
    DromokasCommandModeDescriptorChoiceHandler(
        operation=DROMOKAS_COMMAND_MODE_FIGHT_OP,
        handler_id="choice.p2_b3_20.dromokas_command_mode_fight.v1",
    ),
)


# === p2_b5_40_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        if len(response) == 0:
            return ""
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "card_ref",
            "creature_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_optional_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
    if isinstance(response, Mapping):
        if response.get("decline"):
            return ""
        for key in (field_name, "card_ref", "object_ref", "selected_ref", "selected_refs", "refs"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported optional-ref response: {type(response).__name__}")


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "option", "target_player"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(f"Unsupported scalar choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Manhole Missile — 3 damage to target creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManholeMissileChoiceHandler:
    operation: str = MANHOLE_MISSILE_OP
    handler_id: str = MANHOLE_MISSILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_optional_tuck_draw"
    rule_references: tuple[str, ...] = ("120.3", "121.1", "608.2", "608.2b", "701.8")
    capability_dependencies: tuple[str, ...] = (MANHOLE_MISSILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "damage",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
    )
    replay_fixture: str = "manhole_missile_damage"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        damage = int(effect.get("damage", MANHOLE_MISSILE_DAMAGE))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        continuation = FrozenMap(
            {
                "op": MANHOLE_MISSILE_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "damage": damage,
                "turn_sequence": turn_seq,
            }
        )

        if not legal:
            intent = ManholeMissileDamageIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                damage=damage,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {MANHOLE_MISSILE_NAME} ({damage} damage).",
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
                    "card_name": MANHOLE_MISSILE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "damage": damage,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        damage = int(effect.get("damage", MANHOLE_MISSILE_DAMAGE))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_on_battlefield(context)
        )

        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal:
            raise SemanticChoiceError(f"{MANHOLE_MISSILE_NAME}: illegal target creature {target_ref!r}")

        intent = ManholeMissileDamageIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            damage=damage,
            turn_sequence=turn_seq,
        )
        followup = FrozenMap(
            {
                "op": MANHOLE_MISSILE_TUCK_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 2. Manhole Missile — optional tuck card from hand to bottom, then draw 1
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManholeMissileTuckChoiceHandler:
    operation: str = MANHOLE_MISSILE_TUCK_OP
    handler_id: str = MANHOLE_MISSILE_TUCK_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_optional_tuck_draw"
    rule_references: tuple[str, ...] = ("121.1", "608.2", "608.2b", "701.8")
    capability_dependencies: tuple[str, ...] = (MANHOLE_MISSILE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.hand", "players.zones.library")
    replay_fixture: str = "manhole_missile_tuck_draw"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        if effect.get("damage_fizzled"):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="target_fizzled_skip_tuck_draw",
                    prepend_effects=(),
                ),
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason="no_card_in_hand_to_tuck",
                    prepend_effects=(),
                ),
            )

        continuation = FrozenMap(
            {
                "op": MANHOLE_MISSILE_TUCK_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "target_ref": target_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MANHOLE_MISSILE_NAME}: you may put a card from your hand on the bottom of your library. If you do, draw a card.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("hand",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MANHOLE_MISSILE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "optional": True,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MANHOLE_MISSILE_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_hand_refs")
            if "legal_hand_refs" in effect
            else legal_hand_card_refs(context, actor)
        )

        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref and card_ref not in legal:
            raise SemanticChoiceError(f"{MANHOLE_MISSILE_NAME}: illegal hand card {card_ref!r}")
        intent = ManholeMissileTuckDrawIntent(
            source_ref=source_ref,
            controller=actor,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Mikey & Mona, Mutant Sitters — ETB modal choice (one or both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaEtbChoiceHandler:
    operation: str = MIKEY_MONA_ETB_OP
    handler_id: str = MIKEY_MONA_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("603.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_etb_modal"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context)
        )
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_in_game_players", prepend_effects=()),
            )
        modes = MIKEY_MONA_ALL_MODES if len(players) >= 2 else MIKEY_MONA_SINGLE_MODES
        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_ETB_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose one or both modes (each mode must target a different player).",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": modes,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context)
        )
        allowed = MIKEY_MONA_ALL_MODES if len(players) >= 2 else MIKEY_MONA_SINGLE_MODES
        mode = _extract_scalar_value(response, "mode")
        if mode not in allowed:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: invalid mode {mode!r}")

        if mode == MIKEY_MONA_MODE_COUNTERS:
            followup = FrozenMap(
                {
                    "op": MIKEY_MONA_COUNTERS_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "counter_count": MIKEY_MONA_COUNTER_COUNT,
                    "excluded_players": (),
                    "chain_regrow": False,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        if mode == MIKEY_MONA_MODE_REGROW:
            followup = FrozenMap(
                {
                    "op": MIKEY_MONA_REGROW_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_players": (),
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))

        # mode == "both": chain regrow AFTER counters target player is chosen so
        # the second mode explicitly excludes the first mode's target player.
        followup = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "counter_count": MIKEY_MONA_COUNTER_COUNT,
                "excluded_players": (),
                "chain_regrow": True,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 4. Mikey & Mona mode 1 — choose target player, then they pick a creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaCountersChoiceHandler:
    operation: str = MIKEY_MONA_COUNTERS_OP
    handler_id: str = MIKEY_MONA_COUNTERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "counter_count",
        "excluded_players",
        "chain_regrow",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_counters_player"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        chain_regrow = bool(effect.get("chain_regrow", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_legal_target_player", prepend_effects=()),
            )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "counter_count": counter_count,
                "excluded_players": excluded,
                "chain_regrow": chain_regrow,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose target player to put two +1/+1 counters on a creature they control.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_COUNTERS,
                    "source_ref": source_ref,
                    "controller": actor,
                    "excluded_players": excluded,
                    "legal_players": legal_players,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        chain_regrow = bool(effect.get("chain_regrow", False))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal_players:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal target player {target_player!r}")

        pick_effect = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": actor,
                "target_player": target_player,
                "counter_count": counter_count,
                "turn_sequence": turn_seq,
            }
        )
        followups: list[FrozenMap] = [pick_effect]
        if chain_regrow:
            regrow_effect = FrozenMap(
                {
                    "op": MIKEY_MONA_REGROW_OP,
                    "p2_b5_40_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "excluded_players": tuple(sorted({*excluded, target_player})),
                    "turn_sequence": turn_seq,
                }
            )
            followups.append(regrow_effect)
        return SemanticChoiceCompletion(intents=(), prepend_effects=tuple(followups))


@dataclass(frozen=True, slots=True)
class MikeyMonaCountersPickChoiceHandler:
    operation: str = MIKEY_MONA_COUNTERS_PICK_OP
    handler_id: str = MIKEY_MONA_COUNTERS_PICK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("122.1a", "608.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "controller",
        "target_player",
        "counter_count",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "mikey_mona_counters_pick"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_controlled_by(context, target_player)
        )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_COUNTERS_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": controller,
                "target_player": target_player,
                "counter_count": counter_count,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            intent = MikeyMonaCountersIntent(
                source_ref=source_ref,
                controller=controller,
                target_player=target_player,
                creature_ref="",
                counter_count=counter_count,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="target_player_controls_no_creatures",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: {target_player}, choose a creature you control to put two +1/+1 counters on it.",
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_COUNTERS,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_player": target_player,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        counter_count = int(effect.get("counter_count", MIKEY_MONA_COUNTER_COUNT))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_creature_refs")
            if "legal_creature_refs" in effect
            else legal_creatures_controlled_by(context, target_player)
        )

        creature_ref = _extract_single_ref(response, "creature_ref")
        if creature_ref not in legal:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal creature {creature_ref!r} for {target_player}")
        intent = MikeyMonaCountersIntent(
            source_ref=source_ref,
            controller=controller,
            target_player=target_player,
            creature_ref=creature_ref,
            counter_count=counter_count,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 5. Mikey & Mona mode 2 — choose target player, then they regrow a creature/land
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MikeyMonaRegrowChoiceHandler:
    operation: str = MIKEY_MONA_REGROW_OP
    handler_id: str = MIKEY_MONA_REGROW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "700.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "excluded_players",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players",)
    replay_fixture: str = "mikey_mona_regrow_player"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = tuple(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(reason="no_legal_target_player", prepend_effects=()),
            )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_OP,
                "p2_b5_40_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "excluded_players": excluded,
                "turn_sequence": turn_seq,
            }
        )
        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: choose target player to return a creature or land card from their graveyard to their hand.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_REGROW,
                    "source_ref": source_ref,
                    "controller": actor,
                    "excluded_players": excluded,
                    "legal_players": legal_players,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        excluded = tuple(str(s) for s in (effect.get("excluded_players") or ()) if s)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal_players = set(
            effect.get("legal_players")
            if "legal_players" in effect
            else legal_in_game_players(context, excluded)
        )

        target_player = _extract_scalar_value(response, "target_player")
        if target_player not in legal_players:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal target player {target_player!r}")

        pick_effect = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": actor,
                "target_player": target_player,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(pick_effect,))


@dataclass(frozen=True, slots=True)
class MikeyMonaRegrowPickChoiceHandler:
    operation: str = MIKEY_MONA_REGROW_PICK_OP
    handler_id: str = MIKEY_MONA_REGROW_PICK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.modal_different_players"
    rule_references: tuple[str, ...] = ("400.7", "608.2")
    capability_dependencies: tuple[str, ...] = (MIKEY_MONA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_40_version",
        "_actor",
        "_source_ref",
        "controller",
        "target_player",
        "turn_sequence",
    )
    reads_paths: tuple[str, ...] = ("players.zones.graveyard", "players.zones.hand")
    replay_fixture: str = "mikey_mona_regrow_pick"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = tuple(
            effect.get("legal_graveyard_refs")
            if "legal_graveyard_refs" in effect
            else legal_graveyard_creature_or_land_refs(context, target_player)
        )

        continuation = FrozenMap(
            {
                "op": MIKEY_MONA_REGROW_PICK_OP,
                "p2_b5_40_version": 1,
                "_actor": target_player,
                "_source_ref": source_ref,
                "controller": controller,
                "target_player": target_player,
                "turn_sequence": turn_seq,
            }
        )
        if not legal:
            intent = MikeyMonaRegrowIntent(
                source_ref=source_ref,
                controller=controller,
                target_player=target_player,
                card_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="target_player_no_creature_or_land_in_graveyard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{MIKEY_MONA_NAME}: {target_player}, choose a creature or land card from your graveyard to return to your hand.",
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MIKEY_MONA_NAME,
                    "mode": MIKEY_MONA_MODE_REGROW,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_player": target_player,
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
        if effect.get("p2_b5_40_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_40_version for {MIKEY_MONA_NAME}")
        controller = str(effect.get("controller") or effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("target_player") or effect.get("_actor") or controller)
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        legal = set(
            effect.get("legal_graveyard_refs")
            if "legal_graveyard_refs" in effect
            else legal_graveyard_creature_or_land_refs(context, target_player)
        )

        card_ref = _extract_single_ref(response, "card_ref")
        if card_ref not in legal:
            raise SemanticChoiceError(f"{MIKEY_MONA_NAME}: illegal graveyard card {card_ref!r} for {target_player}")
        intent = MikeyMonaRegrowIntent(
            source_ref=source_ref,
            controller=controller,
            target_player=target_player,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_40_CHOICE_HANDLERS = (
    ManholeMissileChoiceHandler(),
    ManholeMissileTuckChoiceHandler(),
    MikeyMonaEtbChoiceHandler(),
    MikeyMonaCountersChoiceHandler(),
    MikeyMonaCountersPickChoiceHandler(),
    MikeyMonaRegrowChoiceHandler(),
    MikeyMonaRegrowPickChoiceHandler(),
)


__all__ = [
    "BrimazIncubateChoiceHandler",
    "BrimazProliferateChoiceHandler",
    "DromokasCommandChoiceHandler",
    "DromokasCommandModeDescriptorChoiceHandler",
    "P2_B3_20_CHOICE_HANDLERS",
]
