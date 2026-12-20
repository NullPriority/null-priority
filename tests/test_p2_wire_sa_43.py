from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_43 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
DEPTHSHAKER_CAPABILITY = 'trigger.etb.animate_noncreature_artifacts_end_step_sac_lord'
DEPTHSHAKER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-depthshaker-titan"]["nodes"][0]["capability_deps"])
EUMIDIAN_HATCHERY_CAPABILITY = 'land.mana.pay_life_hatchling_counter_dies_insect_tokens'
EUMIDIAN_HATCHERY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-eumidian-hatchery"]["nodes"][0]["capability_deps"])
EUMIDIAN_WASTEWAKER_CAPABILITY = 'trigger.attack.discard_or_sac_draw_per_land_card'
EUMIDIAN_WASTEWAKER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-eumidian-wastewaker"]["nodes"][0]["capability_deps"])
EVENDO_BRUSHRAZER_CAPABILITY = 'trigger.sacrifice_nontoken.linked_exile_play_permission'
EVENDO_BRUSHRAZER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-evendo-brushrazer"]["nodes"][0]["capability_deps"])
EXPLORATION_BROODSHIP_CAPABILITY = 'static.graveyard.once_per_turn_permanent_cast_sac_land'
EXPLORATION_BROODSHIP_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-exploration-broodship"]["nodes"][0]["capability_deps"])
VRASKA_CAPABILITY = 'planeswalker.vraska_betrayals_sting.compleated_treasure_poison'
VRASKA_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-43-vraska-betrayal-s-sting"]["nodes"][0]["capability_deps"])
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_43 import (
    BrushrazerLinkedExileState,
    FAMILY_CARDS,
    TREASURE_MANA_ABILITY,
    WastewakerPlayerChoice,
    activate_eumidian_hatchery_mana,
    can_play_evendo_brushrazer_exiled_card,
    check_exploration_broodship_cast,
    depthshaker_static_keywords,
    evendo_brushrazer_on_sacrifice,
    melee_pump_amount,
    resolve_depthshaker_etb,
    resolve_eumidian_hatchery_death_trigger,
    resolve_eumidian_wastewaker_attack_trigger,
    resolve_vraska_compleated_entry,
    resolve_vraska_poison_difference,
    resolve_vraska_treasure_overwrite,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Vraska, Betrayal's Sting",
        VRASKA_CAPABILITY,
        tuple(c for c in VRASKA_CAPS if c != VRASKA_CAPABILITY),
    ),
    (
        "Depthshaker Titan",
        DEPTHSHAKER_CAPABILITY,
        tuple(c for c in DEPTHSHAKER_CAPS if c != DEPTHSHAKER_CAPABILITY),
    ),
    (
        "Eumidian Hatchery",
        EUMIDIAN_HATCHERY_CAPABILITY,
        tuple(c for c in EUMIDIAN_HATCHERY_CAPS if c != EUMIDIAN_HATCHERY_CAPABILITY),
    ),
    (
        "Eumidian Wastewaker",
        EUMIDIAN_WASTEWAKER_CAPABILITY,
        tuple(c for c in EUMIDIAN_WASTEWAKER_CAPS if c != EUMIDIAN_WASTEWAKER_CAPABILITY),
    ),
    (
        "Evendo Brushrazer",
        EVENDO_BRUSHRAZER_CAPABILITY,
        tuple(c for c in EVENDO_BRUSHRAZER_CAPS if c != EVENDO_BRUSHRAZER_CAPABILITY),
    ),
    (
        "Exploration Broodship",
        EXPLORATION_BROODSHIP_CAPABILITY,
        tuple(c for c in EXPLORATION_BROODSHIP_CAPS if c != EXPLORATION_BROODSHIP_CAPABILITY),
    ),
)


def _strip_cap_and_dependents(caps: list[dict[str, object]], cap_id: str) -> list[dict[str, object]]:
    removed = {cap_id}
    changed = True
    while changed:
        changed = False
        for entry in caps:
            eid = str(entry["id"])
            if eid not in removed and removed.intersection(entry.get("dependencies", ())):  # type: ignore[arg-type]
                removed.add(eid)
                changed = True
    return [entry for entry in caps if str(entry["id"]) not in removed]


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    raw["capabilities"] = _strip_cap_and_dependents(list(raw["capabilities"]), cap_id)
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_with_fragment_caps(*, status: str = "trusted") -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [dict(entry) for entry in raw["capabilities"]]
    by_id = {entry["id"]: entry for entry in caps}
    existing_ids = set(by_id)
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            if status != "trusted":
                by_id[cap_id]["status"] = status
            continue
        entry: dict[str, object] = {
            "id": cap_id,
            "version": 1,
            "status": status,
            "official_rules": ["603.2", "608.2"],
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "dependencies": list(deps),
            "implementation_components": [
                "quorune.compiler.p2_wire_sa_43",
                "quorune.rules.p2_sa_43",
            ],
            "applicability": {
                "summary": f"Dedicated sa-43 lowering for {card_name}.",
                "inputs": ["oracle text matching canonical sa-43 clause"],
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
            "positive_tests": ["test_p2_wire_sa_43_all_cards_exact_with_caps"],
            "negative_tests": ["test_p2_wire_sa_43_all_cards_fail_closed_without_caps"],
            "interaction_tests": ["test_p2_wire_sa_43_vraska_rulings"],
            "multiplayer_tests": ["test_p2_wire_sa_43_eumidian_wastewaker_rulings"],
            "privacy_tests": ["test_p2_wire_sa_43_evendo_brushrazer_rulings"],
            "replay_tests": ["test_p2_wire_sa_43_all_cards_exact_with_caps"],
            "blockers": [],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_43.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
        }
        caps.append(entry)
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSa43Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps(status="trusted")
        cls.reg_implemented = _registry_with_fragment_caps(status="implemented")
        cls.reg_without_cap = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_43_handlers_discovered(self) -> None:
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if h.source.startswith("p2_wire_specs.sa_43_56:sa-43-")]
        self.assertEqual(len(handlers), 6)
        found_names = {name for h in handlers for name in h.face_names}
        self.assertEqual(found_names, {c["name"] for c in FAMILY_CARDS})

    def test_p2_wire_sa_43_all_cards_exact_with_caps(self) -> None:
        preserved_exact: dict[str, set[str]] = {
            "Vraska, Betrayal's Sting": {"front:n2"},
            "Eumidian Wastewaker": {"front:n2"},
            "Evendo Brushrazer": {"front:n3"},
            "Exploration Broodship": {"front:n1", "front:n2", "front:station-symbol-scope", "front:n3"},
        }
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", msg=f"{card_name}: {ir.faces[0].residuals}")
            self.assertEqual(len(ir.faces), 1)
            face = ir.faces[0]
            self.assertTrue(face.exact)
            self.assertEqual(face.residuals, ())
            by_id = {n.node_id: n for n in face.nodes}
            for node_id in preserved_exact.get(card_name, set()):
                self.assertTrue(by_id[node_id].exact)
                self.assertTrue(by_id[node_id].lowerable)
            wired = [n for n in face.nodes if cap_id in n.capability_dependencies]
            self.assertTrue(wired, msg=f"{card_name} has no wired nodes referencing {cap_id}")
            for node in wired:
                self.assertTrue(node.exact)
                self.assertFalse(node.lowerable)

    def test_p2_wire_sa_43_all_cards_fail_closed_without_caps(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            ir_missing = compile_oracle_card(
                card,
                capability_registry=_registry_without_cap(cap_id),
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_missing.status, "exact", msg=card_name)
            blockers_missing = {b for r in ir_missing.faces[0].residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing, msg=card_name)

            ir_none = compile_oracle_card(
                card,
                capability_registry=None,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir_none.status, "exact", msg=card_name)
            blockers_none = {b for r in ir_none.faces[0].residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none, msg=card_name)

    def test_p2_wire_sa_43_implemented_status_fails_closed(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            ir = compile_oracle_card(
                card,
                capability_registry=self.reg_implemented,
                capability_profile="commander_review",
            )
            self.assertNotEqual(ir.status, "exact", msg=card_name)
            blockers = {b for r in ir.faces[0].residuals for b in r.blockers}
            self.assertIn(f"capability:status:{cap_id}:implemented", blockers, msg=card_name)

    def test_p2_wire_sa_43_generated_programs(self) -> None:
        for card_name, _cap_id, _deps in _WIRED_CAP_SPECS:
            card = self.db.lookup(card_name)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(progs, list)
            for prog in progs:
                self.assertTrue(prog.key)
                self.assertEqual(prog.oracle_id, card.oracle_id)

    def test_p2_wire_sa_43_vraska_rulings(self) -> None:
        # Compleated: only Phyrexian life payment reduces loyalty; mana value always 6.
        no_life = resolve_vraska_compleated_entry(phyrexian_life_symbols_paid=0, other_life_paid=4)
        self.assertEqual(no_life.mana_value, 6)
        self.assertEqual(no_life.final_loyalty, 6)

        with_life = resolve_vraska_compleated_entry(
            phyrexian_life_symbols_paid=1,
            other_life_paid=2,
            replacement_multiplier=2,
        )
        self.assertEqual(with_life.mana_value, 6)
        self.assertEqual(with_life.loyalty_after_compleated, 4)
        self.assertEqual(with_life.final_loyalty, 8)

        # -2 Treasure overwrite: keeps supertypes, strips other types/subtypes/abilities.
        ov = resolve_vraska_treasure_overwrite(
            target_id="c1",
            target_supertypes=("Legendary", "Snow"),
            is_creature=True,
        )
        self.assertEqual(ov.supertypes, ("Legendary", "Snow"))
        self.assertEqual(ov.card_types, ("Artifact",))
        self.assertEqual(ov.subtypes, ("Treasure",))
        self.assertEqual(ov.abilities, (TREASURE_MANA_ABILITY,))

        # -9 poison difference: replacement effect caps added counters (e.g. Melira -> 1).
        normal = resolve_vraska_poison_difference(target_player="p2", current_poison=3)
        self.assertEqual((normal.raw_difference, normal.poison_added, normal.final_poison), (6, 6, 9))
        melira = resolve_vraska_poison_difference(
            target_player="p2",
            current_poison=3,
            max_poison_per_event=1,
        )
        self.assertEqual((melira.raw_difference, melira.poison_added, melira.final_poison), (6, 1, 4))
        already_high = resolve_vraska_poison_difference(target_player="p2", current_poison=9)
        self.assertEqual(already_high.poison_added, 0)

    def test_p2_wire_sa_43_depthshaker_titan_rulings(self) -> None:
        animated = resolve_depthshaker_etb(
            controller="p1",
            source_ref="titan-1",
            targets=[
                {"object_id": "veh-1", "controller": "p1", "types": ("Artifact", "Vehicle")},
                {"object_id": "ship-1", "controller": "p1", "types": ("Artifact", "Spacecraft")},
            ],
        )
        self.assertEqual(len(animated), 2)
        for state in animated:
            self.assertEqual((state.base_power, state.base_toughness), (3, 3))
            self.assertFalse(state.counts_as_crewed)
            self.assertFalse(state.overwritten_by_crew)
            self.assertFalse(state.overwritten_by_station)
            self.assertTrue(state.sacrifice_at_next_end_step)

        self.assertEqual(
            depthshaker_static_keywords(
                permanent_controller="p1",
                titan_controller="p1",
                card_types=("Artifact", "Creature"),
            ),
            ("melee", "trample", "haste"),
        )
        self.assertEqual(
            depthshaker_static_keywords(
                permanent_controller="p1",
                titan_controller="p1",
                card_types=("Creature",),
            ),
            (),
        )
        self.assertEqual(melee_pump_amount(3), 3)

    def test_p2_wire_sa_43_eumidian_hatchery_rulings(self) -> None:
        res = activate_eumidian_hatchery_mana(current_life=20, current_hatchling_counters=2)
        self.assertEqual(res.mana_added, {"B": 1})
        self.assertEqual(res.life_paid, 1)
        self.assertEqual(res.hatchling_counters, 3)
        self.assertTrue(res.tapped)

        tokens = resolve_eumidian_hatchery_death_trigger(
            from_zone="battlefield",
            to_zone="graveyard",
            last_known_hatchling_counters=3,
        )
        self.assertEqual(len(tokens), 3)
        self.assertEqual(tokens[0]["subtypes"], ("Insect",))
        self.assertEqual(tokens[0]["keywords"], ("flying",))
        self.assertEqual(
            resolve_eumidian_hatchery_death_trigger(
                from_zone="battlefield",
                to_zone="exile",
                last_known_hatchling_counters=3,
            ),
            (),
        )

    def test_p2_wire_sa_43_eumidian_wastewaker_rulings(self) -> None:
        # Land token & Ashaya-like creature card do NOT count; real land card DOES.
        res = resolve_eumidian_wastewaker_attack_trigger(
            controller="p1",
            defending_player="p2",
            controller_choice=WastewakerPlayerChoice(
                player="p1",
                action="discard",
                object_id="land-1",
                is_token=False,
                card_types_in_graveyard=("Land",),
            ),
            defender_choice=WastewakerPlayerChoice(
                player="p2",
                action="sacrifice",
                object_id="ashaya-1",
                is_token=False,
                card_types_in_graveyard=("Creature",),
            ),
        )
        self.assertEqual(res.order, ("p1", "p2"))
        self.assertEqual(res.land_cards_to_graveyard, 1)
        self.assertEqual(res.cards_drawn_by_controller, 1)

        with self.assertRaises(ValueError):
            resolve_eumidian_wastewaker_attack_trigger(
                controller="p1",
                defending_player="p2",
                controller_choice=WastewakerPlayerChoice(
                    player="p1",
                    action="discard",
                    object_id="none",
                    is_token=False,
                    card_types_in_graveyard=(),
                ),
                defender_choice=WastewakerPlayerChoice(
                    player="p2",
                    action="sacrifice",
                    object_id="tok-1",
                    is_token=True,
                    card_types_in_graveyard=("Land",),
                ),
                controller_hand_size=0,
            )

    def test_p2_wire_sa_43_evendo_brushrazer_rulings(self) -> None:
        state = BrushrazerLinkedExileState(
            source_ref="eb-1",
            controller="p1",
            exiled_card_ids=(),
            sacrificed_nontoken_this_turn=False,
        )
        # Token sacrifice does nothing.
        state = evendo_brushrazer_on_sacrifice(
            state,
            sacrificing_player="p1",
            is_token=True,
            top_library_card_id="top-1",
        )
        self.assertFalse(state.sacrificed_nontoken_this_turn)
        self.assertEqual(state.exiled_card_ids, ())

        state = evendo_brushrazer_on_sacrifice(
            state,
            sacrificing_player="p1",
            is_token=False,
            top_library_card_id="land-top",
        )
        self.assertTrue(
            can_play_evendo_brushrazer_exiled_card(
                state,
                player="p1",
                card_id="land-top",
                card_source_ref="eb-1",
                is_controller_turn=True,
                is_land=True,
                is_main_phase=True,
                stack_empty=True,
                has_land_play_remaining=True,
            )
        )
        # Cannot play land on non-empty stack or without land play remaining.
        self.assertFalse(
            can_play_evendo_brushrazer_exiled_card(
                state,
                player="p1",
                card_id="land-top",
                card_source_ref="eb-1",
                is_controller_turn=True,
                is_land=True,
                is_main_phase=True,
                stack_empty=False,
                has_land_play_remaining=True,
            )
        )

    def test_p2_wire_sa_43_exploration_broodship_rulings(self) -> None:
        ok = check_exploration_broodship_cast(
            caster="p1",
            controller="p1",
            is_controller_turn=True,
            already_used_this_turn=False,
            card_zone="graveyard",
            card_types=("Creature",),
            available_lands_to_sacrifice=1,
            is_main_phase=True,
            stack_empty=True,
        )
        self.assertTrue(ok.allowed)
        self.assertTrue(ok.requires_land_sacrifice)

        # Rejects non-empty stack without flash (timing rules still apply).
        bad_timing = check_exploration_broodship_cast(
            caster="p1",
            controller="p1",
            is_controller_turn=True,
            already_used_this_turn=False,
            card_zone="graveyard",
            card_types=("Creature",),
            available_lands_to_sacrifice=1,
            is_main_phase=True,
            stack_empty=False,
        )
        self.assertFalse(bad_timing.allowed)
        self.assertEqual(bad_timing.reason, "timing_restriction")

        # Rejects sorceries and lands.
        bad_type = check_exploration_broodship_cast(
            caster="p1",
            controller="p1",
            is_controller_turn=True,
            already_used_this_turn=False,
            card_zone="graveyard",
            card_types=("Sorcery",),
            available_lands_to_sacrifice=1,
            is_main_phase=True,
            stack_empty=True,
        )
        self.assertFalse(bad_type.allowed)
        self.assertEqual(bad_type.reason, "must_be_permanent_spell")


if __name__ == "__main__":
    unittest.main()
