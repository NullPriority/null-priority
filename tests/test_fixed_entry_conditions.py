from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from common import (
    DB_PATH, ROOT, assert_fixture_replays, keep_all, load_fixture_decks, make_session,
    register_current_fixture_programs,
)
from common import minimal_card_record
from quorune.activation_condition_model import (
    ACTIVATION_PUBLIC_QUERY_CAPABILITY,
)
from quorune.card_programs import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.entry_state_templates import static_entry_state_handler
from quorune.entry_state_conditions import (
    FIXED_ENTRY_CONDITION_HANDLER_ID,
    FixedEntryCondition,
    FixedEntryConditionError,
    FixedEntryMetric,
)
from quorune.model import CardInstance
from quorune.oracle_ir import generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.replacement_effects import ReplacementChoiceRequired
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.entry_state import (
    FixedEntryConditionReplacementHandler,
)
from scripts.build_test_database import build_fixture_database
from fixture_db_support import build_fixture_card_database, attach_fixture_db_deck, write_fixture_card_subset
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from engine_advance_support import (
    grant_priority_and_reset_checkpoint, keep_all_and_clear_pending, start_precombat_main,
)
from runtime_assertion_support import advance_journey_until
from stub_state_support import NoRulingsDatabase


_NoRulingsDatabase = NoRulingsDatabase


def _record(
    text: str,
    *,
    name: str = "Fixed Entry Condition",
    suffix: int = 1,
) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"00000000-0000-4000-8000-{614120000 + suffix:012d}",
        name=name,
        mana_cost="",
        mana_value=0,
        type_line="Land",
        oracle_text=text,
        produced_mana=("C",),
    )


def focused_database(directory: str) -> CardDatabase:
    return build_fixture_card_database(directory, "fixed-entry-conditions.sqlite3", ('scryfall-exact-lists.json', 'typed-land-entry-cards.json', 'external-entry-tapped-cards.json'))


class FixedEntryConditionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.capabilities = load_default_capability_registry()

    def compile(self, record: CardRecord, *, trust_level: str = "trusted"):
        return compile_card_program(
            _NoRulingsDatabase(),
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level=trust_level,
        )

    def test_fixed_entry_condition_family_compiles_capability_closed(self):
        cases = (
            (
                "This land enters tapped unless it’s your first, second, or third turn of the game.",
                "zone-entry-state-self-first-three-turns-v1",
            ),
            (
                "This land enters tapped unless you control two or fewer other lands.",
                "zone-entry-state-self-other-land-count-v1",
            ),
            (
                "This land enters tapped unless you control two or more other lands.",
                "zone-entry-state-self-other-land-count-v1",
            ),
            (
                "If you control two or more other lands, this land enters tapped.",
                "zone-entry-state-self-other-land-count-tapped-when-met-v1",
            ),
            (
                "This land enters tapped unless you control two or more basic lands.",
                "zone-entry-state-self-basic-land-count-v1",
            ),
            (
                "This land enters tapped unless a player has 13 or less life.",
                "zone-entry-state-self-player-life-maximum-v1",
            ),
            (
                "This land enters tapped unless your opponents control eight or more lands.",
                "zone-entry-state-self-opponent-land-count-v1",
            ),
            (
                "This land enters tapped unless you control a basic land.",
                "zone-entry-state-self-controlled-basic-land-v1",
            ),
            (
                "Named Fortress enters tapped unless you control a legendary creature.",
                "zone-entry-state-self-controlled-legendary-creature-v1",
            ),
            (
                "This land enters tapped unless you control a legendary green creature.",
                "zone-entry-state-self-controlled-legendary-green-creature-v1",
            ),
            (
                "This land enters tapped unless you control a Mount or Vehicle.",
                "zone-entry-state-self-controlled-mount-or-vehicle-v1",
            ),
            (
                "Named Observatory enters tapped unless you control a planeswalker.",
                "zone-entry-state-self-controlled-planeswalker-v1",
            ),
            (
                "This land enters tapped unless you control an Equipment.",
                "zone-entry-state-self-controlled-equipment-v1",
            ),
            (
                "This land enters tapped unless you control three or more other Mountains.",
                "zone-entry-state-self-controlled-basic-subtype-count-v1",
            ),
        )
        for index, (text, template_id) in enumerate(cases, start=1):
            with self.subTest(text=text):
                record = _record(
                    text,
                    name=(" ".join(text.split()[:2]) if text.startswith("Named ") else "Fixed Entry Condition"),
                    suffix=index,
                )
                lowered = static_entry_state_handler(
                    text,
                    source_name=record.name,
                )
                self.assertIsNotNone(lowered)
                self.assertEqual(template_id, lowered[0])
                self.assertEqual(
                    FIXED_ENTRY_CONDITION_HANDLER_ID,
                    lowered[1]["handler_id"],
                )
                program = self.compile(record)
                self.assertEqual((), program.residuals)
                ability = next(
                    ability
                    for ability in program.abilities
                    if ability.handlers
                    and ability.handlers[0]["handler_id"]
                    == FIXED_ENTRY_CONDITION_HANDLER_ID
                )
                self.assertEqual(
                    ["zone.entry.tapped_state.fixed_condition"],
                    ability.capability_dependencies,
                )
                self.assertTrue(ability.capability_closure["trusted"])
                self.assertIn(
                    "zone.entry.tapped_state",
                    ability.capability_closure["reachable"],
                )

    def test_fixed_entry_condition_shapes_and_unsupported_grammar_fail_closed(self):
        unsupported = (
            "This land enters tapped unless it's your first, second, or fourth turn of the game.",
            "This creature enters tapped unless it's your second turn.",
            "This land enters tapped unless an opponent controls two creatures.",
            "This land enters tapped unless you control X other lands.",
            "This land enters tapped unless you control two or more artifacts.",
            "This land enters tapped unless an opponent controls a planeswalker.",
            "This land enters tapped unless you control two planeswalkers.",
            "This land enters tapped unless an opponent controls an Equipment.",
            "This land enters tapped unless you control a creature equipped with a permanent.",
            "Another Observatory enters tapped unless you control a planeswalker.",
            "This land enters tapped unless the chosen player has 13 or less life.",
        )
        for index, text in enumerate(unsupported, start=1):
            with self.subTest(text=text):
                record = _record(text, suffix=100 + index)
                self.assertIsNone(
                    static_entry_state_handler(
                        text,
                        source_name=record.name,
                    )
                )
                program = self.compile(record, trust_level="provisional")
                self.assertTrue(program.residuals)
                self.assertFalse(program.abilities)

        valid = static_entry_state_handler(
            "This land enters tapped unless you control two or fewer other lands.",
            source_name="Fixed Entry Condition",
        )[1]
        handler = FixedEntryConditionReplacementHandler()
        handler.validate(valid)
        malformed = (
            {**valid, "unknown": True},
            {**valid, "schema_version": True},
            {**valid, "event": "continuous"},
            {**valid, "subject": {"types_all": ["creature"]}},
            {
                **valid,
                "condition": {**valid["condition"], "metric": "unknown"},
            },
        )
        for value in malformed:
            with self.subTest(value=value):
                with self.assertRaises(SemanticNodeError):
                    handler.validate(value)

    def test_fixed_entry_condition_compiler_mutant_is_killed(self):
        record = _record(
            "This land enters tapped unless you control two or more other lands."
        )

        def assert_exact() -> None:
            program = self.compile(record, trust_level="provisional")
            self.assertEqual((), program.residuals)
            self.assertTrue(
                any(
                    descriptor["handler_id"]
                    == FIXED_ENTRY_CONDITION_HANDLER_ID
                    for ability in program.abilities
                    for descriptor in ability.handlers
                )
            )

        assert_exact()
        with patch(
            "quorune.compiler.entry_state_templates._fixed_entry_condition",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_exact()

    def test_rivendell_is_a_positive_cross_owner_integration(self):
        program = self.compile(
            _record(
                "Rivendell enters tapped unless you control a legendary creature.\n"
                "{T}: Add {U}.\n"
                "{1}{U}, {T}: Scry 2. Activate only if you control a "
                "legendary creature.",
                name="Rivendell",
                suffix=200,
            )
        )

        self.assertEqual((), program.residuals)
        dependencies = {
            dependency
            for ability in program.abilities
            for dependency in ability.capability_dependencies
        }
        self.assertIn(
            "zone.entry.tapped_state.fixed_condition",
            dependencies,
        )
        self.assertIn(ACTIVATION_PUBLIC_QUERY_CAPABILITY, dependencies)
        self.assertTrue(program.trust_closure["strict_capability_ready"])

    def test_residual_entry_condition_siblings_remain_fail_closed(self):
        variants = (
            (
                "Additional Cost Boundary",
                "This land enters tapped unless you control a legendary creature.\n"
                "{T}: Add {R}.\n"
                "{3}{R}, {T}, Exile three cards from your graveyard, Discard two cards: Create "
                "two Treasure tokens.",
                "Discard two cards",
            ),
            (
                "Minas Tirith",
                "Minas Tirith enters tapped unless you control a legendary creature.\n"
                "{T}: Add {W}.\n"
                "{1}{W}, {T}: Draw a card. Activate only if you attacked with "
                "two or more creatures this turn.",
                "Activate only if you attacked with two or more creatures",
            ),
            (
                "Fire Nation Palace",
                "This land enters tapped unless you control a basic land.\n"
                "{T}: Add {R}.\n"
                "{1}{R}, {T}: Target creature you control gains firebending 4 "
                "until end of turn. (Whenever it attacks, add {R}{R}{R}{R}. "
                "This mana lasts until end of combat.)",
                "Target creature you control",
            ),
        )
        for index, (name, text, residual_fragment) in enumerate(
            variants,
            start=1,
        ):
            with self.subTest(name=name):
                promoted = {
                    "Minas Tirith": ("activation.condition.fixed_public_state",
                                     "Draw cards equal to the number of Soldiers that attacked this turn"),
                    "Fire Nation Palace": ("trigger.keyword.firebending.fixed", "firebending X"),
                }
                if name in promoted:
                    capability, unsupported_fragment = promoted[name]
                    original = self.compile(_record(text, name=name, suffix=210 + index))
                    self.assertEqual((), original.residuals)
                    self.assertTrue(original.trust_closure["strict_capability_ready"])
                    dependencies = {cap for ability in original.abilities for cap in ability.capability_dependencies}
                    self.assertTrue({capability, "zone.entry.tapped_state.fixed_condition"} <= dependencies)
                    if name == "Minas Tirith":
                        text = text.replace("Draw a card", unsupported_fragment)
                    else:
                        text = text.replace("firebending 4 until end of turn.",
                                            "firebending X until end of turn, where X is the number of artifacts you control.")
                        text = text.replace("add {R}{R}{R}{R}", "add X {R}")
                    residual_fragment = unsupported_fragment
                program = self.compile(
                    _record(text, name=name, suffix=200 + index),
                    trust_level="provisional",
                )
                self.assertEqual("unresolved", program.trust_closure["trust_basis"])
                self.assertTrue(
                    all(
                        all(
                            effect.get("op") != "draw"
                            for effect in ability.effects
                        )
                        for ability in program.abilities
                    )
                )
                self.assertTrue(
                    any(
                        residual_fragment in str(residual.get("text") or "")
                        for residual in program.residuals
                    )
                )
                self.assertTrue(
                    any(
                        descriptor.get("handler_id")
                        == FIXED_ENTRY_CONDITION_HANDLER_ID
                        for ability in program.abilities
                        for descriptor in ability.handlers
                    )
                )


def _entry_actions(session):
    return session.packet("pilot:A", full=True)["decision"]["legal_actions"]


def _deny_unchanged(test, session, seat, **command):
    before = authoritative_state_hash(session.state)
    scenario.rejected_action(test, session.act, f"pilot:{seat}", command)
    test.assertEqual(before, authoritative_state_hash(session.state))


def _play_registered_land(test, session, land, colors, *, tapped, trigger=False):
    from quorune.engine import TURN_STEPS

    engine = session.engine
    programs = engine.semantics.programs_for_oracle(land.oracle_id)
    expected = [("static:front:n2", "zone.change")]
    expected.extend((f"static:front:intrinsic-mana-{t}", "intrinsic_ability") for t in colors)
    if trigger:
        expected.append(("trigger:front:n3", "permanent.enter.self"))
    test.assertCountEqual(expected, [(p.ability_id, p.event) for p in programs])
    for program in programs:
        test.assertTrue(engine.semantic_program_is_current_trusted(program), program.key)
    start_precombat_main(engine)
    session.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
    session.state.players["A"].land_plays_remaining = 1
    grant_priority_and_reset_checkpoint(session, checkpoint_fn=checkpoint_envelope)
    play, = (a for a in _entry_actions(session) if a["id"] == f"play-land:{land.ref}")
    scenario.accepted_action(test, session.act, "pilot:A", {"action_id": play["id"]})
    current = session.state.cards[land.object_id]
    test.assertEqual(("battlefield", "A", tapped), (current.zone, current.controller, current.tapped))
    types, subtypes, supertypes = engine._effective_type_parts(current)
    test.assertEqual({"land"}, set(types))
    test.assertEqual(set(colors), set(subtypes))
    test.assertNotIn("basic", supertypes)


def _activate_intrinsic(test, session, land, colors, subtype):
    def offers():
        return [a for a in _entry_actions(session) if a.get("source") == land.ref]

    test.assertFalse(session.state.stack)
    test.assertEqual("priority", session.state.pending_decision.kind)
    if session.state.cards[land.object_id].tapped:
        test.assertFalse(offers())
        _deny_unchanged(test, session, "A", action_id=f"activate:{land.ref}:intrinsic_{subtype}")
        turn = session.state.turn_sequence
        advance_journey_until(
            test, session, lambda game: game.state.turn_sequence > turn
            and game.state.active_player == "A" and game.state.phase == "precombat_main",
            decision_principal="pilot:A", max_steps=256,
        )
    test.assertFalse(session.state.cards[land.object_id].tapped)
    test.assertFalse(session.state.stack)
    actions = offers()
    test.assertCountEqual([f"intrinsic_{t}" for t in colors], [a["ability"] for a in actions])
    for action in actions:
        test.assertEqual("activate", action["action"])
        test.assertTrue(action["mana_ability"])
    chosen, = (a for a in actions if a["ability"] == f"intrinsic_{subtype}")
    test.assertIsNone(session.packet("pilot:B", full=True)["decision"])
    _deny_unchanged(test, session, "B", action_id=chosen["id"])
    test.assertFalse(any(session.state.players["A"].mana_pool.values()))
    scenario.accepted_action(test, session.act, "pilot:A", {"action_id": chosen["id"]})
    test.assertTrue(session.state.cards[land.object_id].tapped)
    test.assertFalse(session.state.stack)
    pool = session.state.players["A"].mana_pool
    test.assertEqual({colors[subtype]: 1}, {k: v for k, v in pool.items() if v})
    # The tap cost closes every activation. The unspent mana is reversible.
    remaining = offers()
    test.assertFalse(any(a["action"] == "activate" for a in remaining))
    test.assertEqual(
        [(f"undo-mana:{land.ref}", "undo_mana", "undo_mana", land.ref)],
        [(a["id"], a["action"], a["kind"], a["source"]) for a in remaining],
    )
    for action in actions:
        _deny_unchanged(test, session, "A", action_id=action["id"])


class FixedEntryConditionRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=getattr(self, "prepared_rules", None),
        )
        engine = keep_all_and_clear_pending(session, keep_all_fn=keep_all)
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    def add_land(self, engine, name: str, ref: str, *, seat: str = "A"):
        record = self.db.lookup(name)
        for program in generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
        ):
            if any(
                descriptor.get("handler_id")
                == FIXED_ENTRY_CONDITION_HANDLER_ID
                for descriptor in program.handlers
            ):
                engine.semantics.put(program)
        card = CardInstance(
            object_id=f"fixed-entry:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="hand",
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=[seat],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["hand"].append(card.object_id)
        return card

    @staticmethod
    def add_basic_lands(engine, seat: str, count: int):
        candidates = [
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.printed_name in {"Plains", "Island", "Swamp", "Mountain", "Forest"}
            and card.zone not in {"battlefield", "command", "outside"}
        ]
        if len(candidates) < count:
            raise AssertionError("The focused deck lacks enough basic lands")
        for card in candidates[:count]:
            engine.move_card(
                card.object_id,
                "battlefield",
                controller=seat,
                log=False,
            )
            card.tapped = False
        return tuple(candidates[:count])

    @staticmethod
    def enter(engine, card):
        engine.move_card(
            card.object_id,
            "battlefield",
            controller=card.owner,
            log=False,
        )
        return card.tapped

    def test_fixed_condition_handler_uses_closed_metric_and_polarity(self):
        handler = FixedEntryConditionReplacementHandler()
        text = "This land enters tapped unless you control two or fewer other lands."
        descriptor = static_entry_state_handler(
            text,
            source_name="Fixed Entry Condition",
        )[1]
        subject = SimpleNamespace(
            destination="battlefield",
            destination_controller="A",
            object_types=("land",),
            object_ref="L1",
            entry_condition_metrics=FrozenMap(
                {metric.value: 0 for metric in FixedEntryMetric}
            ),
        )
        self.assertIsNone(
            handler.subject_replacement_effect(
                descriptor,
                subject=subject,
                component_id="test",
            )
        )
        metrics = dict(subject.entry_condition_metrics)
        metrics[FixedEntryMetric.CONTROLLER_LANDS.value] = 3
        effect = handler.subject_replacement_effect(
            descriptor,
            subject=SimpleNamespace(
                **{**vars(subject), "entry_condition_metrics": FrozenMap(metrics)}
            ),
            component_id="test",
        )
        self.assertIsNotNone(effect)
        with self.assertRaises(FixedEntryConditionError):
            FixedEntryCondition(
                FixedEntryMetric.CONTROLLER_LANDS,
                None,
                None,
                False,
            )

    def test_land_count_and_basic_count_conditions_use_preentry_snapshot(self):
        fast = self.session(6141201)
        self.add_basic_lands(fast.engine, "A", 2)
        self.assertFalse(
            self.enter(
                fast.engine,
                self.add_land(fast.engine, "Blackcleave Cliffs", "fast-two"),
            )
        )
        slow = self.session(6141202)
        self.add_basic_lands(slow.engine, "A", 3)
        self.assertTrue(
            self.enter(
                slow.engine,
                self.add_land(slow.engine, "Blackcleave Cliffs", "fast-three"),
            )
        )
        vista = self.session(6141203)
        self.add_basic_lands(vista.engine, "A", 2)
        self.assertFalse(
            self.enter(
                vista.engine,
                self.add_land(vista.engine, "Canopy Vista", "two-basics"),
            )
        )

    def _add_registered_land_card(self, game, name, ref, *, seat="A", zone="battlefield"):
        from capability_registry_support import add_fixture_card

        card = add_fixture_card(
            self.db, game, self.capabilities, self.db.lookup(name, fuzzy=False),
            seat=seat, zone=zone, ref=ref, card_cls=CardInstance,
            register_programs=register_current_fixture_programs,
        )
        if zone in {"hand", "library"}:
            card.known_to = [seat] if zone == "hand" else []
            card.revealed_to = []
        return card

    def test_typed_duals_count_only_preexisting_basic_lands_and_activate_intrinsic_mana(self):
        self.db = self.enterContext(CardDatabase(DB_PATH))
        self.prepared_rules = {}
        add = self._add_registered_land_card
        cases = (
            ("Vernal Fen", "40544d12-0391-4a61-af95-9b8ec01ed8fc", {"swamp": "B", "forest": "G"}),
            ("Smoldering Marsh", "390f1b56-264e-4336-83be-dc1fe79bfdcf", {"swamp": "B", "mountain": "R"}),
            ("Prairie Stream", "5330e24a-8568-446e-840a-594cd08bd1bc", {"plains": "W", "island": "U"}),
            ("Sunken Hollow", "cd2c90ac-2b04-461c-92f3-939871b6b6a3", {"island": "U", "swamp": "B"}),
            ("Radiant Summit", "5dd0cc44-4647-4857-ad3b-22494099d08a", {"mountain": "R", "plains": "W"}),
            ("Scorched Geyser", "f808b510-907a-4c3c-aea1-efb825c8e13e", {"island": "U", "mountain": "R"}),
            ("Eclipsed Steppe", "6216635f-8e6e-40a3-9659-ef6352ab92ce", {"plains": "W", "swamp": "B"}),
            ("Sodden Verdure", "0070db93-142b-4d04-afd3-836792dc134b", {"forest": "G", "island": "U"}),
            ("Canopy Vista", "dcb7e046-f01b-497c-88e5-57794eb30ce5", {"forest": "G", "plains": "W"}),
            ("Cinder Glade", "dfac0258-e148-4d7d-8ded-fc2466d9caa6", {"mountain": "R", "forest": "G"}),
        )

        exercised = set()
        boundaries = set()
        for index, (name, oid, colors) in enumerate(cases):
            for count in (0, 1, 2, 3):
                with self.subTest(card=name, basics=count):
                    game = self.session(305620 + index * 3 + count)
                    source = add(game, name, "conditional-dual", zone="hand")
                    self.assertEqual(oid, source.oracle_id)
                    for i in range(count):
                        add(game, "Forest", f"owned-basic-{i}")
                    if count < 2:
                        # Basic land types do not confer the Basic supertype.
                        add(game, "Contaminated Aquifer", "other-dual-a")
                        add(game, "Idyllic Beachfront", "other-dual-b")
                        add(game, "Forest", "foreign-basic-a", seat="B")
                        add(game, "Island", "foreign-basic-b", seat="B")
                    if count == 3:
                        add(game, "Root Maze", "external-tap", seat="B")
                    _play_registered_land(self, game, source, colors, tapped=count != 2)
                    if count in (1, 3):
                        self.assertFalse([a for a in _entry_actions(game) if a.get("source") == source.ref])
                    else:
                        subtype = tuple(colors)[int(count == 2)]
                        _activate_intrinsic(self, game, source, colors, subtype)
                        exercised.add((source.oracle_id, colors[subtype]))
                    assert_fixture_replays(self, game, self.db, "basic-count-land")
                    boundaries.add((source.oracle_id, count))

        self.assertEqual(40, len(boundaries))
        self.assertEqual({(oid, n) for _, oid, _ in cases for n in (0, 1, 2, 3)}, boundaries)
        self.assertEqual(20, len(exercised))
        self.assertEqual({(oid, color) for _, oid, colors in cases for color in colors.values()}, exercised)

        # B owns the duals and has two basics. Their prospective controller
        # A has one. The second basic arriving in this batch cannot help.
        batch = self.session(305640)
        add(batch, "Swamp", "first-basic")
        add(batch, "Forest", "owner-basic-a", seat="B")
        add(batch, "Island", "owner-basic-b", seat="B")
        incoming = [add(batch, name, f"batch-dual-{i}", seat="B", zone="hand")
                    for i, (name, _, _) in enumerate(cases)]
        second = add(batch, "Forest", "second-basic", zone="hand")
        batch.engine._move_cards_simultaneously(
            tuple((card.object_id, "battlefield") for card in (second, *incoming)),
            destination_controllers={card.object_id: "A" for card in incoming},
            reason="simultaneous basic and conditional lands", log=False,
        )
        self.assertEqual(("battlefield", "A", False), (second.zone, second.controller, second.tapped))
        self.assertEqual({oid for _, oid, _ in cases},
                         {card.oracle_id for card in incoming
                          if (card.zone, card.owner, card.controller, card.tapped) == ("battlefield", "B", "A", True)})

        self._check_dual_searches(
            cases, {"Vernal Fen", "Smoldering Marsh", "Sunken Hollow", "Eclipsed Steppe",
                    "Sodden Verdure", "Canopy Vista", "Cinder Glade"},
            {"Prairie Stream", "Sunken Hollow", "Radiant Summit", "Scorched Geyser",
             "Eclipsed Steppe", "Sodden Verdure", "Canopy Vista"},
        )

    def _check_dual_searches(self, cases, verdant, flooded):
        add = self._add_registered_land_card
        # Search the same set by supertype and by subtype via paid fetch
        # abilities. The other pilots never receive the library choice.
        for fetch, eligible in (
            ("Prismatic Vista", set()),
            ("Verdant Catacombs", verdant),
            ("Flooded Strand", flooded),
        ):
            with self.subTest(search=fetch):
                game = self.session(305641)
                source = add(game, fetch, "conditional-fetch")
                forest = add(game, "Forest", "private-basic", zone="library")
                lands = {name: add(game, name, f"private-search-{i}", zone="library")
                         for i, (name, _, _) in enumerate(cases)}
                start_precombat_main(game.engine)
                grant_priority_and_reset_checkpoint(game, checkpoint_fn=checkpoint_envelope)
                ability, = (a for a in _entry_actions(game) if a.get("source") == source.ref)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": ability["id"], "pay": "auto"})
                advance_journey_until(self, game, lambda s: s.state.pending_decision.kind == "search.fetch")
                prompt = game.packet("pilot:A", full=True)["decision"]
                offered = {row["id"] for row in prompt["ctx"]["search_cards"]}
                self.assertEqual(eligible, {name for name, card in lands.items() if card.ref in offered})
                self.assertEqual(fetch != "Flooded Strand", forest.ref in offered)
                for seat in "BCD":
                    packet = game.packet(f"pilot:{seat}", full=True)
                    self.assertIsNone(packet["decision"])
                    self.assertNotIn("private-search-", str(packet))
                if not eligible:
                    for card in lands.values():
                        _deny_unchanged(self, game, "A", action_id="choose", search_card=card.ref)
                chosen = lands[sorted(eligible)[0]] if eligible else forest
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "search_card": chosen.ref})
                moved = game.state.cards[chosen.object_id]
                self.assertEqual(("battlefield", bool(eligible)), (moved.zone, moved.tapped))
                assert_fixture_replays(self, game, self.db, "conditional-land-search")

    def test_turbulent_duals_count_only_preexisting_opponents_lands_and_activate_each_color(self):
        from quorune.continuous_effect_state import ContinuousObjectIdentity
        from quorune.phasing import phase_out_permanent
        from quorune.rules.variant_spec import Variant, VariantSpec

        self.db = self.enterContext(CardDatabase(DB_PATH))
        self.prepared_rules = {}
        add = self._add_registered_land_card
        cases = (
            ("Turbulent Wetlands", "b51c8659-ec4f-4213-beb1-49a7acd7366c", {"island": "U", "swamp": "B"}),
            ("Turbulent Shore", "c13c5f07-dac5-47d0-a088-e24b9fbec3c5", {"plains": "W", "island": "U"}),
            ("Turbulent Crater", "e86a0b64-fe4a-4ea8-99e8-35860dbac765", {"swamp": "B", "mountain": "R"}),
            ("Turbulent Steppe", "db444f9d-4dde-4308-b0f2-7acfe6de871a", {"mountain": "R", "plains": "W"}),
            ("Turbulent Springs", "9aef7510-9f06-4939-8cae-f71330d1105e", {"island": "U", "mountain": "R"}),
            ("Turbulent Wilderness", "bd8adca6-4f16-45f8-994a-fe55bd573bd0", {"forest": "G", "island": "U"}),
            ("Turbulent Moor", "2eb4da30-2600-4a7f-8e6c-6a090faa9a8d", {"plains": "W", "swamp": "B"}),
            ("Turbulent Fen", "114dd40d-5ad8-4913-a08f-572b9521eb5b", {"swamp": "B", "forest": "G"}),
        )
        # B is the sole opponent in the team cases. C is a teammate even
        # though its permanents are controlled by another active player.
        positions = (
            ("zero", (0, 0, 0, 0), True),
            ("own-eighth", (1, 3, 3, 1), True),
            ("team-seven", (0, 7, 1, 0), True),
            ("team-eight", (0, 8, 1, 0), False),
            ("phased", (0, 3, 3, 2), True),
            ("split", (0, 3, 3, 2), False),
            ("single", (0, 8, 0, 0), False),
            ("forced", (0, 3, 3, 2), True),
        )
        exercised, produced = set(), set()
        for name, oid, colors in cases:
            for index, (branch, counts, tapped) in enumerate(positions):
                with self.subTest(card=name, branch=branch):
                    game = self.session(305680 + index)
                    if branch.startswith("team-"):
                        order = tuple(game.state.turn_order)
                        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                                   teams=tuple("blue" if s == "B" else "red" for s in order))
                        game.state.config.multiplayer = spec
                        game.state.influence_snapshot = spec.turn_start(order).influence
                    source = add(game, name, "opponent-count-dual", zone="hand")
                    self.assertEqual(oid, source.oracle_id)
                    for seat, quantity in zip("ABCD", counts, strict=True):
                        for number in range(quantity):
                            # One dual is one land regardless of its two types.
                            add(game, "Forest" if number else "Contaminated Aquifer",
                                f"land-{seat}-{number}", seat=seat)
                    if branch == "phased":
                        card = next(c for c in game.state.cards.values() if c.ref == "land-D-1")
                        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
                        self.assertEqual(card.ref, phase_out_permanent(game.engine, identity, actor="D", reason="prior"))
                    if branch == "forced":
                        add(game, "Root Maze", "external-tap", seat="D")
                    _play_registered_land(self, game, source, colors, tapped=tapped)
                    if branch in {"split", "single"}:
                        subtype = tuple(colors)[int(branch == "single")]
                        _activate_intrinsic(self, game, source, colors, subtype)
                        produced.add((oid, colors[subtype]))
                    elif tapped:
                        self.assertFalse([a for a in _entry_actions(game) if a.get("source") == source.ref])
                        _deny_unchanged(self, game, "A", action_id=f"activate:{source.ref}:intrinsic_{next(iter(colors))}")
                    assert_fixture_replays(self, game, self.db, "opponent-land-count")
                    exercised.add((oid, branch))
        self.assertEqual(64, len(exercised))
        self.assertEqual({(oid, branch) for _, oid, _ in cases for branch, _, _ in positions}, exercised)
        self.assertEqual(16, len(produced))
        self.assertEqual({(oid, color) for _, oid, colors in cases for color in colors.values()}, produced)

        # B owns the entrants. B would count A's eight lands, but A is the
        # prospective controller and sees only seven opposing lands.
        game = self.session(305690)
        for seat, total in (("A", 8), ("B", 7)):
            for i in range(total):
                add(game, "Island", f"present-{seat}-{i}", seat=seat)
        eighth = add(game, "Forest", "eighth", seat="B", zone="hand")
        incoming = [add(game, name, f"enter-{i}", seat="B", zone="hand")
                    for i, (name, _, _) in enumerate(cases)]
        game.engine._move_cards_simultaneously(
            tuple((c.object_id, "battlefield") for c in (eighth, *incoming)),
            destination_controllers={c.object_id: "A" for c in incoming}, log=False,
            reason="simultaneous opposing land",
        )
        self.assertEqual(("battlefield", "B"), (eighth.zone, eighth.controller))
        self.assertEqual({oid for _, oid, _ in cases},
                         {c.oracle_id for c in incoming if (c.controller, c.zone, c.tapped) == ("A", "battlefield", True)})
        self._check_dual_searches(
            cases, {"Turbulent Wetlands", "Turbulent Crater", "Turbulent Wilderness", "Turbulent Moor", "Turbulent Fen"},
            {"Turbulent Wetlands", "Turbulent Shore", "Turbulent Steppe", "Turbulent Springs",
             "Turbulent Wilderness", "Turbulent Moor"},
        )

    def test_player_life_opponent_land_and_permanent_queries_compose(self):
        life = self.session(6141204)
        life.engine.state.players["C"].life = -1
        self.assertFalse(
            self.enter(
                life.engine,
                self.add_land(life.engine, "Bleeding Woods", "life-thirteen"),
            )
        )
        opponents = self.session(6141205)
        self.add_basic_lands(opponents.engine, "B", 3)
        self.add_basic_lands(opponents.engine, "C", 3)
        self.add_basic_lands(opponents.engine, "D", 2)
        self.assertFalse(
            self.enter(
                opponents.engine,
                self.add_land(opponents.engine, "Turbulent Fen", "eight-lands"),
            )
        )
        legendary = self.session(6141206)
        legendary.engine.create_token(
            "A",
            name="Entry Condition Legend",
            characteristics={
                "type_line": "Legendary Token Creature — Test",
                "power": "2",
                "toughness": "2",
                "colors": ["G"],
            },
        )
        self.assertFalse(
            self.enter(
                legendary.engine,
                self.add_land(legendary.engine, "Chocobo Camp", "legendary"),
            )
        )

    def test_simultaneous_entries_exclude_each_other(self):
        session = self.session(6141207)
        engine = session.engine
        self.add_basic_lands(engine, "A", 2)
        fast = self.add_land(engine, "Blackcleave Cliffs", "simultaneous-fast")
        cave = self.add_land(engine, "Cave of the Frost Dragon", "simultaneous-cave")
        engine._move_cards_simultaneously(
            (
                (fast.object_id, "battlefield"),
                (cave.object_id, "battlefield"),
            ),
            reason="fixed entry simultaneous snapshot",
            log=False,
        )
        self.assertFalse(fast.tapped)
        self.assertTrue(cave.tapped)

    def test_effective_basic_subtypes_feed_entry_condition_without_cycle(self):
        session = self.session(6141208)
        engine = session.engine
        lands = self.add_basic_lands(engine, "A", 3)
        for land in lands:
            land.annotations["continuous_add_subtypes"] = ["Mountain"]
        mine = self.add_land(engine, "Dwarven Mine", "effective-mountains")
        self.assertFalse(self.enter(engine, mine))

    def test_fixed_condition_land_play_replays_exactly(self):
        session = self.session(6141209)
        engine = session.engine
        self.add_basic_lands(engine, "A", 2)
        land = self.add_land(engine, "Blackcleave Cliffs", "replay-fast-land")
        start_precombat_main(engine)
        engine.state.players["A"].land_plays_remaining = 1
        engine._grant_priority("A")
        engine._issue_priority("A")
        action = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("action") == "play_land"
            and action.get("card") == land.ref
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"]})
        self.assertFalse(land.tapped)
        expected = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "fixed-entry-condition")
        self.assertEqual(expected, replay["final_state_hash"])

    def test_planeswalker_entry_uses_prospective_controller_and_replays(self):
        from quorune.entry_state_metrics import entry_condition_metrics

        land_record = _record(
            "This land enters tapped unless you control a planeswalker.\n{T}: Add {C}.",
            name="Synthetic Ridge Observatory",
            suffix=355400081,
        )
        lookup = self.db.lookup
        by_id = self.db.by_oracle_id
        require_id = self.db.require_oracle_id

        def with_synthetic_lookup(query, *args, **kwargs):
            return land_record if query == land_record.name else lookup(query, *args, **kwargs)

        def with_synthetic_id(oracle_id):
            return land_record if oracle_id == land_record.oracle_id else by_id(oracle_id)

        def require_synthetic_id(oracle_id):
            if oracle_id != land_record.oracle_id:
                require_id(oracle_id)

        def add_planeswalker(engine, controller):
            ref, = engine.create_token(
                controller,
                name="Synthetic Ridge Observer",
                characteristics={"type_line": "Legendary Token Planeswalker — Observer", "loyalty": "3"},
            )
            return next(card for card in engine.state.cards.values() if card.ref == ref)

        def play_native(session, land):
            engine = session.engine
            start_precombat_main(engine)
            engine.state.players["A"].land_plays_remaining = 1
            engine._grant_priority("A")
            engine._issue_priority("A")
            action = next(
                item for item in engine._priority_action_hints("A")["actions"]
                if item.get("action") == "play_land" and item.get("card") == land.ref
            )
            session.initial_checkpoint = checkpoint_envelope(engine.state)
            session.commands.clear()
            session.decisions.clear()
            accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"]})

        metric = FixedEntryMetric.CONTROLLER_PLANESWALKERS.value
        with (
            patch.object(self.db, "lookup", side_effect=with_synthetic_lookup),
            patch.object(self.db, "by_oracle_id", side_effect=with_synthetic_id),
            patch.object(self.db, "require_oracle_id", side_effect=require_synthetic_id),
        ):
            for index, (controller, phased, expected_tapped) in enumerate(
                ((None, False, True), ("B", False, True), ("A", True, True), ("A", False, False))
            ):
                with self.subTest(controller=controller, phased=phased):
                    session = self.session(6141260 + index)
                    engine = session.engine
                    if controller is not None:
                        add_planeswalker(engine, controller).phased_out = phased
                    self.assertNotIn(metric, entry_condition_metrics(engine, "A"))
                    land = self.add_land(engine, land_record.name, "borrowed-observatory", seat="B")
                    engine.move_card(land.object_id, "battlefield", controller="A", log=False)
                    subject = engine.state.cards[land.object_id]
                    self.assertEqual(("B", "A", expected_tapped), (subject.owner, subject.controller, subject.tapped))

            replay_session = self.session(6141264)
            replay_engine = replay_session.engine
            add_planeswalker(replay_engine, "A")
            replay_land = self.add_land(replay_engine, land_record.name, "replay-observatory")
            play_native(replay_session, replay_land)
            self.assertFalse(replay_engine.state.cards[replay_land.object_id].tapped)
            expected = authoritative_state_hash(replay_engine.state)
            replay = assert_saved_fixture_replay(self, replay_session, "planeswalker-entry")
            self.assertEqual(expected, replay["final_state_hash"])

    def test_equipment_entry_reads_effective_subtype_and_controller(self):
        land_record = _record(
            "This land enters tapped unless you control an Equipment.",
            name="Synthetic Tool Outpost",
            suffix=355400082,
        )
        lookup = self.db.lookup
        by_id = self.db.by_oracle_id

        def with_synthetic_lookup(name, *args, **kwargs):
            return land_record if name == land_record.name else lookup(name, *args, **kwargs)

        def with_synthetic_id(oracle_id):
            return land_record if oracle_id == land_record.oracle_id else by_id(oracle_id)

        cases = (
            ("A", "Token Artifact", False, True),
            ("B", "Token Artifact — Equipment", False, True),
            ("A", "Token Artifact — Equipment", True, True),
            ("A", "Token Artifact — Equipment", False, False),
        )
        with (
            patch.object(self.db, "lookup", side_effect=with_synthetic_lookup),
            patch.object(self.db, "by_oracle_id", side_effect=with_synthetic_id),
        ):
            for index, (controller, type_line, phased, expected_tapped) in enumerate(cases):
                with self.subTest(controller=controller, type_line=type_line, phased=phased):
                    engine = self.session(6141270 + index).engine
                    ref, = engine.create_token(
                        controller, name="Synthetic Ridge Tool", characteristics={"type_line": type_line},
                    )
                    tool = next(card for card in engine.state.cards.values() if card.ref == ref)
                    self.assertIsNone(tool.attached_to)
                    tool.phased_out = phased
                    land = self.add_land(engine, land_record.name, "borrowed-outpost", seat="B")
                    engine.move_card(land.object_id, "battlefield", controller="A", log=False)
                    subject = engine.state.cards[land.object_id]
                    self.assertEqual(("B", "A", expected_tapped), (subject.owner, subject.controller, subject.tapped))

    def test_starting_town_uses_controller_turn_number_and_replays(self):
        from quorune.session import CommanderSession

        for turns_begun in (1, 3, 4):
            with self.subTest(turns_begun=turns_begun):
                session = self.session(6141230 + turns_begun)
                engine = session.engine
                land = self.add_land(engine, "Starting Town", "starting-town")
                start_precombat_main(engine)
                engine.state.players["A"].turns_begun = turns_begun
                engine.state.players["A"].land_plays_remaining = 1
                engine.state.players["B"].turns_begun = 6
                engine._grant_priority("A")
                engine._issue_priority("A")
                action = next(
                    item for item in engine._priority_action_hints("A")["actions"]
                    if item.get("action") == "play_land" and item.get("card") == land.ref
                )
                session.initial_checkpoint = checkpoint_envelope(engine.state)
                accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"]})
                self.assertEqual(turns_begun > 3, engine.state.cards[land.object_id].tapped)
                expected = authoritative_state_hash(engine.state)
                with tempfile.TemporaryDirectory() as temporary:
                    record = Path(temporary) / "starting-town"
                    session.save(record)
                    replay = replay_record(record, self.db, verify=True)
                    resumed = CommanderSession.load(self.db, record)
                self.assertTrue(replay["ok"], replay)
                self.assertEqual(expected, replay["final_state_hash"])
                self.assertEqual(expected, authoritative_state_hash(resumed.state))

    def test_starting_town_checks_the_active_turn_and_prospective_controller(self):
        for active, tapped in (("A", False), ("B", True)):
            with self.subTest(active=active):
                session = self.session(6141240 + int(active == "B"))
                engine = session.engine
                engine.state.active_player = active
                engine.state.players["A"].turns_begun = 2
                engine.state.players["B"].turns_begun = 7
                land = self.add_land(engine, "Starting Town", "borrowed-town", seat="B")
                engine.move_card(land.object_id, "battlefield", controller="A", log=False)
                subject = engine.state.cards[land.object_id]
                self.assertEqual(("B", "A", tapped), (subject.owner, subject.controller, subject.tapped))

    def test_unrelated_zone_changes_do_not_collect_entry_metrics(self):
        session = self.session(6141210)
        engine = session.engine
        ordinary = next(
            card
            for card in engine.state.cards.values()
            if card.printed_name == "Island"
            and card.zone not in {"battlefield", "command", "outside"}
        )
        with patch(
            "quorune.semantic_runtime.zone_replacement_inputs.entry_condition_metrics",
            side_effect=AssertionError("unrelated metric collection"),
        ):
            engine.move_card(
                ordinary.object_id,
                "battlefield",
                controller=ordinary.owner,
                log=False,
            )
        self.assertEqual("battlefield", ordinary.zone)

    def test_fixed_condition_competes_with_ambient_entry_replacement(self):
        session = self.session(6141211)
        engine = session.engine
        self.add_basic_lands(engine, "A", 3)
        record = self.db.lookup("Spelunking")
        for program in generated_programs(
            self.db,
            record,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
        ):
            if program.event == "zone.change":
                engine.semantics.put(program)
        ambient = CardInstance(
            object_id="fixed-entry:ambient-spelunking",
            ref="ambient-spelunking",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            zone_timestamp=engine.state.timestamp_sequence + 1,
            known_to=list(engine.seats),
        )
        engine.state.cards[ambient.object_id] = ambient
        engine.state.players["A"].zones["battlefield"].append(
            ambient.object_id
        )
        land = self.add_land(
            engine,
            "Blackcleave Cliffs",
            "competing-entry-replacements",
        )
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(ReplacementChoiceRequired) as caught:
            self.enter(engine, land)
        self.assertEqual("hand", land.zone)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        fixed_first = next(
            selection
            for selection in caught.exception.pending.choice.legal_selections
            if land.ref in selection
        )
        engine.move_card(
            land.object_id,
            "battlefield",
            controller="A",
            replacement_selections=(fixed_first,),
            log=False,
        )
        self.assertFalse(land.tapped)


class ConditionalEntryLibraryTargetRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):

        cls.temporary=tempfile.TemporaryDirectory()
        path=Path(cls.temporary.name)/'entry-library-targets.sqlite3'
        fixtures = ROOT / "tests/fixtures"
        island = write_fixture_card_subset(
            fixtures, path.parent, "typed-land-entry-cards.json", {"Contaminated Aquifer"},
        )
        tapped = write_fixture_card_subset(
            fixtures, path.parent, "external-entry-tapped-cards.json", {"Root Maze"},
        )
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',
                              ROOT/'tests/fixtures/conditional-entry-library-targets.json', island, tapped],path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Entry library targets', land_count=12, db=cls.db)

    tearDownClass = native_database_teardown()

    import test_bound_effect_programs as _bound
    session=_bound.BoundEffectProgramRuntimeTests.session
    add=_bound.BoundEffectProgramRuntimeTests.add
    ready=_bound.BoundEffectProgramRuntimeTests.ready
    checkpoint=_bound.BoundEffectProgramRuntimeTests.checkpoint
    replay=_bound.BoundEffectProgramRuntimeTests.replay
    resolve_until_choice = _bound.BoundEffectProgramRuntimeTests.resolve
    import test_counter_placement_events as _counter
    resolve=_counter.CounterPlacementEventRuntimeTests.resolve

    def test_mystic_sanctuary_other_islands_optional_trigger_and_intrinsic_mana(self):
        oid = "17b60106-a4c7-410a-8ac3-ec8e74e29a7c"
        colors = {"island": "U"}
        cases = (
            ("below", 2, True),
            ("forced", 3, True),
            ("no-target", 3, False),
            ("instant", 3, False),
            ("sorcery", 3, False),
            ("decline", 3, False),
            ("stale", 3, False),
        )
        observed = set()
        for index, (case, count, tapped) in enumerate(cases):
            with self.subTest(case=case):
                game = self.session(305650 + index)
                engine = game.engine
                source = self.add(engine, "Mystic Sanctuary", zone="hand")
                self.assertEqual(oid, source.oracle_id)
                for i in range(count - 1):
                    self.add(engine, "Island", ref=f"basic-island-{i}")
                self.add(engine, "Contaminated Aquifer", ref="nonbasic-island")
                self.add(engine, "Island", seat="B", ref="opponent-island")
                if case == "forced":
                    self.add(engine, "Root Maze")
                creature = self.add(engine, "Grizzly Bears", zone="graveyard")
                foreign = self.add(engine, "Jump", zone="graveyard", seat="B", ref="foreign-instant")
                if case != "no-target":
                    instant = self.add(engine, "Jump", zone="graveyard")
                    sorcery = self.add(engine, "Raise Dead", zone="graveyard")
                if case == "stale":
                    response = self.add(engine, "Cremate", zone="hand")
                    game.state.players["A"].mana_pool["B"] = 1
                hidden = self.add(engine, "Forest", zone="library", ref="unseen-library-card")
                hidden.known_to = []
                original = tuple(game.state.players["A"].zones["library"])
                _play_registered_land(self, game, source, colors, tapped=tapped, trigger=True)
                if tapped or case == "no-target":
                    self.assertFalse(game.state.stack)
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    if case in {"below", "no-target"}:
                        _activate_intrinsic(self, game, source, colors, "island")
                    if tapped:
                        self.assertEqual("graveyard", game.state.cards[instant.object_id].zone)
                        self.assertEqual("graveyard", game.state.cards[sorcery.object_id].zone)
                    self.assertFalse(game.state.stack)
                else:
                    # The sole target is mandatory on placement. Only moving
                    # the chosen object is optional when the trigger resolves.
                    decision = game.packet("pilot:A", full=True)["decision"]
                    self.assertEqual("semantic.target", decision["kind"])
                    self.assertCountEqual(
                        [instant.ref, sorcery.ref], decision["ctx"]["target_schema"]["legal_refs"],
                    )
                    target = sorcery if case == "sorcery" else instant
                    _deny_unchanged(self, game, "B", action_id="choose", targets=[target.ref])
                    for invalid in ([], [creature.ref], [foreign.ref], [instant.ref, sorcery.ref]):
                        _deny_unchanged(self, game, "A", action_id="choose", targets=invalid)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]})
                    trigger, = game.state.stack
                    self.assertEqual(("A", source.object_id, [target.ref]),
                                     (trigger.controller, trigger.source_object_id, trigger.targets))
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    if case == "stale":
                        game = self.replay(game, load=True)
                        cast, = (a for a in _entry_actions(game) if a.get("card") == response.ref)
                        scenario.accepted_action(self, game.act, "pilot:A", {
                            "action_id": cast["id"], "targets": [target.ref], "pay": "auto",
                        })
                        self.assertIsNone(self.resolve_until_choice(game))
                        self.assertEqual("exile", game.state.cards[target.object_id].zone)
                        self.assertEqual("hand", game.state.cards[hidden.object_id].zone)
                        self.assertEqual(original[:-1], tuple(game.state.players["A"].zones["library"]))
                    else:
                        pending = self.resolve_until_choice(game)
                        self.assertEqual("semantic.choice", pending.kind)
                        choice = game.packet("pilot:A", full=True)["decision"]
                        self.assertEqual("offer_optional_effect", choice["ctx"]["operation"])
                        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                        _deny_unchanged(self, game, "B", action_id="choose", choice="apply")
                        _deny_unchanged(self, game, "A", action_id="choose", choice="unknown")
                        if case == "instant":
                            game = self.replay(game, load=True)
                        apply = case != "decline"
                        scenario.accepted_action(self, game.act, "pilot:A", {
                            "action_id": "choose", "choice": "apply" if apply else "decline",
                        })
                        self.assertEqual("library" if apply else "graveyard", game.state.cards[target.object_id].zone)
                        expected = (*original, target.object_id) if apply else original
                        self.assertEqual(expected, tuple(game.state.players["A"].zones["library"]))
                    other = instant if case == "sorcery" else sorcery
                    self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
                    self.assertFalse(game.state.stack)
                for seat in "BCD":
                    private = game.packet(f"pilot:{seat}", full=True)["state"]
                    self.assertNotIn("lib", private["players"]["A"])
                    self.assertNotIn(hidden.ref, str(private))
                self.replay(game)
                observed.add((source.oracle_id, case))
        self.assertEqual({(oid, case) for case, _, _ in cases}, observed)

        # A third Island arriving in the same batch cannot satisfy the
        # threshold, even if it is processed before the Sanctuary.
        game = self.session(305659)
        for i in range(2):
            self.add(game.engine, "Island", ref=f"existing-island-{i}")
        island = self.add(game.engine, "Island", zone="hand", ref="incoming-island")
        source = self.add(game.engine, "Mystic Sanctuary", zone="hand")
        self.add(game.engine, "Jump", zone="graveyard")
        game.engine._move_cards_simultaneously(
            ((island.object_id, "battlefield"), (source.object_id, "battlefield")),
            reason="simultaneous third island", log=False,
        )
        self.assertEqual((oid, "battlefield", True), (source.oracle_id, source.zone, source.tapped))
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.pending_trigger_batches)

    def _untapped_entry_response(self, game, response, target):
        cast, = (a for a in _entry_actions(game) if a.get("card") == response.ref)
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": cast["id"], "targets": [target], "pay": "auto"})

    def _resolve_cottage(self, game, source, branch, target, alternate, noncreature, foreign, response):
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.target", decision["kind"])
        self.assertCountEqual([target.ref, alternate.ref], decision["ctx"]["target_schema"]["legal_refs"])
        _deny_unchanged(self, game, "B", action_id="choose", targets=[target.ref])
        for invalid in ([], [noncreature.ref], [foreign.ref], [target.ref, alternate.ref]):
            _deny_unchanged(self, game, "A", action_id="choose", targets=invalid)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [target.ref]})
        trigger, = game.state.stack
        self.assertEqual((source.object_id, [target.ref]), (trigger.source_object_id, list(trigger.targets)))
        original = tuple(game.state.players["A"].zones["library"])
        if branch == "stale":
            self._untapped_entry_response(game, response, target.ref)
            self.assertIsNone(self.resolve_until_choice(game))
            self.assertEqual("exile", game.state.cards[target.object_id].zone)
            self.assertEqual(original[:-1], tuple(game.state.players["A"].zones["library"]))
        else:
            if branch == "depart":
                self._untapped_entry_response(game, response, source.ref)
            pending = self.resolve_until_choice(game)
            self.assertEqual("semantic.choice", pending.kind)
            self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
            _deny_unchanged(self, game, "B", action_id="choose", choice="apply")
            _deny_unchanged(self, game, "A", action_id="choose", choice="unknown")
            apply = branch != "decline"
            scenario.accepted_action(self, game.act, "pilot:A",
                                     {"action_id": "choose", "choice": "apply" if apply else "decline"})
            self.assertEqual("library" if apply else "graveyard", game.state.cards[target.object_id].zone)
            self.assertEqual((*original, target.object_id) if apply else original,
                             tuple(game.state.players["A"].zones["library"]))
        self.assertEqual("graveyard", game.state.cards[alternate.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)

    def _resolve_entry_token(self, game, source, branch, response, *, food):
        trigger, = game.state.stack
        self.assertEqual(("A", source.object_id, []), (trigger.controller, trigger.source_object_id, list(trigger.targets)))
        self.assertEqual("priority", game.state.pending_decision.kind)
        if branch in {"counter", "depart"}:
            self._untapped_entry_response(game, response, trigger.ref if branch == "counter" else source.ref)
        self.assertIsNone(self.resolve_until_choice(game))
        tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
        if branch == "counter":
            self.assertFalse(tokens)
            return
        token, = tokens
        self.assertEqual(("A", False), (token.controller, token.tapped))
        view = game.engine._effective_card_data(token)
        types, subtypes, _ = game.engine._effective_type_parts(token)
        if not food:
            self.assertEqual(({"creature"}, {"dwarf"}, {"R"}), (set(types), set(subtypes), set(view["colors"])))
            self.assertEqual(("1", "1"), (str(view["power"]), str(view["toughness"])))
            return
        self.assertEqual(({"artifact"}, {"food"}, set()), (set(types), set(subtypes), set(view["colors"])))
        offer, = (a for a in _entry_actions(game) if a.get("source") == token.ref and a["action"] == "activate")
        life = game.state.players["A"].life
        command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 2}}
        _deny_unchanged(self, game, "B", **command)
        _deny_unchanged(self, game, "A", **{**command, "payment": {"C": 1}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        self.assertEqual(life, game.state.players["A"].life)
        _deny_unchanged(self, game, "A", **command)
        self.assertIsNone(self.resolve_until_choice(game))
        self.assertEqual(life + 3, game.state.players["A"].life)

    def test_other_subtype_lands_trigger_only_on_actual_untapped_entry_and_activate_intrinsic_mana(self):
        from quorune.deck import DeckDefinition, DeckEntry

        self.db = self.enterContext(CardDatabase(DB_PATH))
        self.register_fixture_cards_on_add = True
        commander = "Isamaru, Hound of Konda"
        self.deck = DeckDefinition("Subtype entry", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)],
                                   [commander])
        cases = (
            ("Witch's Cottage", "6c8f276e-4e7b-4974-ab02-9356cc0ffb2b", "Swamp", "Contaminated Aquifer", "B"),
            ("Dwarven Mine", "74ed0bd3-ac31-41a4-8220-d8e7c8c1c437", "Mountain", "Molten Tributary", "R"),
            ("Gingerbread Cabin", "fa98c367-0312-49c6-abef-72e5ead4cc7d", "Forest", "Tangled Islet", "G"),
        )
        completed, produced = set(), set()
        for name, oid, basic, dual, color in cases:
            subtype = basic.casefold()
            colors = {subtype: color}
            branches = ("below", "forced", "resolve", "depart")
            branches += ("decline", "stale", "no-target") if basic == "Swamp" else ("counter",)
            for index, branch in enumerate(branches):
                with self.subTest(card=name, branch=branch):
                    game = self.session(305700 + index)
                    engine = game.engine
                    source = self.add(engine, name, zone="hand")
                    self.assertEqual(oid, source.oracle_id)
                    self.add(engine, basic, ref="first-basic")
                    self.add(engine, dual, ref="typed-dual")
                    self.add(engine, basic, seat="B", ref="opposing-basic")
                    if branch != "below":
                        self.add(engine, basic, ref="second-basic")
                    if branch == "forced":
                        self.add(engine, "Root Maze")
                    response = None
                    if branch in {"depart", "counter", "stale"}:
                        spell, payment = {
                            "depart": ("Boomerang", {"U": 2}), "counter": ("Stifle", {"U": 1}),
                            "stale": ("Cremate", {"B": 1}),
                        }[branch]
                        response = self.add(engine, spell, zone="hand")
                        game.state.players["A"].mana_pool.update(payment)
                    if basic == "Swamp":
                        noncreature = self.add(engine, "Jump", zone="graveyard")
                        foreign = self.add(engine, "Grizzly Bears", zone="graveyard", seat="B", ref="foreign")
                        if branch != "no-target":
                            target = self.add(engine, "Grizzly Bears", zone="graveyard", ref="own")
                            alternate = self.add(engine, "Ornithopter", zone="graveyard")
                    if basic == "Forest" and branch in {"resolve", "depart"}:
                        game.state.players["A"].mana_pool["C"] = 2
                    tapped = branch in {"below", "forced"}
                    _play_registered_land(self, game, source, colors, tapped=tapped, trigger=True)
                    if tapped or branch == "no-target":
                        self.assertFalse(game.state.stack)
                        self.assertEqual("priority", game.state.pending_decision.kind)
                        if branch == "below":
                            _activate_intrinsic(self, game, source, colors, subtype)
                            produced.add((oid, color))
                        if basic == "Swamp" and branch != "no-target":
                            self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                    elif basic == "Swamp":
                        self._resolve_cottage(game, source, branch, target, alternate, noncreature, foreign, response)
                    else:
                        self._resolve_entry_token(game, source, branch, response, food=basic == "Forest")
                    self.assertFalse(game.state.stack)
                    if branch == "depart":
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    for seat in "BCD":
                        self.assertNotIn("lib", game.packet(f"pilot:{seat}", full=True)["state"]["players"]["A"])
                    self.replay(game, load=True)
                    completed.add((oid, branch))

            # Entering beside the third matching land cannot qualify this one.
            game = self.session(305709)
            self.add(game.engine, basic, ref="first-basic")
            self.add(game.engine, dual, ref="second-land")
            third = self.add(game.engine, basic, zone="hand", ref="third-incoming")
            source = self.add(game.engine, name, zone="hand")
            game.engine._move_cards_simultaneously(
                ((third.object_id, "battlefield"), (source.object_id, "battlefield")),
                reason="simultaneous subtype entry", log=False,
            )
            self.assertEqual((oid, "battlefield", True), (source.oracle_id, source.zone, source.tapped))
            self.assertFalse(game.state.stack)
            self.assertFalse(game.state.pending_trigger_batches)
            completed.add((oid, "simultaneous"))
        self.assertEqual({(oid, color) for _, oid, _, _, color in cases}, produced)
        self.assertEqual(20, len(completed))
        self.assertEqual({(oid, branch) for _, oid, basic, _, _ in cases
                          for branch in ({"below", "forced", "resolve", "depart", "simultaneous"}
                                         | ({"decline", "stale", "no-target"} if basic == "Swamp" else {"counter"}))},
                         completed)

    def test_original_conditional_lands_trigger_only_untapped_and_revalidate_library_targets(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.engine import TURN_STEPS
        from quorune.semantics import SemanticRegistry

        for name,basic,target_name,count,invalidate in (
            ('Mystic Sanctuary','Island','Jump',2,False),
            ('Mystic Sanctuary','Island','Jump',3,False),
            ("Witch's Cottage",'Swamp','Grizzly Bears',3,False),
            ('Mystic Sanctuary','Island','Jump',3,True),
        ):
            with self.subTest(name=name,count=count,invalidate=invalidate):
                session=self.session(355100+count+10*int(invalidate)+20*int(basic=='Swamp'))
                engine=session.engine
                source=self.add(engine,name,zone='hand')
                target=self.add(engine,target_name,zone='graveyard')
                response=self.add(engine,'Cremate',zone='hand') if invalidate else None
                for i in range(count):self.add(engine,basic,ref='condition-basic-'+str(i))
                program=compile_best_available_card_program(self.db,self.db.lookup(name),
                    semantic_registry=SemanticRegistry(),capability_registry=self.registry,
                    capability_profile='commander_review')
                self.assertTrue(bind_card_program_runtime(program,capability_registry=self.registry,
                    profile='commander_review')['strict_capability_ready'])
                session.state.phase_index=TURN_STEPS.index(('precombat_main','main'))
                action=self.ready(session,source,{'U':3,'B':1,'C':2})
                self.checkpoint(session)
                accepted = scenario.accepted_action(self, session.act, 'pilot:A',{'action_id':action['id']})
                self.assertEqual(count<3,source.tapped)
                # Target choice is made on trigger placement, before priority.
                for _ in range(8):
                    d=session.state.pending_decision
                    if d is None or d.kind=='priority':break
                    packet=session.packet(session.pending_principals()[0],full=True)['decision']
                    accepted=session.act(session.pending_principals()[0],{'action_id':'choose','targets':[target.ref]})
                    self.assertTrue(accepted.ok,(accepted.summary,packet))
                triggers=[item for item in session.state.stack if item.source_object_id==source.object_id]
                self.assertEqual(int(count>=3),len(triggers))
                if count<3:
                    self.assertEqual('graveyard',target.zone)
                    self.replay(session)
                    continue
                self.replay(session,load=True)
                if invalidate:
                    actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                    action=next(row for row in actions if row.get('card')==response.ref)
                    accepted=session.act('pilot:A',{'action_id':action['id'],'targets':[target.ref],'pay':'auto'})
                    self.assertTrue(accepted.ok,accepted.summary)
                    response_id=session.state.stack[-1].stack_id
                    while any(item.stack_id==response_id for item in session.state.stack):
                        accepted=session.act(session.pending_principals()[0],{'action_id':'pass'})
                        self.assertTrue(accepted.ok,accepted.summary)
                    self.assertEqual('exile',target.zone)
                self.resolve(session)
                self.assertEqual('exile' if invalidate else 'library',target.zone)
                if not invalidate:
                    self.assertEqual(target.object_id,session.state.players['A'].zones['library'][-1])
                for seat in 'BCD':
                    projected=session.packet('pilot:'+seat,full=True)['state']
                    self.assertNotIn('lib',projected['players']['A'])
                self.replay(session)


if __name__ == "__main__":
    unittest.main()
