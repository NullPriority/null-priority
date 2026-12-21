"""Strict unit, ruling, and compiler tests for Sanctuary Blade (C20)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import registry_without_capability, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import _selection_and_replacement_handlers, default_semantic_choice_registry
from quorune.semantic_choices.equipment_attach_chosen_color_protection import (
    SanctuaryBladeColorChoiceHandler,
)
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.equipment_attach_chosen_color_protection import (
    SANCTUARY_BLADE_ANNOTATION_ATTACHED,
    SANCTUARY_BLADE_ANNOTATION_COLOR,
    SANCTUARY_BLADE_ATTACH_OP,
    SANCTUARY_BLADE_CAPABILITY,
    SANCTUARY_BLADE_EVENT_ATTACH_CHOSEN,
    SANCTUARY_BLADE_EVENT_ATTACH_UNCHANGED,
    SANCTUARY_BLADE_EVENT_UNATTACHED,
    SANCTUARY_BLADE_STATIC_OP,
    SANCTUARY_BLADE_STATS_KEY,
    SanctuaryBladeAttachColorIntent,
    SanctuaryBladeStaticIntent,
    bind_equipment_attach_color_effect,
    creature_has_protection_from_color,
    evaluate_sanctuary_blade_static,
    execute_equipment_attach_color_intent,
    get_equipment_attached_ref,
    get_equipment_last_chosen_color,
    project_equipment_color_public_state,
    unattach_equipment_color_state,
)

import os
PINNED_DB = resolve_pinned_card_db()
if not Path(PINNED_DB).is_file():
    _env_db = os.environ.get("QUORUNE_CARD_DB") or os.environ.get("NULL_PRIORITY_CARD_DB")
    if _env_db and Path(_env_db).is_file():
        PINNED_DB = Path(_env_db)
REGISTRY_PATH = Path("quorune/rules/capability-registry.json")
FRAGMENT_PATH = Path("tests/fixtures/cap-fragments/sanctuary_blade.json")
PROFILE = "commander_review"


def _registry_with_fragment() -> CapabilityRegistry:
    base = load_default_capability_registry()
    raw = read_capability_registry_document(REGISTRY_PATH)
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    for entry in fragment["capabilities"]:
        if entry["id"] in by_id:
            caps[by_id[entry["id"]]] = entry
        else:
            caps.append(entry)
    raw = dict(raw)
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _make_card(
    ref: str,
    name: str,
    type_line: str,
    controller: str = "p1",
    zone: str = "battlefield",
) -> SimpleNamespace:
    return SimpleNamespace(
        ref=ref,
        object_id=ref,
        name=name,
        type_line=type_line,
        controller=controller,
        zone=zone,
        annotations={},
    )


def _make_state(*cards: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(
        cards={card.ref: card for card in cards},
        events=[],
        stats={},
    )


def _make_item(
    source_ref: str,
    controller: str = "p1",
    targets: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        ref=f"stack:{source_ref}",
        source_object_id=source_ref,
        controller=controller,
        targets=targets,
    )


class TestSanctuaryBlade(unittest.TestCase):
    def test_fragment_exists_and_valid(self) -> None:
        self.assertTrue(FRAGMENT_PATH.is_file(), f"Missing fragment: {FRAGMENT_PATH}")
        doc = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        caps = doc["capabilities"]
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0]["id"], SANCTUARY_BLADE_CAPABILITY)
        self.assertEqual(caps[0]["status"], "trusted")
        self.assertIn(PROFILE, caps[0]["supported_profiles"])

    def test_wire_spec_discovered_and_handler_registered(self) -> None:
        handlers = discover_p2_face_handlers()
        self.assertTrue(
            any("Sanctuary Blade" in h.face_names for h in handlers),
            "Sanctuary Blade face handler not discovered",
        )
        registered = _selection_and_replacement_handlers()
        self.assertTrue(
            any(isinstance(h, SanctuaryBladeColorChoiceHandler) for h in registered)
        )
        registry = default_semantic_choice_registry()
        self.assertIsNotNone(registry)

    def test_sanctuary_blade_compile_oracle_card_exact_under_fragment_cap(self) -> None:
        reg = _registry_with_fragment()
        with CardDatabase(PINNED_DB) as db:
            rec = db.lookup("Sanctuary Blade")
        ir = compile_oracle_card(
            rec, capability_registry=reg, capability_profile=PROFILE
        )
        self.assertEqual(ir.oracle_id, "ab0dd461-25bc-4374-bed8-72fc2d51b5e1")
        self.assertEqual(ir.status, "exact", f"Residuals: {ir.material_residuals}")
        self.assertEqual(ir.material_residuals, ())
        self.assertEqual(len(ir.faces), 1)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 3)
        for node in face.nodes:
            self.assertTrue(node.exact, f"Node not exact: {node}")
            self.assertEqual(node.residual_ids, ())
        self.assertEqual(
            face.nodes[0].template_id, "equipment-attach-choose-color-v1"
        )
        self.assertEqual(
            face.nodes[1].template_id,
            "equipment-plus-two-zero-protection-last-chosen-color-v1",
        )
        self.assertTrue(face.nodes[0].lowerable)
        self.assertTrue(face.nodes[1].lowerable)

    def test_fail_closed_without_capability_in_registry(self) -> None:
        reg = registry_without_capability(SANCTUARY_BLADE_CAPABILITY)
        with CardDatabase(PINNED_DB) as db:
            rec = db.lookup("Sanctuary Blade")
        ir = compile_oracle_card(
            rec, capability_registry=reg, capability_profile=PROFILE
        )
        self.assertNotEqual(ir.status, "exact")
        self.assertTrue(ir.material_residuals)
        self.assertFalse(ir.faces[0].nodes[0].exact)
        self.assertFalse(ir.faces[0].nodes[1].exact)

    def test_attach_to_creature_prompts_and_grants_plus_two_zero_and_protection(
        self,
    ) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        creature = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, creature)
        handler = SanctuaryBladeColorChoiceHandler()
        item = _make_item("eq1", controller="p1", targets=("c1",))

        bound = bind_equipment_attach_color_effect(
            state, item, {"op": SANCTUARY_BLADE_ATTACH_OP, "player": "$controller"}
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(state, item, bound)
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        self.assertIsNone(prep.auto_continue)
        request = prep.request
        self.assertEqual(request.simultaneous_actors, ("p1",))
        self.assertEqual(request.choice.field_name, "chosen_color")
        self.assertEqual(
            request.choice.legal_values, ("white", "blue", "black", "red", "green")
        )

        completion = handler.complete(
            state, item, prep.continuation_effect, {"chosen_color": "red"}, actor="p1"
        )
        self.assertEqual(len(completion.intents), 1)
        result = execute_equipment_attach_color_intent(state, completion.intents[0])
        self.assertEqual(result["status"], "attached_color_chosen")
        self.assertEqual(result["chosen_color"], "R")
        self.assertEqual(result["chosen_color_name"], "red")
        self.assertEqual(get_equipment_attached_ref(blade), "c1")
        self.assertEqual(get_equipment_last_chosen_color(blade), "R")

        grant = creature.annotations["equipment_static_grants"]["eq1"]
        self.assertEqual(grant["power_bonus"], 2)
        self.assertEqual(grant["toughness_bonus"], 0)
        self.assertEqual(grant["protection_color"], "R")
        self.assertEqual(grant["granted_abilities"], ["protection from red"])

    def test_protection_matches_chosen_color_only(self) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        creature = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, creature)
        execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeAttachColorIntent(
                controller="p1",
                source_ref="eq1",
                target_creature_ref="c1",
                chosen_color="blue",
            ),
        )
        self.assertTrue(creature_has_protection_from_color(blade, ("U",)))
        self.assertTrue(creature_has_protection_from_color(blade, ("blue",)))
        self.assertTrue(creature_has_protection_from_color(blade, ("R", "blue")))
        self.assertFalse(creature_has_protection_from_color(blade, ("R",)))
        self.assertFalse(creature_has_protection_from_color(blade, ("colorless",)))
        self.assertFalse(creature_has_protection_from_color(blade, ()))

    def test_reattach_to_different_creature_prompts_new_color_and_moves_grant(
        self,
    ) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        c2 = _make_card("c2", "Runeclaw Bear", "Creature — Bear")
        state = _make_state(blade, c1, c2)
        handler = SanctuaryBladeColorChoiceHandler()

        # First attach to c1, choose green.
        execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeAttachColorIntent(
                controller="p1",
                source_ref="eq1",
                target_creature_ref="c1",
                chosen_color="green",
            ),
        )
        self.assertIn("eq1", c1.annotations["equipment_static_grants"])

        # Reattach to c2: must prompt and update color to white.
        item2 = _make_item("eq1", controller="p1", targets=("c2",))
        prep2 = handler.prepare(state, item2, {"op": SANCTUARY_BLADE_ATTACH_OP})
        self.assertIsInstance(prep2.request, SemanticChoiceRequest)
        comp2 = handler.complete(
            state, item2, prep2.continuation_effect, "white", actor="p1"
        )
        res2 = execute_equipment_attach_color_intent(state, comp2.intents[0])

        self.assertEqual(res2["status"], "attached_color_chosen")
        self.assertEqual(res2["chosen_color"], "W")
        self.assertEqual(res2["generation"], 2)
        self.assertNotIn("eq1", c1.annotations["equipment_static_grants"])
        grant2 = c2.annotations["equipment_static_grants"]["eq1"]
        self.assertEqual(grant2["power_bonus"], 2)
        self.assertEqual(grant2["protection_color"], "W")
        self.assertEqual(grant2["granted_abilities"], ["protection from white"])

    def test_unattach_clears_grant_and_retains_last_chosen_color(self) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, c1)
        execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeAttachColorIntent(
                controller="p1",
                source_ref="eq1",
                target_creature_ref="c1",
                chosen_color="black",
            ),
        )
        res = unattach_equipment_color_state(state, "eq1")
        self.assertTrue(res["unattached"])
        self.assertEqual(res["previous_target"], "c1")
        self.assertEqual(res["last_chosen_color"], "B")
        self.assertEqual(get_equipment_attached_ref(blade), "")
        self.assertEqual(get_equipment_last_chosen_color(blade), "B")
        self.assertNotIn("eq1", c1.annotations["equipment_static_grants"])
        self.assertFalse(creature_has_protection_from_color(blade, ("B",)))

    def test_ruling_already_attached_same_creature_no_reprompt(self) -> None:
        """2020-04-17 ruling: equipping the creature it's already attached to
        won't let you choose a new color.
        """
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, c1)
        execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeAttachColorIntent(
                controller="p1",
                source_ref="eq1",
                target_creature_ref="c1",
                chosen_color="red",
            ),
        )

        handler = SanctuaryBladeColorChoiceHandler()
        item = _make_item("eq1", controller="p1", targets=("c1",))
        prep = handler.prepare(state, item, {"op": SANCTUARY_BLADE_ATTACH_OP})
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        res = execute_equipment_attach_color_intent(state, prep.preparation_intents[0])
        self.assertEqual(res["status"], "unchanged_already_attached")
        self.assertFalse(res["prompted"])
        self.assertEqual(res["chosen_color"], "R")
        self.assertEqual(get_equipment_last_chosen_color(blade), "R")
        self.assertEqual(state.events[-1].code, SANCTUARY_BLADE_EVENT_ATTACH_UNCHANGED)

    def test_ruling_attached_without_chosen_color_grants_no_protection(self) -> None:
        """2020-04-17 ruling: if attached without a color having been chosen,
        it doesn't grant a protection ability (not protection from colorless).
        """
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        blade.annotations[SANCTUARY_BLADE_ANNOTATION_ATTACHED] = "c1"
        state = _make_state(blade, c1)

        static = evaluate_sanctuary_blade_static(
            last_chosen_color=None, attached_creature_ref="c1"
        )
        self.assertEqual(static["power_bonus"], 2)
        self.assertEqual(static["toughness_bonus"], 0)
        self.assertIsNone(static["protection_color"])
        self.assertEqual(static["granted_abilities"], ())

        self.assertFalse(creature_has_protection_from_color(blade, ("colorless",)))
        self.assertFalse(creature_has_protection_from_color(blade, ("W", "U", "B", "R", "G")))

        res = execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeStaticIntent(
                controller="p1", source_ref="eq1", attached_creature_ref="c1"
            ),
        )
        self.assertEqual(res["status"], "static_applied")
        self.assertEqual(c1.annotations["equipment_static_grants"]["eq1"]["power_bonus"], 2)
        self.assertIsNone(
            c1.annotations["equipment_static_grants"]["eq1"]["protection_color"]
        )
        self.assertEqual(
            c1.annotations["equipment_static_grants"]["eq1"]["granted_abilities"], []
        )

    def test_colorless_and_invalid_choices_rejected(self) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, c1)
        handler = SanctuaryBladeColorChoiceHandler()
        item = _make_item("eq1", controller="p1", targets=("c1",))
        prep = handler.prepare(state, item, {"op": SANCTUARY_BLADE_ATTACH_OP})
        self.assertIsInstance(prep.request, SemanticChoiceRequest)

        for bad in ("colorless", "C", "purple", "", "none"):
            with self.subTest(bad=bad):
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(
                        state,
                        item,
                        prep.continuation_effect,
                        {"chosen_color": bad},
                        actor="p1",
                    )

        with self.assertRaises(SemanticNodeError):
            execute_equipment_attach_color_intent(
                state,
                SanctuaryBladeAttachColorIntent(
                    controller="p1",
                    source_ref="eq1",
                    target_creature_ref="c1",
                    chosen_color="colorless",
                ),
            )
        # Rollback safety: no annotation written on failure.
        self.assertNotIn(SANCTUARY_BLADE_ANNOTATION_COLOR, blade.annotations)
        self.assertNotIn(SANCTUARY_BLADE_ANNOTATION_ATTACHED, blade.annotations)

    def test_wrong_actor_rejected_fail_closed(self) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, c1)
        handler = SanctuaryBladeColorChoiceHandler()
        item = _make_item("eq1", controller="p1", targets=("c1",))
        prep = handler.prepare(state, item, {"op": SANCTUARY_BLADE_ATTACH_OP})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                state,
                item,
                prep.continuation_effect,
                {"chosen_color": "red"},
                actor="p2",
            )

    def test_public_projection_exposes_only_expected_fields(self) -> None:
        blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
        c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
        state = _make_state(blade, c1)
        execute_equipment_attach_color_intent(
            state,
            SanctuaryBladeAttachColorIntent(
                controller="p1",
                source_ref="eq1",
                target_creature_ref="c1",
                chosen_color="W",
            ),
        )
        proj = project_equipment_color_public_state(blade)
        self.assertEqual(
            set(proj.keys()),
            {
                "source_ref",
                "attached_creature_ref",
                "last_chosen_color",
                "last_chosen_color_name",
                "power_bonus",
                "toughness_bonus",
                "protection_color",
                "granted_abilities",
            },
        )
        self.assertEqual(proj["attached_creature_ref"], "c1")
        self.assertEqual(proj["last_chosen_color"], "W")
        self.assertEqual(proj["power_bonus"], 2)
        self.assertEqual(proj["granted_abilities"], ["protection from white"])

    def test_choice_handler_and_runtime_events_deterministic(self) -> None:
        def _run_once() -> tuple[list[str], dict]:
            blade = _make_card("eq1", "Sanctuary Blade", "Artifact — Equipment")
            c1 = _make_card("c1", "Grizzly Bears", "Creature — Bear")
            state = _make_state(blade, c1)
            execute_equipment_attach_color_intent(
                state,
                SanctuaryBladeAttachColorIntent(
                    controller="p1",
                    source_ref="eq1",
                    target_creature_ref="c1",
                    chosen_color="red",
                ),
            )
            unattach_equipment_color_state(state, "eq1")
            kinds = [e.code for e in state.events]
            return kinds, state.stats[SANCTUARY_BLADE_STATS_KEY][0]

        kinds1, stat1 = _run_once()
        kinds2, stat2 = _run_once()
        self.assertEqual(kinds1, kinds2)
        self.assertEqual(
            kinds1,
            [SANCTUARY_BLADE_EVENT_ATTACH_CHOSEN, SANCTUARY_BLADE_EVENT_UNATTACHED],
        )
        self.assertEqual(stat1, stat2)


if __name__ == "__main__":
    unittest.main()
