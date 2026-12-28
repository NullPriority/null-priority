from __future__ import annotations

from dataclasses import replace
import json
import tempfile
import unittest
from pathlib import Path

import scenario_protocol_fixture as scenario
from common import load_assets
from inherited_composition_fixture import InheritedNativeFixture
from declaration_support import compiled_declaration_fragments
from quorune.declaration_restrictions import (
    parse_declaration_restriction_line,
)
from quorune.model import CombatState, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown
from stack_item_support import make_rules_fixture_session
from engine_advance_support import set_phase_step


class MonarchRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int, *, players: int = 4):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed, reset_mode="base",
        )

    @staticmethod
    def creature(
        engine,
        seat: str,
        name: str,
        *,
        oracle_text: str = "",
        power: str = "2",
    ):
        ref = engine.create_token(
            seat,
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    name,
                    oracle_text,
                ),
                "power": power,
                "toughness": "2",
                "keywords": ["Haste"],
            },
            temporary_keywords=("Haste",),
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    @staticmethod
    def static_source(engine, seat: str, oracle_text: str):
        ref = engine.create_token(
            seat,
            name="Player-state restriction",
            characteristics={
                "type_line": "Token Enchantment",
                "oracle_text": oracle_text,
                "ability_fragments": compiled_declaration_fragments(
                    "Player-state restriction",
                    oracle_text,
                ),
            },
        )[0]
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_contract_traces_every_cr_725_rule(self):
        contract = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "mechanics"
                / "contracts"
                / "monarch.json"
            ).read_text(encoding="utf-8")
        )
        self.assertEqual(
            {"726", "726.1", "726.2", "726.3", "726.4", "726.5"},
            set(contract["rule_references"]),
        )

    def test_monarch_exile_duration_and_checkpoint(self):
        from quorune.rules.monarch_transition import retain_monarch_exile

        engine = self.session(7250910, players=3).engine
        engine.become_monarch("B", reason="already monarch")
        card = next(c for c in engine.state.cards.values()
                    if c.owner == "B" and c.zone == "library" and "Creature" in engine.card_record(c).type_line)
        card = engine.move_card(card.object_id, "exile", reason="duration fixture")
        identity = dict(object_id=card.object_id, ref=card.ref, logical_object_id=card.logical_object_id)
        retain_monarch_exile(engine, "A", [identity])
        engine.become_monarch("B", reason="no change")
        engine.become_monarch("A", reason="controller")
        self.assertEqual("exile", card.zone)
        saved = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(saved.monarch_exiles, engine.state.monarch_exiles)
        engine.become_monarch("C", reason="different opponent")
        self.assertFalse(engine.state.monarch_exiles)
        self.assertTrue(saved.monarch_exiles)
        returned = engine.state.cards[card.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))

    def test_monarch_exile_rejects_changed_target_and_duration(self):
        from quorune.compiler.monarch_exile import monarch_exile_pair
        from quorune.rules.linked_exile_return_shapes import linked_exile_return_node_capabilities

        _, effects, schema, mechanics = monarch_exile_pair()
        def capabilities(pair, target):
            return linked_exile_return_node_capabilities(
                effects=pair, target_schema=target, mechanic_ids=mechanics)
        self.assertIn("variant.monarch.designate", capabilities(effects, schema))
        self.assertFalse(capabilities(effects, dict(schema, count=2)))
        changed = dict(effects[1], spec=dict(effects[1]["spec"], timing="source_departure"))
        self.assertFalse(capabilities((effects[0], changed), schema))

    def test_designation_is_public_serialized_and_unique(self):
        session = self.session(7250101, players=3)
        engine = session.engine

        engine.become_monarch("B", reason="test designation")
        engine.become_monarch("C", reason="test transfer")

        self.assertEqual("C", engine.state.monarch)
        self.assertEqual(
            "C",
            StateProjector(self.db, engine.state)._snapshot("pilot:A")[
                "game"
            ]["monarch"],
        )
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual("C", restored.monarch)
        self.assertEqual(
            ["B", "C"],
            [
                event.actor
                for event in engine.state.events
                if event.code == "monarch.change"
            ],
        )

    def test_null_designation_preserves_additive_v3_hash_compatibility(self):
        session = self.session(7250109, players=3)
        payload = session.state.to_dict()
        payload.pop("monarch")

        self.assertEqual(
            authoritative_state_hash(session.state),
            authoritative_state_hash(payload),
        )

    def test_monarch_draws_from_inherent_end_step_trigger(self):
        session = self.session(7250102, players=3)
        engine = session.engine
        engine.become_monarch("B", reason="test designation")
        hand_before = len(engine.state.players["B"].zones["hand"])
        engine.state.active_player = "B"
        engine.state.phase_index = 10
        engine.state.phase = "ending"
        engine.state.step = "end_step"

        engine._enter_step()

        self.assertEqual(
            ["The monarch — draw a card"],
            [item.label for item in engine.state.stack],
        )
        self.assertEqual(hand_before, len(engine.state.players["B"].zones["hand"]))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(
            hand_before + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertEqual([], engine.state.stack)

    def test_other_players_end_steps_do_not_trigger_the_monarch_draw(self):
        session = self.session(7250108, players=3)
        engine = session.engine
        engine.become_monarch("B", reason="test designation")
        hand_before = len(engine.state.players["B"].zones["hand"])
        engine.state.active_player = "A"
        engine.state.phase_index = 10
        engine.state.phase = "ending"
        engine.state.step = "end_step"

        engine._enter_step()

        self.assertEqual([], engine.state.stack)
        self.assertEqual(hand_before, len(engine.state.players["B"].zones["hand"]))

    def test_creature_combat_damage_transfers_only_on_trigger_resolution(self):
        session = self.session(7250103, players=3)
        engine = session.engine
        attacker = self.creature(engine, "A", "Monarch attacker")
        engine.become_monarch("B", reason="test designation")
        set_phase_step(engine, 'A', 'combat', 'combat_damage')
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B", "C"],
        )

        interrupted = engine._apply_combat_assignments(
            [{"source": attacker.ref, "target": "B", "amount": 2}]
        )

        self.assertFalse(interrupted)
        self.assertEqual("B", engine.state.monarch)
        self.assertEqual(
            ["The monarch — A becomes the monarch"],
            [item.label for item in engine.state.stack],
        )
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("A", engine.state.monarch)

    def test_nonqualifying_damage_does_not_create_a_transfer_trigger(self):
        session = self.session(7250110, players=3)
        engine = session.engine
        attacker = self.creature(engine, "A", "Nonqualifying attacker")
        engine.become_monarch("B", reason="test designation")
        set_phase_step(engine, 'A', 'combat', 'combat_damage')
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "C"},
            attackers_declared=True,
            defending_players=["B", "C"],
        )

        engine._apply_combat_assignments(
            [{"source": attacker.ref, "target": "C", "amount": 2}]
        )
        self.assertEqual("B", engine.state.monarch)
        self.assertFalse(
            any(item.label.startswith("The monarch") for item in engine.state.stack)
        )

        engine.state.players["B"].stats[
            "protection_from_everything_until_next_turn"
        ] = True
        engine.state.combat.attackers = {attacker.object_id: "B"}
        engine._apply_combat_assignments(
            [{"source": attacker.ref, "target": "B", "amount": 2}]
        )
        self.assertEqual("B", engine.state.monarch)
        self.assertFalse(
            any(item.label.startswith("The monarch") for item in engine.state.stack)
        )

    def test_departing_monarch_passes_to_active_or_next_player(self):
        session = self.session(7250104, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.become_monarch("B", reason="test designation")

        engine._eliminate_players(["B"], reason="test loss")
        self.assertEqual("A", engine.state.monarch)

        engine._eliminate_players(["A"], reason="test active-player loss")
        self.assertEqual("C", engine.state.monarch)

    def test_player_state_declaration_predicates_and_exact_replay(self):
        session = self.session(7250105, players=3)
        engine = session.engine
        poisoned_only = self.creature(
            engine,
            "A",
            "Chained condition",
            oracle_text=(
                "This creature can't attack unless defending player is "
                "poisoned."
            ),
        )
        monarch_only = self.creature(
            engine,
            "A",
            "Crown condition",
            oracle_text=(
                "This creature can't attack unless defending player is "
                "the monarch."
            ),
        )
        engine.state.players["B"].poison = 1
        engine.become_monarch("C", reason="test designation")
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState(defending_players=["B", "C"])

        domains = engine._attack_declaration_problem("A").domains
        self.assertEqual(("B",), domains[poisoned_only.ref])
        self.assertEqual(("C",), domains[monarch_only.ref])

        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        result = session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {
                    poisoned_only.ref: "B",
                    monarch_only.ref: "C",
                },
            },
        )
        self.assertTrue(result.ok, result.summary)

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "player-state-declarations"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(1, replay["commands"])

    def test_monarch_controller_evasion_and_conditional_defense(self):
        session = self.session(7250106, players=3)
        engine = session.engine
        attacker = self.creature(
            engine,
            "A",
            "Fleet evasion",
            oracle_text=(
                "This creature can't be blocked by creatures the monarch "
                "controls."
            ),
        )
        blocker = self.creature(engine, "B", "Blocker")
        engine.state.phase_index = 6
        engine.state.phase = "combat"
        engine.state.step = "declare_blockers"
        engine.state.combat = CombatState(
            attackers={attacker.object_id: "B"},
            attackers_declared=True,
            defending_players=["B", "C"],
        )
        attacker.attacking = "B"

        engine.become_monarch("B", reason="test designation")
        self.assertFalse(engine._can_block(attacker, blocker)[0])
        engine.become_monarch("C", reason="test transfer")
        self.assertTrue(engine._can_block(attacker, blocker)[0])

        attack_session = self.session(7250107, players=3)
        attack_engine = attack_session.engine
        small = self.creature(attack_engine, "A", "Small", power="2")
        large = self.creature(attack_engine, "A", "Large", power="3")
        self.static_source(
            attack_engine,
            "B",
            (
                "As long as you're the monarch, creatures with power 2 or "
                "less can't attack you."
            ),
        )
        domains_without_monarch = attack_engine._attack_declaration_problem(
            "A"
        ).domains
        self.assertEqual(("B", "C"), domains_without_monarch[small.ref])
        attack_engine.become_monarch("B", reason="test designation")
        domains = attack_engine._attack_declaration_problem("A").domains
        self.assertEqual(("C",), domains[small.ref])
        self.assertEqual(("B", "C"), domains[large.ref])

    def test_oracle_templates_lower_monarch_effects_and_restrictions(self):
        for text in (
            "This creature can't attack unless defending player is poisoned.",
            "This creature can't attack unless defending player is the monarch.",
            "This creature can't be blocked by creatures the monarch controls.",
            (
                "As long as you're the monarch, creatures with power 2 or "
                "less can't attack you."
            ),
        ):
            with self.subTest(text=text):
                parsed = parse_declaration_restriction_line(text)
                self.assertTrue(parsed.exact, parsed)

        base = self.db.lookup("Arcum Dagsson")
        card = replace(
            base,
            oracle_text="When this creature enters, you become the monarch.",
            type_line="Creature — Test",
        )
        ir = compile_oracle_card(
            card,
            trusted_mechanics={
                "cr-603-handling-triggered-abilities",
                "cr-725-the-monarch",
                "trigger-event-normalized-zone-change",
            },
        )
        self.assertEqual("exact", ir.status)
        self.assertEqual(
            "become-monarch-controller-v1",
            ir.faces[0].nodes[0].template_id,
        )
        self.assertEqual(
            "become_monarch",
            ir.faces[0].nodes[0].effects[0]["op"],
        )

    def test_fixed_monarch_effects_are_capability_closed_across_contexts(self):
        capabilities = load_default_capability_registry()
        base = self.db.lookup("Arcum Dagsson")
        fixtures = (
            (
                replace(
                    base,
                    name="Monarch Trigger Fixture",
                    oracle_text=(
                        "When this creature enters, you become the monarch."
                    ),
                    type_line="Creature — Test",
                    keywords=(),
                    faces=(),
                ),
                "triggered_ability",
            ),
            (
                replace(
                    base,
                    name="Monarch Activation Fixture",
                    oracle_text="{4}, {T}: You become the monarch.",
                    type_line="Artifact",
                    keywords=(),
                    faces=(),
                ),
                "activated_ability",
            ),
        )
        for record, kind in fixtures:
            with self.subTest(card_name=record.name):
                ir = compile_oracle_card(
                    record,
                    capability_registry=capabilities,
                    capability_profile="commander_review",
                )
                node = next(
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id == "become-monarch-controller-v1"
                )
                self.assertTrue(node.exact, ir.material_residuals)
                self.assertEqual(kind, node.kind)
                self.assertEqual(
                    {"op": "become_monarch", "player": "$controller"},
                    node.effects[0],
                )
                self.assertIn(
                    "variant.monarch.designate",
                    node.capability_dependencies,
                )


class WatchedDeathMonarchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from fixture_db_support import attach_fixture_db_deck

        attach_fixture_db_deck(
            cls, DB_PATH, "Prepared fight and monarch", commander="Isamaru, Hound of Konda", land="Plains",
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _fight(self, seed, *, commander_owner="A", rival="Grizzly Bears", followup=None):
        game = self.session(seed)
        engine = game.engine
        spell = self.add(engine, "Fight for the Throne", zone="hand", ref="fight")
        own = self.add(engine, "Grizzly Bears", ref="fighter")
        opposing = self.add(engine, rival, seat="B", ref="rival")
        reply = None
        if followup:
            seat = "D" if followup == "Word of Seizing" else "C"
            reply = self.add(engine, followup, seat=seat, zone="hand", ref="reply")
            mana = {"Shock": {"R": 1}, "Unsummon": {"U": 1}, "Stifle": {"U": 1},
                    "Word of Seizing": {"C": 3, "R": 2}}
            game.state.players[seat].mana_pool.update(mana[followup])
        if commander_owner is not None:
            commander_id, = game.state.players[commander_owner].zones["command"]
            engine.move_card(commander_id, "battlefield", controller="A")
            leader = game.state.cards[commander_id]
            self.assertTrue(leader.is_commander)
            self.assertEqual((commander_owner, "A", "battlefield"), (leader.owner, leader.controller, leader.zone))
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 1, "G": 1})
        self.checkpoint(game)
        return game, spell, own, opposing, reply

    def test_prepared_fight_watch_requires_exact_roles_order_and_commander_guard(self):
        from quorune.card_programs.adapters import compile_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime

        record = self.db.lookup("Fight for the Throne", fuzzy=False)
        self.assertEqual("53129de9-4809-4c8c-9d11-37369899e70a", record.oracle_id)
        self.assertEqual(("{1}{G}", "Instant"), (record.mana_cost, record.type_line))
        self.assertFalse(self.db.rulings(record))
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(record.oracle_text, record.oracle_text[node.span.start:node.span.end])
        self.assertEqual(["you", "opposing_controller"], [group["controller_relation"] for group in node.target_schema["groups"]])
        self.assertEqual(["place_counters", "creature_power_damage", "delayed_trigger"], [e["op"] for e in node.effects])
        for before, after in (("your commander", "a commander"), ("dies this turn", "dies next turn"),
                              ("the creature an opponent controls dies", "either creature dies")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)
        program, = compile_card_program(self.db, record, trust_level="trusted", **options).abilities
        counter, fight, watch = program.effects
        for effects in ((fight, counter, watch), (counter, fight, {**watch, "opposing_creature_death_monarch": True}),
                        (counter, {**fight, "target": "$target.0"}, watch)):
            with self.subTest(effects=effects):
                result = bind_semantic_program_runtime(replace(program, effects=effects),
                                                      capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"])

    def test_prepared_fight_uses_new_power_then_a_separate_monarch_trigger_and_replays(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, spell, own, opposing, _ = self._fight(953101)
        action = self.action(game, "A", spell)
        for actor, targets in (("B", [own.ref, opposing.ref]), ("A", [opposing.ref, own.ref]),
                               ("A", [own.ref, own.ref])):
            assert_rejected_action_preserves_state_hash(
                self, game, f"pilot:{actor}", {"action_id": action["id"], "pay": "auto", "targets": targets},
            )
        self.cast_for(game, "A", spell, [own.ref, opposing.ref])
        self.resolve_top(game)
        current = game.state.cards[own.object_id]
        self.assertEqual((1, 2), (current.counters["+1/+1"], current.marked_damage))
        self.assertEqual("graveyard", game.state.cards[opposing.object_id].zone)
        self.assertIsNone(game.state.monarch)
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", "A"), (trigger.kind, trigger.controller))
        for seat in "ABCD":
            packet = str(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(opposing.object_id, packet)
            self.assertNotIn(opposing.logical_object_id, packet)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.replay(game, load=True)

    def test_target_survives_fight_then_dies_to_another_player_this_turn(self):
        game, spell, own, opposing, shock = self._fight(953102, rival="Rumbling Baloth", followup="Shock")
        self.cast_for(game, "A", spell, [own.ref, opposing.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", own.zone)
        self.assertEqual(3, opposing.marked_damage)
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        self.cast_for(game, "C", shock, [opposing.ref])
        self.resolve_top(game)
        self.assertEqual(1, len(game.state.stack))
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.replay(game, load=True)

    def test_partial_fight_revalidates_each_target_independently(self):
        for index, bounced in enumerate(("own", "opposing")):
            with self.subTest(bounced=bounced):
                game, spell, own, opposing, bounce = self._fight(953110 + index, followup="Unsummon")
                self.cast_for(game, "A", spell, [own.ref, opposing.ref])
                self.cast_for(game, "C", bounce, [own.ref if bounced == "own" else opposing.ref])
                self.resolve_top(game)
                self.resolve_top(game)
                self.assertFalse(game.state.stack)
                self.assertEqual(int(bounced == "opposing"), own.counters.get("+1/+1", 0))
                self.assertEqual((0, 0), (own.marked_damage, opposing.marked_damage))
                active = [row for row in game.state.delayed_triggers if row.active and opposing.object_id in row.referred_object_ids]
                self.assertEqual(int(bounced == "own"), len(active))
                self.replay(game, load=True)

    def test_monarch_requires_own_commander_at_trigger_and_resolution(self):
        for index, mode in enumerate(("absent", "borrowed", "lost", "countered")):
            with self.subTest(mode=mode):
                owner = {"absent": None, "borrowed": "C", "lost": "A", "countered": "A"}[mode]
                response = {"lost": "Word of Seizing", "countered": "Stifle"}.get(mode)
                game, spell, own, opposing, reply = self._fight(
                    953120 + index, commander_owner=owner, followup=response,
                )
                if mode == "borrowed":
                    own_leader, = game.state.players["A"].zones["command"]
                    self.assertTrue(game.state.cards[own_leader].is_commander)
                self.cast_for(game, "A", spell, [own.ref, opposing.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", opposing.zone)
                self.assertIsNone(game.state.monarch)
                if reply is not None:
                    trigger, = game.state.stack
                    self.assertEqual(("triggered_ability", "A"), (trigger.kind, trigger.controller))
                    commander, = (c for c in game.state.cards.values() if c.is_commander and c.owner == "A")
                    self.assertEqual("A", commander.controller)
                    target = commander.ref if mode == "lost" else trigger.ref
                    self.cast_for(game, reply.owner, reply, [target])
                    self.assertEqual(["triggered_ability", "spell"], [item.kind for item in game.state.stack])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[reply.object_id].zone)
                    if mode == "lost":
                        self.assertEqual("D", game.state.cards[commander.object_id].controller)
                        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
                        self.resolve_top(game)
                    else:
                        self.assertEqual("A", game.state.cards[commander.object_id].controller)
                self.assertFalse(game.state.stack)
                self.assertIsNone(game.state.monarch)
                self.replay(game, load=True)

    def test_monarch_watch_ignores_exile_new_objects_and_next_turn(self):
        from engine_advance_support import clear_engine_priority

        for index, mode in enumerate(("blink", "expiry")):
            with self.subTest(mode=mode):
                game, spell, own, opposing, _ = self._fight(953130 + index, rival="Rumbling Baloth")
                self.cast_for(game, "A", spell, [own.ref, opposing.ref])
                self.resolve_top(game)
                engine = game.engine
                clear_engine_priority(engine, clear_passes=True)
                if mode == "blink":
                    original = opposing.logical_object_id
                    engine.move_card(opposing.object_id, "exile")
                    engine.move_card(opposing.object_id, "battlefield", controller="B")
                    self.assertNotEqual(original, opposing.logical_object_id)
                else:
                    sequence = game.state.turn_sequence
                    engine._finish_cleanup()
                    self.assertGreater(game.state.turn_sequence, sequence)
                    clear_engine_priority(engine, clear_passes=True)
                engine.move_card(opposing.object_id, "graveyard")
                engine._stabilize()
                self.assertFalse(game.state.stack)
                self.assertIsNone(game.state.monarch)


class EquippedMonarchTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.4 entry recheck and the separate player attacked under CR 508."""

    from test_granted_static_characteristics import GrantedStaticCharacteristicNativeTests as _equipment
    from test_monarch_movement_replacements import MonarchMovementReplacementTests as _movement

    equip = _equipment.equip
    stats = _equipment.stats
    throne = _movement.throne
    transfer = _movement.transfer
    reject = _movement.reject
    name = "The Spear of Bashenga"
    oracle_id = "e7a0b370-913d-4e96-8fb4-5df168405073"

    @classmethod
    def setUpClass(cls):
        import os
        from common import ROOT
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database, export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        compact = read_card_fixture(fixtures / "pinned-ci-backfill-part-02-cards.json")
        row, = [c for c in compact["cards"] if c["oracle_id"] == cls.oracle_id]
        rulings = [r for r in compact["rulings"] if r["oracle_id"] == cls.oracle_id]
        if row["name"] != cls.name or row.get("card_faces") or rulings:
            raise AssertionError("Unexpected Equipment face or ruling in the sealed subset")
        subset = folder / "equipment.json"
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(Path(pinned), subset, [], [cls.name])
            current = read_card_fixture(subset)
            if current["cards"] != [row] or current["rulings"] != rulings:
                raise AssertionError("Pinned and compact Equipment records disagree")
        else:
            subset.write_text(json.dumps({"schema_version": 1, "cards": [row], "rulings": rulings}),
                              encoding="utf-8")
        db = folder / "monarch-equipment.sqlite3"
        support = read_card_fixture(fixtures / "monarch-movement-replacements-cards.json")
        support["cards"] = [c for c in support["cards"] if c["name"] in {"Plains", "Throne of the High City"}]
        attacks = read_card_fixture(fixtures / "attacking-card-entry-cards.json")
        walker, = [c for c in attacks["cards"] if c["name"] == "Jace Beleren"]
        support["cards"].append(walker)
        support["rulings"].extend(r for r in attacks["rulings"] if r["oracle_id"] == walker["oracle_id"])
        ids = {c["oracle_id"] for c in support["cards"]}
        support["rulings"] = [r for r in support["rulings"] if r["oracle_id"] in ids]
        price = folder / "throne.json"
        price.write_text(json.dumps(support), encoding="utf-8")
        build_fixture_database([fixtures / "bound-effect-program-cards.json", price, subset], db)
        finish_bound_native_database(cls, db, deck_name="Monarch Equipment")

    def start(self, seed, *, monarch=None, transfer=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        game.state.monarch = monarch
        spear = self.add(game.engine, self.name, zone="hand")
        throne = self.throne(game) if transfer else None
        scenario.prepare_checkpoint(self, game, spear, mana={"W": 1, "C": 4})
        self.cast(game, "A", spear)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[spear.object_id].zone)
        return game, spear, throne

    def test_unclaimed_entry_checks_both_windows(self):
        game, source, _ = self.start(72598801)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("permanent.enter", game.state.stack[-1].context["event"])
        self.assertIsNone(game.state.monarch)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        self.replay(game)

        game, source, _ = self.start(72598802, monarch="D")
        self.assertFalse(game.state.stack)
        self.assertEqual("D", game.state.monarch)
        self.replay(game)

        game, source, throne = self.start(72598803, transfer=True)
        self.assertEqual(1, self.trigger_count(game, source))
        self.transfer(game, throne)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("B", game.state.monarch)
        self.assertEqual(1, sum(event.code == "monarch.change" for event in game.state.events))
        self.replay(game)

    def combat(self, seed, *, monarch="C", wearer_defender="C", transfer=False, response=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        game.state.monarch = monarch
        spear = self.add(game.engine, self.name, zone="hand")
        wearer = self.add(game.engine, "Grizzly Bears", ref="equipped")
        other = self.add(game.engine, "Grizzly Bears", ref="ordinary")
        wearer.acquired_control_turn_count = other.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Grizzly Bears", seat="C", ref="tapped-eligible")
        untapped = self.add(game.engine, "Grizzly Bears", seat="C", ref="untapped")
        land = self.add(game.engine, "Generic Bound Plains", seat="C", ref="tapped-land")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", ref="wrong-seat")
        for card in (victim, land, foreign):
            card.tapped = True
        self.add(game.engine, "Grizzly Bears", seat="D", ref="private-combat-hand", zone="hand")
        if wearer_defender == "walker":
            walker = self.add(game.engine, "Jace Beleren", seat="C")
            walker.counters["loyalty"] = 3
            wearer_defender = walker.ref
        throne = self.throne(game) if transfer else None
        spell = None
        if response:
            spell = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
            self.add(game.engine, "Forest", seat="C")
        scenario.prepare_checkpoint(self, game, spear, mana={"W": 1, "C": 6})
        self.cast(game, "A", spear)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(monarch, game.state.monarch)
        self.equip(game, spear, wearer)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual(wearer.object_id, game.state.cards[spear.object_id].attached_to)
        self.assertEqual((4, 4), self.stats(game, wearer))
        self.assertEqual((2, 2), self.stats(game, other))
        self.attack(game, [(wearer, wearer_defender), (other, "D" if wearer_defender == "C" else "C")])
        self.assertFalse(game.state.cards[wearer.object_id].tapped)
        self.assertTrue(game.state.cards[other.object_id].tapped)
        return game, spear, victim, throne, spell

    def test_equipped_attack_keeps_original_player_after_title_transfer(self):
        game, spear, target, throne, _ = self.combat(72598804, transfer=True)
        pending = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertNotIn("private-combat-hand", json.dumps(game.packet("pilot:A", full=True)))
        for ref in ("untapped", "tapped-land", "wrong-seat", "ordinary"):
            self.reject(game, "A", {"action_id": "choose", "targets": [ref]})
        self.reject(game, "A", {"action_id": "choose", "targets": []})
        game = self.replay(game, load=True)
        self.target(game, "A", [target.ref])
        self.reject(game, "A", {"action_id": "choose", "targets": [target.ref]})
        trigger, = game.state.stack
        self.assertEqual((spear.object_id, "C", [target.ref]),
                         (trigger.source_object_id, trigger.context["defender"], trigger.targets))
        self.transfer(game, throne)
        self.assertEqual("B", game.state.monarch)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual("B", game.state.monarch)
        self.replay(game)

    def test_equipped_attack_rechecks_tap_status(self):
        game, _, target, _, growth = self.combat(72598805, response=True)
        self.target(game, "A", [target.ref])
        self.cast_for(game, "C", growth, [target.ref])
        self.resolve_top(game)
        self.assertFalse(game.state.cards[target.object_id].tapped)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.replay(game)

    def test_equipped_attacker_must_itself_attack_the_monarch(self):
        for defender in ("D", "walker"):
            with self.subTest(defender=defender):
                game, spear, target, _, _ = self.combat(72598806, wearer_defender=defender)
                self.assertEqual(0, self.trigger_count(game, spear))
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
                self.replay(game)

    def test_equipped_monarch_rejects_malformed_roles_and_prices(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from test_controller_creature_keyword_absence import register_card

        binding, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        programs = {p.event: p for p in semantics.programs_for_oracle(self.oracle_id)}
        attack = programs["creature.attacks"]
        entry = programs["permanent.enter.self"]
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.monarch_capability_shapes import monarch_equipment_dependencies

        for program in (entry, attack):
            self.assertTrue(monarch_equipment_dependencies(program))
            self.assertTrue(bind_semantic_program_runtime(
                program, capability_registry=self.registry, profile="commander_review")["strict"])
            for label, fields in (
                ("current fragment", {"coverage": [c for c in program.coverage if c != CURRENT_ABILITY_FRAGMENT_COVERAGE]}),
                ("granted child", {"provenance": {**program.provenance, "granted_only": True}}),
                ("grant coverage", {"coverage": [*program.coverage, "granted_triggered_ability"]}),
                ("trigger identity", {"ability_id": "spell:front"}),
                ("template", {"provenance": {**program.provenance, "template_id": "wrong-template"}}),
                ("destination", {"destination": "exile"}),
                ("batch", {"coverage": [*program.coverage, "one_or_more_event_batch"]}),
            ):
                with self.subTest(event=program.event, field=label):
                    changed = replace(program, **fields)
                    with self.assertRaises(ValueError):
                        monarch_equipment_dependencies(changed)
                    self.assertFalse(bind_semantic_program_runtime(
                        changed, capability_registry=self.registry, profile="commander_review")["strict"])

        schema = attack.target_schema
        cases = (
            replace(entry, event_condition=None),
            replace(entry, coverage=[x for x in entry.coverage if x != "intervening_condition"]),
            replace(entry, effects=[{"op": "become_monarch", "player": "$context.player"}]),
            replace(attack, target_schema={**schema, "count": True}),
            replace(attack, target_schema={**schema, "controller_seat": "$context.player"}),
            replace(attack, target_schema={**schema, "types_none": []}),
            replace(attack, target_schema={k: v for k, v in schema.items() if k != "state_predicate"}),
            replace(attack, event_condition=attack.event_condition["all"][0]),
            replace(attack, effects=[{"op": "destroy", "card": "$source.zone_object"}]),
            replace(attack, cost_schema={"mana": {}}),
        )
        mutations = (
            "entry_condition", "entry_intervening_coverage", "entry_player", "boolean_count",
            "controller_seat", "nonland", "tapped", "attacked_monarch", "destroy_recipient", "activation_cost",
        )
        for mutation, changed in zip(mutations, cases, strict=True):
            with self.subTest(mutation=mutation):
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                       profile="commander_review")
                self.assertFalse(result["strict"], result)

    def test_equipped_monarch_dependencies_and_unsupported_neighbors(self):
        from quorune.rules.monarch_capability_shapes import EQUIPMENT_MONARCH_CAPABILITY

        for capability in (EQUIPMENT_MONARCH_CAPABILITY, "variant.monarch.designate",
                           "trigger.condition.fixed_public_state", "attachment.reference.current_or_lki",
                           "target.revalidate_resolution", "permanent.destroy.effect"):
            with self.subTest(capability=capability):
                self.assert_shared_capability_required(self.oracle_id, capability)
        source = self.db.by_oracle_id(self.oracle_id)
        for before, after in (("no monarch", "no other monarch"), ("the monarch, destroy", "a player, destroy"),
                              ("target tapped", "target untapped"), ("that player controls", "you control")):
            text = source.oracle_text.replace(before, after)
            self.assertNotEqual(text, source.oracle_text)
            result = compile_oracle_card(replace(source, oracle_text=text), capability_registry=self.registry,
                                         capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)

    def test_equipped_monarch_omitted_declaration_mutant(self):
        from unittest.mock import patch

        self.test_equipped_attack_keeps_original_player_after_title_transfer()
        with patch("quorune.rules.attack_batches.attacks_current_monarch", return_value=False) as omitted:
            self.assert_mutation_detected(type(self)("test_equipped_attack_keeps_original_player_after_title_transfer"))
            self.assertTrue(omitted.called)


if __name__ == "__main__":
    unittest.main()
