"""CR 120.7 source selection across live and snapshot choice boundaries."""

from dataclasses import replace
import unittest
import unittest.mock

from damage_replacement_support import DamageReplacementPipelineBase

from quorune.object_query import ObjectQueryResult
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.context import SemanticChoiceContext, SnapshotSemanticChoiceQuery
from quorune.semantic_choices.damage_prevention import ChooseDamageSourceHandler
from quorune.semantic_choices.model import (
    SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame,
)


EFFECT = {
    "op": "choose_damage_source",
    "shield": {
        "op": "create_damage_prevention_shield",
        "source": "shield-spell",
        "subject": "B",
        "mode": "next_instance",
        "duration": "until_end_of_turn",
    },
}


def context(query):
    return SemanticChoiceContext(
        actor="B", stack_ref="STACK1", stack_controller="B",
        stack_label="Choose a source", source_ref="shield-spell", card_ref="shield-spell",
        semantic_program_id="fixture:prevention", semantic_program_version=1, query=query,
    )


def continuation(prepared):
    return SemanticChoiceContinuation(
        handler_id="choice.damage.choose-source.v1", handler_version=1, stack_ref="STACK1",
        effect=prepared.continuation_effect, remaining=(), destination="graveyard", note="",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="fixture:prevention", semantic_program_version=1,
            stack_object="STACK1", instruction_pointer=0, controller="B",
        ),
    )


def query_for(rows, refs):
    return SnapshotSemanticChoiceQuery(
        seat_order=("A", "B"), active_order=("A", "B"), object_rows=tuple(rows),
        materialized_damage_source_candidates=refs,
    )


class DamageSourceVisibilityTests(unittest.TestCase):
    @staticmethod
    def rows():
        def row(ref, zone, **kwargs):
            return ObjectQueryResult(
                "id-" + ref, ref, "private-face-" + ref, "A", "A", zone, **kwargs,
            )

        return (
            row("down-permanent", "battlefield", face_down=True, types=("creature",)),
            row("down-spell", "stack", face_down=True, types=("creature",)),
            row("down-command", "command", face_down=True),
            row("down-exile", "exile", face_down=True),
            row("down-hand", "hand", known_to_actor=False),
            row("unavailable", "battlefield", phased_out=True),
            row("unknown", "battlefield", known_to_actor=False),
            ObjectQueryResult("land-id", "land", "Plains", "A", "A", "battlefield", types=("land",)),
            ObjectQueryResult("public-id", "commander", "Commander", "A", "A", "command"),
            ObjectQueryResult("past-id", "past", "Former source", "A", "A", "graveyard"),
        )

    def test_legacy_and_complete_candidates_share_visibility_not_provenance(self):
        handler = ChooseDamageSourceHandler()
        rows = self.rows()
        baseline = ("commander", "down-permanent", "down-spell", "land")
        # A referred public object needs positive provenance. Injecting refs
        # cannot expose face-down command/exile cards or unknown identities.
        for refs, expected in (
            (None, baseline),
            (tuple(row.ref for row in rows), (*baseline, "past")),
            (("down-spell",), ("down-spell",)),
        ):
            with self.subTest(refs=refs):
                first = handler.prepare(EFFECT, context(query_for(rows, refs)))
                again = handler.prepare(EFFECT, context(query_for(reversed(rows), refs)))
                self.assertEqual(expected, first.request.choice.legal_refs)
                self.assertEqual(first.request.payload(), again.request.payload())
                payload = str(first.request.payload())
                self.assertNotIn("private-face-", payload)
                self.assertIn("Face-down spell", payload)
                self.assertNotIn("down-command", payload)
                self.assertNotIn("down-exile", payload)
                self.assertNotIn("down-hand", payload)
                if "down-permanent" in expected:
                    self.assertIn("Face-down permanent", payload)
                if "land" in expected:
                    self.assertIn("Plains", payload)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(EFFECT, context(query_for(rows, ())))

    def test_completion_rechecks_visibility_and_rejects_newly_offered_sources(self):
        handler = ChooseDamageSourceHandler()
        rows = self.rows()
        initial = query_for(rows, ("down-permanent", "land"))
        prepared = handler.prepare(EFFECT, context(initial))
        pending = continuation(prepared)
        completed = handler.complete(pending, {"source": "down-permanent"}, initial)
        shield, = completed.prepend_effects
        self.assertEqual("down-permanent", shield["chosen_source"])
        self.assertNotIn("private-face-", str(shield))
        for stale in (
            replace(rows[0], phased_out=True),
            replace(rows[0], known_to_actor=False),
            replace(rows[0], zone="command"),
        ):
            current = query_for((stale, *rows[1:]), ("down-permanent", "land"))
            with self.subTest(stale=stale), self.assertRaises(SemanticChoiceError):
                handler.complete(pending, {"source": "down-permanent"}, current)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, {"source": "land"}, query_for(rows, ("down-permanent",)))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, {"source": "commander"}, query_for(rows, ("commander",)))

    def test_qualified_source_uses_public_characteristics_only(self):
        handler = ChooseDamageSourceHandler()
        query = query_for(self.rows(), None)
        prepared = handler.prepare({**EFFECT, "required_types": ["creature"]}, context(query))
        self.assertEqual(("down-permanent", "down-spell"), prepared.request.choice.legal_refs)
        self.assertNotIn("private-face-", str(prepared.request.payload()))
        with self.assertRaises(SemanticChoiceError):
            handler.prepare({**EFFECT, "required_colors": ["G"]}, context(query))


class LiveDamageSourceTests(DamageReplacementPipelineBase):
    def test_face_down_permanent_and_command_diverge_without_name_disclosure(self):
        engine = self.session(12018013, players=4).engine
        card = self.add_permanent(engine, seat="A", name="Furnace of Rath", ref="public-object")
        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics

        card.face_down = True
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        before = authoritative_state_hash(engine.state)
        rows = engine._semantic_choice_object_rows("B", EFFECT)
        selected, = (row for row in rows if row.ref == card.ref)
        self.assertTrue(selected.face_down)
        self.assertEqual(("creature",), selected.types)
        self.assertEqual((), selected.colors)
        refs = engine._semantic_choice_damage_source_candidates("B", rows)
        self.assertIn(card.ref, refs)
        self.assertEqual(refs, engine._semantic_choice_damage_source_candidates("B", tuple(reversed(rows))))
        request = ChooseDamageSourceHandler().prepare(EFFECT, context(query_for(rows, refs))).request
        self.assertIn(card.ref, request.choice.legal_refs)
        self.assertNotIn(card.printed_name, str(request.payload()))
        self.assertNotIn(card.oracle_id, str(request.payload()))
        self.assertNotIn(card.object_id, str(request.payload()))
        for key, values in (("required_colors", ["R"]), ("required_types", ["enchantment"])):
            with self.subTest(key=key), self.assertRaises(SemanticChoiceError):
                ChooseDamageSourceHandler().prepare(
                    {**EFFECT, key: values}, context(query_for((selected,), (card.ref,))),
                )
        self.assertIn("Face-down permanent", str(request.payload()))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        command = replace(selected, zone="command")
        self.assertEqual((), engine._semantic_choice_damage_source_candidates("B", (command,)))
        # A projected command row cannot override a live battlefield object.
        self.assertEqual((), engine._semantic_choice_damage_source_candidates(
            "B", (replace(command, face_down=False),)))
        with unittest.mock.patch.object(card, "zone", "command"):
            self.assertEqual((), engine._semantic_choice_damage_source_candidates("B", (command,)))
            with unittest.mock.patch.object(card, "face_down", False):
                self.assertEqual((card.ref,), engine._semantic_choice_damage_source_candidates(
                    "B", (replace(command, face_down=False),)))

        for method in ("morph", "megamorph", "disguise", "cloak"):
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(method)
            self.assertEqual((card.ref,), engine._semantic_choice_damage_source_candidates("B", (selected,)))
        for mask in (None, {}, {"name": card.printed_name}, {**face_down_characteristics("morph"), "colors": ["R"]}):
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = mask
            self.assertNotIn(card.ref, engine._semantic_choice_damage_source_candidates("B", (selected,)))

    def test_face_down_choice_replays_without_exposing_identity_to_other_seats(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics
        from quorune.record import checkpoint_envelope, replay_record
        from test_prevention_immediate_sequencing import PreventionImmediateSequencingTests

        session = self.session(12018020, players=4)
        engine = session.engine
        engine.state.players["A"].life = 30
        hidden = self.add_permanent(engine, seat="B", name="Furnace of Rath", ref="visible-object")
        hidden.known_to = ["B"]
        hidden.revealed_to = []
        hidden.face_down = True
        hidden.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        # Use the existing compiled prevention spell and native command wire.
        fixture = PreventionImmediateSequencingTests()
        fixture.db = self.db
        _, item, program = fixture._stack_program(engine, "A")
        engine._begin_resolve_item(item, program.effects, program.destination, note="anonymous source")
        self.assertEqual(["pilot:A"], session.pending_principals())
        session.commands.clear()
        session.decisions.clear()
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = session.packet(principal, full=True)
            if principal == "pilot:A":
                self.assertIn(hidden.ref, str(packet["decision"]))
                self.assertIn("Face-down permanent", str(packet["decision"]))
            else:
                self.assertIsNone(packet.get("decision"))
            self.assertNotIn(hidden.printed_name, str(packet))
            self.assertNotIn(hidden.oracle_id, str(packet))
        before = authoritative_state_hash(engine.state)
        denied = fixture._choose_source(session, "not-an-offered-source")
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = fixture._choose_source(session, hidden.ref)
        self.assertTrue(accepted.ok, accepted.summary)
        shield, = engine.state.damage_prevention_shields
        self.assertEqual(hidden.logical_object_id, shield.chosen_source.logical_object_id)
        self.assertEqual(33, engine.state.players["A"].life)
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            packet = str(session.packet(principal, full=True))
            self.assertNotIn(hidden.printed_name, packet)
            self.assertNotIn(hidden.oracle_id, packet)
        with TemporaryDirectory() as folder:
            record = Path(folder) / "anonymous-source"
            session.save(record)
            replay = replay_record(record, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_only_public_references_keep_departed_objects_selectable(self):
        from quorune.model import DelayedTrigger, StackItem

        engine = self.session(12018021, players=4).engine
        departed = self.add_permanent(engine, seat="B", name="Mishra, Eminent One", ref="former")
        ignored = self.add_permanent(engine, seat="C", name="Daunting Defender", ref="unrelated")
        engine.move_card(departed.object_id, "graveyard", reason="departed source", log=False)
        engine.move_card(ignored.object_id, "graveyard", reason="unrelated departure", log=False)
        hidden = next(c for c in engine.state.cards.values() if c.zone == "hand" and c.owner == "D")

        def offer():
            query = engine._semantic_choice_query("B", effect=EFFECT)
            prepared = ChooseDamageSourceHandler().prepare(EFFECT, context(query))
            self.assertNotIn(ignored.ref, prepared.request.choice.legal_refs)
            self.assertNotIn(hidden.ref, str(prepared.request.payload()))
            self.assertNotIn(hidden.object_id, str(prepared.request.payload()))
            return query, prepared

        current = engine.state.cards[departed.object_id]
        entry = StackItem(
            stack_id="damage-ref", ref="pending-trigger", kind="triggered_ability",
            controller="A", label="Waiting", visibility=list(engine.seats),
            referred_object_ids=[current.object_id, hidden.object_id],
            context={"unrelated": ignored.object_id},
        )
        engine.state.stack.append(entry)
        before = authoritative_state_hash(engine.state)
        query, prepared = offer()
        self.assertIn(current.ref, prepared.request.choice.legal_refs)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        handler = ChooseDamageSourceHandler()
        pending = continuation(prepared)
        self.assertEqual(
            current.ref, handler.complete(pending, {"source": current.ref}, query).prepend_effects[0]["chosen_source"],
        )
        engine.state.stack.pop()
        no_reference, removed = offer()
        self.assertNotIn(current.ref, removed.request.choice.legal_refs)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(pending, {"source": current.ref}, no_reference)

        trigger = DelayedTrigger(
            trigger_id="watcher", ref="delayed-ref", controller="A", label="Waiting",
            source_object_id=None, event_kind="end_step", condition={}, stack_template={},
            referred_object_ids=[current.object_id, hidden.object_id],
        )
        engine.state.delayed_triggers.append(trigger)
        _, waiting = offer()
        self.assertIn(current.ref, waiting.request.choice.legal_refs)
        trigger.active = False
        _, expired = offer()
        self.assertNotIn(current.ref, expired.request.choice.legal_refs)

    def test_waiting_shield_and_redirection_retain_only_their_chosen_source(self):
        from quorune.damage_modifier_state import (
            DamageModifierDuration, DamagePreventionShield, DamageRedirectionEffect, DamageSubject,
            PreventionMode,
        )
        from quorune.damage_prevention_creation import pin_chosen_damage_source
        from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
        from quorune.object_query import ObjectQuerySpec

        engine = self.session(12018022).engine
        card = self.add_permanent(engine, seat="B", name="Furnace of Rath", ref="chosen")
        chosen = pin_chosen_damage_source(
            engine, source_ref=card.ref, controller="A",
            predicate=ObjectQuerySpec(zones=REPRESENTED_DAMAGE_SOURCE_ZONES, known_to_actor=True),
        )
        self.assertEqual(card.logical_object_id, chosen.logical_object_id)
        subject = DamageSubject("A", "player", "A")
        shared = dict(
            source_id="prevention-spell", controller="A", subject=subject, chosen_source=chosen,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN, created_turn_sequence=engine.state.turn_sequence,
        )
        shield = DamagePreventionShield(
            shield_id="watch", mode=PreventionMode.NEXT_INSTANCE, remaining=None, **shared,
        )
        redirection = DamageRedirectionEffect(
            redirection_id="move", destination=DamageSubject("B", "player", "B"), label="Redirect", **shared,
        )
        from dataclasses import replace

        engine.move_card(card.object_id, "graveyard", reason="former source", log=False)
        def current_rows():
            return tuple(obj for obj in engine._semantic_choice_object_rows("A", EFFECT)
                         if obj.object_id == card.object_id)

        def refs():
            return engine._semantic_choice_damage_source_candidates("A", current_rows())

        self.assertEqual((), current_rows())
        self.assertEqual((), refs())
        # CR 400.7: a shield bound to the prior battlefield incarnation must not
        # expose a new graveyard incarnation (see test_repair288_target.py).
        engine.state.damage_prevention_shields.append(shield)
        self.assertEqual((), current_rows())
        self.assertEqual((), refs())
        engine.state.damage_prevention_shields.clear()
        current_chosen = replace(
            chosen,
            logical_object_id=card.logical_object_id,
            zone=card.zone,
            identity_keys=(f"{card.logical_object_id}|{card.zone}",),
        )
        current_shield = replace(shield, chosen_source=current_chosen)
        current_redirection = replace(redirection, chosen_source=current_chosen)
        engine.state.damage_prevention_shields.append(current_shield)
        row, = current_rows()
        self.assertEqual("graveyard", row.zone)
        self.assertEqual(current_chosen.logical_object_id, row.logical_object_id)
        self.assertEqual((row.ref,), refs())
        engine.state.damage_redirections.append(current_redirection)
        self.assertEqual((row.ref,), refs())
        engine.state.damage_prevention_shields.clear()
        self.assertEqual((row.ref,), refs())
        engine.state.damage_redirections.clear()
        self.assertEqual((), refs())
