"""Live E2E catalog-action suite for Vehicle crew-history attack tokens and once-per-turn Crew.

Covers:
- Luxurious Locomotive (oracle_id: c68c2a98-9a6d-4199-af3a-78eb92beda48)
  - Crew 1. Activate only once each turn. (native ActivationLimit.ONCE_PER_TURN)
  - Whenever this Vehicle attacks, create a Treasure token for each creature that crewed it this turn.

Verifies real unmodified game.act(...) offers, CR 608.2h crew-history persistence when a crewing
creature leaves the battlefield before combat, once-per-turn activation lockout, hidden-info privacy
sentinel, atomic rollback authoritative_state_hash, and replay(load=True) hash match.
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

_LOCO_NAME = "Luxurious Locomotive"
_LOCO_ORACLE_ID = "c68c2a98-9a6d-4199-af3a-78eb92beda48"


def _pass_all_priority(test_case: unittest.TestCase, game) -> None:
    for _ in range(25):
        principals = list(game.pending_principals())
        if not principals or not game.state.stack:
            break
        principal = principals[0]
        res = game.act(principal, {"a": "pass"})
        test_case.assertTrue(res.ok, res.summary)


class VehicleCrewAttackTokensLiveE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Vehicle Crew Attack Tokens E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_vact_compiles_exact_all_profiles(self) -> None:
        from dataclasses import replace

        rec = require_catalog_card(self, self.db, _LOCO_NAME)
        self.assertEqual(rec.oracle_id, _LOCO_ORACLE_ID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                rec, capability_registry=self.registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"{_LOCO_NAME} on {profile}: {ir.material_residuals}")
        # Negative mutants: non-self-attack triggers must NOT match vehicle_attack_treasure_per_crew.
        for bad_subject in ("a creature", "another creature you control"):
            mutant_text = rec.oracle_text.replace("Whenever this Vehicle attacks,", f"Whenever {bad_subject} attacks,")
            mutant = replace(rec, oracle_text=mutant_text)
            ir_bad = compile_oracle_card(mutant, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual(ir_bad.status, "exact", f"Mutant {bad_subject!r} must not compile exact")

    def test_vact_e2e_catalog_action_luxurious_locomotive(self) -> None:
        rec = require_catalog_card(self, self.db, _LOCO_NAME)
        self.assertEqual(rec.oracle_id, _LOCO_ORACLE_ID)
        game = self.session(70263055)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("vact-loco", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        loco = self.add(game.engine, rec.name, seat=p1, zone="battlefield", ref="vact-loco")
        loco_id = loco.object_id
        crew1 = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="vact-c1")
        crew2 = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="battlefield", ref="vact-c2")
        crew3 = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="vact-c3")
        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        def _crew_offer():
            pkt = game.packet(f"pilot:{p1}", full=True)
            for act in pkt["decision"]["ctx"]["legal"]["actions"]:
                if act.get("source") == loco.ref and str(act.get("id", "")).startswith("activate:"):
                    return act
            return None

        crew_act = _crew_offer()
        self.assertIsNotNone(crew_act, "Expected live Crew 1 offer on Luxurious Locomotive")

        # Negative rollback: opponent cannot activate Crew; bogus crew ref rolls back cleanly.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": crew_act["id"], "cost_cards": [crew1.ref]}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": crew_act["id"], "cost_cards": ["nonexistent"]}),
        )

        # Crew 1 tapping TWO distinct creatures (overpaying Crew 1 is legal under CR 702.122a).
        res = game.act(
            f"pilot:{p1}",
            {"action_id": crew_act["id"], "cost_cards": [crew1.ref, crew2.ref]},
        )
        self.assertTrue(res.ok, res.summary)
        _pass_all_priority(self, game)

        # Once-per-turn lockout: crew3 is untapped and >=1 power, yet Crew 1 is no longer offered.
        self.assertFalse(crew3.tapped)
        self.assertIsNone(_crew_offer(), "Expected Crew 1 once-each-turn lockout after first activation")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": crew_act["id"], "cost_cards": [crew3.ref]}),
        )

        # Move one crewing creature off the battlefield BEFORE combat (CR 608.2h history check).
        game.engine.move_card(crew1.object_id, "graveyard", reason="vact-lki-test")

        # Advance to declare attackers and attack with Luxurious Locomotive.
        attacked = False
        for _ in range(30):
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                if attacked and not game.state.stack:
                    break
                r = game.act(principal, {"a": "pass"})
                self.assertTrue(r.ok, r.summary)
            elif kind == "combat.attackers":
                r = game.act(principal, {"a": "attack", "attackers": {loco.ref: p2}})
                self.assertTrue(r.ok, r.summary)
                attacked = True
            elif kind == "combat.blockers":
                r = game.act(principal, {"a": "block", "blockers": {}})
                self.assertTrue(r.ok, r.summary)
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertTrue(attacked, "Expected live combat.attackers declaration for Luxurious Locomotive")
        self.assertEqual(game.state.cards[loco_id].zone, "battlefield")
        treasures = [
            c for c in game.state.cards.values()
            if c.zone == "battlefield"
            and c.controller == p1
            and c.object_kind == "token"
            and "treasure" in str(game.engine._effective_card_data(c).get("type_line") or "").casefold()
        ]
        self.assertEqual(len(treasures), 2, f"Expected 2 Treasure tokens (including departed crewer), got {len(treasures)}")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
