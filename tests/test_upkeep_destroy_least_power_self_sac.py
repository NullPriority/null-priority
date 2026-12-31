"""Focused unit and real-engine tests for neutral upkeep least-power destroy with empty-board self-sacrifice.

Uses InheritedNativeFixture against the pinned card database with zero test-local
hooks and zero fake hosts.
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
from quorune.compiler.upkeep_destroy_least_power_self_sac_templates import (
    no_creatures_self_sac_state_template,
    upkeep_destroy_least_power_body_template,
    upkeep_destroy_least_power_self_sac_template,
    upkeep_destroy_least_power_template,
    upkeep_destroy_least_power_trigger_template,
)
from quorune.record import authoritative_state_hash
from quorune.rules import upkeep_destroy_least_power_self_sac as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError


PRIVATE_SENTINEL_REF = "sentinel-hand-honey-8d3c"
UPKEEP_BODY = (
    "destroy the creature with the least power. "
    "It can't be regenerated. "
    "If two or more creatures are tied for least power, you choose one of them."
)
UPKEEP_LINE = f"At the beginning of your upkeep, {UPKEEP_BODY}"
STATE_LINE = "When there are no creatures on the battlefield, sacrifice this enchantment."
FULL_TEXT = f"{UPKEEP_LINE}\n{STATE_LINE}"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class UpkeepDestroyLeastPowerSelfSacUnitTests(unittest.TestCase):
    def test_template_positive_and_combined_upkeep_destroy_least_power_self_sac(self) -> None:
        combined = upkeep_destroy_least_power_self_sac_template(FULL_TEXT, source_is_enchantment=True)
        self.assertIsNotNone(combined)
        upkeep_compiled, state_compiled = combined

        template_id, effects, target_schema, mechanics = upkeep_compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(effects, (owner.upkeep_destroy_least_power_effect(),))
        self.assertEqual(
            owner.upkeep_destroy_least_power_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        curly = UPKEEP_LINE.replace("can't", "can\u2019t")
        self.assertEqual(
            upkeep_destroy_least_power_template(curly, source_is_permanent=True),
            upkeep_compiled,
        )

        binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.EVENT),
            active_zone=owner.ACTIVE_ZONE,
            variant="controller_upkeep",
            body=UPKEEP_BODY,
        )
        self.assertEqual(
            upkeep_destroy_least_power_trigger_template(binding, UPKEEP_BODY),
            upkeep_destroy_least_power_body_template(UPKEEP_BODY, source_is_permanent=True),
        )

        state_template_id, state_effects, state_event_condition, _state_mechanics = state_compiled
        self.assertEqual(state_template_id, owner.STATE_TEMPLATE)
        self.assertEqual(state_effects, (owner.no_creatures_state_trigger_effect(),))
        self.assertEqual(
            state_event_condition,
            owner.no_creatures_state_trigger_spec().event_condition(),
        )

    def test_pinned_oracle_records_and_rulings_upkeep_destroy_least_power_self_sac(self) -> None:
        db = CardDatabase(_active_card_db_path())
        try:
            expected_cards = (
                ("383e9005-5869-4d1d-917d-30e5f214fbd9", "Drop of Honey", "{G}", 1.0, "Enchantment"),
                ("7cfeb732-8a35-4a1f-a417-11db4c1499fd", "Porphyry Nodes", "{W}", 1.0, "Enchantment"),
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
                    self.assertEqual(record.oracle_text, FULL_TEXT)
                    self.assertIsNotNone(
                        upkeep_destroy_least_power_self_sac_template(
                            record.oracle_text,
                            source_is_enchantment=True,
                        )
                    )
        finally:
            db.close()

    def test_template_negative_wordings_and_bindings_upkeep_destroy_least_power_self_sac(self) -> None:
        self.assertIsNone(upkeep_destroy_least_power_template(UPKEEP_LINE, source_is_permanent=False))
        self.assertIsNone(upkeep_destroy_least_power_body_template(UPKEEP_BODY, source_is_permanent=None))
        self.assertIsNone(no_creatures_self_sac_state_template(STATE_LINE, source_is_enchantment=False))
        self.assertIsNone(upkeep_destroy_least_power_self_sac_template(FULL_TEXT, source_is_enchantment=False))
        self.assertIsNone(upkeep_destroy_least_power_self_sac_template(UPKEEP_LINE, source_is_enchantment=True))

        bad_upkeep = (
            "At the beginning of your upkeep, destroy target creature with the least power. It can't be regenerated. If two or more creatures are tied for least power, you choose one of them.",
            "At the beginning of your upkeep, destroy the creature with the greatest power. It can't be regenerated. If two or more creatures are tied for greatest power, you choose one of them.",
            "At the beginning of your upkeep, destroy the creature with the least power.",
            "At the beginning of your upkeep, destroy the creature with the least power. It can't be regenerated.",
            "At the beginning of your upkeep, you may destroy the creature with the least power. It can't be regenerated. If two or more creatures are tied for least power, you choose one of them.",
            "At the beginning of each player's upkeep, destroy the creature with the least power. It can't be regenerated. If two or more creatures are tied for least power, you choose one of them.",
        )
        for bad in bad_upkeep:
            with self.subTest(bad=bad):
                self.assertIsNone(upkeep_destroy_least_power_template(bad, source_is_permanent=True))

        for bad_state in (
            "When you control no creatures, sacrifice this enchantment.",
            "When there are no artifacts on the battlefield, sacrifice this enchantment.",
            "When there are no creatures on the battlefield, exile this enchantment.",
        ):
            with self.subTest(bad_state=bad_state):
                self.assertIsNone(no_creatures_self_sac_state_template(bad_state, source_is_enchantment=True))

        for bad_binding in (
            None,
            SimpleNamespace(event=SimpleNamespace(value="step.end"), active_zone="battlefield", variant="controller_upkeep", body=UPKEEP_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="graveyard", variant="controller_upkeep", body=UPKEEP_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant="each_upkeep", body=UPKEEP_BODY),
            SimpleNamespace(event=SimpleNamespace(value=owner.EVENT), active_zone="battlefield", variant="controller_upkeep", body="other."),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(upkeep_destroy_least_power_trigger_template(bad_binding, UPKEEP_BODY))

    def test_program_invariants_and_reused_capabilities_upkeep_destroy_least_power_self_sac(self) -> None:
        effect = owner.upkeep_destroy_least_power_effect()
        program = SimpleNamespace(
            event=owner.EVENT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=owner.CONTROLLER_UPKEEP,
            target_schema=None,
            cost_schema=None,
            trigger_limit=None,
            handlers=(),
            effects=(effect,),
            coverage=(owner.MECHANIC,),
        )
        self.assertEqual(
            owner.upkeep_destroy_least_power_program_dependencies(program),
            owner.DEPENDENCIES,
        )
        for bad in (
            {"op": owner.OPERATION, owner.FIELD: 99, owner.SPEC_FIELD: effect[owner.SPEC_FIELD]},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {**effect[owner.SPEC_FIELD], "regeneration_prohibited": False}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {**effect[owner.SPEC_FIELD], "untargeted": False}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {**effect[owner.SPEC_FIELD], "tie_breaker": "random"}},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(owner.upkeep_destroy_least_power_node_capabilities((bad,), None), ())
                with self.assertRaises(ValueError):
                    owner.parse_upkeep_destroy_least_power_effect(bad)

    def test_prepare_complete_choice_privacy_sentinel_upkeep_destroy_least_power_self_sac(self) -> None:
        effect = owner.upkeep_destroy_least_power_effect()
        rows = [
            SimpleNamespace(ref="c-a", zone="battlefield", types=("creature",), power=1, phased_out=False),
            SimpleNamespace(ref="c-b", zone="battlefield", types=("creature",), power=1, phased_out=False),
            SimpleNamespace(ref=PRIVATE_SENTINEL_REF, zone="hand", types=("creature",), power=0, phased_out=False),
        ]
        query = SimpleNamespace(
            objects=lambda *, zones=(): [r for r in rows if not zones or r.zone in zones]
        )
        ctx = SimpleNamespace(query=query, controller="p1")
        prep = owner.prepare_upkeep_destroy_least_power_choice(effect, ctx)
        self.assertEqual(prep.legal_refs, ("c-a", "c-b"))
        self.assertEqual(prep.public_context["least_power"], 1)
        self.assertTrue(prep.public_context["requires_choice"])
        self.assertNotIn(PRIVATE_SENTINEL_REF, repr(prep.public_context))

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        done = owner.complete_upkeep_destroy_least_power_choice(
            continuation,
            {"actor": "p1", "objects": ("c-b",)},
            query,
        )
        self.assertEqual(done.selected_ref, "c-b")

        with self.assertRaises(SemanticChoiceError):
            owner.complete_upkeep_destroy_least_power_choice(
                continuation,
                {"actor": "p2", "objects": ("c-b",)},
                query,
            )
        with self.assertRaises(SemanticChoiceError) as err:
            owner.complete_upkeep_destroy_least_power_choice(
                continuation,
                {"actor": "p1", "objects": (PRIVATE_SENTINEL_REF,)},
                query,
            )
        self.assertNotIn(PRIVATE_SENTINEL_REF, str(err.exception))


class UpkeepDestroyLeastPowerSelfSacEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Upkeep destroy least power self sac",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_all_battlefields(self, game) -> None:
        for seat in tuple(game.state.players):
            for oid in tuple(game.state.players[seat].zones["battlefield"]):
                game.engine.move_card(oid, "graveyard", log=False, semantic_events=False)

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def test_least_power_selection_and_tie_choice_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(80830001)
        self._clear_all_battlefields(game)
        self._add_or_skip(game, "Drop of Honey", seat="A", ref="ench-honey-1")
        self.checkpoint(game)
        self.assertEqual(owner.choose_least_power_creature_refs(game.engine, controller="A"), (None, (), None))

        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="cre-big-1")
        c_shroud = self._add_or_skip(game, "Nimble Mongoose", seat="B", ref="cre-shroud-1")
        c_regen = self._add_or_skip(game, "Drudge Skeletons", seat="C", ref="cre-regen-1")
        c_regen.regeneration_shields = 1
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        with self.assertRaises(ValueError):
            owner.choose_least_power_creature_refs(game.engine, controller="A", chosen_ref=None)
        with self.assertRaises(ValueError):
            owner.choose_least_power_creature_refs(game.engine, controller="A", chosen_ref=c_big.ref)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        self.assertEqual(
            owner.choose_least_power_creature_refs(game.engine, controller="A", chosen_ref=c_shroud.ref),
            (1, tuple(sorted((c_regen.ref, c_shroud.ref))), c_shroud.ref),
        )

    def test_untargeted_ignores_hexproof_shroud_and_no_regen_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(80830002)
        self._clear_all_battlefields(game)
        self._add_or_skip(game, "Drop of Honey", seat="A", ref="ench-honey-2")
        secret_hand = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref=PRIVATE_SENTINEL_REF)
        c_shroud = self._add_or_skip(game, "Nimble Mongoose", seat="B", ref="cre-shroud-2")
        c_regen = self._add_or_skip(game, "Drudge Skeletons", seat="B", ref="cre-regen-2")
        c_regen.regeneration_shields = 1
        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="cre-big-2")
        self.checkpoint(game)

        res1 = owner.resolve_upkeep_destroy_least_power(game.engine, controller="A", chosen_ref=c_shroud.ref)
        self.assertFalse(res1.no_creatures)
        self.assertEqual(res1.chosen_ref, c_shroud.ref)
        self.assertEqual(res1.destroyed_object_ids, (c_shroud.object_id,))
        self.assertEqual(res1.regenerated_object_ids, ())
        self.assertEqual(c_shroud.zone, "graveyard")

        res2 = owner.resolve_upkeep_destroy_least_power(game.engine, controller="A")
        self.assertEqual(res2.chosen_ref, c_regen.ref)
        self.assertEqual(res2.destroyed_object_ids, (c_regen.object_id,))
        self.assertEqual(res2.regenerated_object_ids, ())
        self.assertEqual(c_regen.zone, "graveyard")
        self.assertEqual(c_big.zone, "battlefield")
        self.assertEqual(secret_hand.zone, "hand")

        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(PRIVATE_SENTINEL_REF, pkt_text)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_indestructible_creature_stays_on_battlefield_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(80830003)
        self._clear_all_battlefields(game)
        self._add_or_skip(game, "Porphyry Nodes", seat="A", ref="ench-nodes-3")
        c_ind1 = self._add_or_skip(game, "Darksteel Myr", seat="B", ref="cre-myr-3a")
        c_ind2 = self._add_or_skip(game, "Darksteel Myr", seat="C", ref="cre-myr-3b")
        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="cre-big-3")
        self.checkpoint(game)

        # All tied least-power creatures have indestructible -> returns empty, destroys none (2021-03-19 ruling).
        self.assertEqual(owner.eligible_least_power_creatures(game.engine), (0, ()))
        result = owner.resolve_upkeep_destroy_least_power(game.engine, controller="A")
        self.assertIsNone(result.chosen_ref)
        self.assertEqual(result.candidates, ())
        self.assertEqual(result.destroyed_object_ids, ())
        self.assertEqual(c_ind1.zone, "battlefield")
        self.assertEqual(c_ind2.zone, "battlefield")
        self.assertEqual(c_big.zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_mixed_indestructible_tie_must_destroy_non_indestructible_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(80830005)
        self._clear_all_battlefields(game)
        self._add_or_skip(game, "Drop of Honey", seat="A", ref="ench-honey-5")
        c_ind = self._add_or_skip(game, "Darksteel Myr", seat="B", ref="cre-myr-5")
        c_destr = self._add_or_skip(game, "Wall of Roots", seat="C", ref="cre-wall-5")
        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="cre-big-5")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        # Indestructible 0/1 is filtered out of the 0-power tie; must destroy 0/5 Wall of Roots.
        least_power, eligible = owner.eligible_least_power_creatures(game.engine)
        self.assertEqual(least_power, 0)
        self.assertEqual(tuple(c.ref for c in eligible), (c_destr.ref,))

        with self.assertRaises(ValueError):
            owner.resolve_upkeep_destroy_least_power(game.engine, controller="A", chosen_ref=c_ind.ref)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        result = owner.resolve_upkeep_destroy_least_power(game.engine, controller="A")
        self.assertEqual(result.least_power, 0)
        self.assertEqual(result.candidates, (c_destr.ref,))
        self.assertEqual(result.chosen_ref, c_destr.ref)
        self.assertEqual(result.destroyed_object_ids, (c_destr.object_id,))
        self.assertEqual(c_destr.zone, "graveyard")
        self.assertEqual(c_ind.zone, "battlefield")
        self.assertEqual(c_big.zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_state_trigger_no_creatures_once_no_infinite_loop_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(80830004)
        self._clear_all_battlefields(game)
        source = self._add_or_skip(game, "Drop of Honey", seat="A", ref="ench-state-4")
        spec = owner.no_creatures_state_trigger_spec()
        program = SimpleNamespace(
            key="prog-state-no-creatures",
            event=owner.STATE_EVENT,
            event_condition=spec.event_condition(),
        )

        cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="cre-state-4")
        self.assertFalse(owner.should_trigger_no_creatures_sacrifice(game.engine, source, program))

        game.engine.move_card(cre.object_id, "graveyard", log=False, semantic_events=False)
        self.assertTrue(owner.should_trigger_no_creatures_sacrifice(game.engine, source, program))

        # Suppresses duplicate trigger when already on stack (CR 603.8).
        stack_item = SimpleNamespace(
            to_dict=lambda: {
                "semantic_key": program.key,
                "source_object_id": source.object_id,
                "context": {"state_trigger_source_identity": source.logical_object_id},
            }
        )
        orig_stack = game.state.stack
        game.state.stack = [stack_item]
        try:
            self.assertFalse(owner.should_trigger_no_creatures_sacrifice(game.engine, source, program))
        finally:
            game.state.stack = orig_stack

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

    def _enter_controller_upkeep(self, game, seat: str = "A") -> None:
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.priority_player = None
        game.state.active_player = seat
        game.state.phase = "beginning"
        game.state.step = "upkeep"
        game.state.phase_index = 1
        game.engine._enter_step()
        game.engine.pump()

    def _pass_priority_until_non_priority(self, game, *, max_steps: int = 20):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals or not game.state.stack:
                return None, None
            principal = principals[0]
            dec = (game.packet(principal, full=True) or {}).get("decision")
            if not dec:
                return None, None
            if dec.get("kind") != "priority":
                return principal, dec
            res = game.act(principal, {"a": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.fail("Stack did not settle within max_steps")

    def test_e2e_catalog_action_mixed_indestructible_tie_ruling_upkeep_destroy_least_power_self_sac(self) -> None:
        cases = (
            ("Drop of Honey", "Forest", 8083101, "sentinel-e2e-honey-8d3a"),
            ("Porphyry Nodes", "Plains", 8083102, "sentinel-e2e-nodes-8d3b"),
        )
        for card_name, land_name, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                self._clear_all_battlefields(game)
                self.add(game.engine, land_name, seat="A", ref=f"e2e-uh-land-{seed}")
                c_ind = self._add_or_skip(game, "Darksteel Myr", seat="B", ref=f"e2e-uh-myr-{seed}")
                c_destr = self._add_or_skip(game, "Wall of Roots", seat="C", ref=f"e2e-uh-wall-{seed}")
                c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-uh-big-{seed}")
                secret_hand = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref=sentinel_ref)
                ench = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-uh-ench-{seed}")
                self.prepare(game)

                programs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(ench.oracle_id)
                    if prog.provenance.get("template_id") == owner.TEMPLATE
                ]
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                cast_action = self._find_cast_action(game, "A", ench.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                self._pass_priority_until_non_priority(game)
                self.assertEqual(game.state.cards[ench.object_id].zone, "battlefield")

                # 2021-03-19 ruling: indestructible 0/1 is excluded from the 0-power tie,
                # so the trigger automatically destroys the sole destructible 0/5 Wall of Roots.
                self._enter_controller_upkeep(game, "A")
                self.assertTrue(game.state.stack, "Expected upkeep trigger on stack")
                principal, dec = self._pass_priority_until_non_priority(game)
                self.assertIsNone(principal, f"Unexpected choice pause: {dec!r}")
                self.assertEqual(game.state.cards[c_destr.object_id].zone, "graveyard")
                self.assertEqual(game.state.cards[c_ind.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[c_big.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_b in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_b, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_tie_choice_no_regen_privacy_and_rollback_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(8083103)
        self._clear_all_battlefields(game)
        self.add(game.engine, "Plains", seat="A", ref="e2e-ut-land")
        c_shroud = self._add_or_skip(game, "Nimble Mongoose", seat="B", ref="e2e-ut-mongoose")
        c_regen = self._add_or_skip(game, "Drudge Skeletons", seat="C", ref="e2e-ut-skeletons")
        c_regen.regeneration_shields = 1
        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="e2e-ut-big")
        secret_hand = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref="sentinel-ut-hand-8d3c")
        ench = self._add_or_skip(game, "Porphyry Nodes", seat="A", zone="hand", ref="e2e-ut-nodes")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", ench.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._pass_priority_until_non_priority(game)

        self._enter_controller_upkeep(game, "A")
        principal, dec = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(dec["kind"], "semantic.choice")
        legal_refs = dec["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(set(legal_refs), {c_shroud.ref, c_regen.ref})
        self.assertNotIn(c_big.ref, legal_refs)
        self.assertNotIn(secret_hand.ref, legal_refs)

        for non_b in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_b, full=True)))
            self.assertNotIn(secret_hand.ref, pkt_text)

        before_hash = authoritative_state_hash(game.state)
        for bad_principal, bad_payload in (
            ("pilot:B", {"a": "choose", "objects": [c_regen.ref]}),
            ("pilot:A", {"a": "choose", "objects": [c_big.ref]}),
            ("pilot:A", {"a": "choose", "objects": [secret_hand.ref]}),
        ):
            with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                bad_res = game.act(bad_principal, bad_payload)
                self.assertFalse(bad_res.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Choose the creature with a regeneration shield -> destroyed anyway ("can't be regenerated").
        choose_res = game.act("pilot:A", {"a": "choose", "objects": [c_regen.ref]})
        self.assertTrue(choose_res.ok, choose_res.summary)
        self.assertEqual(game.state.cards[c_regen.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[c_shroud.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[c_big.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_all_indestructible_destroys_none_upkeep_destroy_least_power_self_sac(self) -> None:
        game = self.session(8083104)
        self._clear_all_battlefields(game)
        self.add(game.engine, "Plains", seat="A", ref="e2e-ua-land")
        c_ind1 = self._add_or_skip(game, "Darksteel Myr", seat="B", ref="e2e-ua-myr1")
        c_ind2 = self._add_or_skip(game, "Darksteel Myr", seat="C", ref="e2e-ua-myr2")
        c_big = self.add(game.engine, "Grizzly Bears", seat="B", ref="e2e-ua-big")
        ench = self._add_or_skip(game, "Porphyry Nodes", seat="A", zone="hand", ref="e2e-ua-nodes")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", ench.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)
        self._pass_priority_until_non_priority(game)

        self._enter_controller_upkeep(game, "A")
        principal, dec = self._pass_priority_until_non_priority(game)
        self.assertIsNone(principal, f"Unexpected choice pause: {dec!r}")
        self.assertEqual(game.state.cards[c_ind1.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[c_ind2.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[c_big.object_id].zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_state_trigger_empty_board_self_sacrifice_upkeep_destroy_least_power_self_sac(self) -> None:
        cases = (
            ("Drop of Honey", "Forest", 8083201, "empty_on_etb", "sentinel-st-honey-etb-8d4a"),
            ("Porphyry Nodes", "Plains", 8083202, "empty_on_etb", "sentinel-st-nodes-etb-8d4b"),
            ("Drop of Honey", "Forest", 8083203, "last_dies_upkeep", "sentinel-st-honey-upk-8d4c"),
            ("Porphyry Nodes", "Plains", 8083204, "last_dies_upkeep", "sentinel-st-nodes-upk-8d4d"),
        )
        for card_name, land_name, seed, mode, sentinel_ref in cases:
            with self.subTest(card=card_name, mode=mode):
                game = self.session(seed)
                self._clear_all_battlefields(game)
                self.add(game.engine, land_name, seat="A", ref=f"e2e-st-land-{seed}")
                last_cre = None
                if mode == "last_dies_upkeep":
                    last_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-st-cre-{seed}")
                secret_hand = self.add(game.engine, "Grizzly Bears", seat="B", zone="hand", ref=sentinel_ref)
                ench = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-st-ench-{seed}")
                self.prepare(game)

                state_progs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(ench.oracle_id)
                    if prog.provenance.get("template_id") == owner.STATE_TEMPLATE
                ]
                self.assertEqual(len(state_progs), 1)
                self.assertEqual(state_progs[0].trust_level, "trusted")
                self.assertFalse(state_progs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(state_progs[0]))

                cast_action = self._find_cast_action(game, "A", ench.ref)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                # Negative rollback: wrong seat attempting to pass priority fails closed.
                before_pass_hash = authoritative_state_hash(game.state)
                bad_pass = game.act("pilot:C", {"a": "pass"})
                self.assertFalse(bad_pass.ok)
                self.assertEqual(authoritative_state_hash(game.state), before_pass_hash)

                principal, dec = self._pass_priority_until_non_priority(game)
                self.assertIsNone(principal, f"Unexpected choice pause: {dec!r}")

                if mode == "empty_on_etb":
                    self.assertEqual(game.state.cards[ench.object_id].zone, "graveyard")
                else:
                    assert last_cre is not None
                    self.assertEqual(game.state.cards[ench.object_id].zone, "battlefield")
                    self.assertEqual(game.state.cards[last_cre.object_id].zone, "battlefield")
                    self._enter_controller_upkeep(game, "A")
                    self.assertEqual(len(game.state.stack), 1)
                    # Pass priority through upkeep trigger resolution -> state trigger fires ONCE (CR 603.8).
                    for _ in range(4):
                        res = game.act(list(game.pending_principals())[0], {"a": "pass"})
                        self.assertTrue(res.ok, res.summary)
                    self.assertEqual(game.state.cards[last_cre.object_id].zone, "graveyard")
                    self.assertEqual(game.state.cards[ench.object_id].zone, "battlefield")
                    self.assertEqual(len(game.state.stack), 1)
                    self.assertIn("no creatures", game.state.stack[0].label.casefold())
                    principal, dec = self._pass_priority_until_non_priority(game)
                    self.assertIsNone(principal, f"Unexpected choice pause: {dec!r}")
                    self.assertEqual(game.state.cards[ench.object_id].zone, "graveyard")

                # Privacy sentinel in B's hand never leaks to non-owners.
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_b in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_b, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
