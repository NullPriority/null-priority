"""Recovered regression cases from test_discover_rules."""
import scenario_protocol_fixture as scenario
from tests.test_discover_rules import (
    ETALI,
    InheritedNativeFixture,
    unittest,
)
from native_database_fixture import native_database_teardown


class DiscoverNativeTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition,DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'discover.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
            ROOT/'tests/fixtures/discover-cards.json',ROOT/'tests/fixtures/cascade-cards.json',
            ROOT/'tests/fixtures/state-based-destination-cards.json',
            ROOT/'tests/fixtures/conditional-exile-cards.json',
            ROOT/'tests/fixtures/qualified-spell-ordinal-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Discover',[DeckEntry('Generic Bound Commander',1,'commander'),
            DeckEntry('Generic Bound Plains',30)],['Generic Bound Commander'])

    tearDownClass = native_database_teardown()

    def closed(self,card):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.semantics import SemanticRegistry
        program=compile_best_available_card_program(self.db,self.db.by_oracle_id(card.oracle_id),
            semantic_registry=SemanticRegistry(),capability_registry=self.registry,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])

    def test_ordinary_discover_exhaustion_records_the_last_qualifying_exile_without_casting_it(self):
        """CR 701.57a, 701.57b, 701.57c."""
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        for index, (last, expected) in enumerate((("Forest", "terminal"), ("Trumpeting Carnosaur", None))):
            with self.subTest(last=last):
                session = H.session(self, 949820 + index)
                engine = session.engine
                library = session.state.players["A"].zones["library"]
                for oid in tuple(library):
                    engine.move_card(oid, "outside", log=False)
                terminal = H.add(self, engine, last, zone="library", ref="terminal")
                previous = H.add(self, engine, "Island", zone="library", ref="previous")
                library[:] = [terminal.object_id, previous.object_id]
                target = H.add(self, engine, "Generic Bound Body", seat="B", ref="BLOCKER")
                spell = H.add(self, engine, "Daring Discovery", zone="hand")
                self.closed(spell)
                action = H.ready(self, session, spell, {"R": 2, "C": 4})
                H.checkpoint(self, session)
                result = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(H.resolve(self, session))
                event, = [row for row in session.state.events if row.code == "library.discover"]
                self.assertEqual((expected, 2, 2), tuple(event.details[field] for field in (
                    "discovered_card", "exiled_count", "bottom_count",
                )))
                self.assertNotIn("discovered_mana_value", event.details)
                self.assertCountEqual(session.state.players["A"].zones["library"],
                                      [terminal.object_id, previous.object_id])
                H.replay(self, session, load=True)


class FixedTopExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "fixed-top-exile.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "discover-cards.json", "global-alternative-cost-cards.json",
            "morph-rules-cards.json", "prototype-cards.json", "chosen-impulse-access-cards.json",
            "declared-impulse-access-cards.json", "end-step-impulse-access-cards.json",
            "resolving-top-play-cards.json", "distinct-sacrifice-cards.json", "captured-draw-cast-cards.json",
            "draw-rules-cards.json", "fixed-top-order-cards.json", "paid-sacrifice-creature-stat-cards.json",
            "bargain-cards.json", "external-entry-tapped-cards.json", "revealed-entry-followup-cards.json",
            "counter-doubling-cards.json", "counter-placement-event-cards.json", "fixed-extra-turn-cards.json")], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixed top exile witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def options(self, session):
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]

    def cast_result(self, session, card, targets=()):
        option, = [row for row in self.options(session) if row["card"] == card.ref]
        cast = {"cost_option": option["id"]}
        if targets:
            cast["targets"] = list(targets)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "cast": cast})
        self.assertTrue(result.ok, result.summary)

    def test_election_casts_in_reverse_offer_order_and_stops_at_two(self):
        from quorune.record import authoritative_state_hash

        game = self.session(77191009)
        self.add(game.engine, "Plargg and Nassari")
        cards = {seat: self.add(game.engine, "Grizzly Bears", seat=seat, zone="library",
                                ref="reverse-election-" + seat) for seat in "ABCD"}
        previous = game.state.turn_order[game.state.turn_order.index("A") - 1]
        game.state.last_normal_turn_player = previous
        scenario.prepare_checkpoint(self, game, actor=previous, active=previous)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertTrue(game.act("pilot:A", {"action_id":"choose", "choice":"B"}).ok)
        self.assertTrue(game.act("pilot:B", {"action_id":"choose", "objects":[cards["C"].ref]}).ok)
        refs = [row["card"] for row in self.options(game)]
        self.assertCountEqual(refs, [cards[seat].ref for seat in "ABD"])
        by_ref = {c.ref: c for c in cards.values()}
        first, last = by_ref[refs[-1]], by_ref[refs[0]]
        self.cast_result(game, first)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(first.object_id, game.state.stack[-1].card_object_id)
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        row, = [r for r in self.options(game) if r["card"] == last.ref]
        self.assertFalse(game.act("pilot:A", {"action_id":"choose", "choice":"cast",
                         "cast":{"card":cards["C"].ref, "cost_option":row["id"]}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_result(game, last)
        self.assertEqual([first.object_id, last.object_id], [s.card_object_id for s in game.state.stack])
        self.assertEqual("exile", game.state.cards[cards["C"].object_id].zone)
        self.replay(game, load=True)


class EtaliNonlandExileAndPoisonTests(InheritedNativeFixture, unittest.TestCase):
    options = FixedTopExileTests.options

    cast_result = FixedTopExileTests.cast_result

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        selections = {
            "discover-cards.json": {"Etali, Primal Conqueror // Etali, Primal Sickness", "Forest", "Grizzly Bears", "Lightning Bolt", "Twincast"},
            "combat-defending-player-cards.json": {"Cloudshift", "Isamaru, Hound of Konda", "Plains", "Sol Ring"},
            "activated-self-transform-cards.json": {"Bala Ged Recovery // Bala Ged Sanctuary"},
            "activation-public-state-cards.json": {"Disfigure"},
            "additional-conditional-modifier-cards.json": {"Swords to Plowshares"},
        }
        paths = []
        for filename, names in selections.items():
            payload = json.loads((fixtures / filename).read_bytes())
            payload["cards"] = [card for card in payload["cards"] if card["name"] in names]
            assert {card["name"] for card in payload["cards"]} == names
            ids = {card["oracle_id"] for card in payload["cards"]}
            payload["rulings"] = [row for row in payload.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / filename
            path.write_text(json.dumps(payload), encoding="utf-8")
            paths.append(path)
        database = folder / "etali-typed-witness.sqlite3"
        build_fixture_database(paths, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Etali linked resolution", [DeckEntry(commander, 1, "commander"),
                                                              DeckEntry("Plains", 30)], [commander])

    def libraries(self, game, windows):
        for seat in "ABCD":
            for object_id in tuple(game.state.players[seat].zones["library"]):
                game.engine.move_card(object_id, "outside", log=False)
        return {seat: tuple(reversed([
            self.add(game.engine, names[index], seat=seat, zone="library", ref=f"exile-window-{seat}-{index}")
            for index in reversed(range(len(names)))
        ])) for seat, names in windows.items()}

    def return_front(self, game):
        etali = self.add(game.engine, ETALI)
        etali.active_face = ETALI
        flicker = self.add(game.engine, "Cloudshift", zone="hand")
        self.assert_closed(game, etali)
        self.assert_closed(game, flicker)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, actor="A", active="B", mana={"W": 1})
        self.cast(game, "A", flicker, [etali.ref])
        self.resolve_top(game)
        current = game.state.cards[etali.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertIn(current.active_face, (None, ETALI))
        self.assertEqual("triggered_ability", game.state.stack[-1].kind)

    def reject(self, game, seat, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        count = len(game.commands)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual((before, count), (authoritative_state_hash(game.state), len(game.commands)))

    def test_etali_rejects_same_ref_after_exile_round_trip(self):
        game = self.session(577_020_009)
        windows = self.libraries(game, {"A": ("Grizzly Bears",), "C": ("Sol Ring",)})
        self.return_front(game)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        card, = windows["A"]
        offer, = [row for row in self.options(game) if row["card"] == card.ref]
        command = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": offer["id"]}}
        current = self.replay(game, load=True)
        self.assertTrue(current.act("pilot:A", command).ok)
        self.assertEqual(card.object_id, current.state.stack[-1].card_object_id)
        self.assertEqual("semantic.choice", current.state.pending_decision.kind)
        original = game.state.cards[card.object_id].logical_object_id
        game.engine.move_card(card.object_id, "graveyard", log=False)
        game.engine.move_card(card.object_id, "exile", log=False)
        returned = game.state.cards[card.object_id]
        self.assertEqual(offer["card"], returned.ref)
        self.assertNotEqual(original, returned.logical_object_id)
        self.reject(game, "A", command)
