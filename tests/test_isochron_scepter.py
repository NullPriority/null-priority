"""Actual-card linked imprint and resolving copy witnesses."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.linked_exile_copy_cast import LINKED_EXILE_COPY_AUTHORITY, LinkedCopyReceipt
from quorune.rules.linked_hand_copy_cast import CAST_OFFER, COPY_CAPABILITY, COPY_CHOICE, IMPRINT_CAPABILITY
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


class IsochronScepterTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-instant-copy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-instant-copy-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Linked copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def accept(self, game, body, seat="A"):
        result = game.act("pilot:" + seat, body)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, body, seat="A"):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, body).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def replay_scepter(self, game, label):
        path = Path(os.environ.get("QUORUNE_SCEPTER_RECORDS", self.temporary.name)) / label
        expected = authoritative_state_hash(game.state)
        game.save(path)
        loaded = CommanderSession.load(self.db, path)
        self.assertEqual(expected, authoritative_state_hash(loaded.state))
        replay = replay_record(path, self.db, verify=True)
        self.assertTrue(replay["ok"], {key: value for key, value in replay.items() if key != "events"})
        self.assertEqual(expected, replay["final_state_hash"])
        print(f"Scepter replay {label}: {len(game.commands)} commands, {expected}")
        return loaded

    def scene(self, seed, *, chosen=("Lightning Bolt",), double=False, response=None):
        game = self.session(seed)
        source = self.add(game.engine, "Isochron Scepter", zone="hand", ref="scepter")
        cards = tuple(self.add(game.engine, name, zone="hand", ref=f"hand-candidate-{index}")
                      for index, name in enumerate(chosen))
        if double:
            harmonicon = self.add(game.engine, "Panharmonicon")
            self.assert_closed(game, harmonicon)
        retaliation = self.add(game.engine, response, seat="B", zone="hand") if response else None
        self.prepare(game, mana={"C": 4})
        if response:
            game.state.players["B"].mana_pool.update({"U": 2, "W": 2, "C": 1})
            self.assert_closed(game, retaliation)
        self.assert_closed(game, source)
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        return game, source, cards, retaliation

    def enter(self, game, source):
        self.cast(game, "A", source)
        self.resolve_top(game)
        if game.state.pending_decision.kind == "trigger.order":
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            self.accept(game, {"action_id": "order", "triggers": refs})

    def imprint(self, game, card=None):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.accept(game, {"action_id": "choose", "cards": [card.ref] if card else []})

    def activate(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        cmd = {"action_id": offered["id"], "pay": "auto"}
        self.reject(game, cmd, "B")
        self.accept(game, cmd)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))

    def consent(self, game, *, copy=True):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual(COPY_CHOICE, decision["ctx"]["operation"])
        self.assertEqual(("copy", "decline"), tuple(decision["legal_actions"][0]["choice_schema"]["legal_values"]))
        self.assertFalse(any(card.is_card_copy for card in game.state.cards.values()))
        cmd = {"action_id": "choose", "choice": "copy" if copy else "decline"}
        self.reject(game, cmd, "D")
        self.accept(game, cmd)

    def options(self, game):
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.choice", decision["kind"])
        self.assertEqual(CAST_OFFER, decision["ctx"]["operation"])
        for seat in "BCD":
            self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])
        return decision["ctx"]["cast_options"]

    def cast_command(self, option, **values):
        return {"action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], **values}}

    def test_pinned_pair_rejects_independent_or_mutated_descriptors(self):
        card = self.db.lookup("Isochron Scepter", fuzzy=False)

        def compile_ir(record, registry=self.registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        self.assertEqual("exact", compile_ir(card).status)
        for text in (card.oracle_text.splitlines()[0], card.oracle_text.splitlines()[1],
                     card.oracle_text.replace("2 or less", "3 or less"),
                     card.oracle_text.replace("{2}, {T}", "{3}, {T}")):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_ir(replace(card, oracle_text=text)).status)
        with patch("quorune.compiler.linked_hand_copy_cast.paired_linked_hand_copy_cast",
                   side_effect=lambda nodes, *_args, **_kwargs: nodes):
            self.assertEqual(2, len(compile_ir(card).material_residuals))
        program = compile_card_program(self.db, card, capability_registry=self.registry,
                                       capability_profile="commander_review", trust_level="trusted")
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict_capability_ready"], bound)
        from quorune.rules.linked_hand_copy_cast import validate_linked_hand_copy_group
        with self.assertRaisesRegex(ValueError, "one printed face and ability pair"):
            validate_linked_hand_copy_group(program.abilities[:-1])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for capability in (IMPRINT_CAPABILITY, COPY_CAPABILITY):
            row = next(row for row in raw["capabilities"] if row["id"] == capability)
            row.update(status="blocked", blockers=["withdrawn in the regression check"])
            self.assertNotEqual("exact", compile_ir(card, CapabilityRegistry(raw)).status)
            row.update(status="trusted", blockers=[])

    def test_private_instant_imprint_and_exact_departed_source_cast_replay(self):
        game, source, (instant,), removal = self.scene(60752501, response="Disenchant")
        high = self.add(game.engine, "Krosan Grip", zone="hand", ref="private-large-instant")
        cheap_permanent = self.add(game.engine, "Grizzly Bears", zone="hand", ref="private-noninstant")
        unrelated = self.add(game.engine, "Lightning Bolt", seat="C", zone="exile", ref="unrelated-original")
        foreign = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="foreign-instant")
        self.checkpoint(game)
        self.enter(game, source)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual([instant.ref], [row["id"] for row in ctx["objects"]])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            visible = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(instant.ref, visible)
            self.assertNotIn(high.ref, visible)
            self.assertNotIn(cheap_permanent.ref, visible)
        for rejected in (high, cheap_permanent, foreign, unrelated):
            self.reject(game, {"action_id": "choose", "cards": [rejected.ref]})
        self.reject(game, {"action_id": "choose", "cards": [instant.ref]}, "B")
        game = self.replay_scepter(game, "private-imprint-pending")
        self.accept(game, {"action_id": "choose", "cards": [instant.ref]})
        self.assertEqual("exile", game.state.cards[instant.object_id].zone)
        self.activate(game, source)
        self.cast(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.consent(game)
        option, = self.options(game)
        copy = next(card for card in game.state.cards.values() if card.ref == option["card"])
        receipt = LinkedCopyReceipt.from_dict(copy.annotations[LINKED_EXILE_COPY_AUTHORITY])
        self.assertEqual(instant.object_id, receipt.original.exiled.object_id)
        self.assertEqual(game.state.cards[instant.object_id].logical_object_id, receipt.original.exiled.logical_object_id)
        self.reject(game, self.cast_command(option, card=unrelated.ref, targets=["B"]))
        self.reject(game, self.cast_command(option, x=1, targets=["B"]))
        self.reject(game, self.cast_command(option, targets=["B"]), "B")
        game = self.replay_scepter(game, "departed-source-cast-pending")
        before = game.state.players["B"].life
        self.accept(game, self.cast_command(option, targets=["B"]))
        self.assertEqual(copy.object_id, game.state.stack[-1].card_object_id)
        self.resolve_top(game)
        self.assertEqual(before - 3, game.state.players["B"].life)
        self.assertEqual("exile", game.state.cards[instant.object_id].zone)
        self.assertEqual("outside", game.state.cards[copy.object_id].zone)
        self.replay_scepter(game, "departed-source-finished")

    def test_decline_and_uncastable_copy_are_distinct_replay_boundaries(self):
        for stage in ("imprint", "copy", "cast", "no-cast"):
            with self.subTest(stage=stage):
                spell = "Counterspell" if stage == "no-cast" else "Lightning Bolt"
                game, source, (instant,), _ = self.scene(60752520 + len(stage), chosen=(spell,))
                self.checkpoint(game)
                self.enter(game, source)
                self.imprint(game, None if stage == "imprint" else instant)
                self.activate(game, source)
                if stage == "imprint":
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[instant.object_id].zone)
                else:
                    self.consent(game, copy=stage != "copy")
                    self.assertEqual("exile", game.state.cards[instant.object_id].zone)
                if stage == "cast":
                    self.assertEqual(1, len(self.options(game)))
                    self.accept(game, {"action_id": "choose", "choice": "decline"})
                copies = [card for card in game.state.cards.values() if card.is_card_copy]
                self.assertEqual(int(stage in ("cast", "no-cast")), len(copies))
                self.assertTrue(all(card.zone == "outside" for card in copies))
                self.assertFalse(game.state.stack)
                self.replay_scepter(game, "decline-" + stage)

    def test_multiple_linked_copies_allow_reverse_order_and_require_extra_cost(self):
        game, source, (bolt, rites), _ = self.scene(60752544, chosen=("Lightning Bolt", "Village Rites"), double=True)
        victim = self.add(game.engine, "Grizzly Bears", ref="own-sacrifice")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="foreign-sacrifice")
        self.checkpoint(game)
        self.enter(game, source)
        self.imprint(game, bolt)
        self.imprint(game, rites)
        self.activate(game, source)
        self.consent(game)
        options = self.options(game)
        origins = {}
        for option in options:
            copy = next(card for card in game.state.cards.values() if card.ref == option["card"])
            origin = LinkedCopyReceipt.from_dict(copy.annotations[LINKED_EXILE_COPY_AUTHORITY]).original.exiled
            origins[origin.object_id] = option
        self.assertEqual({bolt.object_id, rites.object_id}, set(origins))
        price = origins[rites.object_id]
        self.assertIn(victim.ref, price["choice_schema"]["sacrifice_cards"]["legal_refs"])
        self.reject(game, self.cast_command(price))
        self.reject(game, self.cast_command(price, sacrifice_cards=[foreign.ref]))
        game = self.replay_scepter(game, "multiple-copies-pending")
        self.accept(game, self.cast_command(price, sacrifice_cards=[victim.ref]))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        followup, = self.options(game)
        self.assertEqual(origins[bolt.object_id]["card"], followup["card"])
        self.reject(game, self.cast_command(price, sacrifice_cards=[victim.ref]))
        game = self.replay_scepter(game, "second-copy-pending")
        self.accept(game, self.cast_command(followup, targets=["D"]))
        self.assertEqual(["Village Rites", "Lightning Bolt"], [item.label for item in game.state.stack])
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[bolt.object_id].zone)
        self.assertEqual("exile", game.state.cards[rites.object_id].zone)
        self.replay_scepter(game, "multiple-copies-finished")

    def test_imprinted_card_removed_before_resolution_does_not_copy_or_touch_other_exile(self):
        game, source, (instant,), removal = self.scene(60752571, response="Pull from Eternity")
        other = self.add(game.engine, "Lightning Bolt", zone="exile", ref="independent-exile")
        self.checkpoint(game)
        self.enter(game, source)
        self.imprint(game, instant)
        self.activate(game, source)
        self.cast(game, "B", removal, [instant.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[instant.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[other.object_id].zone)
        self.assertFalse(any(card.is_card_copy for card in game.state.cards.values()))
        self.replay_scepter(game, "stale-linked-card")
