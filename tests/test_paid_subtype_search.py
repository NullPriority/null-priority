"""CR 608.2h. Lock the mana value and creature types before the sacrifice."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.paid_artifact_library_search import (
    PAID_ARTIFACT_SEARCH_CONTEXT, PaidArtifactSearchReceipt, paid_artifact_search_runtime_dependencies,
)


class PaidSubtypeSearchTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "paid-subtype-search-cards.json"

    def begin(self, game, source, paid):
        self.assert_closed(game, source)
        source.acquired_control_turn_count = -1
        self.prepare(game, mana={"C": 2} if source.printed_name == "Pyre of Heroes" else {})
        self.checkpoint(game)
        ability, = game.engine._activated_abilities(source)
        action = f"activate:{source.ref}:{ability.ability_id}"
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action, "cost_objects": [source.ref], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.play(game, action, cost_objects=[paid.ref], pay="auto")
        return PaidArtifactSearchReceipt.from_dict(game.state.stack[-1].context[PAID_ARTIFACT_SEARCH_CONTEXT])

    def test_sacrifice_search_snapshot_and_private_replay(self):
        for shared in (True, False):
            with self.subTest(shared=shared):
                game = self.session(602171 + int(shared))
                source = self.add(game.engine, "Pyre of Heroes" if shared else "Prime Speaker Vannifar")
                model = self.add(game.engine, "Runeclaw Bear")
                paid = self.add(game.engine, "Centaur Courser")
                paid.annotations["copy_overrides"] = dict(game.engine._copyable_characteristics(model))
                bear = self.add(game.engine, "Alpine Grizzly", zone="library")
                wildcard = self.add(game.engine, "Avian Changeling", zone="library")
                centaur = self.add(game.engine, "Centaur Courser", zone="library", ref="hidden-centaur")
                low = self.add(game.engine, "Grizzly Bears", zone="library")
                receipt = self.begin(game, source, paid)
                self.assertEqual(2, receipt.snapshot.mana_value)
                self.assertEqual(("bear",) if shared else None, receipt.creature_types)
                self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
                expected = {bear.ref, wildcard.ref} if shared else {bear.ref, wildcard.ref, centaur.ref}
                self.assertEqual(expected, {row["id"] for row in options})
                for principal in ("pilot:B", "pilot:C", "spectator"):
                    view = json.dumps(game.packet(principal, full=True))
                    for hidden in (bear, wildcard, centaur, low):
                        self.assertNotIn(hidden.ref, view)
                game = self.replay(game, load=True)
                before = authoritative_state_hash(game.state)
                for wrong in ([low, centaur] if shared else [low]):
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [wrong.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "search_cards": [bear.ref]}).ok)
                self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
                self.replay(game, load=True)

    def test_empty_subtype_and_changeling_payment(self):
        for typeless in (True, False):
            with self.subTest(typeless=typeless):
                game = self.session(602173 + int(typeless))
                source = self.add(game.engine, "Pyre of Heroes")
                if typeless:
                    ref, = game.engine.create_token("A", name="Witness", characteristics={
                        "type_line": "Token Creature", "power": "2", "toughness": "2",
                    }, reason="Typeless creature payment")
                    paid = game.engine._resolve_object("A", ref)
                    found = self.add(game.engine, "Changeling Outcast", zone="library")
                else:
                    paid = self.add(game.engine, "Changeling Outcast")
                    found = self.add(game.engine, "Grizzly Bears", zone="library")
                receipt = self.begin(game, source, paid)
                if typeless:
                    self.assertEqual((), receipt.creature_types)
                else:
                    self.assertIn("bear", receipt.creature_types)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
                self.assertEqual([] if typeless else [found.ref], [row["id"] for row in options])
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "search_cards": []}).ok)
                self.replay(game, load=True)

    def test_price_and_shared_selector_must_agree(self):
        game = self.session(602175)
        source = self.add(game.engine, "Pyre of Heroes")
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event == "activate"]
        from quorune.replacement.immutable import thaw_value

        effects = thaw_value(program.effects)
        del effects[0]["selector"]["share_paid_creature_type"]
        with self.assertRaises(ValueError):
            paid_artifact_search_runtime_dependencies(replace(program, effects=effects))
        record = self.db.lookup("Pyre of Heroes")
        for old, new in (("1 plus", "2 plus"), ("{2}", "{1}"), ("creature type", "card type")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
        with patch("quorune.native_rules.native.paid_sacrifice_search_clause", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)
