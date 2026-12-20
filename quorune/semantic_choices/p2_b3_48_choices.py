"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-108``
(``p2-b3-48``).

1. ``MakeAnExampleChoiceHandler`` — Multi-phase handler:
   - ``init``: identifies active opponents in APNAP order who control at least
     one creature on the battlefield.
   - ``separate``: prompts each such opponent (via ``ObjectChoice``, min 0,
     max N) to place creatures into ``pile_1``; the remaining creatures form
     ``pile_2`` (piles can be empty).
   - ``choose``: prompts the spell's controller (via ``ScalarChoice``) to
     choose ``"pile_1"`` or ``"pile_2"`` for each opponent.
   - Emits ``MakeAnExampleIntent`` so each opponent sacrifices the creatures in
     their chosen pile.

2. ``MasterOfCeremoniesChoiceHandler`` — Multi-phase handler:
   - ``init``: identifies active opponents in APNAP order.
   - ``choose``: prompts each opponent (via ``ScalarChoice``) to choose
     ``"money"``, ``"friends"``, or ``"secrets"``.
   - Emits ``MasterOfCeremoniesIntent`` to apply the symmetric rewards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_48_runtime import (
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
