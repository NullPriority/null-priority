from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from common import DB_PATH, ROOT, load_assets, pass_current
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    ability_fragment_to_dict,
)
from quorune.attack_transition_model import (
    AttackKeywordTriggerOccurrence,
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionError,
    AttackTransitionEvent,
    AttackTransitionAssignment,
    AttackTransitionParticipant,
)
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.ability_keyword_fragments import (
    AbilityKeywordFragmentLowering,
)
from quorune.mentor import (
    MentorTriggerOccurrence,
    derive_mentor_trigger_occurrences,
)
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.relative_power_target import (
    RelativePowerDepartureSnapshot,
    RelativePowerSourceSnapshot,
    RelativePowerTargetCondition,
    RelativePowerTargetError,
    current_effective_creature_power,
    pin_host_relative_power_source_departures,
    pin_relative_power_source_departures,
)
from quorune.target_predicates import (
    TargetPredicateError,
    target_predicate_matches,
)
from quorune.targets import TargetGroup
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from stack_item_support import make_rules_fixture_session
from fixture_db_support import attach_fixture_db_deck


def _mentor_card(text: str = "Mentor") -> CardRecord:
    return minimal_card_record(
        oracle_id="00000000-0000-4000-8000-000000702134",
        name="Generic Mentor Fixture",
        mana_cost="{2}{W}",
        mana_value=3.0,
        type_line="Creature — Human Soldier",
        oracle_text=text,
        power="3",
        toughness="3",
        colors=("W",),
        color_identity=("W",),
        keywords=("Mentor",),
    )


def _mentor_spec() -> CombatKeywordTriggerSpec:
    return CombatKeywordTriggerSpec(
        kind=CombatKeywordTriggerKind.MENTOR,
        amount=1,
    )


def _participant(
    object_id: str,
    reference: str,
    *,
    power: int,
    mentor_instances: int = 0,
) -> AttackTransitionParticipant:
    return AttackTransitionParticipant(
        object_id=object_id,
        logical_object_id=f"logical:{object_id}",
        reference=reference,
        controller="A",
        is_creature=True,
        trigger_specs=tuple(_mentor_spec() for _ in range(mentor_instances)),
        power=power if mentor_instances else None,
    )


def _event(*, mentor_instances: int = 1) -> AttackTransitionEvent:
    source = _participant(
        "mentor-source",
        "A01",
        power=3,
        mentor_instances=mentor_instances,
    )
    target = _participant("mentor-target", "A02", power=1)
    return AttackTransitionEvent.create(
        turn_sequence=3,
        priority_epoch=7,
        active_player="A",
        participants=(source, target),
        assignments=(
            AttackTransitionAssignment(
                attacker_object_id=source.object_id,
                recipient=AttackRecipient(
                    AttackRecipientKind.PLAYER,
                    "B",
                    "B",
                ),
            ),
            AttackTransitionAssignment(
                attacker_object_id=target.object_id,
                recipient=AttackRecipient(
                    AttackRecipientKind.PLAYER,
                    "B",
                    "B",
                ),
            ),
        ),
    )


class MentorModelAndCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.capabilities = load_default_capability_registry()
        cls.db = CardDatabase(DB_PATH)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_relative_power_condition_is_strict_and_uses_lki_only_on_departure(self):
        condition = RelativePowerTargetCondition(
            source=RelativePowerSourceSnapshot(
                object_id="source",
                logical_object_id="logical:source",
                reference="A01",
                last_known_power=3,
            )
        )

        self.assertTrue(
            condition.permits(target_power=2, current_source_power=3)
        )
        self.assertFalse(
            condition.permits(target_power=3, current_source_power=3)
        )
        self.assertFalse(
            condition.permits(target_power=2, current_source_power=2)
        )
        self.assertTrue(
            condition.permits(
                target_power=2,
                current_source_power=None,
                use_last_known=True,
            )
        )
        self.assertFalse(
            condition.permits(target_power=2, current_source_power=None)
        )
        self.assertEqual(
            condition,
            RelativePowerTargetCondition.from_dict(condition.to_dict()),
        )
        for malformed in (
            {**condition.to_dict(), "unknown": True},
            {**condition.to_dict(), "schema_version": True},
            {
                **condition.to_dict(),
                "source": {
                    **condition.to_dict()["source"],
                    "last_known_power": True,
                },
            },
        ):
            with self.subTest(malformed=malformed):
                with self.assertRaises(RelativePowerTargetError):
                    RelativePowerTargetCondition.from_dict(malformed)

    def test_relative_power_target_predicate_is_an_independent_closed_owner(self):
        source = CardInstance(
            object_id="source",
            ref="A01",
            oracle_id="source-oracle",
            printed_name="Mentor source",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        target = CardInstance(
            object_id="target",
            ref="A02",
            oracle_id="target-oracle",
            printed_name="Mentor target",
            owner="A",
            controller="A",
            zone="battlefield",
        )
        powers = {"source": 3, "target": 2}
        source_type_line = {"value": "Creature — Human Soldier"}
        host = SimpleNamespace(
            state=SimpleNamespace(cards={source.object_id: source}),
            _numeric_stat=lambda object_id, _stat: powers[object_id],
            _effective_card_data=lambda _card: {
                "type_line": source_type_line["value"]
            },
            _type_parts=lambda type_line: (
                {
                    value.casefold()
                    for value in type_line.split(" — ", 1)[0].split()
                },
                set(),
                set(),
            ),
        )
        condition = RelativePowerTargetCondition(
            source=RelativePowerSourceSnapshot(
                object_id=source.object_id,
                logical_object_id=source.logical_object_id,
                reference=source.ref,
                last_known_power=3,
            )
        )
        group = TargetGroup.from_mapping(
            {
                "predicate": "power_less_than_source",
                "resolution_condition": condition.to_dict(),
            }
        )
        row = {"category": "permanent", "card": target}
        arguments = {
            "types": {"creature"},
            "supertypes": set(),
            "colors": set(),
            "derived": {
                "artifact": False,
                "enchantment": False,
                "land": False,
            },
        }

        self.assertTrue(target_predicate_matches(host, group, row, **arguments))
        powers["source"] = 2
        self.assertFalse(target_predicate_matches(host, group, row, **arguments))
        powers["source"] = 3
        source_type_line["value"] = "Artifact — Vehicle"
        self.assertIsNone(current_effective_creature_power(host, source))
        self.assertFalse(target_predicate_matches(host, group, row, **arguments))
        source_type_line["value"] = "Creature — Human Soldier"
        source.phased_out = True
        with self.assertRaises(TargetPredicateError):
            target_predicate_matches(host, group, row, **arguments)
        with self.assertRaises(TargetPredicateError):
            target_predicate_matches(
                host,
                TargetGroup(predicate="unrepresented"),
                row,
                **arguments,
            )

    def test_relative_power_departure_replaces_only_matching_lki_snapshot(self):
        condition = RelativePowerTargetCondition(
            source=RelativePowerSourceSnapshot(
                object_id="source",
                logical_object_id="source@0",
                reference="A01",
                last_known_power=3,
            )
        )
        original_schema = {
            "groups": [
                {
                    "id": "target",
                    "predicate": "power_less_than_source",
                    "resolution_condition": condition.to_dict(),
                }
            ]
        }
        item = SimpleNamespace(
            context={"target_schema_override": original_schema}
        )

        updated = pin_relative_power_source_departures(
            (item,),
            (
                RelativePowerDepartureSnapshot(
                    object_id="source",
                    logical_object_id="source@0",
                    last_known_power=5,
                ),
            ),
        )

        self.assertEqual(1, updated)
        pinned = RelativePowerTargetCondition.from_dict(
            item.context["target_schema_override"]["groups"][0][
                "resolution_condition"
            ]
        )
        self.assertEqual(5, pinned.source.last_known_power)
        self.assertEqual(
            3,
            original_schema["groups"][0]["resolution_condition"][
                "source"
            ]["last_known_power"],
        )
        with self.assertRaises(RelativePowerTargetError):
            pin_relative_power_source_departures(
                (item,),
                (
                    RelativePowerDepartureSnapshot(
                        "source", "source@0", 5
                    ),
                    RelativePowerDepartureSnapshot(
                        "source", "source@0", 5
                    ),
                ),
            )

    def test_relative_power_departure_preparation_is_transactional(self):
        condition = RelativePowerTargetCondition(
            source=RelativePowerSourceSnapshot(
                object_id="source",
                logical_object_id="source@0",
                reference="A01",
                last_known_power=3,
            )
        )
        original = {
            "target_schema_override": {
                "groups": [
                    {
                        "predicate": "power_less_than_source",
                        "resolution_condition": condition.to_dict(),
                    }
                ]
            }
        }
        valid_item = SimpleNamespace(context=deepcopy(original))
        malformed_item = SimpleNamespace(
            context={
                "target_schema_override": {
                    "groups": [
                        {
                            "predicate": "power_less_than_source",
                            "resolution_condition": {"malformed": True},
                        }
                    ]
                }
            }
        )

        with self.assertRaises(RelativePowerTargetError):
            pin_relative_power_source_departures(
                (valid_item, malformed_item),
                (
                    RelativePowerDepartureSnapshot(
                        "source", "source@0", 5
                    ),
                ),
            )

        self.assertEqual(original, valid_item.context)

    def test_noncreature_departure_pins_absent_power(self):
        condition = RelativePowerTargetCondition(
            source=RelativePowerSourceSnapshot(
                object_id="source",
                logical_object_id="source@0",
                reference="A01",
                last_known_power=3,
            )
        )
        item = SimpleNamespace(
            context={
                "target_schema_override": {
                    "groups": [
                        {
                            "predicate": "power_less_than_source",
                            "resolution_condition": condition.to_dict(),
                        }
                    ]
                }
            }
        )
        card = SimpleNamespace(
            object_id="source",
            logical_object_id="source@0",
            zone="battlefield",
        )
        host = SimpleNamespace(
            state=SimpleNamespace(stack=[item]),
            _effective_card_data=lambda _card: {
                "type_line": "Artifact — Vehicle"
            },
            _type_parts=lambda _type_line: (
                {"artifact"},
                {"vehicle"},
                set(),
            ),
            _numeric_stat=lambda _object_id, _stat: 5,
        )

        self.assertEqual(
            1,
            pin_host_relative_power_source_departures(host, (card,)),
        )
        pinned = RelativePowerTargetCondition.from_dict(
            item.context["target_schema_override"]["groups"][0][
                "resolution_condition"
            ]
        )
        self.assertIsNone(pinned.source.last_known_power)
        self.assertFalse(
            pinned.permits(
                target_power=-1,
                current_source_power=None,
                use_last_known=True,
            )
        )

    def test_mentor_occurrences_preserve_multiplicity_and_identity(self):
        event = _event(mentor_instances=2)
        occurrences = derive_mentor_trigger_occurrences(event)

        self.assertEqual(2, len(occurrences))
        self.assertEqual([0, 1], [value.instance_index for value in occurrences])
        self.assertEqual([3, 3], [value.source_power for value in occurrences])
        self.assertEqual(2, len({value.occurrence_id for value in occurrences}))
        self.assertEqual(
            occurrences,
            tuple(
                MentorTriggerOccurrence.from_dict(value.to_dict())
                for value in occurrences
            ),
        )

        malformed = deepcopy(occurrences[0].to_dict())
        malformed["source_power"] = True
        with self.assertRaises(AttackTransitionError):
            MentorTriggerOccurrence.from_dict(malformed)

        with self.assertRaisesRegex(
            AttackTransitionError,
            "untargeted attack-trigger kind",
        ):
            AttackKeywordTriggerOccurrence.create(
                transition_id=event.transition_id,
                kind=CombatKeywordTriggerKind.MENTOR,
                controller=occurrences[0].controller,
                source=occurrences[0].source,
                affected=(occurrences[0].source,),
                amount=1,
                instance_index=0,
            )
        malformed = deepcopy(occurrences[0].to_dict())
        malformed["source_power"] = 4
        with self.assertRaises(AttackTransitionError):
            MentorTriggerOccurrence.from_dict(malformed)

    def test_mentor_compiles_with_precise_spans_and_capability_closure(self):
        text = "Mentor, mentor"
        record = replace(_mentor_card(), oracle_text=text)
        ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

        self.assertEqual("exact", ir.status)
        self.assertEqual(2, len(ir.faces[0].nodes))
        self.assertEqual(
            ["mentor", "mentor"],
            [
                text[node.span.start : node.span.end].casefold()
                for node in ir.faces[0].nodes
            ],
        )
        program = compile_card_program(
            self.db,
            _mentor_card(),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(
            ("counter.producer.mentor",),
            program.capability_dependencies,
        )
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        self.assertTrue(program.trust_closure["trusted"])

    def test_unsupported_mentor_wording_and_blocked_dependency_fail_closed(self):
        equivalent = replace(
            _mentor_card(),
            oracle_text=(
                "Whenever this creature attacks, put a +1/+1 counter on "
                "target attacking creature with lesser power."
            ),
        )
        ir = compile_oracle_card(
            equivalent,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)

        value = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        dependency = next(
            row
            for row in value["capabilities"]
            if row["id"] == "target.revalidate_resolution"
        )
        dependency["status"] = "blocked"
        dependency["blockers"] = ["test mutation"]
        blocked = compile_oracle_card(
            _mentor_card(),
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)
        self.assertTrue(
            any(
                "target.revalidate_resolution" in blocker
                for residual in blocked.material_residuals
                for blocker in residual.blockers
            )
        )

    def test_mentor_compiler_mutant_is_killed(self):
        with patch(
            "quorune.compiler.ability_keyword_fragments._lower_combat_keyword_fragments",
            return_value=AbilityKeywordFragmentLowering(),
        ):
            ir = compile_oracle_card(
                _mentor_card(),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertFalse(
            any(
                handler.get("handler_id") == "ability.trigger.mentor.v1"
                for node in ir.faces[0].nodes
                for handler in node.handlers
            )
        )


class MentorRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session(self, seed: int, *, players: int = 2):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed,
            priority_player=None, clear_passes=True, clear_logs=True,
            combat_step="declare_attackers", combat_phase_index=5, include_combat_state=True,
        )

    @staticmethod
    def permanent(
        engine,
        name: str,
        *,
        power: int,
        mentor_instances: int = 0,
    ):
        fragments = [
            ability_fragment_to_dict(_mentor_spec())
            for _ in range(mentor_instances)
        ]
        ref = engine.create_token(
            "A",
            name=name,
            characteristics={
                "type_line": "Token Creature — Test",
                "power": str(power),
                "toughness": "4",
                "ability_fragments": fragments,
            },
            temporary_keywords=("Haste",),
        )[0]
        return engine._resolve_object("A", ref, zones={"battlefield"})

    def database_permanent(
        self,
        engine,
        name: str,
        *,
        ref: str,
        seat: str = "A",
    ) -> CardInstance:
        record = self.db.lookup(name)
        from common import register_current_fixture_programs
        register_current_fixture_programs(self.db, engine.semantics, (record,),
                                          profile=engine.state.config.review_profile)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    @staticmethod
    def declare(session, *cards):
        session.engine._issue_attackers()
        return session.act(
            "pilot:A",
            {
                "a": "attack",
                "atk": {card.ref: "B" for card in cards},
            },
        )

    @staticmethod
    def choose_target(session, ref: str):
        return session.act(
            "pilot:A",
            {"action_id": "choose", "targets": [ref]},
        )

    @staticmethod
    def resolve_one(session):
        for _seat in session.engine.active_seats:
            pass_current(session)

    def test_mentor_offers_only_attacking_creatures_with_lesser_power(self):
        session = self.session(702_134_001, players=4)
        engine = session.engine
        source = self.permanent(
            engine,
            "Mentor source",
            power=3,
            mentor_instances=1,
        )
        lesser = self.permanent(engine, "Lesser attacker", power=2)
        equal = self.permanent(engine, "Equal attacker", power=3)
        greater = self.permanent(engine, "Greater attacker", power=4)
        nonattacker = self.permanent(engine, "Lesser nonattacker", power=1)

        result = scenario.accepted_action(self, self.declare, session, source, lesser, equal, greater)
        decision = engine.state.pending_decision
        self.assertEqual("semantic.target", decision.kind)
        schema = decision.payload_by_actor["A"]["target_schema"]
        self.assertEqual([lesser.ref], schema["legal_refs"])
        packet = StateProjector(self.db, engine.state)._decision("pilot:A")
        self.assertEqual(
            [lesser.ref], packet["ctx"]["target_schema"]["legal_refs"]
        )
        packet_without_capability = deepcopy(packet)
        packet_without_capability.pop("cap", None)
        self.assertNotIn(source.object_id, str(packet_without_capability))
        self.assertNotIn(
            source.logical_object_id, str(packet_without_capability)
        )
        for seat in ("B", "C", "D"):
            self.assertIsNone(
                StateProjector(self.db, engine.state)._decision(
                    f"pilot:{seat}"
                )
            )

    def test_mentor_places_replacement_aware_counter_after_target_revalidation(self):
        session = self.session(702_134_002)
        self.database_permanent(
            session.engine,
            "Doubling Season",
            ref="mentor-doubling-season",
        )
        source = self.permanent(
            session.engine,
            "Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(session.engine, "Mentored attacker", power=2)
        self.assertTrue(self.declare(session, source, target).ok)
        self.assertTrue(self.choose_target(session, target.ref).ok)

        self.resolve_one(session)

        self.assertEqual(2, target.counters["+1/+1"])

    def test_current_power_change_can_make_mentor_target_illegal(self):
        session = self.session(702_134_003)
        source = self.permanent(
            session.engine,
            "Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(session.engine, "Mentored attacker", power=2)
        self.assertTrue(self.declare(session, source, target).ok)
        self.assertTrue(self.choose_target(session, target.ref).ok)
        target.counters["+1/+1"] = 1

        self.resolve_one(session)

        self.assertEqual(1, target.counters["+1/+1"])
        self.assertFalse(session.state.stack)
        self.assertTrue(
            any(event.code == "target.illegal" for event in session.state.events)
        )

    def test_illegal_mentor_target_rejects_without_mutation(self):
        session = self.session(702_134_007)
        source = self.permanent(
            session.engine,
            "Rollback Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(session.engine, "Legal attacker", power=2)
        nonattacker = self.permanent(
            session.engine,
            "Illegal nonattacker",
            power=1,
        )
        self.assertTrue(self.declare(session, source, target).ok)
        before = authoritative_state_hash(session.state)

        result = scenario.rejected_action_without_message(self, self.choose_target, session, nonattacker.ref)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual("semantic.target", session.state.pending_decision.kind)

    def test_departed_mentor_source_uses_public_last_known_power(self):
        session = self.session(702_134_004)
        engine = session.engine
        source = self.permanent(
            engine,
            "Departing Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(engine, "Mentored attacker", power=2)
        self.assertTrue(self.declare(session, source, target).ok)
        self.assertTrue(self.choose_target(session, target.ref).ok)
        engine.move_card(source.object_id, "graveyard")

        self.resolve_one(session)

        self.assertEqual(1, target.counters["+1/+1"])

    def test_departure_pins_power_after_trigger_creation(self):
        session = self.session(702_134_008)
        engine = session.engine
        source = self.permanent(
            engine,
            "Changing Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(engine, "Changing target", power=2)
        self.assertTrue(self.declare(session, source, target).ok)
        self.assertTrue(self.choose_target(session, target.ref).ok)
        source.counters["+1/+1"] = 1
        target.counters["+1/+1"] = 1
        engine.move_card(source.object_id, "graveyard")

        self.resolve_one(session)

        self.assertEqual(2, target.counters["+1/+1"])

    def test_no_lesser_attacker_removes_mandatory_target_trigger(self):
        session = self.session(702_134_005)
        source = self.permanent(
            session.engine,
            "Unmatched Mentor source",
            power=3,
            mentor_instances=1,
        )

        result = scenario.accepted_action(self, self.declare, session, source)
        self.assertFalse(session.state.stack)
        decision = session.state.pending_decision
        self.assertTrue(decision is None or decision.kind != "semantic.target")
        self.assertTrue(
            any(
                event.code == "stack.trigger.removed"
                for event in session.state.events
            )
        )

    def test_mentor_target_choice_and_counter_replay_exactly(self):
        session = self.session(702_134_006)
        source = self.permanent(
            session.engine,
            "Replay Mentor source",
            power=3,
            mentor_instances=1,
        )
        target = self.permanent(session.engine, "Replay target", power=2)
        session.engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        self.assertTrue(
            session.act(
                "pilot:A",
                {
                    "a": "attack",
                    "atk": {source.ref: "B", target.ref: "B"},
                },
            ).ok
        )
        self.assertTrue(self.choose_target(session, target.ref).ok)
        self.resolve_one(session)
        expected_hash = authoritative_state_hash(session.state)

        replay = assert_saved_fixture_replay(self, session, "mentor-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])


if __name__ == "__main__":
    unittest.main()


class FirebenderAscensionNativeTests(InheritedNativeFixture, unittest.TestCase):
    name = "Firebender Ascension"
    mentor_permanent = staticmethod(MentorRuntimeTests.permanent)

    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = json.loads((fixtures / "attack-counter-unblockable-cards.json").read_bytes())
        source["cards"] = [row for row in source["cards"] if row["name"] == cls.name]
        oracle, = [row["oracle_id"] for row in source["cards"]]
        source["rulings"] = [row for row in source["rulings"] if row["oracle_id"] == oracle]
        focused = folder / "attack-copy-cards.json"
        focused.write_text(json.dumps(source), encoding="utf-8")
        path = folder / "attack-copy.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", focused], path)
        attach_fixture_db_deck(cls, path, 'Attack-trigger ordering')

    def _act(self, game, actor, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def _record(self, game, comment):
        from hashlib import sha256

        folder = os.environ.get("QUORUNE_ASCENSION_RECORD_PARENT")
        if folder is None:
            self.replay(game, load=True)
            return
        path = Path(folder) / comment
        game.save(path)
        checked = replay_record(path, self.db, verify=True)
        self.assertTrue(checked["ok"], checked)
        state_hash = authoritative_state_hash(game.state)
        self.assertEqual(checked["final_state_hash"], state_hash)
        path.with_suffix(".receipt.json").write_text(json.dumps({
            "manifest_sha256": sha256((path / "manifest.json").read_bytes()).hexdigest(),
            "final_state_sha256": state_hash, "commands": len(game.commands),
        }, indent=2) + "\n", encoding="utf-8")

    def _choices(self, game):
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.choice")
        return game.packet("pilot:A", full=True)["decision"]

    def test_ascension_native_entry_creates_the_original_red_firebending_soldier(self):
        game = self.session(5081601)
        enchantment = self.add(game.engine, self.name, zone="hand")
        scenario.prepare_checkpoint(self, game, enchantment, mana={"C": 1, "R": 1})
        self.cast_for(game, "A", enchantment)
        self.settle(game)
        soldier, = [card for card in game.state.cards.values()
                    if card.zone == "battlefield" and card.owner == "A" and card.is_token]
        actual = game.engine._effective_card_data(soldier)
        self.assertEqual((2, 2, ["R"]), (int(actual["power"]), int(actual["toughness"]), actual["colors"]))
        self.assertIn("Soldier", actual["type_line"])
        fragment, = [row for row in actual["ability_fragments"] if row["kind"] == "granted_triggered"]
        program = game.engine.semantics.get(fragment["value"]["semantic_key"])
        self.assertEqual(("creature.attacks", 1, "end_of_combat"),
                         (program.event, program.effects[0]["amount"], program.effects[0]["retain_until"]))
        self._record(game, "ascension-token-entry-game-record")

        from optional_result_followup_fixture import OptionalResultFollowupFixture
        from quorune.rules.attack_trigger_copy import COPY_CONTEXT, EVENT

        for seat in "BCDA":
            OptionalResultFollowupFixture.finish_turn(self, game)
            self.assertEqual(seat, game.state.active_player)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self._act(game, "A", {"action_id": "attack", "attackers": {soldier.ref: "B"}})
        original, observer = game.state.stack
        self.assertEqual((soldier.object_id, enchantment.object_id), (original.source_object_id, observer.source_object_id))
        self.assertEqual(EVENT, observer.context["event"])
        self.assertEqual(original.stack_id, observer.context[COPY_CONTEXT]["stack_item"]["stack_id"])
        self.settle(game)
        self.assertEqual(1, game.state.cards[enchantment.object_id].counters["quest"])
        self.assertEqual(1, game.state.players["A"].mana_pool["R"])
        self._record(game, "ascension-actual-firebending-observed-game-record")

    def _combat(self, seed, quests):
        from quorune.rules.attack_trigger_copy import COPY_CONTEXT, EVENT

        game = self.session(seed)
        enchantment = self.add(game.engine, self.name)
        self.assert_closed(game, enchantment)
        mentor = self.mentor_permanent(game.engine, "Mentor", power=3, mentor_instances=1)
        first = self.mentor_permanent(game.engine, "First possible target", power=1)
        second = self.mentor_permanent(game.engine, "Second possible target", power=1)
        nonattacking = self.mentor_permanent(game.engine, "Uncommitted Mentor", power=3, mentor_instances=1)
        self.prepare(game)
        enchantment.counters["quest"] = quests
        self.checkpoint(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self._act(game, "A", {"action_id": "attack", "attackers": {
            mentor.ref: "B", first.ref: "B", second.ref: "B",
        }})
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(2, len(game.state.stack))
        original, observer = game.state.stack
        self.assertEqual((mentor.object_id, enchantment.object_id), (original.source_object_id, observer.source_object_id))
        self.assertNotIn(nonattacking.object_id, {item.source_object_id for item in game.state.stack})
        self.assertEqual(EVENT, observer.context["event"])
        self.assertEqual(original.stack_id, observer.context[COPY_CONTEXT]["stack_item"]["stack_id"])
        self._act(game, "A", {"action_id": "choose", "targets": [first.ref]})
        return game, enchantment, mentor, first, second, original

    def test_ascension_causing_ability_is_below_its_observer_and_copy_can_retarget(self):
        game, enchantment, mentor, first, second, original = self._combat(5081602, 3)
        self._record(game, "ascension-causal-order-game-record")
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual(4, game.state.cards[enchantment.object_id].counters["quest"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self._act(game, "B", {"action_id": "choose", "choice": "apply"}, accepted=False)
        self._record(game, "ascension-optional-copy-pending-game-record")
        self._act(game, "A", {"action_id": "choose", "choice": "apply"})
        decision = self._choices(game)
        group, = decision["ctx"]["target_schema"]["groups"]
        self.assertEqual({first.ref, second.ref}, set(group["legal_refs"]))
        self._act(game, "A", {"action_id": "choose", "targets": [mentor.ref]}, accepted=False)
        self._act(game, "A", {"action_id": "choose", "targets": [second.ref]})
        copies = [item for item in game.state.stack if item.semantic_key == original.semantic_key]
        self.assertEqual([original.ref], [item.ref for item in copies if item.targets == [first.ref]])
        copy, = [item for item in copies if item.targets == [second.ref]]
        self.assertEqual(mentor.object_id, copy.source_object_id)
        self.assertGreater(game.state.stack.index(copy), game.state.stack.index(original))
        self._record(game, "ascension-retargeted-copy-game-record")
        self.settle(game)
        self.assertEqual((1, 1), tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0)
                                      for card in (first, second)))
        self.assertEqual(4, game.state.cards[enchantment.object_id].counters["quest"])
        self._record(game, "ascension-copy-and-original-settled-game-record")

    def test_ascension_checks_actual_quest_count_after_placement_and_allows_decline(self):
        for before_count in (2, 3):
            with self.subTest(before_count=before_count):
                game, enchantment, _, first, second, original = self._combat(5081610 + before_count, before_count)
                if before_count == 3:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self._act(game, "A", {"action_id": "choose", "choice": "decline"})
                self.settle(game)
                self.assertEqual(before_count + 1, game.state.cards[enchantment.object_id].counters["quest"])
                self.assertEqual((1, 0), tuple(game.state.cards[card.object_id].counters.get("+1/+1", 0)
                                              for card in (first, second)))
                self._record(game, f"ascension-quest-{before_count}-game-record")

    def test_ascension_closes_its_actual_stage_quest_threshold_and_dependency(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.attack_trigger_copy import CAPABILITY, EVENT, RESULT_FIELD
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(self.name, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [item for item in semantics.programs_for_oracle(card.oracle_id) if item.event == EVENT]
        self.assertEqual(4, program.effects[1][RESULT_FIELD]["minimum"])
        altered_deps = tuple(name for name in program.capability_dependencies if name != CAPABILITY)
        mutant = replace(program, capability_dependencies=altered_deps,
                         capability_closure=self.registry.closure(altered_deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(mutant, capability_registry=self.registry,
                                                       profile="commander_review")["strict"])
        for edit in (("four or more", "three or more"), ("quest counter", "charge counter"),
                     ("ability of that creature", "ability of another creature")):
            changed = replace(card, oracle_text=card.oracle_text.replace(*edit))
            ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_ascension_trigger_batch_apnap_preserves_two_passes_in_the_record_codec(self):
        from quorune.model import StackItem
        from quorune.trigger_batches import PendingTriggerBatch, PendingTriggerItem, SECONDARY_TRIGGER_CONTEXT, create_pending_trigger_batch

        original_and_observers = [("B", True), ("B", False), ("A", True), ("A", False)]
        inputs = [PendingTriggerItem.from_dict(StackItem(
            stack_id=f"stable-{i}", ref=f"S{i}", kind="triggered_ability", controller=seat,
            label=f"Trigger {i}", context={SECONDARY_TRIGGER_CONTEXT: True} if secondary else {},
        ).to_dict()) for i, (seat, secondary) in enumerate(original_and_observers)]
        batch = create_pending_trigger_batch(batch_id="stable-batch", ref="TB1", items=inputs,
            apnap_order=("A", "B", "C", "D"), turn_sequence=1, priority_epoch=1)
        saved = PendingTriggerBatch.from_dict(batch.to_dict())
        self.assertEqual(["S3", "S1", "S2", "S0"], [item.ref for item in saved.items])
        self.assertEqual(["A", "B", "A", "B"], [group.controller for group in saved.groups])

    def _entry_session(self, seed):
        # The copied programs must have their own complete, selected catalogue bindings and rulings.
        if self.db is type(self).db:
            from common import resolve_pinned_card_db
            from quorune.deck import DeckDefinition, DeckEntry

            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            self.deck = DeckDefinition(
                "Entrant triggers", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                                     DeckEntry("Plains", 30)], ["Isamaru, Hound of Konda"],
            )
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        return game

    def _entry_pair(self, seed, *, entrant="Elvish Visionary", owner="B"):
        game = self._entry_session(seed)
        observer = self.add(game.engine, "Aboleth Spawn", seat=owner)
        creature = self.add(game.engine, entrant, zone="hand")
        for card in observer, creature:
            self.assert_closed(game, card)
        return game, observer, creature

    def _enter(self, game, creature, mana):
        self.prepare(game, mana=mana)
        self.checkpoint(game)
        self.cast_for(game, "A", creature)
        self.resolve_top(game)

    def _entry_offer(self, game, *, actor="B", accept=True):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        self._act(game, actor, {"action_id": "choose", "choice": "apply" if accept else "decline"})

    def _entry_copy(self, game, original, *, controller="B"):
        copy = game.state.stack[-1]
        self.assertEqual(("triggered_ability", original.source_object_id, original.semantic_key, controller),
                         (copy.kind, copy.source_object_id, copy.semantic_key, copy.controller))
        self.assertNotEqual(original.stack_id, copy.stack_id)
        self.assertEqual(original.ref, copy.context["copied_from_stack"])
        self.assertEqual((original.modes, original.x_value), (copy.modes, copy.x_value))
        return copy

    def test_aboleth_flash_on_opponent_turn(self):
        game = self._entry_session(5081701)
        spawn = self.add(game.engine, "Aboleth Spawn", zone="hand", seat="B")
        vision = self.add(game.engine, "Elvish Visionary", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        scenario.prepare_checkpoint(self, game, spawn, vision, mana={"C": 1, "G": 1})
        self.cast_for(game, "A", vision)
        self.cast_for(game, "B", spawn)
        self.assertEqual("A", game.state.active_player)
        self.assertEqual([vision.object_id, spawn.object_id], [row.card_object_id for row in game.state.stack])
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[spawn.object_id].zone)
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.resolve_top(game)
        self.assertEqual([vision.object_id, spawn.object_id], [row.source_object_id for row in game.state.stack])
        self._entry_offer(game, accept=False)
        self.settle(game)
        self.replay(game, load=True)

    def test_aboleth_flash_cast_denials(self):
        for mana in ({"C": 3}, {"U": 1, "C": 1}):
            with self.subTest(mana=mana):
                game = self._entry_session(5081702)
                spawn = self.add(game.engine, "Aboleth Spawn", zone="hand", seat="B")
                game.state.players["B"].mana_pool.update(mana)
                scenario.prepare_checkpoint(self, game, spawn)
                command = {"action_id": "cast:" + spawn.ref, "pay": "auto"}
                self._act(game, "B", command, accepted=False)
                self.priority(game, "B")
                self._act(game, "C", command, accepted=False)
                self._act(game, "B", command, accepted=False)
                self.assertEqual("hand", game.state.cards[spawn.object_id].zone)
                self.assertFalse(game.state.stack)

    def _ward_scene(self, seed, spell_name, mana, *, owner="B"):
        game = self._entry_session(seed)
        spawn = self.add(game.engine, "Aboleth Spawn", seat=owner)
        spell = self.add(game.engine, spell_name, zone="hand")
        scenario.prepare_checkpoint(self, game, spawn, spell, mana=mana)
        self.cast_for(game, "A", spell, [spawn.ref], reserve={"C": 2})
        return game, spawn, spell

    def test_aboleth_ward_pay_decline(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                game, spawn, spell = self._ward_scene(5081703 + pay, "Unsummon", {"C": 2, "U": 1})
                original, ward = game.state.stack
                self.assertEqual(("builtin:ward", "B", spawn.object_id),
                                 (ward.semantic_key, ward.controller, ward.source_object_id))
                self.assertEqual(spell.object_id, original.card_object_id)
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                command = {"action_id": "choose", "pay": pay}
                self._act(game, "B", command, accepted=False)
                game = self.replay(game, load=True)
                self._act(game, "A", command)
                self.settle(game)
                self.assertEqual("hand" if pay else "battlefield", game.state.cards[spawn.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(0 if pay else 2, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game, load=True)

    def test_aboleth_ward_exclusions_and_uncounterable(self):
        game, spawn, _ = self._ward_scene(5081705, "Unsummon", {"C": 2, "U": 1}, owner="A")
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.settle(game)
        self.assertEqual("hand", game.state.cards[spawn.object_id].zone)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        game, spawn, _ = self._ward_scene(5081706, "Void Rend", {"C": 2, "W": 1, "U": 1, "B": 1})
        self.assertEqual("builtin:ward", game.state.stack[-1].semantic_key)
        self.assertEqual(["A"], self.resolve(game).actors)
        self._act(game, "A", {"action_id": "choose", "pay": False})
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[spawn.object_id].zone)
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.replay(game, load=True)

    def test_aboleth_entrant_own_trigger(self):
        game, observer, vision = self._entry_pair(5081707)
        warden = self.add(game.engine, "Soul Warden", seat="C")
        self._enter(game, vision, {"C": 1, "G": 1})
        original, other, copy_offer = game.state.stack
        self.assertEqual([vision.object_id, warden.object_id, observer.object_id],
                         [item.source_object_id for item in (original, other, copy_offer)])
        self.assertEqual(original.stack_id, copy_offer.context["event_id"])
        self._entry_offer(game)
        self._entry_copy(game, original)
        self.settle(game)
        self.assertEqual(41, game.state.players["C"].life)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertFalse(game.state.cards[observer.object_id].counters)
        self.replay(game, load=True)

        # Evoke is a second, built-in occurrence of the entrant, independent of the printed draw.
        game, observer, drifter = self._entry_pair(5081731, entrant="Mulldrifter")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        self._act(game, "A", {"action_id": "cast:" + drifter.ref, "cost_option": "evoke",
                              "targets": [], "pay": "auto"})
        self.resolve_top(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "priority")
        first, second, offer_one, offer_two = game.state.stack
        causes = {row.stack_id: row for row in (first, second)}
        self.assertEqual({first.stack_id, second.stack_id},
                         {offer_one.context["event_id"], offer_two.context["event_id"]})
        self.assertEqual([observer.object_id] * 2, [offer_one.source_object_id, offer_two.source_object_id])
        from quorune.rules.attack_trigger_copy import builtin_trigger_source_identity

        sacrifice, = [row for row in (first, second) if row.context.get("evoke") is True]
        self.assertEqual(game.state.cards[drifter.object_id].logical_object_id,
                         builtin_trigger_source_identity(sacrifice))
        for key, value in (("evoke", False), ("source_logical_object_id", "stale@1"),
                           ("event", "combat.attack_transition"), ("copied_from_stack", sacrifice.ref)):
            damaged = deepcopy(sacrifice)
            damaged.context[key] = value
            self.assertIsNone(builtin_trigger_source_identity(damaged))
        for pending in offer_two, offer_one:
            cause = causes[pending.context["event_id"]]
            self._entry_offer(game)
            self._entry_copy(game, cause)
            self.resolve_top(game)
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[drifter.object_id].zone)
        self.replay(game, load=True)

    def test_aboleth_original_below_observer(self):
        from quorune.rules.attack_trigger_copy import COPY_CONTEXT, QUEST_CONTEXT
        from quorune.trigger_batches import SECONDARY_TRIGGER_CONTEXT

        game, observer, vision = self._entry_pair(5081708)
        self._enter(game, vision, {"C": 1, "G": 1})
        original, pending = game.state.stack
        self.assertEqual(vision.object_id, original.source_object_id)
        self.assertEqual(observer.object_id, pending.source_object_id)
        self.assertNotIn(QUEST_CONTEXT, pending.context)
        self.assertIs(True, pending.context[SECONDARY_TRIGGER_CONTEXT])
        self.assertEqual(original.stack_id, pending.context[COPY_CONTEXT]["stack_item"]["stack_id"])
        self.assertEqual(original.ref, pending.context["stack"])
        self.assertFalse(pending.targets)
        before = [len(game.state.players[seat].zones["hand"]) for seat in "AB"]
        self._entry_offer(game)
        self._entry_copy(game, original)
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.assertEqual([before[0], before[1] + 1], [len(game.state.players[s].zones["hand"]) for s in "AB"])
        self.settle(game)
        self.assertEqual(before[0] + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_aboleth_decline_and_copy(self):
        for accept in (False, True):
            with self.subTest(accept=accept):
                game, _, vision = self._entry_pair(5081709 + accept)
                self._enter(game, vision, {"C": 1, "G": 1})
                before = [len(game.state.players[s].zones["hand"]) for s in "ABCD"]
                self._entry_offer(game, accept=accept)
                self.assertEqual(1 + accept, len(game.state.stack))
                self.settle(game)
                self.assertEqual([1, int(accept), 0, 0], [
                    len(game.state.players[s].zones["hand"]) - count for s, count in zip("ABCD", before)
                ])
                self.replay(game, load=True)

    def test_aboleth_replacement_is_not_trigger(self):
        game, _, creature = self._entry_pair(5081711, entrant="Triskelion")
        self._enter(game, creature, {"C": 6})
        self.assertEqual(3, game.state.cards[creature.object_id].counters["+1/+1"])
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_aboleth_copied_entrant_actual_trigger(self):
        game, observer, clone = self._entry_pair(5081712, entrant="Clone")
        vision = self.add(game.engine, "Elvish Visionary", seat="D")
        scenario.prepare_checkpoint(self, game, vision, mana={"C": 3, "U": 1})
        self.cast_for(game, "A", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        self.assertFalse(any(item.source_object_id == observer.object_id for item in game.state.stack))
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        option = next(row for row in options if vision.ref in row["id"] and not row["id"].startswith("decline:"))
        self._act(game, "A", {"action_id": "choose", "replacement": option["id"]})
        original, offer = game.state.stack
        self.assertEqual((clone.object_id, observer.object_id), (original.source_object_id, offer.source_object_id))
        self.assertEqual("Elvish Visionary", game.engine.display_name(clone.object_id))
        self._entry_offer(game)
        self._entry_copy(game, original)
        self.settle(game)
        self.replay(game, load=True)

    def test_aboleth_apnap_and_multiple_sources(self):
        game, observer, vision = self._entry_pair(5081713, owner="D")
        second = self.add(game.engine, "Aboleth Spawn", seat="B", ref="second-spawn")
        self._enter(game, vision, {"C": 1, "G": 1})
        original, first, last = game.state.stack
        self.assertEqual(["A", "B", "D"], [item.controller for item in game.state.stack])
        self.assertEqual([vision.object_id, second.object_id, observer.object_id],
                         [item.source_object_id for item in game.state.stack])
        self.assertEqual([original.stack_id] * 2, [item.context["event_id"] for item in (first, last)])
        self._entry_offer(game, actor="D")
        self._entry_copy(game, original, controller="D")
        self.resolve_top(game)
        self._entry_offer(game, actor="B", accept=False)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.settle(game)
        self.replay(game, load=True)

    def test_aboleth_simultaneous_occurrences(self):
        game = self._entry_session(5081714)
        observer = self.add(game.engine, "Aboleth Spawn", seat="C")
        first = self.add(game.engine, "Elvish Visionary")
        second = self.add(game.engine, "Elvish Visionary", ref="second-vision")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        scenario.prepare_checkpoint(self, game, observer, first, flicker, mana={"C": 2, "U": 1})
        self.cast_for(game, "A", flicker, [first.ref, second.ref])
        self.resolve_top(game)
        self.assertEqual("trigger.order", game.state.pending_decision.kind)
        self.until(game, lambda current: current.state.pending_decision.kind == "priority")
        one, two, a, b = game.state.stack
        self.assertEqual({first.object_id, second.object_id}, {one.source_object_id, two.source_object_id})
        self.assertEqual([observer.object_id] * 2, [a.source_object_id, b.source_object_id])
        self.assertEqual({one.stack_id, two.stack_id}, {a.context["event_id"], b.context["event_id"]})
        expected = {row.stack_id: row for row in (one, two)}
        for offer in b, a:
            self._entry_offer(game, actor="C")
            self._entry_copy(game, expected[offer.context["event_id"]], controller="C")
            self.resolve_top(game)
        self.settle(game)
        self.replay(game, load=True)

    def test_aboleth_unrelated_observers_and_teams(self):
        game, observer, vision = self._entry_pair(5081715, owner="A")
        self._enter(game, vision, {"C": 1, "G": 1})
        self.assertEqual([vision.object_id], [item.source_object_id for item in game.state.stack])
        self.settle(game)
        game, observer, vision = self._entry_pair(5081716)
        # Make the source and entrant allies while C remains an actual opponent.
        game.state.config.format_name = "two_headed_giant"
        game.state.config.giant_teams = {"A": "one", "B": "one", "C": "two", "D": "two"}
        other = self.add(game.engine, "Aboleth Spawn", seat="C", ref="enemy-spawn")
        # The active team shares priority. A can cast with B still eligible to act.
        scenario.prepare_checkpoint(self, game, other, mana={"C": 1, "G": 1})
        self.assertEqual(["A", "B"], game.state.pending_decision.actors)
        self.cast(game, "A", vision)
        self.resolve_top(game)
        self.assertEqual([vision.object_id, other.object_id], [item.source_object_id for item in game.state.stack])
        self.assertNotIn(observer.object_id, [item.source_object_id for item in game.state.stack])

    def test_aboleth_countered_observer(self):
        game, _, vision = self._entry_pair(5081717)
        stifle = self.add(game.engine, "Stifle", seat="C", zone="hand")
        game.state.players["C"].mana_pool["U"] = 1
        self._enter(game, vision, {"C": 1, "G": 1})
        original, observer = game.state.stack
        self.cast_for(game, "C", stifle, [observer.ref])
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        before = len(game.state.players["B"].zones["hand"])
        self.settle(game)
        self.assertEqual(before, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_aboleth_removed_original_and_source(self):
        game, spawn, vision = self._entry_pair(5081718)
        stifle = self.add(game.engine, "Stifle", seat="C", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for seat in "BC":
            game.state.players[seat].mana_pool["U"] = 1
        self._enter(game, vision, {"C": 1, "G": 1})
        original, observer = game.state.stack
        self.cast_for(game, "C", stifle, [original.ref])
        self.resolve_top(game)
        self.cast_for(game, "B", bounce, [spawn.ref])
        self.resolve_top(game)
        self.assertEqual([observer.ref], [item.ref for item in game.state.stack])
        self.assertEqual("hand", game.state.cards[spawn.object_id].zone)
        game = self.replay(game, load=True)
        hand = len(game.state.players["B"].zones["hand"])
        self._entry_offer(game)
        self._entry_copy(game, original)
        self.settle(game)
        self.assertEqual(hand + 1, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_aboleth_distinct_controllers_and_lki(self):
        game, _, creature = self._entry_pair(5081719, entrant="Frost Lynx", owner="D")
        victim = self.add(game.engine, "Grizzly Bears", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        for seat in "BC":
            game.state.players[seat].mana_pool["U"] = 1
        self._enter(game, creature, {"C": 2, "U": 1})
        self.target(game, "A", [victim.ref])
        original, _ = game.state.stack
        self.cast_for(game, "C", bounce, [creature.ref])
        self.resolve_top(game)
        self.cast_for(game, "B", counter, [original.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        game = self.replay(game, load=True)
        self._entry_offer(game, actor="D")
        decision = game.packet("pilot:D", full=True)["decision"]["ctx"]
        self.assertEqual([victim.ref], decision["default_targets"])
        self._act(game, "D", {"action_id": "choose", "targets": [{"retain": 0}]})
        copy = self._entry_copy(game, original, controller="D")
        self.assertEqual(original.context["target_snapshots"], copy.context["target_snapshots"])
        self.settle(game)
        self.assertTrue(game.state.cards[victim.object_id].tapped)
        self.replay(game, load=True)

    def _damage_copy(self, seed):
        game, _, titan = self._entry_pair(seed, entrant="Inferno Titan")
        self._enter(game, titan, {"C": 4, "R": 2})
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self._act(game, "A", {"action_id": "choose", "targets": ["C", "D"],
                              "damage_allocation": {"C": 1, "D": 2}})
        original, _ = game.state.stack
        self._entry_offer(game)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["C", "D"], game.packet("pilot:B", full=True)["decision"]["ctx"]["default_targets"])
        return game, original

    def test_aboleth_keep_partial_and_full_retarget(self):
        for index, (submission, refs, life) in enumerate((
            ([{"retain": 0}, {"retain": 1}], ["C", "D"], [40, 40, 38, 36]),
            ([{"retain": 0}, "A"], ["C", "A"], [38, 40, 38, 38]),
            (["B", "A"], ["B", "A"], [38, 39, 39, 38]),
        )):
            with self.subTest(submission=submission):
                game, original = self._damage_copy(5081720 + index)
                self._act(game, "B", {"action_id": "choose", "targets": submission})
                copy = self._entry_copy(game, original)
                self.assertEqual(refs, copy.targets)
                self.assertEqual(["C", "D"], original.targets)
                self.settle(game)
                self.assertEqual(life, [game.state.players[s].life for s in "ABCD"])
                self.replay(game, load=True)

    def test_aboleth_allocation_and_group_identity(self):
        from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT

        from quorune.selection.copy_targets import validate_entry_copy_announcement

        game, original = self._damage_copy(5081723)
        schema = game.engine._stack_target_schema(original, game.engine.semantics.get(original.semantic_key))
        damaged = deepcopy(original)
        damaged.context[ANNOUNCED_DAMAGE_CONTEXT]["shares"] = [3, 3]
        with self.assertRaises(ValueError):
            validate_entry_copy_announcement(game.engine, damaged, schema)
        choice = {"action_id": "choose", "targets": ["B", "A"]}
        for change in ({"targets": ["A"]}, {"targets": ["A", "A"]},
                       {"targets": [{"retain": 1}, "A"]}, {"targets": [{"group": "wrong", "ref": "A"}, "B"]},
                       {"damage_allocation": {"B": 2, "A": 1}}, {"modes": ["mode_1"]}, {"x": 9}):
            with self.subTest(change=change):
                self._act(game, "B", {**choice, **change}, accepted=False)
        self._act(game, "B", choice)
        copy = self._entry_copy(game, original)
        self.assertEqual([1, 2], copy.context[ANNOUNCED_DAMAGE_CONTEXT]["shares"])
        self.assertEqual(original.context[ANNOUNCED_DAMAGE_CONTEXT], copy.context[ANNOUNCED_DAMAGE_CONTEXT])
        group, = original.context["target_groups"]
        self.assertEqual({group: ["B", "A"]}, copy.context["target_groups"])
        self.settle(game)
        self.assertEqual([38, 39, 39, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def test_aboleth_locked_modes_and_x(self):
        from quorune.ravenous_model import ENTRY_X_FIELD

        game, _, prince = self._entry_pair(5081724, entrant="Charming Prince")
        self._enter(game, prince, {"C": 1, "W": 1})
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self._act(game, "A", {"action_id": "choose", "modes": ["mode_2"], "targets": []})
        original, _ = game.state.stack
        self._entry_offer(game)
        copy = self._entry_copy(game, original)
        self.assertEqual(["mode_2"], copy.modes)
        self.settle(game)
        self.assertEqual([43, 43, 40, 40], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

        game, _, wizard = self._entry_pair(5081725, entrant="Gadwick, the Wizened")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 3})
        self._act(game, "A", {"action_id": "cast:" + wizard.ref, "x": 2, "pay": "auto"})
        self.resolve_top(game)
        original, _ = game.state.stack
        hands = [len(game.state.players[s].zones["hand"]) for s in "AB"]
        self._entry_offer(game)
        copy = self._entry_copy(game, original)
        self.assertEqual(2, copy.context[ENTRY_X_FIELD]["amount"])
        self.assertEqual(original.context[ENTRY_X_FIELD], copy.context[ENTRY_X_FIELD])
        self.settle(game)
        self.assertEqual([count + 2 for count in hands], [len(game.state.players[s].zones["hand"]) for s in "AB"])
        self.replay(game, load=True)

    def _lynx_entry(self, seed):
        game, _, lynx = self._entry_pair(seed, entrant="Frost Lynx")
        record = self.db.lookup("Frost Lynx", fuzzy=False)
        self.assertEqual(record.oracle_id, lynx.oracle_id)
        self.assertEqual("9400e348-b0c6-4aa3-b92c-1fbc8bc3baf9", record.oracle_id)
        first = self.add(game.engine, "Grizzly Bears", seat="C")
        second = self.add(game.engine, "Grizzly Bears", seat="D", ref="other-bears")
        friendly = self.add(game.engine, "Grizzly Bears", seat="B", ref="friendly-bears")
        bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        game.state.players["D"].mana_pool["U"] = 1
        self._enter(game, lynx, {"C": 2, "U": 1})
        self.target(game, "A", [first.ref])
        return game, first, second, friendly, bounce

    def test_aboleth_stale_unchanged_and_new_illegal(self):
        game, first, _, friendly, bounce = self._lynx_entry(5081726)
        original, _ = game.state.stack
        snapshot = deepcopy(original.context["target_snapshots"][first.ref])
        self.cast_for(game, "D", bounce, [first.ref])
        self.resolve_top(game)
        self._entry_offer(game)
        context = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual([first.ref], context["default_targets"])
        group, = context["target_schema"]["groups"]
        self.assertNotIn(first.ref, group["legal_refs"])
        self.assertNotIn(friendly.ref, group["legal_refs"])
        for selected in (friendly.ref, {"ref": first.ref}, {"retain": True}):
            self._act(game, "B", {"action_id": "choose", "targets": [selected]}, accepted=False)
        self._act(game, "B", {"action_id": "choose", "targets": [{"retain": 0}]})
        copy = self._entry_copy(game, original)
        self.assertEqual([first.ref], copy.targets)
        self.assertEqual(snapshot, copy.context["target_snapshots"][first.ref])
        self.settle(game)
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.assertFalse(game.state.cards[friendly.object_id].tapped)
        self.replay(game, load=True)

    def test_aboleth_target_recheck_at_resolution(self):
        game, first, second, _, bounce = self._lynx_entry(5081727)
        original, _ = game.state.stack
        self._entry_offer(game)
        self._act(game, "B", {"action_id": "choose", "targets": [second.ref]})
        copy = self._entry_copy(game, original)
        self.assertEqual([second.ref], copy.targets)
        self.cast_for(game, "D", bounce, [second.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[second.object_id].zone)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[first.object_id].tapped)
        self.assertEqual([original.ref], [item.ref for item in game.state.stack])
        self.settle(game)
        self.assertTrue(game.state.cards[first.object_id].tapped)
        self.assertFalse(game.state.cards[second.object_id].tapped)
        self.replay(game, load=True)

    def test_aboleth_authority_and_privacy(self):
        game, first, second, _, secret = self._lynx_entry(5081728)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        for command in ({"action_id": "choose", "choice": "apply"},
                        {"action_id": "choose", "targets": [second.ref]}):
            for seat in "ACD":
                self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                self._act(game, seat, command, accepted=False)
            for seat in "ABC":
                public = json.dumps(game.packet("pilot:" + seat, full=True))
                self.assertNotIn(secret.ref, public)
                self.assertNotIn(secret.oracle_id, public)
                self.assertNotIn("declared_attack_copy_source", public)
            self._act(game, "B", command)
        self.settle(game)
        self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (first, second)))
        self.replay(game, load=True)

    def test_aboleth_rollback_and_replay(self):
        game, original = self._damage_copy(5081729)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "targets": ["A", "B"]}
        self._act(game, "B", {**command, "targets": ["A", "A"]}, accepted=False)
        self._act(game, "D", command, accepted=False)
        resumed = self.replay(game, load=True)
        for current in game, resumed:
            self._act(current, "B", command)
            self._entry_copy(current, original)
            self._act(current, "B", command, accepted=False)
            self.settle(current)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
        self.assertEqual([39, 38, 39, 38], [game.state.players[s].life for s in "ABCD"])
        self.replay(resumed, load=True)

    def test_aboleth_source_and_dependency_controls(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.attack_trigger_copy import (
            COPY_CONTEXT, ENTRY_CAPABILITY, ENTRY_EVENT, entry_effects, resolved_entry_copy,
        )
        from test_controller_creature_keyword_absence import register_card

        game, observer, creature = self._entry_pair(5081730)
        report, semantics = register_card(self.db, self.registry, "Aboleth Spawn")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [item for item in semantics.programs_for_oracle(observer.oracle_id) if item.event == ENTRY_EVENT]
        self.assertIn(ENTRY_CAPABILITY, program.capability_dependencies)
        deps = tuple(k for k in program.capability_dependencies if k != ENTRY_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review")
        altered = deepcopy(program.effects)
        altered[0]["effects"][0]["stack"] = "$target.0"
        for mutant in (
            replace(program, capability_dependencies=deps, capability_closure=closure.to_dict()),
            replace(program, event="permanent.enter"),
            replace(program, event_condition={"field": "player", "op": "eq", "value": "$source.controller"}),
            replace(program, effects=altered),
        ):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"])
        self._enter(game, creature, {"C": 1, "G": 1})
        _, offer = game.state.stack
        before = authoritative_state_hash(game.state)
        for key, value in (("event_id", offer.stack_id), ("stack", offer.ref), ("player", "B")):
            damaged = deepcopy(offer)
            damaged.context[key] = value
            with self.assertRaises(ValueError):
                resolved_entry_copy(game.engine, damaged, entry_effects()[0])
        for key, value in (("source_object_id", observer.object_id), ("semantic_key", offer.semantic_key)):
            damaged = deepcopy(offer)
            damaged.context[COPY_CONTEXT]["stack_item"][key] = value
            with self.assertRaises(ValueError):
                resolved_entry_copy(game.engine, damaged, entry_effects()[0])
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._entry_offer(game, accept=False)
        self.settle(game)
