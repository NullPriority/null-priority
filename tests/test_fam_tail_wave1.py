"""Wave 1 unlocks for fam_tail_other: Rakshasa Gravecaller, Keskit, Scrapheap Scrounger, Despoiler of Souls."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardDatabase
from quorune.compiler.activated_zone_change_costs import fixed_activated_zone_change_cost
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.token_creation_capability_shapes import fixed_token_creation_node_capabilities
from scripts.build_test_database import build_fixture_database


class FamTailWave1Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "fam-tail-wave1.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/fam-tail-wave1.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "fam-tail-wave1 fixture",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Swamp", 20), DeckEntry("Plains", 10)],
            [commander],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _demoted_registry(self, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        return demoted

    def test_fam_tail_wave1_compile_exact_trusted_and_fail_closed(self):
        cases = (
            ("Rakshasa Gravecaller", 2, "token.creation.fixed_definition"),
            ("Keskit, the Flesh Sculptor", 2, "activation.selected_zone_change.fixed"),
            ("Scrapheap Scrounger", 2, "activation.selected_zone_change.fixed"),
            ("Despoiler of Souls", 2, "activation.selected_zone_change.fixed"),
            ("Mondrak, Glory Dominus", 2, "activation.selected_zone_change.fixed"),
        )
        for name, expected_count, required_cap in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    trust_level="trusted",
                )
                self.assertEqual(expected_count, len(programs))
                self.assertTrue(all(p.trust_level == "trusted" for p in programs))

                demoted = self._demoted_registry(required_cap)
                demoted_ir = compile_oracle_card(
                    record,
                    capability_registry=demoted,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", demoted_ir.status)
                self.assertTrue(demoted_ir.material_residuals)

    def test_fam_tail_wave1_negative_shape_guards(self):
        # Unsupported counted artifact/creature sacrifice (count > 10) stays uncompiled.
        (ab_big,) = parse_activated_abilities(
            card_name="Big Sac",
            oracle_text="{T}, Sacrifice eleven other artifacts and/or creatures: Draw a card.",
            keywords=(),
        )
        self.assertTrue(fixed_activated_zone_change_cost(ab_big).uncompiled_costs)

        # Unrelated extra mechanic on exploit token effect fails closed.
        eff = {
            "op": "create_token",
            "controller": "$controller",
            "name": "Zombie Token",
            "quantity": 2,
            "characteristics": {
                "type_line": "Token Creature — Zombie",
                "literal_token_name_version": 1,
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
            },
        }
        self.assertEqual(
            (),
            fixed_token_creation_node_capabilities(
                effects=[eff],
                target_schema=None,
                mechanic_ids={"cr-111-tokens", "fixed-exploit-result", "unreviewed-extra"},
            ),
        )

    def test_fam_tail_rakshasa_exploit_positive_and_decline_live(self):
        # Positive: cast Rakshasa and sacrifice fodder -> 2 Zombie tokens created
        game = self.session(71300102)
        game.state.config.semantic_policy = "trusted_only"
        fodder = self.add(game.engine, "Grizzly Bears", seat="A", ref="rg-pos-fodder")
        rakshasa = self.add(game.engine, "Rakshasa Gravecaller", seat="A", zone="hand", ref="rg-pos-card")
        self.assert_closed(game, rakshasa)
        self.prepare(game, actor="A", active="A", mana={"B": 5})
        self.checkpoint(game)
        self.cast_for(game, "A", rakshasa)
        prompt = self.resolve(game)
        self.assertIsNotNone(prompt)
        self.assertEqual("semantic.choice", prompt.kind)
        res = game.act("pilot:A", {"action_id": "choose", "cards": [fodder.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[fodder.object_id].zone)
        zombies = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.object_kind == "token"
            and "Zombie" in str(game.engine._effective_card_data(c).get("type_line", ""))
        ]
        self.assertEqual(2, len(zombies))
        self.replay(game, load=True)

        # Negative: declining exploit creates 0 Zombie tokens
        game_dec = self.session(71300112)
        game_dec.state.config.semantic_policy = "trusted_only"
        fodder_dec = self.add(game_dec.engine, "Grizzly Bears", seat="A", ref="rg-dec-fodder")
        rakshasa_dec = self.add(game_dec.engine, "Rakshasa Gravecaller", seat="A", zone="hand", ref="rg-dec-card")
        self.prepare(game_dec, actor="A", active="A", mana={"B": 5})
        self.checkpoint(game_dec)
        self.cast_for(game_dec, "A", rakshasa_dec)
        prompt_dec = self.resolve(game_dec)
        self.assertEqual("semantic.choice", prompt_dec.kind)
        self.assertTrue(game_dec.act("pilot:A", {"action_id": "choose", "cards": []}).ok)
        self.assertIsNone(self.resolve(game_dec))
        self.assertEqual("battlefield", game_dec.state.cards[fodder_dec.object_id].zone)
        zombies_dec = [
            c for c in game_dec.state.cards.values()
            if c.zone == "battlefield" and c.controller == "A" and c.object_kind == "token"
            and "Zombie" in str(game_dec.engine._effective_card_data(c).get("type_line", ""))
        ]
        self.assertEqual(0, len(zombies_dec))
        self.replay(game_dec, load=True)

    def test_fam_tail_keskit_sacrifices_three_other_and_looks_at_top_three(self):
        game = self.session(71300103)
        game.state.config.semantic_policy = "trusted_only"
        keskit = self.add(game.engine, "Keskit, the Flesh Sculptor", seat="A", ref="keskit")
        keskit.entered_battlefield_turn_sequence = -1
        keskit.acquired_control_turn_count = -1
        self.assert_closed(game, keskit)
        sol = self.add(game.engine, "Sol Ring", seat="A", ref="k-sol")
        mem = self.add(game.engine, "Memnite", seat="A", ref="k-mem")
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)

        # Negative: with only 2 other artifacts/creatures (Keskit cannot sacrifice itself), activation is NOT legal.
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        keskit_acts = [a for a in actions if str(a.get("id", "")).startswith(f"activate:{keskit.ref}:")]
        self.assertEqual([], keskit_acts)

        # Positive: add 3rd other artifact/creature -> legal, pays 3 others (not Keskit), puts 2 in hand & 1 in GY.
        orn = self.add(game.engine, "Ornithopter", seat="A", ref="k-orn")
        hand_before = len(game.state.players["A"].zones["hand"])
        gy_before = len(game.state.players["A"].zones["graveyard"])
        self.prepare(game, actor="A", active="A")
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        keskit_act = next(a for a in actions if str(a.get("id", "")).startswith(f"activate:{keskit.ref}:"))
        # Negative: trying to include Keskit itself fails closed.
        bad_self = game.act("pilot:A", {"action_id": keskit_act["id"], "cost_objects": [keskit.ref, sol.ref, mem.ref]})
        self.assertFalse(bad_self.ok)
        res = game.act("pilot:A", {"action_id": keskit_act["id"], "cost_objects": [sol.ref, mem.ref, orn.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("battlefield", game.state.cards[keskit.object_id].zone)
        for obj in (sol, mem, orn):
            self.assertEqual("graveyard", game.state.cards[obj.object_id].zone)
        prompt = self.resolve(game)
        self.assertIsNotNone(prompt)
        self.assertEqual("semantic.choice", prompt.kind)
        objs = [o["id"] for o in prompt.payload_by_actor["A"]["objects"]]
        self.assertEqual(3, len(objs))
        chosen = game.act("pilot:A", {"action_id": "choose", "cards": objs[:2], "remainder_order": [objs[2]]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand_before + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(gy_before + 4, len(game.state.players["A"].zones["graveyard"]))
        self.replay(game, load=True)

    def test_fam_tail_scrapheap_and_despoiler_graveyard_another_exile_and_replay(self):
        # Scrapheap Scrounger: needs 1 OTHER creature card in graveyard.
        game = self.session(71300104)
        game.state.config.semantic_policy = "trusted_only"
        scrounger = self.add(game.engine, "Scrapheap Scrounger", seat="A", zone="graveyard", ref="scrounger")
        self.assert_closed(game, scrounger)
        self.prepare(game, actor="A", active="A", mana={"B": 1, "C": 1})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertEqual([], [a for a in actions if str(a.get("id", "")).startswith(f"activate:{scrounger.ref}:")])

        other1 = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-bear-1")
        self.prepare(game, actor="A", active="A", mana={"B": 1, "C": 1})
        self.checkpoint(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        act = next(a for a in actions if str(a.get("id", "")).startswith(f"activate:{scrounger.ref}:"))
        # Negative: trying to exile Scrounger itself fails closed.
        bad = game.act("pilot:A", {"action_id": act["id"], "cost_objects": [scrounger.ref]})
        self.assertFalse(bad.ok)
        # Positive: exile other creature card -> returns Scrounger to battlefield.
        ok = game.act("pilot:A", {"action_id": act["id"], "cost_objects": [other1.ref]})
        self.assertTrue(ok.ok, ok.summary)
        self.assertEqual("exile", game.state.cards[other1.object_id].zone)
        self.resolve(game)
        self.assertEqual("battlefield", game.state.cards[scrounger.object_id].zone)
        self.replay(game, load=True)

        # Despoiler of Souls: needs 2 OTHER creature cards in graveyard.
        game2 = self.session(71300105)
        game2.state.config.semantic_policy = "trusted_only"
        despoiler = self.add(game2.engine, "Despoiler of Souls", seat="A", zone="graveyard", ref="despoiler")
        f1 = self.add(game2.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="d-bear-1")
        self.assert_closed(game2, despoiler)
        self.prepare(game2, actor="A", active="A", mana={"B": 2})
        self.checkpoint(game2)
        actions = game2.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        # Negative: only 1 other creature card in graveyard -> illegal.
        self.assertEqual([], [a for a in actions if str(a.get("id", "")).startswith(f"activate:{despoiler.ref}:")])

        f2 = self.add(game2.engine, "Memnite", seat="A", zone="graveyard", ref="d-mem-2")
        self.prepare(game2, actor="A", active="A", mana={"B": 2})
        self.checkpoint(game2)
        actions = game2.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        act2 = next(a for a in actions if str(a.get("id", "")).startswith(f"activate:{despoiler.ref}:"))
        # Negative: trying to include Despoiler itself fails closed.
        bad2 = game2.act("pilot:A", {"action_id": act2["id"], "cost_objects": [despoiler.ref, f1.ref]})
        self.assertFalse(bad2.ok)
        ok2 = game2.act("pilot:A", {"action_id": act2["id"], "cost_objects": [f1.ref, f2.ref]})
        self.assertTrue(ok2.ok, ok2.summary)
        self.assertEqual("exile", game2.state.cards[f1.object_id].zone)
        self.assertEqual("exile", game2.state.cards[f2.object_id].zone)
        self.resolve(game2)
        self.assertEqual("battlefield", game2.state.cards[despoiler.object_id].zone)
        self.replay(game2, load=True)
