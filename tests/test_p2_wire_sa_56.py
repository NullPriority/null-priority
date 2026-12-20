from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_56 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
DISORIENTING_CHOICE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-disorienting-choice"]["nodes"][0]["capability_deps"])
DISORIENTING_CHOICE_DEPS = ('library.search.any_number_land_type_tapped', 'zone.change.destination_replacement')
EXPERIMENTAL_LAB_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-experimental-lab"]["nodes"][0]["capability_deps"])
EXPERIMENTAL_LAB_DEPS = ('counter.characteristic.keyword', 'keyword_action.manifest_dread', 'trigger.event.room_unlock', 'trigger.placement.apnap')
EXPERIMENTAL_LAB_ROOM_ALL_CAPS = ('counter.characteristic.keyword', 'keyword_action.manifest_dread', 'state_query.permanent.face_down_creature', 'trigger.combat_damage.turn_face_up_or_plus_one_counter', 'trigger.event.normalized_damage', 'trigger.event.room_unlock', 'trigger.event.turn_face_up_actor', 'trigger.placement.apnap', 'trigger.unlock_door.manifest_dread_put_two_plus_one_and_trample')
FEAR_OF_BURNING_ALIVE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-fear-of-burning-alive"]["nodes"][0]["capability_deps"])
FEAR_OF_BURNING_ALIVE_DEPS = ('condition.history.graveyard_card_types', 'damage.amount.positive', 'damage.result.player_life', 'damage.trigger.noncombat', 'trigger.event.normalized_damage', 'trigger.placement.apnap')
GLITCH_INTERPRETER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-glitch-interpreter"]["nodes"][0]["capability_deps"])
GLITCH_INTERPRETER_DEPS = ('keyword_action.manifest_dread', 'permanent.return.owner_hand', 'state_query.permanent.face_down_creature', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
INTO_THE_PIT_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-into-the-pit"]["nodes"][0]["capability_deps"])
INTO_THE_PIT_DEPS = ('casting.cost.modifier.fixed_query', 'library.visibility.top.static')
KEFNET_ACTIVATED_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-kefnet-the-mindful"]["nodes"][0]["capability_deps"])
KEFNET_ACTIVATED_DEPS = ('permanent.return.owner_hand', 'zone.draw.library_to_hand')
STAFF_ROOM_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-56-staff-room"]["nodes"][0]["capability_deps"])
STAFF_ROOM_DEPS = ('state_query.permanent.face_down_creature', 'trigger.event.normalized_damage', 'trigger.event.turn_face_up_actor', 'trigger.placement.apnap')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_56 import (
    CAPABILITY_DISORIENTING_CHOICE,
    CAPABILITY_EXPERIMENTAL_LAB,
    CAPABILITY_FEAR_OF_BURNING_ALIVE,
    CAPABILITY_GLITCH_INTERPRETER,
    CAPABILITY_INTO_THE_PIT,
    CAPABILITY_KEFNET_ACTIVATED,
    CAPABILITY_STAFF_ROOM,
    FAMILY_CARDS,
    FAMILY_FACE_NAMES,
    has_delirium,
    manifest_dread,
    resolve_disorienting_choice,
    resolve_experimental_lab_trigger,
    resolve_fear_of_burning_alive_trigger,
    resolve_glitch_interpreter_trigger,
    resolve_kefnet_activated,
    resolve_staff_room_trigger,
    validate_into_the_pit_cast,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Disorienting Choice",
        CAPABILITY_DISORIENTING_CHOICE,
        DISORIENTING_CHOICE_DEPS,
        ("101.4", "115.1a", "608.2", "608.2b", "701.19a"),
    ),
    (
        "Experimental Lab",
        CAPABILITY_EXPERIMENTAL_LAB,
        EXPERIMENTAL_LAB_DEPS,
        ("122.1a", "122.1b", "603.2", "701.62", "709.5e"),
    ),
    (
        "Staff Room",
        CAPABILITY_STAFF_ROOM,
        STAFF_ROOM_DEPS,
        ("122.1a", "603.2", "708.6", "708.7", "709.5f"),
    ),
    (
        "Fear of Burning Alive",
        CAPABILITY_FEAR_OF_BURNING_ALIVE,
        FEAR_OF_BURNING_ALIVE_DEPS,
        ("120.2", "120.3", "207.2c", "603.2", "603.4"),
    ),
    (
        "Glitch Interpreter",
        CAPABILITY_GLITCH_INTERPRETER,
        GLITCH_INTERPRETER_DEPS,
        ("603.2", "603.4", "603.6a", "701.62", "701.62a"),
    ),
    (
        "Into the Pit",
        CAPABILITY_INTO_THE_PIT,
        INTO_THE_PIT_DEPS,
        ("401.5", "601.2", "601.2b", "601.2h"),
    ),
    (
        "Kefnet the Mindful",
        CAPABILITY_KEFNET_ACTIVATED,
        KEFNET_ACTIVATED_DEPS,
        ("121.1", "602.2", "608.2c"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_56",
                    "quorune.rules.p2_sa_56",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-56 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-56 clause"],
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
                "positive_tests": ["test_p2_wire_sa_56_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_56_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_56_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_56_rulings_disorienting_choice"],
                "privacy_tests": ["test_p2_wire_sa_56_rulings_into_the_pit"],
                "replay_tests": ["test_p2_wire_sa_56_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_56.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(missing_cap: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [entry for entry in raw["capabilities"] if entry["id"] != missing_cap]
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id == missing_cap or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_56",
                    "quorune.rules.p2_sa_56",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-56 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-56 clause"],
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
                "positive_tests": ["test_p2_wire_sa_56_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_56_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_56_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_56_rulings_disorienting_choice"],
                "privacy_tests": ["test_p2_wire_sa_56_rulings_into_the_pit"],
                "replay_tests": ["test_p2_wire_sa_56_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_56.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA56Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_56_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-56-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_FACE_NAMES))

    def test_p2_wire_sa_56_all_cards_exact_with_caps(self) -> None:
        expected_caps = (
            ("Disorienting Choice", 0, 0, DISORIENTING_CHOICE_CAPS),
            ("Experimental Lab // Staff Room", 0, 0, EXPERIMENTAL_LAB_CAPS),
            ("Experimental Lab // Staff Room", 1, 0, STAFF_ROOM_CAPS),
            ("Fear of Burning Alive", 0, 1, FEAR_OF_BURNING_ALIVE_CAPS),
            ("Glitch Interpreter", 0, 0, GLITCH_INTERPRETER_CAPS),
            ("Into the Pit", 0, 1, INTO_THE_PIT_CAPS),
            ("Kefnet the Mindful", 0, 2, KEFNET_ACTIVATED_CAPS),
        )
        for name, face_idx, node_idx, caps in expected_caps:
            ir = self._compile(name, self.reg_with_caps)
            face = ir.faces[face_idx]
            self.assertTrue(face.exact, f"{name} face {face.face_name} should be exact with fragment caps")
            self.assertEqual(face.residuals, ())
            node = face.nodes[node_idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(set(node.capability_dependencies), set(caps))

    def test_p2_wire_sa_56_preserves_already_exact_nodes(self) -> None:
        fear = self._compile("Fear of Burning Alive", self.reg_with_caps).faces[0]
        self.assertTrue(fear.nodes[0].exact)
        self.assertTrue(fear.nodes[0].lowerable)
        self.assertEqual(fear.nodes[0].template_id, "damage-each-opponent-v1")

        glitch = self._compile("Glitch Interpreter", self.reg_with_caps).faces[0]
        self.assertTrue(glitch.nodes[1].exact)
        self.assertTrue(glitch.nodes[1].lowerable)
        self.assertEqual(glitch.nodes[1].template_id, "fixed-typed-effect-public-damage-trigger-v1")

        pit = self._compile("Into the Pit", self.reg_with_caps).faces[0]
        self.assertTrue(pit.nodes[0].exact)
        self.assertTrue(pit.nodes[0].lowerable)
        self.assertEqual(pit.nodes[0].template_id, "look-at-own-library-top-v1")

        kefnet = self._compile("Kefnet the Mindful", self.reg_with_caps).faces[0]
        self.assertTrue(kefnet.nodes[0].exact)
        self.assertTrue(kefnet.nodes[0].lowerable)
        self.assertEqual(kefnet.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(kefnet.nodes[1].exact)
        self.assertTrue(kefnet.nodes[1].lowerable)
        self.assertEqual(kefnet.nodes[1].template_id, "intrinsic-public-state-attack-block-unless-v1")

    def test_p2_wire_sa_56_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Disorienting Choice", 0, CAPABILITY_DISORIENTING_CHOICE),
            ("Experimental Lab // Staff Room", 0, CAPABILITY_EXPERIMENTAL_LAB),
            ("Experimental Lab // Staff Room", 1, CAPABILITY_STAFF_ROOM),
            ("Fear of Burning Alive", 0, CAPABILITY_FEAR_OF_BURNING_ALIVE),
            ("Glitch Interpreter", 0, CAPABILITY_GLITCH_INTERPRETER),
            ("Into the Pit", 0, CAPABILITY_INTO_THE_PIT),
            ("Kefnet the Mindful", 0, CAPABILITY_KEFNET_ACTIVATED),
        )
        for name, face_idx, missing_cap in checks:
            ir_missing = self._compile(name, _registry_without_cap(missing_cap))
            face_missing = ir_missing.faces[face_idx]
            self.assertFalse(face_missing.exact, f"{name} must fail closed when {missing_cap} is missing")
            blockers = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", blockers)

            ir_none = self._compile(name, None)
            face_none = ir_none.faces[face_idx]
            self.assertFalse(face_none.exact, f"{name} must fail closed when registry is None")
            none_blockers = {b for r in face_none.residuals for b in r.blockers}
            self.assertIn(f"capability:{missing_cap}", none_blockers)

        self.assertIn(CAPABILITY_EXPERIMENTAL_LAB, EXPERIMENTAL_LAB_ROOM_ALL_CAPS)
        self.assertIn(CAPABILITY_STAFF_ROOM, EXPERIMENTAL_LAB_ROOM_ALL_CAPS)

    def test_p2_wire_sa_56_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_56 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-56" in prog.key for prog in progs))

    def test_p2_wire_sa_56_rulings_disorienting_choice(self) -> None:
        # Turn-order decisions, simultaneous exile, ramp up to remaining count.
        res = resolve_disorienting_choice(
            opponent_order=("p2", "p3", "p4"),
            chosen_targets={
                "p2": {"object_id": "a1", "type_line": "Artifact"},
                "p3": {"object_id": "e1", "type_line": "Enchantment"},
                "p4": None,
            },
            exile_decisions={"p2": True, "p3": False},
            searched_lands=({"object_id": "l1", "type_line": "Basic Land — Forest"},),
        )
        self.assertEqual(res.decision_order, ("p2", "p3"))
        self.assertEqual(res.exiled_simultaneously, ("a1",))
        self.assertEqual(res.remaining_on_battlefield, ("e1",))
        self.assertEqual(res.max_lands_to_search, 1)
        self.assertEqual(res.lands_put_tapped, ("l1",))
        self.assertTrue(res.shuffled_library)

        # If all chosen permanents are exiled, no search or shuffle occurs.
        all_exiled = resolve_disorienting_choice(
            opponent_order=("p2",),
            chosen_targets={"p2": {"object_id": "a1", "type_line": "Artifact"}},
            exile_decisions={"p2": True},
        )
        self.assertEqual(all_exiled.max_lands_to_search, 0)
        self.assertFalse(all_exiled.shuffled_library)

        with self.assertRaises(GameRuleError):
            resolve_disorienting_choice(
                opponent_order=("p2",),
                chosen_targets={"p2": {"object_id": "c1", "type_line": "Creature — Bear"}},
                exile_decisions={"p2": False},
            )

    def test_p2_wire_sa_56_rulings_experimental_lab_and_staff_room(self) -> None:
        # Empty library still counts as manifest dread trigger, adds no counters.
        empty = resolve_experimental_lab_trigger(())
        self.assertTrue(empty.manifest.triggered_manifest_dread)
        self.assertIsNone(empty.target_creature_id)
        self.assertEqual(empty.plus_one_counters_added, 0)

        # Single card in library must be manifested (cannot be sent to graveyard).
        one = manifest_dread(({"object_id": "c1", "type_line": "Creature — Bear"},))
        self.assertEqual(one.manifested_card_id, "c1")
        self.assertIsNone(one.graveyard_card_id)

        # Two cards: manifest one, put other in graveyard, add two +1/+1 and trample counter.
        two = resolve_experimental_lab_trigger(
            (
                {"object_id": "c1", "type_line": "Instant"},
                {"object_id": "c2", "type_line": "Creature — Elf"},
            ),
            choose_index=1,
        )
        self.assertEqual(two.manifest.manifested_card_id, "c2")
        self.assertEqual(two.manifest.graveyard_card_id, "c1")
        self.assertEqual(two.plus_one_counters_added, 2)
        self.assertEqual(two.trample_counters_added, 1)

        # Staff Room: turning face up an instant reveals it and leaves it face down.
        rev = resolve_staff_room_trigger(
            {"object_id": "fd1", "is_face_down": True, "face_up_type_line": "Instant"},
            prefer_turn_face_up=True,
        )
        self.assertFalse(rev.turned_face_up)
        self.assertTrue(rev.revealed_non_permanent_or_noncreature)

        # Staff Room: turning face up a creature keeps tapped state and does not trigger ETB.
        up = resolve_staff_room_trigger(
            {"object_id": "fd2", "is_face_down": True, "face_up_type_line": "Creature — Bear"},
            prefer_turn_face_up=True,
        )
        self.assertTrue(up.turned_face_up)
        self.assertTrue(up.preserves_tapped_state)
        self.assertFalse(up.triggers_etb)

        # Otherwise puts a +1/+1 counter on it.
        ctr = resolve_staff_room_trigger(
            {"object_id": "c3", "is_face_down": False, "type_line": "Creature — Elf"},
            prefer_turn_face_up=True,
        )
        self.assertEqual(ctr.plus_one_counters_added, 1)

    def test_p2_wire_sa_56_rulings_fear_of_burning_alive(self) -> None:
        gy4 = (
            {"type_line": "Artifact"},
            {"type_line": "Creature"},
            {"type_line": "Instant"},
            {"type_line": "Land"},
        )
        gy3 = gy4[:3]
        self.assertTrue(has_delirium(gy4))
        self.assertFalse(has_delirium(gy3))

        # Combat damage does not trigger.
        combat = resolve_fear_of_burning_alive_trigger(
            opponent="p2",
            damage_amount=4,
            is_combat_damage=True,
            source_controlled_by_you=True,
            graveyard_on_trigger=gy4,
            graveyard_on_resolution=gy4,
            target_creature_id="c1",
        )
        self.assertFalse(combat.triggered)

        # Intervening-if fails if delirium lost before resolution.
        lost = resolve_fear_of_burning_alive_trigger(
            opponent="p2",
            damage_amount=4,
            is_combat_damage=False,
            source_controlled_by_you=True,
            graveyard_on_trigger=gy4,
            graveyard_on_resolution=gy3,
            target_creature_id="c1",
        )
        self.assertTrue(lost.triggered)
        self.assertFalse(lost.resolved)
        self.assertEqual(lost.damage_dealt, 0)

        # Noncombat damage deals equal damage to target creature that opponent controls.
        hit = resolve_fear_of_burning_alive_trigger(
            opponent="p2",
            damage_amount=5,
            is_combat_damage=False,
            source_controlled_by_you=True,
            graveyard_on_trigger=gy4,
            graveyard_on_resolution=gy4,
            target_creature_id="c1",
        )
        self.assertTrue(hit.triggered)
        self.assertTrue(hit.resolved)
        self.assertEqual(hit.damage_dealt, 5)

    def test_p2_wire_sa_56_rulings_glitch_interpreter(self) -> None:
        # Won't trigger if you control a face-down permanent on entry.
        no_trig = resolve_glitch_interpreter_trigger(
            face_down_count_on_trigger=1,
            face_down_count_on_resolution=0,
            self_on_battlefield_on_resolution=True,
            library_top_cards=({"object_id": "a"}, {"object_id": "b"}),
        )
        self.assertFalse(no_trig.triggered)

        # Does nothing on resolution if a face-down permanent appears before resolution.
        fizz = resolve_glitch_interpreter_trigger(
            face_down_count_on_trigger=0,
            face_down_count_on_resolution=1,
            self_on_battlefield_on_resolution=True,
            library_top_cards=({"object_id": "a"}, {"object_id": "b"}),
        )
        self.assertTrue(fizz.triggered)
        self.assertFalse(fizz.resolved)

        # If Glitch Interpreter left the battlefield, still manifests dread!
        left = resolve_glitch_interpreter_trigger(
            face_down_count_on_trigger=0,
            face_down_count_on_resolution=0,
            self_on_battlefield_on_resolution=False,
            library_top_cards=({"object_id": "a"}, {"object_id": "b"}),
        )
        self.assertTrue(left.resolved)
        self.assertFalse(left.returned_self_to_hand)
        self.assertIsNotNone(left.manifest)
        self.assertEqual(left.manifest.manifested_card_id, "a")

    def test_p2_wire_sa_56_rulings_into_the_pit(self) -> None:
        bad_land = validate_into_the_pit_cast(
            {"object_id": "l1", "type_line": "Basic Land — Swamp"},
            sacrificed_permanent={"object_id": "t1", "controller": "p1", "type_line": "Artifact — Treasure"},
            controller="p1",
        )
        self.assertFalse(bad_land.legal)
        self.assertEqual(bad_land.reason, "land_cannot_be_cast")

        bad_sac = validate_into_the_pit_cast(
            {"object_id": "s1", "type_line": "Sorcery"},
            sacrificed_permanent={"object_id": "l1", "controller": "p1", "type_line": "Basic Land — Swamp"},
            controller="p1",
        )
        self.assertFalse(bad_sac.legal)
        self.assertEqual(bad_sac.reason, "sacrifice_must_be_nonland")

        ok = validate_into_the_pit_cast(
            {"object_id": "m1", "type_line": "Creature — Horror", "has_disguise": True},
            sacrificed_permanent={"object_id": "t1", "controller": "p1", "type_line": "Artifact — Treasure"},
            controller="p1",
            cast_face_down_with_morph_or_disguise=True,
        )
        self.assertTrue(ok.legal)
        self.assertTrue(ok.cast_face_down)
        self.assertFalse(ok.may_peek_next_top_during_cast)

    def test_p2_wire_sa_56_rulings_kefnet_the_mindful(self) -> None:
        res = resolve_kefnet_activated(
            drawn_card={"object_id": "d1", "type_line": "Instant"},
            controller="p1",
            chosen_land_to_return={
                "object_id": "l1",
                "controller": "p1",
                "owner": "p2",
                "type_line": "Basic Land — Island",
            },
        )
        self.assertEqual(res.drawn_card_id, "d1")
        self.assertTrue(res.choice_made_after_draw)
        self.assertEqual(res.returned_land_id, "l1")
        self.assertEqual(res.returned_to_owner, "p2")

        with self.assertRaises(GameRuleError):
            resolve_kefnet_activated(
                drawn_card={"object_id": "d1", "type_line": "Instant"},
                controller="p1",
                chosen_land_to_return={
                    "object_id": "c1",
                    "controller": "p1",
                    "type_line": "Creature — Bear",
                },
            )
