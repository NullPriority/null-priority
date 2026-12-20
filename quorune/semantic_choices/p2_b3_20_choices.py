"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-80``
(``p2-b3-20``).

1. ``BrimazIncubateChoiceHandler`` — Auto-continues with ``BrimazIncubateIntent``
   delegating to canonical ``IncubateIntent`` / ``execute_incubate_intent`` with
   X equal to the cast spell's mana value.
2. ``BrimazProliferateChoiceHandler`` — Proliferates controller's chosen
   permanents that have counters (CR 701.27a). When no eligible permanents have
   counters, auto-continues with no proliferate subjects.
3. ``DromokasCommandChoiceHandler`` — Resolves Dromoka's Command's chosen two
   distinct modes in canonical printed order (CR 608.2c / 700.2). If the
   sacrifice-enchantment mode is chosen and the target player controls multiple
   sacrificable enchantments without a pre-selected choice, asks that target
   player (private to their seat) to choose which enchantment to sacrifice.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_20_runtime import (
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

__all__ = [
    "BrimazIncubateChoiceHandler",
    "BrimazProliferateChoiceHandler",
    "DromokasCommandChoiceHandler",
    "DromokasCommandModeDescriptorChoiceHandler",
    "P2_B3_20_CHOICE_HANDLERS",
]
