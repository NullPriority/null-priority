from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
GODDRIC_CAPABILITY = 'continuous.ability.fixed_public_state_grant'
GODDRIC_CAPS = ('continuous.characteristics.fixed_public_setting', GODDRIC_CAPABILITY)
KALITAS_CAPABILITY = 'replacement.dies.opponent_nontoken_exile_create_zombie'
KALITAS_CAPS = ('replacement.dies.opponent_nontoken_exile_create_zombie', 'token.creation.fixed_definition', 'zone.change.destination_replacement')
PUGNACIOUS_HAMMERSKULL_CAPABILITY = 'trigger.attack.intervening_if_no_other_dinosaur_stun_counter'
PUGNACIOUS_HAMMERSKULL_CAPS = ('counter.producer.fixed_effect', 'trigger.attack.intervening_if_no_other_dinosaur_stun_counter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SARKHAN_BEHOLD_CAPABILITY = 'trigger.etb.optional_behold_dragon_create_treasure'
SARKHAN_BEHOLD_CAPS = ('token.creation.fixed_definition', 'trigger.etb.optional_behold_dragon_create_treasure', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
SARKHAN_DRAGON_ETB_CAPABILITY = 'trigger.etb.controlled_dragon_counter_become_dragon_flying'
SARKHAN_DRAGON_ETB_CAPS = ('counter.producer.fixed_effect', 'trigger.etb.controlled_dragon_counter_become_dragon_flying', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_12 import (
    FAMILY_CARDS,
    WIRED_CARDS,
    apply_kalitas_death_replacement,
    behold_dragon_candidates,
    evaluate_goddric_characteristics,
    goddric_celebration_active,
    kalitas_can_sacrifice_for_ability,
    resolve_goddric_firebreathing,
    resolve_pugnacious_hammerskull_attack_trigger,
    resolve_sarkhan_dragon_etb_trigger,
    resolve_sarkhan_etb_trigger,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_12_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Goddric, Cloaked Reveler",
        GODDRIC_CAPABILITY,
        tuple(c for c in GODDRIC_CAPS if c != GODDRIC_CAPABILITY),
    ),
    (
        "Kalitas, Traitor of Ghet",
        KALITAS_CAPABILITY,
        tuple(c for c in KALITAS_CAPS if c != KALITAS_CAPABILITY),
    ),
    (
        "Pugnacious Hammerskull",
        PUGNACIOUS_HAMMERSKULL_CAPABILITY,
        tuple(c for c in PUGNACIOUS_HAMMERSKULL_CAPS if c != PUGNACIOUS_HAMMERSKULL_CAPABILITY),
    ),
    (
        "Sarkhan, Dragon Ascendant",
        SARKHAN_BEHOLD_CAPABILITY,
        tuple(c for c in SARKHAN_BEHOLD_CAPS if c != SARKHAN_BEHOLD_CAPABILITY),
    ),
    (
        "Sarkhan, Dragon Ascendant",
        SARKHAN_DRAGON_ETB_CAPABILITY,
        tuple(c for c in SARKHAN_DRAGON_ETB_CAPS if c != SARKHAN_DRAGON_ETB_CAPABILITY),
    ),
)


def _registry_with_fragment_caps(*, status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    expected = {cap_id for _, cap_id, _ in _WIRED_CAP_SPECS}
    if not expected.issubset(entry["id"] for entry in caps):
        raise AssertionError("The production registry is missing a required capability")
    for entry in caps:
        if entry["id"] in expected:
            entry["status"] = status
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    for entry in raw["capabilities"]:
        if cap_id in entry.get("dependencies", ()):
            entry["dependencies"].remove(cap_id)
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA12CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = load_default_capability_registry()
        cls.reg_implemented = _registry_with_fragment_caps(status="implemented")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_12_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-12-")
            for name in handler.face_names
        }
        typed = {"Pugnacious Hammerskull", "Goddric, Cloaked Reveler", "Sarkhan, Dragon Ascendant"}
        self.assertFalse(typed & claimed)
        self.assertEqual(claimed | typed, set(WIRED_CARDS))
        self.assertNotIn("Cemetery Recruitment", claimed)
        self.assertNotIn("Defy Death", claimed)

    def test_p2_wire_sa_12_all_cards_exact_with_caps(self) -> None:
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
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_12_preserves_exact_nodes_untouched(self) -> None:
        cemetery_ir = compile_oracle_card(
            self.db.lookup("Cemetery Recruitment"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        cemetery_nodes = {n.node_id: n for n in cemetery_ir.faces[0].nodes}
        self.assertEqual(
            cemetery_nodes["front:n1"].template_id,
            "fixed-graveyard-return-subtype-draw-v1",
        )
        self.assertTrue(cemetery_nodes["front:n1"].lowerable)

        defy_ir = compile_oracle_card(
            self.db.lookup("Defy Death"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        defy_nodes = {n.node_id: n for n in defy_ir.faces[0].nodes}
        self.assertEqual(
            defy_nodes["front:n1"].template_id,
            "fixed-reanimation-subtype-counters-v1",
        )
        self.assertTrue(defy_nodes["front:n1"].lowerable)

        goddric_ir = compile_oracle_card(
            self.db.lookup("Goddric, Cloaked Reveler"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        goddric_nodes = {n.node_id: n for n in goddric_ir.faces[0].nodes}
        self.assertEqual(goddric_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(goddric_nodes["front:n1"].lowerable)
        self.assertEqual(goddric_nodes["front:n2"].template_id, "continuous-conditional-subtype-grant-v1")
        self.assertTrue(goddric_nodes["front:n2"].lowerable)

        sarkhan = compile_oracle_card(
            self.db.lookup("Sarkhan, Dragon Ascendant"),
            capability_registry=self.reg_with_caps, capability_profile="commander_review",
        )
        self.assertEqual(["optional-behold-subtype-treasure-v1", "controlled-subtype-entry-counter-form-v1"],
                         [node.template_id for node in sarkhan.faces[0].nodes])
        self.assertTrue(all(node.lowerable for node in sarkhan.faces[0].nodes))

        kalitas_ir = compile_oracle_card(
            self.db.lookup("Kalitas, Traitor of Ghet"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        kalitas_nodes = {n.node_id: n for n in kalitas_ir.faces[0].nodes}
        self.assertEqual(kalitas_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(kalitas_nodes["front:n1"].lowerable)
        self.assertEqual(
            kalitas_nodes["front:n3"].template_id,
            "place-fixed-counter-source-permanent-v1",
        )
        self.assertTrue(kalitas_nodes["front:n3"].lowerable)
        self.assertEqual(
            kalitas_nodes["front:n2"].template_id,
            "p2-sa-12-kalitas-death-replacement-v1",
        )
        self.assertFalse(kalitas_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_12_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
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
                if cap_id == GODDRIC_CAPABILITY:
                    self.assertIn('continuous-effect layers and dependencies', none_blockers)
                    self.assertIn('mechanic:haste', none_blockers)
                elif cap_id == PUGNACIOUS_HAMMERSKULL_CAPABILITY:
                    self.assertIn("mechanic:fixed-counter-event-trigger", none_blockers)
                else:
                    self.assertIn(f"capability:{cap_id}", none_blockers)

                ir_impl = compile_oracle_card(
                    record,
                    capability_registry=self.reg_implemented,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_impl.status, "exact")

    def test_p2_wire_sa_12_fragment_schema(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["wave"], "sa-12")
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["capabilities"]), 5)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])
            self.assertTrue(cap["official_rules"])


class P2WireSA12RulesTests(unittest.TestCase):
    def test_p2_wire_sa_12_ruling_goddric_celebration_and_layers(self) -> None:
        # Rulings 17104 & 17105: 2+ nonland ETBs activates Celebration, doesn't scale.
        self.assertFalse(goddric_celebration_active(0))
        self.assertFalse(goddric_celebration_active(1))
        self.assertTrue(goddric_celebration_active(2))
        self.assertTrue(goddric_celebration_active(5))

        inactive = evaluate_goddric_characteristics(
            nonland_permanents_entered_this_turn=1,
            abilities_removed=False,
        )
        self.assertFalse(inactive.celebration_active)
        self.assertEqual(inactive.creature_types, ("Human", "Noble"))
        self.assertEqual((inactive.base_power, inactive.base_toughness), (3, 3))
        self.assertFalse(inactive.has_flying)
        self.assertTrue(inactive.has_haste)
        self.assertFalse(inactive.has_firebreathing)

        active = evaluate_goddric_characteristics(
            nonland_permanents_entered_this_turn=2,
            abilities_removed=False,
        )
        self.assertTrue(active.celebration_active)
        self.assertEqual(active.creature_types, ("Dragon",))
        self.assertEqual((active.base_power, active.base_toughness), (4, 4))
        self.assertTrue(active.has_flying)
        self.assertTrue(active.has_haste)
        self.assertTrue(active.has_firebreathing)

        # Ruling 17102: Losing all abilities keeps Dragon & base 4/4.
        stripped = evaluate_goddric_characteristics(
            nonland_permanents_entered_this_turn=2,
            abilities_removed=True,
        )
        self.assertTrue(stripped.celebration_active)
        self.assertEqual(stripped.creature_types, ("Dragon",))
        self.assertEqual((stripped.base_power, stripped.base_toughness), (4, 4))
        self.assertFalse(stripped.has_flying)
        self.assertFalse(stripped.has_haste)
        self.assertFalse(stripped.has_firebreathing)

        # Ruling 17107: Firebreathing affects only Dragons you control at resolution.
        battlefield = [
            {"object_id": "goddric", "controller": "p1", "type_line": "Legendary Creature — Dragon"},
            {"object_id": "ally_dragon", "controller": "p1", "type_line": "Creature — Dragon"},
            {"object_id": "ally_goblin", "controller": "p1", "type_line": "Creature — Goblin"},
            {"object_id": "opp_dragon", "controller": "p2", "type_line": "Creature — Dragon"},
        ]
        self.assertEqual(
            resolve_goddric_firebreathing(battlefield, controller="p1"),
            ("goddric", "ally_dragon"),
        )

    def test_p2_wire_sa_12_ruling_kalitas_death_replacement(self) -> None:
        # Rulings 71326, 71327, 71329
        dying_batch = [
            {"object_id": "opp_bear", "controller": "p2", "type_line": "Creature — Bear", "is_token": False},
            {"object_id": "opp_token", "controller": "p2", "type_line": "Creature — Soldier", "is_token": True},
            {"object_id": "own_vamp", "controller": "p1", "type_line": "Creature — Vampire", "is_token": False},
            {"object_id": "kalitas", "controller": "p1", "type_line": "Legendary Creature — Vampire Warrior", "is_token": False},
        ]
        res = apply_kalitas_death_replacement(
            dying_batch,
            controller="p1",
            kalitas_on_battlefield_before_event=True,
        )
        self.assertEqual(res.exiled_ids, ("opp_bear",))
        self.assertEqual(res.graveyard_ids, ("opp_token", "own_vamp", "kalitas"))
        self.assertEqual(res.dies_triggered_ids, ("opp_token", "own_vamp", "kalitas"))
        self.assertEqual(res.created_zombie_tokens, 1)

        # Ruling 71328: Kalitas cannot be sacrificed to its own ability even as a Zombie.
        kalitas_as_zombie = {
            "object_id": "kalitas",
            "controller": "p1",
            "type_line": "Legendary Creature — Vampire Warrior Zombie",
        }
        other_zombie = {
            "object_id": "zombie_1",
            "controller": "p1",
            "type_line": "Creature — Zombie",
        }
        opp_vampire = {
            "object_id": "opp_vamp",
            "controller": "p2",
            "type_line": "Creature — Vampire",
        }
        self.assertFalse(
            kalitas_can_sacrifice_for_ability("kalitas", kalitas_as_zombie, controller="p1")
        )
        self.assertTrue(
            kalitas_can_sacrifice_for_ability("kalitas", other_zombie, controller="p1")
        )
        self.assertFalse(
            kalitas_can_sacrifice_for_ability("kalitas", opp_vampire, controller="p1")
        )

    def test_p2_wire_sa_12_ruling_pugnacious_hammerskull(self) -> None:
        # Ruling 69179: checked only at attack declaration, not resolution.
        res_no_dino_then_dino = resolve_pugnacious_hammerskull_attack_trigger(
            declared_with_other_dinosaur=False,
            controls_other_dinosaur_at_resolution=True,
        )
        self.assertTrue(res_no_dino_then_dino.triggered)
        self.assertEqual(res_no_dino_then_dino.stun_counters_added, 1)

        res_dino_then_none = resolve_pugnacious_hammerskull_attack_trigger(
            declared_with_other_dinosaur=True,
            controls_other_dinosaur_at_resolution=False,
        )
        self.assertFalse(res_dino_then_none.triggered)
        self.assertEqual(res_dino_then_none.stun_counters_added, 0)

    def test_p2_wire_sa_12_ruling_sarkhan_behold_and_dragon_etb(self) -> None:
        # Rulings 35927, 35928, 35929
        battlefield = [
            {"object_id": "bf_dragon", "controller": "p1", "type_line": "Creature — Dragon"},
            {"object_id": "opp_dragon", "controller": "p2", "type_line": "Creature — Dragon"},
        ]
        hand = [
            {"object_id": "revealed_dragon", "owner": "p1", "type_line": "Creature — Dragon", "revealed": True},
            {"object_id": "dragonstorm", "owner": "p1", "type_line": "Enchantment"},
        ]
        candidates = behold_dragon_candidates(battlefield, hand, controller="p1")
        self.assertEqual(candidates, ("bf_dragon", "revealed_dragon"))

        beheld = resolve_sarkhan_etb_trigger(
            battlefield,
            hand,
            controller="p1",
            chosen_id="revealed_dragon",
        )
        self.assertTrue(beheld.beheld)
        self.assertEqual(beheld.treasures_created, 1)

        declined = resolve_sarkhan_etb_trigger(
            battlefield,
            hand,
            controller="p1",
            chosen_id=None,
        )
        self.assertFalse(declined.beheld)
        self.assertEqual(declined.treasures_created, 0)

        with self.assertRaises(ValueError):
            resolve_sarkhan_etb_trigger(
                battlefield,
                hand,
                controller="p1",
                chosen_id="dragonstorm",
            )

        etb_hit = resolve_sarkhan_dragon_etb_trigger(
            {"object_id": "new_dragon", "controller": "p1", "type_line": "Creature — Dragon"},
            controller="p1",
        )
        self.assertTrue(etb_hit.triggered)
        self.assertEqual(etb_hit.plus_one_counters_added, 1)
        self.assertEqual(etb_hit.added_subtypes, ("Dragon",))
        self.assertEqual(etb_hit.granted_keywords, ("flying",))

        etb_miss = resolve_sarkhan_dragon_etb_trigger(
            {"object_id": "opp_new_dragon", "controller": "p2", "type_line": "Creature — Dragon"},
            controller="p1",
        )
        self.assertFalse(etb_miss.triggered)
        self.assertEqual(etb_miss.plus_one_counters_added, 0)


from inherited_composition_fixture import InheritedNativeFixture


class DeclarationSubtypeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declaration", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_source_stun_program_requires_the_exact_declaration(self):
        from test_qualified_zone_event_queries import query_record
        from quorune.rules.qualified_attacks import no_other_dinosaur_attack_condition

        record = self.db.lookup("Pugnacious Hammerskull", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual(no_other_dinosaur_attack_condition(), node.event_condition)
        self.assertIn(PUGNACIOUS_HAMMERSKULL_CAPABILITY, node.capability_dependencies)
        self.assertEqual(({"op": "place_counters", "card": "$source.zone_object",
                           "counter": "stun", "amount": 1, "source": "$source"},), node.effects)
        for altered in ("another Elf", "another attacking Dinosaur"):
            neighbor = query_record(record.oracle_text.replace("another Dinosaur", altered))
            other = compile_oracle_card(neighbor, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", other.status)

    def test_other_dinosaur_need_not_attack_and_late_entry_does_not_cancel_stun(self):
        # WotC 2023-11-10. This is a declaration qualification, not an intervening if.
        for mode in ("nonattacker", "foreign", "late", "departed"):
            with self.subTest(mode=mode):
                game = self.session(12211201)
                source = self.add(game.engine, "Pugnacious Hammerskull")
                source.acquired_control_turn_count = -1
                other = self.add(game.engine, "Colossal Dreadmaw", seat="A" if mode == "nonattacker" else "B")
                hidden = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="private-answer")
                self.add(game.engine, "Island", seat="B")
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                # attack() also submits the declaration as the wrong principal and checks rollback.
                self.attack(game, [(source, "C")])
                self.assertEqual(int(mode != "nonattacker"), self.trigger_count(game, source))
                self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:C", full=True)))
                if mode == "late":
                    self.replay(game)
                    game.engine.create_token("A", name="Late Dinosaur", copy_of=other.ref,
                                             reason="Dinosaur entry after declaration")
                    self.checkpoint(game)
                if mode == "departed":
                    self.cast(game, "B", hidden, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[source.object_id].zone)
                game = self.replay(game, load=True)
                if mode != "nonattacker":
                    self.resolve_top(game)
                self.assertEqual(int(mode in ("foreign", "late")),
                                 game.state.cards[source.object_id].counters.get("stun", 0))
                self.replay(game)





class DragonGameplayTests(unittest.TestCase):
    import test_spree_mode_costs as _spree
    import test_self_public_zone_casting as _zone

    register_fixture_cards_on_add = True
    session = _spree.SpreeModeCostRuntimeTests.session
    add = _spree.SpreeModeCostRuntimeTests.add
    prepare = _spree.SpreeModeCostRuntimeTests.prepare
    checkpoint = _spree.SpreeModeCostRuntimeTests.checkpoint
    resolve = _spree.SpreeModeCostRuntimeTests.resolve
    reject = _spree.SpreeModeCostRuntimeTests.reject
    replay = _spree.SpreeModeCostRuntimeTests.replay
    assert_closed = _spree.SpreeModeCostRuntimeTests.assert_closed
    cast = _zone.SelfPublicZoneRuntimeTests.cast

    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(_PINNED_DB)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Dragon witness", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def check_preflight(self, name):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        report = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name, 1, "commander")], [name]))
        row, = report["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["source_hash_match"])
        self.assertEqual("trusted", row["trust_level"])

    def test_celebration_entry_threshold_granted_pump_scope_and_replay(self):
        from quorune.rules.activation.query import activated_abilities
        name = "Goddric, Cloaked Reveler"
        self.check_preflight(name)
        session = self.session(6131221)
        engine = session.engine
        source = self.add(engine, name, zone="hand", ref="reveler")
        first = self.add(engine, "Memnite", zone="hand", ref="zero")
        ally = self.add(engine, "Shivan Dragon", ref="ally")
        enemy = self.add(engine, "Shivan Dragon", seat="B", ref="opposing")
        late = self.add(engine, "Shivan Dragon", zone="hand", ref="private-late")
        self.assert_closed(session, source)
        self.prepare(session, mana={"R": 10})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.assertIsNone(self.resolve(session))
        data = engine._effective_card_data
        self.assertIn("Haste", data(source)["keywords"])
        self.assertNotIn("Flying", data(source)["keywords"])
        self.assertFalse(activated_abilities(engine, source))
        self.assertNotIn(late.ref, json.dumps(session.packet("pilot:B", full=True)))
        self.cast(session, "A", first)
        self.assertIsNone(self.resolve(session))
        self.assertIn("Dragon", data(source)["type_line"])
        self.assertNotIn("Human", data(source)["type_line"])
        self.assertIn("Flying", data(source)["keywords"])
        self.assertEqual(("4", "4"), (data(source)["power"], data(source)["toughness"]))
        action, = [a["id"] for a in engine._priority_action_hints("A")["actions"]
                   if a["id"].startswith("activate:" + source.ref + ":")]
        self.reject(session, action, "B", pay="auto")
        result = session.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(["5", "6", "5", "1"], [data(c)["power"] for c in (source, ally, enemy, first)])
        self.cast(session, "A", late)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("5", data(late)["power"])
        self.replay(session)

    def test_behold_private_decline_battlefield_reveal_and_dragon_entry(self):
        name = "Sarkhan, Dragon Ascendant"
        self.check_preflight(name)
        for mode in ("hand", "battlefield", "decline"):
            with self.subTest(mode=mode):
                session = self.session(6131222)
                engine = session.engine
                source = self.add(engine, name, zone="hand", ref="ascendant")
                hand = self.add(engine, "Shivan Dragon", zone="hand", ref="private-dragon")
                ally = self.add(engine, "Shivan Dragon", ref="ally")
                enemy = self.add(engine, "Shivan Dragon", seat="B", ref="enemy")
                wrong = self.add(engine, "Memnite", zone="hand", ref="not-a-dragon")
                self.assert_closed(session, source)
                self.prepare(session, mana={"R": 10})
                self.checkpoint(session)
                self.cast(session, "A", source)
                self.assertIsNotNone(self.resolve(session))
                packet = session.packet("pilot:A", full=True)
                legal = packet["decision"]["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertEqual({hand.ref, ally.ref}, set(legal))
                for seat in "BCD":
                    self.assertNotIn(hand.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
                for bad in ([wrong.ref], [enemy.ref], [hand.ref, ally.ref]):
                    self.reject(session, "choose", choices={"cards": bad})
                selected = {"hand": [hand.ref], "battlefield": [ally.ref], "decline": []}[mode]
                accepted = session.act("pilot:A", {"action_id": "choose", "choices": {"cards": selected}})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(session))
                # Failed commands can restore the checkpoint into fresh card instances.
                hand = session.state.cards[hand.object_id]
                source = session.state.cards[source.object_id]
                self.assertEqual(mode == "hand", set("ABCD") <= set(hand.known_to))
                data = engine._effective_card_data
                treasures = [c for c in session.state.cards.values() if c.zone == "battlefield"
                             and c.controller == "A" and "Treasure" in data(c)["type_line"]]
                self.assertEqual(int(mode != "decline"), len(treasures))
                self.assertNotIn("Flying", data(source)["keywords"])
                self.assertNotIn("Dragon", data(source)["type_line"])
                if mode == "hand":
                    self.cast(session, "A", hand)
                    self.assertIsNone(self.resolve(session))
                    self.assertEqual(1, source.counters.get("+1/+1"))
                    self.assertIn("Dragon", data(source)["type_line"])
                    self.assertIn("Human", data(source)["type_line"])
                    self.assertIn("Flying", data(source)["keywords"])
                self.replay(session)
                if mode == "hand":
                    engine._finish_cleanup()
                    self.assertNotIn("Dragon", data(source)["type_line"])
                    self.assertNotIn("Flying", data(source)["keywords"])
                    self.assertEqual(1, source.counters.get("+1/+1"))

    def test_celebration_layer_four_and_base_stats_survive_ability_loss(self):
        from quorune.rules.activation.query import activated_abilities
        session = self.session(6131223)
        engine = session.engine
        source = self.add(engine, "Goddric, Cloaked Reveler", zone="hand", ref="celebrant")
        first = self.add(engine, "Memnite", zone="hand", ref="first")
        strip = self.add(engine, "Dress Down", zone="hand", ref="strip")
        self.prepare(session, mana={"R": 3, "U": 2})
        self.checkpoint(session)
        for card in (first, source):
            self.cast(session, "A", card)
            self.assertIsNone(self.resolve(session))
        self.assertTrue(activated_abilities(engine, source))
        self.cast(session, "A", strip)
        self.assertIsNone(self.resolve(session))
        data = engine._effective_card_data(source)
        self.assertIn("Dragon", data["type_line"])
        self.assertEqual(("4", "4"), (data["power"], data["toughness"]))
        self.assertNotIn("Flying", data["keywords"])
        self.assertNotIn("Haste", data["keywords"])
        self.assertFalse(activated_abilities(engine, source))
        self.replay(session)

if __name__ == "__main__":
    unittest.main()
