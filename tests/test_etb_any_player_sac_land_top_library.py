"""Focused unit and real-engine tests for neutral ETB any-player optional land-sacrifice triggers.

Uses InheritedNativeFixture against the pinned card database with zero test-local
hooks and zero fake hosts (real Rest in Peace replacement for exile redirect).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.etb_any_player_sac_land_top_library_templates import (
    etb_any_player_sac_land_top_library_body_template,
    etb_any_player_sac_land_top_library_template,
    etb_any_player_sac_land_top_library_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import etb_any_player_sac_land_top_library as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError


PRIVATE_SENTINEL_REF = "sentinel-hand-wumpus-8d2b"
EXACT_BODY = (
    "any player may sacrifice a land of their choice. "
    "If a player does, put this creature on top of its owner's library."
)
EXACT_LINE = f"When this creature enters, {EXACT_BODY}"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _query_adapter(active_seats: tuple[str, ...], rows: list[SimpleNamespace]) -> SimpleNamespace:
    def _objects(*, zones=(), controller=None):
        return [
            row
            for row in rows
            if (not zones or row.zone in zones) and (controller is None or row.controller == controller)
        ]

    return SimpleNamespace(active_seats=active_seats, objects=_objects)


class EtbAnyPlayerSacLandTopLibraryUnitTests(unittest.TestCase):
    def test_template_positive_wordings_and_binding_etb_any_player_sac_land_top_library(self) -> None:
        variants = (
            EXACT_LINE,
            "When this creature enters the battlefield, any player may sacrifice a land. If a player does, put it on top of its owner's library.",
            "When this permanent enters, any player may sacrifice a land of their choice. If a player does, put this permanent on top of its owner's library.",
            "When ~ enters, any player may sacrifice a land. If someone does, put ~ on top of its owner's library.",
        )
        for text in variants:
            with self.subTest(text=text):
                compiled = etb_any_player_sac_land_top_library_template(text, source_is_permanent=True)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertIsNone(target_schema)
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertEqual(
                    effects,
                    (owner.etb_any_player_sac_land_top_library_effect(controller="$controller", permanent_type="land"),),
                )
                self.assertEqual(
                    owner.etb_any_player_sac_land_top_library_node_capabilities(effects, target_schema),
                    owner.DEPENDENCIES,
                )

        binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant=owner.VARIANT,
            body=EXACT_BODY,
        )
        self.assertEqual(
            etb_any_player_sac_land_top_library_trigger_template(binding, EXACT_BODY),
            etb_any_player_sac_land_top_library_body_template(EXACT_BODY, source_is_permanent=True),
        )

    def test_pinned_oracle_records_match_template_etb_any_player_sac_land_top_library(self) -> None:
        db = CardDatabase(_active_card_db_path())
        try:
            expected_cards = (
                ("4b78222f-6973-42a3-987e-eb8cc8fd6c76", "Shivan Wumpus", "{3}{R}", 4.0, "Creature \u2014 Beast"),
                ("f8aa1893-60e5-439e-9316-872a9f6b6c94", "Argothian Wurm", "{3}{G}", 4.0, "Creature \u2014 Wurm"),
            )
            for oracle_id, name, mana_cost, mana_value, type_line in expected_cards:
                with self.subTest(card=name):
                    try:
                        record = db.lookup(name, fuzzy=False)
                    except KeyError:
                        self.skipTest(f"{name} is not present in compact fixture database")
                    self.assertIsNotNone(record)
                    self.assertEqual(record.oracle_id, oracle_id)
                    self.assertEqual(record.mana_cost, mana_cost)
                    self.assertEqual(record.mana_value, mana_value)
                    self.assertEqual(record.type_line, type_line)
                    self.assertEqual(record.oracle_text, f"Trample\n{EXACT_LINE}")
                    trigger_line = record.oracle_text.splitlines()[1]
                    compiled = etb_any_player_sac_land_top_library_template(
                        trigger_line,
                        source_is_permanent=True,
                    )
                    self.assertIsNotNone(compiled)
                    self.assertEqual(compiled[0], owner.TEMPLATE)
        finally:
            db.close()

    def test_template_negative_wordings_and_bindings_etb_any_player_sac_land_top_library(self) -> None:
        self.assertIsNone(etb_any_player_sac_land_top_library_template(EXACT_LINE, source_is_permanent=False))
        self.assertIsNone(etb_any_player_sac_land_top_library_template(EXACT_LINE, source_is_permanent=None))
        self.assertIsNone(etb_any_player_sac_land_top_library_body_template(EXACT_BODY, source_is_permanent=False))

        bad_lines = (
            "When this creature enters, each opponent may sacrifice a land. If a player does, put this creature on top of its owner's library.",
            "When this creature enters, any player may sacrifice a creature. If a player does, put this creature on top of its owner's library.",
            "When this creature enters, any player sacrifices a land. If a player does, put this creature on top of its owner's library.",
            "When this creature enters, any player may sacrifice a land. If a player does, put this creature on the bottom of its owner's library.",
            "When this creature enters, any player may sacrifice a land. If a player does, return this creature to its owner's hand.",
            "When this creature enters, any player may sacrifice a land. If a player does, put this creature on top of its owner's library, then draw a card.",
            "Whenever a creature enters, any player may sacrifice a land. If a player does, put this creature on top of its owner's library.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(etb_any_player_sac_land_top_library_template(bad, source_is_permanent=True))

        for bad_binding in (
            None,
            SimpleNamespace(event=SimpleNamespace(value="permanent.leave"), active_zone="battlefield", variant=owner.VARIANT, body=EXACT_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="graveyard", variant=owner.VARIANT, body=EXACT_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant="other", body=EXACT_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant=owner.VARIANT, body="other."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(etb_any_player_sac_land_top_library_trigger_template(bad_binding, EXACT_BODY))

    def test_program_invariants_and_zero_new_capabilities_etb_any_player_sac_land_top_library(self) -> None:
        effect = owner.etb_any_player_sac_land_top_library_effect()
        program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=(effect,),
            coverage=(owner.MECHANIC,),
        )
        self.assertEqual(
            owner.etb_any_player_sac_land_top_library_runtime_dependencies(program),
            owner.DEPENDENCIES,
        )
        for bad in (
            {"op": owner.OPERATION, owner.FIELD: 99, owner.SPEC_FIELD: effect[owner.SPEC_FIELD]},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "permanent_type": "artifact"}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: effect[owner.SPEC_FIELD], "extra": True},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(owner.etb_any_player_sac_land_top_library_node_capabilities((bad,), None), ())
                with self.assertRaises(ValueError):
                    owner.parse_etb_any_player_sac_land_top_library_effect(bad)

    def test_prepare_complete_choice_and_privacy_sentinel_etb_any_player_sac_land_top_library(self) -> None:
        effect = owner.etb_any_player_sac_land_top_library_effect()
        rows = [
            SimpleNamespace(ref="land-b1", logical_object_id="lid-l1", zone="battlefield", controller="p2", types=("land",), phased_out=False, sacrifice_prohibited=False),
            SimpleNamespace(ref="art-b1", logical_object_id="lid-a1", zone="battlefield", controller="p2", types=("artifact",), phased_out=False, sacrifice_prohibited=False),
            SimpleNamespace(ref=PRIVATE_SENTINEL_REF, logical_object_id="lid-sec", zone="hand", controller="p2", types=("land",), phased_out=False, sacrifice_prohibited=False),
        ]
        query = _query_adapter(("p1", "p2", "p3"), rows)
        ctx = SimpleNamespace(
            query=query,
            stack_ref="stack-1",
            stack_label="etb-land-sac",
            affected_player="p2",
            source=SimpleNamespace(object_id="src-oid", logical_object_id="src-lid"),
        )
        prep = owner.prepare_etb_any_player_sac_land_top_library(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["affected_player"], "p2")
        self.assertEqual(prep.request.public_context["permanent_type"], "land")
        self.assertNotIn(PRIVATE_SENTINEL_REF, repr(prep.request.public_context))
        self.assertEqual(prep.request.choice.legal_refs, ("land-b1",))
        self.assertTrue(prep.request.choice.optional)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        sac_done = owner.complete_etb_any_player_sac_land_top_library(continuation, {"actor": "p2", "objects": ("land-b1",)}, query)
        self.assertEqual(len(sac_done.intents), 1)
        sac_intent = sac_done.intents[0]
        self.assertTrue(sac_intent.effect["decisions"]["p2"]["sacrifice"])
        self.assertEqual(sac_intent.effect["decisions"]["p2"]["selected_ref"], "land-b1")
        self.assertEqual(sac_intent.effect["source_object_id"], "src-oid")
        self.assertEqual(sac_intent.effect["source_logical_object_id"], "src-lid")

        decline_done = owner.complete_etb_any_player_sac_land_top_library(continuation, {"actor": "p2", "objects": ()}, query)
        self.assertEqual(decline_done.intents, ())

        with self.assertRaises(SemanticChoiceError) as err:
            owner.complete_etb_any_player_sac_land_top_library(continuation, {"actor": "p1", "objects": ("land-b1",)}, query)
        self.assertNotIn(PRIVATE_SENTINEL_REF, str(err.exception))
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_any_player_sac_land_top_library(continuation, {"actor": "p2", "objects": (PRIVATE_SENTINEL_REF,)}, query)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_any_player_sac_land_top_library(continuation, {"actor": "p2", "objects": ("art-b1",)}, query)


class EtbAnyPlayerSacLandTopLibraryEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB any player sac land top library",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def test_apnap_order_no_sacrifice_keeps_source_on_battlefield_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(80820001)
        src = self._add_or_skip(game, "Shivan Wumpus", seat="A", zone="battlefield", ref="src-wumpus-1")
        self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="b-forest-1")
        self.add(game.engine, "Plains", seat="C", zone="battlefield", ref="c-plains-1")
        self.checkpoint(game)
        game.state.active_player = "B"

        result = owner.resolve_etb_any_player_sac_land_top_library(
            game.engine,
            owner.etb_any_player_sac_land_top_library_effect(),
            actor="A",
            source_card=src,
            decisions={},
        )
        self.assertEqual(result.apnap_order, ("B", "C", "D", "A"))
        self.assertFalse(result.any_sacrificed)
        self.assertFalse(result.source_moved_to_top)
        self.assertFalse(result.source_already_left)
        self.assertEqual(game.state.cards[src.object_id].zone, "battlefield")

    def test_single_and_multiple_sacrifices_put_source_on_top_once_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(80820002)
        src = self._add_or_skip(game, "Argothian Wurm", seat="A", zone="battlefield", ref="src-wurm-1")
        existing_top = self.add(game.engine, "Plains", seat="A", zone="library", ref="a-lib-bottom-8d2")
        l2 = self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="b-forest-8d2")
        l3 = self.add(game.engine, "Plains", seat="C", zone="battlefield", ref="c-plains-8d2")
        secret_hand = self._add_or_skip(game, "Shivan Wumpus", seat="B", zone="hand", ref=PRIVATE_SENTINEL_REF)
        self.checkpoint(game)
        game.state.active_player = "B"

        result = owner.resolve_etb_any_player_sac_land_top_library(
            game.engine,
            owner.etb_any_player_sac_land_top_library_effect(),
            actor="A",
            source_card=src,
            decisions={
                "B": {"sacrifice": True, "selected_ref": "b-forest-8d2"},
                "C": {"sacrifice": True, "selected_ref": "c-plains-8d2"},
            },
        )
        self.assertEqual(result.apnap_order, ("B", "C", "D", "A"))
        self.assertTrue(result.any_sacrificed)
        self.assertEqual(result.sacrificing_players, ("B", "C"))
        self.assertTrue(result.source_moved_to_top)
        self.assertFalse(result.source_already_left)
        self.assertEqual(game.state.cards[l2.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[l3.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[src.object_id].zone, "library")
        a_library = game.state.players["A"].zones["library"]
        self.assertEqual(a_library[-1], src.object_id)
        self.assertIn(existing_top.object_id, a_library)
        self.assertEqual(secret_hand.zone, "hand")
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(PRIVATE_SENTINEL_REF, pkt_text)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_source_left_or_different_incarnation_after_sacrifice_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(80820003)
        src = self._add_or_skip(game, "Shivan Wumpus", seat="A", zone="battlefield", ref="src-inc-1")
        l2 = self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="b-forest-inc")
        self.checkpoint(game)

        result = owner.resolve_etb_any_player_sac_land_top_library(
            game.engine,
            owner.etb_any_player_sac_land_top_library_effect(),
            actor="A",
            source_object_id=src.object_id,
            source_logical_object_id="different-incarnation-lid",
            decisions={"B": {"sacrifice": True, "selected_ref": "b-forest-inc"}},
        )
        self.assertTrue(result.any_sacrificed)
        self.assertFalse(result.source_moved_to_top)
        self.assertTrue(result.source_already_left)
        self.assertEqual(game.state.cards[l2.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[src.object_id].zone, "battlefield")

    def test_destination_replacement_on_sacrifice_still_moves_source_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(80820004)
        self._add_or_skip(game, "Rest in Peace", seat="D", zone="battlefield", ref="rip-8d2")
        src = self._add_or_skip(game, "Shivan Wumpus", seat="A", zone="battlefield", ref="src-rip-1")
        l2 = self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="b-replaced-land")
        self.checkpoint(game)

        result = owner.resolve_etb_any_player_sac_land_top_library(
            game.engine,
            owner.etb_any_player_sac_land_top_library_effect(),
            actor="A",
            source_card=src,
            decisions={"B": {"sacrifice": True, "selected_ref": "b-replaced-land"}},
        )
        by_seat = {row.player: row for row in result.outcomes}
        self.assertTrue(by_seat["B"].sacrificed)
        self.assertTrue(by_seat["B"].redirected_by_replacement)
        self.assertEqual(game.state.cards[l2.object_id].zone, "exile")
        self.assertTrue(result.source_moved_to_top)
        self.assertEqual(game.state.cards[src.object_id].zone, "library")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_rollback_hash_and_replay_load_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(80820005)
        src = self._add_or_skip(game, "Shivan Wumpus", seat="A", zone="battlefield", ref="src-rb-1")
        self.add(game.engine, "Forest", seat="B", zone="battlefield", ref="b-forest-rb")
        self.add(game.engine, "Sol Ring", seat="B", zone="battlefield", ref="b-art-rb")
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        effect = owner.etb_any_player_sac_land_top_library_effect()

        bad_calls = (
            {"actor": "B", "decisions": {}, "stack_item": SimpleNamespace(controller="A")},
            {"actor": "A", "decisions": {"Z": {"sacrifice": False}}},
            {"actor": "A", "decisions": {"B": {"sacrifice": True}}},
            {"actor": "A", "decisions": {"B": {"sacrifice": True, "selected_ref": "b-art-rb"}}},
            {"actor": "A", "decisions": {"B": {"sacrifice": False, "selected_ref": "b-forest-rb"}}},
        )
        for kwargs in bad_calls:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_etb_any_player_sac_land_top_library(
                        game.engine,
                        effect,
                        source_card=src,
                        **kwargs,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        owner.resolve_etb_any_player_sac_land_top_library(
            game.engine,
            effect,
            actor="A",
            source_card=src,
            decisions={"B": {"sacrifice": True, "selected_ref": "b-forest-rb"}},
        )
        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def test_e2e_catalog_action_apnap_sac_puts_source_on_top_privacy_and_rollback_etb_any_player_sac_land_top_library(self) -> None:
        cases = (
            ("Shivan Wumpus", ("Mountain", "Plains", "Plains", "Plains"), 8082101, "sentinel-wumpus-hand-8d2a"),
            ("Argothian Wurm", ("Forest", "Plains", "Plains", "Plains"), 8082102, "sentinel-wurm-hand-8d2b"),
        )
        for card_name, lands, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-sl-a-land-{seed}-{idx}")
                b_land = self.add(game.engine, "Plains", seat="B", ref=f"e2e-sl-b-land-{seed}")
                c_land = self.add(game.engine, "Plains", seat="C", ref=f"e2e-sl-c-land-{seed}")
                a_below = self.add(game.engine, "Plains", seat="A", zone="library", ref=f"e2e-sl-a-below-{seed}")
                secret_hand = self.add(game.engine, "Plains", seat="B", zone="hand", ref=sentinel_ref)
                creature = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-sl-src-{seed}")
                self.prepare(game)

                programs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(creature.oracle_id)
                    if prog.provenance.get("template_id") == owner.TEMPLATE
                ]
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                cast_action = self._find_cast_action(game, "A", creature.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                # Pass priority until the ETB semantic.choice opens (A -> B -> C; D has 0 lands).
                for _ in range(15):
                    principals = list(game.pending_principals())
                    dec = game.packet(principals[0], full=True)["decision"]
                    if dec["kind"] != "priority":
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                # A declines; B fails negative rollback then sacrifices b_land; C declines.
                for expected_seat in ("A", "B", "C"):
                    principals = list(game.pending_principals())
                    self.assertEqual(principals, [f"pilot:{expected_seat}"])
                    dec = game.packet(principals[0], full=True)["decision"]
                    self.assertEqual(dec["kind"], "semantic.choice")
                    self.assertEqual(dec["ctx"]["operation"], owner.OPERATION)
                    legal_refs = dec["legal_actions"][0]["choice_schema"]["legal_refs"]
                    self.assertNotIn(sentinel_ref, legal_refs)

                    if expected_seat == "B":
                        for non_b in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                            pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_b, full=True)))
                            self.assertNotIn(sentinel_ref, pkt_text)
                        before_hash = authoritative_state_hash(game.state)
                        for bad_principal, bad_payload in (
                            ("pilot:A", {"a": "choose", "objects": [b_land.ref]}),
                            ("pilot:B", {"a": "choose", "objects": [sentinel_ref]}),
                            ("pilot:B", {"a": "choose", "objects": [c_land.ref]}),
                        ):
                            with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                                bad_res = game.act(bad_principal, bad_payload)
                                self.assertFalse(bad_res.ok)
                                self.assertEqual(authoritative_state_hash(game.state), before_hash)
                        act_res = game.act("pilot:B", {"a": "choose", "objects": [b_land.ref]})
                    else:
                        act_res = game.act(principals[0], {"a": "choose", "objects": []})
                    self.assertTrue(act_res.ok, act_res.summary)

                # Re-read from game.state.cards after negative rollback restored a snapshot.
                self.assertEqual(game.state.cards[b_land.object_id].zone, "graveyard")
                self.assertEqual(game.state.cards[c_land.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                self.assertEqual(game.state.cards[creature.object_id].zone, "library")
                a_lib = game.state.players["A"].zones["library"]
                self.assertEqual(a_lib[-1], creature.object_id)
                self.assertEqual(a_lib[-2], a_below.object_id)
                for non_b in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_b, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_all_decline_keeps_source_on_battlefield_etb_any_player_sac_land_top_library(self) -> None:
        game = self.session(8082103)
        for idx, land in enumerate(("Mountain", "Plains", "Plains", "Plains")):
            self.add(game.engine, land, seat="A", ref=f"e2e-sl-dec-a-{idx}")
        b_land = self.add(game.engine, "Plains", seat="B", ref="e2e-sl-dec-b")
        creature = self._add_or_skip(game, "Shivan Wumpus", seat="A", zone="hand", ref="e2e-sl-dec-src")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", creature.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        for _ in range(15):
            principals = list(game.pending_principals())
            dec = game.packet(principals[0], full=True)["decision"]
            if dec["kind"] != "priority":
                break
            pass_res = game.act(principals[0], {"a": "pass"})
            self.assertTrue(pass_res.ok, pass_res.summary)

        for expected_seat in ("A", "B"):
            principals = list(game.pending_principals())
            self.assertEqual(principals, [f"pilot:{expected_seat}"])
            dec_res = game.act(principals[0], {"a": "choose", "objects": []})
            self.assertTrue(dec_res.ok, dec_res.summary)

        self.assertEqual(game.state.cards[creature.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[b_land.object_id].zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
