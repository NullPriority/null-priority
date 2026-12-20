"""Pinned CR 107.1b and 608.2: one live creature target supplies power."""
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.target_creature_power_results import (
    TARGET_POWER_HASTE_CAPABILITY, target_creature_power_effect, target_creature_power_node_capabilities,
)
from quorune.scalar_effect_amount_model import TARGET_CREATURE_POWER_CAPABILITY as CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAMES = ("Soul's Majesty", "Soul's Grace", "Wall of Reverence")
PROFILE = "commander_review"
FIXTURES = ROOT / "tests/fixtures"


class TargetCreaturePowerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        basic = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        basic["cards"] = [row for row in basic["cards"] if row["name"] == "Generic Bound Plains"]
        basic["rulings"] = []
        base = folder / "base.json"
        base.write_text(json.dumps(basic), encoding="utf-8")
        path = folder / "target-creature-power.sqlite3"
        build_fixture_database([base, FIXTURES / "target-creature-power-result-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Current creature power", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def complete_program(self, name):
        card = self.db.lookup(name, fuzzy=False)
        admission, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if CAPABILITY in p.capability_dependencies)
        return card, program

    def test_complete_originals_use_one_ordinary_live_creature_target(self):
        for name in NAMES:
            with self.subTest(name=name):
                _, program = self.complete_program(name)
                schema = program.target_schema
                self.assertEqual(("battlefield",), tuple(schema["zones"]))
                self.assertEqual(("creature",), tuple(schema["types_any"]))
                self.assertEqual(1, schema["count"])
                self.assertEqual(None if name == NAMES[1] else "you", schema.get("controller_relation"))
                effect, = program.effects
                if name == NAMES[2]:
                    self.assertEqual("step.begin", program.event)
                    self.assertEqual("offer_optional_effect", effect["op"])
                    effect, = effect["effects"]
                self.assertEqual(target_creature_power_effect("draw" if name == NAMES[0] else "life"), effect)
        card, _ = self.complete_program(NAMES[0])
        for text in ("Draw cards equal to the power of any target.",
                     "Draw cards equal to the power of any number of target creatures you control.",
                     "Draw cards equal to the power of target creature an opponent controls.",
                     "Draw cards equal to the power of target creature you control. Rewrite history."):
            with self.subTest(text=text):
                value = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                            capability_profile=PROFILE)
                self.assertNotEqual("exact", value.status)

    def test_raw_target_shape_and_scalar_do_not_admit_coercion_or_missing_owner(self):
        _, program = self.complete_program(NAMES[0])
        effect, = program.effects
        scalar = effect["count"]
        for changed in (
            replace(program, target_schema=None),
            replace(program, target_schema={k: v for k, v in program.target_schema.items() if k != "controller_relation"}),
            replace(program, effects=({**effect, "player": "$target.0"},)),
            replace(program, effects=({**effect, "count": {**scalar, "characteristic": "toughness"}},)),
            replace(program, effects=({**effect, "count": {**scalar, "schema_version": True}},)),
            replace(program, effects=({**effect, "count": {**scalar, "coefficient": 2}},)),
        ):
            with self.subTest(changed=changed.to_dict()):
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
        self.assertFalse(target_creature_power_node_capabilities(effects=program.effects,
            target_schema={**program.target_schema, "count": True}))
        self.assertFalse(target_creature_power_node_capabilities(effects=program.effects,
            target_schema=program.target_schema, cost_schema={"additional_cost": "unrepresented"}))
        deps = [dep for dep in program.capability_dependencies if dep != CAPABILITY]
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def test_actual_souls_majesty_uses_current_power_and_sole_invalid_target_stops_draw(self):
        game = self.session(107115161)
        spell = self.add(game.engine, NAMES[0], zone="hand")
        bearer = self.add(game.engine, "Grizzly Bears", ref="majesty-valid-bear")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="majesty-foreign-bear")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 3, "G": 2})
        self.checkpoint(game)
        action = self.action(game, "A", spell)
        self.assertIn(bearer.ref, action["target_schema"]["legal_refs"])
        self.assertNotIn(other.ref, action["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": action["id"], "targets": [other.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, [bearer.ref])
        initial = tuple(game.state.players["A"].zones["hand"])
        invalid = self.replay(game, load=True)
        self.cast_for(invalid, "B", bounce, [bearer.ref])
        self.assertIsNone(self.resolve(invalid))
        self.assertEqual(initial + (bearer.object_id,), tuple(invalid.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", invalid.state.cards[spell.object_id].zone)
        self.replay(invalid)
        self.cast_for(game, "B", growth, [bearer.ref])
        self.assertIsNone(self.resolve(game))
        drawn = set(game.state.players["A"].zones["hand"]) - set(initial)
        self.assertEqual(5, len(drawn))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for oid in drawn:
                self.assertNotIn(game.state.cards[oid].ref, packet)
        self.replay(game, load=True)

    def test_actual_souls_grace_uses_foreign_target_and_clamps_negative_power(self):
        for negative in (False, True):
            with self.subTest(negative=negative):
                game = self.session(107115162 + negative)
                spell = self.add(game.engine, NAMES[1], zone="hand")
                bearer = self.add(game.engine, "Wall of Omens" if negative else "Grizzly Bears", seat="B")
                slip = self.add(game.engine, "Tragic Slip", seat="C", zone="hand")
                self.add(game.engine, "Swamp", seat="C")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 1, "W": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", spell, [bearer.ref])
                if negative:
                    self.cast_for(game, "C", slip, [bearer.ref])
                    self.resolve_top(game)
                    self.assertEqual(-1, game.engine._numeric_stat(bearer.object_id, "power"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if negative else 42, game.state.players["A"].life)
                self.assertEqual(40, game.state.players["B"].life)
                self.replay(game)

    def test_actual_wall_of_reverence_announces_target_before_optional_current_power(self):
        game = self.session(107115164)
        wall = self.add(game.engine, NAMES[2])
        bearer = self.add(game.engine, "Grizzly Bears", ref="wall-controlled-bear")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="wall-foreign-bear")
        growth = self.add(game.engine, "Giant Growth", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        self.assert_closed(game, wall)
        self.prepare(game)
        self.checkpoint(game)
        for _ in range(50):
            pending = game.state.pending_decision
            if pending.kind == "semantic.target":
                break
            if pending.kind == "combat.attackers":
                command = {"action_id": "attack", "attackers": {}}
            else:
                self.assertEqual("priority", pending.kind)
                command = {"action_id": "pass"}
            result = game.act(game.pending_principals()[0], command)
            self.assertTrue(result.ok, result.summary)
        else:
            self.fail("Wall never announced its ordinary target")
        visible = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertIn(bearer.ref, visible)
        self.assertNotIn(foreign.ref, visible)
        command = {"action_id": "choose", "targets": [bearer.ref]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "B", growth, [bearer.ref])
        self.resolve_top(game)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        resumed = self.replay(game, load=True)
        for session, choice, life in ((game, "decline", 40), (resumed, "apply", 45)):
            result = session.act("pilot:A", {"action_id": "choose", "choice": choice})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(life, session.state.players["A"].life)
            self.replay(session)

    def test_actual_current_power_witness_kills_stale_printed_power_mutation(self):
        from quorune import scalar_effect_amounts

        current = scalar_effect_amounts._reference

        def wrong_power(host, item, spec, **kwargs):
            result = current(host, item, spec, **kwargs)
            return {**result, "power": 2} if spec.origin.value == "target_creature_power" else result

        with patch.object(scalar_effect_amounts, "_reference", side_effect=wrong_power):
            with self.assertRaises(AssertionError):
                self.test_actual_souls_majesty_uses_current_power_and_sole_invalid_target_stops_draw()

    def test_verified_withdrawal_retains_aggregate_draw_and_unrelated_targeting(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = deepcopy(read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"))
        next(row for row in raw["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["Target creature power dependency withdrawn"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        evidence = build_index(registry_value=raw, declaration_source=declarations,
                               discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        for name in (*NAMES, "Rishkar's Expertise", "Unsummon"):
            admission, _ = register_card(self.db, registry, name)
            self.assertEqual(name not in NAMES, admission["strict_capability_ready"], admission["blockers"])

class CombatTargetPowerHasteTests(InheritedNativeFixture, unittest.TestCase):
    finish_turn = OptionalResultFollowupFixture.finish_turn

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "combat-target-power-haste.sqlite3"
        fixture = FIXTURES / "combat-target-power-haste-cards.json"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Current power and haste", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Xenagos, God of Revels")
        self.assert_closed(game, source)
        self.assertNotIn("creature", self.types(game, source))
        self.assertIn("indestructible", {word.casefold() for word in game.engine._effective_card_data(source)["keywords"]})
        return game, source

    def types(self, game, card):
        data = game.engine._effective_card_data(game.state.cards[card.object_id])
        return game.engine._type_parts(data["type_line"])[0]

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def haste(self, game, card):
        return "haste" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def begin_combat_target(self, game, *, ineligible=()):
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        self.assertEqual(("A", "beginning_combat"), (game.state.active_player, game.state.step))
        shown = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        self.assertTrue(all(card.ref not in shown for card in ineligible))
        return shown

    def test_xenagos_calculates_power_once_after_responses_and_expires_after_source_departure(self):
        from quorune import scalar_effect_amounts

        game, source = self.position(96406001)
        target = self.add(game.engine, "Grizzly Bears")
        first = self.add(game.engine, "Giant Growth", zone="hand", ref="xenagos-before")
        later = self.add(game.engine, "Giant Growth", zone="hand", ref="xenagos-after")
        bounce = self.add(game.engine, "Disperse", seat="B", zone="hand")
        hidden = self.add(game.engine, "Wall of Omens", seat="D", zone="hand", ref="xenagos-private-hand")
        for card in (first, bounce):
            self.assert_closed(game, card)
        for index in range(2):
            self.add(game.engine, "Forest", ref=f"xenagos-forest-{index}")
            self.add(game.engine, "Island", seat="B", ref=f"xenagos-bounce-island-{index}")
        legal = self.begin_combat_target(game)
        self.assertIn(target.ref, legal)
        self.target(game, "A", [target.ref])
        self.assertFalse(self.haste(game, target))
        self.cast_for(game, "A", first, [target.ref])
        self.resolve_top(game)
        self.assertEqual((5, 5), self.stats(game, target))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertEqual(1, self.trigger_count(game, source))
        game = self.replay(game, load=True)
        with patch.object(scalar_effect_amounts, "_reference", wraps=scalar_effect_amounts._reference) as read:
            self.resolve_top(game)
        self.assertEqual(1, read.call_count)
        self.assertEqual((10, 10), self.stats(game, target))
        self.assertTrue(self.haste(game, target))
        self.cast_for(game, "A", later, [target.ref])
        self.resolve_top(game)
        self.assertEqual((13, 13), self.stats(game, target))
        game = self.replay(game, load=True)
        self.finish_turn(game)
        self.assertEqual((2, 2), self.stats(game, target))
        self.assertFalse(self.haste(game, target))
        self.replay(game, load=True)

    def test_xenagos_grants_haste_at_zero_and_negative_current_power_without_a_stat_change(self):
        for negative in (False, True):
            with self.subTest(negative=negative):
                game, source = self.position(96406010 + negative)
                target = self.add(game.engine, "Wall of Omens")
                debuff = None
                if negative:
                    debuff = self.add(game.engine, "Disfigure", seat="B", zone="hand")
                    self.add(game.engine, "Swamp", seat="B")
                    self.assert_closed(game, debuff)
                self.begin_combat_target(game)
                self.target(game, "A", [target.ref])
                if debuff:
                    self.cast_for(game, "B", debuff, [target.ref])
                    self.resolve_top(game)
                expected = (-2, 2) if negative else (0, 4)
                self.assertEqual(expected, self.stats(game, target))
                self.assertFalse(self.haste(game, target))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, self.stats(game, target))
                self.assertTrue(self.haste(game, target))
                self.replay(game, load=True)

    def test_xenagos_preserves_devotion_and_revalidates_other_controlled_target(self):
        game, source = self.position(96406020)
        target = self.add(game.engine, "Kalonian Tusker")
        self.add(game.engine, "Leatherback Baloth")
        opposing = self.add(game.engine, "Grizzly Bears", seat="B")
        theft = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        self.assert_closed(game, theft)
        for index in range(5):
            self.add(game.engine, "Mountain", seat="B", ref=f"xenagos-theft-mountain-{index}")
        self.assertIn("creature", self.types(game, source))
        self.assertIn("indestructible", game.engine._combat_keywords(source))
        legal = self.begin_combat_target(game, ineligible=(source, opposing))
        self.assertIn(target.ref, legal)
        self.target(game, "A", [target.ref])
        self.cast_for(game, "B", theft, [target.ref])
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[target.object_id].controller)
        self.assertNotIn("creature", self.types(game, source))
        self.assertTrue(self.haste(game, target))
        game = self.replay(game, load=True)
        theft_effects = tuple(effect.to_dict() for effect in game.state.continuous_effects)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self.stats(game, target))
        self.assertEqual(theft_effects, tuple(effect.to_dict() for effect in game.state.continuous_effects))
        self.replay(game, load=True)

    def test_xenagos_requires_its_exact_shared_amount_and_beginning_of_combat_target(self):
        game, source = self.position(96406030)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if TARGET_POWER_HASTE_CAPABILITY in row.capability_dependencies)
        effect, = program.effects
        deps = [cap for cap in program.capability_dependencies if cap != TARGET_POWER_HASTE_CAPABILITY]
        for changed in (
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
            replace(program, target_schema={**program.target_schema, "source_exclusion": False}),
            replace(program, effects=[{**effect, "toughness": {**effect["toughness"], "binding_id": None}}]),
            replace(program, effects=[{
                **effect, "toughness": {**effect["toughness"], "binding_id": "other:" + effect["power"]["binding_id"]},
            }]),
            replace(program, event_condition={"field": "step", "op": "eq", "value": "beginning_combat"}),
            replace(program, coverage=[tag for tag in program.coverage if tag != CURRENT_ABILITY_FRAGMENT_COVERAGE]),
        ):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)["strict"])
        card = self.db.lookup(source.printed_name)
        mutation = replace(card, oracle_text=card.oracle_text.replace("that creature's power", "that creature's toughness"))
        self.assertTrue(compile_oracle_card(mutation, capability_registry=self.registry).material_residuals)
