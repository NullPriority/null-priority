"""Live-engine tests for CR 701.72a battlefield assimilation and CR 120.1/2/2b source_snapshot."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.phasing import commit_untap_phasing, phase_out_permanent, plan_untap_phasing
from quorune.record import authoritative_state_hash
from quorune.rules.borg_assimilation import (
    AssimilationLink,
    assimilate_permanent,
    pair,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_snapshots import source_snapshot
from quorune.rules.stack_damage_sources import SOURCE_DAMAGE_CONTEXT
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database, read_card_fixture

BORG_TEXT = (
    "Affinity for artifact creatures\n"
    "Whenever this Spacecraft enters or attacks, assimilate a creature card exiled with it. "
    "If you can't, exile up to one target creature. "
    "(To assimilate a card, put it onto the battlefield under your control with a +1/+1 counter. "
    "It's a Borg artifact creature and loses all other creature types.)\n"
    "Station\n12+ | Artifact creatures you control have flying."
)


class RulesB12W5AssimilationAndDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = read_card_fixture(ROOT / "tests/fixtures/bound-effect-program-cards.json")
        cards = [
            r
            for r in base["cards"]
            if r["name"] in {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        ]
        template = base["cards"][0]
        cards.append(
            {
                **template,
                "oracle_id": "a59b854c-0e04-4581-b9d3-1516263d7ace",
                "name": "Borg Cube",
                "type_line": "Artifact — Spacecraft",
                "mana_cost": "{5}{W}{B}",
                "cmc": 7,
                "oracle_text": BORG_TEXT,
                "power": "6",
                "toughness": "6",
                "colors": ["B", "W"],
                "color_identity": ["B", "W"],
                "keywords": ["Assimilate", "Affinity", "Station"],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925239",
                "name": "Model Myr",
                "type_line": "Artifact Creature — Myr",
                "mana_cost": "{1}",
                "cmc": 1,
                "oracle_text": "",
                "power": "2",
                "toughness": "2",
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925240",
                "name": "Model Relic",
                "type_line": "Artifact",
                "mana_cost": "{1}",
                "cmc": 1,
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925241",
                "name": "Model Vehicle Myr",
                "type_line": "Artifact Creature — Vehicle Myr",
                "mana_cost": "{2}",
                "cmc": 2,
                "oracle_text": "",
                "power": "3",
                "toughness": "3",
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925242",
                "name": "Model Ember Mage",
                "type_line": "Creature — Human Wizard",
                "mana_cost": "{1}{R}",
                "cmc": 2,
                "oracle_text": "",
                "power": "2",
                "toughness": "1",
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": ["Haste"],
            }
        )
        cards.append(
            {
                **template,
                "oracle_id": "00000000-0000-4000-8000-000000925243",
                "name": "Model Bolt",
                "type_line": "Instant",
                "mana_cost": "{R}",
                "cmc": 1,
                "oracle_text": "",
                "power": None,
                "toughness": None,
                "colors": ["R"],
                "color_identity": ["R"],
                "keywords": [],
            }
        )
        fixture = folder / "b12w5.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf8")
        db = folder / "b12w5.sqlite3"
        build_fixture_database([fixture], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B12w5",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "db") and hasattr(cls.db, "close"):
            cls.db.close()
        cls.temporary.cleanup()

    def test_701_72a_assimilate_battlefield_creature_and_replay(self) -> None:
        game = self.session(925301)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        victim = self.add(engine, "Model Myr", seat="B")
        link = AssimilationLink(
            ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            pair(source.oracle_id, "front", 2),
        )
        self.checkpoint(game)
        ref = assimilate_permanent(
            engine,
            "A",
            victim.ref,
            source_ref=source.ref,
            link=link,
        )
        self.assertEqual(victim.ref, ref)
        result = game.state.cards[victim.object_id]
        self.assertEqual(("battlefield", "A", "B", 1), (result.zone, result.controller, result.owner, result.counters.get("+1/+1")))
        types, subtypes, _ = engine._type_parts(engine._effective_card_data(result)["type_line"])
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertIn("borg", subtypes)
        self.assertNotIn("myr", subtypes)
        self.assertEqual((result,), link.current(game.state))

        self.checkpoint(game)
        game = self.replay(game, load=True)
        result = game.state.cards[victim.object_id]
        self.assertEqual(("battlefield", "A", "B", 1), (result.zone, result.controller, result.owner, result.counters.get("+1/+1")))
        types, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(result)["type_line"])
        self.assertTrue({"artifact", "creature"} <= types)
        self.assertIn("borg", subtypes)
        self.assertNotIn("myr", subtypes)
        self.assertEqual((result,), link.current(game.state))

    def test_701_72a_noncreature_artifact_and_vehicle_subtype_preservation(self) -> None:
        game = self.session(925302)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        relic = self.add(engine, "Model Relic", seat="C")
        vehicle = self.add(engine, "Model Vehicle Myr", seat="D")

        self.assertEqual(relic.ref, assimilate_permanent(engine, "A", relic.ref, source_ref=source.ref))
        self.assertEqual(vehicle.ref, assimilate_permanent(engine, "A", vehicle.ref, source_ref=source.ref))

        relic_card = game.state.cards[relic.object_id]
        self.assertEqual(("A", 1), (relic_card.controller, relic_card.counters.get("+1/+1")))
        r_types, r_subtypes, _ = engine._type_parts(engine._effective_card_data(relic_card)["type_line"])
        self.assertTrue({"artifact", "creature"} <= r_types)
        self.assertEqual({"borg"}, r_subtypes)

        vehicle_card = game.state.cards[vehicle.object_id]
        self.assertEqual(("A", 1), (vehicle_card.controller, vehicle_card.counters.get("+1/+1")))
        v_types, v_subtypes, _ = engine._type_parts(engine._effective_card_data(vehicle_card)["type_line"])
        self.assertTrue({"artifact", "creature"} <= v_types)
        self.assertIn("borg", v_subtypes)
        self.assertIn("vehicle", v_subtypes)
        self.assertNotIn("myr", v_subtypes)

    def test_701_72a_negative_cases_leave_state_unchanged(self) -> None:
        game = self.session(925303)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        exiled = self.add(engine, "Model Myr", seat="B", zone="exile")
        yard = self.add(engine, "Model Relic", seat="C", zone="graveyard")
        phased = self.add(engine, "Model Myr", seat="B", ref="phased-myr")
        phase_out_permanent(
            engine,
            ContinuousObjectIdentity(phased.object_id, phased.logical_object_id),
            actor="B",
            reason="Phase out for test",
        )
        live = self.add(engine, "Model Myr", seat="D", ref="live-myr")
        before = authoritative_state_hash(game.state)

        for card in (exiled, yard, phased):
            with self.subTest(card=card.ref), self.assertRaises(GameRuleError):
                assimilate_permanent(engine, "A", card.ref, source_ref=source.ref)
        with self.assertRaises(GameRuleError):
            assimilate_permanent(engine, "Z", live.ref, source_ref=source.ref)
        for bad_source in ("", "$source"):
            with self.subTest(bad_source=bad_source), self.assertRaises(ValueError):
                assimilate_permanent(engine, "A", live.ref, source_ref=bad_source)
        with self.assertRaises(ValueError):
            assimilate_permanent(engine, "A", live.ref, source_ref=source.ref, link="not-a-link")

        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_701_72a_repeat_assimilation_phasing_and_zone_change_link_interaction(self) -> None:
        game = self.session(925304)
        engine = game.engine
        source = self.add(engine, "Borg Cube")
        victim = self.add(engine, "Model Myr", seat="B")
        link = AssimilationLink(
            ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            pair(source.oracle_id, "front", 2),
        )

        # Assimilating the same permanent twice creates distinct Layer 4 effects and adds +1/+1 each time.
        self.assertEqual(victim.ref, assimilate_permanent(engine, "A", victim.ref, source_ref=source.ref, link=link))
        self.assertEqual(victim.ref, assimilate_permanent(engine, "A", victim.ref, source_ref=source.ref, link=link))
        card = game.state.cards[victim.object_id]
        self.assertEqual(("A", 2), (card.controller, card.counters.get("+1/+1")))
        self.assertEqual((card,), link.current(game.state))

        # Control change does not break link; phasing out hides it until phasing back in.
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        engine.change_control(card.object_id, "C", reason="Temporary control")
        self.assertEqual("C", card.controller)
        self.assertEqual((card,), link.current(game.state))
        phase_out_permanent(engine, identity, actor="C", reason="Phase out")
        self.assertEqual((), link.current(game.state))
        game.state.active_player = "C"
        commit_untap_phasing(engine, plan_untap_phasing(engine, "C"))
        self.assertEqual((card,), link.current(game.state))

        # Leaving and returning to battlefield creates a new incarnation, clearing the link.
        moves = ZoneTransitionOwner(engine)
        moves.move_card(card.object_id, "exile")
        moves.move_card(card.object_id, "battlefield", controller="B")
        self.assertEqual((), link.current(game.state))

    def test_120_source_snapshot_resolves_stack_spell_ability_lki_and_hidden_info(self) -> None:
        game = self.session(925305)
        engine = game.engine
        mage = self.add(engine, "Model Ember Mage", seat="A")
        bolt = self.add(engine, "Model Bolt", seat="A", zone="hand")
        game.state.players["A"].zones["hand"].remove(bolt.object_id)
        bolt.zone = "stack"
        hidden = self.add(engine, "Model Ember Mage", seat="B", ref="face-down-mage")
        hidden.face_down = True

        # 1. Spell on stack resolved via card_object_id.
        spell_item = StackItem(
            stack_id="stack-spell-1",
            ref="stack:spell-1",
            kind="spell",
            controller="A",
            label="Model Bolt",
            card_object_id=bolt.object_id,
        )
        game.state.stack.append(spell_item)
        spell_snap = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertTrue(spell_snap.characteristics_known)
        self.assertEqual(bolt.object_id, spell_snap.object_id)
        self.assertEqual(("instant",), spell_snap.types)
        self.assertEqual(("R",), spell_snap.colors)

        # 2. Ability on stack resolved via source_object_id (previously fell back to unrepresented:).
        ability_item = StackItem(
            stack_id="stack-abil-1",
            ref="stack:abil-1",
            kind="activated_ability",
            controller="A",
            label="Model Ember Mage ability",
            card_object_id=None,
            source_object_id=mage.object_id,
            context={"source_logical_object_id": mage.logical_object_id},
        )
        game.state.stack.append(ability_item)
        abil_snap = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertTrue(abil_snap.characteristics_known)
        self.assertEqual(mage.object_id, abil_snap.object_id)
        self.assertEqual(mage.logical_object_id, abil_snap.logical_object_id)
        self.assertEqual(("creature",), abil_snap.types)
        self.assertEqual(("R",), abil_snap.colors)
        self.assertIn("haste", abil_snap.keywords)

        # 3. Face-down source resolved via stack ability hides oracle_id (CR 708).
        hidden_item = StackItem(
            stack_id="stack-abil-hidden",
            ref="stack:abil-hidden",
            kind="triggered_ability",
            controller="B",
            label="Face-down trigger",
            card_object_id=None,
            source_object_id=hidden.object_id,
            context={"source_logical_object_id": hidden.logical_object_id},
        )
        game.state.stack.append(hidden_item)
        hidden_snap = source_snapshot(engine, hidden_item.ref, controller="B")
        self.assertTrue(hidden_snap.characteristics_known)
        self.assertIsNone(hidden_snap.oracle_id)

        # 4. Departed/re-entered source (CR 400.7): without LKI snapshot, does NOT bind new incarnation.
        captured_lki = abil_snap.to_dict()
        moves = ZoneTransitionOwner(engine)
        moves.move_card(mage.object_id, "exile")
        moves.move_card(mage.object_id, "battlefield", controller="A")
        new_mage = game.state.cards[mage.object_id]
        self.assertNotEqual(abil_snap.logical_object_id, new_mage.logical_object_id)

        stale_no_lki = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertFalse(stale_no_lki.characteristics_known)
        self.assertEqual(f"unrepresented:{ability_item.ref}", stale_no_lki.object_id)

        # 5. Departed/re-entered source WITH captured LKI returns exact last-known DamageSourceSnapshot.
        ability_item.context[SOURCE_DAMAGE_CONTEXT] = captured_lki
        lki_snap = source_snapshot(engine, ability_item.ref, controller="A")
        self.assertTrue(lki_snap.characteristics_known)
        self.assertEqual(abil_snap.logical_object_id, lki_snap.logical_object_id)
        self.assertEqual(("creature",), lki_snap.types)
        self.assertEqual(("R",), lki_snap.colors)

        # 6. Completely missing ref retains fail-closed compatibility fallback.
        missing = source_snapshot(engine, "legacy:missing-source", controller="A")
        self.assertFalse(missing.characteristics_known)
        self.assertEqual("unrepresented:legacy:missing-source", missing.object_id)
        self.assertEqual("unknown", missing.zone)


if __name__ == "__main__":
    unittest.main()
