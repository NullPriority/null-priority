"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-08`` (``p2-sb-68``).

Covers 2 cards:
1. Umbra Mystic (``c0a4f47c-c7f9-4b95-aa1b-30580e4cf030``, ``{2}{W}``)
   - Static ability: Auras attached to permanents you control have umbra armor.
     (CR 702.89a, 613.1f: protects enchanted permanents you control via the
     real destruction replacement pipeline, even if an opponent controls the Aura;
     removes marked damage and destroys the Aura instead.)
2. Desecrate Reality (``c9cd57f6-1f69-4ea1-9672-ca944759c7e8``, ``{7}``)
   - Spell ability 1: For each opponent, exile up to one target permanent that
     player controls with an even mana value (zero is even; lands qualify;
     odd-MV permanents excluded; APNAP multiplayer order).
   - Spell ability 2 (Adamant): If at least three colorless mana was spent to
     cast this spell, return a permanent card with an odd mana value from your
     graveyard to the battlefield (non-permanent odd-MV cards excluded; fewer
     than 3 colorless mana spent skips the return; spell copies have no cast
     mana counts).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.destruction import destroy_permanent_refs
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.p2_mana_casting_01_runtime import (
    DESECRATE_ADAMANT_CAPABILITY,
    DESECRATE_ADAMANT_OP,
    DESECRATE_EXILE_CAPABILITY,
    DESECRATE_EXILE_OP,
    DESECRATE_REALITY_NAME,
    DESECRATE_REALITY_ORACLE_ID,
    DesecrateRealityAdamantReturnIntent,
    DesecrateRealityExileIntent,
    P2_B3_08_OPS,
    UMBRA_MYSTIC_CAPABILITY,
    UMBRA_MYSTIC_NAME,
    UMBRA_MYSTIC_ORACLE_ID,
    bind_p2_b3_08_effect,
    colorless_mana_spent_for_item,
    umbra_mystic_bonus_instances,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from quorune.spell_mana_counts import SpellManaSpentCounts
from quorune.umbra_armor import current_umbra_armor_protections

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_08.json"

_PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"
_GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_HILL_GIANT_OID = "342199e0-15b6-4824-83da-25caef2592b3"
_PACIFISM_OID = "5f5e0b10-c8cf-450c-bfd3-bcb0528ec330"
_SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"
_MURDER_OID = "938b4e2c-88d9-4637-bc00-e228920c9a78"
_LLANOWAR_ELVES_OID = "68954295-54e3-4303-a6bc-fc4547a4e3a3"
_WASTES_OID = "05d24b0c-904a-46b6-b42a-96a4d91a0dd4"


def _make_engine(seats: tuple[str, ...] = ("A", "B", "C", "D")) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB68 Test",
        [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry(UMBRA_MYSTIC_NAME, 1),
            DeckEntry(DESECRATE_REALITY_NAME, 1),
            DeckEntry("Plains", 40),
        ],
        ["Isamaru, Hound of Konda"],
    )
    deck_other = DeckDefinition(
        "P2 SB68 Other",
        [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 40),
        ],
        ["Isamaru, Hound of Konda"],
    )
    all_seats = ("A", "B", "C", "D")
    decks = {seat: (deck if seat == "A" else deck_other) for seat in all_seats}
    return CommanderEngine.create(db, decks, first_player="A", config=GameConfig(seed=6801))


def _place_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    owner: str,
    controller: str,
    zone: str,
    attached_to: str | None = None,
    phased_out: bool = False,
    marked_damage: int = 0,
) -> CardInstance:
    rec = engine.card_db.by_oracle_id(oracle_id)
    is_public = zone in {"battlefield", "graveyard", "exile", "command"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(rec),
        object_id=object_id,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller,
        zone=zone,
        attached_to=attached_to,
        phased_out=phased_out,
        marked_damage=marked_damage,
        known_to=list(engine.seats) if is_public else [owner],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else 0,
    )
    engine.state.cards[object_id] = card
    if zone in engine.state.players[owner].zones:
        engine.state.players[owner].zones[zone].append(object_id)
    return card


@dataclass(frozen=True, slots=True)
class _ObjRow:
    ref: str
    object_id: str
    logical_object_id: str
    name: str
    owner: str
    controller: str
    zone: str
    types: tuple[str, ...]
    mana_value: int | None
    keywords: tuple[str, ...] = ()
    phased_out: bool = False


class _ChoiceQuery:
    def __init__(self, rows: list[_ObjRow], seats: tuple[str, ...], active_seat: str = "A") -> None:
        self._rows = rows
        self.active_seats = seats
        self.active_seat = active_seat
        from quorune.rules.p2_common import apnap_order
        self.apnap_order = apnap_order(seats, active_seat)

    def objects(self, *, zones=(), controller=None, owner=None):
        out = []
        for row in self._rows:
            if zones and row.zone not in zones:
                continue
            if controller is not None and row.controller != controller:
                continue
            if owner is not None and row.owner != owner:
                continue
            out.append(row)
        return out


class _ChoiceContext:
    def __init__(self, query: _ChoiceQuery, actor: str, stack_controller: str) -> None:
        self.query = query
        self.actor = actor
        self.stack_controller = stack_controller


class _Continuation:
    def __init__(self, effect) -> None:
        self.effect = effect


class P2SB68WireAndContractTests(unittest.TestCase):
    def test_wire_spec_loads_and_matches_oracle_ids(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        by_source = {h.source: h for h in handlers}
        self.assertIn("p2_wire_specs.p2_b3_08:p2-b3-08-umbra-mystic", by_source)
        self.assertIn("p2_wire_specs.p2_b3_08:p2-b3-08-desecrate-reality", by_source)
        self.assertIn(UMBRA_MYSTIC_NAME, by_source["p2_wire_specs.p2_b3_08:p2-b3-08-umbra-mystic"].face_names)
        self.assertIn(DESECRATE_REALITY_NAME, by_source["p2_wire_specs.p2_b3_08:p2-b3-08-desecrate-reality"].face_names)

    def test_choice_registry_has_both_desecrate_handlers(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (DESECRATE_EXILE_OP, DESECRATE_ADAMANT_OP):
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler)
            self.assertEqual(handler.operation, op)

    def test_intent_types_registered_in_creation_execution(self) -> None:
        self.assertIn(DesecrateRealityExileIntent, CREATION_INTENT_TYPES)
        self.assertIn(DesecrateRealityAdamantReturnIntent, CREATION_INTENT_TYPES)


class P2SB68UmbraMysticTests(unittest.TestCase):
    def test_umbra_mystic_grants_umbra_armor_even_for_opponent_aura(self) -> None:
        engine = _make_engine(("A", "B"))
        _place_card(
            engine,
            object_id="umbra_1",
            ref="obj_umbra_1",
            oracle_id=UMBRA_MYSTIC_ORACLE_ID,
            name=UMBRA_MYSTIC_NAME,
            owner="A",
            controller="A",
            zone="battlefield",
        )
        bear = _place_card(
            engine,
            object_id="bear_a",
            ref="obj_bear_a",
            oracle_id=_GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            owner="A",
            controller="A",
            zone="battlefield",
            marked_damage=2,
        )
        # Opponent B controls Pacifism attached to A's Grizzly Bears!
        aura = _place_card(
            engine,
            object_id="aura_b",
            ref="obj_aura_b",
            oracle_id=_PACIFISM_OID,
            name="Pacifism",
            owner="B",
            controller="B",
            zone="battlefield",
            attached_to=bear.object_id,
        )
        bear.attachments.append(aura.object_id)

        self.assertEqual(umbra_mystic_bonus_instances(engine, "A"), 1)
        self.assertEqual(umbra_mystic_bonus_instances(engine, "B"), 0)

        protections = current_umbra_armor_protections(engine)
        self.assertEqual(len(protections), 1)
        self.assertEqual(protections[0].aura_object_id, aura.object_id)
        self.assertEqual(protections[0].recipient_object_id, bear.object_id)

        # Destroy A's Grizzly Bears -> Pacifism is destroyed instead, damage removed!
        destroy_permanent_refs(
            engine,
            [bear.ref],
            actor="B",
            reason="Test destroy",
        )
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.marked_damage, 0)
        self.assertEqual(aura.zone, "graveyard")

    def test_umbra_mystic_phased_out_does_not_grant(self) -> None:
        engine = _make_engine(("A", "B"))
        _place_card(
            engine,
            object_id="umbra_1",
            ref="obj_umbra_1",
            oracle_id=UMBRA_MYSTIC_ORACLE_ID,
            name=UMBRA_MYSTIC_NAME,
            owner="A",
            controller="A",
            zone="battlefield",
            phased_out=True,
        )
        bear = _place_card(
            engine,
            object_id="bear_a",
            ref="obj_bear_a",
            oracle_id=_GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        aura = _place_card(
            engine,
            object_id="aura_b",
            ref="obj_aura_b",
            oracle_id=_PACIFISM_OID,
            name="Pacifism",
            owner="B",
            controller="B",
            zone="battlefield",
            attached_to=bear.object_id,
        )
        bear.attachments.append(aura.object_id)

        self.assertEqual(umbra_mystic_bonus_instances(engine, "A"), 0)
        self.assertEqual(current_umbra_armor_protections(engine), ())


class P2SB68DesecrateRealityTests(unittest.TestCase):
    def test_exile_up_to_one_even_mv_per_opponent_and_adamant_return(self) -> None:
        engine = _make_engine(("A", "B", "C"))
        spell_card = _place_card(
            engine,
            object_id="dr_card",
            ref="obj_dr_card",
            oracle_id=DESECRATE_REALITY_ORACLE_ID,
            name=DESECRATE_REALITY_NAME,
            owner="A",
            controller="A",
            zone="stack",
        )
        # B has even-MV Bear (2) and odd-MV Llanowar Elves (1)
        b_bear = _place_card(
            engine,
            object_id="b_bear",
            ref="obj_b_bear",
            oracle_id=_GRIZZLY_BEARS_OID,
            name="Grizzly Bears",
            owner="B",
            controller="B",
            zone="battlefield",
        )
        b_elf = _place_card(
            engine,
            object_id="b_elf",
            ref="obj_b_elf",
            oracle_id=_LLANOWAR_ELVES_OID,
            name="Llanowar Elves",
            owner="B",
            controller="B",
            zone="battlefield",
        )
        # C has Plains (MV 0 -> even!)
        c_plains = _place_card(
            engine,
            object_id="c_plains",
            ref="obj_c_plains",
            oracle_id=_PLAINS_OID,
            name="Plains",
            owner="C",
            controller="C",
            zone="battlefield",
        )
        # A's graveyard has Sol Ring (permanent, MV 1 -> odd!) and Murder (instant, MV 3 -> NOT permanent!)
        a_sol = _place_card(
            engine,
            object_id="a_sol",
            ref="obj_a_sol",
            oracle_id=_SOL_RING_OID,
            name="Sol Ring",
            owner="A",
            controller="A",
            zone="graveyard",
        )
        a_murder = _place_card(
            engine,
            object_id="a_murder",
            ref="obj_a_murder",
            oracle_id=_MURDER_OID,
            name="Murder",
            owner="A",
            controller="A",
            zone="graveyard",
        )

        # Spent 3 colorless + 4 white = 7 mana -> Adamant TRUE!
        counts = SpellManaSpentCounts.from_payment(spell_card, {"C": 3, "W": 4})
        stack_item = StackItem(
            stack_id="s1",
            ref="stack_1",
            kind="spell",
            controller="A",
            label=DESECRATE_REALITY_NAME,
            card_object_id=spell_card.object_id,
            mana_spent_counts=counts,
        )
        engine.state.stack.append(stack_item)

        self.assertEqual(colorless_mana_spent_for_item(engine, stack_item), 3)

        # Bind both ops via stack_effect_binding hook
        bound_exile = _bind_original_occurrence_result(
            engine,
            stack_item,
            {"op": DESECRATE_EXILE_OP, "p2_b3_08_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound_exile)
        bound_adamant = _bind_original_occurrence_result(
            engine,
            stack_item,
            {"op": DESECRATE_ADAMANT_OP, "p2_b3_08_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound_adamant)
        self.assertEqual(bound_adamant[1]["colorless_spent"], 3)

        # Verify choice handler filters even MV for opponents (including MV 0 Plains, excluding MV 1 Elves)
        reg = default_semantic_choice_registry()
        exile_handler = reg.handler_for_operation(DESECRATE_EXILE_OP)
        query = _ChoiceQuery(
            [
                _ObjRow(b_bear.ref, b_bear.object_id, b_bear.logical_object_id, "Grizzly Bears", "B", "B", "battlefield", ("creature",), 2),
                _ObjRow(b_elf.ref, b_elf.object_id, b_elf.logical_object_id, "Llanowar Elves", "B", "B", "battlefield", ("creature",), 1),
                _ObjRow(c_plains.ref, c_plains.object_id, c_plains.logical_object_id, "Plains", "C", "C", "battlefield", ("land",), 0),
                _ObjRow(a_sol.ref, a_sol.object_id, a_sol.logical_object_id, "Sol Ring", "A", "A", "graveyard", ("artifact",), 1),
                _ObjRow(a_murder.ref, a_murder.object_id, a_murder.logical_object_id, "Murder", "A", "A", "graveyard", ("instant",), 3),
            ],
            ("A", "B", "C"),
            "A",
        )
        ctx = _ChoiceContext(query, "A", "A")
        prep1 = exile_handler.prepare(bound_exile[1], ctx)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(prep1.request.choice.legal_refs, (b_bear.ref,))
        comp1 = exile_handler.complete(_Continuation(prep1.continuation_effect), {"cards": [b_bear.ref]}, query)
        self.assertEqual(len(comp1.prepend_effects), 1)
        prep2 = exile_handler.prepare(comp1.prepend_effects[0], ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, (c_plains.ref,))
        comp2 = exile_handler.complete(_Continuation(prep2.continuation_effect), {"cards": [c_plains.ref]}, query)
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], DesecrateRealityExileIntent)

        # Execute exile intent
        execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(b_bear.zone, "exile")
        self.assertEqual(c_plains.zone, "exile")
        self.assertEqual(b_elf.zone, "battlefield")

        # Verify adamant handler offers ONLY Sol Ring (excludes Murder instant)
        adamant_handler = reg.handler_for_operation(DESECRATE_ADAMANT_OP)
        aprep = adamant_handler.prepare(bound_adamant[1], ctx)
        self.assertIsNotNone(aprep.request)
        self.assertEqual(aprep.request.choice.legal_refs, (a_sol.ref,))
        acomp = adamant_handler.complete(_Continuation(aprep.continuation_effect), {"cards": [a_sol.ref]}, query)
        self.assertEqual(len(acomp.intents), 1)
        self.assertIsInstance(acomp.intents[0], DesecrateRealityAdamantReturnIntent)

        execute_creation_intent(engine, acomp.intents[0])
        self.assertEqual(a_sol.zone, "battlefield")
        self.assertEqual(a_sol.controller, "A")
        self.assertEqual(a_murder.zone, "graveyard")

        # Secret redaction sanity via StateProjector
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("A", pkt["state"]["players"])
        self.assertIn("hand_n", pkt["state"]["players"]["B"])

    def test_adamant_skipped_when_fewer_than_three_colorless_spent(self) -> None:
        engine = _make_engine(("A", "B"))
        spell_card = _place_card(
            engine,
            object_id="dr_card",
            ref="obj_dr_card",
            oracle_id=DESECRATE_REALITY_ORACLE_ID,
            name=DESECRATE_REALITY_NAME,
            owner="A",
            controller="A",
            zone="stack",
        )
        a_sol = _place_card(
            engine,
            object_id="a_sol",
            ref="obj_a_sol",
            oracle_id=_SOL_RING_OID,
            name="Sol Ring",
            owner="A",
            controller="A",
            zone="graveyard",
        )
        counts = SpellManaSpentCounts.from_payment(spell_card, {"C": 2, "W": 5})
        stack_item = StackItem(
            stack_id="s1",
            ref="stack_1",
            kind="spell",
            controller="A",
            label=DESECRATE_REALITY_NAME,
            card_object_id=spell_card.object_id,
            mana_spent_counts=counts,
        )
        engine.state.stack.append(stack_item)
        bound = bind_p2_b3_08_effect(engine, stack_item, {"op": DESECRATE_ADAMANT_OP, "p2_b3_08_version": 1})
        self.assertEqual(bound["colorless_spent"], 2)

        handler = default_semantic_choice_registry().handler_for_operation(DESECRATE_ADAMANT_OP)
        query = _ChoiceQuery(
            [_ObjRow(a_sol.ref, a_sol.object_id, a_sol.logical_object_id, "Sol Ring", "A", "A", "graveyard", ("artifact",), 1)],
            ("A", "B"),
            "A",
        )
        prep = handler.prepare(bound, _ChoiceContext(query, "A", "A"))
        self.assertIsNone(prep.request)
        self.assertEqual(prep.preparation_intents, ())
        self.assertEqual(a_sol.zone, "graveyard")
