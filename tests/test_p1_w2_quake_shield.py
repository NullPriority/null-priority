"""P1-10 tests: Quakebringer (#150) and Floating Shield (#110)."""

from __future__ import annotations

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.ability_fragments import ability_fragment_from_dict, protection_specs
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin, Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.floating_shield import (
    CAPABILITY as SHIELD_CAP,
    TEMPLATE_ID as SHIELD_TEMPLATE,
    build_temporary_color_protection_effect,
    capture_chosen_color_lki,
    clear_end_of_turn_protection_effects,
    execute_floating_shield_protection,
)
from quorune.rules.quakebringer import (
    CAPABILITY as QUAKE_CAP,
    DAMAGE_AMOUNT,
    TEMPLATE_ID as QUAKE_TEMPLATE,
    execute_quakebringer_damage,
    should_trigger_quakebringer,
)
from common import advance_fixture_turn, resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from capability_registry_support import registry_excluding_caps
from engine_card_fixture_support import bind_witness_methods, make_namespace_card, place_zone_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scenario_protocol_fixture import accepted_action

PINNED_DB = resolve_pinned_card_db()
def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    return registry_excluding_caps(*cap_ids, use_default_fingerprint=True)


def _make_state(players=("A", "B", "C", "D"), life=40):
    return SimpleNamespace(
        players={p: SimpleNamespace(life=life, eliminated=False, conceded=False) for p in players},
        turn_order=tuple(players),
        battlefield={},
        continuous_effects=[],
        timestamp_seq=1,
    )


def _make_card(
    instance_id: str,
    *,
    zone: str = "battlefield",
    controller: str = "A",
    owner: str = "A",
    type_line: str = "Creature — Giant Berserker",
    subtypes=None,
    card_types=None,
    designations=None,
    last_known_information=None,
):
    card = make_namespace_card(
        instance_id,
        name=instance_id,
        type_line=type_line,
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.instance_id = instance_id
    card.subtypes = subtypes
    card.card_types = card_types
    card.designations = designations or {}
    card.last_known_information = last_known_information
    return card


@bind_witness_methods(OptionalResultFollowupFixture, "finish_turn")
class P1TenQuakeShieldTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.deck = DeckDefinition(
            "P110",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _place_card(self, engine, name: str, *, seat: str, zone: str, ref: str, is_token: bool = False) -> CardInstance:
        row = self.pinned_db.lookup(name, fuzzy=False)
        card = CardInstance(
            object_id="fixture:" + ref,
            ref=ref,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            is_token=is_token,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        )
        return place_zone_card(engine.state, card, seat=seat, if_present=True)

    # --- Quakebringer (#150) compiler tests ---

    def test_default_registry_whole_card_programs_and_readiness(self):
        from server.deck_readiness import assess_deck, programs_ready

        names = ("Quakebringer", "Floating Shield", "Plains")
        deck = DeckDefinition("Review", [DeckEntry(name) for name in names], [])
        checked = {}
        report = assess_deck(self.db, deck, checked_card_programs=checked)
        self.assertTrue(programs_ready(report), report.get("data_integrity_blockers"))
        by_name = {row["name"]: row for row in report["cards"]}
        self.assertEqual(set(names), set(by_name))
        self.assertEqual("fully_playable", by_name["Plains"]["status"])
        expected = {
            "Floating Shield": {"static:front:n1", "static:front:n2", "static:front:n3", "ability:ab4"},
            "Quakebringer": {"static:front:n1", "trigger:front:n2:active-zone:battlefield",
                             "trigger:front:n2:active-zone:graveyard", "static:front:n3"},
        }
        for name, ids in expected.items():
            with self.subTest(card=name):
                row = by_name[name]
                self.assertEqual("fully_playable", row["status"], row["unresolved"])
                self.assertFalse(row["unresolved"])
                self.assertTrue(row["source_hash_match"])
                self.assertTrue(row["card_program_strict_capability_ready"])
                binding = row["card_program_runtime_binding"]
                self.assertFalse(binding["blockers"])
                self.assertEqual(len(ids), len(binding["ability_bindings"]))
                program = checked[row["oracle_id"]]
                self.assertFalse(program.residuals)
                self.assertEqual(ids, {entry.ability_id for entry in program.abilities})
                for entry in program.abilities:
                    self.assertEqual("trusted", entry.trust_level)
                    self.assertTrue(entry.effects or entry.handlers)

    def test_unsupported_zone_and_activation_variants_remain_unresolved(self):
        for name, old, new, template in (
            ("Quakebringer", "in your graveyard", "in exile", QUAKE_TEMPLATE),
            ("Floating Shield", "Target creature gains", "Two target creatures gain", SHIELD_TEMPLATE),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                neighbor = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(neighbor, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertNotIn(template, {node.template_id for node in ir.faces[0].nodes})

    def test_binding_refuses_removed_subtype_gate_and_sacrifice_cost(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game = self.session(6031500)
        source = self.add(game.engine, "Quakebringer")
        aura = self.add(game.engine, "Floating Shield", zone="hand")
        grave, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                  if p.event == "step.begin" and p.active_zone == "graveyard")
        activation, = (p for p in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                       if p.event == "activate" and p.effects)
        for original, changed in (
            (grave, replace(grave, event_condition={"all": grave.event_condition["all"][:2]})),
            (activation, replace(activation, cost_schema={**activation.cost_schema, "sacrifice_source": False})),
        ):
            with self.subTest(ability=original.ability_id):
                for program, expected in ((original, True), (changed, False)):
                    result = bind_semantic_program_runtime(
                        program, capability_registry=self.registry, profile="commander_review",
                    )
                    self.assertEqual(expected, result["strict"], result["blockers"])

    def test_upkeep_binding_rejects_an_injected_resolution_recheck(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        game = self.session(6031505)
        source = self.add(game.engine, "Quakebringer")
        triggers = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "step.begin"]
        self.assertCountEqual(["battlefield", "graveyard"], [p.active_zone for p in triggers])
        for program in triggers:
            with self.subTest(zone=program.active_zone):
                self.assertNotIn("intervening_condition", program.coverage)
                injected = replace(program, coverage=[*program.coverage, "intervening_condition"])
                result = bind_semantic_program_runtime(
                    injected, capability_registry=self.registry, profile="commander_review",
                )
                self.assertFalse(result["strict"])
                self.assertTrue(any(reason.startswith("runtime_multizone_upkeep_damage:invalid:")
                                    for reason in result["blockers"]), result["blockers"])

    def test_required_entry_color_is_checked_before_sacrifice(self):
        from quorune.designation_prevention import capture_program_designation_information
        from quorune.errors import GameRuleError

        game = self.session(7021605)
        aura = self.add(game.engine, "Floating Shield")
        activation, = (p for p in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                       if p.event == "activate" and p.effects)
        for annotations in ({}, {"chosen_color": "C"}):
            with self.subTest(annotations=annotations):
                aura.annotations = annotations
                before = authoritative_state_hash(game.state)
                with self.assertRaisesRegex(GameRuleError, "original chosen color"):
                    capture_program_designation_information(aura, activation)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual("battlefield", aura.zone)
        aura.annotations = {"chosen_color": "G"}
        snapshot = capture_program_designation_information(aura, activation)
        self.assertEqual((aura.object_id, aura.logical_object_id, "G"),
                         (snapshot["source_object_id"], snapshot["source_logical_object_id"], snapshot["values"]["color"]))

    def test_zone_subscription_keys_preserve_unqualified_identities(self):
        from quorune.compiler.generated_program_identity import generated_ability_id

        trigger = dict(kind="triggered_ability", face_id="front", line=2, static_declaration=False)
        for zone in ("battlefield", "graveyard", "exile"):
            self.assertEqual(f"trigger:front:n2:active-zone:{zone}",
                             generated_ability_id(**trigger, node_id=f"front:n2:active-zone:{zone}"))
        self.assertEqual("trigger:front:n2", generated_ability_id(**trigger, node_id="front:n2"))
        self.assertEqual("trigger:front:n2", generated_ability_id(**trigger, node_id="front:n2:active-zone:hand"))

    def test_p1_10_quakebringer_compiles_all_three_nodes_exact_with_extended_registry(self):
        record = self.db.lookup("Quakebringer", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 4)
        self.assertEqual(face.nodes[0].template_id, "static-life-gain-prohibition-opponent-v1")
        self.assertEqual(face.nodes[3].template_id, "fixed-public-cast-lifecycle-v1")
        self.assertEqual([1, 2, 2, 3], [node.span.line for node in face.nodes])
        self.assertEqual(face.nodes[1].span, face.nodes[2].span)
        self.assertFalse(face.residuals)
        for zone, node in zip(("battlefield", "graveyard"), face.nodes[1:3], strict=True):
            self.assertEqual(node.template_id, QUAKE_TEMPLATE)
            self.assertTrue(node.lowerable and node.exact)
            self.assertEqual((node.event, node.active_zone), ("step.begin", zone))
            self.assertIn(QUAKE_CAP, node.capability_dependencies)
            self.assertEqual(node.effects, ({"op": "damage_each_opponent", "source": "$source", "amount": 2},))

    def test_p1_10_quakebringer_untrusted_registry_retains_dependency_residual(self):
        record = self.db.lookup("Quakebringer", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=_registry_without(QUAKE_CAP),
            capability_profile="commander_review",
        )
        trigger = compiled.faces[0].nodes[1]
        self.assertFalse(trigger.lowerable)
        self.assertFalse(compiled.faces[0].nodes[2].lowerable)
        self.assertFalse(trigger.exact)
        self.assertEqual(len(trigger.residual_ids), 1)
        residual = next(r for r in compiled.faces[0].residuals if r.residual_id == trigger.residual_ids[0])
        self.assertEqual(residual.kind, "dependency_contract")
        self.assertIn(f"capability:missing:{QUAKE_CAP}", residual.blockers)

    # --- Quakebringer (#150) rules tests ---

    def test_p1_10_quakebringer_battlefield_triggers_without_giant_subtype(self):
        state = _make_state()
        qb = _make_card("qb1", zone="battlefield", controller="A", owner="A", type_line="Creature — Human", subtypes=("Human",))
        state.battlefield["qb1"] = qb
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(state, qb, "B"))

    def test_p1_10_quakebringer_graveyard_with_giant_triggers_on_owners_upkeep(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="B", owner="A")
        giant = _make_card("g1", zone="battlefield", controller="A", owner="A", type_line="Creature — Giant")
        state.battlefield["g1"] = giant
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(state, qb, "B"))

    def test_p1_10_quakebringer_graveyard_without_giant_does_not_trigger(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="A", owner="A")
        opp_giant = _make_card("g2", zone="battlefield", controller="B", owner="B", type_line="Creature — Giant")
        state.battlefield["g2"] = opp_giant
        self.assertFalse(should_trigger_quakebringer(state, qb, "A"))
        for zone in ("hand", "library", "exile", "stack"):
            other = _make_card("qb_z", zone=zone, controller="A", owner="A")
            self.assertFalse(should_trigger_quakebringer(state, other, "A"))

    def test_p1_10_quakebringer_deals_two_to_each_living_opponent(self):
        state = _make_state()
        state.players["C"].eliminated = True
        qb = _make_card("qb1", zone="battlefield", controller="A", owner="A")
        dealt = execute_quakebringer_damage(state, qb, controller="A", amount=DAMAGE_AMOUNT)
        self.assertEqual(dealt, {"B": 2, "D": 2})
        self.assertEqual(state.players["A"].life, 40)
        self.assertEqual(state.players["B"].life, 38)
        self.assertEqual(state.players["C"].life, 40)
        self.assertEqual(state.players["D"].life, 38)

    def test_p1_10_quakebringer_resolves_after_leaving_zone_lki(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="A", owner="A")
        giant = _make_card("g1", zone="battlefield", controller="A", owner="A", type_line="Creature — Giant")
        state.battlefield["g1"] = giant
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        # Move Quakebringer to exile and remove the Giant after trigger was placed on stack
        qb.zone = "exile"
        state.battlefield.clear()
        dealt = execute_quakebringer_damage(state, qb, controller="A")
        self.assertEqual(dealt, {"B": 2, "C": 2, "D": 2})
        self.assertEqual(state.players["B"].life, 38)

    # --- Floating Shield (#110) compiler tests ---

    def test_p1_10_floating_shield_compiles_all_four_nodes_exact_with_extended_registry(self):
        record = self.db.lookup("Floating Shield", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 4)
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(face.nodes[1].template_id, "intrinsic-entry-designation-v1")
        self.assertEqual(face.nodes[2].template_id, "continuous-attached-source-chosen-color-protection-v1")
        act = face.nodes[3]
        self.assertEqual(act.template_id, SHIELD_TEMPLATE)
        self.assertTrue(act.lowerable)
        self.assertEqual("grant_keyword_until_end_of_turn", act.effects[0]["op"])
        self.assertTrue(act.exact)
        self.assertEqual(act.active_zone, "battlefield")
        self.assertEqual(act.event, "activate")
        self.assertTrue(act.cost.get("sacrifice_source"))
        self.assertIn(SHIELD_CAP, act.capability_dependencies)
        self.assertEqual(act.residual_ids, ())
        self.assertEqual(act.target_schema["types_any"], ["creature"])

    def test_p1_10_floating_shield_untrusted_registry_retains_dependency_residual(self):
        record = self.db.lookup("Floating Shield", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=_registry_without(SHIELD_CAP),
            capability_profile="commander_review",
        )
        act = compiled.faces[0].nodes[3]
        self.assertFalse(act.lowerable)
        self.assertFalse(act.exact)
        self.assertEqual(len(act.residual_ids), 1)
        residual = next(r for r in compiled.faces[0].residuals if r.residual_id == act.residual_ids[0])
        self.assertEqual(residual.kind, "dependency_contract")
        self.assertIn(f"capability:missing:{SHIELD_CAP}", residual.blockers)

    # --- Floating Shield (#110) rules tests ---

    def test_p1_10_floating_shield_lki_builds_layer6_eot_protection_without_aura_exemption(self):
        source = _make_card(
            "fs1",
            zone="graveyard",
            type_line="Enchantment — Aura",
            designations={"chosen_color": "R"},
        )
        target = _make_card("c1", zone="battlefield", card_types=("Creature",))
        color = capture_chosen_color_lki(source)
        self.assertEqual(color, "R")
        # Also verify fallback from last_known_information mapping
        lki_only = _make_card("fs2", zone="exile", last_known_information={"chosen_color": "B"})
        self.assertEqual(capture_chosen_color_lki(lki_only), "B")
        self.assertEqual(capture_chosen_color_lki({"chosen_color": "G"}), "G")

        eff = build_temporary_color_protection_effect(
            source_object_id="fs1",
            target_card=target,
            color=color,
            timestamp=10,
        )
        self.assertEqual(eff.layer, Layer.ABILITY)
        self.assertEqual(eff.sublayer, "6")
        self.assertEqual(eff.origin, ContinuousEffectOrigin.RESOLUTION)
        self.assertEqual(eff.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(eff.locked_objects[0].object_id, "c1")
        frag_op = next(op for op in eff.operations if op.op == "add_ability_fragment")
        self.assertEqual(frag_op.value["kind"], "protection")
        self.assertEqual(frag_op.value["value"]["quality_kind"], "color")
        self.assertEqual(frag_op.value["value"]["quality"], "R")
        self.assertNotIn("exempt_aura_incarnation", frag_op.value["value"])

    def test_p1_10_floating_shield_rejects_missing_or_invalid_lki_color(self):
        with self.assertRaises(ValueError):
            capture_chosen_color_lki(_make_card("fs_empty", zone="graveyard"))
        with self.assertRaises(ValueError):
            capture_chosen_color_lki({"chosen_color": "PURPLE"})

    def test_p1_10_floating_shield_effect_fizzles_when_target_leaves_battlefield(self):
        state = _make_state()
        missing = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="gone",
            lki_chosen_color="W",
        )
        self.assertIsNone(missing)
        self.assertEqual(state.continuous_effects, [])

        artifact = _make_card("art1", zone="battlefield", card_types=("Artifact",))
        state.battlefield["art1"] = artifact
        not_creature = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="art1",
            lki_chosen_color="W",
        )
        self.assertIsNone(not_creature)
        self.assertEqual(state.continuous_effects, [])

    def test_p1_10_floating_shield_cleanup_clears_eot_protection(self):
        state = _make_state()
        creature = _make_card("c1", zone="battlefield", card_types=("Creature",))
        state.battlefield["c1"] = creature
        eff = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="c1",
            lki_chosen_color="U",
        )
        self.assertIsNotNone(eff)
        self.assertEqual(len(state.continuous_effects), 1)
        removed = clear_end_of_turn_protection_effects(state)
        self.assertEqual(removed, 1)
        self.assertEqual(state.continuous_effects, [])

    # --- Live CommanderSession tests ---

    def _actions(self, game, seat="A"):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def _shield_specs(self, game, creature):
        data = game.engine._effective_card_data(game.state.cards[creature.object_id])
        return tuple(protection_specs(ability_fragment_from_dict(raw) for raw in data.get("ability_fragments", ())))

    def _cast_shield(self, game, aura, creature, color, *, challenge=False):
        self.cast(game, "A", aura, [creature.ref])
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        self.assertEqual("stack", game.state.cards[aura.object_id].zone)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(set("WUBRG"), {entry["id"].rsplit(":", 1)[1] for entry in options})
        choice = next(entry["id"] for entry in options if entry["id"].endswith(":" + color))
        command = {"action_id": "choose", "choices": {"replacement": choice}}
        if challenge:
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "choices": {"replacement": choice[:-1] + "C"}},
            )
        accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[aura.object_id]
        self.assertEqual(("battlefield", creature.object_id, color),
                         (current.zone, current.attached_to, current.annotations["chosen_color"]))
        return current

    def _sacrifice_shield(self, game, aura, target, *, invalid=None):
        current = game.state.cards[aura.object_id]
        action, = (row for row in self._actions(game) if row["id"].startswith(f"activate:{current.ref}:"))
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        command = {"action_id": action["id"], "targets": [target.ref], "pay": "auto"}
        if invalid:
            self.assertNotIn(invalid.ref, action["target_schema"]["legal_refs"])
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": [invalid.ref]})
            self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        item, = game.state.stack
        self.assertEqual(("activated_ability", "A", [target.ref]), (item.kind, item.controller, item.targets))

    def test_shield_cast_choose_and_retain_white_aura(self):
        game = self.session(7021601)
        body = self.add(game.engine, "Grizzly Bears", seat="B")
        aura = self.add(game.engine, "Floating Shield", zone="hand")
        land = self.add(game.engine, "Plains", seat="B")
        white = self.add(game.engine, "Swords to Plowshares", zone="hand")
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        self.assert_closed(game, aura)
        self.prepare(game, mana={"W": 3, "C": 4})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        offered = self.action(game, "A", aura)
        self.assertIn(body.ref, offered["target_schema"]["legal_refs"])
        self.assertNotIn(land.ref, offered["target_schema"]["legal_refs"])
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": offered["id"], "targets": [land.ref], "pay": "auto"},
        )
        current = self._cast_shield(game, aura, body, "W", challenge=True)
        first = current.logical_object_id
        spec, = self._shield_specs(game, body)
        self.assertEqual(("W", first), (spec.quality, spec.exempt_aura_incarnation))
        self.priority(game, "A")
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "cast:" + white.ref, "targets": [body.ref], "pay": "auto"},
        )
        self.cast(game, "B", bounce, [current.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._shield_specs(game, body))
        second = self._cast_shield(game, aura, body, "R")
        self.assertNotEqual(first, second.logical_object_id)
        self.assertEqual("R", self._shield_specs(game, body)[0].quality)
        self.cast(game, "A", white, [body.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[body.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.replay(game)

    def test_shield_sacrifice_protects_opposing_creature_until_cleanup(self):
        game = self.session(7021602)
        body = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
        aura = self.add(game.engine, "Floating Shield", zone="hand")
        sweep = self.add(game.engine, "Pyroclasm", zone="hand")
        self.prepare(game, mana={"W": 1, "R": 1, "C": 3})
        self.checkpoint(game)
        current = self._cast_shield(game, aura, body, "R")
        self.assertEqual("R", self._shield_specs(game, body)[0].quality)
        self._sacrifice_shield(game, current, other)
        self.assertFalse(self._shield_specs(game, body))
        self.assertFalse(self._shield_specs(game, other))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        spec, = self._shield_specs(game, other)
        self.assertEqual("R", spec.quality)
        self.assertIsNone(spec.exempt_aura_incarnation)
        self.cast(game, "A", sweep)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
        protected = game.state.cards[other.object_id]
        self.assertEqual(("battlefield", 0), (protected.zone, protected.marked_damage))
        self.until(game, lambda session: session.state.active_player == "B" and session.state.step == "upkeep")
        self.assertFalse(self._shield_specs(game, other))
        self.replay(game)

    def test_shield_rejects_illegal_target_and_fizzles_after_departure(self):
        for index, activating in enumerate((False, True)):
            with self.subTest(activating=activating):
                game = self.session(7021603 + index)
                body = self.add(game.engine, "Grizzly Bears")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="departing")
                land = self.add(game.engine, "Plains", seat="B")
                aura = self.add(game.engine, "Floating Shield", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.prepare(game, mana={"W": 1, "C": 2})
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                if activating:
                    self._cast_shield(game, aura, body, "G")
                    self._sacrifice_shield(game, aura, target, invalid=land)
                else:
                    self.cast(game, "A", aura, [target.ref])
                self.cast(game, "B", bounce, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                self.assertFalse(self._shield_specs(game, body))
                self.assertFalse(any(op.op == "add_ability_fragment" for effect in game.state.continuous_effects
                                     for op in effect.operations))
                self.replay(game)

    def test_quakebringer_stops_only_future_opponent_life_gain(self):
        game = self.session(6031501)
        source = self.add(game.engine, "Quakebringer", zone="hand")
        gains = [self.add(game.engine, "Whitesun's Passage", seat=seat, zone="hand", ref=f"gain-{index}")
                 for index, seat in enumerate("BBCAB")]
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 2, "C": 4, "W": 1})
        game.state.players["B"].mana_pool.update({"W": 3, "C": 3, "U": 1})
        game.state.players["C"].mana_pool.update({"W": 1, "C": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.cast(game, "B", gains[0])
        self.resolve_top(game)
        self.assertEqual(45, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual(45, game.state.players["B"].life)
        for seat, spell in zip("BCA", gains[1:4], strict=True):
            self.cast(game, seat, spell)
            self.assertIsNone(self.resolve(game))
        self.assertEqual([45, 45, 40, 40], [game.state.players[s].life for s in "ABCD"])
        self.cast(game, "B", bounce, [game.state.cards[source.object_id].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.cast(game, "B", gains[4])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(50, game.state.players["B"].life)
        self.replay(game)

    def _assert_upkeep_damage(self, game, source):
        item, = game.state.stack
        self.assertEqual(("triggered_ability", "A", source.object_id),
                         (item.kind, item.controller, item.source_object_id))
        self.assertEqual([40] * 4, [game.state.players[s].life for s in "ABCD"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game)

    def test_quakebringer_battlefield_upkeep_without_giant(self):
        from quorune.continuous_effect_model import ContinuousOperation
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

        game = self.session(6031502)
        source = self.add(game.engine, "Quakebringer")
        self.add(game.engine, "Quakebringer", seat="B", ref="other-controller")
        self.add(game.engine, "Quakebringer", zone="exile", ref="exiled")
        # A prior type-changing effect leaves the printed abilities intact.
        create_resolution_continuous_effect(
            game.engine, source=ResolutionEffectSource("change-type"), targets=(source,),
            layer=Layer.TYPE, sublayer="4", operations=(ContinuousOperation("set_creature_subtype", "wizard"),),
            expires_on_next_turn_of="B",
        )
        self.enter_owner_upkeep(game)
        data = game.engine._effective_card_data(game.state.cards[source.object_id])
        self.assertEqual({"wizard"}, set(game.engine._type_parts(data["type_line"])[1]))
        self._assert_upkeep_damage(game, source)

    def test_quakebringer_graveyard_requires_giant_only_at_trigger_time(self):
        for index, controller in enumerate(("B", "A")):
            with self.subTest(giant_controller=controller):
                game = self.session(6031503 + index)
                source = self.add(game.engine, "Quakebringer", zone="graveyard")
                self.add(game.engine, "Quakebringer", seat="B", zone="graveyard", ref="opponent-graveyard")
                giant = self.add(game.engine, "Hill Giant", seat=controller)
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self.enter_owner_upkeep(game)
                if controller == "B":
                    self.assertFalse(game.state.stack)
                    self.assertEqual([40] * 4, [game.state.players[s].life for s in "ABCD"])
                    self.replay(game)
                    continue
                self.assertEqual(1, len(game.state.stack))
                self.cast(game, "B", bounce, [giant.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[giant.object_id].zone)
                self._assert_upkeep_damage(game, source)

    def test_quakebringer_graveyard_ignores_held_giant_until_it_phases_in(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity

        game = self.session(6031506)
        source = self.add(game.engine, "Quakebringer", zone="graveyard")
        giant = self.add(game.engine, "Hill Giant")
        hold = self.add(game.engine, "Oubliette", zone="hand")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        warps = [self.add(game.engine, "Time Warp", zone="hand", ref=f"warp-{i}") for i in range(2)]
        for i in range(2):
            self.add(game.engine, "Plains", seat="B", ref=f"phase-land-{i}")
        for card in (source, hold, remove, warps[0]):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"B": 2, "C": 7, "U": 4})
        self.checkpoint(game)
        original = giant.logical_object_id
        self.cast_for(game, "A", hold, reserve={"U": 4, "C": 6})
        self.resolve_top(game)
        self.target(game, "A", [giant.ref])
        self.assertIsNone(self.resolve(game))
        enchantment = game.state.cards[hold.object_id]
        self.assertEqual(ContinuousObjectIdentity(hold.object_id, enchantment.logical_object_id),
                         game.state.cards[giant.object_id].phasing_record.battlefield_departure_hold)
        # Observe two consecutive owner upkeeps without resetting the turn or the phase record.
        for warp in warps:
            self.cast(game, "A", warp, ["A"])
            self.assertIsNone(self.resolve(game))
        self.finish_turn(game)
        self.assertEqual(("A", "upkeep"), (game.state.active_player, game.state.step))
        held = game.state.cards[giant.object_id]
        self.assertIn(giant.object_id, game.state.players["A"].zones["battlefield"])
        self.assertEqual(("battlefield", True, original), (held.zone, held.phased_out, held.logical_object_id))
        self.assertFalse(game.state.stack)
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        game = self.replay(game, load=True)
        self.cast(game, "B", remove, [game.state.cards[hold.object_id].ref])
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[giant.object_id]
        self.assertEqual("graveyard", game.state.cards[hold.object_id].zone)
        self.assertEqual((False, True, original), (returned.phased_out, returned.tapped, returned.logical_object_id))
        self.assertIsNone(returned.phasing_record)
        self.assertFalse(game.state.stack)
        self.finish_turn(game)
        self.assertEqual(("A", "upkeep"), (game.state.active_player, game.state.step))
        self.assertFalse(game.state.cards[giant.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self._assert_upkeep_damage(game, source)

    def test_quakebringer_foretell_private_special_action_and_cast_timing(self):
        game = self.session(70214315)
        source = self.add(game.engine, "Quakebringer", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.prepare(game, mana={"G": 1, "R": 2, "C": 5})
        self.checkpoint(game)
        self.cast(game, "A", creature)
        stage, = (row for row in self._actions(game) if row.get("action") == "stage_cast_lifecycle"
                  and row.get("card") == source.ref)
        stack_ref = game.state.stack[-1].ref
        command = {"action_id": stage["id"], "pay": "auto", "reserve": {"R": 2, "C": 2}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        accepted_action(self, game.act, "pilot:A", command)
        card = game.state.cards[source.object_id]
        self.assertEqual(("exile", True, ["A"]), (card.zone, card.face_down, card.known_to))
        self.assertEqual([stack_ref], [item.ref for item in game.state.stack])
        self.assertEqual("A", game.state.priority_player)
        self.assertEqual(4, sum(game.state.players["A"].mana_pool.values()))
        self.assertIn("Quakebringer", json.dumps(game.packet("pilot:A", full=True)))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn("Quakebringer", json.dumps(game.packet(viewer, full=True)))
        self.assertIsNone(self.resolve(game))
        cast_id = "cast:" + card.ref
        self.assertNotIn(cast_id, {row["id"] for row in self._actions(game)})
        cast = {"action_id": cast_id, "cost_option": "foretell", "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", cast)
        game = self.replay(game, load=True)
        advance_fixture_turn(game.engine)
        self.prepare(game, active="B", actor="A", mana={"R": 2, "C": 2})
        self.assertNotIn(cast_id, {row["id"] for row in self._actions(game)})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", cast)
        advance_fixture_turn(game.engine)
        self.prepare(game, mana={"R": 2, "C": 2})
        self.checkpoint(game)
        offer = self.action(game, "A", game.state.cards[source.object_id])
        self.assertEqual({"foretell"}, {option["id"] for option in offer["cost_options"]})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**cast, "cost_option": "normal"})
        accepted_action(self, game.act, "pilot:A", {**cast, "action_id": offer["id"]})
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", False), (current.zone, current.face_down))
        self.replay(game)

    def _new_session(self, seed: int):
        game = self.session(seed)
        return game.engine

    def test_p1_10_quakebringer_live_commander_session_upkeep_damage(self):
        engine = self._new_session(15001)
        qb = self._place_card(engine, "Quakebringer", seat="A", zone="battlefield", ref="QB:A1")
        self.assertTrue(should_trigger_quakebringer(engine.state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(engine.state, qb, "B"))
        before_b = engine.state.players["B"].life
        before_c = engine.state.players["C"].life
        before_d = engine.state.players["D"].life
        dealt = execute_quakebringer_damage(engine.state, qb, controller="A")
        self.assertEqual(dealt, {"B": 2, "C": 2, "D": 2})
        self.assertEqual(engine.state.players["B"].life, before_b - 2)
        self.assertEqual(engine.state.players["C"].life, before_c - 2)
        self.assertEqual(engine.state.players["D"].life, before_d - 2)

    def test_p1_10_quakebringer_live_commander_session_determinism(self):
        engine = self._new_session(15002)
        qb = self._place_card(engine, "Quakebringer", seat="A", zone="battlefield", ref="QB:D1")
        baseline = engine.state.transaction_snapshot()
        before_hash = authoritative_state_hash(baseline)
        hashes = []
        for _ in range(2):
            engine.state = baseline.transaction_snapshot()
            execute_quakebringer_damage(engine.state, qb, controller="A")
            hashes.append(authoritative_state_hash(engine.state))
        self.assertNotEqual(before_hash, hashes[0])
        self.assertEqual(hashes[0], hashes[1])

    def test_p1_10_floating_shield_live_commander_session_protects_target_creature(self):
        engine = self._new_session(11001)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:A1")
        creature = self._place_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="IS:A1")
        shield.annotations["chosen_color"] = "B"
        lki_color = capture_chosen_color_lki(shield)
        # Simulate sacrifice: remove from battlefield before resolution
        engine.state.players["A"].zones["battlefield"].remove(shield.object_id)
        shield.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(shield.object_id)
        state_view = SimpleNamespace(
            battlefield={creature.object_id: _make_card(creature.object_id, zone="battlefield", card_types=("Creature",))},
            continuous_effects=[],
            timestamp_seq=1,
        )
        eff = execute_floating_shield_protection(
            state_view,
            source_object_id=shield.object_id,
            target_id=creature.object_id,
            lki_chosen_color=lki_color,
        )
        self.assertIsNotNone(eff)
        self.assertEqual(eff.locked_objects[0].object_id, creature.object_id)
        self.assertEqual(eff.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(clear_end_of_turn_protection_effects(state_view), 1)

    def test_p1_10_floating_shield_live_commander_session_can_target_opponent_creature(self):
        engine = self._new_session(11002)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:A2")
        opp_creature = self._place_card(engine, "Isamaru, Hound of Konda", seat="C", zone="battlefield", ref="IS:C2")
        shield.annotations["chosen_color"] = "G"
        lki_color = capture_chosen_color_lki(shield)
        state_view = SimpleNamespace(
            battlefield={opp_creature.object_id: _make_card(opp_creature.object_id, zone="battlefield", controller="C", owner="C", card_types=("Creature",))},
            continuous_effects=[],
            timestamp_seq=1,
        )
        eff = execute_floating_shield_protection(
            state_view,
            source_object_id=shield.object_id,
            target_id=opp_creature.object_id,
            lki_chosen_color=lki_color,
        )
        self.assertIsNotNone(eff)
        self.assertEqual(eff.locked_objects[0].object_id, opp_creature.object_id)

    def test_p1_10_floating_shield_live_commander_session_determinism(self):
        engine = self._new_session(11003)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:D1")
        shield.annotations["chosen_color"] = "W"
        baseline = engine.state.transaction_snapshot()
        h1 = authoritative_state_hash(baseline)
        h2 = authoritative_state_hash(baseline.transaction_snapshot())
        self.assertEqual(h1, h2)
        self.assertEqual(capture_chosen_color_lki(shield), "W")


if __name__ == "__main__":
    unittest.main()
