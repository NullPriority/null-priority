"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-84`` (``p2-b3-24``).

Covers 2 cards:
1. Vulpine Harvester (``cc5e3a21-4911-49f8-8e3c-ab23812c4004``, MOC)
   - ``Whenever one or more Phyrexians you control attack, return target artifact
     card from your graveyard to the battlefield if its mana value is less than
     or equal to their total power.``
2. Expand the Sphere (``0fac3187-9b86-4854-854b-a4c203526a64``, ONE)
   - ``Look at the top six cards of your library. Put up to two land cards from
     among them onto the battlefield tapped and the rest on the bottom of your
     library in a random order. If you put fewer than two lands onto the
     battlefield this way, proliferate a number of times equal to the difference.``
"""

from __future__ import annotations

import copy
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    SemanticChoiceError,
    SemanticChoiceRequest,
)
from quorune.semantic_choices.combat_triggers_05_choices import (
    ExpandTheSphereChoiceHandler,
    ExpandTheSphereProliferateChoiceHandler,
    VulpineHarvesterReanimateChoiceHandler,
)
from quorune.semantic_runtime.combat_triggers_vulpine_expand_runtime import (
    EXPAND_THE_SPHERE_CAPABILITY,
    EXPAND_THE_SPHERE_NAME,
    EXPAND_THE_SPHERE_OP,
    EXPAND_THE_SPHERE_ORACLE_ID,
    EXPAND_THE_SPHERE_PROLIFERATE_OP,
    P2_B3_24_OPS,
    VULPINE_HARVESTER_CAPABILITY,
    VULPINE_HARVESTER_NAME,
    VULPINE_HARVESTER_OP,
    VULPINE_HARVESTER_ORACLE_ID,
    bind_p2_b3_24_effect,
    execute_p2_b3_24_intent,
    phyrexian_attackers_total_power,
)

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_WIRE_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_24.json"
_TARGET_ORACLE_IDS = (VULPINE_HARVESTER_ORACLE_ID, EXPAND_THE_SPHERE_ORACLE_ID)


def _cloned_registry_with_sb84_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(
        c
        for c in raw["capabilities"]
        if c["id"] == "token.creation.fixed_attacking_definition"
    )
    for cap_id in (VULPINE_HARVESTER_CAPABILITY, EXPAND_THE_SPHERE_CAPABILITY):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=[],
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_engine(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B"),
    seed: int = 8401,
) -> CommanderEngine:
    deck = DeckDefinition(
        "P2 SB84 Test",
        [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Forest", 20),
            DeckEntry("Plains", 20),
        ],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    return CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )


def _place_card(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    owner: str,
    controller: str | None,
    name: str,
    zone: str,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = db.lookup(name)
    state = engine.state
    oid = f"obj_{len(state.cards) + 1}"
    ref = f"c{len(state.cards) + 1}"
    ctrl = controller or owner
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    if counters:
        card.counters.update(counters)
    state.cards[oid] = card
    if zone in {"library", "graveyard", "hand", "exile"}:
        state.players[owner].zones[zone].append(oid)
    elif zone == "battlefield":
        state.players[ctrl].zones["battlefield"].append(oid)
    return card


class _FakeQueryRow:
    def __init__(self, card: CardInstance, rec: object) -> None:
        self.object_id = card.object_id
        self.ref = card.ref
        self.owner = card.owner
        self.controller = card.controller
        self.zone = card.zone
        self.logical_object_id = card.logical_object_id
        self.counters = dict(card.counters)
        self.type_line = getattr(rec, "type_line", "")
        self.token = bool(getattr(card, "is_token", False))


class _FakeQuery:
    def __init__(self, engine: CommanderEngine, db: CardDatabase) -> None:
        self._engine = engine
        self._db = db
        self.active_seats = tuple(engine.state.players.keys())

    def objects(self, *, zones=(), owner=None):
        rows = []
        state = self._engine.state
        if owner is not None and zones == ("library",):
            for oid in state.players[owner].zones["library"]:
                card = state.cards[oid]
                rows.append(_FakeQueryRow(card, self._db.by_oracle_id(card.oracle_id)))
            return rows
        for card in state.cards.values():
            if zones and card.zone not in zones:
                continue
            if owner is not None and card.owner != owner:
                continue
            rows.append(_FakeQueryRow(card, self._db.by_oracle_id(card.oracle_id)))
        return rows

    def player_counters(self, seat: str) -> dict[str, int]:
        player = self._engine.state.players[seat]
        return dict(getattr(player, "counters", {}) or {})


class _FakeContext:
    def __init__(self, engine: CommanderEngine, db: CardDatabase, actor: str) -> None:
        self.actor = actor
        self.query = _FakeQuery(engine, db)


class _FakeContinuation:
    def __init__(self, effect: dict) -> None:
        self.effect = effect


class _FakeSink:
    def __init__(self, engine: CommanderEngine, db: CardDatabase) -> None:
        self.state = engine.state
        self.card_db = db
        self.moves: list[tuple[str, str]] = []

    def move_object_intent(self, intent) -> None:
        card = next(
            c for c in self.state.cards.values() if c.ref == intent.object_ref
        )
        old_zone = card.zone
        if old_zone in {"library", "graveyard"}:
            self.state.players[card.owner].zones[old_zone].remove(card.object_id)
        elif old_zone == "battlefield":
            self.state.players[card.controller].zones["battlefield"].remove(card.object_id)
        card.zone = intent.destination
        card.zone_change_counter += 1
        if intent.destination == "battlefield":
            self.state.players[card.controller].zones["battlefield"].append(card.object_id)
        elif intent.destination == "graveyard":
            self.state.players[card.owner].zones["graveyard"].append(card.object_id)
        self.moves.append((card.ref, intent.destination))

    def change_control(self, object_id: str, new_controller: str, *, reason: str) -> None:
        del reason
        self.state.cards[object_id].controller = new_controller


class P2Sb84RegistrationTests(unittest.TestCase):
    def test_wire_spec_and_choice_registry_load_p2_sb_84(self) -> None:
        self.assertTrue(_WIRE_SPEC_PATH.is_file())
        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn(VULPINE_HARVESTER_NAME, face_names)
        self.assertIn(EXPAND_THE_SPHERE_NAME, face_names)

        cap_reg = _cloned_registry_with_sb84_trusted()
        self.assertIsNotNone(cap_reg.capability(VULPINE_HARVESTER_CAPABILITY))
        self.assertIsNotNone(cap_reg.capability(EXPAND_THE_SPHERE_CAPABILITY))

        choice_reg = default_semantic_choice_registry()
        for op in P2_B3_24_OPS:
            self.assertIsNotNone(choice_reg.handler_for_operation(op), f"Missing choice handler for {op}")


class P2Sb84VulpineHarvesterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_vulpine_harvester_reanimates_artifact_within_total_power_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        harvester = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name=VULPINE_HARVESTER_NAME,
            zone="battlefield",
        )
        sol_ring = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name="Sol Ring",
            zone="graveyard",
        )
        engine.state.combat.attackers = {harvester.object_id: "B"}

        item = StackItem(
            stack_id="st_1",
            ref="s1",
            kind="triggered_ability",
            label=VULPINE_HARVESTER_NAME,
            controller="A",
            source_object_id=harvester.object_id,
            targets=[sol_ring.ref],
        )
        sink = _FakeSink(engine, self.db)
        bound = bind_p2_b3_24_effect(
            sink,
            item,
            {
                "op": VULPINE_HARVESTER_OP,
                "p2_b3_24_version": 1,
                "player": "$controller",
                "target": "$target.0",
            },
        )
        self.assertIsNotNone(bound)
        prep = VulpineHarvesterReanimateChoiceHandler().prepare(
            bound, _FakeContext(engine, self.db, "A")
        )
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, result = execute_p2_b3_24_intent(sink, prep.preparation_intents[0])
        self.assertEqual(actor, "A")
        self.assertTrue(result["returned"])
        self.assertEqual(sol_ring.zone, "battlefield")
        self.assertEqual(sol_ring.controller, "A")

    def test_vulpine_harvester_does_not_return_artifact_exceeding_total_power_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        harvester = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name=VULPINE_HARVESTER_NAME,
            zone="battlefield",
        )
        big_artifact = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name="Blightsteel Colossus",
            zone="graveyard",
        )
        engine.state.combat.attackers = {harvester.object_id: "B"}

        item = StackItem(
            stack_id="st_2",
            ref="s2",
            kind="triggered_ability",
            label=VULPINE_HARVESTER_NAME,
            controller="A",
            source_object_id=harvester.object_id,
            targets=[big_artifact.ref],
        )
        sink = _FakeSink(engine, self.db)
        bound = bind_p2_b3_24_effect(
            sink,
            item,
            {
                "op": VULPINE_HARVESTER_OP,
                "p2_b3_24_version": 1,
                "player": "$controller",
                "target": "$target.0",
            },
        )
        prep = VulpineHarvesterReanimateChoiceHandler().prepare(
            bound, _FakeContext(engine, self.db, "A")
        )
        _, result = execute_p2_b3_24_intent(sink, prep.preparation_intents[0])
        self.assertFalse(result["returned"])
        self.assertEqual(result["reason"], "mana_value_exceeds_total_power")
        self.assertEqual(big_artifact.zone, "graveyard")

    def test_vulpine_harvester_uses_last_known_power_when_attacker_leaves_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        harvester = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name=VULPINE_HARVESTER_NAME,
            zone="battlefield",
        )
        harvester.zone = "graveyard"
        snapshots = ((harvester.object_id, harvester.logical_object_id, 3),)
        self.assertEqual(
            phyrexian_attackers_total_power(engine.state, snapshots, self.db),
            3,
        )


class P2Sb84ExpandTheSphereTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_expand_the_sphere_one_land_proliferates_once_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        engine.state.players["A"].zones["library"].clear()
        # Library bottom -> top: 5 nonlands + 1 Forest on top.
        nonlands = [
            _place_card(
                engine, self.db, owner="A", controller="A", name="Sol Ring", zone="library"
            )
            for _ in range(5)
        ]
        forest = _place_card(
            engine, self.db, owner="A", controller="A", name="Forest", zone="library"
        )
        creature_with_counter = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name="Isamaru, Hound of Konda",
            zone="battlefield",
            counters={"+1/+1": 1},
        )

        handler = ExpandTheSphereChoiceHandler()
        effect = {"op": EXPAND_THE_SPHERE_OP, "p2_b3_24_version": 1, "_actor": "A"}
        prep = handler.prepare(effect, _FakeContext(engine, self.db, "A"))
        self.assertIsInstance(prep.request, SemanticChoiceRequest)
        self.assertEqual(prep.request.choice.legal_refs, (forest.ref,))

        completion = handler.complete(
            _FakeContinuation(dict(prep.continuation_effect)),
            {"cards": [forest.ref]},
            _FakeQuery(engine, self.db),
        )
        sink = _FakeSink(engine, self.db)
        _, result = execute_p2_b3_24_intent(sink, completion.intents[0])
        self.assertEqual(result["lands_put_count"], 1)
        self.assertEqual(result["proliferate_count"], 1)
        self.assertEqual(forest.zone, "battlefield")
        self.assertTrue(forest.tapped)
        self.assertEqual(len(engine.state.players["A"].zones["library"]), len(nonlands))

        # Now bind the chained proliferate effect and verify remaining == 1.
        item = StackItem(
            stack_id="st_3",
            ref="s3",
            kind="spell",
            label=EXPAND_THE_SPHERE_NAME,
            controller="A",
        )
        bound_prolif = bind_p2_b3_24_effect(
            sink,
            item,
            {"op": EXPAND_THE_SPHERE_PROLIFERATE_OP, "p2_b3_24_version": 1},
        )
        self.assertEqual(bound_prolif["_remaining"], 1)
        prolif_handler = ExpandTheSphereProliferateChoiceHandler()
        prolif_prep = prolif_handler.prepare(
            bound_prolif, _FakeContext(engine, self.db, "A")
        )
        self.assertIsInstance(prolif_prep.request, SemanticChoiceRequest)
        prolif_done = prolif_handler.complete(
            _FakeContinuation(dict(prolif_prep.continuation_effect)),
            {"objects": [creature_with_counter.ref]},
            _FakeQuery(engine, self.db),
        )
        self.assertEqual(len(prolif_done.intents), 1)
        self.assertIsNone(prolif_done.repeat_effect)

    def test_expand_the_sphere_zero_lands_proliferates_twice_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        engine.state.players["A"].zones["library"].clear()
        for _ in range(6):
            _place_card(
                engine, self.db, owner="A", controller="A", name="Sol Ring", zone="library"
            )
        perm = _place_card(
            engine,
            self.db,
            owner="A",
            controller="A",
            name="Isamaru, Hound of Konda",
            zone="battlefield",
            counters={"+1/+1": 1},
        )

        handler = ExpandTheSphereChoiceHandler()
        effect = {"op": EXPAND_THE_SPHERE_OP, "p2_b3_24_version": 1, "_actor": "A"}
        prep = handler.prepare(effect, _FakeContext(engine, self.db, "A"))
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.auto_continue, AutoContinue)

        sink = _FakeSink(engine, self.db)
        _, result = execute_p2_b3_24_intent(sink, prep.preparation_intents[0])
        self.assertEqual(result["lands_put_count"], 0)
        self.assertEqual(result["proliferate_count"], 2)

        item = StackItem(
            stack_id="st_4",
            ref="s4",
            kind="spell",
            label=EXPAND_THE_SPHERE_NAME,
            controller="A",
        )
        bound_prolif = bind_p2_b3_24_effect(
            sink,
            item,
            {"op": EXPAND_THE_SPHERE_PROLIFERATE_OP, "p2_b3_24_version": 1},
        )
        self.assertEqual(bound_prolif["_remaining"], 2)
        prolif_handler = ExpandTheSphereProliferateChoiceHandler()
        p1 = prolif_handler.prepare(bound_prolif, _FakeContext(engine, self.db, "A"))
        c1 = prolif_handler.complete(
            _FakeContinuation(dict(p1.continuation_effect)),
            {"objects": [perm.ref]},
            _FakeQuery(engine, self.db),
        )
        self.assertIsNotNone(c1.repeat_effect)
        self.assertEqual(c1.repeat_effect["_remaining"], 1)

    def test_expand_the_sphere_rejects_nonland_selection_p2_sb_84(self) -> None:
        engine = _build_engine(self.db)
        engine.state.players["A"].zones["library"].clear()
        sol_ring = _place_card(
            engine, self.db, owner="A", controller="A", name="Sol Ring", zone="library"
        )
        forest = _place_card(
            engine, self.db, owner="A", controller="A", name="Forest", zone="library"
        )
        handler = ExpandTheSphereChoiceHandler()
        effect = {"op": EXPAND_THE_SPHERE_OP, "p2_b3_24_version": 1, "_actor": "A"}
        prep = handler.prepare(effect, _FakeContext(engine, self.db, "A"))
        self.assertEqual(prep.request.choice.legal_refs, (forest.ref,))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                _FakeContinuation(dict(prep.continuation_effect)),
                {"cards": [sol_ring.ref]},
                _FakeQuery(engine, self.db),
            )


if __name__ == "__main__":
    unittest.main()
