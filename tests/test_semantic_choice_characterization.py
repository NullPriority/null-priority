from __future__ import annotations

import scenario_protocol_fixture as scenario
import tempfile
import unittest
import uuid
from pathlib import Path

from common import keep_all, load_assets, make_session
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration, current_attacker
from quorune.engine import CommanderEngine
from quorune.model import CombatState, DelayedTrigger, StackItem
from quorune.record import checkpoint_envelope, replay_record
from quorune.semantics import SemanticProgram
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from card_setup_support import find_owned_printed_card


class SemanticChoiceCharacterizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _session(self, seed: int = 68001):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=True,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.priority_player = None
        return session

    @staticmethod
    def _card(engine, seat: str, name: str):
        return find_owned_printed_card(engine, seat, name)

    def _begin_choice(
        self,
        session,
        effect,
        *,
        seat: str = "A",
        expect_decision: bool = True,
    ):
        engine = session.engine
        card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and card.is_card_object
            and card.zone not in {"command", "outside"}
        )
        engine._remove_from_zone(card)
        engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = seat
        card.known_to = list(engine.seats)
        card.revealed_to = list(engine.seats)
        key = f"test:semantic-choice:{effect['op']}"
        program = SemanticProgram(
            key=key,
            label=f"Characterize {effect['op']}",
            effects=[dict(effect)],
            destination="graveyard",
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id=uuid.uuid4().hex,
            ref=f"S-{effect['op']}",
            kind="spell",
            controller=seat,
            label=program.label,
            card_object_id=card.object_id,
            semantic_key=key,
            default_destination="graveyard",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            program.effects,
            program.destination,
            note="choice characterization",
        )
        if expect_decision:
            self.assertEqual(
                "semantic.choice", engine.state.pending_decision.kind
            )
        session.commands.clear()
        session.decisions.clear()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        return card, item

    def _automatic_attack_trigger(self):
        from quorune.semantic_runtime.combat_triggers_vigor_agrus_runtime import AGRUS_KOS_OP
        from quorune.semantic_runtime.executor import prepare_stack_resolution_effect
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.turn_step_owner import TURN_STEPS

        session = self._session(68030)
        engine = session.engine
        state = session.state
        state.active_player = "A"
        state.phase, state.step = "combat", "declare_attackers"
        state.phase_index = TURN_STEPS.index((state.phase, state.step))
        state.combat = CombatState(attackers_declared=True, had_attacking_creature=True, defending_players=["B"])
        cards = []
        for name, colors in (("Soldier", "RW"), ("Goblin", "R"), ("Cat", "W"), ("Elf", "G"), ("Fox", "R")):
            ref, = engine.create_token("A", name=name, characteristics={
                "type_line": "Token Creature — " + name, "colors": list(colors), "power": "3", "toughness": "3",
            })
            card = engine._resolve_object("A", ref)
            card.acquired_control_turn_count = -1
            cards.append(card)
        assignments = tuple(AttackDeclarationAssignment(card.object_id, "B", "player", "B") for card in cards[:-1])
        self.assertEqual(assignments, commit_attack_declaration(
            state.combat, state.cards, controller="A", assignments=assignments, capture_declared_players=True,
        ))
        self.assertEqual([True] * 4 + [False], [current_attacker(state.combat, card) for card in cards])
        source = cards[0]
        program = SemanticProgram(
            key="test:automatic-attack-trigger", label="Automatic attacker bonus", event="creature.attacks",
            active_zone="battlefield", ability_id="trigger:front:n1",
            effects=[{"op": AGRUS_KOS_OP, "p2_b7_39_version": 1, "player": "$controller"}],
        )
        engine.semantics.put(program)
        item = StackItem(
            stack_id="attack-trigger", ref="S-attack-trigger", kind="triggered_ability",
            controller="A", label=program.label, source_object_id=source.object_id, semantic_key=program.key,
            visibility=list(engine.seats), context={"event": program.event, "source_logical_object_id": source.logical_object_id},
        )
        session.state.stack.append(item)
        effect = prepare_stack_resolution_effect(engine, item, program.effects[0])
        context = engine._semantic_choice_context(item, "A", effect)
        handler = default_semantic_choice_registry().handler_for_operation(AGRUS_KOS_OP)
        return session, cards, program, item, effect, context, handler

    def test_automatic_attack_trigger_prepares_one_typed_intent_and_never_prompts(self):
        from quorune.record import authoritative_state_hash
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_runtime.combat_triggers_vigor_agrus_runtime import AgrusKosAttackPumpIntent

        session, cards, _, item, effect, context, handler = self._automatic_attack_trigger()
        source = cards[0]
        self.assertEqual((item.ref, source.ref), (effect["source_ref"], context.source_ref))
        before = authoritative_state_hash(session.state)
        for ref in (item.ref, source.ref):
            with self.subTest(source_ref=ref):
                bound = {**effect, "source_ref": ref}
                prepared = handler.prepare(bound, context)
                self.assertIsNone(prepared.request)
                self.assertIsNotNone(prepared.auto_continue)
                self.assertFalse(prepared.auto_continue.prepend_effects)
                self.assertEqual(bound, dict(prepared.continuation_effect))
                intent, = prepared.preparation_intents
                self.assertIsInstance(intent, AgrusKosAttackPumpIntent)
                self.assertEqual(("A", item.ref, source.ref, source.object_id, source.logical_object_id),
                                 (intent.controller, intent.stack_ref, intent.source_ref,
                                  intent.source_object_id, intent.source_logical_object_id))
        for response in ({}, {"choice": "accept"}, None):
            with self.subTest(response=response), self.assertRaises(SemanticChoiceError):
                handler.complete(object(), response, context.query)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_automatic_attack_trigger_rejects_wrong_descriptor_controller_and_source(self):
        from dataclasses import replace
        from quorune.record import authoritative_state_hash
        from quorune.semantic_choices.model import SemanticChoiceError

        session, _, _, _, effect, context, handler = self._automatic_attack_trigger()
        before = authoritative_state_hash(session.state)
        for changes in ({"op": "draw"}, {"p2_b7_39_version": True}, {"p2_b7_39_version": 2},
                        {"p2_b7_39_version": "1"}, {"player": "B"}, {"controller": "B"},
                        {"source_ref": "different"}, {"source_object_id": "different"}, {"power": 5}):
            with self.subTest(effect=changes), self.assertRaises(SemanticChoiceError):
                handler.prepare({**effect, **changes}, context)
        for missing in effect:
            with self.subTest(missing=missing), self.assertRaises(SemanticChoiceError):
                handler.prepare({key: value for key, value in effect.items() if key != missing}, context)
        query = context.query
        stack, = query.stack_rows
        for changes in (
            {"actor": "B"}, {"stack_controller": "B"}, {"stack_ref": "different"},
            {"source_ref": "different"}, {"source_object_id": "different"},
            {"source_logical_object_id": "different"}, {"semantic_program_id": "other"},
            {"query": replace(query, active_order=("B",), target_chooser="B")},
            {"query": replace(query, resolution_source=None)},
            {"query": replace(query, stack_rows=())}, {"query": replace(query, stack_rows=(stack, stack))},
            {"query": replace(query, stack_rows=(replace(stack, kind="spell"),))},
            {"query": replace(query, stack_rows=(replace(stack, controller="B"),))},
        ):
            with self.subTest(field=next(iter(changes))), self.assertRaises(SemanticChoiceError):
                handler.prepare(effect, replace(context, **changes))
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_automatic_attack_trigger_applies_both_color_sets_once_and_locks_until_cleanup(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects

        session, cards, program, item, _, _, _ = self._automatic_attack_trigger()
        engine = session.engine

        def stats():
            return [tuple(engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))
                    for card in cards]

        self.assertEqual([(3, 3)] * 5, stats())
        engine._begin_resolve_item(item, program.effects, program.destination, note="automatic attack trigger")
        self.assertFalse(session.state.stack)
        self.assertIsNone(session.state.pending_decision)
        expected = [(5, 5), (5, 3), (3, 5), (3, 3), (3, 3)]
        self.assertEqual(expected, stats())
        combat = session.state.combat
        self.assertEqual([True] * 4 + [False], [current_attacker(combat, card) for card in cards])
        source, *_, late = cards
        self.assertTrue(engine._remove_object_from_combat(source, reason="lost attacker role"))
        joining = AttackDeclarationAssignment(late.object_id, "B", "player", "B")
        self.assertEqual((joining,), commit_attack_declaration(
            combat, session.state.cards, controller="A", assignments=(joining,), preserve_bands=True,
        ))
        self.assertEqual([False] + [True] * 4, [current_attacker(combat, card) for card in cards])
        self.assertEqual(expected, stats())
        expire_end_of_turn_continuous_effects(session.state)
        self.assertEqual([(3, 3)] * 5, stats())
        for card in cards:
            self.assertFalse({"power_mod", "toughness_mod", "temporary_modifiers"}.intersection(card.annotations))

    def test_scalar_mana_choice_preserves_action_shape_and_replays(self):
        session = self._session()
        _card, item = self._begin_choice(
            session,
            {
                "op": "choose_mana",
                "player": "A",
                "colors": ["G", "U"],
                "amount": 2,
            },
        )
        decision = session.state.pending_decision
        payload = decision.payload_by_actor["A"]
        self.assertEqual(item.ref, payload["stack"])
        self.assertEqual("choose_mana", payload["operation"])
        self.assertEqual(["G", "U"], payload["options"])
        self.assertEqual(
            ["G", "U"],
            payload["legal_actions"][0]["choice_schema"]["legal_values"],
        )
        self.assertEqual(2, decision.continuation["schema_version"])
        self.assertEqual(
            "choice.scalar.mana.v1",
            decision.continuation["handler_id"],
        )

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choice": "G",
                "plan": "DEVELOP_MANA",
                "reason": "Choose the required green mana.",
            },
        )
        self.assertEqual(2, session.state.players["A"].mana_pool["G"])
        self.assertFalse(session.state.stack)

        with tempfile.TemporaryDirectory() as temporary:
            record = Path(temporary) / "scalar-choice"
            session.save(record)
            replay = replay_record(record, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)

    def test_damage_source_choice_is_seat_scoped_pinned_and_replays(self):
        session = self._session(68020)
        engine = session.engine
        chosen = self._card(engine, "B", "Zimone and Dina")
        engine.move_card(
            chosen.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        _card, _item = self._begin_choice(
            session,
            {
                "op": "choose_damage_source",
                "prompt": "Choose the source whose damage will be prevented.",
                "required_colors": [],
                "required_types": [],
                "shield": {
                    "op": "create_damage_prevention_shield",
                    "source": "fixture:healing-grace",
                    "subject": "A",
                    "mode": "amount",
                    "amount": 3,
                    "duration": "until_end_of_turn",
                    "aftermath": [
                        {
                            "kind": "gain_life",
                            "player": "A",
                            "per_prevented": 0,
                            "fixed_amount": 3,
                        }
                    ],
                },
            },
        )
        packet_a = session.packet("pilot:A", full=True)
        packet_b = session.packet("pilot:B", full=True)
        self.assertEqual("semantic.choice", packet_a["decision"]["kind"])
        self.assertIsNone(packet_b["decision"])
        offered = {
            row["id"] for row in packet_a["decision"]["ctx"]["objects"]
        }
        self.assertIn(chosen.ref, offered)

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "source": chosen.ref,
                "plan": "PROTECT_LIFE",
                "reason": "Prevent damage from the selected public source.",
            },
        )
        self.assertEqual(1, len(engine.state.damage_prevention_shields))
        shield = engine.state.damage_prevention_shields[0]
        self.assertEqual(chosen.object_id, shield.chosen_source.object_id)
        self.assertEqual(
            chosen.logical_object_id,
            shield.chosen_source.logical_object_id,
        )
        self.assertEqual(3, shield.chosen_source.snapshot_version)
        self.assertTrue(shield.chosen_source.predicate.known_to_actor)

        replay = assert_saved_fixture_replay(self, session, "damage-source-choice")

    def test_damage_source_provenance_includes_typed_stack_and_delayed_refs(self):
        session = self._session(68021)
        engine = session.engine
        stack_referred = self._card(engine, "A", "Sensei's Divining Top")
        delayed_referred = self._card(engine, "A", "Strionic Resonator")
        unrelated = self._card(engine, "A", "Lightning Greaves")
        hidden = next(
            engine.state.cards[object_id]
            for object_id in engine.state.players["B"].zones["hand"]
            if "A" not in engine.state.cards[object_id].known_to
        )
        for card in (stack_referred, delayed_referred, unrelated):
            engine.move_card(card.object_id, "graveyard", log=False)
        engine.state.stack.append(
            StackItem(
                stack_id="typed-referred-stack",
                ref="S-typed-referred-stack",
                kind="triggered_ability",
                controller="A",
                label="Refers to a public graveyard object",
                visibility=list(engine.seats),
                referred_object_ids=[stack_referred.object_id, hidden.object_id],
            )
        )
        engine.schedule_delayed_trigger(
            controller="B",
            label="Waiting referred-object trigger",
            event_kind="step.begin",
            condition={"phase": "ending", "step": "end_step"},
            stack_template={"label": "Waiting referred-object trigger"},
            referred_object_ids=(delayed_referred.object_id,),
        )

        query = engine._semantic_choice_query("A")

        self.assertIn(
            stack_referred.ref, query.damage_source_candidate_refs()
        )
        self.assertIn(
            delayed_referred.ref, query.damage_source_candidate_refs()
        )
        self.assertNotIn(unrelated.ref, query.damage_source_candidate_refs())
        self.assertNotIn(hidden.ref, query.damage_source_candidate_refs())

    def test_damage_source_choice_fails_closed_for_face_down_identity(self):
        session = self._session(68022)
        engine = session.engine
        referred = self._card(engine, "B", "Zimone and Dina")
        engine.move_card(referred.object_id, "exile", log=False)
        referred.face_down = True
        referred.known_to = ["B"]
        engine.state.stack.append(
            StackItem(
                stack_id="face-down-referred-stack",
                ref="S-face-down-referred-stack",
                kind="triggered_ability",
                controller="B",
                label="Refers to a face-down object",
                visibility=list(engine.seats),
                referred_object_ids=[referred.object_id],
            )
        )

        query = engine._semantic_choice_query("A")

        self.assertNotIn(
            referred.ref, query.damage_source_candidate_refs()
        )
        self.assertNotIn(
            referred.printed_name,
            str(query.damage_source_candidate_refs()),
        )

    def test_empty_referred_object_metadata_preserves_historical_shape(self):
        item = StackItem(
            stack_id="historical-stack",
            ref="S-historical-stack",
            kind="triggered_ability",
            controller="A",
            label="Historical stack shape",
        )
        self.assertNotIn("referred_object_ids", item.to_dict())
        self.assertEqual(item.to_dict(), StackItem.from_dict(item.to_dict()).to_dict())

        delayed = DelayedTrigger(
            trigger_id="historical-delayed",
            ref="DT-historical",
            controller="A",
            label="Historical delayed shape",
            source_object_id=None,
            event_kind="step.begin",
            condition={},
            stack_template={},
        )
        self.assertNotIn("referred_object_ids", delayed.to_dict())

    def test_referred_object_metadata_round_trips_when_present(self):
        item = StackItem(
            stack_id="referred-stack",
            ref="S-referred",
            kind="triggered_ability",
            controller="A",
            label="Referred stack object",
            referred_object_ids=["object:one", "object:one", "object:two"],
        )
        delayed = DelayedTrigger(
            trigger_id="referred-delayed",
            ref="DT-referred",
            controller="A",
            label="Referred delayed object",
            source_object_id=None,
            event_kind="step.begin",
            condition={},
            stack_template={},
            referred_object_ids=["object:two", "object:one"],
        )

        self.assertEqual(
            ["object:one", "object:two"],
            StackItem.from_dict(item.to_dict()).referred_object_ids,
        )
        self.assertEqual(
            ["object:two", "object:one"],
            DelayedTrigger.from_dict(delayed.to_dict()).referred_object_ids,
        )
        malformed_item = item.to_dict()
        malformed_item["referred_object_ids"] = "object:one"
        with self.assertRaisesRegex(ValueError, "nonempty strings"):
            StackItem.from_dict(malformed_item)

        malformed_delayed = delayed.to_dict()
        malformed_delayed["referred_object_ids"] = [1]
        with self.assertRaisesRegex(ValueError, "nonempty strings"):
            DelayedTrigger.from_dict(malformed_delayed)

    def test_card_name_choice_rejects_malformed_response_without_mutation(self):
        session = self._session(68002)
        card, _item = self._begin_choice(
            session,
            {"op": "choose_card_name", "player": "A"},
        )
        before = session.state.to_dict()
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "card_name": "Definitely Not A Magic Card",
                "plan": "NAME_CARD",
                "reason": "Exercise strict card-name validation.",
            },
        )
        self.assertNotIn("chosen_name", card.annotations)
        self.assertEqual(before, session.state.to_dict())

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "card_name": "sol ring",
                "plan": "NAME_CARD",
                "reason": "Choose a canonical card name.",
            },
        )
        event = next(
            event
            for event in session.state.events
            if event.code == "card.name.chosen"
        )
        self.assertEqual("Sol Ring", event.details["card_name"])

    def test_ordinary_creature_type_rejects_unknown_and_ambiguous_choices_without_mutation(self):
        from quorune.creature_subtypes import CREATURE_SUBTYPES

        session = self._session(68031)
        self._begin_choice(session, {"op": "choose_creature_type", "player": "A"})
        payload = session.state.pending_decision.payload_by_actor["A"]
        self.assertEqual(sorted(value.title() for value in CREATURE_SUBTYPES),
                         payload["legal_actions"][0]["choice_schema"]["legal_values"])
        before = session.state.to_dict()
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "choice": "Elf"}).ok)
        self.assertEqual(before, session.state.to_dict())
        for response in ({"creature_type": "Made-Up"}, {"choice": "Time"},
                         {"creature_type": "Elf", "choice": "Goblin"},
                         {"creature_type": "Jem\ufffdHadar"}):
            with self.subTest(response=response):
                result = session.act("pilot:A", {"action_id": "choose", **response})
                self.assertFalse(result.ok)
                self.assertEqual(before, session.state.to_dict())
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "Jem’Hadar"})
        chosen, = [e for e in session.state.events if e.code == "creature_type.chosen"]
        self.assertEqual("Jem'Hadar", chosen.details["creature_type"])
        with tempfile.TemporaryDirectory() as temporary:
            record = Path(temporary) / "creature-type"
            session.save(record)
            replay = replay_record(record, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)

    def test_creature_type_choice_survives_checkpoint_restart(self):
        session = self._session(68003)
        card, _item = self._begin_choice(
            session,
            {"op": "choose_creature_type", "player": "A"},
        )
        with tempfile.TemporaryDirectory() as temporary:
            checkpoint = Path(temporary) / "choice-state.json"
            session.engine.save(str(checkpoint))
            restored = CommanderEngine.load(
                self.db,
                str(checkpoint),
                semantics=session.engine.semantics,
            )
            restored.permissions.reissue_pending()
            decision = restored.state.pending_decision
            capability = restored.permissions.capability_for("pilot:A")
            result = restored.try_submit(
                token=capability.token,
                principal="pilot:A",
                action="choose",
                payload={"creature_type": "time lord"},
            )
        self.assertTrue(result.ok, result.summary)
        event = next(
            event
            for event in restored.state.events
            if event.code == "creature_type.chosen"
        )
        self.assertEqual(
            "Time Lord",
            event.details["creature_type"],
        )

    def test_scalar_option_choice_prepend_effects_resume_once(self):
        session = self._session(68004)
        self._begin_choice(
            session,
            {
                "op": "choose_option",
                "player": "A",
                "prompt": "Choose a mana bundle.",
                "options": [
                    {"id": "green", "label": "Add green"},
                    {"id": "blue", "label": "Add blue"},
                ],
                "then_by_choice": {
                    "green": [
                        {
                            "op": "mana",
                            "player": "A",
                            "color": "G",
                            "amount": 1,
                        }
                    ],
                    "blue": [
                        {
                            "op": "mana",
                            "player": "A",
                            "color": "U",
                            "amount": 1,
                        }
                    ],
                },
            },
        )
        decision = session.state.pending_decision
        self.assertEqual(
            ["green", "blue"],
            decision.payload_by_actor["A"]["legal_actions"][0][
                "choice_schema"
            ]["legal_values"],
        )
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choice": "blue",
                "plan": "DEVELOP_MANA",
                "reason": "Choose blue for the test.",
            },
        )
        self.assertEqual(1, session.state.players["A"].mana_pool["U"])
        events = [
            event
            for event in session.state.events
            if event.code == "semantic.option.chosen"
        ]
        self.assertEqual(1, len(events))

    def test_private_hand_object_choice_moves_only_the_selected_land(self):
        session = self._session(68005)
        engine = session.engine
        land = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and engine.card_record(card)
            and engine.card_record(card).is_land
        )
        engine.move_card(land.object_id, "hand", log=False)
        self._begin_choice(
            session,
            {"op": "put_land_from_hand", "player": "A"},
        )
        payload = session.state.pending_decision.payload_by_actor["A"]
        legal = payload["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIn(land.ref, legal)
        self.assertNotIn(land.ref, str(session.packet("pilot:B", full=True)))

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "card": land.ref,
                "plan": "DEVELOP_MANA",
                "reason": "Put the selected land onto the battlefield.",
            },
        )
        current = session.state.cards[land.object_id]
        self.assertEqual("battlefield", current.zone)
        event = next(
            event for event in session.state.events if event.code == "land.put"
        )
        self.assertEqual(current.tapped, event.details["tapped"])

    def test_private_hand_object_choice_auto_continues_when_empty(self):
        session = self._session(68006)
        engine = session.engine
        for card in list(engine.state.cards.values()):
            if card.owner != "A" or card.zone != "hand":
                continue
            record = engine.card_record(card)
            if record is not None and record.is_land:
                engine.move_card(card.object_id, "library", log=False)
        _source, _item = self._begin_choice(
            session,
            {"op": "put_land_from_hand", "player": "A"},
            expect_decision=False,
        )
        self.assertIsNone(session.state.pending_decision)
        self.assertFalse(session.state.stack)

    def test_private_library_ordering_uses_one_typed_choice_lifecycle(self):
        session = self._session(68007)
        engine = session.engine
        library = engine.state.players["A"].zones["library"]
        expected = [
            engine.state.cards[object_id].ref
            for object_id in reversed(library[-2:])
        ]
        self._begin_choice(
            session,
            {"op": "scry", "player": "A", "count": 2},
        )
        decision = session.state.pending_decision
        schema = decision.payload_by_actor["A"]["legal_actions"][0][
            "choice_schema"
        ]
        self.assertEqual(expected, schema["legal_refs"])
        self.assertEqual("library_bottom", schema["destination"])
        self.assertNotIn(expected[0], str(session.packet("pilot:B", full=True)))

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": [expected[0]],
                "plan": "FILTER_DRAW",
                "reason": "Put the first looked-at card on the bottom.",
            },
        )
        bottom = engine.state.cards[
            session.state.players["A"].zones["library"][0]
        ].ref
        self.assertEqual(expected[0], bottom)
        self.assertEqual(
            1,
            len(
                [
                    event
                    for event in session.state.events
                    if event.code == "library.scry"
                ]
            ),
        )


if __name__ == "__main__":
    unittest.main()
