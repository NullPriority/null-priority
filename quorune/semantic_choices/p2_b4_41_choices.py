"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-161``
(``p2-b4-41``).

1. ``GwafaHazidBribeChoiceHandler`` — ``{W}{U}, {T}: Put a bribery counter on
   target creature you don't control. Its controller draws a card.``
   - ``ObjectChoice`` (min 1, max 1) over battlefield creatures not controlled
     by the actor. Auto-continues with ``no_target=True`` when no legal target
     exists.
   - Emits ``GwafaHazidBribeIntent`` (re-checks legality on resolution).

2. ``GwafaHazidRestrictionChoiceHandler`` — ``Creatures with bribery counters
   on them can't attack or block.``
   - Auto-continues and emits ``GwafaHazidRestrictionIntent`` recording the
     active static restriction metadata on ``state.stats``.

3. ``OathOfDruidsChoiceHandler`` — Multi-phase handler:
   - ``init`` / ``target``: active player (whose upkeep it is) selects an
     in-game opponent controlling strictly more creatures than they do
     (``ScalarChoice`` over ``legal_targets``). Auto-continues with
     ``no_target=True`` if no legal opponent exists.
   - ``may_reveal``: re-checks target legality (ruling 65552); active player
     chooses ``"reveal"`` or ``"decline"`` (``ScalarChoice``).
   - Emits ``OathOfDruidsIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_41_runtime import (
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


def _host_from_context(context: Any) -> Any:
    query = getattr(context, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            return host
    return getattr(context, "host", None)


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
