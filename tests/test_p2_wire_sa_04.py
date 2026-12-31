from __future__ import annotations
import scenario_protocol_fixture as scenario

import json
from pathlib import Path
import unittest
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from card_setup_support import compile_exact_card_and_programs
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
EXTRACTION_INTEGRANT_CAPS = ('combat.block.menace', 'static.artifact_creatures.menace_and_block_shrink', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
EZRI_DAX_CAPS = ('replacement.entry.graveyard_this_turn_copy_legendary_trill', 'timing.cast.printed_flash', 'zone.change.destination_replacement')
GRILKA_CAPS = ('combat.attack.haste', 'combat.damage.assignment.trample', 'token.creation.fixed_definition', 'trigger.effect.fixed_event', 'trigger.etb.steal_untap_trample_haste_treasure_saboteur', 'trigger.event.normalized_damage', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
GUINAN_CAPS = ('activation.counters.entered_this_turn_threshold_draw', 'counter.placement.mixed_controlled_recipients_plus_one', 'zone.draw.library_to_hand')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_04 import (
    ALREADY_EXACT_CARDS,
    EXTRACTION_INTEGRANT_CAPABILITY,
    EZRI_DAX_CAPABILITY,
    FAMILY_CARDS,
    GIFT_OF_PERFECTION_CAPABILITY,
    GIFT_OF_PERFECTION_NAME,
    GIFT_OF_PERFECTION_ORACLE_ID,
    GRILKA_CAPABILITY,
    GUINAN_ACTIVATION_COST,
    GUINAN_CAPABILITY,
    apply_blocker_shrink,
    assimilate_type_line,
    build_ezri_dax_copy_entry,
    eligible_ezri_dax_targets,
    extraction_integrant_block_triggers,
    extraction_integrant_grants,
    grilka_saboteur_treasure_tokens,
    resolve_gift_of_perfection,
    resolve_grilka_etb,
    resolve_guinan_activation,
    validate_grilka_target,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...], list[str]], ...] = (
    (
        "Extraction Integrant",
        EXTRACTION_INTEGRANT_CAPABILITY,
        tuple(c for c in EXTRACTION_INTEGRANT_CAPS if c != EXTRACTION_INTEGRANT_CAPABILITY),
        ["509.1b", "509.1c", "603.2", "603.3", "604.1", "611.3a", "613.1f", "613.4c", "702.111"],
    ),
    (
        "Ezri Dax, Newly Joined",
        EZRI_DAX_CAPABILITY,
        tuple(c for c in EZRI_DAX_CAPS if c != EZRI_DAX_CAPABILITY),
        ["107.3f", "614.1", "614.1c", "614.12", "707.2", "707.5", "707.9b", "707.9d"],
    ),
    (
        "Grilka, Widowed Warrior",
        GRILKA_CAPABILITY,
        tuple(c for c in GRILKA_CAPS if c != GRILKA_CAPABILITY),
        ["111.10a", "510.2", "603.2", "603.3", "608.2", "611.2b", "613.1b", "613.1f", "702.10", "702.19"],
    ),
    (
        "Guinan, Ancient Advisor",
        GUINAN_CAPABILITY,
        tuple(c for c in GUINAN_CAPS if c != GUINAN_CAPABILITY),
        ["121.1", "122.1a", "122.6", "400.7", "602.2", "602.2b", "608.2"],
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        tuple(spec for spec in _WIRED_CAP_SPECS if spec[1] != EXTRACTION_INTEGRANT_CAPABILITY),
        implementation_components=['quorune/compiler/p2_wire_specs/sa_01_14.json', 'quorune.rules.p2_sa_04'],
        summary_template='Dedicated sa-04 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-04 clause'],
        positive_tests=['test_p2_wire_sa_04_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_04_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_04_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_04_ruling_gift_of_perfection_assimilate'],
        privacy_tests=['test_p2_wire_sa_04_ruling_gift_of_perfection_assimilate'],
        replay_tests=['test_p2_wire_sa_04_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.',
    )


class P2WireSa04CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_04_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-04-")
            for name in handler.face_names
        }
        self.assertEqual(
            claimed,
            set(FAMILY_CARDS) - {"Grilka, Widowed Warrior", "Extraction Integrant", GIFT_OF_PERFECTION_NAME},
        )
        self.assertFalse(any(GIFT_OF_PERFECTION_NAME in h.face_names for h in handlers))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_04_all_cards_exact_with_caps(self) -> None:
        for card_name in (*FAMILY_CARDS, *ALREADY_EXACT_CARDS):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                registry = self.default_reg if card_name == GIFT_OF_PERFECTION_NAME else self.reg_with_caps
                ir, programs = compile_exact_card_and_programs(
                    self, record, registry=registry,
                    compile_fn=compile_oracle_card, programs_fn=generated_programs,
                )
                self.assertIsInstance(programs, list)
                if card_name == GIFT_OF_PERFECTION_NAME:
                    from test_controller_creature_keyword_absence import register_card

                    self.assertEqual(GIFT_OF_PERFECTION_ORACLE_ID, record.oracle_id)
                    face, = ir.faces
                    node, = face.nodes
                    self.assertTrue(node.exact and node.lowerable)
                    self.assertEqual("reveal-until-library-selection-v7", node.template_id)
                    self.assertEqual((0, len(record.oracle_text), record.oracle_text),
                                     (node.span.start, node.span.end, node.text))
                    generated, = programs
                    bound, semantics = register_card(self.db, registry, card_name)
                    self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                    binding, = bound["ability_bindings"]
                    self.assertTrue(binding["strict"], binding["blockers"])
                    spell, = semantics.programs_for_oracle(record.oracle_id)
                    self.assertEqual(generated.key, spell.key)
                    self.assertEqual(binding["semantic_key"], spell.key)
                    self.assertEqual(("spell:front", "resolve", "stack", None),
                                     (spell.ability_id, spell.event, spell.active_zone, spell.target_schema))
                    self.assertEqual(node.template_id, spell.provenance["template_id"])
                    self.assertIn(GIFT_OF_PERFECTION_CAPABILITY, spell.capability_dependencies)
                    effect, = spell.effects
                    self.assertEqual({
                        "op": "reveal_until_library_selection", "schema_version": 7,
                        "player": "$controller", "grouped_assimilation": 1,
                    }, dict(effect))
                    self.assertIs(type(effect["schema_version"]), int)
                    self.assertIs(type(effect["grouped_assimilation"]), int)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.oracle_id)

    def test_p2_wire_sa_04_fail_closed_without_caps_or_none(self) -> None:
        by_card = {name: key for name, key, _, _ in _WIRED_CAP_SPECS}
        by_card[GIFT_OF_PERFECTION_NAME] = GIFT_OF_PERFECTION_CAPABILITY
        self.assertEqual(set(FAMILY_CARDS), set(by_card))
        for card_name in FAMILY_CARDS:
            cap_id = by_card[card_name]
            with self.subTest(card=card_name, mode="missing"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", blockers)
            with self.subTest(card=card_name, mode="none"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                if cap_id == GIFT_OF_PERFECTION_CAPABILITY:
                    # Generic untargeted spell lowering reports an uncovered mechanic without a registry.
                    self.assertIn("mechanic:reveal-until-library-selection", blockers)
                    self.assertFalse(any(n.exact for f in ir.faces for n in f.nodes))
                    with self.assertRaisesRegex(ValueError, "cannot be promoted to trusted generated"):
                        generated_programs(
                            self.db, record, capability_registry=None, capability_profile="commander_review",
                            trust_level="trusted",
                        )
                elif cap_id == EXTRACTION_INTEGRANT_CAPABILITY:
                    # Without a registry the inner quotation itself cannot close.
                    self.assertTrue(ir.material_residuals)
                    self.assertFalse(any(n.exact or n.lowerable for f in ir.faces for n in f.nodes))
                elif cap_id == GRILKA_CAPABILITY:
                    self.assertIn("mechanic:cr-603-handling-triggered-abilities", blockers)
                    self.assertIn("mechanic:trigger-event-normalized-damage", blockers)
                else:
                    self.assertIn(f"capability:{cap_id}", blockers)

    def test_p2_wire_sa_04_preserves_exact_nodes_untouched(self) -> None:
        geordi = self.db.lookup("Geordi La Forge, Innovator")
        geordi_ir = compile_oracle_card(
            geordi,
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(geordi_ir.status, "exact")
        self.assertEqual(geordi_ir.material_residuals, ())

        ezri = self.db.lookup("Ezri Dax, Newly Joined")
        ezri_blocked = compile_oracle_card(
            ezri,
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ezri_blocked.status, "exact")
        flash_node = ezri_blocked.faces[0].nodes[0]
        self.assertEqual(flash_node.node_id, "front:n1:flash")
        self.assertTrue(flash_node.exact)
        self.assertEqual(flash_node.template_id, "printed-flash-cast-permission-v1")


class P2WireSa04RulingsAndHelpersTests(unittest.TestCase):
    def test_p2_wire_sa_04_ruling_extraction_integrant_multi_block(self) -> None:
        grant = extraction_integrant_grants("Artifact Creature — Borg", "p1", "p1")
        self.assertEqual(grant.keywords, ("menace",))
        self.assertTrue(grant.grants_block_shrink_trigger)

        no_grant_nonartifact = extraction_integrant_grants("Creature — Human", "p1", "p1")
        self.assertEqual(no_grant_nonartifact.keywords, ())
        self.assertFalse(no_grant_nonartifact.grants_block_shrink_trigger)

        no_grant_opp = extraction_integrant_grants("Artifact Creature — Borg", "p2", "p1")
        self.assertFalse(no_grant_opp.grants_block_shrink_trigger)

        triggers = extraction_integrant_block_triggers(
            attacker_id="a1",
            attacker_type_line="Artifact Creature — Borg",
            attacker_controller="p1",
            blocker_ids=("b1", "b2", "b3"),
            source_controller="p1",
        )
        self.assertEqual(len(triggers), 3)
        self.assertEqual([t.blocker_id for t in triggers], ["b1", "b2", "b3"])
        self.assertEqual(apply_blocker_shrink(2, 3, trigger_count=1), (1, 2))
        self.assertEqual(apply_blocker_shrink(2, 3, trigger_count=2), (0, 1))

    def test_p2_wire_sa_04_ruling_ezri_dax_copy_and_x_zero(self) -> None:
        gy = [
            {
                "id": "c1",
                "owner": "p1",
                "zone": "graveyard",
                "from_zone": "battlefield",
                "entered_graveyard_turn": 4,
                "type_line": "Creature — Hydra",
                "mana_cost": "{X}{G}{G}",
                "power": "0",
                "toughness": "0",
                "colors": ["G"],
                "as_enters_abilities": ["As this creature enters, choose a color."],
                "enters_with_abilities": ["This creature enters with two +1/+1 counters."],
                "when_enters_abilities": ["When this creature enters, draw a card."],
            },
            {
                "id": "c2",
                "owner": "p1",
                "zone": "graveyard",
                "from_zone": "library",
                "entered_graveyard_turn": 4,
                "type_line": "Creature — Elf",
            },
            {
                "id": "c3",
                "owner": "p1",
                "zone": "graveyard",
                "from_zone": "battlefield",
                "entered_graveyard_turn": 3,
                "type_line": "Creature — Elf",
            },
        ]
        targets = eligible_ezri_dax_targets(gy, owner="p1", current_turn=4)
        self.assertEqual([t["id"] for t in targets], ["c1"])

        entry = build_ezri_dax_copy_entry(targets[0])
        self.assertEqual(entry.name, "Ezri Dax, Newly Joined")
        self.assertEqual(entry.type_line, "Legendary Creature — Hydra Trill")
        self.assertEqual(entry.mana_value, 2)
        self.assertEqual(entry.as_enters_abilities, ("As this creature enters, choose a color.",))
        self.assertEqual(entry.enters_with_abilities, ("This creature enters with two +1/+1 counters.",))
        self.assertEqual(entry.when_enters_abilities, ("When this creature enters, draw a card.",))

    def test_p2_wire_sa_04_ruling_gift_of_perfection_assimilate(self) -> None:
        self.assertEqual(
            assimilate_type_line("Land Creature — Forest Dryad"),
            "Artifact Land Creature — Forest Borg",
        )
        self.assertEqual(
            assimilate_type_line("Legendary Creature — Elf Warrior"),
            "Legendary Artifact Creature — Borg",
        )
        libs = {
            "p2": [
                {"id": "p2_l1", "type_line": "Instant"},
                {"id": "p2_l2", "type_line": "Basic Land — Forest"},
                {"id": "p2_c1", "type_line": "Land Creature — Forest Dryad"},
                {"id": "p2_rest", "type_line": "Sorcery"},
            ],
            "p3": [
                {"id": "p3_l1", "type_line": "Artifact"},
                {"id": "p3_c1", "type_line": "Creature — Goblin"},
            ],
        }
        res = resolve_gift_of_perfection(libs, caster="p1", chosen_opponent="p2", rng_seed=7)
        self.assertIsNotNone(res.assimilated)
        assert res.assimilated is not None
        self.assertEqual(res.assimilated.card_id, "p2_c1")
        self.assertEqual(res.assimilated.controller, "p1")
        self.assertEqual(res.assimilated.plus_one_counters, 1)
        self.assertEqual(res.assimilated.type_line, "Artifact Land Creature — Forest Borg")
        self.assertEqual(set(res.bottomed_by_opponent["p2"]), {"p2_l1", "p2_l2"})
        self.assertEqual(set(res.bottomed_by_opponent["p3"]), {"p3_l1", "p3_c1"})

    def test_p2_wire_sa_04_grilka_steal_and_tapped_treasures(self) -> None:
        self.assertFalse(validate_grilka_target("Creature — Elf", "p1", "p1"))
        self.assertFalse(validate_grilka_target("Artifact — Sol Ring", "p2", "p1"))
        self.assertTrue(validate_grilka_target("Creature — Bear", "p2", "p1"))

        grant = resolve_grilka_etb(
            target_id="opp_c1",
            target_type_line="Creature — Bear",
            target_controller="p2",
            source_controller="p1",
            current_turn=5,
        )
        self.assertTrue(grant.untapped)
        self.assertEqual(grant.controller, "p1")
        self.assertEqual(grant.duration, "end_of_turn")
        self.assertEqual(grant.granted_keywords, ("haste", "trample"))

        tokens = grilka_saboteur_treasure_tokens(3, grant=grant, current_turn=5)
        self.assertEqual(len(tokens), 3)
        self.assertTrue(all(t.tapped and t.controller == "p1" for t in tokens))
        self.assertEqual(grilka_saboteur_treasure_tokens(3, grant=grant, current_turn=6), ())

    def test_p2_wire_sa_04_guinan_counters_and_draw_threshold(self) -> None:
        self.assertEqual(GUINAN_ACTIVATION_COST, ("{1}", "{T}"))
        perms_one = [
            {"id": "c1", "zone": "battlefield", "controller": "p1", "entered_battlefield_turn": 3, "type_line": "Creature — Human"},
            {"id": "c2", "zone": "battlefield", "controller": "p1", "entered_battlefield_turn": 2, "type_line": "Creature — Human"},
            {"id": "c3", "zone": "battlefield", "controller": "p2", "entered_battlefield_turn": 3, "type_line": "Creature — Elf"},
            {"id": "a1", "zone": "battlefield", "controller": "p1", "entered_battlefield_turn": 3, "type_line": "Artifact"},
        ]
        res1 = resolve_guinan_activation(perms_one, controller="p1", current_turn=3)
        self.assertEqual(res1.recipient_ids, ("c1",))
        self.assertEqual(res1.counters_placed, 1)
        self.assertEqual(res1.cards_drawn, 0)

        perms_two = [
            *perms_one,
            {"id": "c4", "zone": "battlefield", "controller": "p1", "entered_battlefield_turn": 3, "type_line": "Creature — Advisor"},
        ]
        res2 = resolve_guinan_activation(perms_two, controller="p1", current_turn=3)
        self.assertEqual(res2.recipient_ids, ("c1", "c4"))
        self.assertEqual(res2.counters_placed, 2)
        self.assertEqual(res2.cards_drawn, 1)


class EntryControlRewardTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Control witness", [
            DeckEntry(leader, 1, "commander"), DeckEntry("Plains", 30),
        ], [leader])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_control_untap_attack_tapped_treasure_and_expiry(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.record import authoritative_state_hash
        name = "Grilka, Widowed Warrior"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name, 1, "commander")], [name]))["cards"]
        self.assertEqual(("fully_playable", "trusted", True),
                         (row["status"], row["trust_level"], row["source_hash_match"]))
        game = self.session(61121221)
        engine = game.engine
        source = self.add(engine, name, zone="hand", ref="widow")
        chosen = self.add(engine, "Grizzly Bears", seat="B", ref="recipient")
        chosen.tapped = True
        own = self.add(engine, "Memnite", ref="own")
        secret = self.add(engine, "Lightning Bolt", seat="C", zone="hand", ref="secret-bolt")
        scenario.prepare_checkpoint(self, game, source, mana={"R": 6})
        self.cast(game, "A", source)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.target")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [own.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [chosen.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[chosen.object_id]
        self.assertEqual(("A", False), (current.controller, current.tapped))
        self.assertTrue({"Haste", "Trample"} <= set(engine._effective_card_data(current)["keywords"]))
        self.assertNotIn(secret.ref, json.dumps(game.packet("spectator", full=True)))
        self.attack(game, [(current, "D")])
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(38, game.state.players["D"].life)
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual([("A", "Treasure Token", True)] * 2,
                         [(c.controller, c.printed_name, c.tapped) for c in tokens])
        self.until(game, lambda s: s.state.active_player == "B")
        current = game.state.cards[chosen.object_id]
        self.assertEqual("B", current.controller)
        self.assertFalse({"Haste", "Trample"} & set(engine._effective_card_data(current)["keywords"]))
        self.replay(game)


if __name__ == "__main__":
    unittest.main()
