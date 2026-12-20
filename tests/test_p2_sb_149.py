"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-149`` (``p2-b4-29``).

Covers 2 cards:
1. Netherborn Altar (``a127d62a-8709-46bb-9301-96f09e7924a1``)
   - ``{T}, Put a soul counter on this artifact: Put your commander into your
     hand from the command zone. Then you lose 3 life for each soul counter
     on this artifact.``
2. Selective Adaptation (``b68df6d7-d69e-446f-9b1b-7a6ca56efbec``)
   - ``Reveal the top seven cards of your library. Choose from among them a
     card with flying, a card with first strike, and so on for double strike,
     deathtouch, haste, hexproof, indestructible, lifelink, menace, reach,
     trample, and vigilance. Put one of the chosen cards onto the battlefield,
     the other chosen cards into your hand, and the rest into your graveyard.``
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
    SemanticChoiceError,
)
from quorune.semantic_choices.tokens_counters_06_choices import (
    NetherbornAltarChoiceHandler,
    SelectiveAdaptationChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.tokens_counters_netherborn_selective_runtime import (
    NETHERBORN_ALTAR_ACTIVATE_EVENT,
    NETHERBORN_ALTAR_AUDIT_STATS_KEY,
    NETHERBORN_ALTAR_CAPABILITY,
    NETHERBORN_ALTAR_COUNTER,
    NETHERBORN_ALTAR_EVENT,
    NETHERBORN_ALTAR_HANDLER_ID,
    NETHERBORN_ALTAR_LKI_STATS_KEY,
    NETHERBORN_ALTAR_NAME,
    NETHERBORN_ALTAR_OP,
    NETHERBORN_ALTAR_ORACLE_ID,
    NETHERBORN_ALTAR_TEMPLATE_ID,
    P2_B4_29_INTENT_TYPES,
    P2_B4_29_OPS,
    SELECTIVE_ADAPTATION_CAPABILITY,
    SELECTIVE_ADAPTATION_EVENT,
    SELECTIVE_ADAPTATION_HANDLER_ID,
    SELECTIVE_ADAPTATION_KEYWORDS,
    SELECTIVE_ADAPTATION_NAME,
    SELECTIVE_ADAPTATION_OP,
    SELECTIVE_ADAPTATION_ORACLE_ID,
    SELECTIVE_ADAPTATION_STATS_KEY,
    SELECTIVE_ADAPTATION_TEMPLATE_ID,
    NetherbornAltarIntent,
    SelectiveAdaptationIntent,
    activate_netherborn_altar,
    add_soul_counter,
    bind_p2_b4_29_effect,
    card_selective_adaptation_keywords,
    commanders_in_command_zone,
    default_selective_adaptation_assignments,
    execute_p2_b4_29_intent,
    get_soul_counters,
    record_netherborn_altar_lki,
    resolve_soul_counter_count,
    top_library_cards,
    validate_selective_adaptation_assignments,
)


def _make_deck(name: str, commanders: str | tuple[str, ...], fillers: list[tuple[str, int]]) -> DeckDefinition:
    cmd_tuple = (commanders,) if isinstance(commanders, str) else tuple(commanders)
    entries = [DeckEntry(name=c, quantity=1, board="commander") for c in cmd_tuple]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=cmd_tuple)


class TestP2Sb149(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self, *, partner_p1: bool = False) -> CommanderEngine:
        if partner_p1:
            d1 = _make_deck(
                "P1",
                ("Tymna the Weaver", "Thrasios, Triton Hero"),
                [
                    ("Swamp", 48),
                    ("Forest", 48),
                    (NETHERBORN_ALTAR_NAME, 1),
                    (SELECTIVE_ADAPTATION_NAME, 1),
                ],
            )
            d2 = _make_deck("P2", "Questing Beast", [("Forest", 99)])
        else:
            d1 = _make_deck(
                "P1",
                "Tymna the Weaver",
                [
                    ("Swamp", 49),
                    ("Forest", 49),
                    (NETHERBORN_ALTAR_NAME, 1),
                    (SELECTIVE_ADAPTATION_NAME, 1),
                ],
            )
            d2 = _make_deck("P2", "Thrasios, Triton Hero", [("Island", 99)])
        return CommanderEngine.create(
            self.db,
            {"P1": d1, "P2": d2},
            first_player="P1",
            config=GameConfig(seed=149),
        )

    def _place_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        card_name: str,
        oracle_id: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        is_commander: bool = False,
    ) -> CardInstance:
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=card_name,
            marked_damage=0,
            annotations={},
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        if is_commander:
            setattr(card, "is_commander", True)
        engine.state.cards[object_id] = card
        zone_list = engine.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            zone_list.append(object_id)
        return card

    def test_wire_spec_registry_and_compile_p2_sb_149(self) -> None:
        spec_path = (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_29.json"
        )
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec_data["schema_version"], 1)
        self.assertEqual(len(spec_data["handlers"]), 2)
        for handler in spec_data["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        all_faces = {
            f.lower()
            for h in handlers
            for f in h.face_names
        }
        self.assertIn(NETHERBORN_ALTAR_NAME.lower(), all_faces)
        self.assertIn(SELECTIVE_ADAPTATION_NAME.lower(), all_faces)

        reg = default_semantic_choice_registry()
        self.assertIsNotNone(reg.handler_for_operation(NETHERBORN_ALTAR_OP))
        self.assertIsNotNone(reg.handler_for_operation(SELECTIVE_ADAPTATION_OP))
        for intent_cls in P2_B4_29_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        for name, expected_oid, expected_template, expected_cap in (
            (
                NETHERBORN_ALTAR_NAME,
                NETHERBORN_ALTAR_ORACLE_ID,
                NETHERBORN_ALTAR_TEMPLATE_ID,
                NETHERBORN_ALTAR_CAPABILITY,
            ),
            (
                SELECTIVE_ADAPTATION_NAME,
                SELECTIVE_ADAPTATION_ORACLE_ID,
                SELECTIVE_ADAPTATION_TEMPLATE_ID,
                SELECTIVE_ADAPTATION_CAPABILITY,
            ),
        ):
            rec = self.db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)
            ir = compile_oracle_card(rec)
            nodes = ir.faces[0].nodes
            self.assertEqual(len(nodes), 1)
            node = nodes[0]
            self.assertTrue(node.lowerable)
            self.assertEqual(node.template_id, expected_template)
            spec_handler = next(h for h in spec_data["handlers"] if h["card_name"] == name)
            self.assertIn(expected_cap, spec_handler["nodes"][0]["capability_deps"])

    def test_netherborn_altar_single_commander_and_life_loss_p2_sb_149(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["P1"]
        start_life = int(p1.life)
        altar = self._place_card(
            engine,
            object_id="9001",
            ref="altar_ref_one",
            card_name=NETHERBORN_ALTAR_NAME,
            oracle_id=NETHERBORN_ALTAR_ORACLE_ID,
            zone="battlefield",
            owner="P1",
        )
        cmd_cards = commanders_in_command_zone(engine, "P1")
        self.assertEqual(len(cmd_cards), 1)
        cmd_card = cmd_cards[0]

        ctx = activate_netherborn_altar(engine, "P1", altar.ref)
        self.assertTrue(altar.tapped)
        self.assertEqual(get_soul_counters(altar), 1)
        self.assertEqual(ctx["last_known_soul_counters"], 1)
        self.assertTrue(any(e.code == NETHERBORN_ALTAR_ACTIVATE_EVENT for e in engine.state.events))

        # Second activation after untapping would lose 6 life; simulate adding a second counter before resolution
        add_soul_counter(altar, 1)
        handler = NetherbornAltarChoiceHandler()
        effect = {
            "op": NETHERBORN_ALTAR_OP,
            "p2_b4_29_version": 1,
            "_actor": "P1",
            "_source_ref": altar.ref,
            "last_known_soul_counters": 1,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.continuation_effect["commander_ref"], cmd_card.ref)

        completion = handler.complete(prep.continuation_effect, engine, None, None)
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(details["moved_commander_ref"], cmd_card.ref)
        # Live soul counter count (2) is used while Altar is still on the battlefield!
        self.assertEqual(details["soul_counters"], 2)
        self.assertEqual(details["life_lost"], 6)
        self.assertEqual(int(p1.life), start_life - 6)
        self.assertEqual(cmd_card.zone, "hand")
        self.assertIn(NETHERBORN_ALTAR_AUDIT_STATS_KEY, p1.stats)
        self.assertTrue(any(e.code == NETHERBORN_ALTAR_EVENT for e in engine.state.events))

    def test_netherborn_altar_two_commanders_choice_and_lki_p2_sb_149(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["P1"]
        start_life = int(p1.life)
        altar = self._place_card(
            engine,
            object_id="9002",
            ref="altar_ref_two",
            card_name=NETHERBORN_ALTAR_NAME,
            oracle_id=NETHERBORN_ALTAR_ORACLE_ID,
            zone="battlefield",
            owner="P1",
        )
        partner = self._place_card(
            engine,
            object_id="9003",
            ref="partner_cmd_ref",
            card_name="Thrasios, Triton Hero",
            oracle_id="3d867016-2601-4a37-a73d-308898d3bd37",
            zone="command",
            owner="P1",
            is_commander=True,
        )
        partner.commander_designation_id = "p1_partner_designation_two"
        legal = commanders_in_command_zone(engine, "P1")
        self.assertEqual(len(legal), 2)

        # Pay cost (1 soul counter) and record LKI, then remove Altar before resolution
        activate_netherborn_altar(engine, "P1", altar.ref)
        record_netherborn_altar_lki(engine, "P1", altar.ref, 1)
        altar.zone = "graveyard"
        if altar.object_id in p1.zones.get("battlefield", []):
            p1.zones["battlefield"].remove(altar.object_id)
        p1.zones.setdefault("graveyard", []).append(altar.object_id)
        self.assertEqual(resolve_soul_counter_count(engine, "P1", altar.ref), 1)
        self.assertEqual(p1.stats[NETHERBORN_ALTAR_LKI_STATS_KEY][altar.ref], 1)

        handler = NetherbornAltarChoiceHandler()
        effect = {
            "op": NETHERBORN_ALTAR_OP,
            "p2_b4_29_version": 1,
            "_actor": "P1",
            "_source_ref": altar.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(set(prep.request.choice.legal_refs), {c.ref for c in legal})

        with self.assertRaises(SemanticChoiceError):
            handler.complete(effect, engine, prep.request, {"commander_ref": "not_a_cmd"})

        completion = handler.complete(effect, engine, prep.request, {"commander_ref": partner.ref})
        _actor, details = execute_p2_b4_29_intent(engine, completion.intents[0])
        self.assertEqual(details["moved_commander_ref"], partner.ref)
        self.assertEqual(partner.zone, "hand")
        other = next(c for c in legal if c.ref != partner.ref)
        self.assertEqual(other.zone, "command")
        self.assertEqual(details["soul_counters"], 1)
        self.assertEqual(details["life_lost"], 3)
        self.assertEqual(int(p1.life), start_life - 3)

    def test_netherborn_altar_no_commander_still_loses_life_p2_sb_149(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["P1"]
        start_life = int(p1.life)
        cmd = commanders_in_command_zone(engine, "P1")[0]
        engine.move_card(cmd.object_id, "battlefield", controller="P1")
        self.assertEqual(len(commanders_in_command_zone(engine, "P1")), 0)

        altar = self._place_card(
            engine,
            object_id="9004",
            ref="altar_ref_three",
            card_name=NETHERBORN_ALTAR_NAME,
            oracle_id=NETHERBORN_ALTAR_ORACLE_ID,
            zone="battlefield",
            owner="P1",
        )
        activate_netherborn_altar(engine, "P1", altar.ref)
        handler = NetherbornAltarChoiceHandler()
        effect = {
            "op": NETHERBORN_ALTAR_OP,
            "p2_b4_29_version": 1,
            "_actor": "P1",
            "_source_ref": altar.ref,
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "no_commander_in_command_zone")
        completion = handler.complete(prep.continuation_effect, engine, None, None)
        _actor, details = execute_p2_b4_29_intent(engine, completion.intents[0])
        self.assertEqual(details["moved_commander_ref"], "")
        self.assertEqual(details["life_lost"], 3)
        self.assertEqual(int(p1.life), start_life - 3)

    def test_selective_adaptation_keyword_assignment_and_split_p2_sb_149(self) -> None:
        engine = self._create_engine()
        p1 = engine.state.players["P1"]

        # Place 7 known cards on top of P1's library (top = last element of zones["library"])
        serra = self._place_card(
            engine,
            object_id="9101",
            ref="sa_serra",
            card_name="Serra Angel",
            oracle_id="4b7ac066-e5c7-43e6-9e7e-2739b24a905d",
            zone="library",
            owner="P1",
        )
        baneslayer = self._place_card(
            engine,
            object_id="9102",
            ref="sa_baneslayer",
            card_name="Baneslayer Angel",
            oracle_id="0e11792b-7fe5-4208-aa0b-e5d09b2b65fe",
            zone="library",
            owner="P1",
        )
        questing = self._place_card(
            engine,
            object_id="9103",
            ref="sa_questing",
            card_name="Questing Beast",
            oracle_id="b685757b-521e-4353-a233-97052359723d",
            zone="library",
            owner="P1",
        )
        spider = self._place_card(
            engine,
            object_id="9104",
            ref="sa_spider",
            card_name="Giant Spider",
            oracle_id="e740ce2f-2134-473c-afa1-1b6d2d1e38ef",
            zone="library",
            owner="P1",
        )
        birds = self._place_card(
            engine,
            object_id="9105",
            ref="sa_birds",
            card_name="Birds of Paradise",
            oracle_id="d3a0b660-358c-41bd-9cd2-41fbf3491b1a",
            zone="library",
            owner="P1",
        )
        extra1 = self._place_card(
            engine,
            object_id="9106",
            ref="sa_extra1",
            card_name="Forest",
            oracle_id="b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
            zone="library",
            owner="P1",
        )
        extra2 = self._place_card(
            engine,
            object_id="9107",
            ref="sa_extra2",
            card_name="Swamp",
            oracle_id="56719f6a-1a6c-4c0a-8d21-18f7d7350b68",
            zone="library",
            owner="P1",
        )

        self.assertEqual(len(SELECTIVE_ADAPTATION_KEYWORDS), 12)
        top7 = top_library_cards(engine, "P1", 7)
        self.assertEqual(len(top7), 7)
        self.assertIn("flying", card_selective_adaptation_keywords(engine, serra))
        self.assertIn("vigilance", card_selective_adaptation_keywords(engine, serra))
        self.assertIn("first strike", card_selective_adaptation_keywords(engine, baneslayer))
        self.assertIn("deathtouch", card_selective_adaptation_keywords(engine, questing))
        self.assertIn("reach", card_selective_adaptation_keywords(engine, spider))

        # Validation: cannot assign same card to two keywords
        with self.assertRaises(SemanticNodeError):
            validate_selective_adaptation_assignments(
                engine,
                top7,
                {"flying": serra.ref, "vigilance": serra.ref},
            )
        # Validation: cannot assign a keyword the card lacks
        with self.assertRaises(SemanticNodeError):
            validate_selective_adaptation_assignments(
                engine,
                top7,
                {"trample": spider.ref},
            )

        # Deterministic maximum matching finds 5 cards (all 5 keyword creatures!)
        auto_pairs = default_selective_adaptation_assignments(engine, top7)
        self.assertEqual(len(auto_pairs), 5)

        handler = SelectiveAdaptationChoiceHandler()
        effect = {
            "op": SELECTIVE_ADAPTATION_OP,
            "p2_b4_29_version": 1,
            "_actor": "P1",
            "_source_ref": "sa_spell_ref",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)

        # Explicit multi-keyword choice: Serra for vigilance, Baneslayer for lifelink,
        # Questing Beast for haste, Giant Spider for reach, Birds for flying.
        # Put Questing Beast onto the battlefield!
        completion = handler.complete(
            prep.continuation_effect,
            engine,
            prep.request,
            {
                "keyword_assignments": {
                    "flying": birds.ref,
                    "lifelink": baneslayer.ref,
                    "haste": questing.ref,
                    "reach": spider.ref,
                    "vigilance": serra.ref,
                },
                "battlefield_ref": questing.ref,
            },
        )
        _actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(details["battlefield_ref"], questing.ref)
        self.assertEqual(questing.zone, "battlefield")
        self.assertEqual(set(details["hand_refs"]), {birds.ref, baneslayer.ref, spider.ref, serra.ref})
        for card in (birds, baneslayer, spider, serra):
            self.assertEqual(card.zone, "hand")
        self.assertEqual(set(details["graveyard_refs"]), {extra1.ref, extra2.ref})
        for card in (extra1, extra2):
            self.assertEqual(card.zone, "graveyard")
        self.assertIn(SELECTIVE_ADAPTATION_STATS_KEY, p1.stats)
        self.assertTrue(any(e.code == SELECTIVE_ADAPTATION_EVENT for e in engine.state.events))

    def test_bind_p2_b4_29_effect_and_version_errors_p2_sb_149(self) -> None:
        engine = self._create_engine()
        item = SimpleNamespace(
            controller="P1",
            source_object_id="src_ref_altar",
            ref="stack_ref_altar",
            context={"last_known_soul_counters": 3, "commander_ref": "cmd_r"},
        )
        bound = bind_p2_b4_29_effect(
            engine,
            item,
            {"op": NETHERBORN_ALTAR_OP, "p2_b4_29_version": 1},
        )
        self.assertEqual(bound["_actor"], "P1")
        self.assertEqual(bound["_source_ref"], "src_ref_altar")
        self.assertEqual(bound["last_known_soul_counters"], 3)
        self.assertEqual(bound["commander_ref"], "cmd_r")
        self.assertIn(NETHERBORN_ALTAR_OP, P2_B4_29_OPS)
        self.assertIn(SELECTIVE_ADAPTATION_OP, P2_B4_29_OPS)

        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_29_effect(
                engine,
                item,
                {"op": NETHERBORN_ALTAR_OP, "p2_b4_29_version": 99},
            )
        with self.assertRaises(SemanticChoiceError):
            NetherbornAltarChoiceHandler().prepare(
                {"op": NETHERBORN_ALTAR_OP, "p2_b4_29_version": 99},
                engine,
            )
        with self.assertRaises(SemanticChoiceError):
            SelectiveAdaptationChoiceHandler().prepare(
                {"op": SELECTIVE_ADAPTATION_OP, "p2_b4_29_version": 99},
                engine,
            )
        with self.assertRaises(SemanticNodeError):
            execute_p2_b4_29_intent(engine, object())


if __name__ == "__main__":
    unittest.main()
