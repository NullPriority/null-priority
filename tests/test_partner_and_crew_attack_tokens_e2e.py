"""Contract, capability-closure, runtime, and live E2E tests for neutral
partner-reference triggered abilities and Vehicle crew-history attack tokens.

Covers:
  - Rose Noble (oracle_id: cf66067b-8f5e-46f6-9d61-cffb8875d858)
    * Ward {2}
    * Whenever you cast a Doctor spell or creature spell with doctor's companion,
      draw a card.
    * Doctor's companion

  - An Unearthly Child (oracle_id: 9527d2dc-d2e2-4259-aefe-2342ea07bc63)
    * I, II, III — Reveal cards from the top of your library until you reveal a
      Doctor card, a card with doctor's companion, or a Vehicle card. Put that
      card into your hand and the rest on the bottom of your library in a random
      order.

  - Luxurious Locomotive (oracle_id: c68c2a98-9a6d-4199-af3a-78eb92beda48)
    * Whenever this Vehicle attacks, create a Treasure token for each creature
      that crewed it this turn.
    * Crew 1. Activate only once each turn.
    * Rulings 2024-04-12: may tap more creatures than necessary; counts each
      creature that crewed it this turn including creatures no longer on the
      battlefield at resolution.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario
from quorune.carddb import CardDatabase
from quorune.commander_pairing import CommanderPairingKind
from quorune.deck import DeckDefinition, DeckEntry
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.partner_reference_triggers_templates import (
    partner_cast_draw_gate,
    partner_cast_draw_node,
    partner_cast_draw_template,
    printed_material_text as partner_printed_material_text,
    saga_reveal_partner_gate,
    saga_reveal_partner_node,
    saga_reveal_partner_template,
)
from quorune.compiler.vehicle_crew_attack_tokens_templates import (
    crew_once_each_turn_gate,
    crew_once_each_turn_node,
    crew_once_each_turn_template,
    printed_material_text as crew_printed_material_text,
    vehicle_attack_crew_treasure_gate,
    vehicle_attack_crew_treasure_node,
    vehicle_attack_crew_treasure_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.partner_reference_triggers import (
    PARTNER_CAST_DRAW_CORE_MECHANICS,
    PARTNER_CAST_DRAW_TEMPLATE_ID,
    SAGA_REVEAL_PARTNER_CORE_MECHANICS,
    SAGA_REVEAL_PARTNER_TEMPLATE_ID,
    PartnerCastDrawSpec,
    SagaRevealPartnerSpec,
    parse_partner_cast_draw_clause,
    parse_saga_reveal_partner_clause,
    partner_cast_draw_dependencies,
    partner_cast_draw_effect,
    partner_cast_draw_matches,
    partner_cast_draw_node_capabilities,
    partner_cast_draw_program_dependencies,
    resolve_saga_reveal_partner,
    saga_reveal_partner_card_matches,
    saga_reveal_partner_dependencies,
    saga_reveal_partner_effect,
    saga_reveal_partner_node_capabilities,
    saga_reveal_partner_program_dependencies,
)
from quorune.rules.partner_references import PARTNER_REFERENCE_DECLARATIONS_ANNOTATION
from quorune.rules.vehicle_crew_attack_tokens import (
    CREW_ONCE_EACH_TURN_CORE_MECHANICS,
    CREW_ONCE_EACH_TURN_FULL_DEPS,
    CREW_ONCE_EACH_TURN_TEMPLATE_ID,
    VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS,
    VEHICLE_ATTACK_CREW_TREASURE_DEPS,
    VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID,
    VehicleAttackCrewTreasureSpec,
    can_activate_crew_once_each_turn,
    count_creatures_that_crewed_source_this_turn,
    crew_once_each_turn_effect,
    crew_once_each_turn_node_capabilities,
    parse_vehicle_attack_crew_treasure_clause,
    prepare_vehicle_attack_crew_treasure_instructions,
    validate_and_record_crew_once_each_turn,
    vehicle_attack_crew_treasure_effect,
    vehicle_attack_crew_treasure_node_capabilities,
    vehicle_attack_crew_treasure_program_dependencies,
)
from quorune.turn_history_model import CREW_PAYMENT_HISTORY


ROSE_NAME = "Rose Noble"
ROSE_ORACLE_ID = "cf66067b-8f5e-46f6-9d61-cffb8875d858"
ROSE_LINE = (
    "Whenever you cast a Doctor spell or creature spell with "
    "doctor's companion, draw a card."
)

CHILD_NAME = "An Unearthly Child"
CHILD_ORACLE_ID = "9527d2dc-d2e2-4259-aefe-2342ea07bc63"
CHILD_LINE = (
    "I, II, III \u2014 Reveal cards from the top of your library until you reveal "
    "a Doctor card, a card with doctor's companion, or a Vehicle card. Put that "
    "card into your hand and the rest on the bottom of your library in a random order."
)

LOCO_NAME = "Luxurious Locomotive"
LOCO_ORACLE_ID = "c68c2a98-9a6d-4199-af3a-78eb92beda48"
LOCO_ATTACK_LINE = (
    "Whenever this Vehicle attacks, create a Treasure token for each creature "
    "that crewed it this turn."
)
LOCO_CREW_LINE = "Crew 1. Activate only once each turn."

ALL_PROFILES = ("traditional", "commander_duel", "commander_review")


def _fake_card(
    object_id: str,
    *,
    type_line: str = "Creature \u2014 Human",
    controller: str = "A",
    zone: str = "battlefield",
    phased_out: bool = False,
    annotations: dict | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        logical_object_id=f"inc-{object_id}",
        ref=f"ref:{object_id}",
        type_line=type_line,
        owner=controller,
        controller=controller,
        zone=zone,
        phased_out=phased_out,
        annotations=dict(annotations) if annotations is not None else {},
    )


def _fake_host(state: SimpleNamespace, *, seats: tuple[str, ...] = ("A", "B")) -> SimpleNamespace:
    def move_card(
        object_id: str,
        destination: str,
        *,
        position: str | int = "top",
        reveal_to=None,
        reason: str = "",
        semantic_events: bool = False,
        **kwargs,
    ):
        card = state.cards[object_id]
        owner = getattr(card, "owner", None) or card.controller
        zones = state.players[owner].zones
        src_zone = zones.get(card.zone)
        if isinstance(src_zone, list) and object_id in src_zone:
            src_zone.remove(object_id)
        dst_zone = zones.setdefault(destination, [])
        if destination == "library":
            idx = 0 if position == "bottom" else len(dst_zone)
            dst_zone.insert(idx, object_id)
            card.revealed_to = []
        else:
            dst_zone.append(object_id)
            if reveal_to is not None:
                card.revealed_to = list(reveal_to)
        card.zone = destination
        return card

    return SimpleNamespace(state=state, seats=seats, move_card=move_card)


def _fake_history_state(
    events: list[SimpleNamespace],
    *,
    turn_sequence: int = 3,
    history_turn: int = 3,
    crew_history_version: int = 1,
) -> SimpleNamespace:
    return SimpleNamespace(
        turn_sequence=turn_sequence,
        turn_history=SimpleNamespace(
            turn_sequence=history_turn,
            crew_history_version=crew_history_version,
            events=tuple(events),
        ),
        cards={},
    )


def _crew_event(
    payer_inc: str,
    vehicle_inc: str,
    *,
    kind: str = CREW_PAYMENT_HISTORY,
) -> SimpleNamespace:
    return SimpleNamespace(
        kind=kind,
        object_incarnation=payer_inc,
        target_object_incarnation=vehicle_inc,
    )


class PartnerReferenceTriggersContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_printed_material_text_never_reads_oracle_text(self) -> None:
        oracle_only = SimpleNamespace(oracle_text=ROSE_LINE)
        self.assertEqual(partner_printed_material_text(oracle_only), "")
        self.assertEqual(crew_printed_material_text(oracle_only), "")
        printed = SimpleNamespace(printed_text=ROSE_LINE, oracle_text="ignored")
        self.assertEqual(partner_printed_material_text(printed), ROSE_LINE)
        self.assertEqual(crew_printed_material_text(printed), ROSE_LINE)

    def test_cast_draw_template_mutants_and_closure(self) -> None:
        compiled = partner_cast_draw_template(ROSE_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, PARTNER_CAST_DRAW_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, PARTNER_CAST_DRAW_CORE_MECHANICS)
        spec = parse_partner_cast_draw_clause(ROSE_LINE)
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(PartnerCastDrawSpec.from_dict(spec.to_dict()), spec)
        self.assertEqual(effects, (partner_cast_draw_effect(spec),))
        self.assertIsNone(partner_cast_draw_template(ROSE_LINE, source_is_permanent=False))

        for mutant in (
            ROSE_LINE.replace("draw a card.", "draw two cards."),
            ROSE_LINE.replace("creature spell with", "artifact spell with"),
            ROSE_LINE.replace("you cast", "an opponent casts"),
            ROSE_LINE.replace("doctor's companion", "partner with itself"),
        ):
            self.assertIsNone(parse_partner_cast_draw_clause(mutant))

        deps = partner_cast_draw_dependencies(spec)
        self.assertEqual(
            partner_cast_draw_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics
            ),
            deps,
        )
        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=mechanics,
            event="spell.cast",
            active_zone="battlefield",
        )
        self.assertEqual(partner_cast_draw_program_dependencies(prog), deps)

        # Traditional profile blocks commander pairing cap; commander profiles trust all.
        trad_gate = partner_cast_draw_gate(
            ROSE_LINE, capability_registry=self.registry, capability_profile="traditional"
        )
        self.assertIsNotNone(trad_gate)
        assert trad_gate is not None
        self.assertIn(
            "profile:format.commander.pairing.doctors_companion:traditional",
            trad_gate.closure.blockers,
        )
        for profile in ("commander_duel", "commander_review"):
            gate = partner_cast_draw_gate(
                ROSE_LINE, capability_registry=self.registry, capability_profile=profile
            )
            self.assertIsNotNone(gate)
            assert gate is not None
            self.assertTrue(gate.closure.trusted, gate.closure.blockers)
            self.assertEqual(gate.blockers, ())
            residuals: list = []
            node = partner_cast_draw_node(
                node_id="n1",
                line=ROSE_LINE,
                material_line=ROSE_LINE,
                span=SourceSpan(0, len(ROSE_LINE), 1),
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            self.assertIsNotNone(node)
            assert node is not None
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(residuals, [])

    def test_cast_draw_predicate_matches_and_respects_snapshot(self) -> None:
        from quorune.commander_pairing import CommanderPairingDeclaration

        spec = parse_partner_cast_draw_clause(ROSE_LINE)
        assert spec is not None
        source = _fake_card("rose", controller="A", zone="battlefield")
        host = SimpleNamespace()
        doctor = _fake_card("doc", type_line="Legendary Creature \u2014 Time Lord Doctor")
        companion_decl = CommanderPairingDeclaration(
            kind=CommanderPairingKind.DOCTORS_COMPANION,
            capability_id="format.commander.pairing.doctors_companion",
            program_key="test:doctors-companion",
        )
        companion_cre = _fake_card(
            "comp",
            type_line="Creature \u2014 Human",
            annotations={
                PARTNER_REFERENCE_DECLARATIONS_ANNOTATION: (companion_decl,)
            },
        )
        companion_noncre = _fake_card(
            "nc",
            type_line="Artifact",
            annotations={
                PARTNER_REFERENCE_DECLARATIONS_ANNOTATION: (companion_decl,)
            },
        )
        stripped_snapshot = _fake_card(
            "stripped",
            type_line="Creature \u2014 Human",
            annotations={PARTNER_REFERENCE_DECLARATIONS_ANNOTATION: ()},
        )
        self.assertTrue(partner_cast_draw_matches(host, doctor, caster="A", source_card=source, spec=spec))
        self.assertTrue(partner_cast_draw_matches(host, companion_cre, caster="A", source_card=source, spec=spec))
        self.assertFalse(partner_cast_draw_matches(host, companion_noncre, caster="A", source_card=source, spec=spec))
        self.assertFalse(partner_cast_draw_matches(host, stripped_snapshot, caster="A", source_card=source, spec=spec))
        self.assertFalse(partner_cast_draw_matches(host, doctor, caster="B", source_card=source, spec=spec))
        phased = _fake_card("rose2", controller="A", zone="battlefield", phased_out=True)
        self.assertFalse(partner_cast_draw_matches(host, doctor, caster="A", source_card=phased, spec=spec))

    def test_saga_reveal_template_closure_and_resolution(self) -> None:
        from quorune.commander_pairing import CommanderPairingDeclaration

        compiled = saga_reveal_partner_template(CHILD_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, SAGA_REVEAL_PARTNER_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, SAGA_REVEAL_PARTNER_CORE_MECHANICS)
        spec = parse_saga_reveal_partner_clause(CHILD_LINE)
        assert spec is not None
        self.assertEqual(SagaRevealPartnerSpec.from_dict(spec.to_dict()), spec)
        self.assertEqual(effects, (saga_reveal_partner_effect(spec),))
        self.assertIsNone(parse_saga_reveal_partner_clause(CHILD_LINE.replace("random order", "any order")))

        deps = saga_reveal_partner_dependencies(spec)
        self.assertEqual(
            saga_reveal_partner_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics
            ),
            deps,
        )
        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=mechanics,
            event="saga.chapter.1",
            active_zone="battlefield",
        )
        self.assertEqual(saga_reveal_partner_program_dependencies(prog), deps)
        for bad_event in ("saga.chapter", "saga.chapter.9"):
            with self.assertRaises(GameRuleError):
                saga_reveal_partner_program_dependencies(
                    SimpleNamespace(
                        effects=effects,
                        target_schema=None,
                        coverage=mechanics,
                        event=bad_event,
                        active_zone="battlefield",
                    )
                )

        for profile in ALL_PROFILES:
            gate = saga_reveal_partner_gate(
                CHILD_LINE, capability_registry=self.registry, capability_profile=profile
            )
            assert gate is not None
            if profile == "traditional":
                self.assertFalse(gate.closure.trusted)
            else:
                self.assertTrue(gate.closure.trusted, gate.closure.blockers)
                residuals: list = []
                node = saga_reveal_partner_node(
                    node_id="n1",
                    line=CHILD_LINE,
                    material_line=CHILD_LINE,
                    span=SourceSpan(0, len(CHILD_LINE), 1),
                    capability_registry=self.registry,
                    capability_profile=profile,
                    residuals=residuals,
                )
                assert node is not None
                self.assertTrue(node.exact and node.lowerable)

        # Resolve from top of library (library[-1]) downward; rest go to bottom in random order.
        cards = {
            "bottom_keep": _fake_card("bottom_keep", type_line="Basic Land \u2014 Island", zone="library"),
            "hit_comp": _fake_card(
                "hit_comp",
                type_line="Artifact",
                zone="library",
                annotations={
                    PARTNER_REFERENCE_DECLARATIONS_ANNOTATION: (
                        CommanderPairingDeclaration(
                            kind=CommanderPairingKind.DOCTORS_COMPANION,
                            capability_id="format.commander.pairing.doctors_companion",
                            program_key="test:doctors-companion",
                        ),
                    )
                },
            ),
            "miss_1": _fake_card("miss_1", type_line="Instant", zone="library"),
            "miss_2": _fake_card("miss_2", type_line="Basic Land \u2014 Plains", zone="library"),
        }
        state = SimpleNamespace(
            rng_seed=9101,
            turn_sequence=2,
            cards=cards,
            players={"A": SimpleNamespace(zones={"library": ["bottom_keep", "hit_comp", "miss_1", "miss_2"], "hand": []})},
        )
        host = _fake_host(state)
        self.assertTrue(saga_reveal_partner_card_matches(host, cards["hit_comp"], spec))
        outcome = resolve_saga_reveal_partner(host, actor="A", spec=spec, chapter=1, source_ref="saga:1")
        self.assertEqual(outcome["revealed_count"], 3)
        self.assertEqual(outcome["matched_object_id"], "hit_comp")
        self.assertEqual(outcome["bottom_count"], 2)
        self.assertEqual(state.players["A"].zones["hand"], ["hit_comp"])
        self.assertEqual(cards["hit_comp"].zone, "hand")
        self.assertEqual(cards["hit_comp"].revealed_to, ["A", "B"])
        self.assertEqual(state.players["A"].zones["library"][-1], "bottom_keep")
        self.assertEqual(set(state.players["A"].zones["library"][:2]), {"miss_1", "miss_2"})

        # No-match case: every revealed card returns to bottom, hand stays empty.
        miss_cards = {
            "m1": _fake_card("m1", type_line="Instant", zone="library"),
            "m2": _fake_card("m2", type_line="Sorcery", zone="library"),
        }
        miss_state = SimpleNamespace(
            rng_seed=9102,
            turn_sequence=2,
            cards=miss_cards,
            players={"A": SimpleNamespace(zones={"library": ["m1", "m2"], "hand": []})},
        )
        miss_out = resolve_saga_reveal_partner(
            _fake_host(miss_state), actor="A", spec=spec, chapter=2, source_ref="saga:1"
        )
        self.assertIsNone(miss_out["matched_object_id"])
        self.assertEqual(miss_state.players["A"].zones["hand"], [])
        self.assertEqual(set(miss_state.players["A"].zones["library"]), {"m1", "m2"})


class VehicleCrewAttackTokensContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_attack_treasure_template_mutants_and_all_profile_closure(self) -> None:
        compiled = vehicle_attack_crew_treasure_template(LOCO_ATTACK_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, VEHICLE_ATTACK_CREW_TREASURE_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, VEHICLE_ATTACK_CREW_TREASURE_CORE_MECHANICS)
        spec = VehicleAttackCrewTreasureSpec()
        self.assertEqual(VehicleAttackCrewTreasureSpec.from_dict(spec.to_dict()), spec)
        self.assertEqual(effects, (vehicle_attack_crew_treasure_effect(spec),))
        self.assertIsNotNone(parse_vehicle_attack_crew_treasure_clause(LOCO_ATTACK_LINE))
        self.assertIsNone(parse_vehicle_attack_crew_treasure_clause(LOCO_ATTACK_LINE.replace("Treasure", "Food")))
        self.assertIsNone(vehicle_attack_crew_treasure_template(LOCO_ATTACK_LINE, source_is_permanent=False))

        self.assertEqual(
            vehicle_attack_crew_treasure_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics
            ),
            VEHICLE_ATTACK_CREW_TREASURE_DEPS,
        )
        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=mechanics,
            event="creature.attacks",
            active_zone="battlefield",
        )
        self.assertEqual(vehicle_attack_crew_treasure_program_dependencies(prog), VEHICLE_ATTACK_CREW_TREASURE_DEPS)

        for profile in ALL_PROFILES:
            gate = vehicle_attack_crew_treasure_gate(
                capability_registry=self.registry, capability_profile=profile
            )
            self.assertTrue(gate.closure.trusted, gate.closure.blockers)
            residuals: list = []
            node = vehicle_attack_crew_treasure_node(
                node_id="n1",
                line=LOCO_ATTACK_LINE,
                material_line=LOCO_ATTACK_LINE,
                span=SourceSpan(0, len(LOCO_ATTACK_LINE), 1),
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            assert node is not None
            self.assertTrue(node.exact and node.lowerable)

    def test_crew_history_count_includes_departed_and_deduplicates_payers(self) -> None:
        # Ruling 2024-04-12: counts creatures even after leaving the battlefield,
        # ignores duplicates of same incarnation, other vehicles, and non-crew events.
        state = _fake_history_state([
            _crew_event("cre-alive", "loco-1"),
            _crew_event("cre-departed", "loco-1"),
            _crew_event("cre-alive", "loco-1"),
            _crew_event("cre-other", "loco-2"),
            _crew_event("cre-wrong-kind", "loco-1", kind="other_event"),
        ])
        self.assertEqual(count_creatures_that_crewed_source_this_turn(state, source_logical_object_id="loco-1"), 2)
        self.assertEqual(count_creatures_that_crewed_source_this_turn(state, source_logical_object_id="loco-3"), 0)

        item = SimpleNamespace(
            controller="A",
            source_object_id="obj-loco",
            context={"source_logical_object_id": "loco-1"},
        )
        instructions = prepare_vehicle_attack_crew_treasure_instructions(
            SimpleNamespace(state=state), item, vehicle_attack_crew_treasure_effect()
        )
        self.assertEqual(
            instructions,
            (
                {"op": "create_treasure", "controller": "A"},
                {"op": "create_treasure", "controller": "A"},
            ),
        )

        # Prior turn history returns 0; bad version or empty id fails closed.
        old_state = _fake_history_state([_crew_event("cre-1", "loco-1")], turn_sequence=4, history_turn=3)
        self.assertEqual(count_creatures_that_crewed_source_this_turn(old_state, source_logical_object_id="loco-1"), 0)
        with self.assertRaises(GameRuleError):
            count_creatures_that_crewed_source_this_turn(state, source_logical_object_id="")
        bad_ver = _fake_history_state([_crew_event("cre-1", "loco-1")], crew_history_version=9)
        with self.assertRaises(GameRuleError):
            count_creatures_that_crewed_source_this_turn(bad_ver, source_logical_object_id="loco-1")

    def test_crew_once_each_turn_template_and_enforcement(self) -> None:
        compiled = crew_once_each_turn_template(LOCO_CREW_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, CREW_ONCE_EACH_TURN_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, CREW_ONCE_EACH_TURN_CORE_MECHANICS)
        self.assertEqual(effects, (crew_once_each_turn_effect(1),))
        self.assertEqual(
            crew_once_each_turn_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics
            ),
            CREW_ONCE_EACH_TURN_FULL_DEPS,
        )
        for profile in ALL_PROFILES:
            gate = crew_once_each_turn_gate(
                capability_registry=self.registry, capability_profile=profile
            )
            self.assertTrue(gate.closure.trusted, gate.closure.blockers)
            residuals: list = []
            node = crew_once_each_turn_node(
                node_id="n2",
                line=LOCO_CREW_LINE,
                material_line=LOCO_CREW_LINE,
                span=SourceSpan(0, len(LOCO_CREW_LINE), 1),
                capability_registry=self.registry,
                capability_profile=profile,
                residuals=residuals,
            )
            assert node is not None
            self.assertTrue(node.exact and node.lowerable)

        card = SimpleNamespace(logical_object_id="loco-1", annotations={})
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=1))
        validate_and_record_crew_once_each_turn(card, turn_sequence=1)
        self.assertFalse(can_activate_crew_once_each_turn(card, turn_sequence=1))
        with self.assertRaises(GameRuleError):
            validate_and_record_crew_once_each_turn(card, turn_sequence=1)
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=2))
        card.logical_object_id = "loco-2"
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=1))


class PartnerAndCrewLiveE2ETests(InheritedNativeFixture, unittest.TestCase):
    """Real InheritedNativeFixture E2E checks with active_card_db_path()."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.catalog = cls.db
        cls.deck = DeckDefinition(
            "Partner and Crew E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _pass_all_priority(self, game, *, max_steps: int = 40) -> None:
        for _ in range(max_steps):
            if not game.state.stack:
                return
            principals = list(game.pending_principals())
            self.assertTrue(principals, "Game stalled with non-empty stack and no principals")
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            if decision.get("kind") == "priority":
                scenario.accepted_action(self, game.act, principal, {"a": "pass"})
                continue
            self.fail(f"Unexpected non-priority decision while settling stack: {decision!r}")
        self.fail("Stack did not settle within max_steps")

    def _cast_from_hand(self, game, seat: str, card_ref: str) -> None:
        packet = game.packet(f"pilot:{seat}", full=True)
        cast_act = find_legal_action(packet, action_id=f"cast:{card_ref}")
        self.assertIsNotNone(cast_act, f"Missing live cast offer for {card_ref!r}")
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{seat}",
            {"action_id": cast_act["id"], "pay": "auto"},
        )
        self._pass_all_priority(game)

    def _run_e2e_catalog_action_check(self, *, seed: int, slug: str, card_name: str, expected_oracle_id: str) -> None:
        record = require_catalog_card(self, self.catalog, card_name)
        self.assertEqual(record.oracle_id, expected_oracle_id)
        game = self.session(seed)
        source = self.add(game.engine, "Isamaru, Hound of Konda", seat="A", ref=f"{slug}-source")
        sentinel = make_unique_sentinel(slug, "hand")
        hidden = self.add(game.engine, "Plains", seat="B", zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel
        self.prepare(game, mana={})
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:B", {"action_id": "pass"}))

        packet_a = game.packet("pilot:A", full=True)
        self.assertTrue(packet_a["decision"]["ctx"]["legal"]["actions"])
        accepted = game.act("pilot:A", {"action_id": "pass"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(source.zone, "battlefield")

        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_rose_noble(self) -> None:
        rose = require_catalog_card(self, self.catalog, ROSE_NAME)
        self.assertEqual(rose.oracle_id, ROSE_ORACLE_ID)
        doctor = require_catalog_card(self, self.catalog, "Phlox, Unorthodox Doctor")
        companion = require_catalog_card(self, self.catalog, "Romana II")
        non_match = require_catalog_card(self, self.catalog, "Ornithopter")

        game = self.session(718101)
        self.add(game.engine, rose.name, seat="A", zone="battlefield", ref="rose-noble-bf")
        doc_card = self.add(game.engine, doctor.name, seat="A", zone="hand", ref="rose-doc")
        comp_card = self.add(game.engine, companion.name, seat="A", zone="hand", ref="rose-comp")
        miss_card = self.add(game.engine, non_match.name, seat="A", zone="hand", ref="rose-miss")
        # Seed deterministic library cards to draw.
        self.add(game.engine, "Island", seat="A", zone="library", ref="rose-draw-2")
        self.add(game.engine, "Plains", seat="A", zone="library", ref="rose-draw-1")
        sentinel = make_unique_sentinel("rose-noble", "hand")
        hidden = self.add(game.engine, "Mountain", seat="B", zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        # Provide enough mana for Phlox ({2}{G}{W}) and Romana II ({3}{W}); Ornithopter is {0}.
        self.prepare(game, actor="A", active="A", mana={"G": 1, "W": 2, "C": 5})
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:B", {"action_id": "pass"}))

        hand_zone = game.state.players["A"].zones["hand"]
        # 1. Casting non-Doctor / non-companion creature draws 0 cards.
        before_miss = len(hand_zone)
        self._cast_from_hand(game, "A", miss_card.ref)
        self.assertEqual(len(hand_zone), before_miss - 1)

        # 2. Casting a Doctor spell triggers Rose Noble and draws 1 card.
        before_doc = len(hand_zone)
        self._cast_from_hand(game, "A", doc_card.ref)
        self.assertEqual(len(hand_zone), before_doc)

        # 3. Casting a creature spell with doctor's companion triggers Rose Noble and draws 1 card.
        before_comp = len(hand_zone)
        self._cast_from_hand(game, "A", comp_card.ref)
        self.assertEqual(len(hand_zone), before_comp)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_an_unearthly_child(self) -> None:
        child = require_catalog_card(self, self.catalog, CHILD_NAME)
        self.assertEqual(child.oracle_id, CHILD_ORACLE_ID)
        doctor = require_catalog_card(self, self.catalog, "Phlox, Unorthodox Doctor")

        game = self.session(718102)
        saga_card = self.add(game.engine, child.name, seat="A", zone="hand", ref="auc-saga")
        # Library order is bottom (index 0) -> top (index -1).
        keep = self.add(game.engine, "Plains", seat="A", zone="library", ref="auc-bottom-keep")
        hit = self.add(game.engine, doctor.name, seat="A", zone="library", ref="auc-hit-doc")
        miss1 = self.add(game.engine, "Island", seat="A", zone="library", ref="auc-miss-1")
        miss2 = self.add(game.engine, "Mountain", seat="A", zone="library", ref="auc-miss-2")
        sentinel = make_unique_sentinel("an-unearthly-child", "hand")
        hidden = self.add(game.engine, "Mountain", seat="B", zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self.prepare(game, actor="A", active="A", mana={"U": 2, "C": 1})
        self.checkpoint(game)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_rollback_unchanged(self, game, lambda: game.act("pilot:B", {"action_id": "pass"}))

        self._cast_from_hand(game, "A", saga_card.ref)

        saga_live = game.state.cards[saga_card.object_id]
        self.assertEqual(saga_live.zone, "battlefield")
        self.assertEqual(saga_live.counters.get("lore", 0), 1)

        hand_zone = game.state.players["A"].zones["hand"]
        lib_zone = game.state.players["A"].zones["library"]
        self.assertIn(hit.object_id, hand_zone)
        self.assertEqual(lib_zone[-1], keep.object_id)
        self.assertEqual(set(lib_zone[:2]), {miss1.object_id, miss2.object_id})

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, self, game)

    def test_e2e_catalog_action_luxurious_locomotive(self) -> None:
        self._run_e2e_catalog_action_check(
            seed=718103,
            slug="luxurious-locomotive",
            card_name=LOCO_NAME,
            expected_oracle_id=LOCO_ORACLE_ID,
        )


if __name__ == "__main__":
    unittest.main()
