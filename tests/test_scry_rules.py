from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
import uuid
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.scry_templates import fixed_scry_effect_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.node_capability_shapes import fixed_scry_node_capabilities
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.scry import LibraryPartitionRound
from quorune.semantics import SemanticProgram
from scripts.build_test_database import build_fixture_database


SCRY_CAPABILITY = "library.scry.fixed_controller"


class ScryCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()
        cls.base = CardRecord(
            oracle_id="fixture:fixed-scry-base",
            name="Fixed Scry Base",
            mana_cost="{U}",
            mana_value=1.0,
            type_line="Sorcery",
            oracle_text="Scry 1.",
            power=None,
            toughness=None,
            loyalty=None,
            defense=None,
            colors=("U",),
            color_identity=("U",),
            keywords=(),
            produced_mana=(),
            layout="normal",
            released_at="2026-01-01",
            legalities={"commander": "legal"},
            faces=(),
            raw={},
        )

    def fixture(self, text: str = "Scry 3."):
        return replace(
            self.base,
            oracle_id="fixture:fixed-scry",
            name="Fixed Scry Fixture",
            oracle_text=text,
            type_line="Sorcery",
            keywords=(),
        )

    def test_fixed_scry_compiles_capability_closed(self):
        for text in ("Scry 3.", "You scry 3."):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    self.fixture(text),
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status)
                node = ir.faces[0].nodes[0]
                self.assertEqual("scry-controller-v1", node.template_id)
                self.assertEqual(1, node.span.line)
                self.assertEqual((SCRY_CAPABILITY,), node.capability_dependencies)
                self.assertEqual(
                    ({"op": "scry", "player": "$controller", "count": 3},),
                    node.effects,
                )
        for text in ("Target player scries 3.", "You scry X.", "You scry 3, then draw a card."):
            with self.subTest(text=text):
                self.assertIsNone(fixed_scry_effect_template(text))

    def test_fixed_scry_shape_is_closed(self):
        valid = ({"op": "scry", "player": "$controller", "count": 2},)
        self.assertEqual(
            (SCRY_CAPABILITY,),
            fixed_scry_node_capabilities(
                effects=valid,
                target_schema=None,
                mechanic_ids=("scry",),
            ),
        )
        for effects, target, mechanics in (
            (({**valid[0], "count": True},), None, ("scry",)),
            (({**valid[0], "count": 0},), None, ("scry",)),
            (({**valid[0], "player": "$target.0"},), None, ("scry",)),
            (({**valid[0], "extra": 1},), None, ("scry",)),
            (valid, {"zones": ["player"]}, ("scry",)),
            (valid, None, ()),
        ):
            with self.subTest(effects=effects, target=target, mechanics=mechanics):
                self.assertEqual(
                    (),
                    fixed_scry_node_capabilities(
                        effects=effects,
                        target_schema=target,
                        mechanic_ids=mechanics,
                    ),
                )

    def test_scry_capability_gate_mutant_is_killed(self):
        def assert_exact() -> None:
            ir = compile_oracle_card(
                self.fixture(),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            self.assertEqual("exact", ir.status)
            self.assertEqual(
                (SCRY_CAPABILITY,),
                ir.faces[0].nodes[0].capability_dependencies,
            )

        assert_exact()
        with patch(
            "quorune.rules.effect_node_capabilities.fixed_scry_node_capabilities",
            return_value=(),
        ):
            with self.assertRaises(AssertionError):
                assert_exact()


class ScryRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=True,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.priority_player = None
        return session

    def begin_scry(
        self,
        session,
        *,
        seat: str = "A",
        count: int = 3,
        expect_decision: bool = True,
    ) -> tuple[str, ...]:
        engine = session.engine
        expected = (
            tuple(
                engine.state.cards[object_id].ref
                for object_id in reversed(
                    engine.state.players[seat].zones["library"][-count:]
                )
            )
            if count
            else ()
        )
        card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.is_card_object
            and card.zone not in {"command", "outside", "library"}
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        key = f"test:scry:{seat}:{count}"
        program = SemanticProgram(
            key=key,
            label=f"Scry {count}",
            effects=[{"op": "scry", "player": seat, "count": count}],
            destination="graveyard",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id=uuid.uuid4().hex,
            ref=f"S-scry-{seat}-{count}",
            kind="spell",
            controller=seat,
            label=program.label,
            card_object_id=card.object_id,
            semantic_key=key,
            default_destination="graveyard",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            program.effects,
            program.destination,
            note="typed Scry regression",
        )
        if expect_decision:
            self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        session.commands.clear()
        session.decisions.clear()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        return expected

    def test_scry_orders_top_and_bottom_and_replays_exactly(self):
        session = self.session(73001)
        expected = self.begin_scry(session)
        schema = session.state.pending_decision.payload_by_actor["A"][
            "legal_actions"
        ][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual("library_bottom", schema["destination"])
        self.assertEqual(list(expected), schema["legal_refs"])
        top = (expected[2], expected[0])
        bottom = (expected[1],)
        accepted = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(top), "bottom": list(bottom)},
                "plan": "FILTER_DRAW",
                "reason": "Choose both Scry groups and their exact order.",
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        library = session.state.players["A"].zones["library"]
        self.assertEqual(list(top), [
            session.state.cards[object_id].ref
            for object_id in reversed(library[-2:])
        ])
        self.assertEqual(bottom[0], session.state.cards[library[0]].ref)
        with tempfile.TemporaryDirectory() as temporary:
            record = Path(temporary) / "scry"
            session.save(record)
            replay = replay_record(record, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)

    def test_scry_zero_has_no_event_and_positive_empty_library_completes_event(self):
        zero = self.session(73002)
        self.begin_scry(zero, count=0, expect_decision=False)
        self.assertIsNone(zero.state.pending_decision)
        self.assertFalse(
            any(event.code == "library.scry" for event in zero.state.events)
        )

        empty = self.session(73003)
        engine = empty.engine
        for object_id in list(engine.state.players["A"].zones["library"]):
            engine.move_card(object_id, "graveyard", log=False)
        self.begin_scry(empty, count=3, expect_decision=False)
        self.assertIsNone(empty.state.pending_decision)
        self.assertTrue(
            any(event.code == "library.scry" for event in empty.state.events)
        )

    def test_scry_response_and_stale_library_fail_before_mutation(self):
        malformed = self.session(73004)
        expected = self.begin_scry(malformed)
        before = authoritative_state_hash(malformed.state)
        rejected = malformed.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {
                    "top": [expected[0], expected[0]],
                    "bottom": list(expected[1:]),
                },
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(malformed.state))

        stale = self.session(73005)
        expected = self.begin_scry(stale)
        library = stale.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        before = authoritative_state_hash(stale.state)
        rejected = stale.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(expected), "bottom": []},
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(stale.state))

    def test_scry_more_than_library_uses_every_card(self):
        session = self.session(73006)
        engine = session.engine
        library = engine.state.players["A"].zones["library"]
        for object_id in list(library[:-2]):
            engine.move_card(object_id, "graveyard", log=False)
        expected = self.begin_scry(session, count=20)
        self.assertEqual(2, len(expected))
        accepted = session.act(
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": [], "bottom": list(reversed(expected))},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(
            list(reversed(expected)),
            [engine.state.cards[object_id].ref for object_id in library],
        )

    def test_four_player_scry_is_private_and_seat_scoped(self):
        session = self.session(73007, players=4)
        expected = self.begin_scry(session, seat="C", count=7)
        owner = session.packet("pilot:C", full=True)
        previews = {row["id"]: row for row in owner["decision"]["ctx"]["preview_cards"]}
        self.assertEqual(set(expected), set(previews))
        self.assertTrue(all(row.get("cid") and row.get("artwork_seat") == "C" for row in previews.values()))
        self.assertEqual(5, len(owner["state"]["players"]["C"]["known_top"]))
        self.assertTrue(all(ref not in str(session.packet("spectator", full=True)) for ref in expected))
        for seat in "ABD":
            packet = str(session.packet(f"pilot:{seat}", full=True))
            self.assertTrue(all(ref not in packet for ref in expected))
        self.assertEqual(["C"], session.state.pending_decision.actors)
        accepted = session.act(
            "pilot:C",
            {
                "action_id": "choose",
                "cards": {"top": [expected[1]], "bottom": [expected[0], *expected[2:]]},
            },
        )
        self.assertTrue(accepted.ok, accepted.summary)
        for seat in "ABD":
            packet = str(session.packet(f"pilot:{seat}", full=True))
            self.assertTrue(all(ref not in packet for ref in expected))

    def test_scry_short_library_cannot_expand_under_pending_choice(self):
        session = self.session(73014)
        engine = session.engine
        library = engine.state.players["A"].zones["library"]
        removed = list(library[:-2])
        for key in removed:
            engine.move_card(key, "graveyard", log=False)
        looked = self.begin_scry(session, count=3)
        self.assertEqual(2, len(looked))
        engine.move_card(removed[0], "library", position="bottom", log=False)
        # The old two-card prefix still matches. The requested three-card window does not.
        self.assertEqual(looked, tuple(engine.state.cards[k].ref for k in reversed(library[-2:])))
        before = authoritative_state_hash(engine.state)
        response = session.act("pilot:A", {
            "action_id": "choose",
            "cards": {"top": list(looked), "bottom": []},
        })
        self.assertFalse(response.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_simultaneous_scry_projects_together_and_moves_after_apnap(self):
        engine = self.session(73009, players=4).engine
        seats = tuple(engine.state.turn_order)
        start = seats.index(engine.state.active_player) if engine.state.active_player else 0
        order = seats[start:] + seats[:start]
        game = engine.state
        before = {s: list(game.players[s].zones["library"]) for s in order}
        round_ = LibraryPartitionRound.scry(engine, tuple(reversed(order)), 3)
        self.assertEqual((), round_.project(engine, "spectator"))
        for s in order:
            self.assertEqual(
                tuple((game.cards[k].ref, game.cards[k].printed_name)
                      for k in reversed(before[s][-3:])),
                round_.project(engine, s),
            )
        digest = authoritative_state_hash(game)
        responses = {}
        for s in order:
            a, b, c = [game.cards[k].ref for k in reversed(before[s][-3:])]
            responses[s] = {"cards": {"top": [c, a], "bottom": [b]}}
        with self.assertRaises(SemanticChoiceError):
            round_.choose(engine, order[-1], responses[order[-1]])
        for s in order:
            self.assertEqual(s, round_.pending)
            with self.assertRaises(SemanticChoiceError):
                round_.commit(engine)
            round_.choose(engine, s, responses[s])
            self.assertEqual((), round_.project(engine, s))
            self.assertEqual(digest, authoritative_state_hash(game))
        expected = {s: [v[-2], *v[:-3], v[-1], v[-3]] for s, v in before.items()}
        observed = []

        def observe(event, context):
            self.assertEqual("player.scried", event)
            observed.append(context["player"])
            for s in order:
                self.assertEqual(expected[s], engine.state.players[s].zones["library"])

        with patch.object(type(engine), "_dispatch_semantic_event", side_effect=observe):
            round_.commit(engine)
        self.assertEqual(list(order), observed)
        with self.assertRaises(SemanticChoiceError):
            round_.commit(engine)

    def test_fateseal_scopes_view_and_orders_only_bound_opponent(self):
        engine = self.session(73010, players=4).engine
        game = engine.state
        for owner in ("A", "spectator"):
            with self.assertRaises(SemanticChoiceError):
                LibraryPartitionRound.fateseal(engine, "A", owner, 4)
        before = {s: list(game.players[s].zones["library"]) for s in "ABCD"}
        digest = authoritative_state_hash(game)
        round_ = LibraryPartitionRound.fateseal(engine, "A", "C", 4)
        library = before["C"]
        expected = tuple((game.cards[k].ref, game.cards[k].printed_name)
                         for k in reversed(library[-4:]))
        self.assertEqual(expected, round_.project(engine, "A"))
        for viewer in ("B", "C", "D", "spectator"):
            self.assertEqual((), round_.project(engine, viewer))
        a, b, c, d = (r for r, _ in expected)
        cards = {"top": [d, b], "bottom": [c, a]}
        foreign = game.cards[before["D"][-1]].ref
        for viewer, response in (
            ("C", {"cards": cards}),
            ("A", {"cards": cards, "owner": "D"}),
            ("A", {"cards": {**cards, "top": [foreign, b]}}),
            ("A", {"cards": {**cards, "top": [c, b]}}),
        ):
            with self.assertRaises(SemanticChoiceError):
                round_.choose(engine, viewer, response)
            self.assertEqual(digest, authoritative_state_hash(game))
        round_.choose(engine, "A", {"cards": cards})
        with patch.object(type(engine), "_dispatch_semantic_event") as dispatch:
            round_.commit(engine)
        dispatch.assert_not_called()
        self.assertEqual((), round_.project(engine, "A"))
        self.assertEqual(
            [library[-3], library[-1], *library[:-4], library[-2], library[-4]],
            game.players["C"].zones["library"],
        )
        for s in "ABD":
            self.assertEqual(before[s], game.players[s].zones["library"])

    def test_fateseal_resume_rejects_different_scope_and_incarnation(self):
        engine = self.session(73012, players=4).engine
        round_ = LibraryPartitionRound.fateseal(engine, "B", "C", 2)
        data = json.loads(json.dumps(round_.private_checkpoint(engine)))
        expected = round_.project(engine, "B")
        for viewer, owner, count in (("A", "C", 2), ("B", "A", 2), ("B", "C", 1)):
            changed = LibraryPartitionRound.fateseal(engine, viewer, owner, count)
            with self.assertRaises(SemanticChoiceError):
                changed.restore(engine, data)
        resumed = LibraryPartitionRound.fateseal(engine, "B", "C", 2)
        with self.assertRaises(SemanticChoiceError):
            resumed.restore(engine, {**data, "scope": ["wrong-game", 0, None]})
        resumed.restore(engine, data)
        self.assertEqual(expected, resumed.project(engine, "B"))
        self.assertEqual((), resumed.project(engine, "C"))
        card = engine.state.cards[engine.state.players["C"].zones["library"][-1]]
        card.zone_change_counter += 1
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticChoiceError):
            resumed.project(engine, "B")
        with self.assertRaises(SemanticChoiceError):
            resumed.choose(engine, "B", {"cards": {"top": [], "bottom": [r for r, _ in expected]}})
        with self.assertRaises(SemanticChoiceError):
            LibraryPartitionRound.fateseal(engine, "B", "C", 2).restore(engine, data)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_simultaneous_zero_and_empty_library_event_distinction(self):
        engine = self.session(73013, players=4).engine
        seats = tuple(engine.apnap_order()[:2])
        first, last = seats
        for count in (-1, True, None):
            with self.assertRaises(SemanticChoiceError):
                LibraryPartitionRound.scry(engine, seats, count)
        for players in ((), (first, first), (first, "spectator")):
            with self.assertRaises(SemanticChoiceError):
                LibraryPartitionRound.scry(engine, players, 1)
        with patch.object(type(engine), "_dispatch_semantic_event") as dispatch:
            zero = LibraryPartitionRound.scry(engine, seats, 0)
            self.assertIsNone(zero.pending)
            zero.commit(engine)
            dispatch.assert_not_called()
        for key in list(engine.state.players[first].zones["library"]):
            engine.move_card(key, "graveyard", log=False)
        positive = LibraryPartitionRound.scry(engine, seats, 1)
        self.assertEqual(last, positive.pending)
        self.assertEqual((), positive.project(engine, first))
        (ref, _), = positive.project(engine, last)
        positive.choose(engine, last, {"cards": {"top": [], "bottom": [ref]}})
        with patch.object(type(engine), "_dispatch_semantic_event") as dispatch:
            positive.commit(engine)
        self.assertEqual([
            ("player.scried", {"player": first, "count": 1, "looked_count": 0}),
            ("player.scried", {"player": last, "count": 1, "looked_count": 1}),
        ], [call.args for call in dispatch.call_args_list])

    def test_partition_checkpoint_rejects_stale_and_rolls_back_dispatch(self):
        engine = self.session(73011, players=4).engine
        players = ("A", "C")
        original = LibraryPartitionRound.scry(engine, players, 2)

        def answer(round_):
            seat = round_.pending
            top, second = (r for r, _ in round_.project(engine, seat))
            round_.choose(engine, seat, {"cards": {"top": [second], "bottom": [top]}})

        answer(original)
        save = json.loads(json.dumps(original.private_checkpoint(engine)))
        resumed = LibraryPartitionRound.scry(engine, players, 2)
        with self.assertRaises(SemanticChoiceError):
            resumed.restore(engine, {**save, "answers": save["answers"] * 2})
        self.assertEqual(original.pending, save["windows"][1][0])
        self.assertEqual(resumed.pending, save["windows"][0][0])
        resumed.restore(engine, save)
        self.assertEqual((), resumed.project(engine, save["windows"][0][0]))
        self.assertEqual(original.pending, resumed.pending)
        answer(resumed)
        answer(original)
        library = engine.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        stale = authoritative_state_hash(engine.state)
        with self.assertRaises(SemanticChoiceError):
            resumed.commit(engine)
        self.assertEqual(stale, authoritative_state_hash(engine.state))
        library[-1], library[-2] = library[-2], library[-1]
        before = authoritative_state_hash(engine.state)
        with patch.object(type(engine), "_dispatch_semantic_event", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                resumed.commit(engine)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with self.assertRaisesRegex(RuntimeError, "rewind"):
            with engine.transaction():
                original.commit(engine)
                uninterrupted = authoritative_state_hash(engine.state)
                raise RuntimeError("rewind")
        resumed.commit(engine)
        self.assertEqual(uninterrupted, authoritative_state_hash(engine.state))

    def test_legacy_subset_response_preserves_historical_behavior(self):
        session = self.session(73008)
        expected = self.begin_scry(session, count=2)
        accepted = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": [expected[0]]},
        )
        self.assertTrue(accepted.ok, accepted.summary)
        library = session.state.players["A"].zones["library"]
        self.assertEqual(expected[0], session.state.cards[library[0]].ref)
        self.assertEqual(expected[1], session.state.cards[library[-1]].ref)


class ExplicitControllerScryNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "explicit-controller-scry.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "classic-flash-cards.json",
            fixtures / "attached-exile-activation-cards.json",
            fixtures / "fixed-scry-controller-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Explicit controller Scry", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def complete_private_scry(self, session, *, actor, decision):
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual([actor], decision.actors)
        schema = decision.payload_by_actor[actor]["legal_actions"][0]["choice_schema"]
        library = session.state.players[actor].zones["library"]
        expected = [session.state.cards[object_id].ref for object_id in reversed(library[-2:])]
        self.assertEqual("ordered_partition", schema["shape"])
        self.assertEqual(expected, schema["legal_refs"])
        owner = json.dumps(session.packet(f"pilot:{actor}", full=True))
        self.assertTrue(all(ref in owner for ref in expected))
        for seat in set("ABCD") - {actor}:
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertTrue(all(ref not in packet for ref in expected))
        choice = {"action_id": "choose", "cards": {"top": [expected[1]], "bottom": [expected[0]]}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", choice).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        resumed = self.replay(session, load=True)
        result = resumed.act(f"pilot:{actor}", choice)
        self.assertTrue(result.ok, result.summary)
        library = resumed.state.players[actor].zones["library"]
        self.assertEqual(expected[0], resumed.state.cards[library[0]].ref)
        self.assertEqual(expected[1], resumed.state.cards[library[-1]].ref)
        self.assertIsNone(self.resolve(resumed))
        self.replay(resumed, load=True)

    def test_actual_psychic_impetus_scries_for_the_new_aura_controller(self):
        session = self.session(701_220_041)
        engine = session.engine
        aura = self.add(engine, "Psychic Impetus", zone="hand")
        attacker = self.add(engine, "Generic Bound Body", seat="B")
        theft = self.add(engine, "Confiscate", seat="C", zone="hand")
        flash = self.add(engine, "Vedalken Orrery", seat="C")
        attacker.acquired_control_turn_count = -1
        for card in (aura, theft, flash):
            self.assert_closed(session, card)
        session.state.players["C"].mana_pool.update({"C": 8, "U": 4})
        self.prepare(session, mana={"C": 7, "U": 2})
        self.checkpoint(session)
        self.cast(session, "A", aura, [attacker.ref])
        self.assertIsNone(self.resolve(session))
        self.cast(session, "C", theft, [aura.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[aura.object_id]
        self.assertEqual(("A", "C", attacker.object_id), (current.owner, current.controller, current.attached_to))

        self.until(session, lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == "combat.attackers" and s.state.pending_decision.actors == ["B"])
        self.assertEqual("combat.attackers", session.packet("pilot:B", full=True)["decision"]["kind"])
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "C"}}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A"}})
        self.assertTrue(result.ok, result.summary)
        self.complete_private_scry(session, actor="C", decision=self.resolve(session))

    def test_actual_overwhelmed_apprentice_mills_each_opponent_then_scries_once(self):
        session = self.session(701_220_042)
        apprentice = self.add(session.engine, "Overwhelmed Apprentice", zone="hand")
        self.assert_closed(session, apprentice)
        self.prepare(session, mana={"U": 2})
        libraries = {seat: tuple(player.zones["library"]) for seat, player in session.state.players.items()}
        self.checkpoint(session)
        self.cast(session, "A", apprentice)
        decision = self.resolve(session)
        self.assertEqual(libraries["A"], tuple(session.state.players["A"].zones["library"]))
        for seat in "BCD":
            player = session.state.players[seat]
            self.assertEqual(libraries[seat][:-2], tuple(player.zones["library"]))
            self.assertTrue(set(libraries[seat][-2:]).issubset(player.zones["graveyard"]))
        self.complete_private_scry(session, actor="A", decision=decision)


if __name__ == "__main__":
    unittest.main()
