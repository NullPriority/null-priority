from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from common import ROOT, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import StaticComponentSpec
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase, CardRecord
from quorune.continuous_effect_state import (
    commit_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.day_night import synchronize_day_night
from quorune.day_night_model import DAY_TOGGLE_EVENT
from quorune.permanent_transform import transform_permanent
from quorune.day_night_model import (
    DAYBOUND_TEMPLATE_ID,
    DAY_NIGHT_CAPABILITY_ID,
    NIGHTBOUND_TEMPLATE_ID,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.effect_runtime.objects_stack_and_tokens import _apply_transform
from quorune.errors import GameRuleError
from quorune.model import (
    CardInstance,
    TurnEntry,
    TurnHistory,
    TurnHistoryEvent,
)
from quorune.oracle_ir import (
    compile_oracle_card,
    register_generated_programs,
)
from quorune.permanent_transform import (
    PermanentTransformError,
    commit_transform_batch,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.session import CommanderSession
from quorune.semantics import SemanticProgram
from quorune.spell_history_transform import (
    SPELL_HISTORY_TRANSFORM_CAPABILITY_ID,
    SPELL_HISTORY_TRANSFORM_COVERAGE,
)
from scripts.build_test_database import build_fixture_database


FIXTURE = ROOT / "tests" / "fixtures" / "spell-history-transformations-cards.json"
REGISTRY = ROOT / "quorune" / "rules" / "capability-registry.json"


def focused_database(directory: str) -> CardDatabase:
    path = Path(directory) / "spell-history-transformations.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            FIXTURE,
        ],
        path,
    )
    return CardDatabase(path)


class DayboundSpellEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "daybound-spell-entry.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Daybound spell entry",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_actual_daybound_spell_prepares_the_face_that_enters(self):
        for night in (False, True):
            with self.subTest(night=night):
                session = self.session(70127101 + night)
                source = self.add(session.engine, "Sunlit Adept // Moonlit Adept", zone="hand")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 1, "G": 1})
                session.state.day_night = "night" if night else "day"
                self.checkpoint(session)
                self.cast(session, "A", source)
                with mock.patch.object(
                    session.engine, "_dispatch_semantic_event",
                    wraps=session.engine._dispatch_semantic_event,
                ) as dispatch:
                    self.assertIsNone(self.resolve(session))
                current = session.state.cards[source.object_id]
                self.assertEqual("battlefield", current.zone)
                self.assertEqual("Moonlit Adept" if night else "Sunlit Adept", current.active_face)
                self.assertFalse(any(
                    call.args and call.args[0] == "permanent.transforms"
                    for call in dispatch.call_args_list
                ))
                self.replay(session, load=True)


class SpellHistoryTransformationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()
        cls.registry_value = read_capability_registry_document(REGISTRY)
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int, *, players: int = 4) -> CommanderSession:
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        records = (
            self.db.lookup("Sunlit Adept"),
            self.db.lookup("Village Watcher"),
            self.db.lookup("Arin of the Village"),
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        return session

    @staticmethod
    def add_card(
        session: CommanderSession,
        *,
        name: str,
        ref: str,
        owner: str,
        controller: str | None = None,
        zone: str = "battlefield",
        active_face: str | None = None,
    ) -> CardInstance:
        engine = session.engine
        record = engine.card_db.lookup(name)
        controller = controller or owner
        if active_face is None and zone == "battlefield" and record.faces:
            active_face = str(record.faces[0].get("name") or "") or None
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=controller,
            zone=zone,
            active_face=active_face,
            zone_timestamp=engine._next_zone_timestamp(),
            acquired_control_turn_count=-1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        zone_owner = controller if zone == "battlefield" else owner
        engine.state.players[zone_owner].zones[zone].append(card.object_id)
        return card

    @staticmethod
    def prepare_completed_turn(
        session: CommanderSession,
        *,
        sequence: int,
        active: str,
        spell_actors: tuple[str, ...] = (),
    ) -> None:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        engine.state.current_turn = TurnEntry(
            turn_id=f"fixture-turn-{sequence}",
            player=active,
            created_sequence=max(0, sequence - 1),
        )
        engine.state.active_player = active
        engine.state.turn_sequence = sequence
        engine.state.phase = "ending"
        engine.state.step = "cleanup"
        engine.state.turn_history = TurnHistory(
            turn_sequence=sequence,
            events=[
                TurnHistoryEvent(kind="spell_cast", actor=actor)
                for actor in spell_actors
            ],
        )

    @staticmethod
    def begin_next_turn(session: CommanderSession, player: str) -> None:
        engine = session.engine
        engine._begin_turn(
            TurnEntry(
                turn_id=f"fixture-next-{engine.state.turn_sequence + 1}",
                player=player,
                created_sequence=engine.state.turn_sequence,
            )
        )

    @staticmethod
    def resolve_top(engine) -> None:
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    @staticmethod
    def pass_until_empty(session: CommanderSession, *, limit: int = 32) -> None:
        for _ in range(limit):
            if not session.state.stack and not session.state.pending_trigger_batches:
                return
            principals = session.pending_principals()
            if not principals:
                session.engine._grant_priority(session.state.active_player)
                principals = session.pending_principals()
            if not principals:
                raise AssertionError("Transformation resolution has no actor")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)
        raise AssertionError("Transformation resolution did not converge")

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_bound_keywords_must_be_on_opposite_correct_faces(self):
        record = self.db.lookup("Sunlit Adept")
        compiled = self.compile(record)
        self.assertEqual("exact", compiled.status)
        self.assertEqual([[DAYBOUND_TEMPLATE_ID], [NIGHTBOUND_TEMPLATE_ID]], [
            [node.template_id for node in face.nodes if node.template_id in
             (DAYBOUND_TEMPLATE_ID, NIGHTBOUND_TEMPLATE_ID)] for face in compiled.faces
        ])
        for front, back in (("Nightbound", "Daybound"), ("Daybound", "Daybound"),
                            ("Daybound\nDaybound", "Nightbound")):
            with self.subTest(front=front, back=back):
                faces = tuple(dict(face, oracle_text=text)
                              for face, text in zip(record.faces, (front, back), strict=True))
                result = self.compile(replace(record, faces=faces))
                self.assertNotEqual("exact", result.status)
                self.assertTrue(result.material_residuals)

    def test_both_bound_faces_reject_ordinary_transform_instructions(self):
        session = self.session(112145)
        card = self.add_card(session, name="Sunlit Adept", owner="B", ref="bound")
        engine = session.engine
        engine.state.day_night = "day"
        identity = card.logical_object_id
        for before, designation, after in (
            ("Sunlit Adept", "night", "Moonlit Adept"),
            ("Moonlit Adept", "day", "Sunlit Adept"),
        ):
            with self.subTest(before=before):
                count = card.transform_count
                self.assertEqual(before, card.active_face)
                self.assertIsNone(transform_permanent(
                    engine, card, expected_transform_count=count, day_night_instruction=False))
                self.assertEqual((before, count), (card.active_face, card.transform_count))
                engine.state.day_night = designation
                synchronize_day_night(engine, reason="bound probe")
                synchronize_day_night(engine, reason="stability probe")
                self.assertEqual((after, count + 1, identity),
                                 (card.active_face, card.transform_count, card.logical_object_id))

    @staticmethod
    def bound_change(engine, original):
        programs = {p.provenance.get("template_id"): p for p in
                    engine.semantics.programs_for_oracle(original.oracle_id, active_zone="battlefield")}

        def change(target, template, operation):
            timestamp = engine._next_zone_timestamp()
            key = f"fixture:bound:{timestamp}"
            component = StaticComponentSpec(programs[template].key)
            commit_continuous_effect(engine.state, ContinuousEffect(
                effect_id=key, source_id=key, layer=Layer.ABILITY, sublayer="6", timestamp=timestamp,
                operations=(ContinuousOperation(operation, {"kind": "static_component",
                                                           "value": component.to_dict()}),),
                origin=ContinuousEffectOrigin.RESOLUTION, duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(ContinuousObjectIdentity(object_id=target.object_id,
                                                        logical_object_id=target.logical_object_id),),
            ))

        return change, programs

    def test_granted_bound_modes_follow_physical_orientation_and_expiry(self):
        session = self.session(119145)
        engine = session.engine
        donor = self.add_card(session, name="Sunlit Adept", ref="donor", owner="B")
        donor.phased_out = True
        grant, _ = self.bound_change(engine, donor)
        receiver = self.add_card(session, name="Village Watcher", ref="receiver", owner="A")
        front, back = [face["name"] for face in engine.card_record(receiver).faces]
        identity = receiver.logical_object_id
        for template, start, target, designation in (
            (DAYBOUND_TEMPLATE_ID, front, back, "night"),
            (NIGHTBOUND_TEMPLATE_ID, back, front, "day"),
        ):
            with self.subTest(template=template):
                self.assertEqual(start, receiver.active_face)
                count = receiver.transform_count
                grant(receiver, template, "add_ability_fragment")
                engine.state.day_night = designation
                self.assertIsNone(transform_permanent(
                    engine, receiver, expected_transform_count=count, day_night_instruction=False))
                self.assertEqual((designation, (receiver.ref,)), synchronize_day_night(engine, reason="grant"))
                self.assertEqual((target, count + 1, identity),
                                 (receiver.active_face, receiver.transform_count, receiver.logical_object_id))
                self.assertEqual((designation, ()), synchronize_day_night(engine, reason="wrong side"))
                self.assertIsNone(transform_permanent(
                    engine, receiver, expected_transform_count=count + 1, day_night_instruction=False))
                self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        self.assertIsNotNone(transform_permanent(
            engine, receiver, expected_transform_count=2, day_night_instruction=False))
        self.assertEqual((back, 3, identity),
                         (receiver.active_face, receiver.transform_count, receiver.logical_object_id))

    def test_transform_uses_physical_faces_while_copy_values_persist(self):
        session = self.session(119027)
        engine = session.engine
        source = self.add_card(session, name="Arcane Signet", ref="artifact", owner="A")
        card = self.add_card(session, name="Village Watcher", ref="physical", owner="B")
        reverse = engine.card_record(card).faces[1]["name"]
        values = engine._copyable_characteristics(source)
        from quorune.entry_copy import COPIABLE_ORACLE_FIELD, COPIABLE_FACE_FIELD
        values.update({COPIABLE_ORACLE_FIELD: source.oracle_id, COPIABLE_FACE_FIELD: "front"})
        card.annotations["copy_overrides"] = deepcopy(values)
        card.counters["charge"] = 3
        card.tapped = True
        identity = card.logical_object_id
        self.assertEqual("Arcane Signet", engine.display_name(card.object_id))
        changed = commit_transform_batch(engine, (card,), reason="turn the physical card",
            day_night_instruction=False, expected_transform_counts={card.object_id: 0})
        self.assertEqual([card.ref], [change.card_ref for change in changed])
        self.assertEqual((reverse, identity, True, 3),
                         (card.active_face, card.logical_object_id, card.tapped, card.counters["charge"]))
        self.assertEqual(values, card.annotations["copy_overrides"])
        self.assertEqual("Arcane Signet", engine.display_name(card.object_id))
        self.assertIsNone(transform_permanent(engine, card, expected_transform_count=0, day_night_instruction=False))
        del card.annotations["copy_overrides"]
        self.assertEqual(reverse, engine.display_name(card.object_id))
        self.assertEqual(identity, card.logical_object_id)

        # A copied front-face ability does not make a physical back face the front.
        donor = self.add_card(session, name="Sunlit Adept", ref="copy-donor", owner="D")
        card.annotations["copy_overrides"] = engine._copyable_characteristics(donor)
        donor.phased_out = True
        engine.state.day_night = "night"
        self.assertEqual(("night", ()), synchronize_day_night(engine, reason="physical back"))
        self.assertIsNone(transform_permanent(engine, card, expected_transform_count=1, day_night_instruction=False))
        self.assertEqual(reverse, card.active_face)
        donor.phased_out = False
        donor.active_face = "Moonlit Adept"
        card.annotations["copy_overrides"] = engine._copyable_characteristics(donor)
        donor.phased_out = True
        engine.state.day_night = "day"
        self.assertEqual(("day", (card.ref,)), synchronize_day_night(engine, reason="copied Nightbound"))
        self.assertEqual(("Village Watcher", 2, identity), (card.active_face, card.transform_count, card.logical_object_id))
        self.assertEqual("Moonlit Adept", engine.display_name(card.object_id))
        self.assertEqual(("day", ()), synchronize_day_night(engine, reason="no duplicate"))

    def test_transform_and_convert_keep_identity_and_do_not_publish_face_status_events(self):
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.transform_timestamp_model import TRANSFORM_EVENT
        session = self.session(119028)
        engine = session.engine
        card = self.add_card(session, name="Village Watcher", ref="change", owner="A")
        card.counters["charge"] = 2
        grant, _ = self.bound_change(engine, self.add_card(
            session, name="Sunlit Adept", ref="unused", owner="C", zone="hand"))
        identity = card.logical_object_id
        card.tapped = True
        events = []
        dispatch = engine._dispatch_semantic_event

        def observe(event, payload, **kwargs):
            events.append((event, payload.get("logical_object_id"), payload.get("conversion", False)))
            return dispatch(event, payload, **kwargs)

        for count, (conversion, expected) in enumerate(((False, "Village Ravager"), (True, "Village Watcher"))):
            with self.subTest(conversion=conversion), characteristic_read_frame(engine), \
                    mock.patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
                events.clear()
                self.assertNotEqual(expected, engine.display_name(card.object_id))
                result, = commit_transform_batch(engine, (card,), reason="physical orientation",
                    day_night_instruction=False, expected_transform_counts={card.object_id: count},
                    conversion=conversion)
                self.assertEqual([(TRANSFORM_EVENT, identity, conversion)], events)
                self.assertEqual((expected, identity, 2, False),
                                 (engine.display_name(card.object_id), result.logical_object_id,
                                  card.counters["charge"], card.face_down))
                self.assertTrue(card.tapped)
        grant(card, DAYBOUND_TEMPLATE_ID, "add_ability_fragment")
        self.assertEqual((), commit_transform_batch(engine, (card,), reason="bound",
            day_night_instruction=False, expected_transform_counts={card.object_id: 2}, conversion=True))

    def test_bound_token_copy_uses_its_own_two_faces(self):
        from quorune.token_copy_faces import token_creation_copy_faces
        from quorune.defined_token_faces import defined_token_creation_identity
        session = self.session(119712)
        engine = session.engine
        original = self.add_card(session, name="Sunlit Adept", ref="sun", owner="A")
        values = token_creation_copy_faces(engine, original, engine._copyable_characteristics(original))
        physical = defined_token_creation_identity(values)
        self.assertTrue(physical)
        original.phased_out = True
        token = self.add_card(session, name="Arcane Signet", ref="two-faces", owner="B")
        token.is_token = True
        token.object_kind = "token"
        token.oracle_id = "custom-token:two-faces"
        token.active_face = "Sunlit Adept"
        token.annotations.update(physical, token_characteristics=deepcopy(values),
                                 copy_overrides=deepcopy(values), token_copy_value_version=1)
        identity = token.logical_object_id
        for count, (designation, face) in enumerate((("night", "Moonlit Adept"), ("day", "Sunlit Adept"))):
            engine.state.day_night = designation
            self.assertIsNone(transform_permanent(
                engine, token, expected_transform_count=count, day_night_instruction=False))
            self.assertEqual((designation, (token.ref,)), synchronize_day_night(engine, reason="token"))
            self.assertEqual((face, count + 1, identity),
                             (token.active_face, token.transform_count, token.logical_object_id))
            self.assertEqual((designation, ()), synchronize_day_night(engine, reason="repeat"))

    def test_current_grants_and_copies_establish_designations_without_transforming(self):
        session = self.session(118145)
        engine = session.engine
        original = self.add_card(session, name="Sunlit Adept", ref="donor", owner="A")
        carrier = self.add_card(session, name="Arcane Signet", ref="receiver", owner="B")
        change, programs = self.bound_change(engine, original)

        for face, template, expected in (("Sunlit Adept", DAYBOUND_TEMPLATE_ID, "day"),
                                         ("Moonlit Adept", NIGHTBOUND_TEMPLATE_ID, "night")):
            for source in ("grant", "copy"):
                with self.subTest(face=face, source=source):
                    original.active_face = face
                    original.phased_out = False
                    if source == "copy":
                        carrier.annotations["copy_overrides"] = engine._copyable_characteristics(original)
                    else:
                        change(carrier, template, "add_ability_fragment")
                    original.phased_out = True
                    carrier.phased_out = True
                    engine.state.day_night = None
                    self.assertEqual((None, ()), synchronize_day_night(engine, reason="phased out"))
                    carrier.phased_out = False
                    from quorune.day_night_model import DayNightError
                    trusted = engine.semantic_program_is_current_trusted
                    donor = programs[template]
                    self.assertTrue(trusted(donor))
                    with mock.patch.object(engine, "semantic_program_is_current_trusted",
                                           side_effect=lambda p: p.key != donor.key and trusted(p)):
                        with self.assertRaises(DayNightError):
                            synchronize_day_night(engine, reason="untrusted donor")
                    self.assertIsNone(engine.state.day_night)
                    self.assertEqual((expected, ()), synchronize_day_night(engine, reason="current ability"))
                    self.assertEqual((expected, ()), synchronize_day_night(engine, reason="stable"))
                    self.assertEqual((None, 0), (carrier.active_face, carrier.transform_count))
                    change(carrier, template, "remove_ability_fragment")
                    engine.state.day_night = None
                    self.assertEqual((None, ()), synchronize_day_night(engine, reason="lost ability"))
                    expire_end_of_turn_continuous_effects(engine.state)
                    restored = expected if source == "copy" else None
                    self.assertEqual((restored, ()), synchronize_day_night(engine, reason="expiry"))
                    carrier.annotations.pop("copy_overrides", None)

        original.phased_out = False
        original.active_face = "Moonlit Adept"
        engine.state.day_night = None
        change(carrier, DAYBOUND_TEMPLATE_ID, "add_ability_fragment")
        self.assertEqual(("day", (original.ref,)), synchronize_day_night(engine, reason="both players"))
        self.assertEqual("Sunlit Adept", original.active_face)
        self.assertEqual((None, 0), (carrier.active_face, carrier.transform_count))
        expire_end_of_turn_continuous_effects(engine.state)
        change(original, DAYBOUND_TEMPLATE_ID, "remove_ability_fragment")
        change(carrier, NIGHTBOUND_TEMPLATE_ID, "add_ability_fragment")
        engine.state.day_night = None
        self.assertEqual(("night", ()), synchronize_day_night(engine, reason="suppressed daybound"))

    def test_current_bound_faces_synchronize_as_one_batch(self):
        front, back = "Sunlit Adept", "Moonlit Adept"
        for seed, (prior, faces, target, affected) in enumerate([
            (None, (), None, ()),
            (None, (front,), "day", ()),
            (None, (back,), "night", ()),
            (None, (back, back), "night", ()),
            (None, (back, front, back), "day", (0, 2)),
            (None, (front, back, front), "day", (1,)),
            ("night", (front, back, front), "night", (0, 2)),
            ("day", (back, front, back), "day", (0, 2)),
        ], 14500):
            with self.subTest(prior=prior, faces=faces):
                session = self.session(seed)
                engine = session.engine
                engine.state.day_night = prior
                hidden = self.add_card(session, name=front, ref="off", owner="D", zone="hand")
                phased = self.add_card(session, name=front, ref="phased", owner="D")
                phased.phased_out = True
                cards = [self.add_card(session, name=front, ref=f"switch-{i}",
                                       owner="ABC"[i], active_face=face)
                         for i, face in enumerate(faces)]
                refs = [cards[i].ref for i in affected]
                expected = [front if target == "day" else back] * len(cards)
                observed = []
                waiting = []
                dispatch = engine._dispatch_semantic_event

                def observe(event, payload, **kwargs):
                    self.assertNotEqual(DAY_TOGGLE_EVENT, event)
                    if event == "permanent.transforms":
                        self.assertIs(waiting, kwargs["trigger_batch"])
                        self.assertEqual(target, engine.state.day_night)
                        self.assertEqual(expected, [card.active_face for card in cards])
                        observed.append(payload["card"])
                    return dispatch(event, payload, **kwargs)

                start = len(engine.state.events)
                with mock.patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
                    designation, changed = synchronize_day_night(
                        engine, reason="initial observation", trigger_batch=waiting)
                    self.assertEqual(target, designation)
                    self.assertCountEqual(refs, changed)
                    self.assertEqual((target, ()), synchronize_day_night(
                        engine, reason="repeat observation", trigger_batch=waiting))
                self.assertCountEqual(refs, observed)
                self.assertEqual(expected, [card.active_face for card in cards])
                self.assertEqual(front, phased.active_face)
                self.assertIsNone(hidden.active_face)
                codes = [event.code for event in engine.state.events[start:]
                         if event.code in {"game.day_night", "permanent.transform"}]
                self.assertEqual(["game.day_night"] * int(prior != target)
                                 + ["permanent.transform"] * len(refs), codes)

    def test_single_entry_establishes_day_before_public_state_observation(self):
        from quorune.rules import state_triggers
        session = self.session(117145)
        engine = session.engine
        card = self.add_card(session, name="Sunlit Adept", ref="single", owner="A", zone="hand")
        self.assertIsNone(engine.state.day_night)
        seen = []
        original = state_triggers.observe_public_state_triggers

        def observe(host, **kwargs):
            if card.zone == "battlefield":
                seen.append(host.state.day_night)
            return original(host, **kwargs)

        with mock.patch.object(state_triggers, "observe_public_state_triggers", side_effect=observe):
            engine.move_card(card.object_id, "battlefield", controller="A", semantic_events=True)
        self.assertTrue(seen)
        self.assertEqual(["day"] * len(seen), seen)
        self.assertEqual("day", engine.state.day_night)

    def _shared_untap_fixture(self, prior, actors, players=("A", "C")):
        from quorune.turn_history import roll_turn_history

        # Supply the shared-turn producer's snapshot at the consumer boundary.
        # Keep real spell events, journal rollover and the real transform owner.
        class SharedHistory(TurnHistory):
            pass

        session = self.session(117735)
        engine = session.engine
        self.prepare_completed_turn(session, sequence=10, active="A", spell_actors=actors)
        rolled = roll_turn_history(
            engine.state.turn_history, next_turn_sequence=11, previous_active_player="A",
        )
        history = SharedHistory(
            turn_sequence=rolled.turn_sequence,
            previous_turn_sequence=rolled.previous_turn_sequence,
            previous_active_player=rolled.previous_active_player,
            previous_spell_cast_counts=rolled.previous_spell_cast_counts,
        )
        history.previous_active_players = players
        engine.state.turn_history = history
        engine.state.turn_sequence = 11
        engine.state.active_player = "B"
        engine.state.day_night = prior
        bound = self.add_card(
            session, name="Sunlit Adept", ref="shared-bound", owner="D",
            active_face="Sunlit Adept" if prior == "day" else "Moonlit Adept",
        )
        return session, bound

    def _assert_shared_untap(self, prior, actors, expected):
        from quorune.day_night import apply_untap_day_night_transition

        traces = []
        for players in (("A", "C"), ("C", "A")):
            session, bound = self._shared_untap_fixture(prior, actors, players)
            engine = session.engine
            history = engine.state.turn_history
            before = dict(history.previous_spell_cast_counts)
            waiting = []
            start = len(engine.state.events)
            with mock.patch.object(engine, "_log", wraps=engine._log) as log:
                result = apply_untap_day_night_transition(engine, trigger_batch=waiting)
            changed = prior != expected
            self.assertEqual((expected, (bound.ref,) if changed else ()), result)
            self.assertEqual(expected, engine.state.day_night)
            self.assertEqual("Sunlit Adept" if expected == "day" else "Moonlit Adept",
                             bound.active_face)
            self.assertEqual(before, history.previous_spell_cast_counts)
            self.assertEqual(players, history.previous_active_players)
            events = [event.code for event in engine.state.events[start:]
                      if event.code in {"game.day_night", "permanent.transform"}]
            self.assertEqual(["game.day_night", "permanent.transform"] if changed else [], events)
            public = [call.args[3] for call in log.call_args_list
                      if call.args[1:2] == ("game.day_night",)]
            self.assertEqual([{
                "from": prior, "to": expected,
                "reason": "previous active team's spell counts at untap",
            }] if changed else [], public)
            traces.append((result, events, public, len(waiting)))
        self.assertEqual(traces[0], traces[1])

    def test_shared_day_uses_zero_casts_across_previous_active_team(self):
        for actors, expected in (
            ((), "night"), (("B", "D", "D"), "night"),
            (("C",), "day"), (("A", "D"), "day"),
        ):
            with self.subTest(actors=actors):
                self._assert_shared_untap("day", actors, expected)

    def test_shared_night_requires_two_casts_by_one_previous_teammate(self):
        for actors, expected in (
            (("C", "C"), "day"), (("A", "A", "A"), "day"),
            (("A", "C"), "night"), (("D", "D", "C"), "night"),
        ):
            with self.subTest(actors=actors):
                self._assert_shared_untap("night", actors, expected)

    def test_shared_untap_rejects_inconsistent_history_before_mutation(self):
        from quorune.day_night import apply_untap_day_night_transition
        from quorune.day_night_model import DayNightError

        session, bound = self._shared_untap_fixture("day", ())
        engine = session.engine
        history = engine.state.turn_history
        start = len(engine.state.events)
        waiting = []
        for players in ((), ("A", "A"), ("C", "D"), ("A", ""), ["A", "C"]):
            with self.subTest(players=players):
                history.previous_active_players = players
                with self.assertRaises(DayNightError):
                    apply_untap_day_night_transition(engine, trigger_batch=waiting)
                self.assertEqual("day", engine.state.day_night)
                self.assertEqual("Sunlit Adept", bound.active_face)
                self.assertEqual(start, len(engine.state.events))
                self.assertEqual([], waiting)
        history.previous_active_players = ("A", "C")
        history.previous_spell_cast_counts["C"] = False
        with self.assertRaises(DayNightError):
            apply_untap_day_night_transition(engine, trigger_batch=waiting)
        self.assertEqual(start, len(engine.state.events))
        history.previous_spell_cast_counts.clear()
        engine.state.turn_sequence += 1
        self.assertEqual(("day", ()), apply_untap_day_night_transition(engine, trigger_batch=waiting))
        self.assertEqual("Sunlit Adept", bound.active_face)
        self.assertEqual(start, len(engine.state.events))

    def test_giant_rollover_uses_fixed_pair_after_journal_round_trip(self):
        from quorune.day_night import apply_untap_day_night_transition

        for prior, actors, expected in (
            ("day", ("B", "D", "D"), "night"),
            ("day", ("C",), "day"),
            ("night", ("C", "C"), "day"),
            ("night", ("A", "C", "D", "D"), "night"),
        ):
            with self.subTest(prior=prior, actors=actors):
                session = self.session(117736)
                state = session.engine.state
                state.config = replace(
                    state.config, format_name="two_headed_giant",
                    giant_teams={"D": "y", "C": "x", "B": "y", "A": "x"},
                )
                self.prepare_completed_turn(session, sequence=10, active="A", spell_actors=actors)
                state.day_night = prior
                start = len(state.events)
                self.begin_next_turn(session, "B")
                self.assertEqual(expected, state.day_night)
                flips = [e.code for e in state.events[start:] if e.code == "game.day_night"]
                self.assertEqual(["game.day_night"] if prior != expected else [], flips)
                saved = state.turn_history.to_dict()
                state.turn_history = TurnHistory.from_dict(json.loads(json.dumps(saved)))
                self.assertEqual("A", state.turn_history.previous_active_player)
                state.day_night = prior
                result = apply_untap_day_night_transition(session.engine, trigger_batch=[])
                self.assertEqual((expected, ()), result)
                self.assertEqual(saved, state.turn_history.to_dict())

    def test_giant_rejects_inconsistent_pair_before_day_change(self):
        from quorune.day_night import apply_untap_day_night_transition
        from quorune.day_night_model import DayNightError

        session, bound = self._shared_untap_fixture("night", ("C", "C"))
        state = session.engine.state
        for teams in (
            {"A": "x", "B": "x", "C": "y", "D": "y"},
            {"A": "x", "B": "y", "C": "x"},
        ):
            with self.subTest(teams=teams):
                state.config = replace(state.config, format_name="two_headed_giant", giant_teams=teams)
                start = len(state.events)
                waiting = []
                with self.assertRaises(DayNightError):
                    apply_untap_day_night_transition(session.engine, trigger_batch=waiting)
                self.assertEqual(("night", "Moonlit Adept"), (state.day_night, bound.active_face))
                self.assertEqual(start, len(state.events))
                self.assertEqual([], waiting)

    def test_untap_designation_uses_only_previous_active_casts_after_phasing(self):
        from quorune import phasing, untap_step_coordination as untap
        session = self.session(117734)
        engine = session.engine
        seen = []
        def trace(label, original):
            def observe(*args, **kwargs):
                seen.append(label)
                return original(*args, **kwargs)
            return observe

        with mock.patch.object(phasing, "commit_untap_phasing", trace("phase", phasing.commit_untap_phasing)), \
                mock.patch.object(untap, "apply_untap_day_night_transition",
                                  trace("check", untap.apply_untap_day_night_transition)), \
                mock.patch.object(untap, "current_untap_step_plan", trace("plan", untap.current_untap_step_plan)):
            for sequence, (prior, actors, expected) in enumerate((
                (None, ("A", "A"), None), ("day", ("C", "C"), "night"),
                ("night", ("A", "B", "B"), "night"), ("night", ("A", "A"), "day"),
                ("day", ("A",), "day"), ("night", ("A", "A", "A"), "day"),
            ), 10):
                with self.subTest(prior=prior, actors=actors):
                    seen.clear()
                    engine.state.day_night = prior
                    self.prepare_completed_turn(session, sequence=sequence, active="A", spell_actors=actors)
                    self.begin_next_turn(session, "B")
                    self.assertEqual(expected, engine.state.day_night)
                    self.assertEqual(["phase", "check", "plan"], seen[:3])

    def test_designation_transitions_are_distinct_from_initial_or_repeated_assignment(self):
        from quorune.day_night import set_day_night_designation
        from quorune.day_night_model import DayNightError
        session = self.session(117732)
        engine = session.engine
        published = []
        self.assertIsNone(engine.state.day_night)
        original = engine.semantics.programs_for_event
        def subscriptions(event, *args, **kwargs):
            if event == DAY_TOGGLE_EVENT:
                return (object(),)
            return original(event, *args, **kwargs)

        def observe(event, payload, **kwargs):
            self.assertEqual(DAY_TOGGLE_EVENT, event)
            self.assertEqual(payload["to"], engine.state.day_night)
            published.append((payload["from"], payload["to"]))

        with mock.patch.object(engine.semantics, "programs_for_event", side_effect=subscriptions), \
                mock.patch.object(engine, "_dispatch_semantic_event", side_effect=observe):
            for target in ("night", "night", "day", "day", "night"):
                result = set_day_night_designation(engine, target, reason="explicit designation")
                self.assertEqual((target, ()), result)
                self.assertEqual(target, engine.state.day_night)
            self.assertEqual([("night", "day"), ("day", "night")], published)
            for invalid in (None, True, "dusk"):
                with self.assertRaises(DayNightError):
                    set_day_night_designation(engine, invalid, reason="invalid")
            self.assertEqual("night", engine.state.day_night)
            self.assertEqual(2, len(published))

    def test_neither_designation_skips_the_previous_spell_count_check(self):
        from quorune.day_night import apply_untap_day_night_transition
        session = self.session(117733)
        engine = session.engine
        self.assertIsNone(engine.state.day_night)
        with mock.patch("quorune.day_night.previous_turn_spell_cast_counts",
                        side_effect=AssertionError("No spell-count check while neither")):
            self.assertEqual((None, ()), apply_untap_day_night_transition(engine, trigger_batch=[]))
        self.assertIsNone(engine.state.day_night)

    def test_compiler_lowers_paired_daybound_and_legacy_transform_nodes(self):
        bound = self.compile(self.db.lookup("Sunlit Adept"))
        self.assertEqual("exact", bound.status)
        bound_nodes = [node for face in bound.faces for node in face.nodes]
        self.assertEqual(
            {DAYBOUND_TEMPLATE_ID, NIGHTBOUND_TEMPLATE_ID},
            {
                node.template_id
                for node in bound_nodes
                if node.template_id in {DAYBOUND_TEMPLATE_ID, NIGHTBOUND_TEMPLATE_ID}
            },
        )
        self.assertTrue(
            all(
                DAY_NIGHT_CAPABILITY_ID in node.capability_dependencies
                and "current_ability_fragment_required" in node.runtime_coverage
                for node in bound_nodes
                if node.template_id in {DAYBOUND_TEMPLATE_ID, NIGHTBOUND_TEMPLATE_ID}
            )
        )

        for name in ("Village Watcher", "Arin of the Village"):
            with self.subTest(name=name):
                compiled = self.compile(self.db.lookup(name))
                self.assertEqual("exact", compiled.status)
                nodes = [node for face in compiled.faces for node in face.nodes]
                transforms = [
                    node
                    for node in nodes
                    if node.template_id
                    in {
                        "previous-turn-no-spells-self-transform-v1",
                        "previous-turn-player-two-spells-self-transform-v1",
                    }
                ]
                self.assertEqual(2, len(transforms))
                for node in transforms:
                    self.assertEqual("step.begin", node.event)
                    self.assertEqual(
                        SPELL_HISTORY_TRANSFORM_CAPABILITY_ID,
                        node.capability_dependencies[0],
                    )
                    self.assertIn(
                        SPELL_HISTORY_TRANSFORM_COVERAGE,
                        node.runtime_coverage,
                    )
                    self.assertEqual(
                        {
                            "op": "transform",
                            "card": "$source.zone_object",
                            "expected_transform_count": "$source.transform_count",
                        },
                        node.effects[0],
                    )

    def test_day_night_and_transform_grammar_exclusions_fail_closed(self):
        bound = self.db.lookup("Sunlit Adept")
        missing_back = replace(
            bound,
            faces=(
                deepcopy(bound.faces[0]),
                {
                    **deepcopy(bound.faces[1]),
                    "oracle_text": "Trample",
                },
            ),
        )
        modal = replace(bound, layout="modal_dfc")
        for record in (missing_back, modal):
            with self.subTest(record=record.layout):
                compiled = self.compile(record)
                self.assertNotEqual("exact", compiled.status)
                self.assertTrue(compiled.material_residuals)

        legacy = self.db.lookup("Village Watcher")
        malformed = replace(
            legacy,
            faces=(
                {
                    **deepcopy(legacy.faces[0]),
                    "oracle_text": (
                        "At the beginning of your upkeep, if no spells were "
                        "cast last turn, transform this creature."
                    ),
                },
                {
                    **deepcopy(legacy.faces[1]),
                    "oracle_text": (
                        "At the beginning of each upkeep, if a player cast "
                        "three or more spells last turn, convert this creature."
                    ),
                },
            ),
        )
        self.assertNotEqual("exact", self.compile(malformed).status)

        session = self.session(73101)
        engine = session.engine
        ordinary = self.add_card(
            session,
            name="Arcane Signet",
            ref="ordinary",
            owner="A",
        )
        copied = self.add_card(
            session,
            name="Village Watcher",
            ref="copied",
            owner="A",
        )
        copied.annotations["copied_from"] = "fixture"
        face_down = self.add_card(
            session,
            name="Village Watcher",
            ref="face-down",
            owner="A",
        )
        face_down.face_down = True
        phased = self.add_card(
            session,
            name="Village Watcher",
            ref="phased",
            owner="A",
        )
        phased.phased_out = True
        bound_card = self.add_card(
            session,
            name="Sunlit Adept",
            ref="bound",
            owner="A",
        )
        for card in (ordinary, copied, face_down, phased, bound_card):
            with self.subTest(card=card.ref):
                self.assertEqual(
                    (),
                    commit_transform_batch(
                        engine,
                        (card,),
                        reason="excluded transform fixture",
                        day_night_instruction=False,
                        expected_transform_counts={card.object_id: 0},
                    ),
                )

        history = {
            "schema_version": 1,
            "turn_sequence": 1,
            "events": [],
            "previous_turn": {
                "turn_sequence": 0,
                "active_player": "A",
                "spell_cast_counts": {"A": 0},
            },
        }
        malformed_histories = []
        for path, value in (
            (("turn_sequence",), "0"),
            (("active_player",), 7),
            (("spell_cast_counts", "A"), True),
            (("unexpected",), "field"),
        ):
            malformed_history = deepcopy(history)
            target = malformed_history["previous_turn"]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            malformed_histories.append(malformed_history)
        for malformed_history in malformed_histories:
            with self.subTest(previous_turn=malformed_history["previous_turn"]):
                with self.assertRaises(ValueError):
                    TurnHistory.from_dict(malformed_history)

        source = self.add_card(
            session,
            name="Village Watcher",
            ref="strict-transform-source",
            owner="A",
        )
        with self.assertRaises(PermanentTransformError):
            commit_transform_batch(
                engine,
                (source,),
                reason="missing transform snapshot fixture",
                day_night_instruction=False,
            )
        with self.assertRaises(PermanentTransformError):
            commit_transform_batch(
                engine,
                (source,),
                reason="extra transform snapshot fixture",
                day_night_instruction=False,
                expected_transform_counts={
                    source.object_id: 0,
                    "fixture:unrequested": 0,
                },
            )
        transform_effect = {
            "op": "transform",
            "card": source.ref,
            "expected_transform_count": 0,
            "_runtime_source": {
                "object_id": source.object_id,
                "logical_object_id": source.logical_object_id,
            },
        }
        self.assertIsNone(
            _apply_transform(
                engine,
                {
                    key: value
                    for key, value in transform_effect.items()
                    if key != "_runtime_source"
                },
                actor="A",
                operation="transform",
                reason="missing runtime source fixture",
            )
        )
        stale_effect = deepcopy(transform_effect)
        stale_effect["_runtime_source"]["logical_object_id"] = "stale-incarnation"
        self.assertIsNone(
            _apply_transform(
                engine,
                stale_effect,
                actor="A",
                operation="transform",
                reason="stale runtime source fixture",
            )
        )
        with self.assertRaises(GameRuleError):
            _apply_transform(
                engine,
                {**transform_effect, "unexpected": True},
                actor="A",
                operation="transform",
                reason="unknown transform field fixture",
            )
        self.assertEqual(
            source.ref,
            _apply_transform(
                engine,
                transform_effect,
                actor="A",
                operation="transform",
                reason="valid transform source fixture",
            ),
        )
        self.assertEqual("Village Ravager", source.active_face)

    def test_transform_capability_and_compiler_mutations_fail_closed(self):
        value = deepcopy(self.registry_value)
        capability = next(
            row
            for row in value["capabilities"]
            if row["id"] == "permanent.transform.face_change"
        )
        capability["status"] = "blocked"
        capability["blockers"] = ["focused mutation witness"]
        blocked = compile_oracle_card(
            self.db.lookup("Village Watcher"),
            capability_registry=CapabilityRegistry(value),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", blocked.status)

        def assert_compiles() -> None:
            compiled = self.compile(self.db.lookup("Village Watcher"))
            self.assertTrue(
                any(
                    node.template_id
                    == "previous-turn-no-spells-self-transform-v1"
                    for face in compiled.faces
                    for node in face.nodes
                )
            )

        assert_compiles()
        with mock.patch(
            "quorune.oracle_ir.previous_turn_transform_trigger_node",
            return_value=None,
        ):
            with self.assertRaises(AssertionError):
                assert_compiles()

    def test_day_night_entry_untap_and_shared_component_applicability(self):
        initial_night = self.session(73120)
        nightbound = self.add_card(
            initial_night,
            name="Sunlit Adept",
            ref="initial-nightbound",
            owner="A",
            active_face="Moonlit Adept",
        )
        designation, _ = synchronize_day_night(
            initial_night.engine,
            reason="initial Nightbound fixture",
        )
        self.assertEqual("night", designation)
        self.assertEqual("Moonlit Adept", nightbound.active_face)

        simultaneous = self.session(73121)
        daybound = self.add_card(
            simultaneous,
            name="Sunlit Adept",
            ref="initial-daybound",
            owner="A",
        )
        simultaneous_nightbound = self.add_card(
            simultaneous,
            name="Sunlit Adept",
            ref="simultaneous-nightbound",
            owner="B",
            active_face="Moonlit Adept",
        )
        designation, _ = synchronize_day_night(
            simultaneous.engine,
            reason="simultaneous bound fixture",
        )
        self.assertEqual("day", designation)
        self.assertEqual("Sunlit Adept", daybound.active_face)
        self.assertEqual("Sunlit Adept", simultaneous_nightbound.active_face)

        session = self.session(73102)
        engine = session.engine
        direct = self.add_card(
            session,
            name="Sunlit Adept",
            ref="direct-bound",
            owner="B",
        )
        designation, _ = synchronize_day_night(
            engine,
            reason="initial bound fixture",
        )
        self.assertEqual("day", designation)

        entering = self.add_card(
            session,
            name="Sunlit Adept",
            ref="night-entry",
            owner="B",
            zone="hand",
        )
        engine.state.day_night = "night"
        engine.move_card(
            entering.object_id,
            "battlefield",
            controller="B",
            semantic_events=True,
        )
        self.assertEqual("Moonlit Adept", entering.active_face)
        self.assertEqual(4, engine._numeric_stat(entering.object_id, "power"))

        replacement_source = self.add_card(
            session,
            name="Arcane Signet",
            ref="night-entry-replacement-source",
            owner="A",
        )
        engine.semantics.put(
            SemanticProgram(
                key="fixture:night-entry-destination-replacement",
                label="Replace a Daybound battlefield entry",
                oracle_id=replacement_source.oracle_id,
                ability_id="static:front:night-entry-destination",
                active_zone="battlefield",
                event="zone.change",
                trust_level="provisional",
                handlers=[
                    {
                        "handler_id": "replacement.zone.destination.v1",
                        "schema_version": 1,
                        "event": "zone.change",
                        "condition": {
                            "destination": "battlefield",
                            "object_kind": "card",
                            "owner_relation": "opponent",
                        },
                        "destination": "exile",
                        "counters": {},
                    }
                ],
            )
        )
        redirected = self.add_card(
            session,
            name="Sunlit Adept",
            ref="redirected-night-entry",
            owner="B",
            zone="hand",
        )
        with mock.patch.object(
            type(engine),
            "semantic_program_is_current_trusted",
            return_value=True,
        ):
            engine.move_card(
                redirected.object_id,
                "battlefield",
                controller="B",
                semantic_events=True,
            )
        self.assertEqual("exile", redirected.zone)
        self.assertIsNone(redirected.active_face)

        direct.active_face = "Sunlit Adept"
        daybound_program = next(
            program
            for program in engine.semantics.programs_for_oracle(
                direct.oracle_id,
                active_zone="battlefield",
            )
            if program.provenance.get("template_id") == DAYBOUND_TEMPLATE_ID
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-daybound",
                source_id="fixture:remove-daybound",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(
                    ContinuousOperation(
                        "remove_ability_fragment",
                        {
                            "kind": "static_component",
                            "value": StaticComponentSpec(
                                daybound_program.key
                            ).to_dict(),
                        },
                    ),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=direct.object_id,
                        logical_object_id=direct.logical_object_id,
                    ),
                ),
            ),
        )
        synchronize_day_night(engine, reason="removed bound component")
        self.assertEqual("Sunlit Adept", direct.active_face)
        self.assertEqual(1, expire_end_of_turn_continuous_effects(engine.state))
        synchronize_day_night(engine, reason="restored bound component")
        self.assertEqual("Moonlit Adept", direct.active_face)

        direct.tapped = True
        self.prepare_completed_turn(
            session,
            sequence=4,
            active="A",
            spell_actors=("B",),
        )
        engine.state.day_night = "day"
        direct.active_face = "Sunlit Adept"
        self.begin_next_turn(session, "B")
        self.assertEqual("night", engine.state.day_night)
        self.assertEqual("Moonlit Adept", direct.active_face)
        self.assertFalse(direct.tapped)
        codes = [event.code for event in engine.state.events]
        self.assertLess(
            max(index for index, code in enumerate(codes) if code == "game.day_night"),
            max(index for index, code in enumerate(codes) if code == "permanent.untap"),
        )

        self.prepare_completed_turn(
            session,
            sequence=5,
            active="B",
            spell_actors=("B", "B", "C"),
        )
        engine.change_control(
            direct.object_id,
            "C",
            reason="untap ordering fixture",
        )
        direct.tapped = True
        self.begin_next_turn(session, "C")
        self.assertEqual("day", engine.state.day_night)
        self.assertEqual("Sunlit Adept", direct.active_face)
        self.assertFalse(direct.tapped)

    def _legacy_trigger_session(self, seed: int, ref: str):
        session = self.session(seed)
        source = self.add_card(
            session,
            name="Village Watcher",
            ref=ref,
            owner="A",
        )
        self.prepare_completed_turn(
            session,
            sequence=1,
            active="A",
        )
        self.begin_next_turn(session, "B")
        self.assertEqual(1, len(session.state.stack))
        return session, source

    def test_legacy_transform_intervening_identity_and_transform_count(self):
        session, source = self._legacy_trigger_session(73103, "stale-transform")
        engine = session.engine
        self.assertEqual(
            1,
            len(
                commit_transform_batch(
                    engine,
                    (source,),
                    reason="intervening transform fixture",
                    day_night_instruction=False,
                    expected_transform_counts={source.object_id: 0},
                )
            ),
        )
        self.assertEqual("Village Ravager", source.active_face)
        self.resolve_top(engine)
        self.assertEqual("Village Ravager", source.active_face)
        self.assertEqual(1, source.transform_count)

        absent, absent_source = self._legacy_trigger_session(
            73104,
            "absent-transform",
        )
        absent.engine.move_card(
            absent_source.object_id,
            "graveyard",
            semantic_events=True,
        )
        self.resolve_top(absent.engine)
        self.assertEqual("graveyard", absent_source.zone)

        returned, returned_source = self._legacy_trigger_session(
            73105,
            "returned-transform",
        )
        old_identity = returned_source.logical_object_id
        returned.engine.move_card(
            returned_source.object_id,
            "graveyard",
            semantic_events=True,
        )
        returned.engine.move_card(
            returned_source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        self.assertNotEqual(old_identity, returned_source.logical_object_id)
        self.resolve_top(returned.engine)
        self.assertEqual("Village Watcher", returned_source.active_face)
        self.assertEqual(0, returned_source.transform_count)

        night_session = self.session(73107)
        night_source = self.add_card(
            night_session,
            name="Village Watcher",
            ref="night-history",
            owner="A",
            active_face="Village Ravager",
        )
        self.prepare_completed_turn(
            night_session,
            sequence=1,
            active="A",
            spell_actors=("B", "B"),
        )
        self.begin_next_turn(night_session, "C")
        self.assertEqual(1, len(night_session.state.stack))
        self.resolve_top(night_session.engine)
        self.assertEqual("Village Watcher", night_source.active_face)

        split_session = self.session(73108)
        self.add_card(
            split_session,
            name="Village Watcher",
            ref="split-history",
            owner="A",
            active_face="Village Ravager",
        )
        self.prepare_completed_turn(
            split_session,
            sequence=1,
            active="A",
            spell_actors=("B", "C"),
        )
        self.begin_next_turn(split_session, "D")
        self.assertEqual([], split_session.state.stack)

    def test_simultaneous_transform_apnap_state_and_replay(self):
        session = self.session(73106)
        engine = session.engine
        bound_a = self.add_card(
            session,
            name="Sunlit Adept",
            ref="bound-a",
            owner="A",
        )
        bound_c = self.add_card(
            session,
            name="Sunlit Adept",
            ref="bound-c",
            owner="C",
        )
        legacy_a = self.add_card(
            session,
            name="Village Watcher",
            ref="legacy-a",
            owner="A",
        )
        legacy_c = self.add_card(
            session,
            name="Village Watcher",
            ref="legacy-c",
            owner="C",
        )
        aura = self.add_card(
            session,
            name="Lightning Greaves",
            ref="attached-aura",
            owner="A",
        )
        attach_objects(
            engine.state.cards,
            aura,
            bound_a,
            source_timestamp=engine._next_zone_timestamp(),
            players=engine.state.players,
        )
        bound_a.counters["+1/+1"] = 2
        bound_a.marked_damage = 1
        timestamp = bound_a.zone_timestamp
        identity = bound_a.logical_object_id

        self.prepare_completed_turn(
            session,
            sequence=1,
            active="A",
        )
        engine.state.day_night = "day"
        with mock.patch.object(
            engine,
            "_dispatch_semantic_event",
            wraps=engine._dispatch_semantic_event,
        ) as dispatch:
            self.begin_next_turn(session, "B")
        transform_events = [
            call
            for call in dispatch.call_args_list
            if call.args and call.args[0] == "permanent.transforms"
        ]
        self.assertEqual(2, len(transform_events))
        self.assertEqual("night", engine.state.day_night)
        self.assertEqual("Moonlit Adept", bound_a.active_face)
        self.assertEqual("Moonlit Adept", bound_c.active_face)
        self.assertEqual(identity, bound_a.logical_object_id)
        self.assertGreater(bound_a.zone_timestamp,timestamp)
        self.assertLess(bound_c.zone_timestamp,bound_a.zone_timestamp)
        self.assertEqual(2, bound_a.counters["+1/+1"])
        self.assertEqual(1, bound_a.marked_damage)
        self.assertEqual(aura.object_id, bound_a.attachments[0])
        self.assertEqual(bound_a.object_id, aura.attached_to)
        self.assertEqual(
            ["C", "A"],
            [item.controller for item in engine.state.stack],
        )
        self.assertEqual(
            {legacy_a.object_id, legacy_c.object_id},
            {item.source_object_id for item in engine.state.stack},
        )

        for seat in engine.seats:
            state = StateProjector(self.db, engine.state)._snapshot(
                f"pilot:{seat}"
            )
            self.assertEqual("night", state["game"]["day_night"])
            self.assertIn("Moonlit Adept", json.dumps(state))
            self.assertNotIn(bound_a.object_id, json.dumps(state))

        engine.pump()
        self.assertTrue(session.pending_principals())
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "spell-history-transform-record"
            session.save(directory)
            loaded = CommanderSession.load(self.db, directory)
            self.assertEqual("night", loaded.state.day_night)
            self.assertEqual(
                engine.state.turn_history.to_dict(),
                loaded.state.turn_history.to_dict(),
            )
            self.pass_until_empty(loaded)
            expected_hash = authoritative_state_hash(loaded.state)
            loaded.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash,replay["final_state_hash"])

    def test_simultaneous_transforms_ask_controller_to_order_own_timestamps_before_face_commit(self):
        session=self.session(73107);engine=session.engine
        first=self.add_card(session,name='Sunlit Adept',ref='timestamp-first',owner='A')
        second=self.add_card(session,name='Sunlit Adept',ref='timestamp-second',owner='A')
        before=(first.zone_timestamp,second.zone_timestamp)
        self.prepare_completed_turn(session,sequence=1,active='A')
        engine.state.day_night='day'
        self.begin_next_turn(session,'B')
        decision=engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual('permanent.timestamp_order',decision.kind)
        self.assertEqual(['A'],decision.actors)
        self.assertEqual(('Sunlit Adept','Sunlit Adept'),(first.active_face,second.active_face))
        self.assertEqual((0,0),(first.transform_count,second.transform_count))
        self.assertEqual(before,(first.zone_timestamp,second.zone_timestamp))
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        packet=session.packet('pilot:A',full=True)
        action=packet['decision']['legal_actions'][0]
        self.assertTrue(action['form']['fields'][0]['ordered'])
        self.assertNotIn('transform_timestamp_order',json.dumps(session.packet('pilot:B',full=True)))
        original_hash=authoritative_state_hash(engine.state)
        self.assertFalse(session.act('pilot:B',{'action_id':'order','cards':[first.ref,second.ref]}).ok)
        self.assertEqual(original_hash,authoritative_state_hash(engine.state))
        for refs in ([first.ref,first.ref],[first.ref],['unknown',second.ref]):
            self.assertFalse(session.act('pilot:A',{'action_id':'order','cards':refs}).ok)
            self.assertEqual(original_hash,authoritative_state_hash(engine.state))
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary)/'timestamp-order'
            session.save(directory);loaded=CommanderSession.load(self.db,directory)
            self.assertEqual(original_hash,authoritative_state_hash(loaded.state))
            accepted=loaded.act('pilot:A',{'action_id':'order','cards':[second.ref,first.ref]})
            self.assertTrue(accepted.ok,accepted.summary)
            current_first=loaded.state.cards[first.object_id];current_second=loaded.state.cards[second.object_id]
            self.assertEqual(('Moonlit Adept','Moonlit Adept'),(current_first.active_face,current_second.active_face))
            self.assertEqual((1,1),(current_first.transform_count,current_second.transform_count))
            self.assertLess(current_second.zone_timestamp,current_first.zone_timestamp)
            self.assertGreater(current_second.zone_timestamp,max(before))
            self.assertNotEqual('untap',loaded.state.step)
            expected=authoritative_state_hash(loaded.state);loaded.save(directory)
            result=replay_record(directory,self.db,verify=True)
            self.assertTrue(result['ok'],result)
            self.assertEqual(expected,result['final_state_hash'])

    def test_timestamp_groups_ask_in_apnap_order_and_expose_previous_public_orders(self):
        session=self.session(73108);engine=session.engine
        cards={ref:self.add_card(session,name='Sunlit Adept',ref=ref,owner=actor)
            for actor,ref in (('A','order-A1'),('A','order-A2'),('C','order-C1'),('C','order-C2'))}
        self.prepare_completed_turn(session,sequence=1,active='A');engine.state.day_night='day'
        self.begin_next_turn(session,'B')
        self.assertEqual(['C'],engine.state.pending_decision.actors)
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        self.assertTrue(session.act('pilot:C',{'action_id':'order','cards':['order-C2','order-C1']}).ok)
        self.assertEqual(['A'],engine.state.pending_decision.actors)
        self.assertTrue(all(card.transform_count==0 for card in cards.values()))
        previous=session.packet('pilot:A',full=True)['decision']['ctx']['previous_orders']
        self.assertEqual([{'controller':'C','cards':['order-C2','order-C1']}],previous)
        self.assertTrue(session.act('pilot:A',{'action_id':'order','cards':['order-A2','order-A1']}).ok)
        actual=[cards[ref].zone_timestamp for ref in ('order-C2','order-C1','order-A2','order-A1')]
        self.assertEqual(sorted(actual),actual);self.assertEqual(4,len(set(actual)))
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary)/'timestamp-groups';session.save(directory)
            result=replay_record(directory,self.db,verify=True)
            self.assertTrue(result['ok'],result)

    def test_timestamp_choice_resumes_state_actions_and_rebuilds_after_controller_departure(self):
        session=self.session(73109);engine=session.engine
        first=self.add_card(session,name='Sunlit Adept',ref='depart-first',owner='A')
        self.add_card(session,name='Sunlit Adept',ref='depart-second',owner='A')
        survivor=self.add_card(session,name='Sunlit Adept',ref='depart-survivor',owner='C')
        self.prepare_completed_turn(session,sequence=1,active='B');engine.state.day_night='night'
        self.assertTrue(engine._stabilize())
        self.assertEqual('permanent.timestamp_order',engine.state.pending_decision.kind)
        self.assertEqual(0,first.transform_count)
        with engine.transaction():engine._eliminate_players(['A'],reason='timestamp owner departure control')
        self.assertFalse(engine.state.players['A'].in_game)
        self.assertEqual('Moonlit Adept',engine.state.cards[survivor.object_id].active_face)
        self.assertEqual(1,engine.state.cards[survivor.object_id].transform_count)
        self.assertTrue(engine.state.pending_decision is None or 'A' not in engine.state.pending_decision.actors)

    def test_timestamp_order_resumes_general_stabilization_with_pending_load_and_replay(self):
        session=self.session(73110);engine=session.engine
        first=self.add_card(session,name='Sunlit Adept',ref='sba-order-first',owner='A')
        second=self.add_card(session,name='Sunlit Adept',ref='sba-order-second',owner='A')
        self.prepare_completed_turn(session,sequence=1,active='B');engine.state.day_night='night'
        self.assertTrue(engine._stabilize())
        self.assertEqual('stabilize',engine.state.pending_decision.continuation['transform_timestamp_order']['resume_kind'])
        session.initial_checkpoint=checkpoint_envelope(engine.state);session.commands.clear();session.decisions.clear()
        with tempfile.TemporaryDirectory() as temporary:
            directory=Path(temporary)/'timestamp-sba';session.save(directory)
            loaded=CommanderSession.load(self.db,directory)
            result=loaded.act('pilot:A',{'action_id':'order','cards':[second.ref,first.ref]})
            self.assertTrue(result.ok,result.summary)
            a=loaded.state.cards[first.object_id];b=loaded.state.cards[second.object_id]
            self.assertEqual((1,1),(a.transform_count,b.transform_count));self.assertLess(b.zone_timestamp,a.zone_timestamp)
            self.assertTrue(loaded.state.pending_decision is None or loaded.state.pending_decision.kind!='permanent.timestamp_order')
            expected=authoritative_state_hash(loaded.state);loaded.save(directory)
            replay=replay_record(directory,self.db,verify=True)
            self.assertTrue(replay['ok'],replay);self.assertEqual(expected,replay['final_state_hash'])


if __name__ == "__main__":
    unittest.main()
