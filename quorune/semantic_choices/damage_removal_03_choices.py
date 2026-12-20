"""Consolidated P2 Stage B choices module: damage_removal_03_choices.

Bundles: p2_b3_48_choices, p2_b4_55_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_make_master_runtime import (
    MAKE_AN_EXAMPLE_CAPABILITY,
    MAKE_AN_EXAMPLE_HANDLER_ID,
    MAKE_AN_EXAMPLE_NAME,
    MAKE_AN_EXAMPLE_OP,
    MAKE_AN_EXAMPLE_PILE_CHOICES,
    MASTER_OF_CEREMONIES_CAPABILITY,
    MASTER_OF_CEREMONIES_CHOICES,
    MASTER_OF_CEREMONIES_HANDLER_ID,
    MASTER_OF_CEREMONIES_NAME,
    MASTER_OF_CEREMONIES_OP,
    MakeAnExampleIntent,
    MasterOfCeremoniesIntent,
    controlled_creature_refs,
    ordered_opponents,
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
from ..semantic_runtime.damage_removal_sudden_tempt_runtime import (
    COLOR_CHOICES,
    SUDDEN_DEMISE_CAPABILITY,
    SUDDEN_DEMISE_HANDLER_ID,
    SUDDEN_DEMISE_NAME,
    SUDDEN_DEMISE_OP,
    TEMPT_WITH_IMMORTALITY_CAPABILITY,
    TEMPT_WITH_IMMORTALITY_HANDLER_ID,
    TEMPT_WITH_IMMORTALITY_NAME,
    TEMPT_WITH_IMMORTALITY_OP,
    SuddenDemiseIntent,
    TemptWithImmortalityFinalizeOpponentsIntent,
    TemptWithImmortalityReanimateIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_graveyard_creatures,
    normalize_color,
    opponents_in_turn_order,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor


# === p2_b3_48_choices ===
def _normalize_ref_list(raw: Any, legal_set: set[str], *, field_name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(f"{field_name} must be a list or tuple of object refs")
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError(f"{field_name} entries must be non-empty strings")
        if item not in legal_set:
            raise SemanticChoiceError(f"Illegal ref {item!r} in {field_name}")
        if item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


# ---------------------------------------------------------------------------
# 1. Make an Example
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MakeAnExampleChoiceHandler:
    operation: str = MAKE_AN_EXAMPLE_OP
    handler_id: str = MAKE_AN_EXAMPLE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.opponent_pile_sacrifice"
    rule_references: tuple[str, ...] = ("101.4", "701.17")
    capability_dependencies: tuple[str, ...] = (MAKE_AN_EXAMPLE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_48_version",
        "_actor",
        "_phase",
        "_pending_separations",
        "_piles",
        "_choose_index",
        "_chosen_piles",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "phase",
        "opponent",
        "legal_refs",
        "pile_1",
        "pile_2",
    )
    mutation_path: tuple[str, ...] = ("zones",)
    replay_fixture: str = "make-an-example"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_108",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_48_version") != 1:
            raise SemanticChoiceError("Make an Example effect version is invalid")
        controller = effect.get("_actor") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Make an Example requires a valid controller")

        phase = effect.get("_phase", "init")
        query = getattr(context, "query", None)

        if phase == "init":
            opps = ordered_opponents(query, controller)
            pending: list[tuple[str, tuple[str, ...]]] = []
            for opp in opps:
                refs = controlled_creature_refs(query, opp)
                if refs:
                    pending.append((opp, refs))
            if not pending:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_opponent_creatures"),
                    continuation_effect=FrozenMap(
                        {
                            "op": MAKE_AN_EXAMPLE_OP,
                            "p2_b3_48_version": 1,
                            "_actor": controller,
                            "_phase": "done_empty",
                        }
                    ),
                )
            first_opp, first_refs = pending[0]
            continuation = FrozenMap(
                {
                    "op": MAKE_AN_EXAMPLE_OP,
                    "p2_b3_48_version": 1,
                    "player": first_opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_pending_separations": tuple(pending),
                    "_piles": (),
                    "_choose_index": 0,
                    "_chosen_piles": (),
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="begin_make_an_example_separations",
                    prepend_effects=(continuation,),
                ),
                continuation_effect=continuation,
            )

        if phase == "separate":
            pending = tuple(effect.get("_pending_separations") or ())
            if not pending:
                raise SemanticChoiceError("Make an Example separate phase has no pending opponents")
            opp, opp_refs = pending[0]
            opp_refs_tuple = tuple(opp_refs)
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_pending_separations": pending,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{MAKE_AN_EXAMPLE_NAME}: {opp}, select creatures to place in Pile 1 "
                        "(remaining creatures go in Pile 2; piles can be empty)."
                    ),
                    choice=ObjectChoice(
                        field_name="pile_1",
                        legal_refs=opp_refs_tuple,
                        zones=("battlefield",),
                        visibility="actor_private",
                        minimum=0,
                        maximum=len(opp_refs_tuple),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": MAKE_AN_EXAMPLE_NAME,
                            "phase": "separate",
                            "opponent": opp,
                            "legal_refs": opp_refs_tuple,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose":
            piles = tuple(effect.get("_piles") or ())
            idx = int(effect.get("_choose_index", 0))
            if idx < 0 or idx >= len(piles):
                raise SemanticChoiceError("Make an Example choose phase index is out of range")
            opp, pile_1, pile_2 = piles[idx]
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose",
                    "_choose_index": idx,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{MAKE_AN_EXAMPLE_NAME}: Choose one of {opp}'s piles "
                        "(they sacrifice the creatures in the chosen pile)."
                    ),
                    choice=ScalarChoice(
                        field_name="chosen_pile",
                        legal_values=MAKE_AN_EXAMPLE_PILE_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": MAKE_AN_EXAMPLE_NAME,
                            "phase": "choose",
                            "opponent": opp,
                            "pile_1": tuple(pile_1),
                            "pile_2": tuple(pile_2),
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Make an Example phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        if effect.get("p2_b3_48_version") != 1:
            raise SemanticChoiceError("Make an Example continuation version is invalid")
        controller = effect.get("_actor")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Make an Example continuation lacks controller")

        phase = effect.get("_phase")
        if phase == "done_empty":
            return SemanticChoiceCompletion(
                intents=(MakeAnExampleIntent(actor=controller, chosen_piles=()),),
                prepend_effects=(),
            )

        if phase == "separate":
            pending = tuple(effect.get("_pending_separations") or ())
            if not pending:
                raise SemanticChoiceError("Make an Example separate continuation has no pending opponents")
            opp, opp_refs = pending[0]
            opp_refs_tuple = tuple(opp_refs)
            legal_set = set(opp_refs_tuple)
            if response is None or "pile_1" not in response:
                # If we just entered from init AutoContinue, forward to actual separate prompt.
                if effect.get("_pending_separations") and not isinstance(response, Mapping):
                    raise SemanticChoiceError("Make an Example separate response missing pile_1")
                if not response:
                    # Wait: AutoContinue from init calls complete with empty dict — advance straight into separate!
                    # Distinguishing empty pile_1={} vs AutoContinue: only forward if caller passed empty dict
                    # when no 'pile_1' key is present.
                    if effect.get("player") == opp and not dict(response):
                        next_effect = FrozenMap(
                            {
                                **dict(effect),
                                "player": opp,
                                "_phase": "separate",
                            }
                        )
                        return SemanticChoiceCompletion(
                            intents=(),
                            prepend_effects=(next_effect,),
                        )
            pile_1 = _normalize_ref_list(response.get("pile_1"), legal_set, field_name="pile_1")
            pile_1_set = set(pile_1)
            pile_2 = tuple(r for r in opp_refs_tuple if r not in pile_1_set)
            piles = tuple(effect.get("_piles") or ()) + ((opp, pile_1, pile_2),)
            remaining = pending[1:]
            if remaining:
                next_opp = remaining[0][0]
                next_effect = FrozenMap(
                    {
                        "op": MAKE_AN_EXAMPLE_OP,
                        "p2_b3_48_version": 1,
                        "player": next_opp,
                        "_actor": controller,
                        "_phase": "separate",
                        "_pending_separations": remaining,
                        "_piles": piles,
                        "_choose_index": 0,
                        "_chosen_piles": (),
                    }
                )
            else:
                next_effect = FrozenMap(
                    {
                        "op": MAKE_AN_EXAMPLE_OP,
                        "p2_b3_48_version": 1,
                        "player": controller,
                        "_actor": controller,
                        "_phase": "choose",
                        "_pending_separations": (),
                        "_piles": piles,
                        "_choose_index": 0,
                        "_chosen_piles": (),
                    }
                )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        if phase == "choose":
            piles = tuple(effect.get("_piles") or ())
            idx = int(effect.get("_choose_index", 0))
            if idx < 0 or idx >= len(piles):
                raise SemanticChoiceError("Make an Example choose continuation index is out of range")
            choice = response.get("chosen_pile")
            if type(choice) is not str or choice not in MAKE_AN_EXAMPLE_PILE_CHOICES:
                raise SemanticChoiceError(
                    f"Invalid pile choice {choice!r}; must be one of {MAKE_AN_EXAMPLE_PILE_CHOICES}"
                )
            opp, pile_1, pile_2 = piles[idx]
            chosen_refs = tuple(pile_1) if choice == "pile_1" else tuple(pile_2)
            chosen_piles = tuple(effect.get("_chosen_piles") or ()) + ((opp, chosen_refs),)
            next_idx = idx + 1
            if next_idx < len(piles):
                next_effect = FrozenMap(
                    {
                        "op": MAKE_AN_EXAMPLE_OP,
                        "p2_b3_48_version": 1,
                        "player": controller,
                        "_actor": controller,
                        "_phase": "choose",
                        "_pending_separations": (),
                        "_piles": piles,
                        "_choose_index": next_idx,
                        "_chosen_piles": chosen_piles,
                    }
                )
                return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))
            return SemanticChoiceCompletion(
                intents=(
                    MakeAnExampleIntent(
                        actor=controller,
                        chosen_piles=chosen_piles,
                        reason=MAKE_AN_EXAMPLE_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Unknown Make an Example continuation phase: {phase!r}")


# ---------------------------------------------------------------------------
# 2. Master of Ceremonies
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MasterOfCeremoniesChoiceHandler:
    operation: str = MASTER_OF_CEREMONIES_OP
    handler_id: str = MASTER_OF_CEREMONIES_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_opponent_choice"
    rule_references: tuple[str, ...] = ("101.4", "111.10a", "603.2")
    capability_dependencies: tuple[str, ...] = (MASTER_OF_CEREMONIES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_48_version",
        "_actor",
        "_phase",
        "_pending_opponents",
        "_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "opponent", "legal_choices")
    mutation_path: tuple[str, ...] = ("zones", "tokens")
    replay_fixture: str = "master-of-ceremonies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_108",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_48_version") != 1:
            raise SemanticChoiceError("Master of Ceremonies effect version is invalid")
        controller = effect.get("_actor") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Master of Ceremonies requires a valid controller")

        phase = effect.get("_phase", "init")
        query = getattr(context, "query", None)

        if phase == "init":
            opps = ordered_opponents(query, controller)
            if not opps:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_active_opponents"),
                    continuation_effect=FrozenMap(
                        {
                            "op": MASTER_OF_CEREMONIES_OP,
                            "p2_b3_48_version": 1,
                            "_actor": controller,
                            "_phase": "done_empty",
                        }
                    ),
                )
            first_opp = opps[0]
            continuation = FrozenMap(
                {
                    "op": MASTER_OF_CEREMONIES_OP,
                    "p2_b3_48_version": 1,
                    "player": first_opp,
                    "_actor": controller,
                    "_phase": "choose",
                    "_pending_opponents": opps,
                    "_choices": (),
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="begin_master_of_ceremonies_choices",
                    prepend_effects=(continuation,),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose":
            pending = tuple(effect.get("_pending_opponents") or ())
            if not pending:
                raise SemanticChoiceError("Master of Ceremonies choose phase has no pending opponents")
            opp = pending[0]
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "choose",
                    "_pending_opponents": pending,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{MASTER_OF_CEREMONIES_NAME}: {opp}, choose money, friends, or secrets."
                    ),
                    choice=ScalarChoice(
                        field_name="choice",
                        legal_values=MASTER_OF_CEREMONIES_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": MASTER_OF_CEREMONIES_NAME,
                            "opponent": opp,
                            "legal_choices": MASTER_OF_CEREMONIES_CHOICES,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Master of Ceremonies phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        if effect.get("p2_b3_48_version") != 1:
            raise SemanticChoiceError("Master of Ceremonies continuation version is invalid")
        controller = effect.get("_actor")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Master of Ceremonies continuation lacks controller")

        phase = effect.get("_phase")
        if phase == "done_empty":
            return SemanticChoiceCompletion(
                intents=(MasterOfCeremoniesIntent(actor=controller, choices=()),),
                prepend_effects=(),
            )

        if phase == "choose":
            pending = tuple(effect.get("_pending_opponents") or ())
            if not pending:
                raise SemanticChoiceError("Master of Ceremonies continuation has no pending opponents")
            opp = pending[0]
            if not isinstance(response, Mapping) or "choice" not in response:
                raise SemanticChoiceError("Master of Ceremonies response missing choice")
            chosen = response.get("choice")
            if type(chosen) is not str or chosen not in MASTER_OF_CEREMONIES_CHOICES:
                raise SemanticChoiceError(
                    f"Invalid choice {chosen!r}; must be one of {MASTER_OF_CEREMONIES_CHOICES}"
                )
            choices = tuple(effect.get("_choices") or ()) + ((opp, chosen),)
            remaining = pending[1:]
            if remaining:
                next_effect = FrozenMap(
                    {
                        "op": MASTER_OF_CEREMONIES_OP,
                        "p2_b3_48_version": 1,
                        "player": remaining[0],
                        "_actor": controller,
                        "_phase": "choose",
                        "_pending_opponents": remaining,
                        "_choices": choices,
                    }
                )
                return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))
            return SemanticChoiceCompletion(
                intents=(
                    MasterOfCeremoniesIntent(
                        actor=controller,
                        choices=choices,
                        reason=MASTER_OF_CEREMONIES_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Unknown Master of Ceremonies continuation phase: {phase!r}")


P2_B3_48_CHOICE_HANDLERS: tuple[Any, ...] = (
    MakeAnExampleChoiceHandler(),
    MasterOfCeremoniesChoiceHandler(),
)


# === p2_b4_55_choices ===
def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def _extract_color(response: Any) -> str:
    if isinstance(response, str):
        norm = normalize_color(response)
        if norm is None:
            raise SemanticChoiceError(f"Illegal color for {SUDDEN_DEMISE_NAME}: {response!r}")
        return norm[0]
    if isinstance(response, Mapping):
        for key in ("chosen_color", "color", "value", "choice"):
            if key in response and response[key] is not None:
                return _extract_color(response[key])
    raise SemanticChoiceError(f"Unsupported color response: {type(response).__name__}")


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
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
        for key in (
            field_name,
            "chosen_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "selected_ref",
            "object_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Sudden Demise — choose a color, deal X damage to each creature of it
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SuddenDemiseChoiceHandler:
    operation: str = SUDDEN_DEMISE_OP
    handler_id: str = SUDDEN_DEMISE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.choose_color_deal_x_damage"
    rule_references: tuple[str, ...] = (
        "105.1",
        "105.2",
        "105.4",
        "120.3",
        "608.2c",
        "608.2d",
        "704.5g",
    )
    capability_dependencies: tuple[str, ...] = (SUDDEN_DEMISE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_55_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "x_value",
        "chosen_color",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = ("cards.marked_damage", "players.stats")
    replay_fixture: str = "sudden_demise_choose_color"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_175",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_55_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_55_version for {SUDDEN_DEMISE_NAME}")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        if "chosen_color" in effect and effect.get("chosen_color") is not None:
            chosen_color = _extract_color(effect["chosen_color"])
            intent = SuddenDemiseIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_color=chosen_color,
                x_value=x_value,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_color_choice",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="chosen_color",
            legal_values=COLOR_CHOICES,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose a color for {SUDDEN_DEMISE_NAME} (X={x_value}).",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": SUDDEN_DEMISE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "legal_colors": COLOR_CHOICES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SUDDEN_DEMISE_OP,
                    "p2_b4_55_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        chosen_color = _extract_color(response)
        turn_seq = _current_turn_sequence(context)
        intent = SuddenDemiseIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            chosen_color=chosen_color,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Tempt with Immortality — tempting offer graveyard reanimation
# ---------------------------------------------------------------------------

def _freeze_decisions(decisions: Any) -> tuple[dict[str, Any], ...]:
    out: list[dict[str, Any]] = []
    for entry in decisions or ():
        if isinstance(entry, Mapping):
            out.append(
                {
                    "player": str(entry.get("player") or ""),
                    "accepted": bool(entry.get("accepted", False)),
                    "chosen_ref": entry.get("chosen_ref"),
                }
            )
        elif isinstance(entry, (list, tuple)) and len(entry) >= 3:
            out.append(
                {
                    "player": str(entry[0]),
                    "accepted": bool(entry[1]),
                    "chosen_ref": entry[2],
                }
            )
    return tuple(out)


def _decisions_to_tuples(decisions: tuple[dict[str, Any], ...]) -> tuple[tuple[str, bool, str | None], ...]:
    return tuple(
        (str(d["player"]), bool(d["accepted"]), str(d["chosen_ref"]) if d.get("chosen_ref") else None)
        for d in decisions
    )


def _build_opponent_finalize_intent(
    *,
    controller: str,
    source_ref: str,
    source_oid: str,
    decisions: tuple[dict[str, Any], ...],
    turn_seq: int,
) -> TemptWithImmortalityFinalizeOpponentsIntent:
    accepted_entries = tuple(
        (str(d["player"]), str(d["chosen_ref"]))
        for d in decisions
        if d.get("accepted") and d.get("chosen_ref")
    )
    return TemptWithImmortalityFinalizeOpponentsIntent(
        controller=controller,
        source_ref=source_ref,
        source_object_id=source_oid,
        accepted_entries=accepted_entries,
        decisions=_decisions_to_tuples(decisions),
        turn_sequence=turn_seq,
    )


def _next_opponent_effect(
    *,
    controller: str,
    source_oid: str,
    source_ref: str,
    opponent_queue: tuple[str, ...],
    opponent_decisions: tuple[dict[str, Any], ...],
) -> FrozenMap:
    return FrozenMap(
        {
            "op": TEMPT_WITH_IMMORTALITY_OP,
            "p2_b4_55_version": 1,
            "_actor": controller,
            "_source_object_id": source_oid,
            "_source_ref": source_ref,
            "phase": "opponent_offer",
            "opponent_queue": opponent_queue,
            "opponent_decisions": tuple(FrozenMap(d) for d in opponent_decisions),
        }
    )


def _next_bonus_effect(
    *,
    controller: str,
    source_oid: str,
    source_ref: str,
    bonus_remaining: int,
) -> FrozenMap:
    return FrozenMap(
        {
            "op": TEMPT_WITH_IMMORTALITY_OP,
            "p2_b4_55_version": 1,
            "_actor": controller,
            "_source_object_id": source_oid,
            "_source_ref": source_ref,
            "phase": "controller_bonus",
            "bonus_remaining": bonus_remaining,
        }
    )


@dataclass(frozen=True, slots=True)
class TemptWithImmortalityChoiceHandler:
    operation: str = TEMPT_WITH_IMMORTALITY_OP
    handler_id: str = TEMPT_WITH_IMMORTALITY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tempting_offer_reanimate"
    rule_references: tuple[str, ...] = (
        "101.4",
        "400.7",
        "608.2c",
        "608.2d",
        "701.1",
        "701.4",
    )
    capability_dependencies: tuple[str, ...] = (TEMPT_WITH_IMMORTALITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_55_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "phase",
        "opponent_queue",
        "opponent_decisions",
        "bonus_remaining",
        "controller_first_ref",
        "opponent_choices",
        "controller_bonus_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "phase",
        "deciding_player",
        "legal_refs",
        "prior_decisions",
        "bonus_remaining",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "cards.controller", "players.stats")
    replay_fixture: str = "tempt_with_immortality_offer"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_175",)

    def _prepare_presupplied(
        self,
        effect: Mapping[str, Any],
        context: Any,
        controller: str,
        source_oid: str,
        source_ref: str,
        turn_seq: int,
    ) -> SemanticChoicePreparation:
        intents: list[Any] = []
        used_controller_refs: set[str] = set()
        controller_legal = legal_graveyard_creatures(context, controller)

        first_ref = effect.get("controller_first_ref")
        if first_ref is not None and str(first_ref):
            first_ref_str = str(first_ref)
            if first_ref_str not in controller_legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard creature for {controller}: {first_ref_str}"
                )
            used_controller_refs.add(first_ref_str)
            intents.append(
                TemptWithImmortalityReanimateIntent(
                    controller=controller,
                    target_player=controller,
                    source_ref=source_ref,
                    source_object_id=source_oid,
                    chosen_ref=first_ref_str,
                    phase="controller_first",
                    turn_sequence=turn_seq,
                )
            )

        opp_choices_raw = effect.get("opponent_choices") or {}
        if not isinstance(opp_choices_raw, Mapping):
            raise SemanticChoiceError("opponent_choices must be a mapping")
        opponents = opponents_in_turn_order(context, controller)
        decisions: list[dict[str, Any]] = []
        accepted_count = 0
        for opp in opponents:
            raw_choice = opp_choices_raw.get(opp)
            chosen_ref = str(raw_choice) if raw_choice else None
            if chosen_ref is not None:
                opp_legal = legal_graveyard_creatures(context, opp)
                if chosen_ref not in opp_legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard creature for {opp}: {chosen_ref}"
                    )
                decisions.append({"player": opp, "accepted": True, "chosen_ref": chosen_ref})
                accepted_count += 1
            else:
                decisions.append({"player": opp, "accepted": False, "chosen_ref": None})

        intents.append(
            _build_opponent_finalize_intent(
                controller=controller,
                source_ref=source_ref,
                source_oid=source_oid,
                decisions=tuple(decisions),
                turn_seq=turn_seq,
            )
        )

        bonus_refs_raw = effect.get("controller_bonus_refs") or ()
        for b_ref in list(bonus_refs_raw)[:accepted_count]:
            b_ref_str = str(b_ref)
            if not b_ref_str:
                continue
            if b_ref_str not in controller_legal or b_ref_str in used_controller_refs:
                raise SemanticChoiceError(
                    f"Illegal bonus graveyard creature for {controller}: {b_ref_str}"
                )
            used_controller_refs.add(b_ref_str)
            intents.append(
                TemptWithImmortalityReanimateIntent(
                    controller=controller,
                    target_player=controller,
                    source_ref=source_ref,
                    source_object_id=source_oid,
                    chosen_ref=b_ref_str,
                    phase="controller_bonus",
                    turn_sequence=turn_seq,
                )
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=tuple(intents),
            auto_continue=AutoContinue(
                reason="presupplied_tempting_offer",
                prepend_effects=(),
            ),
        )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_55_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_55_version for {TEMPT_WITH_IMMORTALITY_NAME}"
            )
        controller = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if any(
            k in effect
            for k in ("controller_first_ref", "opponent_choices", "controller_bonus_refs")
        ):
            return self._prepare_presupplied(
                effect, context, controller, source_oid, source_ref, turn_seq
            )

        phase = str(effect.get("phase") or "controller_first")

        if phase == "controller_first":
            legal = legal_graveyard_creatures(context, controller)
            opponents = opponents_in_turn_order(context, controller)
            if not legal:
                prepend = (
                    (
                        _next_opponent_effect(
                            controller=controller,
                            source_oid=source_oid,
                            source_ref=source_ref,
                            opponent_queue=opponents,
                            opponent_decisions=(),
                        ),
                    )
                    if opponents
                    else ()
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(),
                    auto_continue=AutoContinue(
                        reason="controller_graveyard_empty",
                        prepend_effects=prepend,
                    ),
                )
            choice = ObjectChoice(
                field_name="chosen_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{TEMPT_WITH_IMMORTALITY_NAME}: Return a creature card from "
                    "your graveyard to the battlefield."
                ),
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEMPT_WITH_IMMORTALITY_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "phase": "controller_first",
                        "deciding_player": controller,
                        "legal_refs": legal,
                        "prior_decisions": (),
                        "bonus_remaining": 0,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEMPT_WITH_IMMORTALITY_OP,
                        "p2_b4_55_version": 1,
                        "_actor": controller,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "phase": "controller_first",
                        "opponent_queue": opponents,
                        "opponent_decisions": (),
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        if phase == "opponent_offer":
            queue = tuple(str(p) for p in (effect.get("opponent_queue") or ()))
            decisions = _freeze_decisions(effect.get("opponent_decisions"))
            if not queue:
                finalize_intent = _build_opponent_finalize_intent(
                    controller=controller,
                    source_ref=source_ref,
                    source_oid=source_oid,
                    decisions=decisions,
                    turn_seq=turn_seq,
                )
                accepted_count = len(finalize_intent.accepted_entries)
                prepend = (
                    (
                        _next_bonus_effect(
                            controller=controller,
                            source_oid=source_oid,
                            source_ref=source_ref,
                            bonus_remaining=accepted_count,
                        ),
                    )
                    if accepted_count > 0
                    else ()
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(finalize_intent,),
                    auto_continue=AutoContinue(
                        reason="all_opponents_decided",
                        prepend_effects=prepend,
                    ),
                )
            current_opp = queue[0]
            rest = queue[1:]
            opp_legal = legal_graveyard_creatures(context, current_opp)
            if not opp_legal:
                updated_decisions = decisions + (
                    {"player": current_opp, "accepted": False, "chosen_ref": None},
                )
                if rest:
                    return SemanticChoicePreparation(
                        request=None,
                        continuation_effect=None,
                        preparation_intents=(),
                        auto_continue=AutoContinue(
                            reason="opponent_graveyard_empty",
                            prepend_effects=(
                                _next_opponent_effect(
                                    controller=controller,
                                    source_oid=source_oid,
                                    source_ref=source_ref,
                                    opponent_queue=rest,
                                    opponent_decisions=updated_decisions,
                                ),
                            ),
                        ),
                    )
                finalize_intent = _build_opponent_finalize_intent(
                    controller=controller,
                    source_ref=source_ref,
                    source_oid=source_oid,
                    decisions=updated_decisions,
                    turn_seq=turn_seq,
                )
                accepted_count = len(finalize_intent.accepted_entries)
                prepend = (
                    (
                        _next_bonus_effect(
                            controller=controller,
                            source_oid=source_oid,
                            source_ref=source_ref,
                            bonus_remaining=accepted_count,
                        ),
                    )
                    if accepted_count > 0
                    else ()
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(finalize_intent,),
                    auto_continue=AutoContinue(
                        reason="opponent_graveyard_empty_finalize",
                        prepend_effects=prepend,
                    ),
                )

            choice = ObjectChoice(
                field_name="chosen_ref",
                legal_refs=opp_legal,
                zones=("graveyard",),
                minimum=0,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{TEMPT_WITH_IMMORTALITY_NAME}: {current_opp}, you may return "
                    "a creature card from your graveyard to the battlefield."
                ),
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEMPT_WITH_IMMORTALITY_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "phase": "opponent_offer",
                        "deciding_player": current_opp,
                        "legal_refs": opp_legal,
                        "prior_decisions": tuple(FrozenMap(d) for d in decisions),
                        "bonus_remaining": 0,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEMPT_WITH_IMMORTALITY_OP,
                        "p2_b4_55_version": 1,
                        "_actor": controller,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "phase": "opponent_offer",
                        "opponent_queue": queue,
                        "opponent_decisions": tuple(FrozenMap(d) for d in decisions),
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        if phase == "controller_bonus":
            bonus_remaining = max(0, int(effect.get("bonus_remaining", 0) or 0))
            if bonus_remaining <= 0:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(),
                    auto_continue=AutoContinue(
                        reason="no_bonus_remaining",
                        prepend_effects=(),
                    ),
                )
            legal = legal_graveyard_creatures(context, controller)
            if not legal:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(),
                    auto_continue=AutoContinue(
                        reason="controller_graveyard_empty_bonus",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="chosen_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{TEMPT_WITH_IMMORTALITY_NAME}: Return a creature card from "
                    f"your graveyard to the battlefield ({bonus_remaining} remaining)."
                ),
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEMPT_WITH_IMMORTALITY_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "phase": "controller_bonus",
                        "deciding_player": controller,
                        "legal_refs": legal,
                        "prior_decisions": (),
                        "bonus_remaining": bonus_remaining,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEMPT_WITH_IMMORTALITY_OP,
                        "p2_b4_55_version": 1,
                        "_actor": controller,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "phase": "controller_bonus",
                        "bonus_remaining": bonus_remaining,
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        raise SemanticChoiceError(
            f"Unsupported phase for {TEMPT_WITH_IMMORTALITY_NAME}: {phase!r}"
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        phase = str(effect.get("phase") or "controller_first")

        if phase == "controller_first":
            legal = legal_graveyard_creatures(context, controller)
            chosen_ref = _extract_optional_ref(response, "chosen_ref")
            if not chosen_ref or chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard creature for {controller}: {chosen_ref!r}"
                )
            intent = TemptWithImmortalityReanimateIntent(
                controller=controller,
                target_player=controller,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=chosen_ref,
                phase="controller_first",
                turn_sequence=turn_seq,
            )
            queue = tuple(str(p) for p in (effect.get("opponent_queue") or ()))
            prepend = (
                (
                    _next_opponent_effect(
                        controller=controller,
                        source_oid=source_oid,
                        source_ref=source_ref,
                        opponent_queue=queue,
                        opponent_decisions=(),
                    ),
                )
                if queue
                else ()
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=prepend,
            )

        if phase == "opponent_offer":
            queue = tuple(str(p) for p in (effect.get("opponent_queue") or ()))
            if not queue:
                raise SemanticChoiceError("No opponent remaining in opponent_offer phase")
            current_opp = queue[0]
            rest = queue[1:]
            decisions = _freeze_decisions(effect.get("opponent_decisions"))
            chosen_ref = _extract_optional_ref(response, "chosen_ref")
            if chosen_ref is not None:
                opp_legal = legal_graveyard_creatures(context, current_opp)
                if chosen_ref not in opp_legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard creature for {current_opp}: {chosen_ref!r}"
                    )
                updated_decisions = decisions + (
                    {"player": current_opp, "accepted": True, "chosen_ref": chosen_ref},
                )
            else:
                updated_decisions = decisions + (
                    {"player": current_opp, "accepted": False, "chosen_ref": None},
                )
            if rest:
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(
                        _next_opponent_effect(
                            controller=controller,
                            source_oid=source_oid,
                            source_ref=source_ref,
                            opponent_queue=rest,
                            opponent_decisions=updated_decisions,
                        ),
                    ),
                )
            finalize_intent = _build_opponent_finalize_intent(
                controller=controller,
                source_ref=source_ref,
                source_oid=source_oid,
                decisions=updated_decisions,
                turn_seq=turn_seq,
            )
            accepted_count = len(finalize_intent.accepted_entries)
            prepend = (
                (
                    _next_bonus_effect(
                        controller=controller,
                        source_oid=source_oid,
                        source_ref=source_ref,
                        bonus_remaining=accepted_count,
                    ),
                )
                if accepted_count > 0
                else ()
            )
            return SemanticChoiceCompletion(
                intents=(finalize_intent,),
                prepend_effects=prepend,
            )

        if phase == "controller_bonus":
            bonus_remaining = max(0, int(effect.get("bonus_remaining", 0) or 0))
            legal = legal_graveyard_creatures(context, controller)
            chosen_ref = _extract_optional_ref(response, "chosen_ref")
            if not chosen_ref or chosen_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal bonus graveyard creature for {controller}: {chosen_ref!r}"
                )
            intent = TemptWithImmortalityReanimateIntent(
                controller=controller,
                target_player=controller,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_ref=chosen_ref,
                phase="controller_bonus",
                turn_sequence=turn_seq,
            )
            remaining_after = bonus_remaining - 1
            prepend = (
                (
                    _next_bonus_effect(
                        controller=controller,
                        source_oid=source_oid,
                        source_ref=source_ref,
                        bonus_remaining=remaining_after,
                    ),
                )
                if remaining_after > 0
                else ()
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=prepend,
            )

        raise SemanticChoiceError(
            f"Unsupported phase for {TEMPT_WITH_IMMORTALITY_NAME}: {phase!r}"
        )


P2_B4_55_CHOICE_HANDLERS = (
    SuddenDemiseChoiceHandler(),
    TemptWithImmortalityChoiceHandler(),
)


__all__ = [
    "P2_B4_55_CHOICE_HANDLERS",
    "SuddenDemiseChoiceHandler",
    "TemptWithImmortalityChoiceHandler",
]
