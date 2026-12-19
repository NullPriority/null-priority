"""Wiring & Scryfall rulings tests for ``quorune/compiler/p2_wire_linked_zone_etb.py``.

Covers auto-discovery via ``P2_FACE_HANDLERS``, positive ``exact`` compilation with
temporary trusted capability registries, fail-closed negative compilation when
capabilities are missing or ``capability_registry=None``, ``generated_programs``
behavior, and official Scryfall rulings edge cases for all five ``p2-fly-etb`` cards.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import make_rules_fixture_session
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.rules.p2_linked_zone_etb import (
    CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN as _CAP_ANGEL,
    CAPABILITY_DAY_CREATURE_DRAGON_SWAP as _CAP_DAY,
    CAPABILITY_DEMANDING_PUNISHER_DAMAGE as _CAP_DEMANDING,
    CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC as _CAP_MALFEGOR,
    CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK as _CAP_OPPORTUNISTIC,
)

_SHARED_TRIGGER_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
ANGEL_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            _CAP_ANGEL,
            "zone.linked_exile_return.batch_ability_pair",
            "zone.change.destination_replacement",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
DAY_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            _CAP_DAY,
            "zone.linked_exile_return.batch_ability_pair",
            "zone.change.destination_replacement",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
DEMANDING_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            _CAP_DEMANDING,
            "damage.amount.positive",
            "choice.affected_player.fixed_sacrifice",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
MALFEGOR_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            _CAP_MALFEGOR,
            "choice.affected_player.fixed_controller_discard",
            "choice.affected_player.fixed_sacrifice",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
OPPORTUNISTIC_DEPS: tuple[str, ...] = tuple(
    sorted(
        {
            _CAP_OPPORTUNISTIC,
            "continuous.control.fixed_resolution",
            *_SHARED_TRIGGER_DEPS,
        }
    )
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_linked_zone_etb import (
    CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN,
    CAPABILITY_DAY_CREATURE_DRAGON_SWAP,
    CAPABILITY_DEMANDING_PUNISHER_DAMAGE,
    CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC,
    CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK,
    DEMANDING_DRAGON_DAMAGE,
    announce_angel_of_serenity_targets,
    build_demanding_dragon_choice_packet,
    build_malfegor_choice_packets,
    is_opportunistic_lock_active,
    opportunistic_blocks_attack_or_block,
    resolve_angel_of_serenity_etb,
    resolve_angel_of_serenity_ltb,
    resolve_day_of_the_dragons_etb,
    resolve_day_of_the_dragons_ltb,
    resolve_demanding_dragon_etb,
    resolve_malfegor_etb,
    resolve_opportunistic_dragon_etb,
)
from quorune.token_creation import create_tokens


CANDIDATE_DB_PATH = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)
REGISTRY_PATH = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"

CARD_CAP_MAP: dict[str, tuple[str, tuple[str, ...]]] = {
    "Angel of Serenity": (CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN, ANGEL_DEPS),
    "Day of the Dragons": (CAPABILITY_DAY_CREATURE_DRAGON_SWAP, DAY_DEPS),
    "Demanding Dragon": (CAPABILITY_DEMANDING_PUNISHER_DAMAGE, DEMANDING_DEPS),
    "Malfegor": (CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC, MALFEGOR_DEPS),
    "Opportunistic Dragon": (CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK, OPPORTUNISTIC_DEPS),
}

FRAGMENT_CAP_SPECS: dict[str, dict[str, object]] = {
    CAPABILITY_ANGEL_MIXED_EXILE_HAND_RETURN: {
        "official_rules": ["115.1", "400.7", "603.5", "607.2a", "608.2b"],
        "dependencies": [
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.linked_exile_return.batch_ability_pair",
        ],
    },
    CAPABILITY_DAY_CREATURE_DRAGON_SWAP: {
        "official_rules": ["111.6", "111.7", "400.7", "607.2a", "701.17a"],
        "dependencies": [
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.linked_exile_return.batch_ability_pair",
        ],
    },
    CAPABILITY_DEMANDING_PUNISHER_DAMAGE: {
        "official_rules": ["115.1", "118.12", "120.2b", "608.2b", "608.2d", "608.2h"],
        "dependencies": [
            "choice.affected_player.fixed_sacrifice",
            "damage.amount.positive",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ],
    },
    CAPABILITY_MALFEGOR_DISCARD_APNAP_SAC: {
        "official_rules": ["101.4", "608.2d", "701.8a", "701.17a"],
        "dependencies": [
            "choice.affected_player.fixed_controller_discard",
            "choice.affected_player.fixed_sacrifice",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ],
    },
    CAPABILITY_OPPORTUNISTIC_SOURCE_LOCK: {
        "official_rules": ["115.1", "508.1c", "509.1b", "611.2b", "613.1b", "613.1f"],
        "dependencies": [
            "continuous.control.fixed_resolution",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        ],
    },
}


def _make_trusted_entry(cap_id: str, spec: dict[str, object]) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "applicability": {
            "summary": f"Temporary trusted test entry for {cap_id}.",
            "inputs": ["p2_linked_zone_etb face handler inputs"],
            "outputs": ["exact IR node with lowerable=False and sorted capability_dependencies"],
            "exclusions": ["untrusted or missing capability registry"],
        },
        "official_rules": list(spec["official_rules"]),
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": list(spec["dependencies"]),
        "implementation_components": ["quorune.compiler.p2_wire_linked_zone_etb.P2_FACE_HANDLERS"],
        "required_evidence": ["positive", "negative", "interaction", "multiplayer", "privacy", "replay"],
        "positive_tests": ["test_p2_wire_linked_zone_etb_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_linked_zone_etb_fail_closed_without_caps_and_none"],
        "interaction_tests": ["test_p2_wire_linked_zone_etb_all_cards_exact_with_caps"],
        "multiplayer_tests": ["test_p2_wire_linked_zone_etb_malfegor_rulings"],
        "privacy_tests": ["test_p2_wire_linked_zone_etb_demanding_dragon_punisher"],
        "replay_tests": ["test_p2_wire_linked_zone_etb_all_cards_exact_with_caps"],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Fail-closed verified by test_p2_wire_linked_zone_etb_fail_closed_without_caps_and_none.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Temporary test registry entry for P2 wire verification.",
        "blockers": [],
    }


def _load_temp_registry(*, include_caps: set[str], omit_caps: set[str] = frozenset()) -> CapabilityRegistry:
    raw = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    filtered = [entry for entry in caps if entry.get("id") not in omit_caps and entry.get("id") not in include_caps]
    for cap_id in sorted(include_caps):
        filtered.append(_make_trusted_entry(cap_id, FRAGMENT_CAP_SPECS[cap_id]))
    raw["capabilities"] = filtered

    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", encoding="utf-8", delete=False) as tmp:
        json.dump(raw, tmp)
        tmp_path = Path(tmp.name)
    try:
        reg = CapabilityRegistry.from_path(tmp_path)
        reg.mark_evidence_verified("0" * 64)
        return reg
    finally:
        tmp_path.unlink(missing_ok=True)


class P2WireLinkedZoneEtbCompilerTests(unittest.TestCase):
    db: CardDatabase
    reg_with_caps: CapabilityRegistry
    default_reg: CapabilityRegistry

    @classmethod
    def setUpClass(cls) -> None:
        if not CANDIDATE_DB_PATH.exists():
            raise unittest.SkipTest(f"Pinned candidate DB not found: {CANDIDATE_DB_PATH}")
        cls.db = CardDatabase(CANDIDATE_DB_PATH)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_caps = _load_temp_registry(include_caps=set(FRAGMENT_CAP_SPECS))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_linked_zone_etb_all_cards_exact_with_caps(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        discovered_faces = {
            name
            for handler in handlers
            if handler.source == "p2_wire_linked_zone_etb"
            for name in handler.face_names
        }
        self.assertEqual(discovered_faces, set(CARD_CAP_MAP))

        for card_name, (_cap_id, expected_deps) in sorted(CARD_CAP_MAP.items()):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name, fuzzy=False)
                self.assertIsNotNone(record)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                face = ir.faces[0]
                self.assertTrue(face.exact)
                wired_nodes = [n for n in face.nodes if n.kind == "triggered_ability"]
                self.assertTrue(wired_nodes)
                for node in wired_nodes:
                    self.assertTrue(node.exact)
                    self.assertFalse(node.lowerable)
                    self.assertEqual(node.capability_dependencies, tuple(sorted(expected_deps)))
                    self.assertEqual(node.residual_ids, ())
                    self.assertTrue(node.template_id and node.template_id.startswith("p2-"))
                if card_name != "Day of the Dragons":
                    flying = face.nodes[0]
                    self.assertTrue(flying.exact)
                    self.assertTrue(flying.lowerable)
                    self.assertEqual(flying.template_id, "printed-keyword-list-v1")

    def test_p2_wire_linked_zone_etb_fail_closed_without_caps_and_none(self) -> None:
        for card_name, (cap_id, _deps) in sorted(CARD_CAP_MAP.items()):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name, fuzzy=False)
                reg_without_cap = _load_temp_registry(include_caps=set(), omit_caps={cap_id})

                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_without_cap,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                self.assertTrue(ir_missing.material_residuals)
                missing_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                self.assertTrue(ir_none.material_residuals)
                none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
                self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_linked_zone_etb_generated_programs_contract(self) -> None:
        for card_name in sorted(CARD_CAP_MAP):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name, fuzzy=False)
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                # Dedicated p2_linked_zone_etb trigger nodes have lowerable=False, so no
                # bogus generic SemanticProgram is emitted for them.
                for prog in programs:
                    self.assertNotIn("p2_linked_zone_etb", str(getattr(prog, "effects", "")))


class P2WireLinkedZoneEtbRulingsTests(unittest.TestCase):
    db: CardDatabase
    deck_a: DeckDefinition
    deck_b: DeckDefinition
    prepared_rules: dict[int, object]

    @classmethod
    def setUpClass(cls) -> None:
        if not CANDIDATE_DB_PATH.exists():
            raise unittest.SkipTest(f"Pinned candidate DB not found: {CANDIDATE_DB_PATH}")
        cls.db = CardDatabase(CANDIDATE_DB_PATH)
        cls.deck_a = DeckDefinition(
            "P2 Wire Linked A",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
            ["Isamaru, Hound of Konda"],
        )
        cls.deck_b = DeckDefinition(
            "P2 Wire Linked B",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Mountain", 40)],
            ["Isamaru, Hound of Konda"],
        )
        cls.prepared_rules = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int = 20261219, *, players: int = 4):
        return make_rules_fixture_session(
            self.db,
            self.deck_a,
            self.deck_b,
            seed=seed,
            players=players,
            prepared_rules_by_players=self.prepared_rules,
        )

    def _add_card(
        self,
        engine,
        name: str,
        *,
        owner: str = "A",
        controller: str | None = None,
        zone: str = "battlefield",
        ref: str | None = None,
    ) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        card_ref = ref or engine._next_ref("REF")
        oid = card_ref
        ctrl = controller or owner
        card = CardInstance(
            object_id=oid,
            ref=card_ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
        )
        engine.state.cards[card_ref] = card
        zone_seat = ctrl if zone == "battlefield" else owner
        engine.state.players[zone_seat].zones[zone].append(card_ref)
        return card

    def test_p2_wire_linked_zone_etb_angel_of_serenity_rulings(self) -> None:
        # Rulings 2012-10-01 & 2013-01-24:
        # - Leaving battlefield before ETB resolves => LTB does nothing, ETB still exiles indefinitely.
        # - Battlefield target that dies before ETB resolves => new graveyard incarnation is illegal.
        # - Zero targets allowed and optional "you may" exile choice at resolution.
        engine = self._session().engine
        angel = self._add_card(engine, "Angel of Serenity", owner="A")
        src_id = ContinuousObjectIdentity(angel.object_id, angel.logical_object_id)
        battle_target = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield")
        dying_target = self._add_card(engine, "Llanowar Elves", owner="B", zone="battlefield")
        gy_target = self._add_card(engine, "Savannah Lions", owner="B", zone="graveyard")

        self.assertEqual(
            announce_angel_of_serenity_targets(engine, source_identity=src_id, target_refs=(), actor="A"),
            (),
        )
        bindings = announce_angel_of_serenity_targets(
            engine,
            source_identity=src_id,
            target_refs=(battle_target.ref, dying_target.ref, gy_target.ref),
            actor="A",
        )
        # Decline optional exile at resolution.
        declined = resolve_angel_of_serenity_etb(
            engine, source_identity=src_id, controller="A", target_bindings=bindings, exile_choice=False
        )
        self.assertEqual(declined.exiled_refs, ())
        self.assertEqual(battle_target.zone, "battlefield")

        # Simulate Angel leaving battlefield (LTB does nothing) and dying_target moving to graveyard.
        angel.zone = "graveyard"
        self.assertEqual(resolve_angel_of_serenity_ltb(engine, source_identity=src_id, controller="A"), ())
        dying_target.zone = "graveyard"
        dying_target.zone_change_counter += 1

        result = resolve_angel_of_serenity_etb(
            engine, source_identity=src_id, controller="A", target_bindings=bindings, exile_choice=True
        )
        self.assertIn(battle_target.ref, result.exiled_refs)
        self.assertIn(gy_target.ref, result.exiled_refs)
        self.assertEqual(result.illegal_target_refs, (dying_target.ref,))
        self.assertEqual(dying_target.zone, "graveyard")

    def test_p2_wire_linked_zone_etb_day_of_the_dragons_rulings(self) -> None:
        # Rulings 2017-11-17:
        # - Token creatures count toward Dragon tokens created, but do not return on LTB.
        # - Nontoken exiled creatures return even if Dragon tokens already left the battlefield.
        engine = self._session().engine
        day = self._add_card(engine, "Day of the Dragons", owner="A")
        src_id = ContinuousObjectIdentity(day.object_id, day.logical_object_id)
        bear = self._add_card(engine, "Grizzly Bears", owner="A", zone="battlefield")
        create_tokens(
            engine,
            "A",
            name="Soldier",
            quantity=1,
            characteristics={"type_line": "Token Creature — Soldier", "colors": ["W"], "power": "1", "toughness": "1"},
            reason="test token",
        )
        etb = resolve_day_of_the_dragons_etb(engine, source_identity=src_id, controller="A")
        self.assertEqual(etb.exiled_count, 2)
        self.assertEqual(len(etb.created_dragon_refs), 2)
        self.assertEqual(len(etb.linked_identities), 1)
        # Remove Dragon tokens before LTB.
        for dragon_ref in etb.created_dragon_refs:
            for card in engine.state.cards.values():
                if card.ref == dragon_ref:
                    card.zone = "graveyard"
        ltb = resolve_day_of_the_dragons_ltb(engine, source_identity=src_id, controller="A")
        self.assertEqual(ltb.sacrificed_dragon_refs, ())
        self.assertEqual(ltb.returned_refs, (bear.ref,))
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.controller, "A")

    def test_p2_wire_linked_zone_etb_demanding_dragon_punisher(self) -> None:
        engine = self._session().engine
        dragon = self._add_card(engine, "Demanding Dragon", owner="A")
        src_id = ContinuousObjectIdentity(dragon.object_id, dragon.logical_object_id)
        opp_creature = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield")

        packet = build_demanding_dragon_choice_packet(engine, controller="A", target_opponent="B")
        self.assertEqual(packet["visible_to"], ("B",))
        self.assertEqual(packet["damage_if_declined"], DEMANDING_DRAGON_DAMAGE)
        self.assertIn(opp_creature.ref, packet["legal_refs"])

        # Sacrifice prevents 5 damage.
        res_sac = resolve_demanding_dragon_etb(
            engine,
            source_identity=src_id,
            controller="A",
            target_opponent="B",
            sacrifice_ref=opp_creature.ref,
        )
        self.assertEqual(res_sac.damage_dealt, 0)
        self.assertEqual(res_sac.sacrificed_ref, opp_creature.ref)

        # Declining deals 5 damage even if Demanding Dragon already left play.
        engine.state.players["A"].zones["battlefield"].remove(dragon.ref)
        dragon.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(dragon.ref)
        res_dmg = resolve_demanding_dragon_etb(
            engine,
            source_identity=src_id,
            controller="A",
            target_opponent="B",
            sacrifice_ref=None,
        )
        self.assertEqual(res_dmg.damage_dealt, DEMANDING_DRAGON_DAMAGE)

    def test_p2_wire_linked_zone_etb_malfegor_rulings(self) -> None:
        # Rulings 2017-11-17:
        # - Mandatory discard even when opponents have fewer creatures than cards discarded.
        # - Opponents choose in APNAP order and sacrifice simultaneously.
        engine = self._session().engine
        for existing_ref in list(engine.state.players["A"].zones["hand"]):
            engine.state.players["A"].zones["hand"].remove(existing_ref)
            engine.state.cards[existing_ref].zone = "library"
            engine.state.players["A"].zones["library"].append(existing_ref)
        self._add_card(engine, "Plains", owner="A", zone="hand")
        self._add_card(engine, "Swamp", owner="A", zone="hand")
        opp_b = self._add_card(engine, "Grizzly Bears", owner="B", zone="battlefield")
        self._add_card(engine, "Llanowar Elves", owner="C", zone="battlefield")

        packets = build_malfegor_choice_packets(engine, controller="A", discarded_count=2)
        self.assertEqual(len(packets), 3)
        by_opp = {p["recipient"]: p for p in packets}
        self.assertEqual(by_opp["B"]["required_count"], 1)
        self.assertEqual(by_opp["C"]["required_count"], 1)
        self.assertEqual(by_opp["D"]["required_count"], 0)

        res = resolve_malfegor_etb(
            engine,
            controller="A",
            opponent_sacrifice_choices={
                "B": (opp_b.ref,),
                "C": (next(c.ref for c in engine.state.cards.values() if c.owner == "C" and c.printed_name == "Llanowar Elves"),),
                "D": (),
            },
        )
        self.assertEqual(res.discarded_count, 2)
        self.assertEqual(len(res.sacrificed_by_opponent["B"]), 1)
        self.assertEqual(len(res.sacrificed_by_opponent["C"]), 1)
        self.assertEqual(res.sacrificed_by_opponent["D"], ())

    def test_p2_wire_linked_zone_etb_opportunistic_dragon_rulings(self) -> None:
        # Rulings 2019-10-04:
        # - Leaving battlefield before resolution does nothing.
        # - Lock stays active if Dragon or kidnapped permanent changes controller.
        engine = self._session().engine
        dragon = self._add_card(engine, "Opportunistic Dragon", owner="A")
        src_id = ContinuousObjectIdentity(dragon.object_id, dragon.logical_object_id)
        artifact = self._add_card(engine, "Sol Ring", owner="B", zone="battlefield")

        dragon.zone = "graveyard"
        self.assertIsNone(
            resolve_opportunistic_dragon_etb(
                engine, source_identity=src_id, controller="A", target_ref=artifact.ref
            )
        )
        self.assertFalse(opportunistic_blocks_attack_or_block(engine, artifact))

        dragon.zone = "battlefield"
        lock = resolve_opportunistic_dragon_etb(
            engine, source_identity=src_id, controller="A", target_ref=artifact.ref
        )
        self.assertIsNotNone(lock)
        assert lock is not None
        self.assertTrue(is_opportunistic_lock_active(engine, lock))
        self.assertTrue(opportunistic_blocks_attack_or_block(engine, artifact))

        # Another player steals the kidnapped permanent; lock remains active while Dragon stays.
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=engine._next_ref("CE"),
                source_id=artifact.object_id,
                layer=Layer.CONTROL,
                sublayer="2",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation(op="set_controller", value="C"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(ContinuousObjectIdentity(artifact.object_id, artifact.logical_object_id),),
            ),
        )
        self.assertTrue(is_opportunistic_lock_active(engine, lock))
        self.assertTrue(opportunistic_blocks_attack_or_block(engine, artifact))

        # Once Dragon leaves the battlefield, lock expires.
        dragon.zone = "graveyard"
        self.assertFalse(is_opportunistic_lock_active(engine, lock))
        self.assertFalse(opportunistic_blocks_attack_or_block(engine, artifact))


if __name__ == "__main__":
    unittest.main()
