"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-128``
(``p2-b4-08``).

1. ``DarkSalvationChoiceHandler`` — Prompts controller via ``ScalarChoice`` for
   target player (if not pre-bound), then via optional ``ObjectChoice`` for up
   to one target creature (auto-skipping if no creatures are on the
   battlefield), then emits ``DarkSalvationIntent``.
2. ``EmptyTheLaboratoryChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose X Zombies to sacrifice (auto-continuing with all controlled
   Zombies if ``X >= len(zombies)``, or empty if ``X == 0``), then emits
   ``EmptyTheLaboratoryIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_08_runtime import (
    DARK_SALVATION_CAPABILITY,
    DARK_SALVATION_HANDLER_ID,
    DARK_SALVATION_NAME,
    DARK_SALVATION_OP,
    EMPTY_THE_LABORATORY_CAPABILITY,
    EMPTY_THE_LABORATORY_HANDLER_ID,
    EMPTY_THE_LABORATORY_NAME,
    EMPTY_THE_LABORATORY_OP,
    DarkSalvationIntent,
    EmptyTheLaboratoryIntent,
    controlled_zombies,
    legal_battlefield_creatures,
    legal_players,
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
# 1. Dark Salvation — target player + up to one target creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DarkSalvationChoiceHandler:
    operation: str = DARK_SALVATION_OP
    handler_id: str = DARK_SALVATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.create_tokens_and_debuff_each_subtype"
    rule_references: tuple[str, ...] = ("107.3", "111.1", "608.2c", "613.4c")
    capability_dependencies: tuple[str, ...] = (DARK_SALVATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_08_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_target_player",
        "_target_creature_ref",
        "_target_creature_chosen",
        "_stage",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        return {
            "op": DARK_SALVATION_OP,
            "p2_b4_08_version": int(effect.get("p2_b4_08_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_x_value": int(effect.get("_x_value", 0) or 0),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("_target_player") or "")
        creature_chosen = bool(effect.get("_target_creature_chosen", False))
        players = legal_players(query)

        if not target_player:
            if not players:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="dark_salvation_no_players"),
                    continuation_effect=None,
                )
            base = self._base_effect(effect, context)
            base["_stage"] = "choose_player"
            request = SemanticChoiceRequest(
                prompt=f"{DARK_SALVATION_NAME}: Choose target player to create {base['_x_value']} 2/2 black Zombie token(s).",
                choice=ScalarChoice(
                    field_name="target_player",
                    legal_values=players,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DARK_SALVATION_NAME,
                        "actor": actor,
                        "stage": "choose_player",
                        "x_value": base["_x_value"],
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        if not creature_chosen:
            creatures = legal_battlefield_creatures(query)
            if not creatures:
                next_eff = self._base_effect(effect, context)
                next_eff["_target_player"] = target_player
                next_eff["_target_creature_ref"] = ""
                next_eff["_target_creature_chosen"] = True
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="dark_salvation_no_creatures",
                        prepend_effects=(FrozenMap(next_eff),),
                    ),
                    continuation_effect=None,
                )
            base = self._base_effect(effect, context)
            base["_target_player"] = target_player
            base["_stage"] = "choose_creature"
            legal_refs = tuple(c.ref for c in creatures)
            request = SemanticChoiceRequest(
                prompt=f"{DARK_SALVATION_NAME}: Choose up to one target creature to get -1/-1 for each Zombie {target_player} controls.",
                choice=ObjectChoice(
                    field_name="target_creature",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=0,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DARK_SALVATION_NAME,
                        "actor": actor,
                        "stage": "choose_creature",
                        "target_player": target_player,
                        "x_value": base["_x_value"],
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="dark_salvation_ready"),
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        stage = str(effect.get("_stage") or "")
        base = self._base_effect(effect, context)

        if stage == "choose_player":
            target_player = str(response.get("target_player") or "")
            if target_player not in legal_players(query):
                raise SemanticChoiceError(f"Illegal target player for {DARK_SALVATION_NAME}: {target_player!r}")
            base["_target_player"] = target_player
            base["_target_creature_chosen"] = False
            base["_target_creature_ref"] = ""
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(base),),
            )

        if stage == "choose_creature":
            target_player = str(effect.get("_target_player") or "")
            raw_sel = response.get("target_creature", ())
            if isinstance(raw_sel, str):
                selected = (raw_sel,) if raw_sel else ()
            elif isinstance(raw_sel, (list, tuple)):
                selected = tuple(str(r) for r in raw_sel if r)
            else:
                selected = ()
            if len(selected) > 1:
                raise SemanticChoiceError(f"{DARK_SALVATION_NAME}: at most one target creature may be chosen")
            if selected:
                legal_refs = {c.ref for c in legal_battlefield_creatures(query)}
                if selected[0] not in legal_refs:
                    raise SemanticChoiceError(
                        f"Illegal target creature for {DARK_SALVATION_NAME}: {selected[0]!r}"
                    )
            base["_target_player"] = target_player
            base["_target_creature_ref"] = selected[0] if selected else ""
            base["_target_creature_chosen"] = True
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(base),),
            )

        raise SemanticChoiceError(f"Unknown {DARK_SALVATION_NAME} choice stage: {stage!r}")

    def build_intent(self, context: Any, effect: Mapping[str, Any], query: Any) -> DarkSalvationIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        return DarkSalvationIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            target_player=str(effect.get("_target_player") or ""),
            target_creature_ref=str(effect.get("_target_creature_ref") or ""),
            x_value=int(effect.get("_x_value", 0) or 0),
            reason=DARK_SALVATION_NAME,
        )


# ---------------------------------------------------------------------------
# 2. Empty the Laboratory — sacrifice X Zombies, reveal that many
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EmptyTheLaboratoryChoiceHandler:
    operation: str = EMPTY_THE_LABORATORY_OP
    handler_id: str = EMPTY_THE_LABORATORY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.sacrifice_subtype_reveal_put_onto_battlefield"
    rule_references: tuple[str, ...] = ("107.3", "608.2c", "701.16", "701.17")
    capability_dependencies: tuple[str, ...] = (EMPTY_THE_LABORATORY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_08_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_sacrifice_refs",
        "_sacrifices_chosen",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        return {
            "op": EMPTY_THE_LABORATORY_OP,
            "p2_b4_08_version": int(effect.get("p2_b4_08_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_x_value": int(effect.get("_x_value", 0) or 0),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        x_value = int(effect.get("_x_value", 0) or 0)
        chosen = bool(effect.get("_sacrifices_chosen", False))
        if chosen:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_the_laboratory_ready"),
                continuation_effect=None,
            )

        if x_value <= 0:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = ()
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_x_zero",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        zombies = controlled_zombies(query, actor)
        if not zombies:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = ()
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_no_zombies",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        required = min(x_value, len(zombies))
        if len(zombies) == required:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = tuple(c.ref for c in zombies)
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_auto_all_zombies",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        base = self._base_effect(effect, context)
        legal_refs = tuple(c.ref for c in zombies)
        request = SemanticChoiceRequest(
            prompt=f"{EMPTY_THE_LABORATORY_NAME}: Choose {required} Zombie(s) to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_zombies",
                legal_refs=legal_refs,
                zones=("battlefield",),
                visibility="public",
                minimum=required,
                maximum=required,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EMPTY_THE_LABORATORY_NAME,
                    "actor": actor,
                    "required": required,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(base),
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        x_value = int(effect.get("_x_value", 0) or 0)
        zombies = controlled_zombies(query, actor)
        legal_refs = {c.ref for c in zombies}
        required = min(max(0, x_value), len(zombies))

        raw_sel = response.get("sacrifice_zombies", ())
        if isinstance(raw_sel, str):
            selected = (raw_sel,) if raw_sel else ()
        elif isinstance(raw_sel, (list, tuple)):
            selected = tuple(str(r) for r in raw_sel if r)
        else:
            selected = ()
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(f"{EMPTY_THE_LABORATORY_NAME}: duplicate Zombie selections")
        if len(selected) != required:
            raise SemanticChoiceError(
                f"{EMPTY_THE_LABORATORY_NAME}: must choose exactly {required} Zombie(s), got {len(selected)}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(f"Illegal Zombie sacrifice for {EMPTY_THE_LABORATORY_NAME}: {ref!r}")

        base = self._base_effect(effect, context)
        base["_sacrifice_refs"] = selected
        base["_sacrifices_chosen"] = True
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(base),),
        )

    def build_intent(self, context: Any, effect: Mapping[str, Any], query: Any) -> EmptyTheLaboratoryIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        raw_refs = effect.get("_sacrifice_refs", ())
        refs = tuple(str(r) for r in raw_refs if r)
        return EmptyTheLaboratoryIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            sacrifice_refs=refs,
            x_value=int(effect.get("_x_value", 0) or 0),
            reason=EMPTY_THE_LABORATORY_NAME,
        )


P2_B4_08_CHOICE_HANDLERS: tuple[Any, ...] = (
    DarkSalvationChoiceHandler(),
    EmptyTheLaboratoryChoiceHandler(),
)

__all__ = [
    "DarkSalvationChoiceHandler",
    "EmptyTheLaboratoryChoiceHandler",
    "P2_B4_08_CHOICE_HANDLERS",
]
