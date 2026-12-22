"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-03`` (``p2-sb-63``).

Covers 2 single-card bundles:
1. The Twelfth Doctor (``9ecf19ba-754e-4bb3-b526-fe9df87a0f08``, ``{3}{U}{R}``)
   - Static: "The first spell you cast from anywhere other than your hand each turn has
     demonstrate." (CR 702.144, 707.10; Scryfall 2023-10-13.)
   - Trigger: "Whenever you copy a spell, put a +1/+1 counter on The Twelfth Doctor."
     (CR 707.10, 122.1a.)
2. The Valeyard (``ed202f1d-3511-45f4-bfbc-e6b76d4311d1``, ``{2}{U}{B}{R}``)
   - Static replacement: "If an opponent would face a villainous choice, they face that
     choice an additional time." (CR 701.55, 614.)
   - Static voting rule: "While voting, you may vote an additional time." (CR 701.38.)
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.villainous_choice import Action, VillainousInstruction, VillainousProgram
from quorune.compiler.vote import compile_vote
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.static_control_twelfth_valeyard_runtime import (
    TWELFTH_DOCTOR_COPY_TRIGGER_OP,
    TWELFTH_DOCTOR_DEMONSTRATE_OP,
    TWELFTH_DOCTOR_NAME,
    TWELFTH_DOCTOR_ORACLE_ID,
    TwelfthDoctorCopyCounterIntent,
    TwelfthDoctorDemonstrateIntent,
    VALEYARD_NAME,
    VALEYARD_ORACLE_ID,
    VALEYARD_VILLAINOUS_OP,
    VALEYARD_VOTE_OP,
    ValeyardVoteApplyIntent,
    bind_p2_b3_03_effect,
    twelfth_doctor_demonstrate_available_this_turn,
    twelfth_doctor_has_demonstrate_grant,
    twelfth_doctor_qualifies_for_demonstrate,
    valeyard_additional_villainous_choices,
    valeyard_augment_villainous_effect,
    valeyard_extra_vote_bonus,
    valeyard_vote_counts,
)

_ROOT = Path(__file__).resolve().parents[1]
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_63.json"


def _make_engine(db: CardDatabase) -> CommanderEngine:
    deck_a = DeckDefinition(
        "SeatA",
        [DeckEntry(TWELFTH_DOCTOR_NAME, 1, "commander"), DeckEntry(VALEYARD_NAME, 1), DeckEntry("Island", 40)],
        [TWELFTH_DOCTOR_NAME],
    )
    deck_b = DeckDefinition(
        "SeatB",
        [DeckEntry(VALEYARD_NAME, 1, "commander"), DeckEntry("Swamp", 40)],
        [VALEYARD_NAME],
    )
    return CommanderEngine.create(db, {"A": deck_a, "B": deck_b}, first_player="A", config=GameConfig(seed=63))


def _put_on_battlefield(
    engine: CommanderEngine,
    *,
    object_id: str,
    oracle_id: str,
    printed_name: str,
    seat: str,
    phased_out: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        phased_out=phased_out,
    )
    engine.state.cards[object_id] = card
    return card


def _fake_query(active_seats: tuple[str, ...] = ("A", "B")) -> SimpleNamespace:
    return SimpleNamespace(seats=active_seats, active_seats=active_seats)


def _fake_context(actor: str, stack_ref: str, active_seats: tuple[str, ...] = ("A", "B")) -> SimpleNamespace:
    return SimpleNamespace(actor=actor, stack_ref=stack_ref, query=_fake_query(active_seats))


def _fake_continuation(effect: dict, stack_ref: str) -> SimpleNamespace:
    return SimpleNamespace(effect=effect, stack_ref=stack_ref)


class TestP2Sb63WireAndRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_handlers_match_real_catalog_nodes(self) -> None:
        handlers: dict[str, object] = {}
        for h in discover_p2_face_handlers():
            if h.source.startswith("p2_wire_specs.p2_b3_03"):
                for fn in h.face_names:
                    handlers[fn] = h
        self.assertIn(TWELFTH_DOCTOR_NAME, handlers)
        self.assertIn(VALEYARD_NAME, handlers)

        for name, oid, expected_ops in (
            (TWELFTH_DOCTOR_NAME, TWELFTH_DOCTOR_ORACLE_ID, {TWELFTH_DOCTOR_DEMONSTRATE_OP, TWELFTH_DOCTOR_COPY_TRIGGER_OP}),
            (VALEYARD_NAME, VALEYARD_ORACLE_ID, {VALEYARD_VILLAINOUS_OP, VALEYARD_VOTE_OP}),
        ):
            rec = self.db.by_oracle_id(oid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.name, name)
            ir = compile_oracle_card(rec)
            self.assertEqual(len(ir.faces), 1)
            face = ir.faces[0]
            handler = handlers[name]
            matched_ops: set[str] = set()
            for node in face.nodes:
                for eff in node.effects or ():
                    if isinstance(eff, dict) and eff.get("op"):
                        matched_ops.add(eff["op"])
            self.assertIn(name, handler.face_names)
            self.assertTrue(
                expected_ops <= matched_ops,
                f"Expected ops {expected_ops} for {name}, got {matched_ops}",
            )

    def test_choice_registry_exposes_sb63_handlers(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (TWELFTH_DOCTOR_DEMONSTRATE_OP, VALEYARD_VOTE_OP):
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler)
            desc = reg.describe(op)
            self.assertEqual(desc["operation"], op)

    def test_local_cap_fragment_present(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.is_file())


class TestTheTwelfthDoctorP2Sb63(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_first_nonhand_spell_each_turn_qualifies(self) -> None:
        engine = _make_engine(self.db)
        engine.state.turn_sequence = 3
        self.assertFalse(twelfth_doctor_has_demonstrate_grant(engine.state, "A"))

        _put_on_battlefield(
            engine,
            object_id="doc-a",
            oracle_id=TWELFTH_DOCTOR_ORACLE_ID,
            printed_name=TWELFTH_DOCTOR_NAME,
            seat="A",
        )
        self.assertTrue(twelfth_doctor_demonstrate_available_this_turn(engine.state, "A"))
        self.assertFalse(twelfth_doctor_qualifies_for_demonstrate(engine.state, controller="A", from_zone="hand"))

        # Casting from hand does NOT consume the non-hand demonstrate slot.
        engine.state.events.append(
            {"kind": "spell.cast", "controller": "A", "turn": 3, "from_zone": "hand", "stack": "s-hand"}
        )
        self.assertTrue(twelfth_doctor_demonstrate_available_this_turn(engine.state, "A"))
        self.assertTrue(twelfth_doctor_qualifies_for_demonstrate(engine.state, controller="A", from_zone="exile"))

        # First non-hand spell qualifies both before and after logging its cast event.
        engine.state.events.append(
            {"kind": "spell.cast", "controller": "A", "turn": 3, "from_zone": "exile", "stack": "s-exile-1"}
        )
        self.assertFalse(twelfth_doctor_demonstrate_available_this_turn(engine.state, "A"))
        self.assertTrue(
            twelfth_doctor_qualifies_for_demonstrate(
                engine.state, controller="A", from_zone="exile", spell_stack_ref="s-exile-1"
            )
        )
        # Second non-hand spell in the same turn does NOT qualify.
        self.assertFalse(
            twelfth_doctor_qualifies_for_demonstrate(
                engine.state, controller="A", from_zone="command", spell_stack_ref="s-cmd-2"
            )
        )

    def test_demonstrate_decline_copies_nothing(self) -> None:
        engine = _make_engine(self.db)
        doc = _put_on_battlefield(
            engine,
            object_id="doc-a",
            oracle_id=TWELFTH_DOCTOR_ORACLE_ID,
            printed_name=TWELFTH_DOCTOR_NAME,
            seat="A",
        )
        orig = StackItem(
            stack_id="orig-1",
            ref="orig-1",
            kind="spell",
            controller="A",
            label="Test Spell",
            card_object_id=None,
            context={"x_value": 3, "kicked": True},
        )
        engine.state.stack.append(orig)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(TWELFTH_DOCTOR_DEMONSTRATE_OP)
        bound = bind_p2_b3_03_effect(
            engine,
            StackItem(
                stack_id="trig-1",
                ref="trig-1",
                kind="trigger",
                controller="A",
                label="Demonstrate",
                card_object_id=None,
                context={"original_stack_ref": "orig-1"},
            ),
            {"op": TWELFTH_DOCTOR_DEMONSTRATE_OP, "p2_b3_03_version": 1, "player": "$controller"},
        )
        prep = handler.prepare(bound, _fake_context("A", "trig-1"))
        self.assertEqual(prep.request.choice.legal_values, ("copy", "decline"))
        comp = handler.complete(_fake_continuation(dict(prep.continuation_effect), "trig-1"), {"choice": "decline"}, _fake_query())
        self.assertEqual(len(comp.intents), 1)
        _, result = execute_creation_intent(engine, comp.intents[0])
        self.assertFalse(result["copied"])
        self.assertEqual(len(engine.state.stack), 1)
        self.assertEqual(dict(getattr(doc, "counters", {})).get("+1/+1", 0), 0)

    def test_demonstrate_copy_stack_order_and_counter_trigger(self) -> None:
        engine = _make_engine(self.db)
        doc = _put_on_battlefield(
            engine,
            object_id="doc-a",
            oracle_id=TWELFTH_DOCTOR_ORACLE_ID,
            printed_name=TWELFTH_DOCTOR_NAME,
            seat="A",
        )
        perm_card = _put_on_battlefield(
            engine,
            object_id="perm-1",
            oracle_id=VALEYARD_ORACLE_ID,
            printed_name=VALEYARD_NAME,
            seat="A",
        )
        perm_card.zone = "stack"
        orig = StackItem(
            stack_id="orig-1",
            ref="orig-1",
            kind="spell",
            controller="A",
            label=VALEYARD_NAME,
            card_object_id="perm-1",
            targets=("target-a",),
            context={"x_value": 4, "kicked": True, "modes": ("m1",)},
        )
        engine.state.stack.append(orig)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(TWELFTH_DOCTOR_DEMONSTRATE_OP)
        eff = {
            "op": TWELFTH_DOCTOR_DEMONSTRATE_OP,
            "p2_b3_03_version": 1,
            "player": "A",
            "trigger_stack_ref": "trig-1",
            "original_stack_ref": "orig-1",
        }
        prep1 = handler.prepare(eff, _fake_context("A", "trig-1"))
        comp1 = handler.complete(_fake_continuation(dict(prep1.continuation_effect), "trig-1"), {"choice": "copy"}, _fake_query())
        self.assertEqual(len(comp1.prepend_effects), 1)

        prep2 = handler.prepare(dict(comp1.prepend_effects[0]), _fake_context("A", "trig-1"))
        self.assertEqual(prep2.request.choice.legal_values, ("B",))
        comp2 = handler.complete(_fake_continuation(dict(prep2.continuation_effect), "trig-1"), {"choice": "B"}, _fake_query())
        self.assertEqual(len(comp2.intents), 1)

        _, res = execute_creation_intent(engine, comp2.intents[0])
        self.assertTrue(res["copied"])
        # Stack order from bottom to top: original, controller's copy, opponent's copy.
        self.assertEqual(
            [si.stack_id for si in engine.state.stack],
            ["orig-1", res["controller_copy"], res["opponent_copy"]],
        )
        self.assertEqual(engine.state.stack[1].controller, "A")
        self.assertEqual(engine.state.stack[2].controller, "B")
        # Copies preserve X, kicked, modes, and mark permanent spells as becoming tokens.
        for copy_item in engine.state.stack[1:]:
            self.assertEqual(copy_item.context["x_value"], 4)
            self.assertTrue(copy_item.context["kicked"])
            self.assertEqual(copy_item.context["modes"], ("m1",))
            self.assertTrue(copy_item.context["becomes_token"])
        # Only controller A's copy puts a +1/+1 counter on A's Twelfth Doctor.
        self.assertEqual(doc.counters.get("+1/+1"), 1)

    def test_copy_counter_intent_ignores_opponent_copy_and_respects_projection(self) -> None:
        engine = _make_engine(self.db)
        doc = _put_on_battlefield(
            engine,
            object_id="doc-a",
            oracle_id=TWELFTH_DOCTOR_ORACLE_ID,
            printed_name=TWELFTH_DOCTOR_NAME,
            seat="A",
        )
        execute_creation_intent(
            engine,
            TwelfthDoctorCopyCounterIntent(
                actor="A",
                source_object_id="doc-a",
                source_logical_object_id=doc.logical_object_id,
                copied_by="B",
                copied_spell_ref="opp-copy",
            ),
        )
        self.assertEqual(dict(getattr(doc, "counters", {})).get("+1/+1", 0), 0)

        execute_creation_intent(
            engine,
            TwelfthDoctorCopyCounterIntent(
                actor="A",
                source_object_id="doc-a",
                source_logical_object_id=doc.logical_object_id,
                copied_by="A",
                copied_spell_ref="self-copy",
            ),
        )
        self.assertEqual(doc.counters.get("+1/+1"), 1)

        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("A", pkt["state"]["players"])
        self.assertIn("hand_n", pkt["state"]["players"]["B"])


class TestTheValeyardP2Sb63(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_villainous_choice_extra_only_for_opponents_and_stacks(self) -> None:
        engine = _make_engine(self.db)
        _put_on_battlefield(
            engine,
            object_id="val-a1",
            oracle_id=VALEYARD_ORACLE_ID,
            printed_name=VALEYARD_NAME,
            seat="A",
        )
        self.assertEqual(valeyard_additional_villainous_choices(engine.state, "A"), 0)
        self.assertEqual(valeyard_additional_villainous_choices(engine.state, "B"), 1)

        # Phased-out copy does not apply.
        _put_on_battlefield(
            engine,
            object_id="val-a2-phased",
            oracle_id=VALEYARD_ORACLE_ID,
            printed_name=VALEYARD_NAME,
            seat="A",
            phased_out=True,
        )
        self.assertEqual(valeyard_additional_villainous_choices(engine.state, "B"), 1)

        # Second active Valeyard stacks additively.
        _put_on_battlefield(
            engine,
            object_id="val-a3",
            oracle_id=VALEYARD_ORACLE_ID,
            printed_name=VALEYARD_NAME,
            seat="A",
        )
        self.assertEqual(valeyard_additional_villainous_choices(engine.state, "B"), 2)

        program = VillainousProgram(first=(Action.DRAW,), second=(Action.LOSE_LIFE,))
        bound = program.compile(("A", "B"))
        aug_bound = valeyard_augment_villainous_effect(engine.state, bound)
        self.assertEqual(aug_bound["counts"], {"A": 1, "B": 3})

        inst = VillainousInstruction(program, each_player=True)
        unbound = inst.compile()
        aug_unbound = valeyard_augment_villainous_effect(engine.state, unbound, players=("A", "B"))
        self.assertEqual(aug_unbound["additional"], {"B": 2})

    def test_voting_extra_vote_for_controller_only_and_choice_handler(self) -> None:
        engine = _make_engine(self.db)
        _put_on_battlefield(
            engine,
            object_id="val-a1",
            oracle_id=VALEYARD_ORACLE_ID,
            printed_name=VALEYARD_NAME,
            seat="A",
        )
        self.assertEqual(valeyard_extra_vote_bonus(engine.state, "A"), 1)
        self.assertEqual(valeyard_extra_vote_bonus(engine.state, "B"), 0)

        counts = valeyard_vote_counts(engine.state, ("A", "B"))
        self.assertEqual(counts, {"A": 2, "B": 1})
        vote_eff = compile_vote("Starting with you, each player votes for time or money.", controller="A", vote_counts=counts)
        self.assertEqual(dict(vote_eff["vote_counts"]), {"A": 2, "B": 1})

        # Optional: controller may choose to use 0 extra votes.
        self.assertEqual(valeyard_vote_counts(engine.state, ("A", "B"), extra_used_by={"A": 0}), {"A": 1, "B": 1})

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(VALEYARD_VOTE_OP)
        prep = handler.prepare(
            {"op": VALEYARD_VOTE_OP, "p2_b3_03_version": 1, "player": "A", "bonus_votes": 1},
            _fake_context("A", "vote-1"),
        )
        self.assertEqual(prep.request.choice.legal_values, ("0", "1"))
        handler.complete(_fake_continuation(dict(prep.continuation_effect), "vote-1"), {"choice": "1"}, _fake_query())
        with self.assertRaises(SemanticChoiceError):
            handler.complete(_fake_continuation(dict(prep.continuation_effect), "vote-1"), {"choice": "2"}, _fake_query())

        _, tally_res = execute_creation_intent(
            engine,
            ValeyardVoteApplyIntent(
                actor="A",
                vote_label="time or money",
                base_ballots=(("A", ("time", "time")), ("B", ("money",))),
                extra_votes_used=("A",),
            ),
        )
        self.assertEqual(tally_res["tallies"], {"time": 2, "money": 1})


if __name__ == "__main__":
    unittest.main()
