"""Neutral mechanic tests for searching your library for any number of matching cards and exiling them on real CommanderEngine."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.search_lib_any_number_exile_templates import (
    search_lib_any_number_exile_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.search_lib_any_number_exile import (
    DEPENDENCIES,
    FIELD,
    OPERATION,
    SPEC_FIELD,
    TEMPLATE,
    VERSION,
    SearchLibAnyNumberExileSpec,
    eligible_library_cards,
    parse_search_lib_any_number_exile_effect,
    resolve_search_lib_any_number_exile,
    search_lib_any_number_exile_effect,
    search_lib_any_number_exile_node_capabilities,
    search_lib_any_number_exile_runtime_dependencies,
)


LAND_LINE = "Search your library for any number of land cards, exile them, then shuffle."
NONLAND_LINE = "Search your library for any number of nonland cards, exile them, then shuffle."
SENTINEL_REF = "b-hidden-lib-sentinel-9d1a4c3e"
MANA_SEVERANCE_ORACLE_ID = "34c66f52-dcbf-4d0a-bf7f-cb294bd93e9c"
SELECTIVE_MEMORY_ORACLE_ID = "3cfb4977-5b6d-4220-9c54-70920b3087ed"


class SearchLibAnyNumberExileUnitTests(unittest.TestCase):
    def test_spec_effect_and_dependencies_search_lib_any_number_exile(self) -> None:
        effect = search_lib_any_number_exile_effect(card_filter="land")
        self.assertEqual(OPERATION, effect["op"])
        self.assertEqual(VERSION, effect[FIELD])
        spec = parse_search_lib_any_number_exile_effect(effect, expected_controller="$controller")
        self.assertEqual(SearchLibAnyNumberExileSpec(card_filter="land"), spec)
        self.assertEqual(spec, SearchLibAnyNumberExileSpec.from_dict(spec.to_dict()))
        self.assertEqual(DEPENDENCIES, search_lib_any_number_exile_node_capabilities((effect,)))
        self.assertEqual((), search_lib_any_number_exile_node_capabilities((effect,), {"count": 1}))

        program = SimpleNamespace(
            event="resolve",
            active_zone="stack",
            cost_schema=None,
            target_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=(effect,),
        )
        self.assertEqual(DEPENDENCIES, search_lib_any_number_exile_runtime_dependencies(program))

        for bad in ({"card_filter": "creature"}, {"card_filter": "basic"}, {"card_filter": "land", "controller": ""}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                SearchLibAnyNumberExileSpec(**bad)

        for bad_effect in (
            {**effect, "extra": 1},
            {**effect, FIELD: 2},
            {**effect, "op": "other"},
            {**effect, SPEC_FIELD: {"controller": "$controller", "card_filter": "artifact"}},
        ):
            with self.subTest(bad_effect=bad_effect), self.assertRaises(ValueError):
                parse_search_lib_any_number_exile_effect(bad_effect)

    def test_compiler_templates_and_fail_closed_search_lib_any_number_exile(self) -> None:
        for text, expected_filter in ((LAND_LINE, "land"), (NONLAND_LINE, "nonland"), (LAND_LINE.rstrip("."), "land")):
            with self.subTest(text=text):
                compiled = search_lib_any_number_exile_template(text)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(TEMPLATE, template_id)
                self.assertIsNone(target_schema)
                self.assertEqual(1, len(effects))
                self.assertEqual(expected_filter, effects[0][SPEC_FIELD]["card_filter"])
                self.assertTrue(mechanics)

        self.assertIsNone(search_lib_any_number_exile_template(LAND_LINE, source_is_permanent=True))
        for bad in (
            "Search your library for any number of creature cards, exile them, then shuffle.",
            "Search your library for up to three land cards, exile them, then shuffle.",
            "Search target player's library for any number of land cards, exile them, then shuffle.",
            "Search your library for any number of land cards, put them into your hand, then shuffle.",
            "Search your library for any number of land cards, exile them.",
            "Search your library for any number of nonland cards, exile them, then shuffle. Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(search_lib_any_number_exile_template(bad))


class SearchLibAnyNumberExileEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Search lib any number exile",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _scene(self, seed: int):
        game = self.session(seed)
        engine = game.engine
        # Keep deck minimal and deterministic so added library cards are isolated cleanly.
        for seat in ("A", "B"):
            for oid in list(engine.state.players[seat].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players[seat].zones["library"].clear()
        l1 = self.add(engine, "Island", seat="A", zone="library", ref="L-1")
        l2 = self.add(engine, "Plains", seat="A", zone="library", ref="L-2")
        n1 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="N-1")
        n2 = self.add(engine, "Divination", seat="A", zone="library", ref="N-2")
        hand = self.add(engine, "Mountain", seat="A", zone="hand", ref="H-1")
        opp = self.add(engine, "Forest", seat="B", zone="library", ref=SENTINEL_REF)
        self.checkpoint(game)
        return game, engine, {"l1": l1, "l2": l2, "n1": n1, "n2": n2, "hand": hand, "opp": opp}

    def test_zero_selection_still_shuffles_search_lib_any_number_exile(self) -> None:
        game, engine, _cards = self._scene(85201001)
        effect = search_lib_any_number_exile_effect(card_filter="land")
        result = resolve_search_lib_any_number_exile(
            engine, effect, actor="A", selected_refs=(), source_ref="S-1", reason="unit-zero",
        )
        self.assertFalse(result.prohibited)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertEqual((), result.exiled_refs)
        self.assertEqual(4, len(engine.state.players["A"].zones["library"]))

    def test_exiles_land_cards_and_keeps_unselected_private_search_lib_any_number_exile(self) -> None:
        game, engine, cards = self._scene(85201002)
        eligible = eligible_library_cards(engine, "A", "land")
        self.assertEqual({"L-1", "L-2"}, {c.ref for c in eligible})

        effect = search_lib_any_number_exile_effect(card_filter="land")
        result = resolve_search_lib_any_number_exile(
            engine, effect, actor="A", selected_refs=("L-1", "L-2"), source_ref="S-1", reason="unit-land",
        )
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertEqual(("L-1", "L-2"), result.exiled_refs)
        self.assertEqual(cards["l1"].zone, "exile")
        self.assertEqual(cards["l2"].zone, "exile")
        self.assertEqual(
            {cards["n1"].object_id, cards["n2"].object_id},
            set(engine.state.players["A"].zones["library"]),
        )
        public_logs = [ev for ev in engine.state.events if ev.code == "library.search"]
        self.assertEqual(1, len(public_logs))
        public_objects = public_logs[0].details["objects"]
        self.assertEqual(["L-1", "L-2"], public_objects)
        self.assertNotIn("N-1", public_objects)
        self.assertNotIn("N-2", public_objects)
        self.assertNotIn(SENTINEL_REF, repr(public_logs[0].details))

        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

    def test_exiles_nonland_cards_search_lib_any_number_exile(self) -> None:
        game, engine, cards = self._scene(85201003)
        eligible = eligible_library_cards(engine, "A", "nonland")
        self.assertEqual({"N-1", "N-2"}, {c.ref for c in eligible})

        effect = search_lib_any_number_exile_effect(card_filter="nonland")
        result = resolve_search_lib_any_number_exile(
            engine, effect, actor="A", selected_refs=("N-1", "N-2"), source_ref="S-2", reason="unit-nonland",
        )
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertEqual(("N-1", "N-2"), result.exiled_refs)
        self.assertEqual(cards["n1"].zone, "exile")
        self.assertEqual(cards["n2"].zone, "exile")
        self.assertEqual(
            {cards["l1"].object_id, cards["l2"].object_id},
            set(engine.state.players["A"].zones["library"]),
        )

    def test_rejects_invalid_selections_atomically_search_lib_any_number_exile(self) -> None:
        game, engine, _cards = self._scene(85201004)
        effect = search_lib_any_number_exile_effect(card_filter="land")
        before_hash = authoritative_state_hash(game.state)
        for bad_refs in (
            ("L-1", "N-1"),
            ("L-1", "H-1"),
            ("L-1", SENTINEL_REF),
            ("L-1", "L-1"),
            ("L-1", "MISSING"),
        ):
            with self.subTest(bad_refs=bad_refs), self.assertRaises(GameRuleError):
                resolve_search_lib_any_number_exile(engine, effect, actor="A", selected_refs=bad_refs, source_ref="S-1")
            self.assertEqual(before_hash, authoritative_state_hash(game.state))

    def _require_card(self, name: str, oracle_id: str):
        try:
            return self.db.by_oracle_id(oracle_id)
        except KeyError:
            self.skipTest(f"{name} ({oracle_id}) not present in {self.db_path.name}")

    def _setup_e2e_spell_scene(self, seed: int, spell_name: str, island_count: int):
        game = self.session(seed)
        engine = game.engine
        for seat in ("A", "B"):
            for oid in list(engine.state.players[seat].zones["library"]):
                engine.state.cards.pop(oid, None)
            engine.state.players[seat].zones["library"].clear()
        for idx in range(1, island_count + 1):
            self.add(engine, "Island", seat="A", zone="battlefield", ref=f"a-bf-i{idx}")
        spell = self.add(engine, spell_name, seat="A", zone="hand", ref="a-e2e-spell")
        l1 = self.add(engine, "Island", seat="A", zone="library", ref="L-e2e-1")
        l2 = self.add(engine, "Plains", seat="A", zone="library", ref="L-e2e-2")
        n1 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="N-e2e-1")
        n2 = self.add(engine, "Divination", seat="A", zone="library", ref="N-e2e-2")
        opp = self.add(engine, "Forest", seat="B", zone="library", ref=SENTINEL_REF)
        self.prepare(game, actor="A")
        self.priority(game, "A")
        return game, engine, spell, {"l1": l1, "l2": l2, "n1": n1, "n2": n2, "opp": opp}

    def _cast_and_resolve_to_choice(self, game, spell_ref: str):
        pkt = game.packet("pilot:A", full=True)["decision"]
        cast_act = next(
            act for act in pkt["ctx"]["legal"]["actions"]
            if act.get("id") == f"cast:{spell_ref}"
        )
        res = game.act("pilot:A", {"action_id": cast_act["id"], "card": cast_act["card"], "auto_pay": True})
        self.assertTrue(res.ok, res)
        for _ in range(16):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            pr = game.act(f"pilot:{dec.actors[0]}", {"action": "pass"})
            self.assertTrue(pr.ok, pr)
        return game.state.pending_decision

    def test_pinned_oracle_cards_compile_exact_search_lib_any_number_exile(self) -> None:
        cases = (
            ("Mana Severance", MANA_SEVERANCE_ORACLE_ID, "land"),
            ("Selective Memory", SELECTIVE_MEMORY_ORACLE_ID, "nonland"),
        )
        for name, oracle_id, expected_filter in cases:
            with self.subTest(card=name, oracle_id=oracle_id):
                record = self._require_card(name, oracle_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                self.assertEqual(ir.material_residuals, ())
                node = ir.faces[0].nodes[0]
                self.assertEqual(node.effects[0][SPEC_FIELD]["card_filter"], expected_filter)

    def test_e2e_catalog_action_mana_severance_search_lib_any_number_exile(self) -> None:
        self._require_card("Mana Severance", MANA_SEVERANCE_ORACLE_ID)
        game, engine, spell, cards = self._setup_e2e_spell_scene(85202001, "Mana Severance", 2)

        dec = self._cast_and_resolve_to_choice(game, spell.ref)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(tuple(dec.actors), ("A",))

        pkt_a = game.packet("pilot:A", full=True)
        schema = pkt_a["decision"]["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(schema["field"], "selected_refs")
        self.assertEqual(schema["minimum"], 0)
        self.assertEqual(schema["maximum"], 2)
        self.assertEqual(sorted(schema["legal_refs"]), ["L-e2e-1", "L-e2e-2"])

        # Library contents/order and sentinels are hidden from all other seats and spectator.
        self.assertNotIn(SENTINEL_REF, json.dumps(pkt_a))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            blob = json.dumps(game.packet(principal, full=True))
            for hidden_ref in ("L-e2e-1", "L-e2e-2", "N-e2e-1", "N-e2e-2"):
                self.assertNotIn(hidden_ref, blob)
            if principal != "pilot:B":
                self.assertNotIn(SENTINEL_REF, blob)

        # Negative rollback hash invariance on illegal choices / wrong seat.
        before_hash = authoritative_state_hash(game.state)
        for bad_seat, bad_payload in (
            ("B", {"action": "choose", "selected_refs": ["L-e2e-1"]}),
            ("A", {"action": "choose", "selected_refs": ["N-e2e-1"]}),
            ("A", {"action": "choose", "selected_refs": ["L-e2e-1", "L-e2e-1"]}),
            ("A", {"action": "choose", "selected_refs": ["MISSING"]}),
            ("A", {"action": "choose", "selected_refs": [SENTINEL_REF]}),
        ):
            with self.subTest(bad_seat=bad_seat, bad_payload=bad_payload):
                rejected = game.act(f"pilot:{bad_seat}", bad_payload)
                self.assertFalse(rejected.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Positive pick: exile both matching land cards and shuffle.
        chosen = game.act("pilot:A", {"action": "choose", "selected_refs": ["L-e2e-1", "L-e2e-2"]})
        self.assertTrue(chosen.ok, chosen)
        self.assertEqual(game.state.cards[cards["l1"].object_id].zone, "exile")
        self.assertEqual(game.state.cards[cards["l2"].object_id].zone, "exile")
        self.assertEqual(
            {cards["n1"].object_id, cards["n2"].object_id},
            set(engine.state.players["A"].zones["library"]),
        )
        search_events = [ev for ev in engine.state.events if ev.code == "library.search"]
        self.assertEqual(len(search_events), 1)
        self.assertTrue(search_events[0].details["shuffled"])
        self.assertEqual(search_events[0].details["objects"], ["L-e2e-1", "L-e2e-2"])
        self.assertNotIn("N-e2e-1", repr(search_events[0].details))
        self.assertNotIn("N-e2e-2", repr(search_events[0].details))
        self.assertNotIn(SENTINEL_REF, repr(search_events[0].details))

        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            blob = json.dumps(game.packet(principal, full=True))
            self.assertNotIn("N-e2e-1", blob)
            self.assertNotIn("N-e2e-2", blob)

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_catalog_action_selective_memory_search_lib_any_number_exile(self) -> None:
        self._require_card("Selective Memory", SELECTIVE_MEMORY_ORACLE_ID)
        game, engine, spell, cards = self._setup_e2e_spell_scene(85202002, "Selective Memory", 4)

        dec = self._cast_and_resolve_to_choice(game, spell.ref)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(tuple(dec.actors), ("A",))

        pkt_a = game.packet("pilot:A", full=True)
        schema = pkt_a["decision"]["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(schema["field"], "selected_refs")
        self.assertEqual(schema["minimum"], 0)
        self.assertEqual(schema["maximum"], 2)
        self.assertEqual(sorted(schema["legal_refs"]), ["N-e2e-1", "N-e2e-2"])

        self.assertNotIn(SENTINEL_REF, json.dumps(pkt_a))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            blob = json.dumps(game.packet(principal, full=True))
            for hidden_ref in ("L-e2e-1", "L-e2e-2", "N-e2e-1", "N-e2e-2"):
                self.assertNotIn(hidden_ref, blob)
            if principal != "pilot:B":
                self.assertNotIn(SENTINEL_REF, blob)

        # Negative rollback hash invariance on non-matching / duplicate / missing / sentinel picks.
        before_hash = authoritative_state_hash(game.state)
        for bad_refs in (["L-e2e-1"], ["N-e2e-1", "N-e2e-1"], ["MISSING"], [SENTINEL_REF]):
            with self.subTest(bad_refs=bad_refs):
                rejected = game.act("pilot:A", {"action": "choose", "selected_refs": bad_refs})
                self.assertFalse(rejected.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        chosen = game.act("pilot:A", {"action": "choose", "selected_refs": ["N-e2e-1", "N-e2e-2"]})
        self.assertTrue(chosen.ok, chosen)
        self.assertEqual(game.state.cards[cards["n1"].object_id].zone, "exile")
        self.assertEqual(game.state.cards[cards["n2"].object_id].zone, "exile")
        self.assertEqual(
            {cards["l1"].object_id, cards["l2"].object_id},
            set(engine.state.players["A"].zones["library"]),
        )
        search_events = [ev for ev in engine.state.events if ev.code == "library.search"]
        self.assertEqual(len(search_events), 1)
        self.assertTrue(search_events[0].details["shuffled"])
        self.assertEqual(search_events[0].details["objects"], ["N-e2e-1", "N-e2e-2"])
        self.assertNotIn("L-e2e-1", repr(search_events[0].details))
        self.assertNotIn("L-e2e-2", repr(search_events[0].details))

        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            blob = json.dumps(game.packet(principal, full=True))
            self.assertNotIn("L-e2e-1", blob)
            self.assertNotIn("L-e2e-2", blob)

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_catalog_action_zero_selection_shuffles_search_lib_any_number_exile(self) -> None:
        self._require_card("Mana Severance", MANA_SEVERANCE_ORACLE_ID)
        game, engine, spell, cards = self._setup_e2e_spell_scene(85202003, "Mana Severance", 2)

        dec = self._cast_and_resolve_to_choice(game, spell.ref)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(tuple(dec.actors), ("A",))

        chosen = game.act("pilot:A", {"action": "choose", "selected_refs": []})
        self.assertTrue(chosen.ok, chosen)
        self.assertEqual(
            {cards["l1"].object_id, cards["l2"].object_id, cards["n1"].object_id, cards["n2"].object_id},
            set(engine.state.players["A"].zones["library"]),
        )
        search_events = [ev for ev in engine.state.events if ev.code == "library.search"]
        self.assertEqual(len(search_events), 1)
        self.assertTrue(search_events[0].details["shuffled"])
        self.assertEqual(search_events[0].details["objects"], [])

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_mindlock_orb_prohibits_search_search_lib_any_number_exile(self) -> None:
        self._require_card("Mana Severance", MANA_SEVERANCE_ORACLE_ID)
        try:
            self.db.lookup("Mindlock Orb")
        except KeyError:
            self.skipTest(f"Mindlock Orb not present in {self.db_path.name}")
        game, engine, spell, cards = self._setup_e2e_spell_scene(85202004, "Mana Severance", 2)
        self.add(engine, "Mindlock Orb", seat="B", zone="battlefield", ref="b-mindlock-orb")
        self.checkpoint(game)

        dec = self._cast_and_resolve_to_choice(game, spell.ref)
        # Prohibited search auto-resolves with zero choice prompt, moves zero cards,
        # and still performs the mandatory "then shuffle" (Mindlock Orb 2008-10-01 ruling).
        self.assertTrue(dec is None or dec.kind != "semantic.choice")
        for key in ("l1", "l2", "n1", "n2"):
            self.assertEqual(game.state.cards[cards[key].object_id].zone, "library")
        self.assertTrue(any(ev.code == "library.search.restricted" for ev in engine.state.events))
        self.assertTrue(any(ev.code == "library.shuffle" for ev in engine.state.events))
        self.assertFalse(any(ev.code == "library.search" for ev in engine.state.events))

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)

    def test_e2e_aven_mindcensor_limits_scope_search_lib_any_number_exile(self) -> None:
        self._require_card("Mana Severance", MANA_SEVERANCE_ORACLE_ID)
        try:
            self.db.lookup("Aven Mindcensor")
        except KeyError:
            self.skipTest(f"Aven Mindcensor not present in {self.db_path.name}")
        game = self.session(85202005)
        engine = game.engine
        for oid in list(engine.state.players["A"].zones["library"]):
            engine.state.cards.pop(oid, None)
        engine.state.players["A"].zones["library"].clear()
        for idx in range(1, 3):
            self.add(engine, "Island", seat="A", zone="battlefield", ref=f"a-mc-i{idx}")
        spell = self.add(engine, "Mana Severance", seat="A", zone="hand", ref="a-mc-spell")
        self.add(engine, "Aven Mindcensor", seat="B", zone="battlefield", ref="b-mindcensor")
        # Append order is bottom -> top (library[-1] is top of library).
        l_deep = self.add(engine, "Island", seat="A", zone="library", ref="L-deep")
        n_top_1 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="N-top-1")
        n_top_2 = self.add(engine, "Divination", seat="A", zone="library", ref="N-top-2")
        n_top_3 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="N-top-3")
        l_top = self.add(engine, "Plains", seat="A", zone="library", ref="L-top")
        self.prepare(game, actor="A")
        self.priority(game, "A")

        dec = self._cast_and_resolve_to_choice(game, spell.ref)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(tuple(dec.actors), ("A",))
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(schema["legal_refs"], ["L-top"])
        self.assertNotIn("L-deep", schema["legal_refs"])

        # Attempting to select the land outside the top 4 fails closed and rolls back.
        before_hash = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action": "choose", "selected_refs": ["L-deep"]})
        self.assertFalse(rejected.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        chosen = game.act("pilot:A", {"action": "choose", "selected_refs": ["L-top"]})
        self.assertTrue(chosen.ok, chosen)
        self.assertEqual(game.state.cards[l_top.object_id].zone, "exile")
        self.assertEqual(game.state.cards[l_deep.object_id].zone, "library")
        self.assertEqual(
            {l_deep.object_id, n_top_1.object_id, n_top_2.object_id, n_top_3.object_id},
            set(engine.state.players["A"].zones["library"]),
        )

        self.checkpoint(game)
        committed_hash = authoritative_state_hash(game.state)
        self.assertTrue(self.replay(game, load=True))
        self.assertEqual(authoritative_state_hash(game.state), committed_hash)


if __name__ == "__main__":
    unittest.main()
