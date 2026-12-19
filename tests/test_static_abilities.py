from __future__ import annotations

import json
import unittest
from pathlib import Path

from common import keep_all, load_assets, make_session, find_fixture_card


class StaticAbilityRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls._prepared_rules_by_players.clear()
        cls.db.close()

    def make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            prepared_rules_by_players=self._prepared_rules_by_players,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = "A"
        return session.engine

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    @staticmethod
    def prepare_main(engine, seat: str = "A") -> None:
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine.state.pending_decision = None

    @staticmethod
    def resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def test_contract_traces_every_cr_604_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "handling-static-abilities.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "604",
                "604.1",
                "604.2",
                "604.3",
                "604.3a",
                "604.4",
                "604.5",
                "604.6",
                "604.7",
            },
            {
                rule_id
                for rule_id in contract["rule_references"]
                if str(rule_id).startswith("604")
            },
        )

    def test_battlefield_static_effect_stops_when_source_leaves(self):
        engine = self.make_engine(60401)
        padeem = self.card(
            engine,
            "A",
            "Padeem, Consul of Innovation",
        )
        ring = self.card(engine, "A", "Sol Ring")
        engine.move_card(
            padeem.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(
            ring.object_id,
            "battlefield",
            controller="A",
            log=False,
        )

        self.assertIn(
            "Hexproof",
            engine._effective_card_data(ring)["keywords"],
        )
        engine.move_card(padeem.object_id, "graveyard", log=False)
        self.assertNotIn(
            "Hexproof",
            engine._effective_card_data(ring)["keywords"],
        )

    def test_moving_equipment_moves_its_static_effect(self):
        engine = self.make_engine(60402)
        greaves = self.card(engine, "A", "Lightning Greaves")
        mishra = self.card(engine, "A", "Mishra, Eminent One")
        engineer = self.card(engine, "A", "Goblin Engineer")
        for permanent in (greaves, mishra, engineer):
            engine.move_card(
                permanent.object_id,
                "battlefield",
                controller="A",
                log=False,
            )
        self.prepare_main(engine)

        engine._activate(
            "A",
            {
                "source": greaves.ref,
                "ability": "ab2",
                "targets": [mishra.ref],
            },
        )
        self.resolve_top(engine)
        self.assertIn(
            "Shroud",
            engine._effective_card_data(mishra)["keywords"],
        )
        self.assertNotIn(
            "Shroud",
            engine._effective_card_data(engineer)["keywords"],
        )

        self.prepare_main(engine)
        engine._activate(
            "A",
            {
                "source": greaves.ref,
                "ability": "ab2",
                "targets": [engineer.ref],
            },
        )
        self.resolve_top(engine)

        self.assertNotIn(
            "Shroud",
            engine._effective_card_data(mishra)["keywords"],
        )
        self.assertIn(
            "Shroud",
            engine._effective_card_data(engineer)["keywords"],
        )
        self.assertEqual(engineer.object_id, greaves.attached_to)

    def test_suppression_and_blink_recompute_from_current_provider(self):
        from quorune.continuous_effect_model import (
            ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
            ContinuousObjectIdentity, ContinuousOperation, Layer,
        )
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.object_predicate import ObjectQuerySpec

        engine = self.make_engine(60407)
        source = self.card(engine, "A", "Padeem, Consul of Innovation")
        first = self.card(engine, "A", "Sol Ring")
        second_ref, = engine.create_token(
            "B", name="Artifact witness", characteristics={"type_line": "Token Artifact"},
        )
        second = next(card for card in engine.state.cards.values() if card.ref == second_ref)
        for card in (source, first):
            engine.move_card(card.object_id, "battlefield", controller=card.owner, log=False)

        def granted():
            return tuple("Hexproof" in engine._effective_card_data(card)["keywords"] for card in (first, second))

        self.assertEqual((True, False), granted())
        identity = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        commit_continuous_effect(engine.state, ContinuousEffect(
            effect_id="suppress-source", source_id=first.object_id, layer=Layer.ABILITY, sublayer="6",
            timestamp=engine._next_zone_timestamp(), operations=(ContinuousOperation("remove_all_abilities"),),
            origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)), locked_objects=(identity,),
        ))
        self.assertEqual((False, False), granted())
        engine.move_card(source.object_id, "exile", log=False)
        self.assertEqual((False, False), granted())
        engine.move_card(source.object_id, "battlefield", controller="B", log=False)
        self.assertNotEqual(identity.logical_object_id, source.logical_object_id)
        self.assertEqual((False, True), granted())

    def test_moving_aura_and_fortification_rebind_untargeted_effects(self):
        from quorune.attachments import attach_objects, attached_object_identity
        from quorune.compiler.continuous_templates import attached_fixed_characteristics_handler
        from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
        from quorune.model import CardInstance
        from quorune.semantic_runtime import AttachedFixedCharacteristicsHandler, ContinuousEffectSourceContext

        for line, kind in (("Enchanted creature has flying.", "Creature"),
                           ("Fortified land has flying.", "Land")):
            with self.subTest(line=line):
                cards = {
                    name: CardInstance(name, name, name, name, "A", "A", "battlefield")
                    for name in ("source", "first", "second")
                }
                source = cards["source"]
                compiled = attached_fixed_characteristics_handler(line)
                self.assertIsNotNone(compiled)

                def abilities():
                    current = ContinuousEffectSourceContext(
                        source_object_id=source.object_id, source_ref=source.ref,
                        source_controller=source.controller, source_timestamp=source.zone_timestamp,
                        component_id="test:attached:0", attached_object=attached_object_identity(cards, source),
                    )
                    effects = AttachedFixedCharacteristicsHandler().lower(dict(compiled[1]), current)
                    values = []
                    for target in (cards["first"], cards["second"]):
                        state = CharacteristicState(
                            name=target.printed_name, controller="A", card_types={kind}, abilities=["Shroud"],
                        )
                        result = evaluate_continuous_effects(state, effects, context={
                            "object_id": target.object_id, "logical_object_id": target.logical_object_id,
                            "zone": "battlefield", "owner": "A",
                        })
                        values.append(set(result.characteristics["abilities"]))
                    return values

                attach_objects(cards, source, cards["first"], source_timestamp=5)
                self.assertEqual([{"Flying", "Shroud"}, {"Shroud"}], abilities())
                attach_objects(cards, source, cards["second"], source_timestamp=6)
                self.assertEqual([{"Shroud"}, {"Flying", "Shroud"}], abilities())
                source.phased_out = True
                self.assertEqual([{"Shroud"}, {"Shroud"}], abilities())


if __name__ == "__main__":
    unittest.main()
