"""E2E catalog action and contract tests for neutral ETB-or-attack triggers.

Covers:
1. ``Sigarda's Vanguard`` (``147d8a1f-fe82-4078-a281-29a2eed4c750``):
   Flash; Flying; untargeted ETB-or-attack trigger choosing any number of
   creatures with different live powers to gain double strike until end of turn
   (Scryfall rulings 2021-09-24: 6691, 6692).
2. ``Ethereal Valkyrie`` (``f0f7c3df-52f8-4835-a18f-69e56ffa3432``):
   Flying; ETB-or-attack trigger drawing a card, then exiling a card from hand
   face down as owner-private foretold with foretell cost equal to its mana
   cost reduced by ``{2}`` generic only (Scryfall rulings 2021-02-05: 76130,
   76131, 76133, 76136, 76137).
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from mechanic_suite_support import (
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.cast_lifecycles import current_foretell
from quorune.compiled_cast_lifecycles import compiled_staged_prices
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.etb_or_attack_triggers import (
    ACTIVE_ZONE,
    DEPENDENCIES,
    DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
    DISTINCT_POWERS_DOUBLE_STRIKE_OP,
    DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE,
    DRAW_EXILE_FORETELL_DEPENDENCIES,
    DRAW_EXILE_FORETELL_FIELD,
    DRAW_EXILE_FORETELL_OP,
    DRAW_EXILE_FORETELL_TEMPLATE,
    EVENT,
    build_reduced_foretell_spec,
    compile_etb_or_attack_distinct_powers_double_strike,
    compile_etb_or_attack_draw_exile_foretell,
    etb_or_attack_node_capabilities,
    etb_or_attack_runtime_dependencies,
    live_battlefield_creatures_with_powers,
    reduce_ordinary_mana_cost,
)


_VANGUARD_NAME = "Sigarda's Vanguard"
_VANGUARD_ORACLE_ID = "147d8a1f-fe82-4078-a281-29a2eed4c750"
_VALKYRIE_NAME = "Ethereal Valkyrie"
_VALKYRIE_ORACLE_ID = "f0f7c3df-52f8-4835-a18f-69e56ffa3432"

_CREATURE_1_NAME = "Llanowar Elves"
_CREATURE_2A_NAME = "Grizzly Bears"
_CREATURE_2B_NAME = "Bear Cub"
_FORETELL_DUAL_NAME = "Saw It Coming"
_CANCEL_NAME = "Cancel"
_SEATS = ("A", "B", "C", "D")


class EtbOrAttackTriggersE2ETests(SelectedCatalogFixture, unittest.TestCase):
    def _ready_main_session(self, seed: int):
        self.use_selected_catalog()
        game = self.session(seed)
        engine = game.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        return game

    def _grant_priority(self, game) -> None:
        game.engine._grant_priority("A")
        game.engine.pump()

    def _card_by_ref(self, engine, ref: str):
        for card in engine.state.cards.values():
            if card.ref == ref:
                return card
        raise AssertionError(f"Card with ref {ref!r} not found")

    def _effective_keywords(self, engine, card) -> set[str]:
        return {
            str(kw).strip().casefold()
            for kw in engine._effective_card_data(card).get("keywords", ())
        }

    def _find_cast_action(self, packet: dict, ref: str) -> dict:
        actions = (packet.get("decision") or {}).get("legal_actions") or []
        for action in actions:
            if action.get("kind") == "cast" and action.get("card") == ref:
                return action
        self.fail(f"No legal cast action found for ref {ref!r}; got {[a.get('id') for a in actions]}")

    def _pass_until_choice(self, game, *, max_steps: int = 24) -> tuple[str, dict, dict]:
        for _ in range(max_steps):
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                kind = dec.get("kind")
                if kind == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]})
                    acted = True
                    break
                return seat, pkt, dec
            if not acted:
                self.fail("Reached no pending decision before semantic.choice appeared")
        self.fail(f"Did not reach semantic.choice within {max_steps} priority passes")

    def _pass_until_next_turn(self, game, *, start_turn: int, max_steps: int = 60) -> None:
        engine = game.engine
        for _ in range(max_steps):
            if engine.state.turn_sequence > start_turn:
                return
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                kind = dec.get("kind")
                if kind == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]})
                    acted = True
                    break
                if kind == "combat.attackers":
                    attack_action = dec["legal_actions"][0]
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": attack_action["id"], "attackers": {}},
                    )
                    acted = True
                    break
                if kind == "cleanup.discard":
                    discard_action = dec["legal_actions"][0]
                    count = int((dec.get("ctx") or {}).get("count") or 0)
                    hand_ids = [row["id"] for row in ((dec.get("ctx") or {}).get("hand") or ())][:count]
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": discard_action["id"], "cards": hand_ids},
                    )
                    acted = True
                    break
                self.fail(f"Unexpected non-priority decision while advancing turn: seat={seat} kind={kind} dec={dec}")
            if not acted:
                self.fail("No pending decision while advancing turn")
        self.fail(f"Turn did not advance past {start_turn} within {max_steps} steps")

    def _pass_until_stack_empty(self, game, *, max_steps: int = 20) -> None:
        engine = game.engine
        for _ in range(max_steps):
            if not engine.state.stack:
                return
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                if dec.get("kind") == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action)
                    scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": pass_action["id"]})
                    acted = True
                    break
                self.fail(f"Unexpected decision while clearing stack: seat={seat} dec={dec}")
            if not acted:
                self.fail("No pending decision while clearing stack")
        self.fail("Stack did not empty")

    def _add_lands(self, engine, seat: str, card_name: str, count: int, prefix: str) -> None:
        for idx in range(count):
            self.add(engine, card_name, seat=seat, zone="battlefield", ref=f"{prefix}-{idx}")

    def test_etb_or_attack_triggers_e2e_compile_and_capability_reuse(self) -> None:
        self.use_selected_catalog()
        vanguard = require_catalog_card(self, self.db, _VANGUARD_NAME)
        valkyrie = require_catalog_card(self, self.db, _VALKYRIE_NAME)
        self.assertEqual(vanguard.oracle_id, _VANGUARD_ORACLE_ID)
        self.assertEqual(valkyrie.oracle_id, _VALKYRIE_ORACLE_ID)

        registry = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = registry.closure(DEPENDENCIES, profile=profile)
            self.assertTrue(closure.trusted, f"{profile}: {closure.blockers}")
            self.assertEqual((), closure.blockers)

        vg_compiled = compile_etb_or_attack_distinct_powers_double_strike(vanguard.oracle_text)
        self.assertIsNotNone(vg_compiled)
        assert vg_compiled is not None
        vg_template, vg_effects, vg_targets, vg_mechs = vg_compiled
        self.assertEqual(vg_template, DISTINCT_POWERS_DOUBLE_STRIKE_TEMPLATE)
        self.assertIsNone(vg_targets)
        self.assertEqual(vg_effects[0]["op"], DISTINCT_POWERS_DOUBLE_STRIKE_OP)
        self.assertEqual(
            etb_or_attack_node_capabilities(
                effects=vg_effects,
                target_schema=vg_targets,
                mechanic_ids=vg_mechs,
            ),
            DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
        )
        vg_prog = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            handlers=(),
            effects=vg_effects,
            coverage=vg_mechs,
        )
        self.assertEqual(
            etb_or_attack_runtime_dependencies(vg_prog),
            DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
        )

        ev_compiled = compile_etb_or_attack_draw_exile_foretell(valkyrie.oracle_text)
        self.assertIsNotNone(ev_compiled)
        assert ev_compiled is not None
        ev_template, ev_effects, ev_targets, ev_mechs = ev_compiled
        self.assertEqual(ev_template, DRAW_EXILE_FORETELL_TEMPLATE)
        self.assertIsNone(ev_targets)
        self.assertEqual(ev_effects[0]["op"], DRAW_EXILE_FORETELL_OP)
        self.assertEqual(ev_effects[0][DRAW_EXILE_FORETELL_FIELD]["generic_reduction"], 2)
        self.assertEqual(
            etb_or_attack_node_capabilities(
                effects=ev_effects,
                target_schema=ev_targets,
                mechanic_ids=ev_mechs,
            ),
            DRAW_EXILE_FORETELL_DEPENDENCIES,
        )
        ev_prog = SimpleNamespace(
            event=EVENT,
            active_zone=ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            handlers=(),
            effects=ev_effects,
            coverage=ev_mechs,
        )
        self.assertEqual(
            etb_or_attack_runtime_dependencies(ev_prog),
            DRAW_EXILE_FORETELL_DEPENDENCIES,
        )

        # Negative compiler boundaries.
        self.assertIsNone(
            compile_etb_or_attack_distinct_powers_double_strike(
                vanguard.oracle_text,
                source_is_permanent=False,
            )
        )
        self.assertIsNone(
            compile_etb_or_attack_distinct_powers_double_strike(
                vanguard.oracle_text + " Draw a card."
            )
        )
        self.assertIsNone(
            compile_etb_or_attack_draw_exile_foretell(
                valkyrie.oracle_text,
                source_is_permanent=False,
            )
        )
        self.assertIsNone(
            compile_etb_or_attack_draw_exile_foretell(
                valkyrie.oracle_text + " Scry 1."
            )
        )

        ir_vanguard = compile_oracle_card(vanguard, capability_registry=registry)
        ir_valkyrie = compile_oracle_card(valkyrie, capability_registry=registry)
        self.assertEqual(ir_vanguard.oracle_id, _VANGUARD_ORACLE_ID)
        self.assertEqual(ir_valkyrie.oracle_id, _VALKYRIE_ORACLE_ID)

    def test_etb_or_attack_triggers_e2e_sigardas_vanguard_distinct_powers_replay(self) -> None:
        game = self._ready_main_session(61704101)
        engine = game.engine
        vanguard_rec = require_catalog_card(self, self.db, _VANGUARD_NAME)
        c1_rec = require_catalog_card(self, self.db, _CREATURE_1_NAME)
        c2a_rec = require_catalog_card(self, self.db, _CREATURE_2A_NAME)
        c2b_rec = require_catalog_card(self, self.db, _CREATURE_2B_NAME)

        sentinel = make_unique_sentinel("etb-or-attack-triggers", "vanguard-hand-d")
        vanguard = self.add(engine, vanguard_rec.name, seat="A", zone="hand", ref="vg-src")
        c1 = self.add(engine, c1_rec.name, seat="A", zone="battlefield", ref="vg-c1")
        c2a = self.add(engine, c2a_rec.name, seat="A", zone="battlefield", ref="vg-c2a")
        c2b = self.add(engine, c2b_rec.name, seat="B", zone="battlefield", ref="vg-c2b-opp")
        self.add(engine, "Plains", seat="D", zone="hand", ref=sentinel)
        self._add_lands(engine, "A", "Plains", 5, "vg-plains")
        self._grant_priority(game)
        self.checkpoint(game)

        packet_a = game.packet("pilot:A", full=True)
        self.assertEqual(packet_a["decision"]["kind"], "priority")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:etb-or-attack-illegal"}),
        )

        # Cast Sigarda's Vanguard strictly through legal_actions -> game.act.
        cast_action = self._find_cast_action(packet_a, "vg-src")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})

        # Pass priority around the table until the real ETB trigger prompts seat A.
        seat, _pkt, dec = self._pass_until_choice(game)
        self.assertEqual(seat, "A")
        self.assertEqual(dec["kind"], "semantic.choice")
        choose_action = dec["legal_actions"][0]
        schema = choose_action["choice_schema"]
        self.assertEqual(schema["field"], "chosen_refs")
        self.assertEqual(schema["minimum"], 0)
        self.assertTrue(schema["optional"])
        self.assertTrue(schema["distinct"])
        self.assertCountEqual(schema["legal_refs"], ["vg-c1", "vg-c2a", "vg-c2b-opp", "vg-src"])

        # Negative controls: same power (2 & 2), duplicate ref, wrong actor.
        before_hash = authoritative_state_hash(game.state)
        bad_same_power = game.act(
            "pilot:A",
            {"action_id": choose_action["id"], "chosen_refs": ["vg-c2a", "vg-c2b-opp"]},
        )
        self.assertFalse(bad_same_power.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        bad_dup = game.act(
            "pilot:A",
            {"action_id": choose_action["id"], "chosen_refs": ["vg-c1", "vg-c1"]},
        )
        self.assertFalse(bad_dup.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        bad_actor = game.act(
            "pilot:B",
            {"action_id": choose_action["id"], "chosen_refs": ["vg-c1"]},
        )
        self.assertFalse(bad_actor.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Ruling 6691 & 6692: 1/1, 2/2 (opponent's!), and 3/3 all have different powers.
        powers = {
            row["ref"]: row["power"]
            for row in live_battlefield_creatures_with_powers(engine)
        }
        self.assertEqual(powers["vg-c1"], 1)
        self.assertEqual(powers["vg-c2a"], 2)
        self.assertEqual(powers["vg-c2b-opp"], 2)
        self.assertEqual(powers["vg-src"], 3)

        ok_res = game.act(
            "pilot:A",
            {"action_id": choose_action["id"], "chosen_refs": ["vg-c1", "vg-c2b-opp", "vg-src"]},
        )
        self.assertTrue(ok_res.ok, ok_res.summary)
        self.assertIn("double strike", self._effective_keywords(engine, c1))
        self.assertIn("double strike", self._effective_keywords(engine, c2b))
        self.assertIn("double strike", self._effective_keywords(engine, vanguard))
        self.assertNotIn("double strike", self._effective_keywords(engine, c2a))

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_etb_or_attack_triggers_e2e_sigardas_vanguard_keywords_and_eot_cleanup(self) -> None:
        game = self._ready_main_session(61704102)
        engine = game.engine
        vanguard_rec = require_catalog_card(self, self.db, _VANGUARD_NAME)
        c1_rec = require_catalog_card(self, self.db, _CREATURE_1_NAME)

        vanguard = self.add(engine, vanguard_rec.name, seat="A", zone="hand", ref="vg-eot-src")
        c1 = self.add(engine, c1_rec.name, seat="A", zone="battlefield", ref="vg-eot-c1")
        self._add_lands(engine, "A", "Plains", 5, "vg-eot-plains")
        self._grant_priority(game)

        vg_kws = self._effective_keywords(engine, vanguard)
        self.assertIn("flash", vg_kws)
        self.assertIn("flying", vg_kws)

        # Cast via legal_actions -> choose vg-eot-c1 via real semantic.choice prompt.
        cast_action = self._find_cast_action(game.packet("pilot:A", full=True), "vg-eot-src")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})
        seat, _pkt, dec = self._pass_until_choice(game)
        self.assertEqual(seat, "A")
        choose_action = dec["legal_actions"][0]
        res = game.act("pilot:A", {"action_id": choose_action["id"], "chosen_refs": ["vg-eot-c1"]})
        self.assertTrue(res.ok, res.summary)
        self.assertIn("double strike", self._effective_keywords(engine, c1))

        # Real turn progression through end-of-turn cleanup expires double strike.
        start_turn = engine.state.turn_sequence
        self._pass_until_next_turn(game, start_turn=start_turn)
        self.assertNotIn("double strike", self._effective_keywords(engine, c1))

    def test_etb_or_attack_triggers_e2e_ethereal_valkyrie_draw_exile_foretell_privacy_replay(self) -> None:
        game = self._ready_main_session(61704201)
        engine = game.engine
        valkyrie_rec = require_catalog_card(self, self.db, _VALKYRIE_NAME)
        cancel_rec = require_catalog_card(self, self.db, _CANCEL_NAME)
        self.assertEqual(valkyrie_rec.oracle_id, _VALKYRIE_ORACLE_ID)

        sentinel_hand_d = make_unique_sentinel("etb-or-attack-triggers", "valkyrie-hand-d")
        sentinel_foretold = make_unique_sentinel("etb-or-attack-triggers", "valkyrie-foretold-a")

        valkyrie = self.add(engine, valkyrie_rec.name, seat="A", zone="hand", ref="ev-src")
        self.assertIn("flying", self._effective_keywords(engine, valkyrie))
        target_card = self.add(engine, cancel_rec.name, seat="A", zone="hand", ref=sentinel_foretold)
        self.add(engine, "Plains", seat="A", zone="library", ref="ev-lib-top")
        self.add(engine, "Island", seat="D", zone="hand", ref=sentinel_hand_d)
        self._add_lands(engine, "A", "Plains", 4, "ev-plains")
        self._add_lands(engine, "A", "Island", 2, "ev-island")
        self._grant_priority(game)
        self.checkpoint(game)

        packet_a = game.packet("pilot:A", full=True)
        self.assertEqual(packet_a["decision"]["kind"], "priority")
        assert_sentinel_hidden(self, game, sentinel_hand_d, ("pilot:A", "pilot:B", "pilot:C"))
        assert_sentinel_hidden(self, game, sentinel_foretold, ("pilot:B", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "nonexistent:etb-or-attack-ev-illegal"}),
        )

        # Cast Ethereal Valkyrie strictly through legal_actions -> game.act.
        events_before = len(engine.state.events)
        cast_action = self._find_cast_action(packet_a, "ev-src")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"]})

        # Pass priority around the table until the real ETB trigger draws 1 and prompts seat A.
        seat, _pkt, dec = self._pass_until_choice(game)
        self.assertEqual(seat, "A")
        self.assertEqual(dec["kind"], "semantic.choice")
        choose_action = dec["legal_actions"][0]
        schema = choose_action["choice_schema"]
        self.assertEqual(schema["field"], "exile_ref")
        # Draw happened BEFORE the exile choice, so ev-lib-top is already in hand and eligible.
        self.assertEqual(self._card_by_ref(engine, "ev-lib-top").zone, "hand")
        self.assertIn("ev-lib-top", schema["legal_refs"])
        self.assertIn(sentinel_foretold, schema["legal_refs"])

        # Opponents must not see private hand sentinel during the prompt.
        assert_sentinel_hidden(self, game, sentinel_foretold, ("pilot:B", "pilot:C", "pilot:D"))
        assert_sentinel_hidden(self, game, sentinel_hand_d, ("pilot:A", "pilot:B", "pilot:C"))

        # Negative controls: missing exile_ref, opponent's card, wrong actor all roll back.
        before_hash = authoritative_state_hash(game.state)
        for label, actor, payload in (
            ("missing", "pilot:A", {"action_id": choose_action["id"]}),
            ("opponent_card", "pilot:A", {"action_id": choose_action["id"], "exile_ref": sentinel_hand_d}),
            ("wrong_actor", "pilot:B", {"action_id": choose_action["id"], "exile_ref": sentinel_foretold}),
        ):
            res_bad = game.act(actor, payload)
            self.assertFalse(res_bad.ok, f"Expected rejection for {label}")
            self.assertEqual(authoritative_state_hash(game.state), before_hash, label)

        # Commit exile of sentinel_foretold via real semantic.choice response.
        ok_res = game.act(
            "pilot:A",
            {"action_id": choose_action["id"], "exile_ref": sentinel_foretold},
        )
        self.assertTrue(ok_res.ok, ok_res.summary)

        moved = engine.state.cards[target_card.object_id]
        self.assertEqual(moved.zone, "exile")
        self.assertTrue(moved.face_down)
        self.assertEqual(moved.known_to, ["A"])
        self.assertEqual(moved.revealed_to, [])
        designation = current_foretell(moved)
        self.assertIsNotNone(designation)
        assert designation is not None and designation.lifecycle is not None
        # Ruling 76136: {1}{U}{U} reduced by {2} generic -> {U}{U}.
        self.assertEqual(designation.lifecycle.cost_text, "{U}{U}")

        # Ruling 76137: becoming foretold by effect does NOT emit card.foretell.
        new_events = engine.state.events[events_before:]
        self.assertFalse(any(ev.code == "card.foretell" for ev in new_events))

        # Ruling 76133: owner sees card in exile; opponents do NOT see card identity,
        # name, printed cost, or rules text in defs/events/patches.
        for opp in ("pilot:B", "pilot:C", "pilot:D"):
            opp_repr = repr(game.packet(opp))
            self.assertNotIn(cancel_rec.name, opp_repr)
            self.assertNotIn("{1}{U}{U}", opp_repr)
            self.assertNotIn("Counter target spell.", opp_repr)
            self.assertNotIn(sentinel_hand_d, opp_repr)
        assert_sentinel_hidden(self, game, sentinel_hand_d, ("pilot:A", "pilot:B", "pilot:C"))

        assert_replay_hash_match(self, self, game)

    def test_etb_or_attack_triggers_e2e_ethereal_valkyrie_costs_land_and_existing_foretell(self) -> None:
        # Pure cost-reduction rules (Ruling 76136: generic only; colorless {C} untouched).
        self.assertEqual(reduce_ordinary_mana_cost("{4}{W}", 2)[0], "{2}{W}")
        self.assertEqual(reduce_ordinary_mana_cost("{1}{G}{G}", 2)[0], "{G}{G}")
        self.assertEqual(reduce_ordinary_mana_cost("{W}{U}", 2)[0], "{W}{U}")
        self.assertEqual(reduce_ordinary_mana_cost("{0}", 2)[0], "{0}")
        self.assertEqual(reduce_ordinary_mana_cost("{3}{C}", 2)[0], "{1}{C}")
        self.assertIsNone(reduce_ordinary_mana_cost(None, 2))
        self.assertIsNone(reduce_ordinary_mana_cost("", 2))
        with self.assertRaises(GameRuleError):
            reduce_ordinary_mana_cost("{X}{2}{R}", 2)
        with self.assertRaises(GameRuleError):
            reduce_ordinary_mana_cost("{2}{W/U}", 2)

        spec = build_reduced_foretell_spec("{1}{G}{G}", generic_reduction=2)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(spec.cost_text, "{G}{G}")

        # Live E2E: land exile (no mana cost -> foretold with spec=None),
        # existing printed Foretell (Saw It Coming -> both {U}{U} and {1}{U}),
        # and empty-hand/empty-library path (auto-resolves without prompting).
        game = self._ready_main_session(61704202)
        engine = game.engine
        valkyrie_rec = require_catalog_card(self, self.db, _VALKYRIE_NAME)
        saw_rec = require_catalog_card(self, self.db, _FORETELL_DUAL_NAME)

        land_sentinel = make_unique_sentinel("etb-or-attack-triggers", "land-foretold")
        land_card = self.add(engine, "Plains", seat="A", zone="hand", ref=land_sentinel)
        saw_card = self.add(engine, saw_rec.name, seat="A", zone="hand", ref="ev-saw-it-coming")
        self.add(engine, valkyrie_rec.name, seat="A", zone="hand", ref="ev-cast-1")
        self.add(engine, valkyrie_rec.name, seat="A", zone="hand", ref="ev-cast-2")
        self._add_lands(engine, "A", "Plains", 8, "ev2-plains")
        self._add_lands(engine, "A", "Island", 4, "ev2-island")
        self._grant_priority(game)

        # First cast: exile Plains face down with foretell spec=None.
        cast_1 = self._find_cast_action(game.packet("pilot:A", full=True), "ev-cast-1")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_1["id"]})
        _seat, _pkt, dec_1 = self._pass_until_choice(game)
        res_1 = game.act("pilot:A", {"action_id": dec_1["legal_actions"][0]["id"], "exile_ref": land_sentinel})
        self.assertTrue(res_1.ok, res_1.summary)
        moved_land = engine.state.cards[land_card.object_id]
        self.assertEqual(moved_land.zone, "exile")
        self.assertTrue(moved_land.face_down)
        self.assertIsNotNone(current_foretell(moved_land))
        self.assertIsNone(current_foretell(moved_land).lifecycle)

        # Second cast: exile Saw It Coming -> BOTH granted {U}{U} and printed {1}{U}.
        cast_2 = self._find_cast_action(game.packet("pilot:A", full=True), "ev-cast-2")
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_2["id"]})
        _seat, _pkt, dec_2 = self._pass_until_choice(game)
        res_2 = game.act("pilot:A", {"action_id": dec_2["legal_actions"][0]["id"], "exile_ref": "ev-saw-it-coming"})
        self.assertTrue(res_2.ok, res_2.summary)

        moved_saw = engine.state.cards[saw_card.object_id]
        self.assertEqual(moved_saw.zone, "exile")
        self.assertTrue(moved_saw.face_down)
        # Advance to next turn via real priority passes so Saw It Coming is eligible to cast.
        self._pass_until_next_turn(game, start_turn=engine.state.turn_sequence)
        prices = compiled_staged_prices(engine, "A", moved_saw)
        cost_texts = {s.cost_text for s in prices.values()}
        self.assertIn("{U}{U}", cost_texts)
        self.assertIn("{1}{U}", cost_texts)

        # Empty library and empty hand: Valkyrie enters, trigger draws from empty library,
        # no exile choice prompt is issued, and CR 704.5b marks A as having lost.
        game_empty = self._ready_main_session(61704203)
        eng_e = game_empty.engine
        for zone_name in ("hand", "library"):
            zone_oids = list(eng_e.state.players["A"].zones[zone_name])
            eng_e.state.players["A"].zones[zone_name].clear()
            for oid in zone_oids:
                if oid in eng_e.state.cards:
                    eng_e.state.cards[oid].zone = "graveyard"
                    eng_e.state.players["A"].zones["graveyard"].append(oid)
        self.add(eng_e, valkyrie_rec.name, seat="A", zone="hand", ref="ev-empty")
        self._add_lands(eng_e, "A", "Plains", 4, "ev3-plains")
        self._add_lands(eng_e, "A", "Island", 2, "ev3-island")
        self._grant_priority(game_empty)
        cast_e = self._find_cast_action(game_empty.packet("pilot:A", full=True), "ev-empty")
        scenario.accepted_action(self, game_empty.act, "pilot:A", {"action_id": cast_e["id"]})
        self._pass_until_stack_empty(game_empty)
        self.assertFalse(eng_e.state.players["A"].in_game)


if __name__ == "__main__":
    unittest.main()
