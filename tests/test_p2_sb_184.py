from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.bounce_exile_genesis_70_runtime import (
    GENESIS_DECLINE_EVENT,
    GENESIS_NAME,
    GENESIS_OP,
    GENESIS_ORACLE_ID,
    GENESIS_PAY_EVENT,
    GENESIS_RETURN_EVENT,
    GENESIS_RETURN_OP,
    LIGHT_YEARS_EXILE_EVENT,
    LIGHT_YEARS_NAME,
    LIGHT_YEARS_OP,
    LIGHT_YEARS_ORACLE_ID,
    LIGHT_YEARS_REVEAL_EVENT,
    LIGHT_YEARS_SEARCH_EVENT,
    LIGHT_YEARS_SEARCH_OP,
    P2_B5_04_INTENT_TYPES,
    P2_B5_04_OPS,
    P2_B5_04_ORACLE_IDS,
    bind_p2_b5_04_effect,
    legal_basic_lands_in_library,
    legal_graveyard_creatures_for_player,
    legal_targets_for_light_years,
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _make_engine(seed: int = 184) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="Alpha",
        entries=(
            DeckEntry(name="Arahbo, Roar of the World", quantity=1, board="commander"),
            DeckEntry(name="Forest", quantity=50, board="mainboard"),
            DeckEntry(name="Plains", quantity=49, board="mainboard"),
        ),
        commanders=("Arahbo, Roar of the World",),
    )
    deck_b = DeckDefinition(
        name="Beta",
        entries=(
            DeckEntry(name="Talrand, Sky Summoner", quantity=1, board="commander"),
            DeckEntry(name="Island", quantity=99, board="mainboard"),
        ),
        commanders=("Talrand, Sky Summoner",),
    )
    return CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller or owner
    ann = dict(annotations or {})
    if type_line is not None:
        ann.setdefault("type_line", type_line)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        zone_list = engine.state.players[owner if zone in ("hand", "library", "graveyard", "exile") else ctrl].zones[zone]
        if object_id not in zone_list:
            zone_list.append(object_id)
    return card


def _event_codes(engine: CommanderEngine) -> list[str]:
    return [getattr(ev, "code", "") for ev in engine.state.events]


class _HostView:
    def __init__(self, engine: CommanderEngine, actor: str) -> None:
        self.engine = engine
        self.state = engine.state
        self.card_db = engine.card_db
        self.actor = actor


class TestP2SB184(unittest.TestCase):
    def test_wire_spec_and_fragment_match_db_p2_sb_184(self) -> None:
        root = _repo_root()
        spec_path = root / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_04.json"
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)

        db = CardDatabase(resolve_pinned_card_db())
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), set(P2_B5_04_ORACLE_IDS.keys()))

        for card_name, handler in by_name.items():
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            rec = db.lookup(card_name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, P2_B5_04_ORACLE_IDS[card_name])
            self.assertEqual(handler["nodes"][0]["match"]["exact_material"], rec.oracle_text)
            self.assertTrue(handler["nodes"][0]["lowerable"])

        frag_path = root / "tests" / "fixtures" / "cap-fragments" / "p2_sb_184.json"
        frag = json.loads(frag_path.read_text(encoding="utf-8"))
        self.assertEqual(frag["schema_version"], 1)
        self.assertEqual(frag["batch_id"], "p2-sb-184")
        self.assertNotIn("test_modules", frag)
        frag_oids = {c["name"]: c["oracle_id"] for c in frag["cards"]}
        self.assertEqual(frag_oids, P2_B5_04_ORACLE_IDS)

    def test_registry_and_stack_binding_p2_sb_184(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B5_04_OPS:
            self.assertIn(op, registry.operations)
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler)

        for intent_cls in P2_B5_04_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        engine = _make_engine()
        genesis_card = _add_card(
            engine,
            object_id="obj_gen_bind",
            ref="ref_gen_bind",
            oracle_id=GENESIS_ORACLE_ID,
            printed_name=GENESIS_NAME,
            zone="graveyard",
            owner="p1",
            type_line="Creature — Incarnation",
        )
        item = StackItem(
            ref="stack_gen_bind",
            stack_id="stack_gen_bind",
            label=GENESIS_NAME,
            kind="triggered_ability",
            controller="p1",
            source_object_id=genesis_card.object_id,
            card_object_id=None,
            context={"effects": [{"op": GENESIS_OP, "p2_b5_04_version": 1}]},
        )
        bound = bind_p2_b5_04_effect(engine, item, {"op": GENESIS_OP, "p2_b5_04_version": 1})
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ref_gen_bind")

    def test_genesis_intervening_if_not_in_graveyard_p2_sb_184(self) -> None:
        engine = _make_engine()
        _add_card(
            engine,
            object_id="obj_gen_bf",
            ref="ref_gen_bf",
            oracle_id=GENESIS_ORACLE_ID,
            printed_name=GENESIS_NAME,
            zone="battlefield",
            owner="p1",
            type_line="Creature — Incarnation",
        )
        engine.state.players["p1"].mana_pool = {"G": 3}

        handler = default_semantic_choice_registry().handler_for_operation(GENESIS_OP)
        prep = handler.prepare(
            {"op": GENESIS_OP, "p2_b5_04_version": 1, "_actor": "p1", "_source_ref": "ref_gen_bf"},
            _HostView(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "genesis_not_in_graveyard")
        self.assertEqual(prep.auto_continue.prepend_effects, ())
        for intent in prep.preparation_intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertFalse(details["paid"])
            self.assertEqual(details["reason"], "genesis_not_in_graveyard")
        self.assertEqual(engine.state.players["p1"].mana_pool["G"], 3)

    def test_genesis_pay_and_return_creature_including_self_p2_sb_184(self) -> None:
        engine = _make_engine()
        gen = _add_card(
            engine,
            object_id="obj_gen_gy",
            ref="ref_gen_gy",
            oracle_id=GENESIS_ORACLE_ID,
            printed_name=GENESIS_NAME,
            zone="graveyard",
            owner="p1",
            type_line="Creature — Incarnation",
        )
        _add_card(
            engine,
            object_id="obj_land_gy",
            ref="ref_land_gy",
            oracle_id="00000000-0000-0000-0000-000000000001",
            printed_name="Forest",
            zone="graveyard",
            owner="p1",
            type_line="Basic Land — Forest",
        )
        _add_card(
            engine,
            object_id="obj_opp_cr_gy",
            ref="ref_opp_cr_gy",
            oracle_id="00000000-0000-0000-0000-000000000002",
            printed_name="Grizzly Bears",
            zone="graveyard",
            owner="p2",
            type_line="Creature — Bear",
        )
        engine.state.players["p1"].mana_pool = {"G": 1, "W": 2, "R": 1}

        legal = legal_graveyard_creatures_for_player(_HostView(engine, "p1"), "p1")
        self.assertEqual(legal, ("ref_gen_gy",))

        registry = default_semantic_choice_registry()
        pay_handler = registry.handler_for_operation(GENESIS_OP)
        prep = pay_handler.prepare(
            {"op": GENESIS_OP, "p2_b5_04_version": 1, "_actor": "p1", "_source_ref": "ref_gen_gy"},
            _HostView(engine, "p1"),
        )
        self.assertIsNotNone(prep.request)

        comp = pay_handler.complete(prep.continuation_effect, {"pay": True}, _HostView(engine, "p1"))
        self.assertEqual(len(comp.prepend_effects), 1)
        self.assertEqual(comp.prepend_effects[0]["op"], GENESIS_RETURN_OP)
        for intent in comp.intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["paid"])
        self.assertIn(GENESIS_PAY_EVENT, _event_codes(engine))
        # Spent 1 G and 2 W (leaving 1 R).
        self.assertEqual(engine.state.players["p1"].mana_pool["G"], 0)
        self.assertEqual(engine.state.players["p1"].mana_pool["W"], 0)
        self.assertEqual(engine.state.players["p1"].mana_pool["R"], 1)

        ret_handler = registry.handler_for_operation(GENESIS_RETURN_OP)
        ret_prep = ret_handler.prepare(comp.prepend_effects[0], _HostView(engine, "p1"))
        self.assertIsNotNone(ret_prep.request)
        self.assertEqual(ret_prep.request.choice.legal_refs, ("ref_gen_gy",))

        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(ret_prep.continuation_effect, {"card_ref": "ref_land_gy"}, _HostView(engine, "p1"))
        with self.assertRaises(SemanticChoiceError):
            ret_handler.complete(ret_prep.continuation_effect, {"card_ref": "ref_opp_cr_gy"}, _HostView(engine, "p1"))

        ret_comp = ret_handler.complete(ret_prep.continuation_effect, {"card_ref": "ref_gen_gy"}, _HostView(engine, "p1"))
        for intent in ret_comp.intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["returned"])
        self.assertEqual(gen.zone, "hand")
        self.assertIn(GENESIS_RETURN_EVENT, _event_codes(engine))

    def test_genesis_decline_and_insufficient_mana_p2_sb_184(self) -> None:
        engine = _make_engine()
        gen = _add_card(
            engine,
            object_id="obj_gen_dec",
            ref="ref_gen_dec",
            oracle_id=GENESIS_ORACLE_ID,
            printed_name=GENESIS_NAME,
            zone="graveyard",
            owner="p1",
            type_line="Creature — Incarnation",
        )
        engine.state.players["p1"].mana_pool = {"G": 1, "C": 1}  # only {1}{G}
        handler = default_semantic_choice_registry().handler_for_operation(GENESIS_OP)
        prep_insuff = handler.prepare(
            {"op": GENESIS_OP, "p2_b5_04_version": 1, "_actor": "p1", "_source_ref": "ref_gen_dec"},
            _HostView(engine, "p1"),
        )
        self.assertIsNone(prep_insuff.request)
        self.assertEqual(prep_insuff.auto_continue.reason, "insufficient_mana")
        self.assertEqual(prep_insuff.auto_continue.prepend_effects, ())

        engine.state.players["p1"].mana_pool = {"G": 2, "C": 1}
        prep_dec = handler.prepare(
            {"op": GENESIS_OP, "p2_b5_04_version": 1, "_actor": "p1", "_source_ref": "ref_gen_dec"},
            _HostView(engine, "p1"),
        )
        comp_dec = handler.complete(prep_dec.continuation_effect, {"pay": False}, _HostView(engine, "p1"))
        self.assertEqual(comp_dec.prepend_effects, ())
        for intent in comp_dec.intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertFalse(details["paid"])
            self.assertEqual(details["reason"], "declined")
        self.assertEqual(gen.zone, "graveyard")
        self.assertEqual(engine.state.players["p1"].mana_pool["G"], 2)
        self.assertIn(GENESIS_DECLINE_EVENT, _event_codes(engine))

    def test_light_years_exile_creature_and_opponent_search_basic_p2_sb_184(self) -> None:
        engine = _make_engine()
        _add_card(
            engine,
            object_id="obj_ly_spell",
            ref="ref_ly_spell",
            oracle_id=LIGHT_YEARS_ORACLE_ID,
            printed_name=LIGHT_YEARS_NAME,
            zone="stack",
            owner="p1",
            type_line="Sorcery",
        )
        opp_cr = _add_card(
            engine,
            object_id="obj_opp_bear",
            ref="ref_opp_bear",
            oracle_id="00000000-0000-0000-0000-000000000003",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Bear",
        )
        spacecraft = _add_card(
            engine,
            object_id="obj_spacecraft",
            ref="ref_spacecraft",
            oracle_id="00000000-0000-0000-0000-000000000004",
            printed_name="Starship",
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line="Artifact — Spacecraft",
        )
        _add_card(
            engine,
            object_id="obj_artifact",
            ref="ref_artifact",
            oracle_id="00000000-0000-0000-0000-000000000005",
            printed_name="Sol Ring",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Artifact",
        )
        basic_plains = _add_card(
            engine,
            object_id="obj_p2_plains",
            ref="ref_p2_plains",
            oracle_id="00000000-0000-0000-0000-000000000006",
            printed_name="Plains",
            zone="library",
            owner="p2",
            type_line="Basic Land — Plains",
        )
        _add_card(
            engine,
            object_id="obj_p2_dual",
            ref="ref_p2_dual",
            oracle_id="00000000-0000-0000-0000-000000000007",
            printed_name="Tundra",
            zone="library",
            owner="p2",
            type_line="Land — Plains Island",
        )

        legal = legal_targets_for_light_years(_HostView(engine, "p1"))
        self.assertIn("ref_opp_bear", legal)
        self.assertIn("ref_spacecraft", legal)
        self.assertNotIn("ref_artifact", legal)

        registry = default_semantic_choice_registry()
        ly_handler = registry.handler_for_operation(LIGHT_YEARS_OP)
        prep = ly_handler.prepare(
            {"op": LIGHT_YEARS_OP, "p2_b5_04_version": 1, "_actor": "p1", "_source_ref": "ref_ly_spell"},
            _HostView(engine, "p1"),
        )
        self.assertIsNotNone(prep.request)
        comp = ly_handler.complete(prep.continuation_effect, {"target_ref": "ref_opp_bear"}, _HostView(engine, "p1"))
        self.assertEqual(len(comp.prepend_effects), 1)
        search_eff = comp.prepend_effects[0]
        self.assertEqual(search_eff["op"], LIGHT_YEARS_SEARCH_OP)
        self.assertEqual(search_eff["_actor"], "p2")

        for intent in comp.intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["exiled"])
            self.assertEqual(details["target_controller"], "p2")
            self.assertEqual(details["exiling_controller"], "p1")
        self.assertEqual(opp_cr.zone, "exile")
        self.assertEqual(spacecraft.zone, "battlefield")
        self.assertIn(LIGHT_YEARS_EXILE_EVENT, _event_codes(engine))

        search_handler = registry.handler_for_operation(LIGHT_YEARS_SEARCH_OP)
        legal_basics = legal_basic_lands_in_library(_HostView(engine, "p2"), "p2")
        self.assertIn("ref_p2_plains", legal_basics)
        self.assertNotIn("ref_p2_dual", legal_basics)
        s_prep = search_handler.prepare(search_eff, _HostView(engine, "p2"))
        self.assertIsNotNone(s_prep.request)
        self.assertNotIn("legal_refs", s_prep.request.public_context)
        self.assertIn("legal_refs", search_handler.private_data)

        with self.assertRaises(SemanticChoiceError):
            search_handler.complete(s_prep.continuation_effect, {"card_ref": "ref_p2_dual"}, _HostView(engine, "p2"))

        s_comp = search_handler.complete(s_prep.continuation_effect, {"card_ref": "ref_p2_plains"}, _HostView(engine, "p2"))
        for intent in s_comp.intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["found"])
            self.assertTrue(details["shuffled"])
        self.assertEqual(basic_plains.zone, "hand")
        self.assertIn(LIGHT_YEARS_REVEAL_EVENT, _event_codes(engine))
        self.assertIn(LIGHT_YEARS_SEARCH_EVENT, _event_codes(engine))

    def test_light_years_spacecraft_fail_to_find_and_decline_p2_sb_184(self) -> None:
        engine = _make_engine()
        spacecraft = _add_card(
            engine,
            object_id="obj_sc_2",
            ref="ref_sc_2",
            oracle_id="00000000-0000-0000-0000-000000000008",
            printed_name="Dawnsire",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Legendary Artifact — Spacecraft",
        )
        registry = default_semantic_choice_registry()
        ly_handler = registry.handler_for_operation(LIGHT_YEARS_OP)
        prep = ly_handler.prepare(
            {
                "op": LIGHT_YEARS_OP,
                "p2_b5_04_version": 1,
                "_actor": "p1",
                "_source_ref": "ref_ly_2",
                "target_ref": "ref_sc_2",
            },
            _HostView(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        for intent in prep.preparation_intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["exiled"])
        self.assertEqual(spacecraft.zone, "exile")

        search_handler = registry.handler_for_operation(LIGHT_YEARS_SEARCH_OP)
        # Fail-to-find still shuffles.
        s_prep = search_handler.prepare(
            {
                "op": LIGHT_YEARS_SEARCH_OP,
                "p2_b5_04_version": 1,
                "_actor": "p2",
                "_source_ref": "ref_ly_2",
                "card_ref": None,
            },
            _HostView(engine, "p2"),
        )
        for intent in s_prep.preparation_intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertFalse(details["found"])
            self.assertTrue(details["shuffled"])

        # Explicit decline does not shuffle.
        d_prep = search_handler.prepare(
            {
                "op": LIGHT_YEARS_SEARCH_OP,
                "p2_b5_04_version": 1,
                "_actor": "p2",
                "_source_ref": "ref_ly_2",
                "decline": True,
            },
            _HostView(engine, "p2"),
        )
        for intent in d_prep.preparation_intents:
            _actor, details = execute_creation_intent(engine, intent)
            self.assertTrue(details["declined"])
            self.assertFalse(details["shuffled"])


if __name__ == "__main__":
    unittest.main()
