"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-19`` (``p2-sb-79``).

Covers 2 cards:
1. Travel Through Caradhras (``2d47a98b-5700-4096-b080-32df4d79910c``, ``{5}{G}`` Sorcery)
   - Council's dilemma vote starting with controller in APNAP order.
   - Redhorn Pass votes: search library for basic lands (hidden choice), put tapped, shuffle.
   - Mines of Moria votes: return cards from graveyard to hand.
   - Self-exile on resolution.
2. Azor's Gateway // Sanctum of the Sun (``c0cbb347-b060-43ce-a9c5-8c835be3cf1b``)
   - Azor's Gateway: draw a card, exile a card from hand linked to source logical_object_id.
   - Duplicate mana values do not trigger transform; 5 distinct MVs gain 5 life, untap, and transform.
   - Sanctum of the Sun: add X mana of any one color where X is controller's life total (min 0).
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
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import _selection_and_replacement_handlers
from quorune.semantic_choices.p2_b3_19_choices import (
    AzorsGatewayChoiceHandler,
    P2_B3_19_CHOICE_HANDLERS,
    SanctumOfTheSunManaChoiceHandler,
    TravelThroughCaradhrasVoteChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b3_19_runtime import (
    AZORS_GATEWAY_EXILE_LINK_KEY,
    AZORS_GATEWAY_FULL_NAME,
    AZORS_GATEWAY_NAME,
    AZORS_GATEWAY_OP,
    AZORS_GATEWAY_ORACLE_ID,
    AzorsGatewayDrawIntent,
    AzorsGatewayExileResolveIntent,
    P2_B3_19_INTENT_TYPES,
    P2_B3_19_OPS,
    SANCTUM_OF_THE_SUN_NAME,
    SANCTUM_OF_THE_SUN_OP,
    SanctumOfTheSunManaIntent,
    TRAVEL_THROUGH_CARADHRAS_EXILE_OP,
    TRAVEL_THROUGH_CARADHRAS_NAME,
    TRAVEL_THROUGH_CARADHRAS_ORACLE_ID,
    TRAVEL_THROUGH_CARADHRAS_VOTE_OP,
    TravelThroughCaradhrasExileIntent,
    TravelThroughCaradhrasReturnIntent,
    TravelThroughCaradhrasSearchIntent,
    bind_p2_b3_19_effect,
    distinct_exiled_mana_values,
    is_basic_land_card,
    tally_caradhras_votes,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_19.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_79.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Forest"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Plains"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Mountain"),
    }
    config = GameConfig(seed=79)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _spawn_card(
    engine: CommanderEngine,
    owner: str,
    name: str,
    *,
    zone: str,
    tapped: bool = False,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone=zone,
        tapped=tapped,
    )
    engine.state.cards[oid] = card
    if zone == "battlefield":
        engine.state.players[owner].battlefield.append(oid)
    elif zone == "hand":
        engine.state.players[owner].hand.append(oid)
    elif zone == "graveyard":
        engine.state.players[owner].graveyard.append(oid)
    elif zone == "library":
        engine.state.players[owner].library.append(oid)
    elif zone == "exile":
        engine.state.players[owner].exile.append(oid)
    elif zone == "stack":
        engine.state.stack.append(
            StackItem(
                stack_id=engine._stable_runtime_id("stack", ref),
                ref=engine._next_ref("S"),
                controller=owner,
                source_object_id=oid,
                label=rec.name,
            )
        )
    return card


class TestP2Sb79(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_p2_sb_79_spec_registration_and_compile(self) -> None:
        self.assertTrue(_SPEC_PATH.exists())
        handlers = load_p2_wire_spec_handlers()
        face_names = {name for h in handlers for name in h.face_names}
        self.assertIn("Travel Through Caradhras", face_names)
        self.assertIn("Azor's Gateway", face_names)
        self.assertIn("Sanctum of the Sun", face_names)

        for intent_cls in P2_B3_19_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        registered_ops = {h.operation for h in _selection_and_replacement_handlers()}
        for h in P2_B3_19_CHOICE_HANDLERS:
            self.assertIn(h.operation, registered_ops)

        caradhras_rec = self.card_db.lookup(TRAVEL_THROUGH_CARADHRAS_NAME)
        self.assertEqual(caradhras_rec.oracle_id, TRAVEL_THROUGH_CARADHRAS_ORACLE_ID)
        caradhras_ir = compile_oracle_card(caradhras_rec)
        caradhras_nodes = caradhras_ir.faces[0].nodes
        self.assertEqual(len(caradhras_nodes), 2)
        self.assertTrue(all(n.lowerable for n in caradhras_nodes))

        gateway_rec = self.card_db.lookup(AZORS_GATEWAY_FULL_NAME)
        self.assertEqual(gateway_rec.oracle_id, AZORS_GATEWAY_ORACLE_ID)
        gateway_ir = compile_oracle_card(gateway_rec)
        self.assertEqual(len(gateway_ir.faces), 2)
        for face in gateway_ir.faces:
            self.assertTrue(face.nodes)
            self.assertTrue(all(n.lowerable for n in face.nodes))

    def test_p2_sb_79_bind_effects(self) -> None:
        engine = _make_3p_engine(self.card_db)
        src = _spawn_card(engine, "A", TRAVEL_THROUGH_CARADHRAS_NAME, zone="stack")
        item = engine.state.stack[-1]
        for op in P2_B3_19_OPS:
            bound = bind_p2_b3_19_effect(engine, item, {"op": op})
            self.assertIsNotNone(bound)
            self.assertEqual(bound["op"], op)
            self.assertEqual(bound["controller"], "A")
            self.assertEqual(bound["stack_ref"], item.ref)
            self.assertEqual(bound["source_object_id"], src.object_id)

    def test_p2_sb_79_travel_through_caradhras_vote_search_return_exile(self) -> None:
        engine = _make_3p_engine(self.card_db)
        spell = _spawn_card(engine, "A", TRAVEL_THROUGH_CARADHRAS_NAME, zone="stack")
        item = engine.state.stack[-1]

        # Put two basic lands in A's library and two cards in A's graveyard.
        land1 = _spawn_card(engine, "A", "Forest", zone="library")
        land2 = _spawn_card(engine, "A", "Plains", zone="library")
        self.assertTrue(is_basic_land_card(self.card_db, land1))
        gy1 = _spawn_card(engine, "A", "Forest", zone="graveyard")

        handler = TravelThroughCaradhrasVoteChoiceHandler()
        query = SimpleNamespace(
            active_seats=("A", "B", "C"),
            objects=lambda *, zones, owner=None, controller=None, include_phased_out=False: (),
        )
        ctx = SimpleNamespace(actor="A", stack_controller="A", stack_ref=item.ref, query=query)
        effect = {
            "op": TRAVEL_THROUGH_CARADHRAS_VOTE_OP,
            "controller": "A",
            "stack_ref": item.ref,
            "source_object_id": spell.object_id,
            "source_logical_object_id": spell.logical_object_id,
        }

        # Step through APNAP votes: A -> redhorn_pass, B -> mines_of_moria, C -> redhorn_pass
        prep_a = handler.prepare(effect, ctx)
        self.assertEqual(prep_a.request.choice.legal_values, ("redhorn_pass", "mines_of_moria"))
        comp_a = handler.complete(SimpleNamespace(effect=prep_a.continuation_effect), {"vote": "redhorn_pass"}, query)

        ctx_b = SimpleNamespace(actor="B", stack_controller="A", stack_ref=item.ref, query=query)
        prep_b = handler.prepare(comp_a.prepend_effects[0], ctx_b)
        comp_b = handler.complete(SimpleNamespace(effect=prep_b.continuation_effect), {"vote": "mines_of_moria"}, query)

        ctx_c = SimpleNamespace(actor="C", stack_controller="A", stack_ref=item.ref, query=query)
        prep_c = handler.prepare(comp_b.prepend_effects[0], ctx_c)
        comp_c = handler.complete(SimpleNamespace(effect=prep_c.continuation_effect), {"vote": "redhorn_pass"}, query)

        ballots = tuple(comp_c.prepend_effects[0]["_ballots"])
        counts = tally_caradhras_votes(ballots)
        self.assertEqual(counts, {"redhorn_pass": 2, "mines_of_moria": 1})

        # Execute search intent: both lands enter tapped and library shuffles.
        _, search_res = execute_creation_intent(
            engine,
            TravelThroughCaradhrasSearchIntent(
                actor="A",
                stack_ref=item.ref,
                selected_refs=(land1.ref, land2.ref),
                redhorn_votes=2,
                mines_votes=1,
            ),
        )
        self.assertEqual(search_res["moved"], (land1.ref, land2.ref))
        self.assertTrue(search_res["shuffled"])
        self.assertEqual(land1.zone, "battlefield")
        self.assertTrue(land1.tapped)
        self.assertEqual(land2.zone, "battlefield")
        self.assertTrue(land2.tapped)

        # Execute return intent: graveyard card returns to hand.
        _, ret_res = execute_creation_intent(
            engine,
            TravelThroughCaradhrasReturnIntent(
                actor="A",
                stack_ref=item.ref,
                selected_refs=(gy1.ref,),
                redhorn_votes=2,
                mines_votes=1,
            ),
        )
        self.assertEqual(ret_res["returned"], (gy1.ref,))
        self.assertEqual(gy1.zone, "hand")

        # Execute self-exile intent.
        _, exile_res = execute_creation_intent(
            engine,
            TravelThroughCaradhrasExileIntent(
                actor="A",
                stack_ref=item.ref,
                source_object_id=spell.object_id,
            ),
        )
        self.assertEqual(exile_res["exiled"], spell.ref)
        self.assertEqual(spell.zone, "exile")

    def test_p2_sb_79_azors_gateway_transform_and_sanctum_mana(self) -> None:
        engine = _make_3p_engine(self.card_db)
        gateway = _spawn_card(engine, "A", AZORS_GATEWAY_FULL_NAME, zone="battlefield", tapped=True)
        gateway.active_face = AZORS_GATEWAY_NAME

        # Hand cards with mana values: 0, 0 (duplicate), 1, 2, 3, 4
        cards_to_exile = [
            _spawn_card(engine, "A", "Forest", zone="hand"),          # MV 0
            _spawn_card(engine, "A", "Plains", zone="hand"),          # MV 0 (duplicate)
            _spawn_card(engine, "A", "Sol Ring", zone="hand"),        # MV 1
            _spawn_card(engine, "A", "Arcane Signet", zone="hand"),   # MV 2
            _spawn_card(engine, "A", "Cultivate", zone="hand"),       # MV 3
            _spawn_card(engine, "A", "Wrath of God", zone="hand"),    # MV 4
        ]

        start_hand = len(engine.state.players["A"].hand)
        start_life = engine.state.players["A"].life

        # Draw intent moves 1 card from library to hand.
        _, draw_res = execute_creation_intent(
            engine,
            AzorsGatewayDrawIntent(
                actor="A",
                stack_ref="S1",
                source_object_id=gateway.object_id,
                source_logical_object_id=gateway.logical_object_id,
            ),
        )
        self.assertIsNotNone(draw_res["drawn"])
        self.assertEqual(len(engine.state.players["A"].hand), start_hand + 1)

        # Exile first 5 cards (MVs {0, 0, 1, 2, 3} -> only 4 distinct MVs).
        for c in cards_to_exile[:5]:
            _, res = execute_creation_intent(
                engine,
                AzorsGatewayExileResolveIntent(
                    actor="A",
                    stack_ref="S1",
                    source_object_id=gateway.object_id,
                    source_logical_object_id=gateway.logical_object_id,
                    exiled_ref=c.ref,
                ),
            )
            self.assertEqual(c.zone, "exile")
            self.assertEqual(c.annotations.get(AZORS_GATEWAY_EXILE_LINK_KEY), gateway.logical_object_id)
            self.assertFalse(res["transformed"])

        self.assertEqual(
            distinct_exiled_mana_values(engine.state, self.card_db, gateway.logical_object_id),
            frozenset({0, 1, 2, 3}),
        )
        self.assertEqual(gateway.active_face, AZORS_GATEWAY_NAME)
        self.assertTrue(gateway.tapped)

        # Exile 6th card (MV 4 -> 5 distinct MVs: gain 5 life, untap, transform).
        _, final_res = execute_creation_intent(
            engine,
            AzorsGatewayExileResolveIntent(
                actor="A",
                stack_ref="S1",
                source_object_id=gateway.object_id,
                source_logical_object_id=gateway.logical_object_id,
                exiled_ref=cards_to_exile[5].ref,
            ),
        )
        self.assertTrue(final_res["transformed"])
        self.assertTrue(final_res["untapped"])
        self.assertEqual(final_res["gained_life"], 5)
        self.assertEqual(engine.state.players["A"].life, start_life + 5)
        self.assertFalse(gateway.tapped)
        self.assertEqual(gateway.active_face, SANCTUM_OF_THE_SUN_NAME)

        # Sanctum of the Sun mana ability adds X mana of chosen color equal to life total.
        _, mana_res = execute_creation_intent(
            engine,
            SanctumOfTheSunManaIntent(
                actor="A",
                stack_ref="S2",
                source_object_id=gateway.object_id,
                color="G",
            ),
        )
        expected_life = start_life + 5
        self.assertEqual(mana_res["added"], expected_life)
        self.assertEqual(engine.state.players["A"].mana_pool["G"], expected_life)

        # Zero or negative life yields 0 mana.
        engine.state.players["A"].life = 0
        _, zero_res = execute_creation_intent(
            engine,
            SanctumOfTheSunManaIntent(
                actor="A",
                stack_ref="S3",
                source_object_id=gateway.object_id,
                color="U",
            ),
        )
        self.assertEqual(zero_res["added"], 0)
        self.assertEqual(engine.state.players["A"].mana_pool["U"], 0)

    def test_p2_sb_79_choice_handlers_smoke(self) -> None:
        az_handler = AzorsGatewayChoiceHandler()
        self.assertEqual(az_handler.operation, AZORS_GATEWAY_OP)
        sun_handler = SanctumOfTheSunManaChoiceHandler()
        self.assertEqual(sun_handler.operation, SANCTUM_OF_THE_SUN_OP)
        prep = sun_handler.prepare(
            {"op": SANCTUM_OF_THE_SUN_OP, "controller": "A", "stack_ref": "S9"},
            SimpleNamespace(stack_controller="A", stack_ref="S9"),
        )
        self.assertEqual(prep.request.choice.legal_values, ("W", "U", "B", "R", "G"))
        comp = sun_handler.complete(SimpleNamespace(effect=prep.continuation_effect), {"color": "r"}, None)
        self.assertEqual(comp.intents[0].color, "R")

    def test_p2_sb_79_cap_fragment_no_test_modules(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["spoke_id"], "p2-sb-79")
        for cap in data["capabilities"]:
            self.assertNotIn("test_modules", cap)


if __name__ == "__main__":
    unittest.main()
