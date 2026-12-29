"""Catalog E2E tests for Gigantiform (kicked self-name Aura library search).

Wave 12 Packet 1:
- Gigantiform (d9e1bae6-2d56-45d1-bdac-2431a18aab3e) [C]
  "Kicker {4} / Enchant creature / Enchanted creature has base power and
  toughness 8/8 and has trample. / When this Aura enters, if it was kicked,
  you may search your library for a card named Gigantiform, put it onto the
  battlefield, then shuffle."

Both ``library.search.fixed_counted`` and ``effect.choice.optional_fixed`` are
already trusted across ``commander_review``, ``commander_duel``, and
``traditional``. While unpatched, ``front:n4`` compiles cleanly to
``fixed-kicked-entry-trigger-v1`` wrapping ``offer_optional_effect`` around
``search`` (``schema_version: 13``), and is blocked solely by the explicit
4-line guard in ``quorune/rules/fixed_effect_clause_shapes.py:811-814``.
Because Gigantiform is an Aura entering from a library search (CR 303.4f),
the consolidator must also wire ``AuraEntryChoiceRequired`` resume in
``quorune/selection/searching.py``, ``search_descriptor_validation.py``, and
``search_result_placement.py`` and update the deferred assertion at
``tests/test_literal_name_library_battlefield_search.py:70-71``.
"""

from __future__ import annotations

import json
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
from quorune.deck import DeckDefinition, DeckEntry
from quorune.kicker import KICKER_CAST_OPTION_ID
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_step_owner import TURN_STEPS


GIGANTIFORM = "Gigantiform"
GIGANTIFORM_ORACLE_ID = "d9e1bae6-2d56-45d1-bdac-2431a18aab3e"
PROFILES = ("commander_review", "commander_duel", "traditional")
EXPECTED_FRONT_N4_EFFECTS = (
    {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [
            {
                "count": {"maximum": 1, "minimum": 0},
                "destination": "battlefield",
                "op": "search",
                "schema_version": 13,
                "selector": {"names": [GIGANTIFORM]},
                "shuffle_after": True,
                "zone": "library",
            }
        ],
    },
)
KNOWN_HUB_BLOCKERS = (
    "mechanic:fixed-counted-library-search",
    "mechanic:fixed-optional-effect-choice",
)


class KickedSelfNameAuraE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real catalog E2E tests for Gigantiform across cast, search, and Aura entry."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Wave 12 Packet 1 Gigantiform catalog E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_hidden_sentinel(self, game, seat: str, slug: str) -> str:
        sentinel_ref = make_unique_sentinel(slug)
        card = self.add(game.engine, "Forest", seat=seat, zone="hand", ref=sentinel_ref)
        card.known_to = [seat]
        card.revealed_to = []
        return sentinel_ref

    def _hide_in_library(self, game, name: str, ref: str, *, seat: str = "A"):
        card = self.add(game.engine, name, seat=seat, zone="library", ref=ref)
        card.known_to.clear()
        card.revealed_to.clear()
        return card

    def _assert_hidden_from_opponents(self, game, owner: str, refs: tuple[str, ...]) -> None:
        viewers = [f"pilot:{seat}" for seat in game.engine.seats if seat != owner] + ["spectator"]
        for ref in refs:
            assert_sentinel_hidden(self, game, ref, viewers)

    def _assert_programs_trusted(self, game, oracle_id: str) -> None:
        programs = game.engine.semantics.programs_for_oracle(oracle_id)
        self.assertTrue(programs, f"No semantic programs registered for {oracle_id}")
        for program in programs:
            self.assertEqual(program.trust_level, "trusted", program.key)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program), program.key)

    def _grant_main_priority(self, game, seat: str, *, mana: dict[str, int]) -> dict:
        engine = game.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.started = True
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        engine.state.priority_passes = []
        player = engine.state.players[seat]
        for color in ("W", "U", "B", "R", "G", "C"):
            player.mana_pool[color] = 0
        player.mana_pool.update(mana)
        engine._grant_priority(seat)
        engine.pump()
        return game.packet(f"pilot:{seat}", full=True)

    def _shuffles(self, game, seat: str = "A") -> int:
        return int(game.state.players[seat].stats.get("shuffle_count", 0))

    def _pass_stack_checking_opponent_window(self, game, caster: str) -> None:
        self.assertTrue(game.state.stack, "Expected spell or trigger on the stack")
        self.assertEqual(game.state.pending_decision.kind, "priority")
        seen_opponent = False
        for _ in range(32):
            if not game.state.stack:
                break
            pending = game.state.pending_decision
            if pending is None or pending.kind != "priority":
                break
            actor = pending.actors[0]
            if actor != caster:
                seen_opponent = True
            res = game.act(f"pilot:{actor}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertTrue(seen_opponent, "Expected opponent priority response window")

    def _require_exact_or_assert_known_hub_blocker(self, record) -> bool:
        """Return True when Gigantiform is exact across all 3 profiles.

        While the shared hub patch has not yet been applied, verify the exact
        1-place residual contract on every profile so the live E2E paths below
        automatically activate once the consolidator lands the hub patch.
        """
        statuses = {}
        for profile in PROFILES:
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            statuses[profile] = ir.status
            nodes = {node.node_id: node for node in ir.faces[0].nodes}
            self.assertEqual(
                set(nodes),
                {"front:n1", "front:n2", "front:n3", "front:n4"},
            )
            for nid, template in (
                ("front:n1", "single-fixed-mana-kicker-v1"),
                ("front:n2", "printed-keyword-list-v1"),
                ("front:n3", "continuous-attached-fixed-characteristics-v1"),
            ):
                self.assertTrue(nodes[nid].exact, (profile, nid))
                self.assertEqual(nodes[nid].template_id, template, (profile, nid))
            n4 = nodes["front:n4"]
            self.assertTrue(n4.lowerable, profile)
            self.assertEqual(n4.template_id, "fixed-kicked-entry-trigger-v1", profile)
            self.assertEqual(n4.event, "permanent.enter.self", profile)
            self.assertEqual(
                n4.event_condition,
                {"field": "cast_option", "op": "eq", "value": "kicked"},
                profile,
            )
            self.assertEqual(n4.effects, EXPECTED_FRONT_N4_EFFECTS, profile)
            if ir.status == "exact":
                self.assertTrue(n4.exact, profile)
                self.assertEqual(n4.residual_ids, (), profile)
                self.assertTrue(
                    {
                        "effect.choice.optional_fixed",
                        "library.search.fixed_counted",
                        "trigger.entry.fixed_kicked_result",
                    }
                    <= set(n4.capability_dependencies),
                    (profile, n4.capability_dependencies),
                )
            else:
                self.assertEqual(ir.status, "partial", profile)
                self.assertEqual(len(ir.material_residuals), 1, (profile, ir.material_residuals))
                self.assertEqual(
                    ir.material_residuals[0].blockers,
                    KNOWN_HUB_BLOCKERS,
                    (profile, ir.material_residuals[0]),
                )
                self.assertEqual(n4.residual_ids, ("r1",), profile)
        self.assertEqual(len(set(statuses.values())), 1, statuses)
        return statuses["commander_review"] == "exact"

    def _assert_creature_is_8_8_trample(self, game, card) -> None:
        self.assertEqual(game.engine._numeric_stat(card.object_id, "power"), 8)
        self.assertEqual(game.engine._numeric_stat(card.object_id, "toughness"), 8)
        effective = game.engine._effective_card_data(card)
        self.assertIn("trample", {k.casefold() for k in effective.get("keywords", ())})

    def test_kicked_self_name_aura_compile_profiles_exact_or_known_hub_blocker(self) -> None:
        record = require_catalog_card(self, self.db, GIGANTIFORM)
        self.assertEqual(record.oracle_id, GIGANTIFORM_ORACLE_ID)
        self._require_exact_or_assert_known_hub_blocker(record)

    def test_kicked_self_name_aura_unkicked_cast_grants_8_8_trample_no_search(self) -> None:
        record = require_catalog_card(self, self.db, GIGANTIFORM)
        if not self._require_exact_or_assert_known_hub_blocker(record):
            return

        require_catalog_card(self, self.db, "Grizzly Bears")
        game = self.session(6176001)
        aura = self.add(game.engine, GIGANTIFORM, seat="A", zone="hand", ref="gigantiform-unkicked")
        self._assert_programs_trusted(game, GIGANTIFORM_ORACLE_ID)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-1")
        hidden_copy = self._hide_in_library(game, GIGANTIFORM, "gigantiform-hidden-unkicked")
        sentinel_b = self._add_hidden_sentinel(game, "B", "gigantiform-unkicked-opp")

        pkt = self._grant_main_priority(game, "A", mana={"C": 3, "G": 2})
        cast_act = find_legal_action(pkt, action_id=f"cast:{aura.ref}")
        self.assertIsNotNone(cast_act, f"Missing Gigantiform cast action in {pkt}")
        before_shuffles = self._shuffles(game)

        # Negative controls: opponent cannot cast A's Aura; non-creature target rejected.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:B",
                {"action_id": cast_act["id"], "cost_option": "normal", "targets": [bear.ref], "pay": "auto"},
            ),
        )
        land = self.add(game.engine, "Forest", seat="A", zone="battlefield", ref="forest-invalid-target")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": cast_act["id"], "cost_option": "normal", "targets": [land.ref], "pay": "auto"},
            ),
        )

        res = game.act(
            "pilot:A",
            {"action_id": cast_act["id"], "cost_option": "normal", "targets": [bear.ref], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self._assert_hidden_from_opponents(game, "B", (sentinel_b,))
        self._assert_hidden_from_opponents(game, "A", (hidden_copy.ref,))
        self._pass_stack_checking_opponent_window(game, "A")

        # Resolve with no kicked ETB trigger and no library search/shuffle.
        self.assertIsNone(game.state.stack or None)
        self.assertEqual(game.state.pending_decision.kind, "priority")
        moved_aura = game.state.cards[aura.object_id]
        self.assertEqual(moved_aura.zone, "battlefield")
        self.assertEqual(moved_aura.attached_to, bear.object_id)
        self._assert_creature_is_8_8_trample(game, bear)
        self.assertEqual(game.state.cards[hidden_copy.object_id].zone, "library")
        self.assertEqual(self._shuffles(game), before_shuffles)
        self._assert_hidden_from_opponents(game, "B", (sentinel_b,))
        self._assert_hidden_from_opponents(game, "A", (hidden_copy.ref,))
        assert_replay_hash_match(self, self, game)

    def test_kicked_self_name_aura_kicked_cast_searches_and_attaches_non_targeting_copy(self) -> None:
        record = require_catalog_card(self, self.db, GIGANTIFORM)
        if not self._require_exact_or_assert_known_hub_blocker(record):
            return

        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Gladecover Scout")
        require_catalog_card(self, self.db, "Runeclaw Bear")

        game = self.session(6176002)
        aura = self.add(game.engine, GIGANTIFORM, seat="A", zone="hand", ref="gigantiform-kicked")
        self._assert_programs_trusted(game, GIGANTIFORM_ORACLE_ID)
        my_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="my-bear")
        opp_hexproof = self.add(
            game.engine, "Gladecover Scout", seat="B", zone="battlefield", ref="opp-hexproof",
        )
        second_copy = self._hide_in_library(game, GIGANTIFORM, "gigantiform-hidden-copy")
        wrong_card = self._hide_in_library(game, "Runeclaw Bear", "gigantiform-hidden-wrong")
        foreign_copy = self._hide_in_library(game, GIGANTIFORM, "gigantiform-hidden-foreign", seat="B")
        hidden_refs = (second_copy.ref, wrong_card.ref, foreign_copy.ref)
        sentinel_b = self._add_hidden_sentinel(game, "B", "gigantiform-kicked-opp")

        pkt = self._grant_main_priority(game, "A", mana={"C": 7, "G": 2})
        cast_act = find_legal_action(pkt, action_id=f"cast:{aura.ref}")
        self.assertIsNotNone(cast_act, f"Missing Gigantiform cast action in {pkt}")
        cost_options = {row["id"] for row in cast_act["cost_options"]}
        self.assertEqual(cost_options, {"normal", KICKER_CAST_OPTION_ID})

        # Casting still targets (CR 303.4a): opponent's hexproof creature is illegal.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": cast_act["id"],
                    "cost_option": KICKER_CAST_OPTION_ID,
                    "targets": [opp_hexproof.ref],
                    "pay": "auto",
                },
            ),
        )

        before_shuffles = self._shuffles(game)
        res = game.act(
            "pilot:A",
            {
                "action_id": cast_act["id"],
                "cost_option": KICKER_CAST_OPTION_ID,
                "targets": [my_bear.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")

        # First Aura is attached and grants 8/8 Trample; kicked ETB trigger is on the stack.
        self._assert_creature_is_8_8_trample(game, my_bear)
        if game.state.stack and game.state.pending_decision.kind == "priority":
            self._pass_stack_checking_opponent_window(game, "A")

        # Optional search offer goes only to A, with hidden library cards still concealed.
        opt_decision = game.state.pending_decision
        self.assertIsNotNone(opt_decision)
        self.assertEqual(opt_decision.actors, ["A"])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            blob = json.dumps(game.packet(viewer, full=True))
            for ref in hidden_refs:
                self.assertNotIn(ref, blob)
        self._assert_hidden_from_opponents(game, "B", (sentinel_b,))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "choose", "choice": "apply"}),
        )
        res = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(res.ok, res.summary)

        # Private semantic.search offers only A's matching Gigantiform copy.
        search_decision = game.state.pending_decision
        self.assertEqual((search_decision.kind, search_decision.actors), ("semantic.search", ["A"]))
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((schema["minimum"], schema["maximum"]), (0, 1))
        self.assertEqual(set(schema["legal_refs"]), {second_copy.ref})
        self._assert_hidden_from_opponents(game, "A", (second_copy.ref, wrong_card.ref))
        self._assert_hidden_from_opponents(game, "B", (sentinel_b, foreign_copy.ref))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "choose", "search_cards": [second_copy.ref]}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "choose", "search_cards": [wrong_card.ref]}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": "choose", "search_cards": [foreign_copy.ref]}),
        )

        game = assert_replay_hash_match(self, self, game)
        res = game.act("pilot:A", {"action_id": "choose", "search_cards": [second_copy.ref]})
        self.assertTrue(res.ok, res.summary)

        # Entering Aura from search does not target (CR 303.4f): opp_hexproof is legal!
        aura_decision = game.state.pending_decision
        self.assertEqual((aura_decision.kind, aura_decision.actors), ("aura.entry", ["A"]))
        self._assert_hidden_from_opponents(game, "A", (wrong_card.ref,))
        self._assert_hidden_from_opponents(game, "B", (sentinel_b, foreign_copy.ref))

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "choose", "aura_target": opp_hexproof.ref}),
        )
        res = game.act("pilot:A", {"action_id": "choose", "aura_target": opp_hexproof.ref})
        self.assertTrue(res.ok, res.summary)

        moved_second = game.state.cards[second_copy.object_id]
        self.assertEqual(
            (moved_second.zone, moved_second.controller, moved_second.attached_to),
            ("battlefield", "A", opp_hexproof.object_id),
        )
        self._assert_creature_is_8_8_trample(game, my_bear)
        self._assert_creature_is_8_8_trample(game, opp_hexproof)
        self.assertEqual(self._shuffles(game), before_shuffles + 1)
        self._assert_hidden_from_opponents(game, "A", (wrong_card.ref,))
        self._assert_hidden_from_opponents(game, "B", (sentinel_b, foreign_copy.ref))
        assert_replay_hash_match(self, self, game)

    def test_kicked_self_name_aura_kicked_cast_decline_optional_search(self) -> None:
        record = require_catalog_card(self, self.db, GIGANTIFORM)
        if not self._require_exact_or_assert_known_hub_blocker(record):
            return

        require_catalog_card(self, self.db, "Grizzly Bears")
        game = self.session(6176003)
        aura = self.add(game.engine, GIGANTIFORM, seat="A", zone="hand", ref="gigantiform-decline")
        self._assert_programs_trusted(game, GIGANTIFORM_ORACLE_ID)
        my_bear = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-decline")
        second_copy = self._hide_in_library(game, GIGANTIFORM, "gigantiform-decline-hidden")
        sentinel_b = self._add_hidden_sentinel(game, "B", "gigantiform-decline-opp")

        pkt = self._grant_main_priority(game, "A", mana={"C": 7, "G": 2})
        cast_act = find_legal_action(pkt, action_id=f"cast:{aura.ref}")
        self.assertIsNotNone(cast_act, f"Missing Gigantiform cast action in {pkt}")

        before_shuffles = self._shuffles(game)
        res = game.act(
            "pilot:A",
            {
                "action_id": cast_act["id"],
                "cost_option": KICKER_CAST_OPTION_ID,
                "targets": [my_bear.ref],
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_stack_checking_opponent_window(game, "A")
        if game.state.stack and game.state.pending_decision.kind == "priority":
            self._pass_stack_checking_opponent_window(game, "A")

        opt_decision = game.state.pending_decision
        self.assertIsNotNone(opt_decision)
        self.assertEqual(opt_decision.actors, ["A"])
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "choose", "choice": "decline"}),
        )
        res = game.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res.ok, res.summary)

        self.assertEqual(game.state.pending_decision.kind, "priority")
        self.assertEqual(self._shuffles(game), before_shuffles)
        self.assertEqual(game.state.cards[second_copy.object_id].zone, "library")
        self._assert_creature_is_8_8_trample(game, my_bear)
        self._assert_hidden_from_opponents(game, "A", (second_copy.ref,))
        self._assert_hidden_from_opponents(game, "B", (sentinel_b,))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
