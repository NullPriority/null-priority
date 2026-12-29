"""Focused tests for Early Card Batch 1 (F4) shared-owner additions."""
from __future__ import annotations

import scenario_protocol_fixture as scenario
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.crew_nodes import self_vehicle_animation_template
from quorune.declaration_restrictions import parse_declaration_restriction_line
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.crew_capability_shapes import (
    SELF_VEHICLE_ANIMATION_MECHANIC,
    is_closed_vehicle_animation_program,
    self_vehicle_animation_effect,
    self_vehicle_animation_node_capabilities,
)
from common import packet_without_decision_capability, resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


class Batch1F4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_security_bypass_compiles_exact_and_reuses_attached_evasion(self) -> None:
        canonical = parse_declaration_restriction_line(
            "Enchanted creature can't be blocked as long as it's attacking alone."
        )
        inverted = parse_declaration_restriction_line(
            "As long as enchanted creature is attacking alone, it can't be blocked."
        )
        self.assertTrue(canonical.exact)
        self.assertTrue(inverted.exact)
        self.assertEqual(canonical.template, inverted.template)
        self.assertEqual(inverted.template.template_id, "attached-attacking-alone-evasion-v1")

        # Negative: different combat condition must not match.
        other = parse_declaration_restriction_line(
            "As long as enchanted creature is attacking with another creature, it can't be blocked."
        )
        self.assertFalse(other.exact)

        record = self.db.lookup("Security Bypass")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 4)
        self.assertEqual(
            [p.provenance.get("template_id") for p in programs],
            [
                "printed-keyword-list-v1",
                "attached-attacking-alone-evasion-v1",
                "continuous-attached-fixed-characteristics-granted-ability-v1",
                "fixed-typed-effect-source-combat-damage-player-trigger-v1",
            ],
        )

    def test_self_vehicle_animation_template_and_capabilities(self) -> None:
        parsed = self_vehicle_animation_template(
            "This Vehicle becomes an artifact creature until end of turn."
        )
        self.assertIsNotNone(parsed)
        template_id, effects, target_schema, mechanics = parsed
        self.assertEqual(template_id, "self-vehicle-animation-v1")
        self.assertEqual(effects, (self_vehicle_animation_effect(),))
        self.assertIsNone(target_schema)
        self.assertIn(SELF_VEHICLE_ANIMATION_MECHANIC, mechanics)

        # Negative phrasings must not match self-Vehicle animation.
        self.assertIsNone(
            self_vehicle_animation_template("Target Vehicle becomes an artifact creature until end of turn.")
        )
        self.assertIsNone(
            self_vehicle_animation_template("This creature becomes an artifact creature until end of turn.")
        )

        # Shape validation rejects unexpected target_schema or altered effects.
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics,
            ),
            ("continuous.resolution.fixed_characteristics_until_end_of_turn",),
        )
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=effects, target_schema={"count": 1}, mechanic_ids=mechanics,
            ),
            (),
        )
        self.assertEqual(
            self_vehicle_animation_node_capabilities(
                effects=({"op": "add_types_until_end_of_turn", "card": "$target.0", "types": ["Artifact", "Creature"]},),
                target_schema=None,
                mechanic_ids=mechanics,
            ),
            (),
        )

    def test_bespoke_battlewagon_compiles_exact_and_closes_program(self) -> None:
        record = self.db.lookup("Bespoke Battlewagon")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())
        programs = generated_programs(self.db, record, capability_registry=self.registry)
        self.assertEqual(len(programs), 5)
        self.assertEqual(
            [p.provenance.get("template_id") for p in programs],
            [
                "place-fixed-player-counter-controller-v1",
                "tap-target-creature-v3",
                "draw-controller-v1",
                "self-vehicle-animation-v1",
                "ordinary-crew-activation-v1",
            ],
        )
        animation_program = programs[3]
        self.assertTrue(is_closed_vehicle_animation_program(animation_program))
        self.assertEqual(
            set(animation_program.capability_dependencies),
            {
                "activation.energy.fixed_payment",
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
            },
        )

    def test_global_subtype_attack_prohibition_matches_combat_calligrapher(self) -> None:
        parsed = parse_declaration_restriction_line(
            "Inklings can't attack you or planeswalkers you control."
        )
        self.assertTrue(parsed.exact)
        self.assertEqual(parsed.template.template_id, "global-source-controller-attack-v1")
        self.assertEqual(parsed.template.scope, "global")
        self.assertEqual(parsed.template.option_relation, "source_controller")
        self.assertTrue(parsed.template.includes_planeswalkers)
        self.assertEqual(parsed.template.subject.subtypes_any, ("Inkling",))

        # Generic plural creature subtype works without planeswalkers clause.
        goblins = parse_declaration_restriction_line("Goblins can't attack you.")
        self.assertTrue(goblins.exact)
        self.assertFalse(goblins.template.includes_planeswalkers)
        self.assertEqual(goblins.template.subject.subtypes_any, ("Goblin",))

        # Negative: non-creature-type nouns and extra filters must fail closed.
        for rejected in (
            "Artifacts can't attack you.",
            "Planeswalkers can't attack you.",
            "Potatoes can't attack you.",
            "Inklings with flying can't attack you.",
        ):
            with self.subTest(line=rejected):
                self.assertFalse(parse_declaration_restriction_line(rejected).exact)

        # Combat Calligrapher now compiles exact with both static and trigger capabilities promoted.
        record = self.db.lookup("Combat Calligrapher")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static_nodes = [n for n in ir.faces[0].nodes if n.kind == "static_ability"]
        self.assertEqual(len(static_nodes), 1)
        self.assertTrue(static_nodes[0].exact)
        self.assertEqual(static_nodes[0].template_id, "global-source-controller-attack-v1")
        self.assertEqual(ir.status, "exact", ir.faces[0].residuals)
        self.assertEqual(len(ir.faces[0].residuals), 0)
        self.assertIn("token.creation.attacker_declared_defender", ir.faces[0].nodes[2].capability_dependencies)

    def test_self_entry_equipment_attachment_pronoun_matches_cloud(self) -> None:
        from quorune.compiler.source_self_effect_templates import normalized_source_result_body

        self.assertEqual(
            normalized_source_result_body("attach up to one target Equipment you control to it."),
            "attach up to one target Equipment you control to this creature.",
        )
        self.assertEqual(
            normalized_source_result_body("Attach target Equipment an opponent controls to him."),
            "Attach target Equipment an opponent controls to this creature.",
        )
        # Negative: must not rewrite new-object or unrelated attach clauses.
        self.assertIsNone(normalized_source_result_body("Attach target Aura you control to it."))
        self.assertIsNone(normalized_source_result_body("Attach it to target creature you control."))

        record = self.db.lookup("Cloud, Ex-SOLDIER")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        etb_node = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability" and "enters" in n.text)
        self.assertTrue(etb_node.exact)
        self.assertEqual(etb_node.template_id, "fixed-targeted-equipment-attachment-v1")
        self.assertEqual(etb_node.effects[0]["target"], "$source.zone_object")
        self.assertEqual(etb_node.effects[0]["source"], "$target_group.target_0")
        self.assertIn("attachment.action.targeted_equipment", etb_node.capability_dependencies)
        # Cloud, Ex-SOLDIER's attack trigger is now promoted exact as well.
        self.assertEqual(ir.status, "exact", ir.faces[0].residuals)
        self.assertEqual(len(ir.faces[0].residuals), 0)

    def test_barret_wallace_compiler_and_runtime_binding(self) -> None:
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.attack_transition_model import (
            AttackRecipient, AttackRecipientKind, AttackTransitionAssignment,
            AttackTransitionEvent, AttackTransitionParticipant,
        )
        from quorune.rules import defending_equipped_damage as eq_dmg
        from quorune.rules.combat_defending_players import combat_defending_player_runtime_dependencies

        record = self.db.lookup("Barret Wallace")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        trig = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertEqual(trig.template_id, "fixed-typed-effect-source-attacks-trigger-v1")
        self.assertEqual(trig.effects, (eq_dmg.effect(),))
        self.assertEqual(
            set(trig.capability_dependencies),
            {
                eq_dmg.CAPABILITY,
                "damage.amount.positive",
                "damage.result.player_life",
                "damage.source.stack_current_or_lki",
                "state_query.permanent.public_state_predicate",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_self_attack",
                "trigger.placement.apnap",
            },
        )
        # Negative phrasing: must not match Barret Wallace's equipped-creature owner.
        mutated = replace(record, oracle_text=record.oracle_text.replace("equipped creatures", "creatures"))
        mut_ir = compile_oracle_card(mutated, capability_registry=self.registry)
        self.assertFalse(any(eq_dmg.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Fail-closed program dependency checks.
        program = SimpleNamespace(
            event="creature.attacks", active_zone="battlefield",
            event_condition=eq_dmg.SOURCE_ATTACK, cost_schema=None,
            effects=(eq_dmg.effect(),), target_schema=None, handlers=(),
            coverage=("cr-120-damage",), capability_dependencies=(eq_dmg.CAPABILITY,),
        )
        self.assertIn(eq_dmg.CAPABILITY, combat_defending_player_runtime_dependencies(program))
        for overrides in (
            {"event": "permanent.enter.self"},
            {"target_schema": {"count": 1}},
            {"effects": ({**eq_dmg.effect(), eq_dmg.FIELD: True},)},
            {"event_condition": None},
        ):
            bad = SimpleNamespace(**{**program.__dict__, **overrides})
            with self.assertRaises(ValueError):
                eq_dmg.runtime_dependencies(bad)

        # Behavioral bind_damage checks: live count, zero count, departed defender, tampered context.
        attacker = AttackTransitionParticipant(
            object_id="obj-barret", logical_object_id="log-barret", reference="barret-1",
            controller="A", is_creature=True,
        )
        recipient = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B", None)
        assignment = AttackTransitionAssignment("obj-barret", recipient)
        transition = AttackTransitionEvent.create(
            turn_sequence=1, priority_epoch=1, active_player="A",
            participants=(attacker,), assignments=(assignment,),
        )
        context = {
            "event": "creature.attacks", "event_id": transition.transition_id, "currently_resolving": True,
            "card": "barret-1", "controller": "A", "defender": "B", "defending_player": "B",
            "attack_transition": transition.to_dict(),
        }
        item = SimpleNamespace(
            kind="triggered_ability", semantic_key="sem-barret", source_object_id="obj-barret",
            controller="A", context=context,
        )

        def make_host(cards, *, active_seats=("A", "B", "C"), combat_target="B"):
            combat = SimpleNamespace(attackers={"obj-barret": combat_target} if combat_target else {})
            state = SimpleNamespace(
                cards={c.object_id: c for c in cards}, phase="combat", turn_sequence=1, combat=combat,
            )
            return SimpleNamespace(
                state=state, active_seats=set(active_seats),
                semantics={"sem-barret": program},
                semantic_program_is_current_trusted=lambda p: p is program,
                _defending_player_for_attacker=lambda oid, target: "C" if target == "walker-c" else target,
                _public_object_query_result=lambda c: c.query_result,
            )

        def make_card(oid, zone, controller, types, *, equipped=False, phased_out=False, lid="log"):
            qr = SimpleNamespace(
                zone=zone, controller=controller, types=frozenset(types), subtypes=frozenset(),
                supertypes=frozenset(), colors=frozenset(), keywords=frozenset(),
                tapped=False, attacking=False, blocking=False, enchanted=False,
                equipped=equipped, modified=equipped, token=False, commander=False,
                power=4, toughness=4, mana_value=3, name=oid, owner=controller,
                battle_protector=None, attachment_target_ref=None, attachments=(),
                phased_out=phased_out, facedown=False, face_down=False,
                counters={}, entered_this_turn=False, monstrous_value=None,
                card_type_count=len(types),
            )
            return SimpleNamespace(
                object_id=oid, zone=zone, controller=controller, phased_out=phased_out,
                logical_object_id=lid, query_result=qr,
            )

        barret = make_card("obj-barret", "battlefield", "A", ("creature",), equipped=True, lid="log-barret")
        other_eq = make_card("obj-eq2", "battlefield", "A", ("creature",), equipped=True)
        unequipped = make_card("obj-plain", "battlefield", "A", ("creature",), equipped=False)
        phased = make_card("obj-phased", "battlefield", "A", ("creature",), equipped=True, phased_out=True)
        opp_eq = make_card("obj-opp", "battlefield", "B", ("creature",), equipped=True)
        host = make_host((barret, other_eq, unequipped, phased, opp_eq))
        self.assertEqual(
            eq_dmg.bind_damage(host, item, eq_dmg.effect()),
            {"op": "damage", "source": "$source", "target": "B", "amount": 2},
        )
        # Live combat redirection to C's planeswalker hits C instead of B.
        redirected = make_host((barret, other_eq), combat_target="walker-c")
        self.assertEqual(
            eq_dmg.bind_damage(redirected, item, eq_dmg.effect()),
            {"op": "damage", "source": "$source", "target": "C", "amount": 2},
        )
        # CR 508.5. The source left combat after an effect reselected C's
        # planeswalker. Count A's surviving equipped creatures, not the attacker.
        from quorune.combat_relationship_state import AttackDeclarationAssignment

        detached = make_host((other_eq, opp_eq), combat_target=None)
        detached.state.players = {"A": object(), "B": object(), "C": object()}
        edge = AttackDeclarationAssignment("obj-barret", "walker-c", "planeswalker", "C", "walker-log")
        last = {"attacker": attacker.logical_object_id, **edge.target_context}
        detached.state.combat.last_attacks = {"obj-barret": last}
        self.assertEqual(
            eq_dmg.bind_damage(detached, item, eq_dmg.effect()),
            {"op": "damage", "source": "$source", "target": "C", "amount": 1},
        )
        for row in (None, {**last, "attacker": "new-incarnation"},
                    {**last, "defending_player": "unknown"}, {**last, "logical_object_id": None}):
            detached.state.combat.last_attacks = {} if row is None else {"obj-barret": row}
            with self.assertRaises(ValueError):
                eq_dmg.bind_damage(detached, item, eq_dmg.effect())
        # Zero equipped creatures still requires a valid live attack.
        bare = make_card("obj-barret", "battlefield", "A", ("creature",), lid="log-barret")
        self.assertIsNone(eq_dmg.bind_damage(make_host((bare, unequipped, opp_eq)), item, eq_dmg.effect()))
        # Departed defender -> None.
        self.assertIsNone(eq_dmg.bind_damage(make_host((barret,), active_seats=("A", "C")), item, eq_dmg.effect()))
        # Tampered transition event_id -> ValueError.
        bad_item = SimpleNamespace(
            kind="triggered_ability", semantic_key="sem-barret", source_object_id="obj-barret",
            controller="A", context={**context, "event_id": "wrong-tx"},
        )
        with self.assertRaises(ValueError):
            eq_dmg.bind_damage(host, bad_item, eq_dmg.effect())

    def test_terra_ravager_compiler_and_runtime_resolution(self) -> None:
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.attack_transition_model import (
            AttackRecipient, AttackRecipientKind, AttackTransitionAssignment,
            AttackTransitionEvent, AttackTransitionParticipant,
        )
        from quorune.rules import defending_land_power_pump as land_pump

        record = self.db.lookup("Terra Ravager")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        trig = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertEqual(trig.template_id, "fixed-typed-effect-source-attacks-trigger-v1")
        self.assertEqual(trig.effects, (land_pump.defending_land_power_pump_instruction(),))
        self.assertEqual(
            set(trig.capability_dependencies),
            {
                land_pump.CAPABILITY,
                "continuous.resolution.fixed_characteristics_until_end_of_turn",
                "state_query.permanent.public_state_predicate",
                "trigger.effect.fixed_event",
                "trigger.event.normalized_self_attack",
                "trigger.placement.apnap",
            },
        )
        # Negative phrasing: creatures instead of lands must not match.
        mutated = replace(record, oracle_text=record.oracle_text.replace("lands defending player", "creatures defending player"))
        mut_ir = compile_oracle_card(mutated, capability_registry=self.registry)
        self.assertFalse(any(land_pump.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Fail-closed program dependency checks.
        program = SimpleNamespace(
            event="creature.attacks", active_zone="battlefield",
            event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
            cost_schema=None, effects=(land_pump.defending_land_power_pump_instruction(),),
            target_schema=None, handlers=(),
            coverage=("cr-611-continuous-effects", CURRENT_ABILITY_FRAGMENT_COVERAGE),
            capability_dependencies=(land_pump.CAPABILITY,),
        )
        self.assertIn(land_pump.CAPABILITY, land_pump.defending_land_power_pump_runtime_dependencies(program))
        for overrides in (
            {"event": "creature.becomes_blocked"},
            {"effects": ({**land_pump.defending_land_power_pump_instruction(), "toughness": 1},)},
            {"target_schema": {"count": 1}},
            {"coverage": ("cr-611-continuous-effects",)},
        ):
            bad = SimpleNamespace(**{**program.__dict__, **overrides})
            with self.assertRaises(ValueError):
                land_pump.defending_land_power_pump_runtime_dependencies(bad)

        attacker = AttackTransitionParticipant(
            object_id="obj-terra", logical_object_id="log-terra", reference="terra-1",
            controller="A", is_creature=True,
        )
        recipient = AttackRecipient(AttackRecipientKind.PLAYER, "B", "B", None)
        transition = AttackTransitionEvent.create(
            turn_sequence=2, priority_epoch=1, active_player="A",
            participants=(attacker,), assignments=(AttackTransitionAssignment("obj-terra", recipient),),
        )
        context = {
            "event": "creature.attacks", "event_id": transition.transition_id, "currently_resolving": True,
            "card": "terra-1", "controller": "A", "defender": "B", "defending_player": "B",
            "source_logical_object_id": "log-terra", "attack_transition": transition.to_dict(),
        }
        item = SimpleNamespace(
            kind="triggered_ability", ref="stack-1", semantic_key="sem-terra",
            source_object_id="obj-terra", controller="A", context=context,
        )
        effect = {
            **land_pump.defending_land_power_pump_instruction(),
            "card": "terra-1",
            "_runtime_source": {
                "stack_ref": "stack-1", "object_id": "obj-terra",
                "logical_object_id": "log-terra", "card_ref": "terra-1",
            },
        }

        def make_obj(oid, zone, controller, types, *, phased_out=False, lid="log"):
            qr = SimpleNamespace(
                zone=zone, controller=controller, types=frozenset(types), subtypes=frozenset(),
                supertypes=frozenset(), colors=frozenset(), keywords=frozenset(),
                tapped=False, attacking=False, blocking=False, enchanted=False,
                equipped=False, modified=False, token=False, commander=False,
                power=0, toughness=4, mana_value=0, name=oid, owner=controller,
                battle_protector=None, attachment_target_ref=None, attachments=(),
                phased_out=phased_out, facedown=False, face_down=False,
                counters={}, entered_this_turn=False, monstrous_value=None,
                card_type_count=len(types),
            )
            return SimpleNamespace(
                object_id=oid, ref=oid, zone=zone, controller=controller, phased_out=phased_out,
                logical_object_id=lid, query_result=qr,
            )

        terra = make_obj("obj-terra", "battlefield", "A", ("creature",), lid="log-terra")
        terra.ref = "terra-1"
        b_land1 = make_obj("land-b1", "battlefield", "B", ("land",))
        b_land2 = make_obj("land-b2", "battlefield", "B", ("land",))
        b_land3 = make_obj("land-b3", "battlefield", "B", ("land",), phased_out=True)
        b_rock = make_obj("rock-b", "battlefield", "B", ("artifact",))
        a_land = make_obj("land-a", "battlefield", "A", ("land",))
        c_land = make_obj("land-c", "battlefield", "C", ("land",))

        def make_host(cards, *, active_seats=("A", "B", "C"), combat_target="B"):
            combat = SimpleNamespace(attackers={"obj-terra": combat_target} if combat_target else {})
            state = SimpleNamespace(
                cards={c.object_id: c for c in cards}, stack=(item,),
                phase="combat", turn_sequence=2, combat=combat,
            )
            return SimpleNamespace(
                state=state, active_seats=set(active_seats),
                semantics={"sem-terra": program},
                semantic_program_is_current_trusted=lambda p: p is program,
                _defending_player_for_attacker=lambda oid, target: "C" if target == "walker-c" else target,
                _public_object_query_result=lambda c: c.query_result,
            )

        host = make_host((terra, b_land1, b_land2, b_land3, b_rock, a_land, c_land))
        self.assertEqual(land_pump.resolve_defending_land_power_pump(host, effect, terra, actor="A"), 2)
        # Redirection uses C's lands (1).
        self.assertEqual(
            land_pump.resolve_defending_land_power_pump(
                make_host((terra, b_land1, b_land2, c_land), combat_target="walker-c"), effect, terra, actor="A",
            ),
            1,
        )
        # Zero lands and departed defender both return 0.
        self.assertEqual(land_pump.resolve_defending_land_power_pump(make_host((terra, b_rock, a_land)), effect, terra, actor="A"), 0)
        self.assertEqual(
            land_pump.resolve_defending_land_power_pump(make_host((terra, b_land1), active_seats=("A", "C")), effect, terra, actor="A"),
            0,
        )
        # Wrong incarnation (blinked logical_object_id) must fail closed.
        blinked = make_obj("obj-terra", "battlefield", "A", ("creature",), lid="log-terra-new")
        blinked.ref = "terra-1"
        with self.assertRaises(ValueError):
            land_pump.resolve_defending_land_power_pump(host, effect, blinked, actor="A")

    def test_combat_calligrapher_trigger_compiler_teams_and_binding(self) -> None:
        from dataclasses import replace
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition
        from quorune.rules import attacker_declared_defender_token as addt
        from quorune.team import TeamLedger
        from quorune.trigger_discovery import _semantic_condition_actual

        record = self.db.lookup("Combat Calligrapher")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static = next(n for n in ir.faces[0].nodes if n.kind == "static_ability")
        self.assertTrue(static.exact)
        self.assertEqual(static.template_id, "global-source-controller-attack-v1")
        trig = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertTrue(trig.exact and trig.lowerable, ir.material_residuals)
        self.assertEqual(trig.template_id, "fixed-typed-effect-direct-player-attack-v1")
        self.assertEqual(trig.event, DIRECT_PLAYER_ATTACK_EVENT)
        self.assertEqual(trig.event_condition, direct_player_attack_condition(addt.VARIANT))
        self.assertEqual(
            set(trig.capability_dependencies),
            {
                addt.CAPABILITY,
                "combat.block.flying",
                "token.creation.fixed_definition",
                "trigger.effect.fixed_event",
                "trigger.event.direct_player_attack",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            },
        )
        self.assertEqual(trig.effects[0]["controller"], "$context.player")
        self.assertTrue(trig.effects[0]["tapped"])
        self.assertEqual(trig.effects[0]["name"], "Inkling Token")
        self.assertEqual(trig.effects[0]["characteristics"]["colors"], ["W", "B"])
        self.assertEqual(trig.effects[0]["characteristics"]["keywords"], ["Flying"])

        # A wire can still fill an unclaimed row without displacing the typed trigger.
        from wire_assertion_support import dispatch_unclaimed_nodes

        legacy = dispatch_unclaimed_nodes(
            ir.faces[0], (2,), registry=self.registry, profile="commander_review",
        ).nodes[2]
        self.assertEqual(legacy.template_id, "combat-calligrapher-inkling-attack-trigger-v1")
        self.assertEqual(
            set(legacy.capability_dependencies),
            {
                addt.CAPABILITY,
                "token.creation.combat_calligrapher_inkling_attack",
                "trigger.event.normalized_public_action",
                "trigger.placement.apnap",
            },
        )
        self.assertEqual(legacy.effects[0]["controller"], "$context.player")
        self.assertTrue(legacy.effects[0]["tapped"])
        self.assertEqual(legacy.effects[0]["name"], "Inkling")
        self.assertEqual(legacy.effects[0]["characteristics"]["colors"], ["W", "B"])

        # Negative compiler mutations must not match Combat Calligrapher's trigger owner.
        for old, new in (
            ("a tapped 2/1", "a 2/1"),
            ("one of your opponents", "you"),
            ("that attacking player creates", "you create"),
        ):
            with self.subTest(mutation=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry)
                self.assertFalse(any(addt.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Verify defender_is_source_opponent respects FFA AND 2HG teams.
        cond = direct_player_attack_condition(addt.VARIANT)
        source_a = SimpleNamespace(controller="A")
        ffa_state = SimpleNamespace(players={s: SimpleNamespace() for s in "ABC"}, config=None)
        ffa_host = SimpleNamespace(state=ffa_state)
        self.assertTrue(_semantic_condition_actual(ffa_host, cond, source=source_a, context={"defender": "C"}))
        self.assertFalse(_semantic_condition_actual(ffa_host, cond, source=source_a, context={"defender": "A"}))
        two_hg_ledger = TeamLedger(pairs=(("A", "A2"), ("B", "B2")))
        thg_state = SimpleNamespace(players={s: SimpleNamespace() for s in ("A", "A2", "B", "B2")}, config=None)
        thg_host = SimpleNamespace(state=thg_state)
        with patch("quorune.team.TeamLedger.read", return_value=two_hg_ledger):
            self.assertFalse(_semantic_condition_actual(thg_host, cond, source=source_a, context={"defender": "A2"}))
            self.assertTrue(_semantic_condition_actual(thg_host, cond, source=source_a, context={"defender": "B"}))

        # Behavioral bind_token checks: live combat attacks defender; departed defender / ended combat enters tapped only;
        # departed attacker returns None; tampered context fails closed.
        raw = trig.effects[0]
        program = SimpleNamespace(
            event=DIRECT_PLAYER_ATTACK_EVENT, active_zone="battlefield",
            event_condition=cond, effects=(raw,), target_schema=None,
            handlers=(), cost_schema=None, trigger_limit=None, destination=None,
            capability_dependencies=(addt.CAPABILITY,),
        )
        self.assertIn(addt.CAPABILITY, addt.program_dependencies(program))
        context = {
            "currently_resolving": True, "event": DIRECT_PLAYER_ATTACK_EVENT,
            "player": "B", "defender": "C", "attacker_count": 1,
        }
        item = SimpleNamespace(
            kind="triggered_ability", ref="stack-callig", semantic_key="sem-callig",
            controller="A", targets=(), context=context,
        )

        def make_host(*, active=("A", "B", "C"), phase="combat", active_player="B"):
            return SimpleNamespace(
                seats=("A", "B", "C"), active_seats=set(active),
                state=SimpleNamespace(phase=phase, active_player=active_player),
                semantics={"sem-callig": program},
                semantic_program_is_current_trusted=lambda p: p is program,
            )

        bound = addt.bind_token(make_host(), item, raw)
        self.assertEqual(bound["controller"], "B")
        self.assertTrue(bound["tapped"])
        self.assertEqual(bound["attacking"], "C")
        # Defender left -> tapped, NOT attacking.
        no_def = addt.bind_token(make_host(active=("A", "B")), item, raw)
        self.assertEqual(no_def["controller"], "B")
        self.assertTrue(no_def["tapped"])
        self.assertNotIn("attacking", no_def)
        # Combat ended -> tapped, NOT attacking.
        post_combat = addt.bind_token(make_host(phase="main2"), item, raw)
        self.assertNotIn("attacking", post_combat)
        # Attacker left -> None.
        self.assertIsNone(addt.bind_token(make_host(active=("A", "C")), item, raw))
        # Tampered context -> ValueError.
        for bad_ctx in (
            {**context, "defender": "B"},
            {**context, "attacker_count": 0},
            {**context, "currently_resolving": False},
        ):
            bad_item = SimpleNamespace(
                kind="triggered_ability", ref="stack-callig", semantic_key="sem-callig",
                controller="A", targets=(), context=bad_ctx,
            )
            with self.assertRaises(ValueError):
                addt.bind_token(make_host(), bad_item, raw)

    def test_windshaper_planetar_compiler_and_batch_reselection(self) -> None:
        from types import SimpleNamespace
        from quorune.attack_reselection import ReselectAttackIntent
        from quorune.rules import attack_reselection_batch as batch
        from quorune.semantic_choices import attack_reselection_batch as choice_mod
        from quorune.semantic_choices.model import SemanticChoiceError

        record = self.db.lookup("Windshaper Planetar")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        trig = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertEqual(trig.template_id, batch.TEMPLATE)
        self.assertEqual(trig.effects, (batch.EFFECT,))
        self.assertIsNone(trig.target_schema)
        self.assertEqual(set(trig.capability_dependencies), set(batch.DEPENDENCIES))

        # Negative compiler mutations must fail closed.
        for old, new in (
            ("for each attacking creature, you may reselect which player or permanent that creature is attacking.",
             "you may reselect which player or permanent target attacking creature is attacking."),
            ("during the declare attackers step", "during combat"),
        ):
            with self.subTest(mutation=new):
                from dataclasses import replace
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry)
                self.assertFalse(any(batch.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Fail-closed program dependency checks.
        program = SimpleNamespace(
            event="permanent.enter.self", active_zone="battlefield",
            event_condition=None, cost_schema=None, trigger_limit=None,
            target_schema=None, handlers=(), effects=(batch.EFFECT,),
            capability_dependencies=batch.DEPENDENCIES,
        )
        self.assertEqual(batch.runtime_dependencies(program), batch.DEPENDENCIES)
        for overrides in (
            {"event": "creature.attacks"},
            {"target_schema": {"count": 1}},
            {"effects": ({"op": "choose_option", "player": "$controller", batch.FIELD: False},)},
        ):
            with self.assertRaises(ValueError):
                batch.runtime_dependencies(SimpleNamespace(**{**program.__dict__, **overrides}))

        # Behavioral sequential batch reselection: 2 attacking creatures -> reselect 1, decline 1.
        atk1 = SimpleNamespace(
            ref="atk-1", object_id="obj-1", logical_object_id="log-1",
            controller="B", attacking="A", types=frozenset({"creature"}), phased_out=False,
        )
        atk2 = SimpleNamespace(
            ref="atk-2", object_id="obj-2", logical_object_id="log-2",
            controller="B", attacking="A", types=frozenset({"creature"}), phased_out=False,
        )
        by_ref = {"atk-1": atk1, "atk-2": atk2}

        def make_query(cards, *, active=("A", "B", "C")):
            return SimpleNamespace(
                active_seats=set(active),
                objects=lambda zones=("battlefield",): list(cards),
                object=lambda ref, zones=("battlefield",): by_ref.get(ref),
                legal_attacking_targets=lambda controller: tuple(s for s in active if s != controller),
            )

        from unittest.mock import patch
        bound_effect = {**batch.EFFECT, "player": "A"}
        # Empty battlefield -> AutoContinue.
        empty_ctx = SimpleNamespace(actor="A", stack_controller="A", stack_ref="stack-wp", query=make_query([]))
        empty_prep = choice_mod.prepare_reselection_batch(bound_effect, empty_ctx)
        self.assertIsNone(empty_prep.request)
        self.assertIsNotNone(empty_prep.auto_continue)

        # Two attacking creatures -> step 1 prompts atk-1, reselects C; step 2 prompts atk-2, declines.
        ctx = SimpleNamespace(actor="A", stack_controller="A", stack_ref="stack-wp", query=make_query([atk2, atk1]))
        with patch("quorune.semantic_choices.attack_reselection.legal_attacking_destinations", return_value=("A", "C")):
            prep1 = choice_mod.prepare_reselection_batch(bound_effect, ctx)
            self.assertEqual(prep1.request.public_context["attacker"], "atk-1")
            self.assertEqual(prep1.request.choice.legal_values, ("decline", "A", "C"))
            cont1 = SimpleNamespace(effect=prep1.continuation_effect)
            # Invalid choice rejected.
            with self.assertRaises(SemanticChoiceError):
                choice_mod.complete_reselection_batch(cont1, {"choice": "B"}, ctx.query)
            comp1 = choice_mod.complete_reselection_batch(cont1, {"choice": "C"}, ctx.query)
            self.assertEqual(len(comp1.intents), 1)
            self.assertIsInstance(comp1.intents[0], ReselectAttackIntent)
            self.assertEqual(comp1.intents[0].attacker_id, "obj-1")
            self.assertEqual(comp1.intents[0].recipient.reference, "C")
            self.assertIsNotNone(comp1.repeat_effect)

            # Step 2 prompts atk-2 and declines cleanly with no repeat_effect.
            prep2 = choice_mod.prepare_reselection_batch(comp1.repeat_effect, ctx)
            self.assertEqual(prep2.request.public_context["attacker"], "atk-2")
            cont2 = SimpleNamespace(effect=prep2.continuation_effect)
            comp2 = choice_mod.complete_reselection_batch(cont2, {"choice": "decline"}, ctx.query)
            self.assertEqual(comp2.intents, ())
            self.assertIsNone(comp2.repeat_effect)

    def test_harsh_justice_compiler_and_delayed_reflection(self) -> None:
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.rules import combat_damage_controller_reflection as refl
        from quorune.trigger_processing import expire_watched_combat_draw_triggers

        record = self.db.lookup("Harsh Justice")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static = next(n for n in ir.faces[0].nodes if n.kind == "static_ability")
        self.assertTrue(static.exact)
        spell = next(n for n in ir.faces[0].nodes if n.kind == "spell_ability")
        self.assertEqual(spell.template_id, refl.TEMPLATE)
        self.assertEqual(spell.effects, (refl.reflection_effect(),))
        self.assertIsNone(spell.target_schema)
        self.assertEqual(set(spell.capability_dependencies), set(refl.DEPENDENCIES))

        # Negative compiler mutations must not match Harsh Justice's reflection owner.
        for old, new in (
            ("an attacking creature", "a creature"),
            ("deals combat damage to you", "deals damage to you"),
            ("to its controller", "to you"),
        ):
            with self.subTest(mutation=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry)
                self.assertFalse(any(refl.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Fail-closed program dependency checks.
        program = SimpleNamespace(
            event="resolve", active_zone="stack", ability_id="spell:harsh-justice",
            event_condition=None, cost_schema=None, target_schema=None, handlers=(),
            effects=(refl.reflection_effect(),), capability_dependencies=refl.DEPENDENCIES,
        )
        self.assertEqual(refl.reflection_runtime_dependencies(program), refl.DEPENDENCIES)
        for overrides in (
            {"event": "creature.attacks"},
            {"target_schema": {"count": 1}},
            {"effects": ({"op": "delayed_trigger", "controller": "$controller", refl.FIELD: 2},)},
        ):
            with self.assertRaises(ValueError):
                refl.reflection_runtime_dependencies(SimpleNamespace(**{**program.__dict__, **overrides}))

        # Behavioral reflection_occurrence & bind_reflection_occurrence checks.
        host = SimpleNamespace(
            active_seats={"A", "B"},
            state=SimpleNamespace(
                combat=SimpleNamespace(attackers={"obj-atk": "A"}),
                turn_sequence=3,
                delayed_triggers=[
                    SimpleNamespace(active=True, condition={refl.FIELD: 1, "combat": True, "player": "A"}, expires_turn_sequence=3),
                    SimpleNamespace(active=True, condition={refl.FIELD: 1, "combat": True, "player": "A"}, expires_turn_sequence=2),
                ],
            ),
        )
        good_ctx = {
            "combat": True, "target_kind": "player", "target": "A", "amount": 4,
            "source": "atk-1", "source_object_id": "obj-atk", "source_controller": "B",
            "source_types": ["creature"],
        }
        self.assertEqual(refl.reflection_occurrence(host, good_ctx, "A"), ("atk-1", "B", 4))
        trigger = SimpleNamespace(controller="A")
        item = SimpleNamespace(context={})
        refl.bind_reflection_occurrence(host, trigger, item, good_ctx)
        self.assertEqual(
            item.context["dynamic_effects"],
            [{"op": "damage", "source": "atk-1", "target": "B", "amount": 4}],
        )
        # Negative occurrences return None.
        for bad_ctx in (
            {**good_ctx, "combat": False},
            {**good_ctx, "target": "C"},
            {**good_ctx, "amount": 0},
            {**good_ctx, "source_types": ["artifact"]},
            {**good_ctx, "source_object_id": "obj-blocker"},
            {**good_ctx, "source_controller": "C"},
        ):
            self.assertIsNone(refl.reflection_occurrence(host, bad_ctx, "A"))
        # Turn-boundary expiration disables stale delayed triggers while keeping current-turn ones active.
        expire_watched_combat_draw_triggers(host)
        self.assertTrue(host.state.delayed_triggers[0].active)
        self.assertFalse(host.state.delayed_triggers[1].active)

    def test_trove_of_temptation_compiler_solver_and_teams(self) -> None:
        from dataclasses import replace
        from types import SimpleNamespace
        from unittest.mock import patch
        from quorune.combat_constraints import DeclarationProblem
        from quorune.rules import opponent_must_attack_requirement as oma
        from quorune.team import TeamLedger

        record = self.db.lookup("Trove of Temptation")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static = next(n for n in ir.faces[0].nodes if n.kind == "static_ability")
        self.assertEqual(static.template_id, oma.TEMPLATE)
        self.assertEqual(set(static.capability_dependencies), set(oma.DEPENDENCIES))
        trig = next(n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertTrue(trig.exact)
        self.assertEqual(trig.template_id, "fixed-typed-effect-step-trigger-v1")

        # Negative compiler mutations must not match Trove's requirement owner.
        for old, new in (
            ("Each opponent", "Each player"),
            (" or a planeswalker you control", ""),
        ):
            with self.subTest(mutation=new):
                mut = replace(record, oracle_text=record.oracle_text.replace(old, new))
                mut_ir = compile_oracle_card(mut, capability_registry=self.registry)
                self.assertFalse(any(oma.CAPABILITY in n.capability_dependencies for n in mut_ir.faces[0].nodes))

        # Behavioral player-level requirement + real DeclarationProblem solver check.
        trove = SimpleNamespace(
            ref="trove-1", zone="battlefield", phased_out=False, controller="A",
            logical_object_id="log-trove", oracle_id="oid-trove", type_line="Enchantment",
        )
        walker = SimpleNamespace(
            ref="pw-a", zone="battlefield", phased_out=False, controller="A",
            logical_object_id="log-pw", oracle_id="oid-pw", type_line="Legendary Planeswalker — Jace",
        )
        prog = SimpleNamespace(
            key="stub:trove", event=oma.EVENT, active_zone="battlefield",
            capability_dependencies=(oma.CAPABILITY,),
        )
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"t": trove, "p": walker}, players={s: SimpleNamespace() for s in "ABC"}, config=None),
            semantics=SimpleNamespace(programs_for_oracle=lambda oid: (prog,) if oid == "oid-trove" else ()),
            semantic_program_is_current_trusted=lambda p: p is prog,
            _effective_static_component_keys=lambda card: (prog.key,),
            _effective_card_data=lambda c: {"type_line": c.type_line},
            _type_parts=lambda tl: (frozenset(tl.lower().split(" — ")[0].split()), frozenset(), frozenset()),
        )
        domains = {"atk-b": ("A", "C", "pw-a")}
        reqs = oma.opponent_must_attack_player_requirements(host, ("B",), domains=domains, active_seats=("A", "B", "C"))
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0].kind, "option_used_in")
        self.assertEqual(reqs[0].options, ("A", "pw-a"))

        problem = DeclarationProblem(domains=domains, requirements=reqs)
        self.assertTrue(problem.evaluate({"atk-b": "A"}).legal)
        self.assertTrue(problem.evaluate({"atk-b": "pw-a"}).legal)
        self.assertFalse(problem.evaluate({"atk-b": "C"}).legal)
        self.assertFalse(problem.evaluate({}).legal)

        # Teammates in 2HG are NOT forced to attack each other.
        two_hg_ledger = TeamLedger(pairs=(("A", "A2"), ("B", "B2")))
        with patch("quorune.team.TeamLedger.read", return_value=two_hg_ledger):
            for seat in ("B", "B2"):
                ref = "creature-" + seat
                host.state.cards[ref] = SimpleNamespace(ref=ref, zone="battlefield", phased_out=False,
                    controller=seat, oracle_id=None, type_line="Creature")
            joint = {"creature-B": ("A", "A2", "pw-a"), "creature-B2": ("A", "A2", "pw-a")}
            owed = oma.opponent_must_attack_player_requirements(
                host, ("B", "B2"), domains=joint, active_seats=("A", "A2", "B", "B2"))
            shared = DeclarationProblem(domains=joint, requirements=owed)
            self.assertEqual(2, shared.maximum_satisfied_requirements())
            self.assertFalse(shared.evaluate({"creature-B": "A", "creature-B2": "A2"}).legal)
            self.assertTrue(shared.evaluate({"creature-B": "A", "creature-B2": "pw-a"}).legal)
            self.assertEqual(
                oma.opponent_must_attack_player_requirements(host, ("A2",), domains={"atk-a2": ("B",)}, active_seats=("A", "A2", "B", "B2")),
                (),
            )


from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown


class CombatDamageDestroyTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition("Combat damage response", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_damage_source_destroy_and_independent_token(self):
        import json
        from quorune.haste import has_effective_haste
        from quorune.record import authoritative_state_hash
        from quorune.rules.combat_damage_controller_reflection import FIELD
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests

        # CR 603.7, 608.2c, 702.12b. Creating the token does not require destruction.
        for mode, zone in (("ordinary", "graveyard"), ("indestructible", "battlefield"), ("bounce", "hand")):
            with self.subTest(mode=mode):
                game = self.session(60370801)
                spell = self.add(game.engine, "Right of Vengeance", seat="B", zone="hand")
                attacker = self.add(game.engine, "Darksteel Myr" if mode == "indestructible" else "Grizzly Bears")
                if mode == "indestructible":
                    attacker.counters["+1/+1"] = 1
                other = self.add(game.engine, "Goblin Piker")
                attacker.acquired_control_turn_count = other.acquired_control_turn_count = -1
                for index in range(4):
                    self.add(game.engine, "Plains", seat="B", ref=f"payment-{index}")
                if mode == "bounce":
                    bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                    self.add(game.engine, "Island", seat="C")
                scenario.prepare_checkpoint(self, game, spell)
                self.attack(game, [(attacker, "B"), (other, "D")])
                self.priority(game, "B")
                action = self.action(game, "B", spell)
                before = authoritative_state_hash(game.state)
                denied = game.act("pilot:C", {"action_id": action["id"], "targets": [], "pay": "auto"})
                self.assertFalse(denied.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "B", spell)
                self.assertIsNone(self.resolve(game))
                self.until(game, lambda g: any(i.context.get(FIELD) == 2 for i in g.state.stack))
                watch, = [i for i in game.state.stack if i.context.get(FIELD) == 2]
                self.assertEqual(("B", attacker.object_id), (watch.controller, watch.context["damage_occurrence"]["source_object_id"]))
                game = self.replay(game, load=True)
                if mode == "bounce":
                    self.cast_for(game, "C", bounce, [attacker.ref])
                    self.resolve_top(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(zone, game.state.cards[attacker.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
                token, = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                self.assertEqual(("B", "Klingon Warrior Token"), (token.controller, token.printed_name))
                self.assertTrue(has_effective_haste(game.engine, token))
                self.assertEqual([2, 1], [game.engine._numeric_stat(token.object_id, stat)
                                          for stat in ("power", "toughness")])
                for principal in ("pilot:A", "spectator"):
                    packet = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
                    for oid in game.state.players["B"].zones["hand"]:
                        self.assertNotIn(game.state.cards[oid].ref, packet)
                QualifiedPublicHistoryNativeTests.until(
                    self, game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep",
                )
                self.assertFalse(any(t.active and FIELD in t.condition for t in game.state.delayed_triggers))
                self.replay(game, load=True)

    def test_damage_watch_capabilities(self):
        self.assert_shared_capability_required("7e019f06-7e87-419e-b51d-e2cb86a6c7f1",
                                               "trigger.event.normalized_damage")


if __name__ == "__main__":
    unittest.main()
