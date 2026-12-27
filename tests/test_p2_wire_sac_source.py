from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers

P2_WIRE_SAC_SOURCE_CAPABILITIES: tuple[str, ...] = (
    "activation.cost.exile_graveyard_cards",
    "balance.equalize_lands_hands_creatures",
    "choice.opponent_split_linked_exile",
    "continuous.grant_death_manifest_face_up_nontoken_until_eot",
    "library.search.basic_lands_opponent_lead_count",
    "monarch.become_controller",
    "protection.permanent.from_each_opponent_until_eot",
    "turn_order.reverse.effect",
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.p2_sac_source import (
    CreatureSnapshot,
    P2_SAC_SOURCE_CARDS,
    apply_aeon_engine_reversal,
    apply_tyrite_god_grant,
    apply_tyrite_indestructible_counter,
    grant_protection_from_opponents,
    is_legal_nonbasic_land_target,
    opponent_land_threshold_met,
    plan_balance_step,
    protection_blocks_action,
    resolve_balance_step,
    resolve_coin_of_fate_split,
    resolve_surveyor_scope,
    reverse_turn_order,
    snapshot_whisperwood_grant,
    validate_coin_of_fate_exile_cost,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
)
_PROFILE = "commander_review"

_CAP_SPECS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "turn_order.reverse.effect",
        ("101.4", "103.1", "500.7", "602.2"),
        ("activation.source_zone_change.fixed",),
    ),
    (
        "protection.permanent.from_each_opponent_until_eot",
        ("109.5", "602.2", "702.16", "704.5m"),
        ("activation.source_zone_change.fixed", "target.revalidate_resolution"),
    ),
    (
        "activation.cost.exile_graveyard_cards",
        ("400.3", "602.2"),
        ("activation.source_zone_change.fixed",),
    ),
    (
        "choice.opponent_split_linked_exile",
        ("609.3", "607.2a"),
        ("activation.cost.exile_graveyard_cards",),
    ),
    (
        "monarch.become_controller",
        ("722.1", "722.2"),
        ("activation.source_zone_change.fixed",),
    ),
    (
        "balance.equalize_lands_hands_creatures",
        ("101.4", "602.2", "608.2", "701.17"),
        ("activation.source_zone_change.fixed",),
    ),
    (
        "library.search.basic_lands_opponent_lead_count",
        ("400.7", "602.2", "701.23"),
        ("activation.source_zone_change.fixed",),
    ),
    (
        "continuous.grant_death_manifest_face_up_nontoken_until_eot",
        ("602.2", "611.2c", "701.34"),
        ("activation.source_zone_change.fixed", "keyword_action.manifest.card"),
    ),
)

_WIRED_CARDS: tuple[str, ...] = (
    "Cliffside Rescuer",
    "Coin of Fate",
    "Magus of the Balance",
    "Surveyor's Scope",
    "Whisperwood Elemental",
)


def _registry_with_overrides(
    *,
    tmpdir: Path,
    filename: str,
    status_by_id: dict[str, str],
) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    by_id = {entry["id"]: entry for entry in raw["capabilities"]}
    template = dict(by_id["activation.source_zone_change.fixed"])
    for cap_id, rules, deps in _CAP_SPECS:
        status = status_by_id.get(cap_id, "trusted")
        if cap_id in by_id:
            entry = dict(by_id[cap_id])
            entry["status"] = status
            if status != "trusted" and not entry.get("blockers"):
                entry["blockers"] = ["unpromoted-test-override"]
            elif status == "trusted":
                entry["blockers"] = []
            by_id[cap_id] = entry
        elif status != "absent":
            entry = dict(template)
            entry.update(
                {
                    "id": cap_id,
                    "version": 1,
                    "status": status,
                    "official_rules": list(rules),
                    "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                    "dependencies": list(deps),
                    "implementation_components": ["quorune.compiler.p2_wire_sac_source.P2_FACE_HANDLERS"],
                    "blockers": [] if status == "trusted" else ["unpromoted-test-override"],
                }
            )
            by_id[cap_id] = entry
    raw["capabilities"] = list(by_id.values())
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(load_default_capability_registry().evidence_fingerprint)
    return reg


def _reg_with_caps(tmpdir: Path) -> CapabilityRegistry:
    return _registry_with_overrides(
        tmpdir=tmpdir,
        filename="registry_with_sac_source.json",
        status_by_id={cap_id: "trusted" for cap_id in P2_WIRE_SAC_SOURCE_CAPABILITIES},
    )


def _reg_without_cap(tmpdir: Path, cap_id: str) -> CapabilityRegistry:
    statuses = {cid: "trusted" for cid in P2_WIRE_SAC_SOURCE_CAPABILITIES}
    statuses[cap_id] = "implemented"
    return _registry_with_overrides(
        tmpdir=tmpdir,
        filename=f"registry_without_{cap_id.replace('.', '_')}.json",
        status_by_id=statuses,
    )


class P2WireSacSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not _PINNED_DB.exists():
            raise unittest.SkipTest(f"Pinned catalog DB not found: {_PINNED_DB}")
        cls.db = CardDatabase(_PINNED_DB)

    def test_p2_wire_sac_source_discovery_registers_all_handlers(self) -> None:
        discovered = discover_p2_face_handlers(refresh=True)
        discovered_faces = {
            name
            for handler in discovered
            if handler.source == "p2_wire_sac_source"
            for name in handler.face_names
        }
        discovered_handlers = [
            handler for handler in discovered if handler.source == "p2_wire_sac_source"
        ]
        self.assertNotIn("Aeon Engine", discovered_faces)
        self.assertEqual(discovered_faces, set(_WIRED_CARDS))
        self.assertEqual(len(discovered_handlers), len(_WIRED_CARDS))
        for handler in discovered_handlers:
            self.assertTrue(handler.required_capabilities)

    def test_p2_wire_sac_source_all_cards_exact_with_caps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = _reg_with_caps(Path(tmp))
            for name in P2_SAC_SOURCE_CARDS:
                with self.subTest(card=name):
                    record = self.db.lookup(name)
                    ir = compile_oracle_card(
                        record,
                        capability_registry=reg,
                        capability_profile=_PROFILE,
                    )
                    self.assertEqual(ir.status, "exact")
                    self.assertEqual(ir.material_residuals, ())
                    for face in ir.faces:
                        self.assertTrue(face.exact)
                        for node in face.nodes:
                            self.assertTrue(node.exact)
                            self.assertEqual(
                                node.capability_dependencies,
                                tuple(sorted(node.capability_dependencies)),
                            )
                    programs = generated_programs(
                        self.db,
                        record,
                        capability_registry=reg,
                        capability_profile=_PROFILE,
                    )
                    self.assertTrue(programs)

    def test_p2_wire_sac_source_wired_nodes_lowerable_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reg = _reg_with_caps(Path(tmp))
            for name in ("Aeon Engine", *_WIRED_CARDS):
                with self.subTest(card=name):
                    record = self.db.lookup(name)
                    ir = compile_oracle_card(
                        record,
                        capability_registry=reg,
                        capability_profile=_PROFILE,
                    )
                    wired_nodes = [
                        node
                        for face in ir.faces
                        for node in face.nodes
                        if node.template_id and node.template_id.startswith("p2-")
                    ]
                    if name == "Aeon Engine":
                        self.assertEqual(wired_nodes, [])
                        entry, activated = ir.faces[0].nodes
                        self.assertEqual("zone-entry-state-self-tapped-v1", entry.template_id)
                        self.assertEqual("fixed-reverse-turn-order-v1", activated.template_id)
                        self.assertTrue(entry.lowerable and entry.exact and activated.lowerable and activated.exact)
                        self.assertEqual([{"op": "reverse_turn_order", "version": 1}], list(activated.effects))
                        self.assertIn("turn_order.reverse.effect", activated.capability_dependencies)
                        self.assertIn("activation.source_zone_change.fixed", activated.capability_dependencies)
                        continue
                    self.assertEqual(len(wired_nodes), 1)
                    self.assertFalse(wired_nodes[0].lowerable)
                    self.assertTrue(wired_nodes[0].exact)
                    self.assertTrue(wired_nodes[0].capability_dependencies)

    def test_p2_wire_sac_source_fail_closed_without_registry(self) -> None:
        for name in ("Aeon Engine", *_WIRED_CARDS):
            with self.subTest(card=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile=_PROFILE,
                )
                self.assertNotEqual(ir.status, "exact")
                self.assertTrue(ir.material_residuals)
                if name == "Aeon Engine":
                    blockers = {b for res in ir.material_residuals for b in res.blockers}
                    self.assertIn("capability:turn_order.reverse.effect", blockers)

    def test_p2_wire_sac_source_fail_closed_when_each_cap_untrusted(self) -> None:
        cap_to_card = {
            "turn_order.reverse.effect": "Aeon Engine",
            "protection.permanent.from_each_opponent_until_eot": "Cliffside Rescuer",
            "activation.cost.exile_graveyard_cards": "Coin of Fate",
            "choice.opponent_split_linked_exile": "Coin of Fate",
            "monarch.become_controller": "Coin of Fate",
            "balance.equalize_lands_hands_creatures": "Magus of the Balance",
            "library.search.basic_lands_opponent_lead_count": "Surveyor's Scope",
            "continuous.grant_death_manifest_face_up_nontoken_until_eot": "Whisperwood Elemental",
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            for cap_id, card_name in cap_to_card.items():
                with self.subTest(cap=cap_id, card=card_name):
                    reg = _reg_without_cap(tmpdir, cap_id)
                    record = self.db.lookup(card_name)
                    ir = compile_oracle_card(
                        record,
                        capability_registry=reg,
                        capability_profile=_PROFILE,
                    )
                    self.assertNotEqual(ir.status, "exact")
                    self.assertTrue(ir.material_residuals)
                    blockers = {
                        b for res in ir.material_residuals for b in res.blockers
                    }
                    self.assertIn(f"capability:status:{cap_id}:implemented", blockers)

    def test_p2_wire_sac_source_already_exact_cards_untouched_in_default_registry(self) -> None:
        reg = load_default_capability_registry()
        for name in ("Tectonic Edge", "Tyrite Sanctum"):
            with self.subTest(card=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg,
                    capability_profile=_PROFILE,
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())

    def test_reverse_turn_order_domain_requires_bound_activation(self) -> None:
        from types import SimpleNamespace
        from quorune.errors import GameRuleError
        from quorune.effect_runtime import dispatch_effect
        from quorune.semantic_runtime.context import (
            ReadOnlyHandlerContext, SemanticNodeError, SemanticSourceContext,
        )
        from quorune.semantic_runtime.domain_intent import DomainEffectIntent
        from quorune.semantic_runtime.effect_handlers import DOMAIN_EFFECT_HANDLERS
        from quorune.semantic_runtime.registry_entries import mechanic_runtime_entries

        op = "reverse_turn_order"
        self.assertNotIn(op, {h.operation for h in DOMAIN_EFFECT_HANDLERS})
        handler, = (h for h in mechanic_runtime_entries() if h.operation == op)
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", default_reason="reversal", seats="ABC", active_seats="ABC",
            apnap_order="ACB", source=SemanticSourceContext(
                stack_ref="S1", object_id="clock", logical_object_id="paid",
            ),
        )
        instruction = {"op": op, "version": 1}
        plan = handler.lower(instruction, context)
        intent, = plan.intents
        self.assertIs(type(intent), DomainEffectIntent)
        self.assertEqual(("A", op, handler.handler_id), (intent.actor, intent.operation, plan.handler_id))
        self.assertEqual({**instruction, "stack_ref": "S1", "source_id": "clock",
                          "source_logical_id": "paid"}, dict(intent.effect))
        for bad in ({"actor": "C"}, {"version": True}, {"stack_ref": "S1"}):
            with self.assertRaises(SemanticNodeError):
                handler.lower({**instruction, **bad}, context)
        # Malformed commits must fail before reading game state.
        for bad in (instruction, {**intent.effect, "actor": "B"}, {**intent.effect, "version": True},
                    {**intent.effect, "source_id": None}, {**intent.effect, "op": "extra_turn"}):
            with self.assertRaises(GameRuleError):
                dispatch_effect(object(), bad, actor="A", operation=op, reason="invalid")
        with self.assertRaises(GameRuleError):
            dispatch_effect(SimpleNamespace(state=SimpleNamespace(stack=[])), dict(intent.effect),
                            actor="A", operation=op, reason="stale")

    def test_p2_wire_sac_source_rulings_aeon_engine(self) -> None:
        four_player = ("p1", "p2", "p3", "p4")
        once = apply_aeon_engine_reversal(four_player, active_seat="p1")
        self.assertTrue(once["direction_changed"])
        self.assertEqual(once["previous_next_seat"], "p2")
        self.assertEqual(once["new_next_seat"], "p4")
        # Ruling: reversing again restores original turn order.
        self.assertEqual(reverse_turn_order(once["new_order"]), four_player)
        # Ruling: two-player game has no noticeable turn-order change.
        two_player = apply_aeon_engine_reversal(("p1", "p2"), active_seat="p1")
        self.assertFalse(two_player["direction_changed"])

    def test_p2_wire_sac_source_rulings_cliffside_rescuer(self) -> None:
        # Ruling: opponent snapshot persists even if control later changes.
        grant = grant_protection_from_opponents(
            target_object_id="perm_1",
            target_controller="p1",
            activator="p1",
            opponents=("p2", "p3"),
        )
        self.assertTrue(protection_blocks_action(grant, source_controller="p2", action_kind="target"))
        self.assertTrue(protection_blocks_action(grant, source_controller="p3", action_kind="damage"))
        self.assertFalse(protection_blocks_action(grant, source_controller="p1", action_kind="equip"))

    def test_p2_wire_sac_source_rulings_coin_of_fate(self) -> None:
        exiled = validate_coin_of_fate_exile_cost(
            ("c1", "c2"),
            {
                "c1": frozenset({"Creature"}),
                "c2": frozenset({"Artifact", "Creature"}),
            },
        )
        result = resolve_coin_of_fate_split(
            remaining_exiled_ids=exiled,
            opponent_chosen_for_bottom="c1",
            activator="p1",
            previous_monarch=None,
        )
        self.assertEqual(result.bottom_card_id, "c1")
        self.assertEqual(result.battlefield_card_id, "c2")
        self.assertTrue(result.battlefield_tapped)
        self.assertEqual(result.new_monarch, "p1")
        self.assertTrue(result.monarch_changed)

    def test_p2_wire_sac_source_rulings_magus_of_the_balance(self) -> None:
        # Ruling: if any player controls 0 lands, everyone sacrifices all lands.
        plan = plan_balance_step(
            step="lands",
            object_ids_by_player={"p1": ("l1", "l2"), "p2": ()},
            apnap_order=("p1", "p2"),
        )
        self.assertEqual(plan.minimum_count, 0)
        removed = resolve_balance_step(
            step="lands",
            object_ids_by_player={"p1": ("l1", "l2"), "p2": ()},
            kept_by_player={"p1": (), "p2": ()},
            apnap_order=("p1", "p2"),
        )
        self.assertEqual(removed["p1"], ("l1", "l2"))
        self.assertEqual(removed["p2"], ())

    def test_p2_wire_sac_source_rulings_surveyors_scope(self) -> None:
        # Ruling: X == 0 still searches and shuffles.
        res = resolve_surveyor_scope(
            land_counts_by_player={"p1": 3, "p2": 4, "p3": 4},
            activator="p1",
            selected_card_ids=(),
            library_supertypes={"b1": frozenset({"Basic"})},
            library_types={"b1": frozenset({"Land"})},
        )
        self.assertEqual(res["max_count"], 0)
        self.assertEqual(res["to_battlefield"], ())
        self.assertTrue(res["shuffled"])

    def test_p2_wire_sac_source_rulings_tectonic_edge_and_tyrite_sanctum(self) -> None:
        self.assertTrue(
            opponent_land_threshold_met({"p1": 2, "p2": 4}, activator="p1", opponents=("p2",))
        )
        self.assertTrue(
            is_legal_nonbasic_land_target(supertypes=frozenset(), types=frozenset({"Land"}))
        )
        # Ruling: Tyrite Sanctum can target a legendary creature that is already a God.
        god = apply_tyrite_god_grant(
            supertypes=frozenset({"Legendary"}),
            types=frozenset({"Creature"}),
            subtypes=frozenset({"God"}),
            counters={},
        )
        self.assertIn("God", god["subtypes"])
        self.assertEqual(god["counters"]["+1/+1"], 1)
        ind = apply_tyrite_indestructible_counter(
            subtypes=frozenset({"God"}),
            counters={},
        )
        self.assertEqual(ind["indestructible"], 1)

    def test_p2_wire_sac_source_rulings_whisperwood_elemental(self) -> None:
        # Ruling: snapshot only includes face-up nontoken creatures at resolution.
        grant = snapshot_whisperwood_grant(
            activator="p1",
            battlefield=(
                CreatureSnapshot("c_ok", "p1", is_creature=True, is_face_up=True, is_token=False),
                CreatureSnapshot("c_fd", "p1", is_creature=True, is_face_up=False, is_token=False),
                CreatureSnapshot("c_tok", "p1", is_creature=True, is_face_up=True, is_token=True),
                CreatureSnapshot("c_opp", "p2", is_creature=True, is_face_up=True, is_token=False),
            ),
        )
        self.assertTrue(grant.triggers_for_death("c_ok"))
        self.assertFalse(grant.triggers_for_death("c_fd"))
        self.assertFalse(grant.triggers_for_death("c_tok"))
        self.assertFalse(grant.triggers_for_death("c_opp"))
        self.assertFalse(grant.triggers_for_death("c_later"))


if __name__ == "__main__":
    unittest.main()
