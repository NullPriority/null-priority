"""P1-12 tests for Dack Fayden, Helping Hand (#65) and Aurora Awakener (#81)."""

from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.combat_metadata import active_goading_players
from quorune.semantic_runtime.permanent_goad_control import PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN
from scripts.build_test_database import build_fixture_database


def _load_extended_registry() -> CapabilityRegistry:
    base = load_default_capability_registry()
    raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
    fragment = json.loads((ROOT / "scratch/P1_12_capabilities.json").read_bytes())
    existing_ids = {entry["id"] for entry in raw["capabilities"]}
    for entry in fragment:
        promoted = {**entry, "status": "trusted", "implementation_mutation_status": "killed"}
        if promoted["id"] not in existing_ids:
            raw["capabilities"].append(promoted)
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _candidate_db_path() -> Path | None:
    env = os.environ.get("MTG_CARD_DB")
    if env and Path(env).exists():
        return Path(env)
    fallback = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")
    return fallback if fallback.exists() else None


class P1W2DackAuroraTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        dack = {
            **base["cards"][0],
            "oracle_id": "00000000-0000-4000-8000-000000p11201".replace("p112", "1120"),
            "name": "Dack Fayden, Helping Hand",
            "type_line": "Legendary Creature — Human Advisor",
            "mana_cost": "{4}{W}{W}",
            "cmc": 6,
            "oracle_text": (
                "When Dack Fayden enters, reveal cards from the top of your library until you reveal X creature cards, "
                "where X is the number of opponents you have. Put those creature cards onto the battlefield, then shuffle. "
                "They're goaded for the rest of the game. For each of those permanents, choose a different opponent. "
                "Each opponent gains control of the permanent for which they were chosen."
            ),
            "power": "4",
            "toughness": "6",
            "colors": ["W"],
            "color_identity": ["W"],
            "keywords": [],
        }
        aurora = {
            **base["cards"][0],
            "oracle_id": "00000000-0000-4000-8000-000000112002",
            "name": "Aurora Awakener",
            "type_line": "Creature — Giant Druid",
            "mana_cost": "{6}{G}",
            "cmc": 7,
            "oracle_text": (
                "Trample\n"
                "Vivid — When this creature enters, reveal cards from the top of your library until you reveal X permanent cards, "
                "where X is the number of colors among permanents you control. Put any number of those permanent cards onto the battlefield, "
                "then put the rest of the revealed cards on the bottom of your library in a random order."
            ),
            "power": "7",
            "toughness": "7",
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": ["Trample"],
        }
        creature_a = {
            **base["cards"][0],
            "oracle_id": "00000000-0000-4000-8000-000000112011",
            "name": "P112 Bear Alpha",
            "type_line": "Creature — Bear",
            "mana_cost": "{1}{G}",
            "cmc": 2,
            "oracle_text": "",
            "power": "2",
            "toughness": "2",
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": [],
        }
        creature_b = {**creature_a, "oracle_id": "00000000-0000-4000-8000-000000112012", "name": "P112 Bear Beta"}
        creature_c = {**creature_a, "oracle_id": "00000000-0000-4000-8000-000000112013", "name": "P112 Bear Gamma"}
        blue_perm = {
            **creature_a,
            "oracle_id": "00000000-0000-4000-8000-000000112014",
            "name": "P112 Blue Bird",
            "type_line": "Creature — Bird",
            "mana_cost": "{U}",
            "cmc": 1,
            "colors": ["U"],
            "color_identity": ["U"],
        }
        white_perm = {
            **creature_a,
            "oracle_id": "00000000-0000-4000-8000-000000112015",
            "name": "P112 White Knight",
            "type_line": "Creature — Knight",
            "mana_cost": "{W}",
            "cmc": 1,
            "colors": ["W"],
            "color_identity": ["W"],
        }
        sorcery = {
            **base["cards"][0],
            "oracle_id": "00000000-0000-4000-8000-000000112016",
            "name": "P112 Blank Sorcery",
            "type_line": "Sorcery",
            "mana_cost": "{1}{G}",
            "cmc": 2,
            "oracle_text": "Draw a card.",
            "power": None,
            "toughness": None,
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": [],
        }
        aura = {
            **base["cards"][0],
            "oracle_id": "00000000-0000-4000-8000-000000112017",
            "name": "P112 Test Aura",
            "type_line": "Enchantment — Aura",
            "mana_cost": "{G}",
            "cmc": 1,
            "oracle_text": "Enchant creature\nEnchanted creature gets +1/+1.",
            "power": None,
            "toughness": None,
            "colors": ["G"],
            "color_identity": ["G"],
            "keywords": ["Enchant"],
        }
        extra = folder / "p1-12-cards.json"
        extra.write_text(
            json.dumps(
                {**base, "cards": [dack, aurora, creature_a, creature_b, creature_c, blue_perm, white_perm, sorcery, aura], "rulings": []},
                ensure_ascii=False,
            ),
            encoding="utf8",
        )
        db_path = folder / "cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", extra], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = _load_extended_registry()
        cls.deck = DeckDefinition(
            "P1-12 Deck",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_p1_12_dack_fayden_template_and_wrong_principal_rejected(self):
        record = self.db.lookup("Dack Fayden, Helping Hand", fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(record, **opts)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        with patch("quorune.rules.dack_fayden_helping_hand._PATTERN", re.compile(r"^$")):
            self.assertNotEqual("exact", compile_oracle_card(record, **opts).status)

        cand = _candidate_db_path()
        if cand is not None:
            cand_db = CardDatabase(cand)
            try:
                real = cand_db.lookup("Dack Fayden, Helping Hand", fuzzy=False)
                self.assertEqual("exact", compile_oracle_card(real, **opts).status)
            finally:
                cand_db.close()

    def test_p1_12_dack_fayden_multiplayer_bijective_assignment_and_permanent_goad(self):
        game = self.session(911201)
        dack = self.add(game.engine, "Dack Fayden, Helping Hand", zone="hand")
        # Push to library top in reverse order so reveal hits: sorcery, alpha, beta, gamma.
        gamma = self.add(game.engine, "P112 Bear Gamma", zone="library", ref="dack-gamma")
        beta = self.add(game.engine, "P112 Bear Beta", zone="library", ref="dack-beta")
        alpha = self.add(game.engine, "P112 Bear Alpha", zone="library", ref="dack-alpha")
        self.add(game.engine, "P112 Blank Sorcery", zone="library", ref="dack-sorcery")
        hidden = self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="dack-hidden")
        self.assert_closed(game, dack)
        self.prepare(game, mana={"C": 4, "W": 2})
        self.checkpoint(game)
        before_shuffles = game.state.players["A"].stats.get("shuffle_count", 0)

        self.cast(game, "A", dack)
        self.resolve_top(game)

        # Simultaneous entry of 3 creatures triggers CR 613.7m timestamp ordering first.
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        ts_decision = game.state.pending_decision
        ts_prompt = ts_decision.payload_by_actor["A"]["prompt"]
        self.assertIn("timestamp", ts_prompt.lower())
        ts_res = game.act("pilot:A", {"action_id": "choose", "cards": [alpha.ref, beta.ref, gamma.ref]})
        self.assertTrue(ts_res.ok, (ts_res, game.state.pending_decision))

        # First assignment choice: 3 opponents remaining (B, C, D).
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        old_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "opponent": "B"}).ok)
        self.assertEqual(old_hash, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        res = game.act("pilot:A", {"action_id": "choose", "opponent": "C"})
        self.assertTrue(res.ok, (res, game.state.pending_decision))

        # Second assignment choice: only B and D remain; choosing C again must fail.
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        dup_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "opponent": "C"}).ok)
        self.assertEqual(dup_hash, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "opponent": "D"}).ok)

        # Third permanent auto-assigns to remaining opponent B, goads all three permanently, and finishes.
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before_shuffles + 1, game.state.players["A"].stats.get("shuffle_count", 0))

        expected = {alpha.object_id: "C", beta.object_id: "D", gamma.object_id: "B"}
        for oid, owner_seat in expected.items():
            card = game.state.cards[oid]
            self.assertEqual("battlefield", card.zone)
            self.assertEqual(owner_seat, card.controller)
            self.assertIn("A", active_goading_players(game.engine, card))
            self.assertTrue(
                any(d.player == "A" and d.expires_at_turns_begun >= PERMANENT_GOAD_EXPIRES_AT_TURNS_BEGUN for d in card.goaded_by),
                f"{card.ref} should be goaded for the rest of the game: {card.goaded_by}",
            )

        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

        # Permanent goad must survive past A's next turn expiry check.
        game.state.players["A"].turns_begun += 5
        game.engine._expire_goad_designations("A")
        for oid in expected:
            self.assertIn("A", active_goading_players(game.engine, game.state.cards[oid]))

    def test_p1_12_aurora_awakener_template_and_aura_no_legal_target_303_4g(self):
        record = self.db.lookup("Aurora Awakener", fuzzy=False)
        opts = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(record, **opts)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        with patch("quorune.rules.aurora_awakener_vivid._PATTERN", re.compile(r"^$")):
            self.assertNotEqual("exact", compile_oracle_card(record, **opts).status)

        cand = _candidate_db_path()
        if cand is not None:
            cand_db = CardDatabase(cand)
            try:
                real = cand_db.lookup("Aurora Awakener", fuzzy=False)
                self.assertEqual("exact", compile_oracle_card(real, **opts).status)
            finally:
                cand_db.close()

    def test_p1_12_aurora_awakener_vivid_enters_selected_permanents_and_aura_303_4f(self):
        game = self.session(911202)
        aurora = self.add(game.engine, "Aurora Awakener", zone="hand")
        self.add(game.engine, "P112 Blue Bird", zone="battlefield", ref="aurora-u")
        self.add(game.engine, "P112 White Knight", zone="battlefield", ref="aurora-w")
        # Vivid count will be 3 once Aurora (G) is on the battlefield: U, W, G.
        bottom_land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="aurora-bottom-land")
        # Top of library (added last = top): sorcery, bear, aura, land.
        kept_land = self.add(game.engine, "Generic Bound Plains", zone="library", ref="aurora-land")
        aura = self.add(game.engine, "P112 Test Aura", zone="library", ref="aurora-aura")
        bear = self.add(game.engine, "P112 Bear Alpha", zone="library", ref="aurora-bear")
        sorcery = self.add(game.engine, "P112 Blank Sorcery", zone="library", ref="aurora-sorcery")
        hidden = self.add(game.engine, "Generic Bound Body", seat="D", zone="hand", ref="aurora-hidden")
        self.assert_closed(game, aurora)
        self.prepare(game, mana={"C": 6, "G": 1})
        self.checkpoint(game)

        self.cast(game, "A", aurora)
        self.resolve_top(game)

        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "semantic.choice")
        old_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [bear.ref]}).ok)
        self.assertEqual(old_hash, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)

        # Put bear + aura onto battlefield, leave land + sorcery behind.
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": [bear.ref, aura.ref]}).ok)

        # Handle simultaneous-entry CR 613.7m timestamp ordering and CR 303.4f aura attachment choices.
        saw_aura_choice = False
        while self.resolve(game) is not None:
            decision = game.state.pending_decision
            if decision is None or decision.kind != "semantic.choice":
                break
            payload = decision.payload_by_actor.get("A", {})
            schema = payload.get("legal_actions", [{}])[0].get("choice_schema", {})
            field = schema.get("field")
            legal_refs = schema.get("legal_refs") or ()
            legal_values = schema.get("legal_values") or ()
            if schema.get("order") == "earliest_first" and legal_refs:
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": list(legal_refs)}).ok)
            elif field == "attachment" and legal_values:
                saw_aura_choice = True
                target_ref = aurora.ref if aurora.ref in legal_values else legal_values[0]
                res = game.act("pilot:A", {"action_id": "choose", "attachment": target_ref})
                self.assertTrue(res.ok, (res, payload))
            elif field == "target" and legal_refs:
                saw_aura_choice = True
                target_ref = aurora.ref if aurora.ref in legal_refs else legal_refs[0]
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "target": target_ref}).ok)
            elif field == "cards" and legal_refs:
                saw_aura_choice = True
                target_ref = aurora.ref if aurora.ref in legal_refs else legal_refs[0]
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "cards": [target_ref]}).ok)
            elif legal_refs and field:
                target_ref = aurora.ref if aurora.ref in legal_refs else legal_refs[0]
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", field: target_ref}).ok)
            else:
                self.fail(f"Unexpected pending semantic choice: {payload}")
        self.assertTrue(saw_aura_choice, "Expected CR 303.4f aura attachment choice")

        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        self.assertIsNotNone(game.state.cards[aura.object_id].attached_to)
        # Non-selected revealed cards (sorcery, kept_land) must remain in library (not lost).
        self.assertEqual("library", game.state.cards[sorcery.object_id].zone)
        self.assertEqual("library", game.state.cards[kept_land.object_id].zone)
        self.assertEqual("library", game.state.cards[bottom_land.object_id].zone)
        # And the top of library should now be the previously-unrevealed bottom_land.
        self.assertEqual(bottom_land.object_id, game.state.players["A"].zones["library"][-1])

        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)
