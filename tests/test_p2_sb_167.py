"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-167`` (``p2-b4-47``).

Covers 2 cards:
1. Karmic Justice (``9ea58595-fcb9-455c-9558-b6a3fb2b83c5``)
   - ``Whenever a spell or ability an opponent controls destroys a noncreature
     permanent you control, you may destroy target permanent that opponent
     controls.``
2. Seal of the Guildpact (``9a2d60bc-3024-4a1b-ad74-81645fd227c4``)
   - ``As this artifact enters, choose two colors.``
   - ``Each spell you cast costs {1} less to cast for each of the chosen colors
     it is.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.static_control_karmic_seal_choices import (
    KarmicJusticeChoiceHandler,
    SealOfTheGuildpactChooseColorsChoiceHandler,
    SealOfTheGuildpactCostReductionChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.static_control_08_runtime import (
    KARMIC_JUSTICE_CAPABILITY,
    KARMIC_JUSTICE_DECLINED_EVENT,
    KARMIC_JUSTICE_EVENT,
    KARMIC_JUSTICE_HANDLER_ID,
    KARMIC_JUSTICE_INDESTRUCTIBLE_EVENT,
    KARMIC_JUSTICE_NAME,
    KARMIC_JUSTICE_OP,
    KARMIC_JUSTICE_ORACLE_ID,
    KARMIC_JUSTICE_STATS_KEY,
    KARMIC_JUSTICE_TEMPLATE_ID,
    P2_B4_47_INTENT_TYPES,
    P2_B4_47_OPS,
    SEAL_CHOOSE_COLORS_CAPABILITY,
    SEAL_CHOOSE_COLORS_EVENT,
    SEAL_CHOOSE_COLORS_HANDLER_ID,
    SEAL_CHOOSE_COLORS_OP,
    SEAL_CHOOSE_COLORS_TEMPLATE_ID,
    SEAL_CHOICE_ANNOTATION,
    SEAL_CHOICE_STATS_KEY,
    SEAL_COST_REDUCTION_CAPABILITY,
    SEAL_COST_REDUCTION_EVENT,
    SEAL_COST_REDUCTION_HANDLER_ID,
    SEAL_COST_REDUCTION_OP,
    SEAL_COST_REDUCTION_TEMPLATE_ID,
    SEAL_OF_THE_GUILDPACT_NAME,
    SEAL_OF_THE_GUILDPACT_ORACLE_ID,
    KarmicJusticeDestroyIntent,
    SealOfTheGuildpactChooseColorsIntent,
    SealOfTheGuildpactCostReductionIntent,
    apply_generic_cost_reduction,
    bind_p2_b4_47_effect,
    cleanup_seal_chosen_colors,
    compute_seal_cost_reduction,
    get_seal_chosen_colors,
    legal_karmic_justice_targets,
    should_trigger_karmic_justice,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb167(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_three_player_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Talrand, Sky Summoner",
            [
                ("Plains", 97),
                (KARMIC_JUSTICE_NAME, 1),
                (SEAL_OF_THE_GUILDPACT_NAME, 1),
            ],
        )
        d2 = _make_deck("P2", "Gyrus, Waker of Corpses", [("Forest", 99)])
        d3 = _make_deck("P3", "Krenko, Mob Boss", [("Mountain", 99)])
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2, "p3": d3},
            first_player="p1",
            config=GameConfig(seed=167),
        )

    def _place_permanent(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        name: str,
        oracle_id: str,
        controller: str,
        owner: str | None = None,
        annotations: dict | None = None,
    ) -> CardInstance:
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone="battlefield",
            owner=owner or controller,
            controller=controller,
        )
        engine.state.cards[object_id] = card
        owner_seat = owner or controller
        bf = engine.state.players[owner_seat].zones.setdefault("battlefield", [])
        if object_id not in bf:
            bf.append(object_id)
        return card

    def test_wire_spec_and_registration_p2_sb_167(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        all_face_names = {name for h in handlers for name in h.face_names}
        self.assertIn(KARMIC_JUSTICE_NAME, all_face_names)
        self.assertIn(SEAL_OF_THE_GUILDPACT_NAME, all_face_names)

        raw_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_47.json"
        )
        raw_spec = json.loads(raw_path.read_text(encoding="utf-8"))
        spec_caps: dict[str, set[str]] = {}
        for handler in raw_spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            spec_caps[handler["card_name"]] = {
                dep
                for node in handler["nodes"]
                for dep in node.get("capability_deps", ())
            }

        for card_name, expected_oid, expected_caps, expected_templates in (
            (
                KARMIC_JUSTICE_NAME,
                KARMIC_JUSTICE_ORACLE_ID,
                {KARMIC_JUSTICE_CAPABILITY},
                (KARMIC_JUSTICE_TEMPLATE_ID,),
            ),
            (
                SEAL_OF_THE_GUILDPACT_NAME,
                SEAL_OF_THE_GUILDPACT_ORACLE_ID,
                {SEAL_CHOOSE_COLORS_CAPABILITY, SEAL_COST_REDUCTION_CAPABILITY},
                (SEAL_CHOOSE_COLORS_TEMPLATE_ID, SEAL_COST_REDUCTION_TEMPLATE_ID),
            ),
        ):
            rec = self.db.lookup(card_name)
            self.assertEqual(rec.oracle_id, expected_oid)
            self.assertTrue(
                expected_caps.issubset(spec_caps.get(card_name, set())),
                f"{card_name}: {spec_caps.get(card_name)}",
            )
            compiled = compile_oracle_card(rec)
            nodes = compiled.faces[0].nodes
            self.assertEqual(len(nodes), len(expected_templates))
            for node, tmpl_id in zip(nodes, expected_templates):
                self.assertTrue(node.lowerable)
                self.assertEqual(node.template_id, tmpl_id)

        registry = default_semantic_choice_registry()
        for op, handler_id in (
            (KARMIC_JUSTICE_OP, KARMIC_JUSTICE_HANDLER_ID),
            (SEAL_CHOOSE_COLORS_OP, SEAL_CHOOSE_COLORS_HANDLER_ID),
            (SEAL_COST_REDUCTION_OP, SEAL_COST_REDUCTION_HANDLER_ID),
        ):
            h = registry.handler_for_operation(op)
            self.assertIsNotNone(h)
            self.assertEqual(h.handler_id, handler_id)

        for cls in P2_B4_47_INTENT_TYPES:
            self.assertIn(cls, CREATION_INTENT_TYPES)

        self.assertEqual(
            P2_B4_47_OPS,
            {KARMIC_JUSTICE_OP, SEAL_CHOOSE_COLORS_OP, SEAL_COST_REDUCTION_OP},
        )

    def test_binder_p2_sb_167(self) -> None:
        engine = self._create_three_player_engine()
        kj = self._place_permanent(
            engine,
            object_id="kj_oid_1",
            ref="kj_ref_1",
            name=KARMIC_JUSTICE_NAME,
            oracle_id=KARMIC_JUSTICE_ORACLE_ID,
            controller="p1",
        )
        item = SimpleNamespace(
            stack_id="1",
            source_object_id=kj.object_id,
            card_object_id=None,
            controller="p1",
            context={
                "opponent_seat": "p2",
                "destroyed_ref": "art_ref_1",
                "effects": [{"op": KARMIC_JUSTICE_OP, "p2_b4_47_version": 1}],
            },
        )
        bound = bind_p2_b4_47_effect(
            engine, item, {"op": KARMIC_JUSTICE_OP, "p2_b4_47_version": 1}
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_source_ref"], "kj_ref_1")
        self.assertEqual(bound["_source_object_id"], "kj_oid_1")
        self.assertEqual(bound["opponent_seat"], "p2")
        self.assertEqual(bound["destroyed_ref"], "art_ref_1")

    def test_karmic_justice_trigger_filters_and_resolution_p2_sb_167(self) -> None:
        engine = self._create_three_player_engine()
        self._place_permanent(
            engine,
            object_id="kj_oid_1",
            ref="kj_ref_1",
            name=KARMIC_JUSTICE_NAME,
            oracle_id=KARMIC_JUSTICE_ORACLE_ID,
            controller="p1",
        )
        p2_rec = self.db.lookup("Forest")
        p3_rec = self.db.lookup("Mountain")
        p2_perm = self._place_permanent(
            engine,
            object_id="p2_perm_1",
            ref="p2_perm_ref_1",
            name="Forest",
            oracle_id=p2_rec.oracle_id,
            controller="p2",
        )
        self._place_permanent(
            engine,
            object_id="p3_perm_1",
            ref="p3_perm_ref_1",
            name="Mountain",
            oracle_id=p3_rec.oracle_id,
            controller="p3",
        )

        # Positive cases: noncreature permanent destroyed by opponent spell/ability
        self.assertTrue(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p1",
                destroyed_permanent_type_line="Enchantment",
                destroy_source_controller="p2",
                destroy_cause="spell",
            )
        )
        self.assertTrue(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p1",
                destroyed_permanent_type_line="Artifact",
                destroy_source_controller="p2",
                destroy_cause="ability",
            )
        )
        # Negative cases: creature, own spell, sacrifice/SBA, opponent's permanent
        self.assertFalse(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p1",
                destroyed_permanent_type_line="Artifact Creature — Construct",
                destroy_source_controller="p2",
                destroy_cause="spell",
            )
        )
        self.assertFalse(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p1",
                destroyed_permanent_type_line="Artifact",
                destroy_source_controller="p1",
                destroy_cause="spell",
            )
        )
        self.assertFalse(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p1",
                destroyed_permanent_type_line="Enchantment",
                destroy_source_controller="p2",
                destroy_cause="sacrifice",
            )
        )
        self.assertFalse(
            should_trigger_karmic_justice(
                engine,
                karmic_controller="p1",
                destroyed_permanent_controller="p3",
                destroyed_permanent_type_line="Artifact",
                destroy_source_controller="p2",
                destroy_cause="spell",
            )
        )

        # Target list must include ONLY p2's permanents (not p3's or p1's)
        legal_p2 = legal_karmic_justice_targets(engine, opponent_seat="p2")
        self.assertIn("p2_perm_ref_1", legal_p2)
        self.assertNotIn("p3_perm_ref_1", legal_p2)
        self.assertNotIn("kj_ref_1", legal_p2)

        handler = KarmicJusticeChoiceHandler()
        prep = handler.prepare(
            {
                "op": KARMIC_JUSTICE_OP,
                "p2_b4_47_version": 1,
                "player": "p1",
                "_source_ref": "kj_ref_1",
                "_source_object_id": "kj_oid_1",
                "opponent_seat": "p2",
                "destroyed_ref": "lost_art_ref",
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)

        # Illegal target from wrong opponent must fail
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "p3_perm_ref_1"}, engine)

        # Valid decline leaves permanent untouched
        declined = handler.complete(prep.continuation_effect, {"decline": True}, engine)
        evt_name, payload = execute_creation_intent(engine, declined.intents[0])
        self.assertEqual(evt_name, KARMIC_JUSTICE_DECLINED_EVENT)
        self.assertTrue(payload["declined"])
        self.assertEqual(p2_perm.zone, "battlefield")

        # Valid accept destroys target permanent and records CR 400.7 stats entry
        completed = handler.complete(
            prep.continuation_effect, {"target_ref": "p2_perm_ref_1"}, engine
        )
        evt_name, payload = execute_creation_intent(engine, completed.intents[0])
        self.assertEqual(evt_name, KARMIC_JUSTICE_EVENT)
        self.assertTrue(payload["destroyed"])
        self.assertEqual(p2_perm.zone, "graveyard")
        self.assertEqual(
            len(engine.state.players["p1"].stats[KARMIC_JUSTICE_STATS_KEY]), 1
        )

    def test_karmic_justice_indestructible_target_p2_sb_167(self) -> None:
        engine = self._create_three_player_engine()
        self._place_permanent(
            engine,
            object_id="kj_oid_1",
            ref="kj_ref_1",
            name=KARMIC_JUSTICE_NAME,
            oracle_id=KARMIC_JUSTICE_ORACLE_ID,
            controller="p1",
        )
        p2_rec = self.db.lookup("Forest")
        ind_perm = self._place_permanent(
            engine,
            object_id="p2_ind_1",
            ref="p2_ind_ref_1",
            name="Forest",
            oracle_id=p2_rec.oracle_id,
            controller="p2",
            annotations={"indestructible": True},
        )
        intent = KarmicJusticeDestroyIntent(
            player="p1",
            source_ref="kj_ref_1",
            source_object_id="kj_oid_1",
            opponent_seat="p2",
            target_ref="p2_ind_ref_1",
            destroyed_ref="lost_ref",
        )
        evt_name, payload = execute_creation_intent(engine, intent)
        self.assertEqual(evt_name, KARMIC_JUSTICE_INDESTRUCTIBLE_EVENT)
        self.assertTrue(payload["indestructible"])
        self.assertFalse(payload["destroyed"])
        self.assertEqual(ind_perm.zone, "battlefield")

    def test_seal_of_the_guildpact_choose_colors_and_cost_reduction_p2_sb_167(self) -> None:
        engine = self._create_three_player_engine()
        seal = self._place_permanent(
            engine,
            object_id="seal_oid_1",
            ref="seal_ref_1",
            name=SEAL_OF_THE_GUILDPACT_NAME,
            oracle_id=SEAL_OF_THE_GUILDPACT_ORACLE_ID,
            controller="p1",
        )

        choose_handler = SealOfTheGuildpactChooseColorsChoiceHandler()
        prep = choose_handler.prepare(
            {
                "op": SEAL_CHOOSE_COLORS_OP,
                "p2_b4_47_version": 1,
                "player": "p1",
                "_source_ref": seal.ref,
                "_source_object_id": seal.object_id,
            },
            engine,
        )
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)

        # Reject duplicate colors and wrong counts
        for bad in (["W", "W"], ["W"], ["W", "U", "B"], ["purple", "blue"]):
            with self.assertRaises(SemanticChoiceError):
                choose_handler.complete(prep.continuation_effect, {"chosen_colors": bad}, engine)

        completed = choose_handler.complete(
            prep.continuation_effect, {"chosen_colors": ["red", "blue"]}, engine
        )
        evt_name, payload = execute_creation_intent(engine, completed.intents[0])
        self.assertEqual(evt_name, SEAL_CHOOSE_COLORS_EVENT)
        self.assertEqual(payload["chosen_colors"], ["U", "R"])
        self.assertEqual(
            get_seal_chosen_colors(
                engine, source_ref=seal.ref, source_object_id=seal.object_id
            ),
            ("U", "R"),
        )
        self.assertIn(SEAL_CHOICE_ANNOTATION, seal.annotations)
        self.assertIn(SEAL_CHOICE_STATS_KEY, engine.state.players["p1"].stats)

        # Cost reduction checks
        self.assertEqual(
            compute_seal_cost_reduction(engine, caster_seat="p1", spell_colors=()), 0
        )
        self.assertEqual(
            compute_seal_cost_reduction(engine, caster_seat="p1", spell_colors=("G",)), 0
        )
        self.assertEqual(
            compute_seal_cost_reduction(engine, caster_seat="p1", spell_colors=("U",)), 1
        )
        self.assertEqual(
            compute_seal_cost_reduction(
                engine, caster_seat="p1", spell_colors=("U", "G")
            ),
            1,
        )
        self.assertEqual(
            compute_seal_cost_reduction(
                engine, caster_seat="p1", spell_colors=("U", "R")
            ),
            2,
        )
        # Opponent gets 0 reduction
        self.assertEqual(
            compute_seal_cost_reduction(
                engine, caster_seat="p2", spell_colors=("U", "R")
            ),
            0,
        )

        # Generic reduction helper never touches colored symbols
        self.assertEqual(apply_generic_cost_reduction("{3}{U}{R}", 2), "{1}{U}{R}")
        self.assertEqual(apply_generic_cost_reduction("{1}{U}{R}", 2), "{U}{R}")
        self.assertEqual(apply_generic_cost_reduction("{2}", 2), "{0}")

        # Second Seal stacks (two Seals with U/R -> 4 generic reduction on UR spell)
        seal2 = self._place_permanent(
            engine,
            object_id="seal_oid_2",
            ref="seal_ref_2",
            name=SEAL_OF_THE_GUILDPACT_NAME,
            oracle_id=SEAL_OF_THE_GUILDPACT_ORACLE_ID,
            controller="p1",
        )
        execute_creation_intent(
            engine,
            SealOfTheGuildpactChooseColorsIntent(
                player="p1",
                source_ref=seal2.ref,
                source_object_id=seal2.object_id,
                chosen_colors=("U", "R"),
            ),
        )
        self.assertEqual(
            compute_seal_cost_reduction(
                engine, caster_seat="p1", spell_colors=("U", "R")
            ),
            4,
        )

        # Static handler auto-continues with reduction intent
        red_handler = SealOfTheGuildpactCostReductionChoiceHandler()
        red_prep = red_handler.prepare(
            {
                "op": SEAL_COST_REDUCTION_OP,
                "p2_b4_47_version": 1,
                "player": "p1",
                "_source_ref": seal.ref,
                "_source_object_id": seal.object_id,
                "spell_colors": ["U", "R"],
                "mana_cost_before": "{5}{U}{R}",
            },
            engine,
        )
        self.assertIsNone(red_prep.request)
        self.assertFalse(red_prep.continuation_effect)
        self.assertIsNotNone(red_prep.auto_continue)
        red_evt, red_payload = execute_creation_intent(
            engine, red_prep.preparation_intents[0]
        )
        self.assertEqual(red_evt, SEAL_COST_REDUCTION_EVENT)
        self.assertEqual(red_payload["reduction"], 4)
        self.assertEqual(red_payload["mana_cost_after"], "{1}{U}{R}")

        # CR 400.7: leaving battlefield invalidates rider & cleanup prunes it
        seal.zone = "graveyard"
        self.assertIsNone(
            get_seal_chosen_colors(
                engine, source_ref=seal.ref, source_object_id=seal.object_id
            )
        )
        removed = cleanup_seal_chosen_colors(engine, owner_seat="p1")
        self.assertEqual(removed, 1)
        self.assertEqual(
            compute_seal_cost_reduction(
                engine, caster_seat="p1", spell_colors=("U", "R")
            ),
            2,
        )

        # Sanity check error type import
        with self.assertRaises(SemanticNodeError):
            execute_creation_intent(
                engine,
                SealOfTheGuildpactChooseColorsIntent(
                    player="p1",
                    source_ref="nonexistent_ref",
                    source_object_id="nonexistent_oid",
                    chosen_colors=("W", "U"),
                ),
            )
        self.assertEqual(
            KARMIC_JUSTICE_TEMPLATE_ID, "p2-b4-47-karmic-justice-trigger-v1"
        )
        self.assertEqual(
            SEAL_CHOOSE_COLORS_TEMPLATE_ID,
            "p2-b4-47-seal-of-the-guildpact-choose-colors-v1",
        )
        self.assertEqual(
            SEAL_COST_REDUCTION_TEMPLATE_ID,
            "p2-b4-47-seal-of-the-guildpact-cost-reduction-v1",
        )


if __name__ == "__main__":
    unittest.main()
