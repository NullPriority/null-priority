"""Focused tests for Batch 4 Wave 6 zero-new-capability exact card unlocks."""
from __future__ import annotations

from dataclasses import replace
import os
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_event_trigger_bindings import fixed_public_event_binding_spec
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_trigger_events import ZoneChangeOccurrence, normalized_zone_trigger_events

PINNED_DB = os.environ.get(
    "QUORUNE_PINNED_CARD_DB",
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
)


class Batch4Wave6CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(PINNED_DB)
        cls.addClassCleanup(cls.db.close)

    def test_kothophed_other_owner_permanent_graveyard_exact_strict_and_behavioral(self) -> None:
        record = self.db.lookup("Kothophed, Soul Hoarder", fuzzy=False)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.faces[0].residuals, ())

        programs = generated_programs(
            self.db, record, capability_registry=self.registry, capability_profile="commander_review",
        )
        self.assertEqual(len(programs), 2)
        for prog in programs:
            bound = bind_semantic_program_runtime(
                prog, capability_registry=self.registry, profile="commander_review",
            )
            self.assertTrue(bound["strict"], bound)
            self.assertEqual(bound["blockers"], [])

        trig = programs[1]
        self.assertEqual(trig.event, "permanent.graveyard")
        self.assertEqual(trig.active_zone, "battlefield")
        self.assertEqual(
            dict(trig.event_condition),
            {"field": "owner", "op": "ne", "value": "$source.controller"},
        )
        self.assertEqual(
            [e["op"] for e in trig.effects],
            ["draw", "lose_life"],
        )

        # Negative compiler mutations must not match Kothophed's binding.
        for bad_line in (
            "Whenever a permanent controlled by another player is put into a graveyard from the battlefield, you draw a card and you lose 1 life.",
            "Whenever a permanent owned by another player is exiled from the battlefield, you draw a card and you lose 1 life.",
        ):
            self.assertIsNone(fixed_public_event_binding_spec(bad_line))
        mut = replace(record, oracle_text=record.oracle_text.replace("owned by another player", "controlled by another player"))
        self.assertNotEqual(
            compile_oracle_card(mut, capability_registry=self.registry, capability_profile="commander_review").status,
            "exact",
        )

        # Verify normalized_zone_trigger_events emits owner on permanent.graveyard even when stolen.
        chars = FrozenMap({
            "types": ("creature",),
            "subtypes": (),
            "supertypes": (),
            "colors": (),
            "keywords": (),
            "mana_value": 2.0,
            "power": 2,
            "toughness": 2,
        })

        def make_event(owner, previous_controller):
            occ = ZoneChangeOccurrence(
                object_id="p1",
                card_ref="p1",
                owner=owner,
                origin="battlefield",
                destination="graveyard",
                previous_controller=previous_controller,
                current_controller=owner,
                previous_logical_object_id="lp1",
                current_logical_object_id="lp2",
                zone_change_counter=1,
                token=False,
                card_object=True,
                previous_characteristics=chars,
                current_characteristics=chars,
            )
            events = normalized_zone_trigger_events(occ)
            return next(e for e in events if e.kind == "permanent.graveyard")

        # Opponent-owned permanent stolen by A dying -> owner is B != A -> matches!
        stolen_opp = make_event(owner="B", previous_controller="A")
        self.assertEqual(stolen_opp.context["owner"], "B")
        self.assertNotEqual(stolen_opp.context["owner"], "A")
        # A-owned permanent stolen by B dying -> owner is A == A -> does NOT match!
        stolen_own = make_event(owner="A", previous_controller="B")
        self.assertEqual(stolen_own.context["owner"], "A")


if __name__ == "__main__":
    unittest.main()
