"""Focused tests for Early Card Batch 1 (F4) shared-owner additions."""
from __future__ import annotations

import os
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

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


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

        # Combat Calligrapher's static line compiles exact while its attack trigger remains explicit.
        record = self.db.lookup("Combat Calligrapher")
        ir = compile_oracle_card(record, capability_registry=self.registry)
        static_nodes = [n for n in ir.faces[0].nodes if n.kind == "static_ability"]
        self.assertEqual(len(static_nodes), 1)
        self.assertTrue(static_nodes[0].exact)
        self.assertEqual(static_nodes[0].template_id, "global-source-controller-attack-v1")
        self.assertEqual(len(ir.faces[0].residuals), 1)
        self.assertEqual(ir.faces[0].residuals[0].kind, "dependency_contract")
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
        self.assertEqual(len(ir.faces[0].residuals), 1)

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
        # Zero equipped creatures -> None.
        self.assertIsNone(eq_dmg.bind_damage(make_host((unequipped, opp_eq)), item, eq_dmg.effect()))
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
        self.assertEqual(trig.template_id, "fixed-typed-effect-direct-player-attack-v1")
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


if __name__ == "__main__":
    unittest.main()
