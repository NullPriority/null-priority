"""Consolidated P2 Stage B choices module: combat_triggers_05_choices.

Bundles: p2_b3_24_choices, p2_b4_38_choices, p2_b5_19_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import ProliferateIntent, ProliferateSubject
from ..semantic_runtime.combat_triggers_vulpine_expand_runtime import (
    EXPAND_THE_SPHERE_CAPABILITY,
    EXPAND_THE_SPHERE_HANDLER_ID,
    EXPAND_THE_SPHERE_LOOK_COUNT,
    EXPAND_THE_SPHERE_MAX_LANDS,
    EXPAND_THE_SPHERE_NAME,
    EXPAND_THE_SPHERE_OP,
    EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID,
    EXPAND_THE_SPHERE_PROLIFERATE_OP,
    ExpandTheSphereIntent,
    VULPINE_HARVESTER_CAPABILITY,
    VULPINE_HARVESTER_HANDLER_ID,
    VULPINE_HARVESTER_NAME,
    VULPINE_HARVESTER_OP,
    VulpineHarvesterReanimateIntent,
    is_land_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_17_runtime import (
    FORTUNATE_FEW_CAPABILITY,
    FORTUNATE_FEW_HANDLER_ID,
    FORTUNATE_FEW_NAME,
    FORTUNATE_FEW_OP,
    KINDRED_CHARGE_CAPABILITY,
    KINDRED_CHARGE_EXILE_HANDLER_ID,
    KINDRED_CHARGE_EXILE_OP,
    KINDRED_CHARGE_HANDLER_ID,
    KINDRED_CHARGE_NAME,
    KINDRED_CHARGE_OP,
    FortunateFewIntent,
    KindredChargeDelayedExileIntent,
    KindredChargeIntent,
    available_creature_types_for_controller,
    fortunate_few_legal_refs,
    fortunate_few_player_order,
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
from ..semantic_runtime.combat_triggers_atlantis_aunt_runtime import (
    ATLANTIS_ATTACKS_CAPABILITY,
    ATLANTIS_ATTACKS_HANDLER_ID,
    ATLANTIS_ATTACKS_MODES,
    ATLANTIS_ATTACKS_NAME,
    ATLANTIS_ATTACKS_OP,
    ATLANTIS_ATTACKS_TEAMWORK_CAPABILITY,
    ATLANTIS_ATTACKS_TEAMWORK_HANDLER_ID,
    ATLANTIS_ATTACKS_TEAMWORK_OP,
    ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD,
    AUNT_MAY_CAPABILITY,
    AUNT_MAY_HANDLER_ID,
    AUNT_MAY_NAME,
    AUNT_MAY_OP,
    MODE_BOUNCE,
    MODE_TOKEN,
    AtlantisAttacksIntent,
    AtlantisAttacksTeamworkIntent,
    AuntMayEtbIntent,
    _current_turn_sequence,
    legal_nonland_permanents_for_atlantis_attacks,
    legal_players_for_atlantis_attacks,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b3_24_choices ===
def _normalize_snapshots(raw: Any) -> tuple[tuple[str, str, int], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str, int]] = []
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 3:
            out.append((str(entry[0]), str(entry[1]), int(entry[2])))
    return tuple(out)


def _proliferate_repeat_effect(actor: str, remaining: int) -> FrozenMap:
    return FrozenMap(
        {
            "op": EXPAND_THE_SPHERE_PROLIFERATE_OP,
            "p2_b3_24_version": 1,
            "_actor": actor,
            "_remaining": int(remaining),
        }
    )


# ---------------------------------------------------------------------------
# 1. Vulpine Harvester — batch Phyrexian attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VulpineHarvesterReanimateChoiceHandler:
    operation: str = VULPINE_HARVESTER_OP
    handler_id: str = VULPINE_HARVESTER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_reanimate"
    rule_references: tuple[str, ...] = ("400.7", "508.3a", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = (VULPINE_HARVESTER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_target_ref",
        "_target_logical_id",
        "_attacker_snapshots",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84VulpineHarvesterTests.test_vulpine_harvester_reanimates_artifact_within_total_power_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError("Vulpine Harvester effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Vulpine Harvester requires a valid actor")
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if (
            type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Vulpine Harvester target artifact is unavailable.",
                ),
            )
        snapshots = _normalize_snapshots(effect.get("_attacker_snapshots"))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                VulpineHarvesterReanimateIntent(
                    actor=actor,
                    target_ref=target_ref,
                    expected_target_logical_id=expected_logical_id,
                    attacker_snapshots=snapshots,
                    reason=VULPINE_HARVESTER_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason="Vulpine Harvester returns target artifact if mana value <= attacking Phyrexians' total power.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(
            "Vulpine Harvester auto-continues and takes no selection"
        )


# ---------------------------------------------------------------------------
# 2. Expand the Sphere — look at top 6, put up to 2 lands tapped, bottom rest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExpandTheSphereChoiceHandler:
    operation: str = EXPAND_THE_SPHERE_OP
    handler_id: str = EXPAND_THE_SPHERE_HANDLER_ID
    schema_version: int = 1
    family: str = "library.look_put_lands"
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "701.20", "701.27")
    capability_dependencies: tuple[str, ...] = (EXPAND_THE_SPHERE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_looked_refs",
        "_legal_land_refs",
        "_source_object_id",
    )
    private_data: tuple[str, ...] = ("_looked_refs", "_legal_land_refs")
    projected_fields: tuple[str, ...] = ("card_name", "looked_count", "max_lands")
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84ExpandTheSphereTests.test_expand_the_sphere_one_land_proliferates_once_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError("Expand the Sphere effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Expand the Sphere requires a valid actor")

        lib_rows = list(context.query.objects(zones=("library",), owner=actor))
        # In Quorune, query.objects returns library bottom-to-top; top cards are at the end.
        top_rows = list(reversed(lib_rows[-EXPAND_THE_SPHERE_LOOK_COUNT:]))
        looked_refs = tuple(str(row.ref) for row in top_rows)
        legal_land_refs = tuple(
            str(row.ref) for row in top_rows if is_land_card(row)
        )

        if not legal_land_refs:
            # No lands among top 6: put them on bottom in random order and proliferate twice.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_actor": actor,
                        "_looked_refs": looked_refs,
                        "_legal_land_refs": (),
                    }
                ),
                preparation_intents=(
                    ExpandTheSphereIntent(
                        actor=actor,
                        looked_refs=looked_refs,
                        selected_land_refs=(),
                        reason=EXPAND_THE_SPHERE_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="No land cards among the top six; bottoming them and proliferating twice.",
                ),
            )

        max_pick = min(EXPAND_THE_SPHERE_MAX_LANDS, len(legal_land_refs))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXPAND_THE_SPHERE_NAME}: Choose up to two land cards from "
                    "among the top six cards of your library to put onto the "
                    "battlefield tapped. The rest go on the bottom in a random "
                    "order; proliferate for each fewer than two."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_land_refs,
                    ("library",),
                    minimum=0,
                    maximum=max_pick,
                    optional=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": EXPAND_THE_SPHERE_NAME,
                        "looked_count": len(looked_refs),
                        "max_lands": EXPAND_THE_SPHERE_MAX_LANDS,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_looked_refs": looked_refs,
                    "_legal_land_refs": legal_land_refs,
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
        looked_refs = tuple(str(r) for r in (effect.get("_looked_refs") or ()))
        legal_land_refs = set(str(r) for r in (effect.get("_legal_land_refs") or ()))
        if (
            effect.get("p2_b3_24_version") != 1
            or type(actor) is not str
            or not actor
        ):
            raise SemanticChoiceError("Expand the Sphere continuation is invalid")

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Expand the Sphere cards selection must be a list or tuple")
        selected_refs = tuple(str(r) for r in raw_selected)
        if len(selected_refs) > EXPAND_THE_SPHERE_MAX_LANDS:
            raise SemanticChoiceError(
                "Expand the Sphere allows putting at most two land cards onto the battlefield"
            )
        if len(set(selected_refs)) != len(selected_refs):
            raise SemanticChoiceError(
                "Expand the Sphere selected land cards must be distinct"
            )
        for ref in selected_refs:
            if ref not in legal_land_refs:
                raise SemanticChoiceError(
                    f"Card {ref!r} is not an eligible land card among the top six"
                )

        return SemanticChoiceCompletion(
            intents=(
                ExpandTheSphereIntent(
                    actor=actor,
                    looked_refs=looked_refs,
                    selected_land_refs=selected_refs,
                    reason=EXPAND_THE_SPHERE_NAME,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Expand the Sphere — sequential proliferate step(s)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExpandTheSphereProliferateChoiceHandler:
    operation: str = EXPAND_THE_SPHERE_PROLIFERATE_OP
    handler_id: str = EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID
    schema_version: int = 1
    family: str = "choice.proliferate"
    rule_references: tuple[str, ...] = ("701.27",)
    capability_dependencies: tuple[str, ...] = (EXPAND_THE_SPHERE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_24_version",
        "_actor",
        "_remaining",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "remaining")
    mutation_path: tuple[str, ...] = ("ProliferateIntent",)
    replay_fixture: str = "tests.test_p2_sb_84.P2Sb84ExpandTheSphereTests.test_expand_the_sphere_zero_lands_proliferates_twice_p2_sb_84"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_84",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_24_version") != 1:
            raise SemanticChoiceError(
                "Expand the Sphere proliferate effect version is invalid"
            )
        actor = effect.get("_actor") or getattr(context, "actor", None)
        remaining = int(effect.get("_remaining", 0))
        if type(actor) is not str or not actor:
            raise SemanticChoiceError(
                "Expand the Sphere proliferate requires a valid actor"
            )
        if remaining <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No proliferates remaining."),
            )

        objects = tuple(
            sorted(
                row.ref
                for row in context.query.objects(zones=("battlefield",))
                if any(int(amount) > 0 for amount in row.counters.values())
            )
        )
        players = tuple(
            seat
            for seat in context.query.active_seats
            if context.query.player_counters(seat)
        )
        refs = (*objects, *players)
        if not refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No permanents or players with counters to proliferate.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXPAND_THE_SPHERE_NAME}: Choose any number of permanents "
                    f"and/or players with counters to proliferate ({remaining} remaining)."
                ),
                choice=ReferenceSetChoice(
                    field_name="objects",
                    legal_refs=refs,
                    minimum=0,
                    maximum=len(refs),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": EXPAND_THE_SPHERE_NAME,
                        "remaining": remaining,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_remaining": remaining,
                    "_legal_refs": refs,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_actor")
        remaining = int(effect.get("_remaining", 0))
        legal_refs = tuple(str(r) for r in (effect.get("_legal_refs") or ()))
        legal_set = set(legal_refs)
        if (
            effect.get("p2_b3_24_version") != 1
            or type(actor) is not str
            or not actor
            or remaining <= 0
        ):
            raise SemanticChoiceError(
                "Expand the Sphere proliferate continuation is invalid"
            )

        raw_selected = response.get("objects", response.get("choices", ()))
        if raw_selected is None:
            raw_selected = ()
        submitted = tuple(str(value) for value in raw_selected)
        if len(set(submitted)) != len(submitted):
            raise SemanticChoiceError("Proliferate targets must be distinct")
        for ref in submitted:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not a legal proliferate target"
                )

        active_seats = set(query.active_seats)
        subjects: list[ProliferateSubject] = []
        for ref in submitted:
            if ref in active_seats:
                counter_names = tuple(sorted(query.player_counters(ref).keys()))
                if not counter_names:
                    raise SemanticChoiceError(
                        f"Selected player {ref!r} has no counters"
                    )
                subjects.append(
                    ProliferateSubject(
                        subject_kind="player",
                        subject_id=ref,
                        ref=ref,
                        counter_names=counter_names,
                    )
                )
            else:
                row = next(
                    (
                        item
                        for item in query.objects(zones=("battlefield",))
                        if str(item.ref) == ref
                    ),
                    None,
                )
                counter_names = (
                    tuple(
                        sorted(
                            name
                            for name, amount in row.counters.items()
                            if int(amount) > 0
                        )
                    )
                    if row is not None
                    else ()
                )
                if row is None or not counter_names:
                    raise SemanticChoiceError(
                        f"Selected permanent {ref!r} has no counters"
                    )
                subjects.append(
                    ProliferateSubject(
                        subject_kind="permanent",
                        subject_id=row.object_id,
                        ref=row.ref,
                        counter_names=counter_names,
                        logical_object_id=row.logical_object_id,
                    )
                )

        next_remaining = remaining - 1
        repeat = (
            _proliferate_repeat_effect(actor, next_remaining)
            if next_remaining > 0
            else None
        )
        intents = (
            (
                ProliferateIntent(
                    actor=actor,
                    subjects=tuple(subjects),
                    reason=EXPAND_THE_SPHERE_NAME,
                ),
            )
            if subjects
            else ()
        )
        return SemanticChoiceCompletion(intents=intents, repeat_effect=repeat)


P2_B3_24_CHOICE_HANDLERS: tuple[Any, ...] = (
    VulpineHarvesterReanimateChoiceHandler(),
    ExpandTheSphereChoiceHandler(),
    ExpandTheSphereProliferateChoiceHandler(),
)


# === p2_b4_38_choices ===
def _extract_selected_ref(response: Any, legal_refs: tuple[str, ...]) -> str:
    if isinstance(response, Mapping):
        selection = response.get("chosen_ref", response.get("ref"))
    else:
        selection = response
    if isinstance(selection, str):
        chosen = selection
    elif isinstance(selection, (list, tuple)) and len(selection) == 1:
        chosen = selection[0]
    else:
        raise SemanticChoiceError("Must select exactly one legal nonland permanent ref")
    if type(chosen) is not str or chosen not in set(legal_refs):
        raise SemanticChoiceError(f"Illegal Fortunate Few choice {chosen!r}")
    return chosen


def _extract_creature_type(response: Any) -> str:
    if isinstance(response, Mapping):
        raw = (
            response.get("creature_type")
            or response.get("value")
            or ""
        )
        value = str(raw).strip()
    elif isinstance(response, str):
        value = response.strip()
    else:
        raise SemanticChoiceError("Creature type choice must be a non-empty string")
    if not value:
        raise SemanticChoiceError("Creature type choice must be a non-empty string")
    return value


# ---------------------------------------------------------------------------
# 1. Fortunate Few
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FortunateFewChoiceHandler:
    operation: str = FORTUNATE_FEW_OP
    handler_id: str = FORTUNATE_FEW_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.fortunate_few.choose_and_destroy_other_nonlands"
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "701.7")
    capability_dependencies: tuple[str, ...] = (FORTUNATE_FEW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "player_order",
        "step_index",
        "chosen_refs",
        "player_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("chosen_refs", "player_choices")
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "fortunate_few_apnap_destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Fortunate Few")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")
        return {
            "op": FORTUNATE_FEW_OP,
            "p2_b4_38_version": 1,
            "_actor": controller,
            "player": controller,
            "_source_ref": source_ref,
            "_source_object_id": source_object_id,
        }

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Fortunate Few")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Fortunate Few")

        base = self._base_effect(effect, context)
        controller = base["_actor"]

        raw_order = effect.get("player_order")
        if isinstance(raw_order, (list, tuple)) and raw_order:
            order = tuple(str(seat) for seat in raw_order)
        else:
            order = fortunate_few_player_order(host.state, controller)

        step_index = int(effect.get("step_index", 0) or 0)
        chosen_refs = list(effect.get("chosen_refs") or ())
        player_choices = [list(pair) for pair in (effect.get("player_choices") or ())]

        while step_index < len(order):
            chooser = order[step_index]
            legal = fortunate_few_legal_refs(host, chooser, chosen_refs)
            if not legal:
                player_choices.append([chooser, None])
                step_index += 1
                continue
            request = SemanticChoiceRequest(
                prompt=(
                    f"{FORTUNATE_FEW_NAME}: {chooser} chooses a nonland permanent "
                    "they don't control that hasn't been chosen this way."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    legal_refs=legal,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "source_ref": base["_source_ref"],
                        "controller": controller,
                        "chooser": chooser,
                        "already_chosen": tuple(chosen_refs),
                        "step_index": step_index,
                    }
                ),
            )
            cont = dict(base)
            cont["player_order"] = list(order)
            cont["step_index"] = step_index
            cont["chosen_refs"] = list(chosen_refs)
            cont["player_choices"] = player_choices
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        intent = FortunateFewIntent(
            actor=controller,
            source_ref=base["_source_ref"],
            source_object_id=base["_source_object_id"],
            chosen_refs=tuple(chosen_refs),
            player_choices=tuple((str(s), None if r is None else str(r)) for s, r in player_choices),
            reason=FORTUNATE_FEW_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="no_remaining_choices"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Fortunate Few completion")
        cont_in = continuation or {}
        controller = str(cont_in.get("_actor") or cont_in.get("player") or getattr(context, "actor", ""))
        source_ref = str(cont_in.get("_source_ref") or "")
        source_object_id = cont_in.get("_source_object_id")
        order = tuple(
            str(s)
            for s in cont_in.get("player_order", fortunate_few_player_order(host.state, controller))
        )
        step_index = int(cont_in.get("step_index", 0) or 0)
        chooser = order[step_index] if step_index < len(order) else str(getattr(context, "actor", controller))
        chosen_refs = list(cont_in.get("chosen_refs") or ())
        player_choices = [list(pair) for pair in (cont_in.get("player_choices") or ())]

        legal = fortunate_few_legal_refs(host, chooser, chosen_refs)
        chosen = _extract_selected_ref(response, legal)

        chosen_refs.append(chosen)
        player_choices.append([chooser, chosen])
        next_index = step_index + 1

        while next_index < len(order):
            next_chooser = order[next_index]
            if not fortunate_few_legal_refs(host, next_chooser, chosen_refs):
                player_choices.append([next_chooser, None])
                next_index += 1
                continue
            next_cont = {
                "op": FORTUNATE_FEW_OP,
                "p2_b4_38_version": 1,
                "_actor": controller,
                "player": controller,
                "_source_ref": source_ref,
                "_source_object_id": source_object_id,
                "player_order": list(order),
                "step_index": next_index,
                "chosen_refs": chosen_refs,
                "player_choices": player_choices,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_cont),),
            )

        intent = FortunateFewIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            chosen_refs=tuple(chosen_refs),
            player_choices=tuple((str(s), None if r is None else str(r)) for s, r in player_choices),
            reason=FORTUNATE_FEW_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Kindred Charge
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KindredChargeChoiceHandler:
    operation: str = KINDRED_CHARGE_OP
    handler_id: str = KINDRED_CHARGE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.kindred_charge.copy_chosen_type_with_haste_exile_end_step"
    rule_references: tuple[str, ...] = ("205.3m", "603.7", "702.10", "707.2")
    capability_dependencies: tuple[str, ...] = (KINDRED_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "chosen_creature_type",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("chosen_creature_type",)
    mutation_path: tuple[str, ...] = ("cards", "players")
    replay_fixture: str = "kindred_charge_token_copies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Kindred Charge")
        host = _host_from_context(context)
        if host is None:
            raise SemanticChoiceError("Missing host context for Kindred Charge")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Kindred Charge")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")

        preset = effect.get("chosen_creature_type")
        if isinstance(preset, str) and preset.strip():
            intent = KindredChargeIntent(
                actor=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                chosen_creature_type=preset.strip(),
                reason=KINDRED_CHARGE_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="preset_creature_type"),
            )

        options = available_creature_types_for_controller(host, controller)
        if not options:
            options = ("Human",)

        request = SemanticChoiceRequest(
            prompt=(
                f"{KINDRED_CHARGE_NAME}: choose a creature type. Create a token "
                "copy with haste of each creature you control of that type."
            ),
            choice=ScalarChoice(
                field_name="creature_type",
                legal_values=options,
                value_type="str",
            ),
            public_context=FrozenMap(
                {
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "controller": controller,
                    "suggested_types": options,
                }
            ),
        )
        cont = {
            "op": KINDRED_CHARGE_OP,
            "p2_b4_38_version": 1,
            "_actor": controller,
            "player": controller,
            "_source_ref": source_ref,
            "_source_object_id": source_object_id,
        }
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        cont_in = continuation or {}
        controller = str(cont_in.get("_actor") or cont_in.get("player") or getattr(context, "actor", ""))
        source_ref = str(cont_in.get("_source_ref") or "")
        source_object_id = cont_in.get("_source_object_id")
        chosen_type = _extract_creature_type(response)
        intent = KindredChargeIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            chosen_creature_type=chosen_type,
            reason=KINDRED_CHARGE_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. Kindred Charge delayed end-step exile trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KindredChargeDelayedExileChoiceHandler:
    operation: str = KINDRED_CHARGE_EXILE_OP
    handler_id: str = KINDRED_CHARGE_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.kindred_charge.delayed_exile"
    rule_references: tuple[str, ...] = ("400.7", "603.7b")
    capability_dependencies: tuple[str, ...] = (KINDRED_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_38_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "token_object_ids",
        "rider_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_object_ids",)
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "kindred_charge_delayed_exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_158",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_38_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_38_version for Kindred Charge exile trigger")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Missing controller for Kindred Charge exile trigger")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        source_object_id = effect.get("_source_object_id")
        token_ids = tuple(str(oid) for oid in (effect.get("token_object_ids") or ()) if oid)
        rider_id = str(effect.get("rider_id") or "")
        intent = KindredChargeDelayedExileIntent(
            actor=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            token_object_ids=token_ids,
            rider_id=rider_id,
            reason=f"{KINDRED_CHARGE_NAME} delayed exile",
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="delayed_exile_auto_resolve"),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Kindred Charge delayed exile trigger takes no choice")


P2_B4_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    FortunateFewChoiceHandler(),
    KindredChargeChoiceHandler(),
    KindredChargeDelayedExileChoiceHandler(),
)


# === p2_b5_19_choices ===
def _normalize_modes(raw: Any, *, used_teamwork: bool) -> tuple[str, ...]:
    if used_teamwork:
        return ATLANTIS_ATTACKS_MODES
    if isinstance(raw, str):
        val = raw.strip().lower()
        if val in ATLANTIS_ATTACKS_MODES:
            return (val,)
        raise SemanticChoiceError(f"Illegal mode for {ATLANTIS_ATTACKS_NAME}: {raw!r}")
    if isinstance(raw, (list, tuple)):
        cleaned = tuple(str(m).strip().lower() for m in raw)
        if len(cleaned) != 1 or cleaned[0] not in ATLANTIS_ATTACKS_MODES:
            raise SemanticChoiceError(
                f"{ATLANTIS_ATTACKS_NAME} without teamwork must choose exactly one mode: {raw!r}"
            )
        return cleaned
    raise SemanticChoiceError(f"Unsupported mode selection: {raw!r}")


def _normalize_bounce_refs(raw: Any, legal: tuple[str, ...]) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = (raw,) if raw else ()
    elif isinstance(raw, (list, tuple)):
        items = tuple(str(r) for r in raw if r)
    else:
        raise SemanticChoiceError(f"Unsupported bounce target refs: {raw!r}")
    if len(items) < 1 or len(items) > 2:
        raise SemanticChoiceError(
            f"{ATLANTIS_ATTACKS_NAME} bounce mode requires 1 or 2 targets, got {len(items)}"
        )
    if len(set(items)) != len(items):
        raise SemanticChoiceError(
            f"{ATLANTIS_ATTACKS_NAME} bounce targets must be distinct"
        )
    for ref in items:
        if ref not in legal:
            raise SemanticChoiceError(
                f"Illegal nonland permanent target for {ATLANTIS_ATTACKS_NAME}: {ref}"
            )
    return items


def _normalize_identities(raw: Any) -> tuple[tuple[str, str, str], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str, str]] = []
    for item in raw:
        if isinstance(item, Mapping):
            out.append(
                (
                    str(item["object_id"]),
                    str(item["object_ref"]),
                    str(item["logical_object_id"]),
                )
            )
        elif isinstance(item, (list, tuple)) and len(item) == 3:
            out.append((str(item[0]), str(item[1]), str(item[2])))
        else:
            raise SemanticChoiceError(f"Invalid teamwork identity: {item!r}")
    return tuple(out)


# ---------------------------------------------------------------------------
# 1. Atlantis Attacks — Teamwork 4 announcement / payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AtlantisAttacksTeamworkChoiceHandler:
    operation: str = ATLANTIS_ATTACKS_TEAMWORK_OP
    handler_id: str = ATLANTIS_ATTACKS_TEAMWORK_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.teamwork_additional_cost"
    rule_references: tuple[str, ...] = ("118.8", "601.2b", "601.2h")
    capability_dependencies: tuple[str, ...] = (ATLANTIS_ATTACKS_TEAMWORK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "declared",
        "identities",
        "threshold",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "threshold",
    )
    mutation_path: tuple[str, ...] = ("state.cards.tapped",)
    replay_fixture: str = "atlantis_attacks_teamwork"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME} teamwork"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        threshold = int(effect.get("threshold", ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD))
        turn_seq = _current_turn_sequence(context)

        if "declared" in effect:
            declared = bool(effect["declared"])
            identities = _normalize_identities(effect.get("identities"))
            intent = AtlantisAttacksTeamworkIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                declared=declared,
                identities=identities,
                threshold=threshold,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ATLANTIS_ATTACKS_TEAMWORK_OP,
                        "p2_b5_19_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "declared": declared,
                        "identities": tuple(list(row) for row in identities),
                        "threshold": threshold,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_teamwork_declaration",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Pay Teamwork {threshold} for {ATLANTIS_ATTACKS_NAME}?",
            choice=ScalarChoice(
                field_name="declared",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ATLANTIS_ATTACKS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "threshold": threshold,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ATLANTIS_ATTACKS_TEAMWORK_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "threshold": threshold,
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
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME} teamwork"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        threshold = int(effect.get("threshold", ATLANTIS_ATTACKS_TEAMWORK_THRESHOLD))
        if isinstance(response, Mapping):
            declared = bool(response.get("declared", False))
            identities = _normalize_identities(response.get("identities"))
        elif isinstance(response, bool):
            declared = response
            identities = ()
        else:
            raise SemanticChoiceError(f"Unsupported teamwork response: {response!r}")
        intent = AtlantisAttacksTeamworkIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            declared=declared,
            identities=identities,
            threshold=threshold,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Atlantis Attacks — modal resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AtlantisAttacksChoiceHandler:
    operation: str = ATLANTIS_ATTACKS_OP
    handler_id: str = ATLANTIS_ATTACKS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_modal_token_or_bounce"
    rule_references: tuple[str, ...] = ("608.2c", "700.2", "700.2c", "111.1", "702.11")
    capability_dependencies: tuple[str, ...] = (ATLANTIS_ATTACKS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "used_teamwork",
        "modes",
        "token_target_player",
        "bounce_target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
        "legal_players",
        "legal_nonland_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "state.cards",
    )
    replay_fixture: str = "atlantis_attacks_modal"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        used_teamwork = bool(effect.get("used_teamwork", False))
        legal_players = legal_players_for_atlantis_attacks(context)
        legal_nonlands = legal_nonland_permanents_for_atlantis_attacks(context)
        turn_seq = _current_turn_sequence(context)

        if used_teamwork or "modes" in effect:
            modes = _normalize_modes(effect.get("modes"), used_teamwork=used_teamwork)
            token_target = effect.get("token_target_player")
            if MODE_TOKEN in modes:
                token_target = str(token_target or actor)
                if legal_players and token_target not in legal_players:
                    raise SemanticChoiceError(
                        f"Illegal target player for {ATLANTIS_ATTACKS_NAME}: {token_target}"
                    )
            else:
                token_target = None

            if MODE_BOUNCE in modes and "bounce_target_refs" in effect:
                bounce_refs = _normalize_bounce_refs(
                    effect.get("bounce_target_refs"), legal_nonlands
                )
            elif MODE_BOUNCE in modes and not legal_nonlands:
                bounce_refs = ()
            elif MODE_BOUNCE not in modes:
                bounce_refs = ()
            else:
                bounce_refs = ()

            intent = AtlantisAttacksIntent(
                actor=actor,
                source_ref=source_ref,
                used_teamwork=used_teamwork,
                modes=modes,
                token_target_player=token_target,
                bounce_target_refs=bounce_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ATLANTIS_ATTACKS_OP,
                        "p2_b5_19_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "used_teamwork": used_teamwork,
                        "modes": modes,
                        "token_target_player": token_target,
                        "bounce_target_refs": bounce_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_modal_selection",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one mode for {ATLANTIS_ATTACKS_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=ATLANTIS_ATTACKS_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ATLANTIS_ATTACKS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "used_teamwork": used_teamwork,
                    "legal_players": legal_players,
                    "legal_nonland_refs": legal_nonlands,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ATLANTIS_ATTACKS_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {ATLANTIS_ATTACKS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        used_teamwork = bool(effect.get("used_teamwork", False))
        legal_players = legal_players_for_atlantis_attacks(context)
        legal_nonlands = legal_nonland_permanents_for_atlantis_attacks(context)

        if isinstance(response, Mapping):
            raw_modes = response.get("modes", response.get("mode"))
            token_target = response.get("token_target_player")
            raw_bounce = response.get("bounce_target_refs")
        else:
            raw_modes = response
            token_target = None
            raw_bounce = None

        modes = _normalize_modes(raw_modes, used_teamwork=used_teamwork)
        if MODE_TOKEN in modes:
            token_target = str(token_target or actor)
            if legal_players and token_target not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal target player for {ATLANTIS_ATTACKS_NAME}: {token_target}"
                )
        else:
            token_target = None

        bounce_refs = (
            _normalize_bounce_refs(raw_bounce, legal_nonlands)
            if MODE_BOUNCE in modes and raw_bounce is not None
            else ()
        )

        intent = AtlantisAttacksIntent(
            actor=actor,
            source_ref=source_ref,
            used_teamwork=used_teamwork,
            modes=modes,
            token_target_player=token_target,
            bounce_target_refs=bounce_refs,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Aunt May — ETB life gain + optional Spider +1/+1 counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AuntMayEtbChoiceHandler:
    operation: str = AUNT_MAY_OP
    handler_id: str = AUNT_MAY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.gain_life_spider_counter"
    rule_references: tuple[str, ...] = ("603.2", "603.6a", "119.3", "122.1a")
    capability_dependencies: tuple[str, ...] = (AUNT_MAY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_19_version",
        "_actor",
        "_source_ref",
        "entering_ref",
        "entering_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "entering_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "state.cards.counters",
    )
    replay_fixture: str = "aunt_may_etb_spider"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_19_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_19_version for {AUNT_MAY_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "") or None
        entering_oid = str(effect.get("entering_object_id") or "") or None
        intent = AuntMayEtbIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": AUNT_MAY_OP,
                    "p2_b5_19_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                    "entering_object_id": entering_oid,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="aunt_may_etb_gain_life",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "") or None
        entering_oid = str(effect.get("entering_object_id") or "") or None
        intent = AuntMayEtbIntent(
            actor=actor,
            source_ref=source_ref,
            entering_ref=entering_ref,
            entering_object_id=entering_oid,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_19_CHOICE_HANDLERS = (
    AtlantisAttacksTeamworkChoiceHandler(),
    AtlantisAttacksChoiceHandler(),
    AuntMayEtbChoiceHandler(),
)


__all__ = [
    "ExpandTheSphereChoiceHandler",
    "ExpandTheSphereProliferateChoiceHandler",
    "P2_B3_24_CHOICE_HANDLERS",
    "VulpineHarvesterReanimateChoiceHandler",
]
