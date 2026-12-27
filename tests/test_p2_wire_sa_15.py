from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
EXCHANGE_OF_WORDS_CAPABILITY = 'trigger.etb.exchange_text_boxes_duration'
EXCHANGE_OF_WORDS_CAPS: tuple[str, ...] = ('trigger.etb.exchange_text_boxes_duration', 'trigger.placement.apnap')
EXTINCTION_EVENT_CAPABILITY = 'spell.resolution.choose_parity_exile_creatures'
EXTINCTION_EVENT_CAPS: tuple[str, ...] = ('permanent.exile.effect', 'spell.resolution.choose_parity_exile_creatures', 'zone.change.destination_replacement')
PLAN_FOR_ALL_OUTCOMES_CAPABILITY = 'trigger.etb_and_first_noncreature_empower_jace'
PLAN_FOR_ALL_OUTCOMES_CAPS: tuple[str, ...] = ('keyword_action.empower_jace.fixed', 'library.surveil.fixed_controller', 'trigger.etb_and_first_noncreature_empower_jace', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.draw.library_to_hand')
PROTEUS_STAFF_CAPABILITY = 'activated.sorcery.library_bottom_reveal_until_creature'
PROTEUS_STAFF_CAPS: tuple[str, ...] = ('activated.sorcery.library_bottom_reveal_until_creature', 'zone.change.destination_replacement')
VENSER_FERVENT_FORGER_CAPABILITY = 'trigger.modal.copy_opponent_spell_or_hasty_permanent_tokens'
VENSER_FERVENT_FORGER_CAPS: tuple[str, ...] = ('casting.permission.classic_flash_cleanup', 'combat.attack.haste', 'token.creation.fixed_definition', 'trigger.modal.copy_opponent_spell_or_hasty_permanent_tokens', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_15 import (
    JaceTokenState,
    LibraryCardRef,
    P2_SA_15_ALREADY_EXACT_CARDS,
    P2_SA_15_ORACLE_IDS,
    P2_SA_15_WIRED_CARDS,
    PermanentRef,
    StackSpellRef,
    can_activate_proteus_staff,
    create_exchange_of_words_state,
    effective_rules_text_after_exchange,
    mana_value_from_symbols,
    resolve_empower_jace,
    resolve_extinction_event,
    resolve_plan_etb_owner_library_choice,
    resolve_proteus_staff,
    resolve_venser_mode_copy_permanent,
    resolve_venser_mode_copy_spell,
    should_trigger_plan_first_noncreature,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from capability_registry_support import (
    build_wired_capability_registry, registry_downgrading, registry_without_cap_transitive,
)
from quorune.stack_spell_copy_model import STACK_SPELL_COPY_CAPABILITY
from quorune.token_copy_recipes import TOKEN_COPY_BATCH_CAPABILITY

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Plan for All Outcomes",
        PLAN_FOR_ALL_OUTCOMES_CAPABILITY,
        tuple(c for c in PLAN_FOR_ALL_OUTCOMES_CAPS if c != PLAN_FOR_ALL_OUTCOMES_CAPABILITY),
        ("603.2", "608.2", "701.25", "701.71"),
    ),
    (
        "Proteus Staff",
        PROTEUS_STAFF_CAPABILITY,
        tuple(c for c in PROTEUS_STAFF_CAPS if c != PROTEUS_STAFF_CAPABILITY),
        ("401.2", "401.4", "602.2", "602.5d", "608.2"),
    ),
    (
        "Exchange of Words",
        EXCHANGE_OF_WORDS_CAPABILITY,
        tuple(c for c in EXCHANGE_OF_WORDS_CAPS if c != EXCHANGE_OF_WORDS_CAPABILITY),
        ("611.2b", "612.1", "613.1c", "701.12"),
    ),
    (
        "Extinction Event",
        EXTINCTION_EVENT_CAPABILITY,
        tuple(c for c in EXTINCTION_EVENT_CAPS if c != EXTINCTION_EVENT_CAPABILITY),
        ("202.3", "202.3b", "202.3e", "406.2", "608.2d"),
    ),
)


def _registry_with_fragment_caps(*, status: str='trusted') -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_15', 'quorune.rules.p2_sa_15'],
        summary_template='Dedicated p2-sa-15 lowering for {card_name}.',
        inputs=['oracle text matching canonical p2-sa-15 clause'],
        positive_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_15_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_15_preserves_omnath_and_venser_flash'],
        multiplayer_tests=['test_p2_wire_sa_15_ruling_proteus_staff_owner_vs_controller'],
        privacy_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        replay_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_15.',
        status=status,
        update_existing_status=True,
    )


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        implementation_components=['quorune.compiler.p2_wire_sa_15', 'quorune.rules.p2_sa_15'],
        summary_template='Dedicated p2-sa-15 lowering for {card_name}.',
        inputs=['oracle text matching canonical p2-sa-15 clause'],
        positive_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_15_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_15_preserves_omnath_and_venser_flash'],
        multiplayer_tests=['test_p2_wire_sa_15_ruling_proteus_staff_owner_vs_controller'],
        privacy_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        replay_tests=['test_p2_wire_sa_15_all_wired_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_15.',
        exclude=cap_id,
        strip_dependents=True,
    )


class P2WireSa15CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not _PINNED_DB.is_file():
            raise unittest.SkipTest(f"Pinned catalog database unavailable: {_PINNED_DB}")
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps(status="trusted")
        cls.reg_implemented = _registry_with_fragment_caps(status="implemented")
        cls.reg_default = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_15_auto_discovery_registers_only_five_residual_cards(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces: set[str] = set()
        for handler in handlers:
            if handler.source == "p2_wire_sa_15":
                discovered_faces.update(handler.face_names)
        self.assertNotIn("Extinction Event", discovered_faces)
        self.assertFalse(any("Exchange of Words" in handler.face_names for handler in handlers))
        self.assertFalse(any("Plan for All Outcomes" in handler.face_names for handler in handlers))
        self.assertEqual(discovered_faces, set(P2_SA_15_WIRED_CARDS) - {
            "Extinction Event", "Venser, Fervent Forger", "Exchange of Words", "Plan for All Outcomes",
        })
        self.assertFalse(any("Venser, Fervent Forger" in handler.face_names for handler in handlers))
        for exact_card in P2_SA_15_ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, discovered_faces)

    def test_p2_wire_sa_15_oracle_ids_match_pinned_catalog(self) -> None:
        for card_name, expected_oid in P2_SA_15_ORACLE_IDS.items():
            rec = self.db.lookup(card_name)
            self.assertEqual(rec.oracle_id, expected_oid, card_name)

    def test_p2_wire_sa_15_all_wired_cards_exact_with_caps(self) -> None:
        venser = self.db.lookup("Venser, Fervent Forger")
        ir = compile_oracle_card(venser, capability_registry=self.reg_default, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        self.assertEqual((), ir.material_residuals)
        deps = set(ir.faces[0].nodes[1].capability_dependencies)
        self.assertTrue({STACK_SPELL_COPY_CAPABILITY, TOKEN_COPY_BATCH_CAPABILITY}.issubset(deps))
        self.assertNotIn(VENSER_FERVENT_FORGER_CAPABILITY, deps)

        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            ir = compile_oracle_card(
                rec,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", card_name)
            self.assertEqual(ir.material_residuals, (), card_name)
            all_deps = {
                dep
                for face in ir.faces
                for node in face.nodes
                for dep in node.capability_dependencies
            }
            if cap_id == PLAN_FOR_ALL_OUTCOMES_CAPABILITY:
                from quorune.rules.token_creation_reflexive import (
                    EMPOWER_JACE_CAPABILITY, empower_jace_instruction, ordinal_empower_dependencies,
                )
                entry, cast, surveil, draw = ir.faces[0].nodes
                self.assertEqual(["permanent.enter.self", "spell.cast", "activate", "activate"],
                                 [n.event for n in (entry, cast, surveil, draw)])
                self.assertTrue(all(n.lowerable and n.exact for n in ir.faces[0].nodes))
                self.assertIn("choice.target_owner.library_position", entry.capability_dependencies)
                self.assertEqual("first-noncreature-cast-empower-one-v1", cast.template_id)
                self.assertEqual(1, empower_jace_instruction(cast.effects[0]).amount)
                self.assertTrue(set(ordinal_empower_dependencies()) <= set(cast.capability_dependencies))
                self.assertNotIn(EMPOWER_JACE_CAPABILITY, all_deps)
                self.assertEqual((cast.span, cast.span), (surveil.span, draw.span))
            if cap_id == EXCHANGE_OF_WORDS_CAPABILITY:
                from quorune.text_box_exchange_model import DEPENDENCIES, TEMPLATE, exchange_instruction, target_schema

                trigger, = ir.faces[0].nodes
                self.assertTrue(trigger.lowerable and trigger.exact)
                self.assertEqual("permanent.enter.self", trigger.event)
                self.assertEqual(TEMPLATE, trigger.template_id)
                self.assertEqual((exchange_instruction(),), trigger.effects)
                self.assertEqual(target_schema(), trigger.target_schema)
                self.assertTrue(set(DEPENDENCIES).issubset(trigger.capability_dependencies))
            if cap_id == EXTINCTION_EVENT_CAPABILITY:
                from quorune.rules.creature_parity_exile import TEMPLATE, instruction

                spell, = ir.faces[0].nodes
                self.assertTrue(spell.lowerable)
                self.assertEqual((TEMPLATE, (instruction(),)), (spell.template_id, spell.effects))
            self.assertIn(cap_id, all_deps, card_name)

    def test_p2_wire_sa_15_preserves_omnath_and_venser_flash(self) -> None:
        omnath = self.db.lookup("Omnath, Locus of the Void")
        omnath_ir = compile_oracle_card(
            omnath,
            capability_registry=self.reg_default,
            capability_profile="commander_review",
        )
        self.assertEqual(omnath_ir.status, "exact")
        self.assertEqual(omnath_ir.material_residuals, ())
        for node in omnath_ir.faces[0].nodes:
            self.assertTrue(node.lowerable)
            self.assertTrue(node.exact)

        venser = self.db.lookup("Venser, Fervent Forger")
        venser_ir = compile_oracle_card(
            venser,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        nodes = venser_ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(nodes[0].lowerable)
        self.assertTrue(nodes[0].exact)
        trigger = nodes[1]
        self.assertTrue(trigger.lowerable and trigger.exact)
        self.assertEqual(("triggered_ability", "battlefield", "permanent.enter.self"),
                         (trigger.kind, trigger.active_zone, trigger.event))
        self.assertEqual((), trigger.effects)
        schema = trigger.target_schema
        self.assertEqual((1, 1, 1), (schema["mode_count"], schema["min_modes"], schema["max_modes"]))
        self.assertEqual(("mode_1", "mode_2"), tuple(schema["modes"]))
        spell, permanent = schema["modes"].values()
        spell_target, = spell["groups"]
        token_target, = permanent["groups"]
        for target, zone, category, identifier in (
            (spell_target, "stack", "spell", "mode_1_target_1"),
            (token_target, "battlefield", "permanent", "mode_2_target_1"),
        ):
            self.assertEqual(([zone], [category], 1, identifier, "opposing_controller"),
                             (target["zones"], target["categories"], target["count"], target["id"],
                              target["controller_relation"]))
        self.assertEqual(["instant", "sorcery"], spell_target["types_any"])
        self.assertIs(True, spell_target["source_exclusion"])
        self.assertEqual([{"op": "copy_stack_item", "stack": "$target.0"}] * 2, spell["effects"])
        self.assertEqual([{"op": "create_token_batch", "controller": "$controller",
                           "copy_batch": {"kind": "opposing_permanent_pair", "schema_version": 10}}],
                         permanent["effects"])

    def test_p2_wire_sa_15_fail_closed_without_caps_or_none(self) -> None:
        venser = self.db.lookup("Venser, Fervent Forger")
        for dependency in (STACK_SPELL_COPY_CAPABILITY, TOKEN_COPY_BATCH_CAPABILITY):
            for label, registry, expected in (
                ("none", None, "capability:" + dependency),
                ("missing", registry_without_cap_transitive(_DEFAULT_REGISTRY_PATH, dependency),
                 "capability:missing:" + dependency),
                ("implemented", registry_downgrading(
                    dependency, verified_fingerprint=self.reg_default._evidence_fingerprint,
                ), None),
            ):
                with self.subTest(card=venser.name, dependency=dependency, registry=label):
                    ir = compile_oracle_card(venser, capability_registry=registry, capability_profile="commander_review")
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)
                    if expected is not None:
                        self.assertIn(expected, {b for r in ir.material_residuals for b in r.blockers})

        from quorune.rules.token_creation_reflexive import EMPOWER_JACE_AMOUNT_CAPABILITY
        plan = self.db.lookup("Plan for All Outcomes")
        for denied in (None, registry_without_cap_transitive(_DEFAULT_REGISTRY_PATH, EMPOWER_JACE_AMOUNT_CAPABILITY)):
            ir = compile_oracle_card(plan, capability_registry=denied, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)
            prefix = "capability:" if denied is None else "capability:missing:"
            self.assertIn(prefix + EMPOWER_JACE_AMOUNT_CAPABILITY,
                          {b for residual in ir.material_residuals for b in residual.blockers})
        for card_name, cap_id, _deps, _rules in _WIRED_CAP_SPECS:
            rec = self.db.lookup(card_name)
            ir_none = compile_oracle_card(
                rec,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", card_name)
            none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", none_blockers, card_name)

            reg_missing = _registry_without_cap(cap_id)
            ir_missing = compile_oracle_card(
                rec,
                capability_registry=reg_missing,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", card_name)
            missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", missing_blockers, card_name)

            ir_impl = compile_oracle_card(
                rec,
                capability_registry=self.reg_implemented,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_impl.status, "exact", card_name)

    def test_p2_wire_sa_15_generated_programs_contract(self) -> None:
        omnath = self.db.lookup("Omnath, Locus of the Void")
        plan = self.db.lookup("Plan for All Outcomes")
        plan_programs = generated_programs(
            self.db, plan, capability_registry=self.reg_default, capability_profile="commander_review",
        )
        self.assertEqual(["activate", "activate", "permanent.enter.self", "spell.cast"],
                         sorted(p.event for p in plan_programs))
        self.assertTrue(all(p.oracle_id == plan.oracle_id for p in plan_programs))
        self.assertEqual({"ability:granted:front:n2:token:1", "ability:granted:front:n2:token:2"},
                         {p.ability_id for p in plan_programs if p.event == "activate"})
        omnath_progs = generated_programs(
            self.db,
            omnath,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertTrue(omnath_progs)
        for prog in omnath_progs:
            self.assertTrue(prog.key)
            self.assertEqual(prog.oracle_id, P2_SA_15_ORACLE_IDS["Omnath, Locus of the Void"])

        venser = self.db.lookup("Venser, Fervent Forger")
        venser_progs = generated_programs(
            self.db,
            venser,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertTrue(venser_progs)
        for prog in venser_progs:
            self.assertTrue(prog.key)
            self.assertEqual(prog.oracle_id, P2_SA_15_ORACLE_IDS["Venser, Fervent Forger"])


        from quorune.text_box_exchange_model import DEPENDENCIES, exchange_instruction, target_schema

        exchange = self.db.lookup("Exchange of Words")
        program, = generated_programs(
            self.db, exchange, capability_registry=self.reg_default, capability_profile="commander_review",
        )
        self.assertEqual(P2_SA_15_ORACLE_IDS["Exchange of Words"], program.oracle_id)
        self.assertEqual("permanent.enter.self", program.event)
        self.assertEqual(target_schema(), program.target_schema)
        self.assertEqual([exchange_instruction()], list(program.effects))
        self.assertTrue(set(DEPENDENCIES).issubset(program.capability_dependencies))


class P2WireSa15RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_15_ruling_plan_for_all_outcomes(self) -> None:
        # Cannot trigger on the turn Plan for All Outcomes itself was cast.
        self.assertFalse(
            should_trigger_plan_first_noncreature(
                caster="p1",
                controller="p1",
                spell_types=("instant",),
                noncreature_spells_cast_by_controller_this_turn_including_current=1,
                source_on_battlefield_before_cast=False,
            )
        )
        self.assertTrue(
            should_trigger_plan_first_noncreature(
                caster="p1",
                controller="p1",
                spell_types=("sorcery",),
                noncreature_spells_cast_by_controller_this_turn_including_current=1,
                source_on_battlefield_before_cast=True,
            )
        )
        self.assertFalse(
            should_trigger_plan_first_noncreature(
                caster="p1",
                controller="p1",
                spell_types=("creature", "artifact"),
                noncreature_spells_cast_by_controller_this_turn_including_current=1,
                source_on_battlefield_before_cast=True,
            )
        )
        # ETB cannot target self or a land.
        self_perm = PermanentRef("plan-1", "p1", "p1", "Plan for All Outcomes", frozenset({"Enchantment"}))
        self.assertFalse(resolve_plan_etb_owner_library_choice(source_id="plan-1", target=self_perm).moved)
        land = PermanentRef("land-1", "p2", "p2", "Island", frozenset({"Land"}))
        self.assertFalse(resolve_plan_etb_owner_library_choice(source_id="plan-1", target=land).moved)
        other = PermanentRef("art-1", "p2", "p3", "Sol Ring", frozenset({"Artifact"}))
        res = resolve_plan_etb_owner_library_choice(
            source_id="plan-1", target=other, owner_choice="bottom"
        )
        self.assertTrue(res.moved)
        self.assertEqual(res.owner, "p3")
        self.assertEqual(res.destination, "bottom")

        # Empower Jace ignores nontoken Jace planeswalkers and creates a token with 0+N loyalty.
        nontoken_jace = JaceTokenState("jace-card", "p1", loyalty=4, is_token=False)
        em1 = resolve_empower_jace(
            controller="p1", amount=1, existing_jace_permanents=(nontoken_jace,)
        )
        self.assertTrue(em1.created_new_token)
        self.assertEqual(em1.new_loyalty, 1)
        self.assertTrue(em1.resolves_before_triggering_spell)
        self.assertTrue(em1.resolves_if_triggering_spell_countered)

        # Must put loyalty counter on existing Jace token (cannot create a second one).
        em2 = resolve_empower_jace(controller="p1", amount=1, existing_jace_permanents=em1.tokens)
        self.assertFalse(em2.created_new_token)
        self.assertEqual(em2.chosen_token_id, em1.chosen_token_id)
        self.assertEqual(em2.new_loyalty, 2)

    def test_p2_wire_sa_15_ruling_proteus_staff_owner_vs_controller(self) -> None:
        self.assertFalse(
            can_activate_proteus_staff(
                is_controller_main_phase=False,
                stack_empty=True,
                source_tapped=False,
                available_generic=2,
                available_blue=1,
            )
        )
        self.assertTrue(
            can_activate_proteus_staff(
                is_controller_main_phase=True,
                stack_empty=True,
                source_tapped=False,
                available_generic=2,
                available_blue=1,
            )
        )
        stolen = LibraryCardRef("c1", "Grizzly Bears", owner="p2", types=frozenset({"Creature"}))
        p2_lib = (LibraryCardRef("l1", "Forest", owner="p2", types=frozenset({"Land"})),)
        p1_lib = (
            LibraryCardRef("l2", "Island", owner="p1", types=frozenset({"Land"})),
            LibraryCardRef("c2", "Snapcaster Mage", owner="p1", types=frozenset({"Creature"})),
        )
        res = resolve_proteus_staff(
            target=stolen,
            target_controller="p1",
            owner_library_top_to_bottom=p2_lib,
            controller_library_top_to_bottom=p1_lib,
        )
        self.assertTrue(res.resolved)
        self.assertEqual(res.put_on_battlefield.object_id, "c2")
        self.assertEqual([c.object_id for c in res.bottom_ordered], ["l2"])

    def test_p2_wire_sa_15_ruling_venser_fervent_forger(self) -> None:
        spell = StackSpellRef(
            object_id="s1",
            controller="p2",
            name="Fireball",
            types=frozenset({"Sorcery"}),
            targets=("p1",),
            modal_modes=("mode_a",),
            x_value=5,
            paid_additional_costs=("kicker",),
            damage_division=(3, 2),
        )
        sp_res = resolve_venser_mode_copy_spell(
            venser_controller="p1",
            target_spell=spell,
            new_targets_per_copy=(("p2",), ("illegal-id",)),
            legal_target_ids=frozenset({"p1", "p2"}),
        )
        self.assertTrue(sp_res.resolved)
        self.assertFalse(sp_res.triggers_cast_abilities)
        self.assertEqual(len(sp_res.copies), 2)
        self.assertEqual(sp_res.copies[0].targets, ("p2",))
        self.assertEqual(sp_res.copies[1].targets, ("p1",))
        self.assertEqual(sp_res.copies[0].x_value, 5)
        self.assertEqual(sp_res.copies[0].modal_modes, ("mode_a",))
        self.assertEqual(sp_res.copies[0].paid_additional_costs, ("kicker",))
        self.assertEqual(sp_res.copies[0].damage_division, (3, 2))

        perm = PermanentRef(
            object_id="perm-1",
            controller="p2",
            owner="p2",
            name="Hydra",
            types=frozenset({"Creature"}),
            mana_cost_symbols=("{X}", "{G}", "{G}"),
            counters={"+1/+1": 5},
            tapped=True,
            attached_ids=("aura-1",),
        )
        tk_res = resolve_venser_mode_copy_permanent(
            venser_controller="p1", target_permanent=perm
        )
        self.assertTrue(tk_res.resolved)
        self.assertTrue(tk_res.tokens_see_each_other_etb)
        self.assertEqual(tk_res.delayed_sacrifice_trigger_step, "next_end_step")
        self.assertEqual(len(tk_res.tokens), 2)
        for tok in tk_res.tokens:
            self.assertEqual(tok.mana_value, 2)  # X is 0 on battlefield
            self.assertTrue(tok.has_haste)
            self.assertTrue(tok.sacrifice_at_next_end_step)
            self.assertFalse(tok.tapped)
            self.assertEqual(dict(tok.counters), {})
            self.assertEqual(tok.attached_ids, ())

    def test_p2_wire_sa_15_ruling_exchange_of_words(self) -> None:
        a = PermanentRef(
            "a", "p1", "p1", "A", frozenset({"Creature"}),
            rules_text="Flying", sticker_abilities=("Vigilance",), granted_abilities=("Haste",),
        )
        b = PermanentRef("b", "p2", "p2", "B", frozenset({"Creature"}), rules_text="Deathtouch")
        # Leaves battlefield before ETB resolves -> no exchange.
        self.assertIsNone(
            create_exchange_of_words_state(
                source_id="eow", source_on_battlefield=False, creature_a=a, creature_b=b
            )
        )
        state = create_exchange_of_words_state(
            source_id="eow", source_on_battlefield=True, creature_a=a, creature_b=b
        )
        self.assertIsNotNone(state)
        text_a, extras_a = effective_rules_text_after_exchange(
            state, a, exchange_source_on_battlefield=True, exchange_source_has_abilities=False
        )
        self.assertEqual(text_a, "Deathtouch")
        self.assertEqual(extras_a, ("Vigilance", "Haste"))
        # Ends when Exchange of Words leaves battlefield.
        text_a_after, _ = effective_rules_text_after_exchange(
            state, a, exchange_source_on_battlefield=False
        )
        self.assertEqual(text_a_after, "Flying")

    def test_p2_wire_sa_15_ruling_extinction_event(self) -> None:
        self.assertEqual(mana_value_from_symbols(("{X}", "{B}", "{B}")), 2)
        self.assertEqual(mana_value_from_symbols(("{3}", "{G}"), is_token=True, is_copy=False), 0)
        creatures = (
            PermanentRef("tok", "p1", "p1", "Soldier Token", frozenset({"Creature"}), is_token=True),
            PermanentRef("x-cr", "p1", "p1", "Walking Ballista", frozenset({"Creature"}), mana_cost_symbols=("{X}", "{X}")),
            PermanentRef("odd-1", "p2", "p2", "Llanowar Elves", frozenset({"Creature"}), mana_cost_symbols=("{G}",)),
            PermanentRef("even-2", "p2", "p2", "Grizzly Bears", frozenset({"Creature"}), mana_cost_symbols=("{1}", "{G}")),
        )
        even_res = resolve_extinction_event(chosen_parity="even", creatures=creatures)
        self.assertFalse(even_res.priority_window_between_choice_and_exile)
        self.assertEqual(set(even_res.exiled_ids), {"tok", "x-cr", "even-2"})
        self.assertEqual(even_res.surviving_ids, ("odd-1",))

        odd_res = resolve_extinction_event(chosen_parity="odd", creatures=creatures)
        self.assertEqual(odd_res.exiled_ids, ("odd-1",))
        self.assertEqual(set(odd_res.surviving_ids), {"tok", "x-cr", "even-2"})


if __name__ == "__main__":
    unittest.main()
