"""Focused E2E and unit tests for ETB each-opponent declaration-token and party-drain effects.

Covers:
- Pursued Whale (6de2d53c-06e3-4c56-a5cf-c9cb2db42527)
- Malakir Blood-Priest (3a3cb6fe-24ef-4c09-8ff8-f303fc472a8b)
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.targeted_spell_costs import targeted_spell_cost_template
from quorune.record import authoritative_state_hash
from quorune.rules import etb_each_opponent_effect as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.targeted_spell_costs import TARGETED_SPELL_COST_CAPABILITY

PURSUED_WHALE_NAME = "Pursued Whale"
PURSUED_WHALE_ORACLE_ID = "6de2d53c-06e3-4c56-a5cf-c9cb2db42527"
PURSUED_WHALE_ETB_LINE = (
    'When this creature enters, each opponent creates a 1/1 red Pirate creature token '
    'with "This token can\'t block" and "Creatures you control attack each combat if able."'
)
PURSUED_WHALE_TAX_LINE = (
    "Spells your opponents cast that target this creature cost {3} more to cast."
)

MALAKIR_NAME = "Malakir Blood-Priest"
MALAKIR_ORACLE_ID = "3a3cb6fe-24ef-4c09-8ff8-f303fc472a8b"
MALAKIR_ETB_LINE = (
    "When this creature enters, each opponent loses X life and you gain X life, "
    "where X is the number of creatures in your party. "
    "(Your party consists of up to one each of Cleric, Rogue, Warrior, and Wizard.)"
)


class EtbEachOpponentEffectUnitTests(unittest.TestCase):
    def test_etb_each_opponent_effect_token_template_and_specs(self) -> None:
        whale_compiled = owner.compile_etb_each_opponent_template(
            PURSUED_WHALE_ETB_LINE,
            source_is_permanent=True,
        )
        self.assertIsNotNone(whale_compiled)
        template_id, effects, target_schema, mechanics = whale_compiled
        self.assertEqual(template_id, owner.TEMPLATE_OPPONENT_TOKEN)
        self.assertIsNone(target_schema)
        self.assertIn(owner.OPPONENT_TOKEN_MECHANIC, mechanics)
        expected_whale = owner.etb_opponent_declaration_token_effect(
            power="1",
            toughness="1",
            colors=("R",),
            subtype="Pirate",
            quantity=1,
            controller="$controller",
        )
        self.assertEqual(effects, (expected_whale,))
        self.assertEqual(
            owner.etb_each_opponent_effect_node_capabilities(effects, target_schema),
            owner.OPPONENT_TOKEN_DEPENDENCIES,
        )
        self.assertEqual(
            owner.etb_each_opponent_effect_runtime_dependencies(
                SimpleNamespace(
                    provenance={"template_id": owner.TEMPLATE_OPPONENT_TOKEN},
                    effects=effects,
                    handlers=(),
                    target_schema=None,
                )
            ),
            owner.OPPONENT_TOKEN_DEPENDENCIES,
        )

        # Existing targeted spell cost owner already compiles Pursued Whale's second line.
        tax_compiled = targeted_spell_cost_template(
            PURSUED_WHALE_TAX_LINE,
            source_name=PURSUED_WHALE_NAME,
        )
        self.assertIsNotNone(tax_compiled)
        self.assertEqual(tax_compiled[2], TARGETED_SPELL_COST_CAPABILITY)
        self.assertEqual(tax_compiled[1]["modifier"]["generic"], 3)

        # Generalized token line (different stats, color, subtype, legacy phrasing).
        merfolk_line = (
            'When this creature enters the battlefield, each opponent creates a 2/2 blue Merfolk '
            'creature token with "This token can\'t block" and '
            '"Creatures you control attack each combat if able."'
        )
        merfolk_compiled = owner.compile_etb_each_opponent_template(merfolk_line)
        self.assertIsNotNone(merfolk_compiled)
        self.assertEqual(
            merfolk_compiled[1],
            (
                owner.etb_opponent_declaration_token_effect(
                    power="2",
                    toughness="2",
                    colors=("U",),
                    subtype="Merfolk",
                ),
            ),
        )
        self.assertIsNone(
            owner.compile_etb_each_opponent_template(PURSUED_WHALE_ETB_LINE, source_is_permanent=False)
        )

        token_spec = owner.EtbOpponentDeclarationTokenSpec()
        self.assertEqual(owner.EtbOpponentDeclarationTokenSpec.from_dict(token_spec.to_dict()), token_spec)
        op, parsed = owner.parse_etb_each_opponent_effect(expected_whale)
        self.assertEqual(op, owner.OPERATION_OPPONENT_TOKEN)
        self.assertEqual(parsed, token_spec)

        for bad_token_kw in (
            {"controller": ""},
            {"power": "X"},
            {"toughness": "-1"},
            {"colors": ("R", "R")},
            {"colors": ("X",)},
            {"subtype": "NotARealSubtype"},
            {"quantity": 0},
            {"quantity": True},
            {"cant_block": False},
            {"controlled_attack_each_combat": False},
        ):
            with self.subTest(bad_token_kw=bad_token_kw):
                with self.assertRaises(ValueError):
                    owner.EtbOpponentDeclarationTokenSpec(**bad_token_kw)

    def test_etb_each_opponent_effect_party_drain_template_and_specs(self) -> None:
        malakir_compiled = owner.compile_etb_each_opponent_template(MALAKIR_ETB_LINE)
        self.assertIsNotNone(malakir_compiled)
        self.assertEqual(malakir_compiled[0], owner.TEMPLATE_PARTY_DRAIN)
        self.assertIsNone(malakir_compiled[2])
        self.assertIn(owner.PARTY_DRAIN_MECHANIC, malakir_compiled[3])
        expected_malakir = owner.etb_party_drain_effect(controller="$controller")
        self.assertEqual(malakir_compiled[1], (expected_malakir,))
        self.assertEqual(
            owner.etb_each_opponent_effect_node_capabilities(malakir_compiled[1], None),
            owner.PARTY_DRAIN_DEPENDENCIES,
        )
        self.assertEqual(
            owner.etb_each_opponent_effect_runtime_dependencies(
                SimpleNamespace(
                    provenance={"template_id": owner.TEMPLATE_PARTY_DRAIN},
                    effects=malakir_compiled[1],
                    handlers=(),
                    target_schema=None,
                )
            ),
            owner.PARTY_DRAIN_DEPENDENCIES,
        )
        short_malakir = (
            "When this creature enters the battlefield, each opponent loses X life and "
            "you gain X life, where X is the number of creatures in your party."
        )
        self.assertEqual(owner.compile_etb_each_opponent_template(short_malakir), malakir_compiled)
        self.assertIsNone(
            owner.compile_etb_each_opponent_template(MALAKIR_ETB_LINE, source_is_permanent=False)
        )

        drain_spec = owner.EtbPartyDrainSpec()
        self.assertEqual(owner.EtbPartyDrainSpec.from_dict(drain_spec.to_dict()), drain_spec)
        expected_whale = owner.etb_opponent_declaration_token_effect()
        for bad_effect in (
            {**expected_whale, "extra": 1},
            {**expected_whale, owner.FIELD: 2},
            {**expected_whale, "op": "unknown_op"},
            {**expected_malakir, owner.SPEC_FIELD: {"controller": "$controller", "metric": "devotion"}},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(ValueError):
                    owner.parse_etb_each_opponent_effect(bad_effect)
                self.assertEqual(owner.etb_each_opponent_effect_node_capabilities((bad_effect,), None), ())


class EtbEachOpponentEffectEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB each opponent effect",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _pass_stack(self, game, caster: str) -> None:
        self.assertTrue(game.state.stack, "Expected spell or triggered ability on the stack")
        seen_opponent = False
        for _ in range(48):
            if not game.state.stack:
                break
            pending = game.state.pending_decision
            if pending is None or pending.kind != "priority":
                break
            principal = game.pending_principals()[0]
            if principal != f"pilot:{caster}":
                seen_opponent = True
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.assertFalse(game.state.stack, "Expected stack to empty after priority passes")
        self.assertTrue(seen_opponent, "Expected an opponent priority window before resolution")

    def _cast_from_hand(
        self,
        game,
        seat: str,
        card_ref: str,
        *,
        mana: dict[str, int],
        targets: list[str] | None = None,
    ) -> None:
        self.prepare(game, actor=seat, active="A", mana=mana)
        pkt = game.packet(f"pilot:{seat}", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{card_ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{card_ref} in legal actions for seat {seat}")
        payload: dict[str, object] = {"action_id": cast_act["id"], "pay": "auto"}
        if targets is not None:
            payload["targets"] = targets
        res = game.act(f"pilot:{seat}", payload)
        self.assertTrue(res.ok, res.summary)
        self._pass_stack(game, seat)

    def test_etb_each_opponent_effect_catalog_oracle_identity_and_pursued_whale_tax_e2e(self) -> None:
        whale = require_catalog_card(self, self.db, PURSUED_WHALE_NAME)
        malakir = require_catalog_card(self, self.db, MALAKIR_NAME)
        unsummon = require_catalog_card(self, self.db, "Unsummon")
        bear = require_catalog_card(self, self.db, "Grizzly Bears")

        self.assertEqual(whale.oracle_id, PURSUED_WHALE_ORACLE_ID)
        self.assertEqual(malakir.oracle_id, MALAKIR_ORACLE_ID)
        self.assertEqual(whale.oracle_text.splitlines()[0], PURSUED_WHALE_ETB_LINE)
        self.assertEqual(whale.oracle_text.splitlines()[1], PURSUED_WHALE_TAX_LINE)
        self.assertEqual(malakir.oracle_text, MALAKIR_ETB_LINE)
        self.assertIsNotNone(owner.compile_etb_each_opponent_template(whale.oracle_text.splitlines()[0]))
        self.assertIsNotNone(owner.compile_etb_each_opponent_template(malakir.oracle_text))
        self.assertIsNotNone(
            targeted_spell_cost_template(whale.oracle_text.splitlines()[1], source_name=whale.name)
        )

        game = self.session(82806171)
        whale_card = self.add(game.engine, whale.name, seat="A", zone="hand", ref="pursued-whale-src")
        other_bear = self.add(game.engine, bear.name, seat="A", zone="battlefield", ref="bear-tax-other")
        other_bear.acquired_control_turn_count = -1
        sentinel = make_unique_sentinel("etb-each-opponent-effect", "whale-hand")
        self.add(game.engine, "Plains", seat="A", zone="hand", ref=sentinel)
        bounce = self.add(game.engine, unsummon.name, seat="B", zone="hand", ref="unsummon-b")
        self.add(game.engine, "Island", seat="B", ref="island-b-1")
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("B", "C", "D"))

        # Cast Pursued Whale from hand via unmodified legal["actions"] -> game.act(...) and resolve stack + ETB.
        self._cast_from_hand(game, "A", whale_card.ref, mana={"U": 2, "C": 5})
        self.assertEqual(game.state.cards[whale_card.object_id].zone, "battlefield")
        whale_perm = game.state.cards[whale_card.object_id]

        # Give seat B only {U} mana: Unsummon IS offered (can target other_bear), NOT enough for whale's +{3} tax.
        self.prepare(game, actor="B", active="A", mana={"U": 1})
        packet_b = game.packet("pilot:B", full=True)
        cast_action = find_legal_action(packet_b, action_id=f"cast:{bounce.ref}")
        self.assertIsNotNone(cast_action, "Expected Unsummon cast action with {U} mana and legal creature targets")
        legal_refs = set((cast_action.get("target_schema") or {}).get("legal_refs") or ())
        self.assertIn(other_bear.ref, legal_refs)
        self.assertNotIn(whale_perm.ref, legal_refs)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {"action_id": cast_action["id"], "targets": [whale_perm.ref], "pay": "auto"},
            ),
        )

        # Positive control: with {3}{U} mana, seat B can legally target and bounce Pursued Whale.
        self.prepare(game, actor="B", active="A", mana={"U": 1, "C": 3})
        packet_b_taxed = game.packet("pilot:B", full=True)
        cast_taxed = find_legal_action(packet_b_taxed, action_id=f"cast:{bounce.ref}")
        self.assertIsNotNone(cast_taxed, "Expected Unsummon cast action with {3}{U} mana")
        taxed_refs = set((cast_taxed.get("target_schema") or {}).get("legal_refs") or ())
        self.assertIn(whale_perm.ref, taxed_refs)
        res_bounce = game.act(
            "pilot:B",
            {"action_id": cast_taxed["id"], "targets": [whale_perm.ref], "pay": "auto"},
        )
        self.assertTrue(res_bounce.ok, res_bounce.summary)
        self._pass_stack(game, "B")
        self.assertEqual(game.state.cards[whale_card.object_id].zone, "hand")

        reloaded = assert_replay_hash_match(self, self, game)
        self.assertEqual(
            authoritative_state_hash(self.replay(game, load=True).state),
            authoritative_state_hash(reloaded.state),
        )

    def test_etb_each_opponent_effect_pirate_token_creation_cant_block_must_attack_and_replay(self) -> None:
        whale = require_catalog_card(self, self.db, PURSUED_WHALE_NAME)
        bear = require_catalog_card(self, self.db, "Grizzly Bears")
        game = self.session(82806172)
        whale_card = self.add(game.engine, whale.name, seat="A", zone="hand", ref="whale-token-src")
        b_other = self.add(game.engine, bear.name, seat="B", ref="bear-b-other")
        b_other.acquired_control_turn_count = -1
        a_other = self.add(game.engine, bear.name, seat="A", ref="bear-a-own")
        a_other.acquired_control_turn_count = -1
        sentinel = make_unique_sentinel("etb-each-opponent-effect", "pirate-privacy")
        self.add(game.engine, "Plains", seat="A", zone="hand", ref=sentinel)
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("B", "C", "D"))

        # Cast Pursued Whale with insufficient mana first (negative rollback control).
        self.prepare(game, actor="A", active="A", mana={"U": 1, "C": 1})
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{whale_card.ref}", "pay": "auto"}),
        )

        # Cast Pursued Whale from hand via unmodified legal["actions"] -> game.act(...) and resolve stack + ETB.
        self._cast_from_hand(game, "A", whale_card.ref, mana={"U": 2, "C": 5})
        self.assertEqual(game.state.cards[whale_card.object_id].zone, "battlefield")

        tokens = [
            card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token
        ]
        opponents = tuple(seat for seat in game.engine.active_seats if seat != "A")
        self.assertEqual(sorted(tok.controller for tok in tokens), sorted(opponents))
        for tok in tokens:
            self.assertEqual(tok.printed_name, "Pirate Token")
            self.assertTrue(tok.annotations.get("cant_block"))
            self.assertTrue(tok.annotations.get(owner.CONTROLLED_ATTACK_ANNOTATION))
            self.assertTrue(
                any(
                    frag.get("kind") == "declaration_restriction"
                    and (frag.get("value") or {}).get("template_id") == owner.SELF_BLOCK_PROHIBITION.template_id
                    for frag in (tok.annotations.get("ability_fragments") or ())
                )
            )
        pirate = next(tok for tok in tokens if tok.controller == "B")

        # CR 508.1d: seat B's creatures must attack each combat if able; seat A's are unaffected.
        reqs_b_other = owner.controlled_attack_each_combat_requirements(game.engine, b_other)
        reqs_b_pirate = owner.controlled_attack_each_combat_requirements(game.engine, pirate)
        reqs_a_own = owner.controlled_attack_each_combat_requirements(game.engine, a_other)
        self.assertEqual(len(reqs_b_other), 1)
        self.assertEqual(reqs_b_other[0].kind, "choose")
        self.assertEqual(reqs_b_other[0].variable, b_other.ref)
        self.assertEqual(len(reqs_b_pirate), 1)
        self.assertEqual(reqs_a_own, ())

        # Phased-out Pirate token stops forcing attacks.
        pirate.phased_out = True
        self.assertEqual(owner.controlled_attack_each_combat_requirements(game.engine, b_other), ())
        pirate.phased_out = False
        self.assertEqual(len(owner.controlled_attack_each_combat_requirements(game.engine, b_other)), 1)

        # Negative control: nonexistent action leaves authoritative state hash unchanged.
        before = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "cast:nonexistent-whale-ref", "pay": "auto"}),
        )
        self.assertEqual(authoritative_state_hash(game.state), before)
        assert_replay_hash_match(self, self, game)

    def test_etb_each_opponent_effect_party_drain_counts_max_matching_and_replays(self) -> None:
        malakir = require_catalog_card(self, self.db, MALAKIR_NAME)
        dawnbringer = require_catalog_card(self, self.db, "Dawnbringer Cleric")
        wandering_mage = require_catalog_card(self, self.db, "Wandering Mage")
        rogue_card = require_catalog_card(self, self.db, "Guul Draz Vampire")
        warrior_card = require_catalog_card(self, self.db, "Unyielding Krumar")

        game = self.session(82806173)
        sentinel = make_unique_sentinel("etb-each-opponent-effect", "party-privacy")
        self.add(game.engine, "Plains", seat="B", zone="hand", ref=sentinel)
        cleric_extra = self.add(game.engine, dawnbringer.name, seat="A", ref="party-cleric-extra")
        m1 = self.add(game.engine, malakir.name, seat="A", zone="hand", ref="malakir-cast-1")
        m2 = self.add(game.engine, malakir.name, seat="A", zone="hand", ref="malakir-cast-2")
        m3 = self.add(game.engine, malakir.name, seat="A", zone="hand", ref="malakir-cast-3")
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("A", "C", "D"))
        opponents = tuple(seat for seat in game.engine.active_seats if seat != "A")
        life_a_0 = game.state.players["A"].life
        life_opp_0 = {seat: game.state.players[seat].life for seat in opponents}

        # Negative rollback control: casting Malakir Blood-Priest with wrong actor / insufficient mana.
        self.prepare(game, actor="A", active="A", mana={"B": 0, "C": 0})
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"cast:{m1.ref}", "pay": "auto"}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": f"cast:{m1.ref}", "pay": "auto"}),
        )

        # 1. Two Clerics (Malakir + Dawnbringer Cleric) -> party size 1 (duplicates don't double-count).
        self._cast_from_hand(game, "A", m1.ref, mana={"B": 1, "C": 1})
        self.assertEqual(game.state.cards[m1.object_id].zone, "battlefield")
        self.assertEqual(game.state.players["A"].life, life_a_0 + 1)
        for seat in opponents:
            self.assertEqual(game.state.players[seat].life, life_opp_0[seat] - 1)

        # 2. Replace extra Cleric with multi-type Cleric Wizard -> party size 2 (ruling 18574).
        game.engine.move_card(cleric_extra.object_id, "exile", log=False, semantic_events=False)
        self.add(game.engine, wandering_mage.name, seat="A", ref="party-cleric-wizard")
        self._cast_from_hand(game, "A", m2.ref, mana={"B": 1, "C": 1})
        self.assertEqual(game.state.cards[m2.object_id].zone, "battlefield")
        self.assertEqual(game.state.players["A"].life, life_a_0 + 1 + 2)
        for seat in opponents:
            self.assertEqual(game.state.players[seat].life, life_opp_0[seat] - 1 - 2)

        # 3. Add Rogue, Warrior, and another Cleric -> capped at max 4 (ruling 18575).
        self.add(game.engine, rogue_card.name, seat="A", ref="party-rogue")
        self.add(game.engine, warrior_card.name, seat="A", ref="party-warrior")
        self.add(game.engine, dawnbringer.name, seat="A", ref="party-cleric-3")
        self._cast_from_hand(game, "A", m3.ref, mana={"B": 1, "C": 1})
        self.assertEqual(game.state.cards[m3.object_id].zone, "battlefield")
        self.assertEqual(game.state.players["A"].life, life_a_0 + 1 + 2 + 4)
        for seat in opponents:
            self.assertEqual(game.state.players[seat].life, life_opp_0[seat] - 1 - 2 - 4)

        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
