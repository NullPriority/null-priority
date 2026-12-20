"""Original Saga creature and its exact one-shot creature-entry counter."""
from quorune.rules.capabilities import read_capability_registry_document
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.next_creature_cast_entry_model import CAPABILITY, FIELD
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


NAME = "Summon: Fenrir"
FIXTURE = ROOT / "tests/fixtures/next-creature-cast-entry-cards.json"


class NextCreatureCastEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "next-creature-cast.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fenrir", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def act(self, game, seat, command):
        outcome = game.act("pilot:" + seat, command)
        self.assertTrue(outcome.ok, outcome.summary)

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        saga = self.add(game.engine, NAME, zone="hand")
        doubles = self.add(game.engine, "Doubling Season")
        land = self.add(game.engine, "Forest", zone="library", ref="fenrir-private-find")
        hidden = self.add(game.engine, "Grizzly Bears", zone="library", ref="fenrir-private-nonland")
        for card in (saga, doubles):
            self.assert_closed(game, card)
        return game, saga, land, hidden

    def set_up_cast(self, game, saga, *, mana=None, chapter_reply=None):
        self.prepare(game, mana=mana or {"C": 8, "G": 6, "U": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", saga)
        decision = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        triggers = {item.normalized_event_id: item.ref
                    for batch in game.state.pending_trigger_batches
                    for item in batch.items}
        self.assertEqual({"saga.chapter.1", "saga.chapter.2"}, set(triggers))
        command = {"action_id": "order", "triggers": [triggers["saga.chapter.1"], triggers["saga.chapter.2"]]}
        self.reject(game, "D", command)
        self.act(game, "A", command)
        self.assertEqual("saga.chapter.2", game.state.stack[-1].context["event"])
        self.assertEqual(2, game.state.cards[saga.object_id].counters["lore"])
        if chapter_reply is not None:
            self.cast_for(game, "B", chapter_reply, [game.state.stack[-1].ref])
            self.resolve_top(game)
        else:
            self.resolve_top(game)
        decision = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (decision.kind, decision.actors))

    def finish_search(self, game, land=None, hidden=None):
        if hidden is not None:
            for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                projection = json.dumps(game.packet(principal, full=True))
                self.assertNotIn(hidden.ref, projection)
                if land is not None:
                    self.assertNotIn(land.ref, projection)
            self.reject(game, "A", {"action_id": "choose", "search_cards": [hidden.ref]})
        refs = [] if land is None else [land.ref]
        command = {"action_id": "choose", "search_cards": refs}
        self.reject(game, "B", command)
        old = game.state.players["A"].stats.get("shuffle_count", 0)
        self.act(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(old + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        if land is not None:
            fetched = game.state.cards[land.object_id]
            self.assertEqual(("battlefield", "A", True), (fetched.zone, fetched.controller, fetched.tapped))

    def waiting(self, game):
        return [row for row in game.state.delayed_triggers if FIELD in row.condition and row.active]

    def advance_to_final_chapter(self, game, saga):
        ordinary = {
            "priority": {"action_id": "pass"},
            "combat.attackers": {"action_id": "attack", "attackers": {}},
            "combat.blockers": {"action_id": "block", "blocks": {}},
        }
        for _ in range(180):
            if any(item.context.get("event") == "saga.chapter.3" for item in game.state.stack):
                self.assertEqual(3, game.state.cards[saga.object_id].counters["lore"])
                self.assertEqual("battlefield", game.state.cards[saga.object_id].zone)
                return
            principal, = game.pending_principals()
            decision = game.state.pending_decision
            if decision.kind == "cleanup.discard":
                context = game.packet(principal, full=True)["decision"]["ctx"]
                cards = [row["id"] for row in context["hand"][:context["count"]]]
                command = {"action_id": "discard", "cards": cards}
            else:
                self.assertIn(decision.kind, ordinary)
                command = ordinary[decision.kind]
            self.act(game, principal.removeprefix("pilot:"), command)
        self.fail("The final Saga chapter did not trigger")

    def test_original_chapters_order_private_search_and_tied_greatest_draw(self):
        game, saga, land, hidden = self.world(71402031)
        self.add(game.engine, "Centaur Courser", seat="C")
        foreign = self.add(game.engine, "Spectral Sailor", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        noncreature = self.add(game.engine, "Sol Ring", zone="hand")
        first = self.add(game.engine, "Llanowar Elves", zone="hand")
        later = self.add(game.engine, "Grizzly Bears", zone="hand")
        for card in (foreign, noncreature, first, later):
            self.assert_closed(game, card)

        self.set_up_cast(game, saga)
        game = self.replay(game, load=True)
        self.finish_search(game, land, hidden)
        self.assertEqual(1, len(self.waiting(game)))
        self.cast_for(game, "B", foreign)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.waiting(game)))
        self.cast_for(game, "A", noncreature)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.waiting(game)))
        self.cast_for(game, "A", first)
        creature, delayed = game.state.stack
        self.assertEqual((first.object_id, "A", "triggered_ability"),
                         (creature.card_object_id, delayed.controller, delayed.kind))
        self.assertFalse(self.waiting(game))
        self.resolve_top(game)
        self.assertEqual([delayed.ref], game.state.stack[-1].context[FIELD]["sources"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[first.object_id].counters["+1/+1"])
        self.cast_for(game, "A", later)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("+1/+1", game.state.cards[later.object_id].counters)
        self.advance_to_final_chapter(game, saga)
        before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        self.replay(game, load=True)

    def test_each_separate_counter_leaves_no_grant_for_a_later_cast(self):
        for serial, branch in enumerate(("chapter", "delayed", "creature")):
            with self.subTest(branch=branch):
                game, saga, _, hidden = self.world(71402041 + serial)
                response = self.add(game.engine, "Counterspell" if branch == "creature" else "Stifle",
                                    seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B", ref="fenrir-response-island-1")
                self.add(game.engine, "Island", seat="B", ref="fenrir-response-island-2")
                first = self.add(game.engine, "Llanowar Elves", zone="hand")
                later = self.add(game.engine, "Grizzly Bears", zone="hand")
                self.assert_closed(game, response)
                self.set_up_cast(game, saga, chapter_reply=response if branch == "chapter" else None)
                self.finish_search(game, hidden=hidden)
                self.assertEqual(branch != "chapter", bool(self.waiting(game)))
                self.cast_for(game, "A", first)
                if branch != "chapter":
                    first_item, delayed = game.state.stack
                    self.cast_for(game, "B", response, [first_item.ref if branch == "creature" else delayed.ref])
                    self.resolve_top(game)
                    game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                subject = game.state.cards[first.object_id]
                self.assertEqual("graveyard" if branch == "creature" else "battlefield", subject.zone)
                self.assertNotIn("+1/+1", subject.counters)
                self.assertFalse(self.waiting(game))
                self.cast_for(game, "A", later)
                self.assertIsNone(self.resolve(game))
                self.assertNotIn("+1/+1", game.state.cards[later.object_id].counters)
                self.replay(game, load=True)

    def test_copied_delayed_result_accumulates_without_marking_the_spell_copy(self):
        game, saga, _, hidden = self.world(71402051)
        resonator = self.add(game.engine, "Strionic Resonator")
        duplicate = self.add(game.engine, "Double Major", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        for card in (resonator, duplicate, first, bounce):
            self.assert_closed(game, card)
        self.set_up_cast(game, saga)
        self.finish_search(game, hidden=hidden)
        self.cast_for(game, "B", bounce, [saga.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[saga.object_id].zone)
        self.assertEqual(1, len(self.waiting(game)))
        self.cast_for(game, "A", first)
        creature, delayed = game.state.stack
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        action, = [row for row in actions if row["id"].startswith("activate:" + resonator.ref + ":")]
        self.act(game, "A", {"action_id": action["id"], "pay": "auto", "targets": [delayed.ref]})
        for _ in range(3):
            self.resolve_top(game)
        current, = game.state.stack
        self.assertEqual(creature.ref, current.ref)
        self.assertEqual(2, len(current.context[FIELD]["sources"]))
        self.cast_for(game, "A", duplicate, [creature.ref])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(choices))
        self.assertNotEqual(choices[0]["source"], choices[1]["source"])
        command = {"action_id": "choose", "replacement": choices[0]["id"]}
        self.reject(game, "C", command)
        game = self.replay(game, load=True)
        self.act(game, "A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.state.cards[first.object_id].counters["+1/+1"])
        copies = [game.state.cards[obj] for obj in game.state.players["A"].zones["battlefield"]
                  if game.state.cards[obj].object_kind == "token"]
        token, = copies
        self.assertNotIn("+1/+1", token.counters)
        self.replay(game, load=True)

    def test_waiting_trigger_expires_and_opponent_greatest_prevents_final_draw(self):
        game, saga, _, hidden = self.world(71402061)
        self.add(game.engine, "Craw Wurm", seat="D")
        self.add(game.engine, "Forest", ref="fenrir-green-source")
        first = self.add(game.engine, "Llanowar Elves", zone="hand")
        self.set_up_cast(game, saga)
        self.finish_search(game, hidden=hidden)
        self.assertEqual(1, len(self.waiting(game)))
        self.advance_to_final_chapter(game, saga)
        self.assertFalse(self.waiting(game))
        before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        self.cast_for(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("+1/+1", game.state.cards[first.object_id].counters)
        self.replay(game, load=True)

    def test_withdrawn_owner_leaves_exact_siblings_and_rejects_noncreature_cast_mutant(self):
        card = self.db.lookup(NAME)
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, True, True], [node.exact for node in original.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == CAPABILITY)
        row.update(status="blocked", blockers=["withheld delayed creature-cast entry"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual([True, False, True], [node.exact for node in partial.faces[0].nodes])

        from quorune import trigger_processing
        from quorune.rules.spell_cast_events import SpellCastEvent
        with patch.object(trigger_processing, "next_creature_cast_entry_matches",
                          side_effect=lambda trigger, context: SpellCastEvent.from_context(context).controller == trigger.controller):
            with self.assertRaises((ValueError, AssertionError)):
                self.test_original_chapters_order_private_search_and_tied_greatest_draw()
