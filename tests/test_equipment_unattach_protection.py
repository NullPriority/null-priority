from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.equipment_unattach_protection import CAPABILITY, OPERATION
from scripts.build_test_database import build_fixture_database


CARD = "Akiri, Fearless Voyager"
FIXTURE = "equipment-unattach-protection-cards.json"


class EquipmentUnattachProtectionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "equipment-unattach-protection.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Equipped attackers and detachment", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def activate(self, game, source, *, targets=None):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        command = {"action_id": offer["id"], "pay": "auto"}
        if targets is not None:
            command["targets"] = list(targets)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        return self.resolve(game)

    def choice_refs(self, game, pending):
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        choose, = (row for row in packet["legal_actions"] if row["id"] == "choose")
        return set(choose["choice_schema"]["legal_refs"])

    def choose(self, game, *cards):
        choice = game.act("pilot:A", {"action_id": "choose", "cards": list(cards)})
        self.assertTrue(choice.ok, choice.summary)
        self.assertIsNone(self.resolve(game))

    def test_exact_compiled_rule_keeps_player_grouping_and_untargeted_attachment_choice(self):
        record = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, activation = ir.faces[0].nodes
        batch = next(leaf["attack_batch"] for leaf in trigger.event_condition["all"] if "attack_batch" in leaf)
        self.assertEqual("player", batch["grouping"])
        self.assertTrue(batch["query"]["state_predicate"]["equipped"])
        self.assertEqual(OPERATION, activation.effects[0]["op"])
        self.assertIsNone(activation.target_schema)
        self.assertIn(CAPABILITY, activation.capability_dependencies)
        changed = replace(record, oracle_text=record.oracle_text.replace("from a creature you control",
                                                                        "from a creature an opponent controls"))
        self.assertTrue(compile_oracle_card(changed, **options).material_residuals)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        capability = next(row for row in raw["capabilities"] if row["id"] == CAPABILITY)
        capability.update(status="blocked", blockers=["Attachment choice authority was withdrawn"])
        disabled = CapabilityRegistry(raw)
        disabled.mark_evidence_verified(self.registry.evidence_fingerprint)
        withheld = compile_oracle_card(record, **{**options, "capability_registry": disabled})
        self.assertTrue(withheld.material_residuals)
        self.assertTrue(withheld.faces[0].nodes[0].exact)

    def test_original_card_draws_once_per_attacked_player_and_skips_other_recipient_kinds(self):
        game = self.session(65440101)
        add = self.add
        source = add(game.engine, CARD)
        attackers = tuple(add(game.engine, name) for name in (
            "Grizzly Bears", "Savannah Lions", "Llanowar Elves", "Wind Drake", "Elvish Visionary",
        ))
        equipment = tuple(add(game.engine, name) for name in (
            "Short Sword", "Bonesplitter", "Leonin Scimitar", "Bone Saw",
        ))
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        walker = add(game.engine, "Jace Beleren", seat="D")
        walker.counters["loyalty"] = 3
        hidden = add(game.engine, "Unsummon", seat="D", zone="hand", ref="private-equipment-control")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 9})
        self.checkpoint(game)
        for weapon, attacker in zip(equipment, attackers):
            self.assertIsNone(self.activate(game, weapon, targets=(attacker.ref,)))
        before = len(game.state.players["A"].zones["hand"])
        first, second, third, fourth, fifth = attackers
        self.attack(game, [(first, "B"), (second, "B"), (third, "C"), (fourth, walker.ref), (fifth, "D")])
        self.assertEqual(2, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve(game)
        self.assertEqual(before + 2, len(game.state.players["A"].zones["hand"]))
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_original_activation_accepts_any_equipment_controller_and_keeps_other_attachments(self):
        for already_tapped in (False, True):
            with self.subTest(already_tapped=already_tapped):
                game = self.session(65440102 + already_tapped)
                add = self.add
                source = add(game.engine, CARD)
                bearer = add(game.engine, "Grizzly Bears")
                foe = add(game.engine, "Savannah Lions", seat="B")
                stolen_choice = add(game.engine, "Short Sword", seat="B")
                other = add(game.engine, "Leonin Scimitar")
                unrelated = add(game.engine, "Bone Saw", seat="B")
                aura = add(game.engine, "Pacifism", seat="B")
                for attachment, creature in (
                    (stolen_choice, bearer), (other, bearer), (unrelated, foe), (aura, bearer),
                ):
                    attach_objects(game.state.cards, attachment, creature,
                                   source_timestamp=attachment.zone_timestamp, players=game.state.players)
                bearer.tapped = already_tapped
                self.assert_closed(game, source)
                self.prepare(game, mana={"W": 2})
                self.checkpoint(game)
                pending = self.activate(game, source)
                self.assertEqual({stolen_choice.ref, other.ref}, self.choice_refs(game, pending))
                for actor, cards in (("C", [stolen_choice.ref]), ("A", [aura.ref]),
                                     ("A", [unrelated.ref]), ("A", [stolen_choice.ref, other.ref])):
                    before = authoritative_state_hash(game.state)
                    decision = game.act("pilot:" + actor, {"action_id": "choose", "cards": cards})
                    self.assertFalse(decision.ok, decision.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.choose(game)
                self.assertEqual(already_tapped, game.state.cards[bearer.object_id].tapped)
                self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[bearer.object_id]))
                pending = self.activate(game, source)
                self.assertEqual({stolen_choice.ref, other.ref}, self.choice_refs(game, pending))
                game = self.replay(game, load=True)
                self.choose(game, stolen_choice.ref)
                detached = game.state.cards[stolen_choice.object_id]
                current = game.state.cards[bearer.object_id]
                self.assertEqual(("battlefield", "B", None), (detached.zone, detached.controller, detached.attached_to))
                self.assertEqual(bearer.object_id, game.state.cards[other.object_id].attached_to)
                self.assertEqual(bearer.object_id, game.state.cards[aura.object_id].attached_to)
                self.assertTrue(current.tapped)
                self.assertIn("indestructible", game.engine._combat_keywords(current))
                self.until(game, lambda current_game: current_game.state.active_player != "A")
                self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[bearer.object_id]))
                self.replay(game, load=True)
