from __future__ import annotations

import json
import unittest
from pathlib import Path

from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.replacement.ordering import ReplacementChoiceRequired, replacement_choice_payload
from native_database_fixture import native_database_teardown


def move_choosing_entry_name(test, engine, card, name):
    with test.assertRaises(ReplacementChoiceRequired) as suspended:
        engine.move_card(card.object_id, "battlefield", controller=card.controller, log=False)
    choice = suspended.exception
    effect_id, = replacement_choice_payload(choice.pending, choice.effects)["card_name_choices"]
    return engine.move_card(
        card.object_id,
        "battlefield",
        controller=card.controller,
        log=False,
        replacement_selections=({"effect_id": effect_id, "card_name": name},),
    )


class LinkedAbilityRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = "A"
        return session.engine

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    def test_contract_traces_every_cr_607_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "linked-abilities.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "607",
                "607.1",
                "607.1a",
                "607.1b",
                "607.1c",
                "607.1d",
                "607.2",
                "607.2a",
                "607.2b",
                "607.2c",
                "607.2d",
                "607.2e",
                "607.2f",
                "607.2g",
                "607.2h",
                "607.2i",
                "607.2j",
                "607.2k",
                "607.2m",
                "607.2n",
                "607.2p",
                "607.2q",
                "607.3",
                "607.4",
                "607.5",
                "607.5a",
            },
            {
                rule_id
                for rule_id in contract["rule_references"]
                if str(rule_id).startswith("607")
            },
        )

    def test_undefined_chosen_name_has_no_effect(self):
        engine = self.make_engine(60701)
        needle = self.card(engine, "A", "Pithing Needle")
        top = self.card(engine, "A", "Sensei's Divining Top")
        move_choosing_entry_name(self, engine, needle, top.printed_name)
        self.assertEqual(top.printed_name, needle.annotations.pop("chosen_name"))
        engine.move_card(
            top.object_id,
            "battlefield",
            controller="A",
            log=False,
        )

        undefined_hints = engine._priority_action_hints("A")
        self.assertTrue(
            any(
                ability.get("s") == top.ref
                for ability in undefined_hints["abilities"]
            )
        )

        needle.annotations["chosen_name"] = (
            "Sensei's Divining Top"
        )
        defined_hints = engine._priority_action_hints("A")
        self.assertFalse(
            any(
                ability.get("s") == top.ref
                for ability in defined_hints["abilities"]
            )
        )

        needle.annotations.pop("chosen_name")
        restored_hints = engine._priority_action_hints("A")
        self.assertTrue(
            any(
                ability.get("s") == top.ref
                for ability in restored_hints["abilities"]
            )
        )

    def test_linked_static_paragraph_scopes_trigger_discovery(self):
        from quorune.semantics import SemanticProgram

        engine = self.make_engine(60728)
        source = self.card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        engine.semantics.put(
            SemanticProgram(
                key=f"{source.oracle_id}:test:607.2h",
                label="CR 607.2h linked paragraph trigger",
                oracle_id=source.oracle_id,
                ability_id="test:607.2h",
                active_zone="battlefield",
                event="test.cr607-para",
                effects=[],
                provenance={"linked_static_paragraph": "p1"},
            )
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{source.oracle_id}:test:607.2h-bad",
                label="CR 607.2h malformed paragraph",
                oracle_id=source.oracle_id,
                ability_id="test:607.2h-bad",
                active_zone="battlefield",
                event="test.cr607-para",
                effects=[],
                provenance={"linked_static_paragraph": ""},
            )
        )
        self.assertEqual([], engine._dispatch_semantic_event("test.cr607-para", {}, sources=[source]))
        self.assertEqual(
            [], engine._dispatch_semantic_event("test.cr607-para", {"authorizing_paragraph": "p2"}, sources=[source]),
        )
        refs = engine._dispatch_semantic_event("test.cr607-para", {"authorizing_paragraph": "p1"}, sources=[source])
        self.assertEqual(1, len(refs))
        engine._grant_priority("A")
        self.assertEqual("CR 607.2h linked paragraph trigger", engine.state.stack[-1].label)


if __name__ == "__main__":
    unittest.main()
