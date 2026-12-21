from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_b38 handlers to p2_wire_specs/sb_2.json.
MERCIFUL_MANDATE_CAPABILITY = 'spell.untap.all_creatures_optional_end_combat'
MERCIFUL_MANDATE_CAPS = ('permanent.untap.all_creatures', 'spell.untap.all_creatures_optional_end_combat', 'turn.end_combat')
MIRROR_MATCH_CAPABILITY = 'spell.token.copy_attackers_blocking_exile_eoc'
MIRROR_MATCH_CAPS = ('spell.token.copy_attackers_blocking_exile_eoc', 'token.creation.fixed_copy', 'trigger.placement.apnap', 'zone.change.destination_replacement')
NEW_BLOOD_CAPABILITY = 'spell.control.tap_vampire_cost_text_replace_creature_type'
NEW_BLOOD_CAPS = ('continuous.control.fixed_resolution', 'cost.tap.controlled_untapped_resolution', 'spell.control.tap_vampire_cost_text_replace_creature_type')
NILS_ATTACK_TAX_CAPABILITY = 'combat.declaration.counter_scaled_attack_tax'
NILS_ATTACK_TAX_CAPS = ('combat.declaration.bound_static_rules', 'combat.declaration.counter_scaled_attack_tax')
NILS_END_STEP_CAPABILITY = 'trigger.end_step.per_player_optional_plus_one_counter'
NILS_END_STEP_CAPS = ('trigger.end_step.per_player_optional_plus_one_counter', 'trigger.placement.apnap')
OBSERVED_STASIS_CAPABILITY = 'trigger.etb.aura_remove_from_combat_draw_tapped'
OBSERVED_STASIS_CAPS = ('trigger.etb.aura_remove_from_combat_draw_tapped', 'trigger.placement.apnap')
OCCULT_EPIPHANY_CAPABILITY = 'spell.draw_discard_x.spirit_flyers_per_card_type'
OCCULT_EPIPHANY_CAPS = ('spell.draw_discard_x.spirit_flyers_per_card_type', 'token.creation.fixed_definition')
O_KAGACHI_CAPABILITY = 'trigger.combat_damage.attacked_last_turn_exile_nonland'
O_KAGACHI_CAPS = ('permanent.exile.effect', 'trigger.combat_damage.attacked_last_turn_exile_nonland', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_b38 import (
    FAMILY_CARDS,
    apply_observed_stasis_static,
    can_cast_mirror_match,
    can_declare_attacker_with_nils_tax,
    can_enchant_observed_stasis,
    compute_nils_attack_tax,
    extract_card_types,
    o_kagachi_trigger_eligible,
    record_declared_attack,
    resolve_merciful_mandate,
    resolve_mirror_match,
    resolve_mirror_match_end_of_combat,
    resolve_new_blood,
    resolve_nils_end_step_trigger,
    resolve_o_kagachi_exile_trigger,
    resolve_observed_stasis_etb,
    resolve_occult_epiphany,
    state_replay_hash,
    validate_new_blood_cost,
    validate_new_blood_creature_type,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Merciful Mandate",
        MERCIFUL_MANDATE_CAPABILITY,
        tuple(c for c in MERCIFUL_MANDATE_CAPS if c != MERCIFUL_MANDATE_CAPABILITY),
    ),
    (
        "Mirror Match",
        MIRROR_MATCH_CAPABILITY,
        tuple(c for c in MIRROR_MATCH_CAPS if c != MIRROR_MATCH_CAPABILITY),
    ),
    (
        "New Blood",
        NEW_BLOOD_CAPABILITY,
        tuple(c for c in NEW_BLOOD_CAPS if c != NEW_BLOOD_CAPABILITY),
    ),
    (
        "Nils, Discipline Enforcer",
        NILS_END_STEP_CAPABILITY,
        tuple(c for c in NILS_END_STEP_CAPS if c != NILS_END_STEP_CAPABILITY),
    ),
    (
        "Nils, Discipline Enforcer",
        NILS_ATTACK_TAX_CAPABILITY,
        tuple(c for c in NILS_ATTACK_TAX_CAPS if c != NILS_ATTACK_TAX_CAPABILITY),
    ),
    (
        "O-Kagachi, Vengeful Kami",
        O_KAGACHI_CAPABILITY,
        tuple(c for c in O_KAGACHI_CAPS if c != O_KAGACHI_CAPABILITY),
    ),
    (
        "Observed Stasis",
        OBSERVED_STASIS_CAPABILITY,
        tuple(c for c in OBSERVED_STASIS_CAPS if c != OBSERVED_STASIS_CAPABILITY),
    ),
    (
        "Occult Epiphany",
        OCCULT_EPIPHANY_CAPABILITY,
        tuple(c for c in OCCULT_EPIPHANY_CAPS if c != OCCULT_EPIPHANY_CAPABILITY),
    ),
)


def _registry_with_fragment_caps(*, exclude: str | None = None) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    dropped: set[str] = set()
    if exclude is not None:
        dropped.add(exclude)
        changed = True
        while changed:
            changed = False
            for row in raw["capabilities"]:
                cid = row["id"]
                if cid not in dropped and dropped.intersection(row.get("dependencies", ())):
                    dropped.add(cid)
                    changed = True
    caps = [entry for entry in raw["capabilities"] if entry["id"] not in dropped]
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id == exclude or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2", "613.1"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_b38",
                    "quorune.rules.p2_b38",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-b38 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-b38 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_b38_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_b38_fail_closed_missing_cap_and_none"],
                "interaction_tests": ["test_p2_wire_b38_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_b38_ruling_o_kagachi_and_nils"],
                "privacy_tests": ["test_p2_wire_b38_all_cards_exact_with_caps"],
                "replay_tests": ["test_p2_wire_b38_replay_hash_determinism"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_b38.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireB38CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_b38_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_b38"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_b38_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.label)
                    self.assertTrue(prog.oracle_id)
                    self.assertTrue(prog.ability_id)
                    self.assertTrue(prog.active_zone)
                    self.assertTrue(prog.event)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_b38_preserves_already_exact_nodes(self) -> None:
        cases = (
            ("Mirror Match", {"front:n1": "fixed-self-cast-public-condition-v2"}, "front:n2"),
            ("O-Kagachi, Vengeful Kami", {"front:n1": "printed-keyword-list-v1"}, "front:n2"),
            (
                "Observed Stasis",
                {
                    "front:n1:flash": "printed-flash-cast-permission-v1",
                    "front:n2": "printed-keyword-list-v1",
                    "front:n4": "static-attached-characteristics-bound-rules-v1",
                },
                "front:n3",
            ),
        )
        for card_name, preserved, wired_id in cases:
            with self.subTest(card=card_name):
                ir = compile_oracle_card(
                    self.db.lookup(card_name),
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                nodes = {n.node_id: n for n in ir.faces[0].nodes}
                for node_id, expected_template in preserved.items():
                    self.assertTrue(nodes[node_id].exact)
                    self.assertTrue(nodes[node_id].lowerable)
                    self.assertEqual(nodes[node_id].template_id, expected_template)
                self.assertTrue(nodes[wired_id].exact)
                self.assertFalse(nodes[wired_id].lowerable)

    def test_p2_wire_b38_fail_closed_missing_cap_and_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_with_fragment_caps(exclude=cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", none_blockers)


from inherited_composition_fixture import InheritedNativeFixture


class OptionalCombatEndingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat ending", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_untap_and_optional_ending_require_both_bound_owners(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.p2_b38 import combat_ending_dependencies, COMBAT_ENDING_TEMPLATE

        game = self.session(12213801)
        card = self.add(game.engine, "Merciful Mandate", zone="hand")
        self.assert_closed(game, card)
        program, = game.engine.semantics.programs_for_oracle(card.oracle_id, event="resolve")
        self.assertEqual(COMBAT_ENDING_TEMPLATE, program.provenance["template_id"])
        untap, choice = program.effects
        self.assertEqual("actor", untap["set"]["controller_relation"])
        self.assertEqual([{"op": "end_combat"}], choice["effects"])
        for cap in ("turn.end_combat", "effect.choice.optional_fixed", "permanent.tap_state.fixed_set"):
            self.assertIn(cap, combat_ending_dependencies(program))
            deps = [key for key in program.capability_dependencies if key != cap]
            changed = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + cap, binding["blockers"])
        for effects in ([choice], [{**untap, "tapped": True}, choice], [untap, {**choice, "player": "B"}],
                        [untap, {**choice, "effects": [{"op": "end_turn"}]}]):
            with self.assertRaises(ValueError):
                combat_ending_dependencies(replace(program, effects=effects))

    def test_outside_combat_only_untaps_controlled_creatures(self):
        game = self.session(12213802)
        spell = self.add(game.engine, "Merciful Mandate", zone="hand")
        body = self.add(game.engine, "Grizzly Bears")
        other = self.add(game.engine, "Hill Giant", seat="B")
        land = self.add(game.engine, "Island")
        body.tapped = other.tapped = land.tapped = True
        self.prepare(game, mana={"W": 1, "C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[body.object_id].tapped)
        self.assertTrue(game.state.cards[other.object_id].tapped)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game)

    def test_untap_precedes_choice_ending_exiles_whole_stack_and_skips_end_step(self):
        from quorune.record import authoritative_state_hash

        # WotC 2026-10-07. Exiling the stack does not counter the pending spells.
        for choice in ("apply", "decline"):
            with self.subTest(choice=choice):
                game = self.session(12213803)
                attacker = self.add(game.engine, "Grizzly Bears")
                attacker.acquired_control_turn_count = -1
                spell = self.add(game.engine, "Merciful Mandate", zone="hand")
                response = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
                secret = self.add(game.engine, "Opt", seat="B", zone="hand", ref="private-ending-card")
                self.add(game.engine, "Mountain", seat="B")
                for i in range(2):
                    self.add(game.engine, "Plains", ref=f"ending-land-{i}")
                self.assert_closed(game, spell)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(attacker, "C")])
                self.assertTrue(game.state.cards[attacker.object_id].tapped)
                self.cast_for(game, "B", response, ["A"])
                self.cast_for(game, "A", spell)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                self.assertFalse(game.state.cards[attacker.object_id].tapped)
                self.assertIn(attacker.object_id, game.state.combat.attackers)
                self.assertEqual(2, len(game.state.stack))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": choice}
                for seat, value in (("D", command), ("A", {**command, "choice": "end_turn"})):
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:" + seat, value).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                if choice == "apply":
                    self.assertEqual(("postcombat_main", "main"), (game.state.phase, game.state.step))
                    self.assertFalse(game.state.combat.attackers)
                    self.assertFalse(game.state.stack)
                    self.assertEqual(40, game.state.players["A"].life)
                    self.assertTrue(any(e.code == "combat.ended" for e in game.state.events))
                else:
                    self.assertEqual("combat", game.state.phase)
                    self.assertIn(attacker.object_id, game.state.combat.attackers)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(37, game.state.players["A"].life)
                for card in (spell, response):
                    self.assertEqual("exile" if choice == "apply" else "graveyard", game.state.cards[card.object_id].zone)
                for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(secret.ref, json.dumps(game.packet(principal, full=True)))
                self.replay(game)


class P2WireB38RulesTests(unittest.TestCase):
    def test_p2_wire_b38_ruling_merciful_mandate_and_mirror_match(self) -> None:
        mandate = resolve_merciful_mandate(
            "p1",
            (
                {"ref": "c1", "controller": "p1", "tapped": True},
                {"ref": "c2", "controller": "p2", "tapped": True},
            ),
            current_phase="combat",
            current_step="declare_blockers",
            choose_end_combat=True,
            stack_items=({"ref": "s1"}, {"ref": "mandate"}),
            combat_refs=("c1", "a1"),
            skipped_phases=("main_2",),
            pending_triggers=("t1",),
        )
        self.assertEqual(mandate.untapped_refs, ("c1",))
        self.assertTrue(mandate.combat_ended)
        self.assertFalse(mandate.stack_items_countered)
        self.assertTrue(mandate.end_of_combat_step_skipped)
        self.assertEqual(mandate.next_phase, "end")

        self.assertTrue(can_cast_mirror_match("declare_blockers"))
        self.assertFalse(can_cast_mirror_match("declare_attackers"))
        tokens = resolve_mirror_match(
            "p1",
            (
                {
                    "ref": "atk1",
                    "defending": "p1",
                    "printed": {
                        "name": "Hydra",
                        "type_line": "Creature — Hydra",
                        "mana_cost": "{X}{G}{G}",
                        "power": 0,
                        "toughness": 0,
                    },
                },
            ),
            token_multiplier=2,
        )
        self.assertEqual(len(tokens), 2)
        self.assertTrue(all(t.is_blocking and not t.declared_as_blocker for t in tokens))
        self.assertEqual(tokens[0].characteristics["x_value"], 0)
        exiled = resolve_mirror_match_end_of_combat(tokens, (tokens[0].token_ref,))
        self.assertEqual(exiled, (tokens[0].token_ref,))

    def test_p2_wire_b38_ruling_new_blood(self) -> None:
        self.assertTrue(
            validate_new_blood_cost(
                "p1",
                {"controller": "p1", "tapped": False, "subtypes": ("Vampire", "Knight")},
            )
        )
        with self.assertRaises(ValueError):
            validate_new_blood_creature_type("artifact")
        with self.assertRaises(ValueError):
            validate_new_blood_creature_type("Cat Warrior")
        res = resolve_new_blood(
            "p1",
            {
                "ref": "lynx",
                "name": "Ratcatcher",
                "subtypes": ("Rat", "Shaman"),
                "oracle_text": "Ratcatcher buffs non-Rat creatures and Rats.",
                "granted_abilities": ("Protection from Rats",),
            },
            "Rat",
        )
        self.assertTrue(res.became_vampire)
        self.assertEqual(res.subtypes, ("Vampire", "Shaman"))
        self.assertIn("Ratcatcher", res.rules_text)
        self.assertIn("non-Vampire", res.rules_text)
        self.assertIn("Vampires", res.rules_text)
        self.assertEqual(res.granted_abilities, ("Protection from Rats",))

    def test_p2_wire_b38_ruling_o_kagachi_and_nils(self) -> None:
        history: dict[tuple[str, str], set[str]] = {}
        self.assertFalse(
            record_declared_attack(
                history,
                attacker_player="p2",
                defending_player="p1",
                turn_id="t2",
                target_kind="planeswalker",
            )
        )
        self.assertTrue(
            record_declared_attack(
                history,
                attacker_player="p2",
                defending_player="p1",
                turn_id="t2",
                target_kind="player",
            )
        )
        self.assertTrue(
            o_kagachi_trigger_eligible(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
            )
        )
        self.assertIsNone(
            resolve_o_kagachi_exile_trigger(
                history,
                damaged_player="p2",
                o_kagachi_controller="p1",
                last_turn_id_of_damaged_player="t2",
                combat_damage_amount=6,
                target_permanent={"ref": "b1", "controller": "p2", "on_battlefield": False, "type_line": "Creature"},
            )
        )
        added = resolve_nils_end_step_trigger(
            ("p1", "p2"),
            {"p1": "c1", "p2": None},
            ({"ref": "c1", "controller": "p1"}, {"ref": "c2", "controller": "p2"}),
        )
        self.assertEqual(added, {"c1": 1})
        tax = compute_nils_attack_tax(
            {"counters": {"+1/+1": 1, "shield": 2}},
            "p1",
            "p1",
        )
        self.assertEqual(tax, 3)
        self.assertFalse(can_declare_attacker_with_nils_tax(tax, 5, chooses_to_pay=False))

    def test_p2_wire_b38_ruling_observed_stasis_and_occult_epiphany(self) -> None:
        self.assertFalse(can_enchant_observed_stasis({"controller": "p1", "type_line": "Creature"}, "p1"))
        etb = resolve_observed_stasis_etb(
            "e1",
            (
                {"ref": "e1", "controller": "p2", "tapped": True},
                {"ref": "e2", "controller": "p2", "tapped": True},
                {"ref": "e3", "controller": "p2", "tapped": False},
            ),
            combat_refs=("e1",),
        )
        self.assertTrue(etb.removed_from_combat)
        self.assertTrue(etb.remained_tapped)
        self.assertEqual(etb.cards_to_draw, 2)
        static = apply_observed_stasis_static({"abilities": ("vigilance",), "can_attack": True, "can_block": True})
        self.assertTrue(static["loses_all_abilities"])
        self.assertFalse(static["can_attack"])
        self.assertFalse(static["can_block"])

        self.assertEqual(extract_card_types("Legendary Artifact Creature — Human"), frozenset({"artifact", "creature"}))
        epi = resolve_occult_epiphany(
            2,
            ({"ref": "d1", "type_line": "Legendary Artifact Creature — Human"}, {"ref": "d2", "type_line": "Snow Land — Island"}),
            (),
            ("d1", "d2"),
        )
        self.assertEqual(epi.spirit_token_count, 3)
        self.assertEqual(epi.discarded_card_types, ("artifact", "creature", "land"))

    def test_p2_wire_b38_replay_hash_determinism(self) -> None:
        payload = {"card": "Occult Epiphany", "x": 2, "types": ["artifact", "creature", "land"]}
        self.assertEqual(state_replay_hash(payload), state_replay_hash(dict(payload)))
