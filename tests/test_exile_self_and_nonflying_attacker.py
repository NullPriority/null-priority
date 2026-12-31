"""Focused tests for neutral activated self-exile and nonflying-attacker exile on real CommanderEngine."""

from __future__ import annotations

from dataclasses import asdict
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    commit_attack_declaration,
)
from quorune.compiler.exile_self_and_nonflying_attacker_templates import (
    exile_self_and_nonflying_attacker_body,
    exile_self_and_nonflying_attacker_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import exile_self_and_nonflying_attacker as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_transitions import ZoneTransitionOwner


EXACT_BODY = "Exile this creature and target creature without flying that's attacking you."
EXACT_ABILITY = f"{{1}}{{R}}{{G}}, {{T}}: {EXACT_BODY}"
EXACT_CURLY_APOSTROPHE = (
    "{1}{R}{G}, {T}: Exile this creature and target creature without flying that\u2019s attacking you."
)
SENTINEL_HAND_REF = "d-hidden-sentinel-4c9e2a1f"


def _make_program(**overrides) -> SimpleNamespace:
    defaults = {
        "key": "fixture:sentinel:activated:front:ab1",
        "oracle_id": "fixture:sentinel",
        "ability_id": "ab1",
        "active_zone": owner.ACTIVE_ZONE,
        "effects": (owner.exile_self_and_nonflying_attacker_effect(),),
        "handlers": (),
        "target_schema": owner.nonflying_attacker_target_schema(),
        "destination": None,
        "capability_dependencies": owner.DEPENDENCIES,
        "provenance": {"template_id": owner.TEMPLATE},
    }
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


class ExileSelfAndNonflyingAttackerUnitTests(unittest.TestCase):
    def test_compiler_exact_and_variants_exile_self_and_nonflying_attacker(self) -> None:
        for text in (EXACT_ABILITY, EXACT_CURLY_APOSTROPHE, f"  {EXACT_ABILITY}  "):
            compiled = exile_self_and_nonflying_attacker_template(text)
            self.assertIsNotNone(compiled, text)
            template_id, effects, target_schema, mechanics = compiled
            self.assertEqual(template_id, owner.TEMPLATE)
            self.assertEqual(effects, (owner.exile_self_and_nonflying_attacker_effect(),))
            self.assertEqual(target_schema, owner.nonflying_attacker_target_schema())
            self.assertEqual(mechanics, owner.CORE_MECHANICS)

        self.assertIsNotNone(exile_self_and_nonflying_attacker_body(EXACT_BODY))
        self.assertIsNone(
            exile_self_and_nonflying_attacker_template(EXACT_ABILITY, source_is_permanent=False)
        )
        for bad in (
            "{1}{R}{G}: Exile this creature and target creature without flying that's attacking you.",
            "{1}{R}{G}, {T}: Exile this creature and target creature with flying that's attacking you.",
            "{1}{R}{G}, {T}: Exile this creature and target creature that's attacking you.",
            "{1}{R}{G}, {T}: Exile this creature and target creature without flying.",
            "{1}{R}{G}, {T}: You may exile this creature and target creature without flying that's attacking you.",
            f"{EXACT_ABILITY} Draw a card.",
        ):
            self.assertIsNone(exile_self_and_nonflying_attacker_template(bad), bad)

    def test_program_validation_exile_self_and_nonflying_attacker(self) -> None:
        program = _make_program()
        self.assertTrue(owner.is_exile_self_and_nonflying_attacker_program(program))
        self.assertTrue(owner.is_closed_exile_self_and_nonflying_attacker_program(program))
        self.assertEqual(
            owner.exile_self_and_nonflying_attacker_node_capabilities(
                effects=program.effects,
                target_schema=program.target_schema,
            ),
            owner.DEPENDENCIES,
        )
        bad_program = _make_program(target_schema=None)
        with self.assertRaises(ValueError):
            owner.exile_self_and_nonflying_attacker_program_dependencies(bad_program)


class ExileSelfAndNonflyingAttackerEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        env = os.environ.get("MTG_CARD_DB")
        cls.db_path = Path(env) if env else resolve_pinned_card_db()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Exile self and nonflying attacker",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _setup_combat_scene(self, seed: int, *, attacker_name: str = "Grizzly Bears", target_seat: str = "A"):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-source-1")
        attacker = self.add(engine, attacker_name, seat="B", zone="battlefield", ref="b-atk-1")
        self.add(engine, "Sol Ring", seat="D", zone="hand", ref=SENTINEL_HAND_REF)
        commit_attack_declaration(
            engine.state.combat,
            engine.state.cards,
            controller=attacker.controller,
            assignments=(
                AttackDeclarationAssignment(
                    attacker_object_id=attacker.object_id,
                    target=target_seat,
                    target_kind="player",
                    defending_player=target_seat,
                ),
            ),
        )
        self.checkpoint(game)
        return game, engine, source, attacker

    def test_pinned_oracle_lines_compile_exile_self_and_nonflying_attacker(self) -> None:
        for name in ("Giant Trap Door Spider", "Hunting Kavu"):
            with self.subTest(card=name):
                try:
                    rec = self.db.lookup(name)
                except KeyError:
                    self.skipTest(f"{name} is not present in compact fixture database")
                compiled = exile_self_and_nonflying_attacker_template(rec.oracle_text)
                self.assertIsNotNone(compiled, f"Failed to compile {name}: {rec.oracle_text!r}")

    def test_positive_dual_exile_exile_self_and_nonflying_attacker(self) -> None:
        game, engine, source, attacker = self._setup_combat_scene(81201001)
        result = owner.resolve_exile_self_and_nonflying_attacker(
            engine,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=attacker.ref,
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_zcc=source.zone_change_counter,
        )
        self.assertFalse(result.fizzled)
        self.assertFalse(result.source_skipped)
        self.assertEqual(result.controller, "A")
        self.assertEqual(result.source_exiled_ref, source.ref)
        self.assertEqual(result.target_exiled_ref, attacker.ref)
        self.assertEqual(source.zone, "exile")
        self.assertEqual(attacker.zone, "exile")
        self.assertEqual(result.destinations, ((source.ref, "exile"), (attacker.ref, "exile")))

    def test_negative_illegal_targets_rejected_exile_self_and_nonflying_attacker(self) -> None:
        # Flying attacker rejected (real printed flyer: Storm Crow)
        game1, engine1, src1, flyer = self._setup_combat_scene(81201002, attacker_name="Storm Crow")
        self.assertFalse(owner.matches_nonflying_attacker_target(engine1, flyer, actor="A"))
        res1 = owner.resolve_exile_self_and_nonflying_attacker(
            engine1,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=flyer.ref,
            source_object_id=src1.object_id,
            source_zcc=src1.zone_change_counter,
        )
        self.assertTrue(res1.fizzled)
        self.assertEqual(src1.zone, "battlefield")
        self.assertEqual(flyer.zone, "battlefield")

        # Attacking another player rejected
        game2, engine2, src2, atk_c = self._setup_combat_scene(81201003, target_seat="C")
        self.assertFalse(owner.matches_nonflying_attacker_target(engine2, atk_c, actor="A"))
        res2 = owner.resolve_exile_self_and_nonflying_attacker(
            engine2,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=atk_c.ref,
            source_object_id=src2.object_id,
            source_zcc=src2.zone_change_counter,
        )
        self.assertTrue(res2.fizzled)
        self.assertEqual(src2.zone, "battlefield")
        self.assertEqual(atk_c.zone, "battlefield")

        # Non-attacking creature rejected
        game3 = self.session(81201004)
        engine3 = game3.engine
        src3 = self.add(engine3, "Grizzly Bears", seat="A", zone="battlefield", ref="a-src-3")
        idle = self.add(engine3, "Grizzly Bears", seat="B", zone="battlefield", ref="b-idle-3")
        self.checkpoint(game3)
        self.assertFalse(owner.matches_nonflying_attacker_target(engine3, idle, actor="A"))
        res3 = owner.resolve_exile_self_and_nonflying_attacker(
            engine3,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=idle.ref,
            source_object_id=src3.object_id,
            source_zcc=src3.zone_change_counter,
        )
        self.assertTrue(res3.fizzled)
        self.assertEqual(src3.zone, "battlefield")
        self.assertEqual(idle.zone, "battlefield")

    def test_interaction_source_left_battlefield_still_exiles_target_exile_self_and_nonflying_attacker(self) -> None:
        game, engine, source, attacker = self._setup_combat_scene(81201005)
        original_zcc = source.zone_change_counter
        ZoneTransitionOwner(engine).move_card(source.object_id, "graveyard", reason="removed_in_response")
        result = owner.resolve_exile_self_and_nonflying_attacker(
            engine,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=attacker.ref,
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_zcc=original_zcc,
        )
        self.assertFalse(result.fizzled)
        self.assertTrue(result.source_skipped)
        self.assertIsNone(result.source_exiled_ref)
        self.assertEqual(result.target_exiled_ref, attacker.ref)
        self.assertEqual(source.zone, "graveyard")
        self.assertEqual(attacker.zone, "exile")

    def test_interaction_blinked_source_new_incarnation_skipped_exile_self_and_nonflying_attacker(self) -> None:
        game, engine, source, attacker = self._setup_combat_scene(81201006)
        original_zcc = source.zone_change_counter
        ZoneTransitionOwner(engine).move_card(source.object_id, "exile", reason="blink_out")
        ZoneTransitionOwner(engine).move_card(source.object_id, "battlefield", reason="blink_in")
        result = owner.resolve_exile_self_and_nonflying_attacker(
            engine,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=attacker.ref,
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_zcc=original_zcc,
        )
        self.assertFalse(result.fizzled)
        self.assertTrue(result.source_skipped)
        self.assertIsNone(result.source_exiled_ref)
        self.assertEqual(source.zone, "battlefield")
        self.assertEqual(attacker.zone, "exile")

    def test_multiplayer_attack_context_exile_self_and_nonflying_attacker(self) -> None:
        game = self.session(81201007)
        engine = game.engine
        self.add(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="a-src-m")
        atk_b = self.add(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="b-atk-m")
        atk_c = self.add(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="c-atk-m")
        pw_a = self.add(engine, "Jace Beleren", seat="A", zone="battlefield", ref="a-pw-m")
        commit_attack_declaration(
            engine.state.combat,
            engine.state.cards,
            controller=atk_b.controller,
            assignments=(
                AttackDeclarationAssignment(
                    attacker_object_id=atk_b.object_id,
                    target="A",
                    target_kind="player",
                    defending_player="A",
                ),
            ),
        )
        commit_attack_declaration(
            engine.state.combat,
            engine.state.cards,
            controller=atk_c.controller,
            assignments=(
                AttackDeclarationAssignment(
                    attacker_object_id=atk_c.object_id,
                    target=pw_a.object_id,
                    target_kind="planeswalker",
                    defending_player="A",
                    target_logical_object_id=pw_a.logical_object_id,
                ),
            ),
        )
        self.checkpoint(game)
        self.assertTrue(owner.matches_nonflying_attacker_target(engine, atk_b, actor="A"))
        self.assertFalse(owner.matches_nonflying_attacker_target(engine, atk_c, actor="A"))
        self.assertFalse(owner.matches_nonflying_attacker_target(engine, atk_b, actor="D"))

    def test_privacy_rollback_and_replay_load_true_exile_self_and_nonflying_attacker(self) -> None:
        game, engine, source, attacker = self._setup_combat_scene(81201008)
        before_hash = authoritative_state_hash(game.state)
        for kwargs in (
            {"effect": {"op": "wrong_op"}, "actor": "A", "target_ref": attacker.ref, "source_object_id": source.object_id},
            {"effect": owner.exile_self_and_nonflying_attacker_effect(), "actor": "Z", "target_ref": attacker.ref, "source_object_id": source.object_id},
            {"effect": owner.exile_self_and_nonflying_attacker_effect(), "actor": "A", "target_ref": "", "source_object_id": source.object_id},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_exile_self_and_nonflying_attacker(engine, **kwargs)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        result = owner.resolve_exile_self_and_nonflying_attacker(
            engine,
            owner.exile_self_and_nonflying_attacker_effect(),
            actor="A",
            target_ref=attacker.ref,
            source_object_id=source.object_id,
            source_ref=source.ref,
            source_zcc=source.zone_change_counter,
        )
        public = asdict(result)
        self.assertNotIn(SENTINEL_HAND_REF, repr(public))
        self.assertEqual(
            set(public),
            {"controller", "source_exiled_ref", "target_exiled_ref", "source_skipped", "fizzled", "destinations"},
        )
        self.checkpoint(game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(reloaded.state), authoritative_state_hash(game.state))

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def test_e2e_catalog_action_exile_self_and_nonflying_attacker_privacy_and_rollback(self) -> None:
        import json
        from common import packet_without_decision_capability

        cases = (
            ("Giant Trap Door Spider", 8121101, "sentinel-spider-hand-8c2a"),
            ("Hunting Kavu", 8121102, "sentinel-kavu-hand-8c2b"),
        )
        for card_name, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(("Mountain", "Forest", "Plains")):
                    self.add(game.engine, land, seat="A", ref=f"e2e-es-land-{seed}-{idx}")
                secret_hand = self.add(game.engine, "Plains", seat="D", zone="hand", ref=sentinel_ref)
                atk_ground = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-es-ground-{seed}")
                atk_ground.acquired_control_turn_count = -1
                atk_fly = self._add_or_skip(game, "Storm Crow", seat="B", ref=f"e2e-es-fly-{seed}")
                atk_fly.acquired_control_turn_count = -1
                idle_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-es-idle-{seed}")
                defender = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-es-def-{seed}")
                self.prepare(game)

                programs = [
                    prog for prog in game.engine.semantics.programs_for_oracle(defender.oracle_id)
                    if prog.provenance.get("template_id") == owner.TEMPLATE
                ]
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                # Cast the actual catalog creature via legal["actions"] -> game.act(...).
                packet = game.packet("pilot:A", full=True)
                actions = ((packet.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                cast_action = next(
                    (a for a in actions if a.get("action") == "cast" and a.get("card") == defender.ref),
                    None,
                )
                self.assertIsNotNone(cast_action)
                cast_res = game.act(
                    "pilot:A",
                    {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
                )
                self.assertTrue(cast_res.ok, cast_res.summary)
                for _ in range(10):
                    principals = list(game.pending_principals())
                    if not principals or not game.state.stack:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                def_card = game.state.cards[defender.object_id]
                self.assertEqual(def_card.zone, "battlefield")
                def_card.tapped = False
                def_card.acquired_control_turn_count = -1
                # Untap A's lands so A can pay {1}{R}{G}, {T} on B's combat step.
                for idx in range(3):
                    game.state.cards[f"fixture:e2e-es-land-{seed}-{idx}"].tapped = False

                # B attacks A with ground creature + flying creature (idle stays back).
                game.engine.permissions.invalidate_current()
                game.state.pending_decision = None
                game.state.priority_player = None
                game.state.active_player = "B"
                game.state.phase = "combat"
                game.state.step = "declare_attackers"
                game.state.phase_index = 5
                game.engine._enter_step()
                game.engine.pump()
                atk_res = game.act(
                    "pilot:B",
                    {"a": "attack", "attacks": {atk_ground.ref: "A", atk_fly.ref: "A"}},
                )
                self.assertTrue(atk_res.ok, atk_res.summary)
                for _ in range(5):
                    principals = list(game.pending_principals())
                    if principals == ["pilot:A"]:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                # Confirm target_schema in live legal["actions"] only admits the non-flying attacker.
                a_pkt = game.packet("pilot:A", full=True)
                a_actions = ((a_pkt.get("decision") or {}).get("ctx") or {}).get("legal", {}).get("actions") or []
                act_item = next(
                    (a for a in a_actions if a.get("action") == "activate" and a.get("source") == def_card.ref),
                    None,
                )
                self.assertIsNotNone(act_item)
                self.assertEqual(act_item["target_schema"]["legal_refs"], [atk_ground.ref])
                self.assertNotIn(atk_fly.ref, act_item["target_schema"]["legal_refs"])
                self.assertNotIn(idle_cre.ref, act_item["target_schema"]["legal_refs"])

                # Negative rollback: flying attacker, non-attacker, and wrong seat all fail closed.
                before_hash = authoritative_state_hash(game.state)
                for bad_principal, bad_payload in (
                    ("pilot:A", {"a": "activate", "source": def_card.ref, "zone": "battlefield", "ability": act_item["ability"], "targets": [atk_fly.ref], "auto_pay": True}),
                    ("pilot:A", {"a": "activate", "source": def_card.ref, "zone": "battlefield", "ability": act_item["ability"], "targets": [idle_cre.ref], "auto_pay": True}),
                    ("pilot:B", {"a": "activate", "source": def_card.ref, "zone": "battlefield", "ability": act_item["ability"], "targets": [atk_ground.ref], "auto_pay": True}),
                ):
                    with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                        bad_res = game.act(bad_principal, bad_payload)
                        self.assertFalse(bad_res.ok)
                        self.assertEqual(authoritative_state_hash(game.state), before_hash)

                act_res = game.act(
                    "pilot:A",
                    {"a": "activate", "source": def_card.ref, "zone": "battlefield", "ability": act_item["ability"], "targets": [atk_ground.ref], "auto_pay": True},
                )
                self.assertTrue(act_res.ok, act_res.summary)
                for _ in range(10):
                    principals = list(game.pending_principals())
                    if not principals or not game.state.stack:
                        break
                    pass_res = game.act(principals[0], {"a": "pass"})
                    self.assertTrue(pass_res.ok, pass_res.summary)

                # Re-read from game.state.cards after negative rollback restored a snapshot.
                self.assertEqual(game.state.cards[def_card.object_id].zone, "exile")
                self.assertEqual(game.state.cards[atk_ground.object_id].zone, "exile")
                self.assertEqual(game.state.cards[atk_fly.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[idle_cre.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                for non_d in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                    pkt_text = json.dumps(packet_without_decision_capability(game.packet(non_d, full=True)))
                    self.assertNotIn(sentinel_ref, pkt_text)

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
