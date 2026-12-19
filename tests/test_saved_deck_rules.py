"""Native rule support for cards in the saved-deck playtest lists."""

from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import TURN_STEPS
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_self_public_zone_casting as witnesses


CARDS = (
    "Wedding Announcement // Wedding Festivity", "Ashiok, Dream Render", "Wash Away",
    "Osgir, the Reconstructor", "Damping Sphere", "Unlicensed Hearse",
)


class SavedDeckCardRulesTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = witnesses.SelfPublicZoneRuntimeTests.session
    add = witnesses.SelfPublicZoneRuntimeTests.add
    checkpoint = witnesses.SelfPublicZoneRuntimeTests.checkpoint
    resolve = witnesses.SelfPublicZoneRuntimeTests.resolve
    replay = witnesses.SelfPublicZoneRuntimeTests.replay
    cast = witnesses.SelfPublicZoneRuntimeTests.cast
    assert_closed = witnesses.SelfPublicZoneRuntimeTests.assert_closed

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        database = Path(cls.temporary.name) / "saved-deck-rules.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/library-search-rules-cards.json",
            ROOT / "tests/fixtures/saved-deck-rules-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Saved deck rules", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def prepare(self, session, **kwargs):
        session.state.config.semantic_policy = "trusted_only"
        witnesses.SelfPublicZoneRuntimeTests.prepare(self, session, **kwargs)

    def activation(self, session, source, *, seat="A"):
        for _ in range(16):
            if session.state.priority_player == seat:
                break
            self.assertTrue(session.act(session.pending_principals()[0], {"action_id": "pass"}).ok)
        actions = session.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

    def perform(self, session, action, *, seat="A", **choices):
        response = session.act("pilot:" + seat, {"action_id": action["id"], "pay": "auto", **choices})
        self.assertTrue(response.ok, response.summary)
        return response

    def test_all_six_cards_admit_as_capability_closed(self):
        for index, name in enumerate(CARDS):
            with self.subTest(card=name):
                session = self.session(951100 + index)
                source = self.add(session.engine, name, zone="hand")
                self.assert_closed(session, source)

    def test_wedding_rewards_attack_history_and_only_transforms_after_the_trigger(self):
        for attacked in (False, True):
            with self.subTest(attacked=attacked):
                session = self.session(951120 + attacked)
                engine = session.engine
                source = self.add(engine, CARDS[0], ref="wedding-announcement")
                attackers = [self.add(engine, "Generic Bound Body", ref=f"wedding-attacker-{index}")
                             for index in range(2)]
                source.counters["invitation"] = 2
                self.prepare(session)
                if attacked:
                    for attacker in attackers:
                        engine._record_turn_history(
                            "creature_attacked", actor="A", object_incarnation=attacker.logical_object_id,
                            target="B", target_kind="player", types=("creature",), token=False,
                        )
                before = len(session.state.players["A"].zones["hand"])
                engine.permissions.invalidate_current()
                engine.state.pending_decision = None
                engine.state.phase_index = TURN_STEPS.index(("ending", "end_step"))
                engine._enter_step()
                engine.pump()
                self.assertEqual(2, source.counters["invitation"])
                self.checkpoint(session)
                self.resolve(session)
                current = session.state.cards[source.object_id]
                self.assertEqual(3, current.counters["invitation"])
                self.assertEqual("Wedding Festivity", engine._effective_card_data(current)["name"])
                self.assertEqual(before + int(attacked), len(session.state.players["A"].zones["hand"]))
                self.assertEqual(int(not attacked), sum(card.is_token and card.printed_name == "Human Token"
                    for card in session.state.cards.values()))
                self.replay(session)

    def test_ashiok_mills_the_selected_player_then_exiles_each_opponents_graveyard(self):
        session = self.session(951130)
        engine = session.engine
        source = self.add(engine, CARDS[1])
        source.counters["loyalty"] = 5
        opponent = self.add(engine, "Generic Bound Body", seat="C", zone="graveyard", ref="ashiok-opposing-grave")
        own = self.add(engine, "Generic Bound Body", zone="graveyard", ref="ashiok-own-grave")
        self.prepare(session)
        self.checkpoint(session)
        before = len(session.state.players["B"].zones["library"])
        action, = self.activation(session, source)
        self.perform(session, action, targets=["B"])
        self.resolve(session)
        self.assertEqual(4, session.state.cards[source.object_id].counters["loyalty"])
        self.assertEqual(before - 4, len(session.state.players["B"].zones["library"]))
        self.assertFalse(session.state.players["B"].zones["graveyard"])
        self.assertEqual("exile", session.state.cards[opponent.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[own.object_id].zone)
        self.replay(session)

    def test_ashiok_blocks_an_opponents_own_search_and_allows_the_controllers_tutor(self):
        for actor in ("A", "B"):
            with self.subTest(actor=actor):
                session = self.session(951131 + (actor == "B"))
                ashiok = self.add(session.engine, CARDS[1])
                ashiok.counters["loyalty"] = 5
                tutor = self.add(session.engine, "Demonic Tutor", seat=actor, zone="hand")
                self.prepare(session, actor=actor, active=actor, mana={"C": 1, "B": 1})
                self.checkpoint(session)
                self.cast(session, actor, tutor)
                decision = self.resolve(session)
                if actor == "A":
                    self.assertIsNotNone(decision)
                    self.assertEqual("semantic.search", decision.kind)
                else:
                    self.assertIsNone(decision)
                    self.assertEqual("graveyard", session.state.cards[tutor.object_id].zone)
                self.replay(session)

    def test_osgir_requires_exact_mana_value_when_paying_and_copies_the_exiled_card_twice(self):
        session = self.session(951145)
        engine = session.engine
        source = self.add(engine, CARDS[3], ref="osgir")
        ring = self.add(engine, "Sol Ring", zone="graveyard", ref="osgir-paid-ring")
        self.prepare(session, mana={"C": 2})
        self.checkpoint(session)
        action = next(row for row in self.activation(session, source) if row.get("id", "").endswith(":ab3"))
        before = authoritative_state_hash(session.state)
        wrong = session.act("pilot:A", {"action_id": action["id"], "x": 2, "cost_cards": [ring.ref], "pay": "auto"})
        self.assertFalse(wrong.ok, wrong.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.perform(session, action, x=1, cost_cards=[ring.ref])
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual("exile", session.state.cards[ring.object_id].zone)
        self.resolve(session)
        self.assertEqual(2, sum(card.is_token and card.zone == "battlefield" and card.printed_name == "Sol Ring"
                                for card in session.state.cards.values()))
        self.replay(session)

    def test_hearse_counts_only_its_linked_cards_that_are_still_exiled(self):
        session = self.session(951150)
        engine = session.engine
        source = self.add(engine, CARDS[5], ref="hearse")
        cards = [self.add(engine, "Generic Bound Body", seat="B", zone="graveyard", ref=f"hearse-card-{index}")
                 for index in range(2)]
        self.add(engine, "Generic Bound Body", seat="B", zone="exile", ref="unlinked-exile")
        self.prepare(session)
        self.checkpoint(session)
        exile = next(row for row in self.activation(session, source) if row.get("id", "").endswith(":ab1"))
        self.perform(session, exile, targets=[card.ref for card in cards])
        self.resolve(session)
        self.assertEqual("2", engine._effective_card_data(source)["power"])
        self.assertEqual("2", engine._effective_card_data(source)["toughness"])
        self.replay(session)
        engine.move_card(cards[0].object_id, "graveyard", reason="Return the linked card for the test")
        self.assertEqual("1", engine._effective_card_data(source)["power"])
        self.assertEqual("1", engine._effective_card_data(source)["toughness"])

    def test_damping_sphere_replaces_multimana_and_keeps_the_affected_players_order_choice(self):
        for doubling, colorless in ((False, 1), (True, 1), (True, 2)):
            with self.subTest(doubling=doubling, colorless=colorless):
                session = self.session(951160 + colorless + 2 * doubling)
                engine = session.engine
                self.add(engine, CARDS[4], seat="B")
                tomb = self.add(engine, "Ancient Tomb", ref="damping-tomb")
                if doubling:
                    self.add(engine, "Mana Reflection")
                self.prepare(session)
                self.checkpoint(session)
                action, = self.activation(session, tomb)
                choices = {"land_mana_replacement_output": {"C": colorless}} if doubling else {}
                self.perform(session, action, **choices)
                self.assertEqual(colorless, session.state.players["A"].mana_pool["C"])
                self.assertEqual(38, session.state.players["A"].life)
                self.replay(session)

    def test_damping_sphere_prices_each_players_other_spells_this_turn(self):
        session = self.session(951172)
        engine = session.engine
        self.add(engine, CARDS[4], seat="B")
        first = self.add(engine, "Sol Ring", zone="hand", ref="first-sphere-spell")
        second = self.add(engine, "Sol Ring", zone="hand", ref="second-sphere-spell")
        self.prepare(session, mana={"C": 3})
        self.checkpoint(session)
        self.cast(session, "A", first)
        self.resolve(session)
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": f"cast:{second.ref}", "pay": "manual", "payment": {"C": 1}})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.cast(session, "A", second)
        self.resolve(session)
        self.assertEqual(0, session.state.players["A"].mana_pool["C"])
        self.assertEqual("battlefield", session.state.cards[second.object_id].zone)
        self.replay(session)
