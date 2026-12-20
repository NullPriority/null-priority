"""Native and replay evidence for a permanent land copy and its copiable activation."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.land_self_copy import LAND_SELF_COPY_CAPABILITY, LAND_SELF_COPY_TEMPLATE
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


STAGE = "Thespian's Stage"


class LandSelfCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "land-self-copy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/thespians-stage-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Persistent land copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def _land(self, game, name=STAGE, **kwargs):
        source = self.add(game.engine, name, **kwargs)
        self.assert_closed(game, source)
        return source

    def _offers(self, game, actor, source):
        self.priority(game, actor)
        prefix = f"activate:{source.ref}:"
        return [row for row in game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]
                if row["id"].startswith(prefix) and row.get("target_schema")]

    def _act(self, game, actor, offer, ref):
        action = {"action_id": offer["id"], "pay": "auto", "targets": [ref]}
        response = game.act(f"pilot:{actor}", action)
        self.assertTrue(response.ok, response.summary)

    def _copy_offers(self, game, source):
        return [row for row in self._offers(game, "A", source)
                if "becomes a copy of target land" in row["label"]]

    def _effective(self, game, card):
        return game.engine._effective_card_data(game.state.cards[card.object_id])

    def test_actual_stage_keeps_the_tap_cost_recopies_and_uses_unanimated_land_values(self):
        game = self.session(707_583_01)
        source = self._land(game)
        model = self._land(game, "Inkmoth Nexus", seat="B")
        next_model = self._land(game, "Forest", seat="C")
        satyr = self._land(game, "Voyaging Satyr")
        hidden = self._land(game, "Island", seat="D", zone="hand")
        wrong = self._land(game, "Sol Ring", seat="B")
        source.counters["charge"] = 1
        model.counters["charge"] = 2
        physical = (source.object_id, source.logical_object_id, source.zone_timestamp, source.ref)
        self.prepare(game, actor="A", active="A", mana={"C": 4})
        game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)

        self.priority(game, "B")
        animation, = [row for row in game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                      if row["id"].startswith(f"activate:{model.ref}:") and "creature" in row["label"]]
        response = game.act("pilot:B", {"action_id": animation["id"], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)
        self.assertIsNone(self.resolve(game))
        self.assertIn("creature", game.engine._type_parts(self._effective(game, model)["type_line"])[0])

        offer, = self._copy_offers(game, source)
        self.assertTrue({source.ref, model.ref, next_model.ref}.issubset(offer["target_schema"]["legal_refs"]))
        self.assertNotIn(hidden.ref, json.dumps(offer))
        before = authoritative_state_hash(game.state)
        for seat, target in (("A", hidden), ("A", wrong), ("B", model)):
            result = game.act("pilot:" + seat, {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self._act(game, "A", offer, model.ref)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        source = game.state.cards[source.object_id]
        self.assertEqual(physical, (source.object_id, source.logical_object_id, source.zone_timestamp, source.ref))
        self.assertEqual((True, {"charge": 1}), (source.tapped, source.counters))
        self.assertEqual("Inkmoth Nexus", self._effective(game, source)["name"])
        self.assertEqual({"land"}, game.engine._type_parts(self._effective(game, source)["type_line"])[0])
        self.assertEqual([], self._copy_offers(game, source))

        untap, = self._offers(game, "A", satyr)
        self._act(game, "A", untap, source.ref)
        self.assertIsNone(self.resolve(game))
        copied, = self._copy_offers(game, source)
        self.assertIn(":land-self-copy", copied["id"])
        self._act(game, "A", copied, next_model.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Forest", self._effective(game, source)["name"])
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        abilities = game.engine._activated_abilities(game.state.cards[source.object_id])
        self.assertFalse(any(a.mana_ability and "{C}" in a.effect_text for a in abilities))
        self.assertTrue(any(a.ability_id.endswith(":land-self-copy") and a.tap_source for a in abilities))
        turn = game.state.turn_sequence
        self.until(game, lambda session: session.state.turn_sequence > turn)
        self.assertEqual("Forest", self._effective(game, source)["name"])
        self.replay(game, load=True)

    def test_actual_stage_copy_of_itself_adds_a_separate_copiable_activation(self):
        game = self.session(707_583_02)
        stage = self._land(game)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        offer, = self._copy_offers(game, stage)
        self._act(game, "A", offer, stage.ref)
        self.assertIsNone(self.resolve(game))
        copy = [ability for ability in game.engine._activated_abilities(game.state.cards[stage.object_id])
                if "becomes a copy of target land" in ability.effect_text]
        self.assertEqual(2, len({ability.ability_id for ability in copy}))
        self.assertTrue(all(ability.tap_source and ability.mana["GENERIC"] == 2 for ability in copy))
        self.replay(game, load=True)

    def test_actual_stage_copy_rejects_departed_and_reentered_source_or_target(self):
        for source_leaves in (False, True):
            with self.subTest(source_leaves=source_leaves):
                game = self.session(707_583_03 + source_leaves)
                source = self._land(game)
                model = self._land(game, "Forest", seat="B")
                answer = self._land(game, "Boomerang", seat="B", zone="hand")
                self.prepare(game, actor="A", active="A", mana={"C": 2})
                game.state.players["B"].mana_pool["U"] = 2
                self.checkpoint(game)
                offer, = self._copy_offers(game, source)
                self._act(game, "A", offer, model.ref)
                victim = source if source_leaves else model
                self.cast_for(game, "B", answer, [victim.ref])
                self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[victim.object_id].zone)
                self.assertEqual(STAGE, self._effective(game, source)["name"])
                self.replay(game, load=True)

                game = self.session(707_583_05 + source_leaves)
                source = self._land(game)
                model = self._land(game, "Forest", seat="B")
                self.prepare(game, mana={"C": 2})
                self.checkpoint(game)
                offer, = self._copy_offers(game, source)
                self._act(game, "A", offer, model.ref)
                retired = source if source_leaves else model
                prior = retired.logical_object_id
                owner = ZoneTransitionOwner(game.engine)
                owner.move_card(retired.object_id, "hand")
                owner.move_card(retired.object_id, "battlefield")
                self.assertNotEqual(prior, game.state.cards[retired.object_id].logical_object_id)
                self.checkpoint(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(STAGE, self._effective(game, source)["name"])
                self.replay(game, load=True)

    def test_land_copy_requires_the_exact_effect_cost_target_and_authority(self):
        card = self.db.lookup(STAGE, fuzzy=False)
        def compile_card(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")

        exact = compile_card(card, self.registry)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertTrue(any(node.template_id == LAND_SELF_COPY_TEMPLATE for node in exact.faces[0].nodes))
        for old, new in (("{2}, {T}", "{3}, {T}"), ("target land", "target land you control"),
                         ("except it has this ability", "until end of turn")):
            mutated = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertFalse(any(node.template_id == LAND_SELF_COPY_TEMPLATE
                                 for node in compile_card(mutated, self.registry).faces[0].nodes))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        entry = next(row for row in raw["capabilities"] if row["id"] == LAND_SELF_COPY_CAPABILITY)
        entry.update(status="blocked", blockers=["Land copy authority withdrawn."])
        removed = CapabilityRegistry(raw)
        source = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        discovered = set(discover_tests(ROOT).values())
        index = build_index(registry_value=raw, declaration_source=source, discovered_test_ids=discovered)
        removed.mark_evidence_verified(validate_capability_evidence_index(index, registry=removed))
        self.assertNotEqual("exact", compile_card(card, removed).status)
        with patch("quorune.compiler.land_self_copy.land_self_copy_template", return_value=None):
            self.assertNotEqual("exact", compile_card(card, self.registry).status)
