"""Live E2E catalog-action tests for non-targeting power sweep and per-player decayed Zombie reanimation.

Covers two Commander-legal residual cards with zero new capabilities:
- Celestial Judgment (oracle_id: d18c40cd-0f38-498b-8882-10381a831751)
  via quorune.rules.choose_per_power_destroy_rest (replaces p2_wire_specs/p2_b4_07.json)
- Ghouls' Night Out (oracle_id: cc9f9f14-a11c-4e33-9e11-8bf6ef13cf2b)
  via quorune.rules.reanimate_each_player_decayed_zombie (replaces p2_wire_specs/p2_b4_09.json)
"""

from __future__ import annotations

import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry

_CELESTIAL_NAME = "Celestial Judgment"
_CELESTIAL_OID = "d18c40cd-0f38-498b-8882-10381a831751"
_GHOULS_NAME = "Ghouls' Night Out"
_GHOULS_OID = "cc9f9f14-a11c-4e33-9e11-8bf6ef13cf2b"


def _cast_offer(game, seat: str, card_ref: str):
    pkt = game.packet(f"pilot:{seat}", full=True)
    return next(
        (
            a for a in pkt["decision"]["ctx"]["legal"]["actions"]
            if (a.get("card") == card_ref or a.get("source") == card_ref)
            and str(a.get("id", "")).startswith("cast:")
        ),
        None,
    )


class ChooseAndReanimateSpellsLiveE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Choose And Reanimate Spells E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_cars_compile_exact_all_profiles(self) -> None:
        for name, oid in ((_CELESTIAL_NAME, _CELESTIAL_OID), (_GHOULS_NAME, _GHOULS_OID)):
            rec = require_catalog_card(self, self.db, name)
            self.assertEqual(rec.oracle_id, oid)
            for profile in ("traditional", "commander_duel", "commander_review"):
                ir = compile_oracle_card(
                    rec, capability_registry=self.registry, capability_profile=profile
                )
                self.assertEqual(ir.status, "exact", f"{name} on {profile}: {ir.material_residuals}")

    def test_registered_choices_require_exact_payload_and_capabilities(self) -> None:
        from dataclasses import replace

        from quorune.compiler.program_generation import _is_closed_effect_program
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry

        records = (
            self.db.lookup("Celestial Judgment", fuzzy=False),
            self.db.lookup("Ghouls' Night Out", fuzzy=False),
        )
        registry = SemanticRegistry()
        register_generated_programs(
            self.db, registry, records, trust_level="provisional", capability_registry=self.registry,
            capability_profile="commander_review", promote_exact_effect_programs=True,
            promote_exact_runtime_handlers=True, promote_exact_capability_declarations=True,
            promote_exact_trigger_programs=True,
        )
        for record in records:
            with self.subTest(card=record.name):
                program, = registry.programs_for_oracle(record.oracle_id)
                self.assertEqual(program.trust_level, "trusted")
                self.assertFalse(program.requires_arbiter)
                self.assertTrue(_is_closed_effect_program(program))
                effect, = program.effects
                for payload in (
                    {**effect, "version": True},
                    {**effect, "version": 2},
                    {**effect, "player": "B"},
                    {**effect, "extra": 1},
                ):
                    self.assertFalse(_is_closed_effect_program(replace(program, effects=[payload])))
                reduced = list(program.capability_dependencies[1:])
                closure = self.registry.closure(reduced, profile="commander_review").to_dict() if reduced else None
                self.assertFalse(_is_closed_effect_program(replace(
                    program, capability_dependencies=reduced, capability_closure=closure,
                )))

    def test_cars_e2e_catalog_action_celestial_judgment(self) -> None:
        rec = require_catalog_card(self, self.db, _CELESTIAL_NAME)
        self.assertEqual(rec.oracle_id, _CELESTIAL_OID)
        game = self.session(70240711)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("cars-cj", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        spell = self.add(game.engine, rec.name, seat=p1, zone="hand", ref="cars-cj-spell")
        # Two power-2 creatures (forces live choice) + one power-1 creature (auto-spared).
        bear_a = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="cars-cj-bear-a")
        bear_b = self.add(game.engine, "Grizzly Bears", seat=p2, zone="battlefield", ref="cars-cj-bear-b")
        solo = self.add(game.engine, "Llanowar Elves", seat=p2, zone="battlefield", ref="cars-cj-solo")
        bear_a_id, bear_b_id, solo_id = bear_a.object_id, bear_b.object_id, solo.object_id

        self.prepare(game, actor=p1, active=p1, mana={"W": 6})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        cast_act = _cast_offer(game, p1, spell.ref)
        self.assertIsNotNone(cast_act, "Expected live cast offer for Celestial Judgment")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": cast_act["id"], "pay": "auto"}),
        )
        res = game.act(f"pilot:{p1}", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        chose = False
        for _ in range(30):
            ps = list(game.pending_principals())
            if not ps or not game.state.stack:
                break
            pkt = game.packet(ps[0], full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                r = game.act(ps[0], {"a": "pass"})
                self.assertTrue(r.ok, r.summary)
            elif kind == "semantic.choice":
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(ps[0], {"action_id": "choose", "chosen_ref": solo.ref}),
                )
                r = game.act(ps[0], {"action_id": "choose", "chosen_ref": bear_a.ref})
                self.assertTrue(r.ok, r.summary)
                chose = True
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertTrue(chose, "Expected live Celestial Judgment choice for power 2 creatures")
        self.assertEqual(game.state.cards[bear_a_id].zone, "battlefield")
        self.assertEqual(game.state.cards[solo_id].zone, "battlefield")
        self.assertEqual(game.state.cards[bear_b_id].zone, "graveyard")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_cars_e2e_catalog_action_ghouls_night_out(self) -> None:
        rec = require_catalog_card(self, self.db, _GHOULS_NAME)
        self.assertEqual(rec.oracle_id, _GHOULS_OID)
        game = self.session(70240922)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("cars-gno", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        spell = self.add(game.engine, rec.name, seat=p1, zone="hand", ref="cars-gno-spell")
        c_own = self.add(game.engine, "Grizzly Bears", seat=p1, zone="graveyard", ref="cars-gno-a")
        c_opp = self.add(game.engine, "Llanowar Elves", seat=p2, zone="graveyard", ref="cars-gno-b")
        c_own_id, c_opp_id = c_own.object_id, c_opp.object_id

        self.prepare(game, actor=p1, active=p1, mana={"B": 5})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        cast_act = _cast_offer(game, p1, spell.ref)
        self.assertIsNotNone(cast_act, "Expected live cast offer for Ghouls' Night Out")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": cast_act["id"], "pay": "auto"}),
        )
        res = game.act(f"pilot:{p1}", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        choices = 0
        for _ in range(30):
            ps = list(game.pending_principals())
            if not ps or not game.state.stack:
                break
            pkt = game.packet(ps[0], full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                r = game.act(ps[0], {"a": "pass"})
                self.assertTrue(r.ok, r.summary)
            elif kind == "semantic.choice":
                la = dec["legal_actions"][0]
                fld = la["form"]["fields"][0]["name"]
                opts = la["form"]["fields"][0]["options"]
                pick = opts[0]["value"] if isinstance(opts[0], dict) else opts[0]
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(ps[0], {"action_id": "choose", fld: "nonexistent"}),
                )
                r = game.act(ps[0], {"action_id": "choose", fld: pick})
                self.assertTrue(r.ok, r.summary)
                choices += 1
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertEqual(choices, 2, "Expected one live graveyard choice per player")
        for oid in (c_own_id, c_opp_id):
            card = game.state.cards[oid]
            self.assertEqual(card.zone, "battlefield")
            self.assertEqual(card.controller, p1)
            eff = game.engine._effective_card_data(card)
            self.assertIn("Zombie", str(eff.get("type_line") or ""))
            self.assertIn("B", eff.get("colors") or ())
            self.assertIn("decayed", {str(k).casefold() for k in (eff.get("keywords") or ())})
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
