from __future__ import annotations

"""B12-w6 behavioral witnesses for CR 707.9g, 701.27f, and 701.12h."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import _base_characteristic_state, type_parts
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectError,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effects import evaluate_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_copy import (
    COPIABLE_ORACLE_FIELD,
    LINKED_TRIGGER_EVENT_KIND,
    copy_linked_trigger_is_active,
    finalized_copy_event,
    restore_prepared_copy_entry,
    serialize_prepared_copy_entry,
    superseded_copy_occurrences,
)
from quorune.model import CardInstance
from quorune.permanent_transform import commit_transform_batch, set_transform_prohibition
from quorune.replacement.model import (
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementSelection,
)
from quorune.replacement.operations import CreateAffectedObjectCounter, SetField
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.text_box_exchange import (
    TEXT_BOX_EXCHANGE_RULE_REFERENCES,
    apply_text_box_exchange,
    build_text_box_exchange_effect,
    evaluate_text_box_exchange_pair,
    install_text_box_exchange,
)
from quorune.semantic_runtime.zone_preparation_results import prepared_from_zone_event
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


class NestedCopyLinkedTrigger7079gTests(unittest.TestCase):
    """CR 707.9g: a later copy effect suppresses triggers linked to the earlier copy."""

    def _copy_effect(
        self,
        effect_id: str,
        occurrence_id: str,
        *,
        form: str,
        values: dict,
        prior_form: str | None = None,
        with_counter: bool = True,
    ) -> ReplacementEffect:
        ops = [
            SetField("entry_copy", values),
            SetField("entry_copy_form", form),
        ]
        if with_counter:
            ops.append(CreateAffectedObjectCounter("+1/+1", 2, "A", occurrence_id))
        conditions = {"object_ref": {"eq": "obj-1"}}
        if prior_form is not None:
            conditions["entry_copy_form"] = {"eq": prior_form}
        return ReplacementEffect(
            effect_id=effect_id,
            source_id="src-copy",
            event_kind="zone.change",
            replacement_class=ReplacementClass.ENTERS_COPY,
            occurrence_id=occurrence_id,
            conditions=conditions,
            operations=tuple(ops),
        )

    def _nested_fixture(self):
        v1 = {COPIABLE_ORACLE_FIELD: "oracle-clone", "name": "Clone", "type_line": "Creature"}
        v2 = {COPIABLE_ORACLE_FIELD: "oracle-bear", "name": "Bear", "type_line": "Creature"}
        first = self._copy_effect("eff-first", "occ-1", form="clone", values=v1)
        second = self._copy_effect("eff-second", "occ-2", form="bear", values=v2, prior_form="clone")
        superseded_counter = ReplaceableEvent(
            "c1", "counter.place", "A", {"source": "occ-1", "counter": "+1/+1", "amount": 2},
        )
        kept_counter = ReplaceableEvent(
            "c2", "counter.place", "A", {"source": "occ-2", "counter": "+1/+1", "amount": 2},
        )
        superseded_trigger = ReplaceableEvent(
            "t1", LINKED_TRIGGER_EVENT_KIND, "A", {"source": "occ-1", "trigger": "on_copy_1"},
        )
        kept_trigger = ReplaceableEvent(
            "t2", LINKED_TRIGGER_EVENT_KIND, "A", {"source": "occ-2", "trigger": "on_copy_2"},
        )
        ambient_trigger = ReplaceableEvent(
            "t3", LINKED_TRIGGER_EVENT_KIND, "A", {"source": "ambient-source", "trigger": "etb_other"},
        )
        event = ReplaceableEvent(
            "ev-1",
            "zone.change",
            "A",
            {
                "object_ref": "obj-1",
                "logical_object_id": "obj-1@1",
                "destination": "battlefield",
                "tapped": False,
                "entry_life_payment": 0,
                "entry_copy": v2,
                "entry_copy_form": "bear",
            },
            children=(
                superseded_counter,
                kept_counter,
                superseded_trigger,
                kept_trigger,
                ambient_trigger,
            ),
        )
        journal = (
            ReplacementSelection("ev-1", (), "A", "eff-first"),
            ReplacementSelection("ev-1", (), "A", "eff-second"),
        )
        return (
            first,
            second,
            event,
            journal,
            (kept_counter, kept_trigger, ambient_trigger),
            superseded_trigger,
        )

    def test_nested_copy_suppresses_earlier_linked_trigger_and_counter(self):
        first, second, event, journal, expected_kept, _superseded_trigger = self._nested_fixture()
        self.assertEqual(frozenset({"occ-1"}), superseded_copy_occurrences(event, (first, second), journal))
        self.assertFalse(copy_linked_trigger_is_active(event, (first, second), journal, "occ-1"))
        self.assertTrue(copy_linked_trigger_is_active(event, (first, second), journal, "occ-2"))
        self.assertFalse(copy_linked_trigger_is_active(event, (first, second), journal, "occ-other"))

        finalized = finalized_copy_event(event, (first, second), journal)
        self.assertEqual(expected_kept, finalized.children)
        # Idempotent and does not mutate input event.
        self.assertIs(finalized, finalized_copy_event(finalized, (first, second), journal))
        self.assertEqual(5, len(event.children))

    def test_single_copy_and_declined_second_copy_keep_linked_trigger(self):
        v1 = {COPIABLE_ORACLE_FIELD: "oracle-clone", "name": "Clone", "type_line": "Creature"}
        v2 = {COPIABLE_ORACLE_FIELD: "oracle-bear", "name": "Bear", "type_line": "Creature"}
        first = self._copy_effect("eff-first", "occ-1", form="clone", values=v1, with_counter=False)
        second = self._copy_effect("eff-second", "occ-2", form="bear", values=v2, prior_form="clone", with_counter=False)
        trig = ReplaceableEvent("t1", LINKED_TRIGGER_EVENT_KIND, "A", {"source": "occ-1"})
        event = ReplaceableEvent(
            "ev-1",
            "zone.change",
            "A",
            {"object_ref": "obj-1", "entry_copy": v1, "entry_copy_form": "clone"},
            children=(trig,),
        )
        journal_single = (ReplacementSelection("ev-1", (), "A", "eff-first"),)
        self.assertEqual(frozenset(), superseded_copy_occurrences(event, (first, second), journal_single))
        self.assertTrue(copy_linked_trigger_is_active(event, (first, second), journal_single, "occ-1"))
        self.assertIs(event, finalized_copy_event(event, (first, second), journal_single))

        # Declining the second copy effect preserves the first copy's linked trigger.
        journal_declined = (
            ReplacementSelection("ev-1", (), "A", "eff-first"),
            ReplacementSelection("ev-1", (), "A", "decline:eff-second"),
        )
        self.assertEqual(frozenset(), superseded_copy_occurrences(event, (first, second), journal_declined))
        self.assertTrue(copy_linked_trigger_is_active(event, (first, second), journal_declined, "occ-1"))
        self.assertIs(event, finalized_copy_event(event, (first, second), journal_declined))

        # Non-copy replacement after first copy does not suppress it.
        other = ReplacementEffect(
            effect_id="eff-tap",
            source_id="src-tap",
            event_kind="zone.change",
            replacement_class=ReplacementClass.OTHER,
            operations=(SetField("tapped", True),),
        )
        journal_noncopy = (
            ReplacementSelection("ev-1", (), "A", "eff-first"),
            ReplacementSelection("ev-1", (), "A", "eff-tap"),
        )
        self.assertTrue(copy_linked_trigger_is_active(event, (first, other), journal_noncopy, "occ-1"))

    def test_empty_journal_and_invalid_occurrence_fail_closed(self):
        event = ReplaceableEvent("ev-1", "zone.change", "A", {"object_ref": "obj-1"})
        self.assertEqual(frozenset(), superseded_copy_occurrences(event, (), ()))
        self.assertFalse(copy_linked_trigger_is_active(event, (), (), "occ-1"))
        for bad in ("", None, 123):
            with self.assertRaises(ValueError):
                copy_linked_trigger_is_active(event, (), (), bad)

    def test_restore_prepared_copy_entry_rejects_superseded_linked_trigger(self):
        first, second, event, journal, _kept, superseded_trigger = self._nested_fixture()
        subject = ZoneChangeSubjectSnapshot(
            object_id="obj-1",
            logical_object_id="obj-1@1",
            object_ref="obj-1",
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id="front",
            object_types=("creature",),
            is_card_object=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
            requested_tapped=False,
            entry_pay_life=None,
        )
        prepared = prepared_from_zone_event(
            subject,
            event,
            state_revision=1,
            event_sequence=1,
            effects=(first, second),
            journal=journal,
        )
        self.assertNotIn(superseded_trigger, prepared.event.children)
        encoded = serialize_prepared_copy_entry(prepared)
        restored = restore_prepared_copy_entry(encoded, revision=2)
        self.assertEqual(prepared.event.children, restored.event.children)

        # Tampering the serialized event to re-inject the superseded linked trigger fails closed.
        encoded_tampered = dict(encoded)
        event_dict = dict(encoded["event"])
        event_dict["children"] = [*event_dict["children"], superseded_trigger.to_dict()]
        encoded_tampered["event"] = event_dict
        with self.assertRaises(ValueError):
            restore_prepared_copy_entry(encoded_tampered, revision=2)


class TransformsInto70127fRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    """CR 701.27f: runtime 'transforms into' triggers match both transform and convert."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b12w6-transform.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/activated-self-transform-cards.json",
                ROOT / "tests/fixtures/ability-label-composition-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B12w6 Transform",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _set_front_face(self, card: CardInstance) -> None:
        card.active_face = str(self.db.by_oracle_id(card.oracle_id).faces[0]["name"])

    def test_transforms_into_fires_for_both_transform_and_convert_and_skips_nonmatch(self):
        for conversion in (False, True):
            with self.subTest(conversion=conversion):
                session = self.session(70127600 + int(conversion))
                engine = session.engine
                cult = self.add(engine, "Cult of the Waxing Moon")
                subject = self.add(engine, "Monica Rambeau // Photon, Living Light")
                self._set_front_face(subject)
                self.assert_closed(session, cult)
                self.prepare(session)

                # Front (Human) -> Back (non-Human): triggers Cult of the Waxing Moon.
                pending_to_back = []
                res_back, = commit_transform_batch(
                    engine,
                    (subject,),
                    reason="b12w6-to-back",
                    conversion=conversion,
                    trigger_batch=pending_to_back,
                    expected_transform_counts={subject.object_id: 0},
                    day_night_instruction=False,
                )
                self.assertEqual("Photon, Living Light", res_back.current_face)
                self.assertEqual(1, sum(item.source_object_id == cult.object_id for item in pending_to_back))

                # Back (non-Human) -> Front (Human): does NOT trigger Cult of the Waxing Moon.
                pending_to_front = []
                res_front, = commit_transform_batch(
                    engine,
                    (subject,),
                    reason="b12w6-to-front",
                    conversion=conversion,
                    trigger_batch=pending_to_front,
                    expected_transform_counts={subject.object_id: 1},
                    day_night_instruction=False,
                )
                self.assertEqual("Monica Rambeau", res_front.current_face)
                self.assertEqual(0, sum(item.source_object_id == cult.object_id for item in pending_to_front))

    def test_prohibited_and_stale_transforms_do_not_trigger_and_batch_filters_per_object(self):
        session = self.session(70127610)
        engine = session.engine
        cult = self.add(engine, "Cult of the Waxing Moon")
        matching = self.add(engine, "Monica Rambeau // Photon, Living Light", ref="matching-dfc")
        nonmatching = self.add(engine, "Monica Rambeau // Photon, Living Light", ref="nonmatching-dfc")
        blocked = self.add(engine, "Monica Rambeau // Photon, Living Light", ref="blocked-dfc")
        self._set_front_face(matching)
        self._set_front_face(nonmatching)
        # Put nonmatching on its non-Human back face so transforming returns it to Human.
        nonmatching.active_face = str(self.db.by_oracle_id(nonmatching.oracle_id).faces[1]["name"])
        self._set_front_face(blocked)
        set_transform_prohibition(blocked, effect_id="b12w6-lock", active=True)
        self.assert_closed(session, cult)
        self.prepare(session)

        # Stale expected count is a no-op with zero triggers.
        stale_pending = []
        self.assertEqual(
            (),
            commit_transform_batch(
                engine,
                (matching,),
                reason="stale",
                conversion=True,
                trigger_batch=stale_pending,
                expected_transform_counts={matching.object_id: 5},
                day_night_instruction=False,
            ),
        )
        self.assertEqual([], stale_pending)

        # Disable interactive timestamp ordering for direct simultaneous batch test
        # (both matching and nonmatching are controlled by seat A).
        session.state.transform_timestamp_version = None
        batch_pending = []
        results = commit_transform_batch(
            engine,
            (matching, nonmatching, blocked),
            reason="simultaneous-70127f",
            conversion=False,
            trigger_batch=batch_pending,
            expected_transform_counts={
                matching.object_id: 0,
                nonmatching.object_id: 0,
                blocked.object_id: 0,
            },
            day_night_instruction=False,
        )
        self.assertEqual({matching.object_id, nonmatching.object_id}, {r.object_id for r in results})
        self.assertEqual("Monica Rambeau", blocked.active_face)
        self.assertEqual(1, sum(item.source_object_id == cult.object_id for item in batch_pending))

    def test_post_transform_continuous_subtype_override_governs_trigger_and_legacy_omits(self):
        session = self.session(70127620)
        engine = session.engine
        cult = self.add(engine, "Cult of the Waxing Moon")
        subject = self.add(engine, "Monica Rambeau // Photon, Living Light")
        self._set_front_face(subject)
        self.assert_closed(session, cult)
        self.prepare(session)

        # Layer 4 continuous effect turns the transformed permanent into a Human immediately.
        make_human = ContinuousEffect(
            effect_id="b12w6-make-human",
            source_id="src-humanizer",
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=10,
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity(subject.object_id, subject.logical_object_id),),
            operations=(ContinuousOperation(op="add_types", value=["human"], field="subtypes"),),
        )
        session.state.continuous_effects.append(make_human)
        pending = []
        commit_transform_batch(
            engine,
            (subject,),
            reason="overridden-convert",
            conversion=True,
            trigger_batch=pending,
            expected_transform_counts={subject.object_id: 0},
            day_night_instruction=False,
        )
        self.assertEqual("Photon, Living Light", subject.active_face)
        # Because effective post-transform subtypes include Human, Cult does NOT trigger.
        self.assertEqual(0, sum(item.source_object_id == cult.object_id for item in pending))

        # Legacy version omits post-transform characteristic fields cleanly.
        session.state.transform_event_characteristics_version = None
        seen = []
        orig = engine._dispatch_semantic_event
        def capture(ev, ctx, **kw):
            if ev == "permanent.transforms":
                seen.append(dict(ctx))
            return orig(ev, ctx, **kw)
        engine._dispatch_semantic_event = capture
        try:
            commit_transform_batch(
                engine,
                (subject,),
                reason="legacy",
                conversion=True,
                trigger_batch=[],
                expected_transform_counts={subject.object_id: 1},
                day_night_instruction=False,
            )
        finally:
            engine._dispatch_semantic_event = orig
        self.assertEqual(1, len(seen))
        self.assertTrue(seen[0]["conversion"])
        self.assertNotIn("transformed_name", seen[0])
        self.assertNotIn("subtypes", seen[0])

    def test_conversion_replay_preserves_state_and_trigger(self):
        from quorune.model import GameState
        from quorune.record import authoritative_state_hash

        session = self.session(70127630)
        engine = session.engine
        cult = self.add(engine, "Cult of the Waxing Moon")
        gargoyle = self.add(engine, "Thraben Gargoyle // Stonewing Antagonizer")
        self._set_front_face(gargoyle)
        self.assert_closed(session, cult)
        self.assert_closed(session, gargoyle)
        self.prepare(session, mana={"C": 6})
        self.checkpoint(session)

        # Live activated transform fires Cult's "transforms into a non-Human creature" trigger and replays identically.
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["legal_actions"]
        action, = [row for row in actions if row["id"].startswith(f"activate:{gargoyle.ref}:")]
        res = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("Stonewing Antagonizer", session.state.cards[gargoyle.object_id].active_face)
        replayed = self.replay(session, load=True)
        self.assertEqual(1, replayed.state.transform_event_characteristics_version)
        self.assertEqual("Stonewing Antagonizer", replayed.state.cards[gargoyle.object_id].active_face)

        # Direct conversion (CR 701.28) produces identical trigger semantics and serializes cleanly.
        subject = self.add(engine, "Monica Rambeau // Photon, Living Light")
        self._set_front_face(subject)
        pending = []
        commit_transform_batch(
            engine,
            (subject,),
            reason="replay-convert",
            conversion=True,
            trigger_batch=pending,
            expected_transform_counts={subject.object_id: 0},
            day_night_instruction=False,
        )
        self.assertEqual(1, sum(item.source_object_id == cult.object_id for item in pending))
        round_tripped = GameState.from_dict(session.state.to_dict())
        self.assertEqual(authoritative_state_hash(session.state), authoritative_state_hash(round_tripped))


class TextBoxExchange70112hTests(unittest.TestCase):
    """CR 701.12h: isolated Layer-3 text-box swap for Exchange of Words."""

    def _card(self, object_id: str, *, zcc: int = 1, zone: str = "battlefield", phased_out: bool = False):
        return CardInstance(
            object_id=object_id,
            ref=object_id.upper(),
            oracle_id=f"oracle-{object_id}",
            printed_name=object_id.title(),
            owner="A",
            controller="A",
            zone=zone,
            zone_change_counter=zcc,
            phased_out=phased_out,
        )

    def test_exchange_swaps_only_text_boxes_symmetrically_and_round_trips(self):
        self.assertIn("701.12h", TEXT_BOX_EXCHANGE_RULE_REFERENCES)
        a_card = self._card("alpha")
        b_card = self._card("beta")
        a_id = ContinuousObjectIdentity(a_card.object_id, a_card.logical_object_id)
        b_id = ContinuousObjectIdentity(b_card.object_id, b_card.logical_object_id)

        a_base = {
            "name": "Alpha Bear",
            "mana_cost": "{1}{G}",
            "mana_value": 2,
            "colors": ["G"],
            "type_line": "Creature — Bear",
            "power": "2",
            "toughness": "2",
            "oracle_text": "Flying",
            "keywords": ["Flying"],
        }
        from test_changeling_characteristics import CHANGELING_FRAGMENT
        b_base = {
            "name": "Beta Elf",
            "mana_cost": "{U}",
            "mana_value": 1,
            "colors": ["U"],
            "type_line": "Creature — Elf Wizard",
            "power": "1",
            "toughness": "3",
            "oracle_text": "Vigilance\nChangeling",
            "executable_oracle_text": "Vigilance\nChangeling",
            "keywords": ["Vigilance", "Changeling"],
            "ability_fragments": [CHANGELING_FRAGMENT],
        }

        effect = build_text_box_exchange_effect(
            effect_id="exchange-of-words-1",
            source_id="eow",
            timestamp=7,
            first=a_id,
            second=b_id,
        )
        self.assertEqual(Layer.TEXT, effect.layer)
        self.assertEqual("3", effect.sublayer)
        replayed_effect = ContinuousEffect.from_dict(effect.to_dict())
        self.assertEqual(effect.to_dict(), replayed_effect.to_dict())

        a_out, b_out = evaluate_text_box_exchange_pair(a_card, a_base, b_card, b_base, replayed_effect)
        # Text boxes swapped.
        self.assertEqual("Vigilance\nChangeling", a_out["oracle_text"])
        self.assertEqual("Flying", b_out["oracle_text"])
        self.assertIn("elf", type_parts(a_out["type_line"])[1])
        self.assertNotIn("dragon", type_parts(b_out["type_line"])[1])
        # Non-text characteristics preserved!
        self.assertEqual(("Alpha Bear", "{1}{G}", ["G"], "2", "2"), (a_out["name"], a_out["mana_cost"], a_out["colors"], a_out["power"], a_out["toughness"]))
        self.assertEqual(("Beta Elf", "{U}", ["U"], "1", "3"), (b_out["name"], b_out["mana_cost"], b_out["colors"], b_out["power"], b_out["toughness"]))

        # Invisible subjects result in no swap (all-or-nothing visibility guard).
        a_hidden, b_hidden = evaluate_text_box_exchange_pair(a_card, a_base, b_card, b_base, replayed_effect, visible=False)
        self.assertEqual("Flying", a_hidden["oracle_text"])
        self.assertEqual("Vigilance\nChangeling", b_hidden["oracle_text"])

        # Direct apply_text_box_exchange is symmetric and non-mutating.
        subjects = {a_id: _base_characteristic_state(a_card, a_base), b_id: _base_characteristic_state(b_card, b_base)}
        swapped = apply_text_box_exchange(subjects, a_id, b_id)
        self.assertEqual(swapped, apply_text_box_exchange(subjects, b_id, a_id))
        self.assertEqual("Flying", subjects[a_id].text)

    def test_self_exchange_stale_missing_and_noncreature_fail_closed(self):
        a_card = self._card("alpha")
        b_card = self._card("beta")
        c_card = self._card("gamma", zone="graveyard")
        d_card = self._card("delta", phased_out=True)
        a_id = ContinuousObjectIdentity(a_card.object_id, a_card.logical_object_id)
        b_id = ContinuousObjectIdentity(b_card.object_id, b_card.logical_object_id)
        stale_b = ContinuousObjectIdentity(b_card.object_id, "beta@99")
        c_id = ContinuousObjectIdentity(c_card.object_id, c_card.logical_object_id)
        d_id = ContinuousObjectIdentity(d_card.object_id, d_card.logical_object_id)

        with self.assertRaises(ContinuousEffectError):
            build_text_box_exchange_effect(effect_id="self", source_id="eow", timestamp=1, first=a_id, second=a_id)
        with self.assertRaises(ContinuousEffectError):
            apply_text_box_exchange({}, a_id, a_id)
        with self.assertRaises(ContinuousEffectError):
            build_text_box_exchange_effect(
                effect_id="bad-dur",
                source_id="eow",
                timestamp=1,
                first=a_id,
                second=b_id,
                duration=ContinuousEffectDuration.UNTIL_END_OF_GAME,
            )

        state = SimpleNamespace(
            cards={c.object_id: c for c in (a_card, b_card, c_card, d_card)},
            continuous_effects=[],
        )
        lines = {
            "alpha": "Creature — Bear",
            "beta": "Artifact",
            "gamma": "Creature — Elf",
            "delta": "Creature — Wolf",
        }
        # All-or-nothing no-op for stale, off-battlefield, phased-out, and non-creature.
        self.assertIsNone(install_text_box_exchange(state, effect_id="e1", source_id="eow", first=a_id, second=stale_b, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(state, effect_id="e2", source_id="eow", first=a_id, second=c_id, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(state, effect_id="e3", source_id="eow", first=a_id, second=d_id, timestamp=1, type_lines=lines))
        self.assertIsNone(install_text_box_exchange(state, effect_id="e4", source_id="eow", first=a_id, second=b_id, timestamp=1, type_lines=lines))
        self.assertEqual([], state.continuous_effects)

        # Valid pair installs cleanly; duplicate effect_id fails closed.
        lines["beta"] = "Creature — Wizard"
        installed = install_text_box_exchange(state, effect_id="e-ok", source_id="eow", first=a_id, second=b_id, timestamp=2, type_lines=lines)
        self.assertIsNotNone(installed)
        self.assertEqual([installed], state.continuous_effects)
        with self.assertRaises(ContinuousEffectError):
            install_text_box_exchange(state, effect_id="e-ok", source_id="eow", first=a_id, second=b_id, timestamp=3, type_lines=lines)

    def test_chained_text_box_exchanges_follow_timestamp_order(self):
        a = ContinuousObjectIdentity("a", "a@1")
        b = ContinuousObjectIdentity("b", "b@1")
        c = ContinuousObjectIdentity("c", "c@1")
        sa = _base_characteristic_state(self._card("a"), {"name": "A", "type_line": "Creature", "oracle_text": "TextA"})
        sb = _base_characteristic_state(self._card("b"), {"name": "B", "type_line": "Creature", "oracle_text": "TextB"})
        sc = _base_characteristic_state(self._card("c"), {"name": "C", "type_line": "Creature", "oracle_text": "TextC"})
        e1 = build_text_box_exchange_effect(effect_id="ex1", source_id="eow1", timestamp=1, first=a, second=b)
        e2 = build_text_box_exchange_effect(effect_id="ex2", source_id="eow2", timestamp=2, first=b, second=c)

        subjects = {a: sa, b: sb, c: sc}
        def reader(_mode, _rec, _don):
            return subjects

        from copy import deepcopy
        # Under e1 (ts=1): A<->B => A:TextB, B:TextA, C:TextC
        # Under e2 (ts=2): B<->C => A:TextB, B:TextC, C:TextA
        out_a = evaluate_continuous_effects(deepcopy(sa), (e1, e2), context={**a.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        out_b = evaluate_continuous_effects(deepcopy(sb), (e1, e2), context={**b.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        out_c = evaluate_continuous_effects(deepcopy(sc), (e1, e2), context={**c.to_dict(), "zone": "battlefield", "text_subject_reader": reader})
        self.assertEqual("TextB", out_a.characteristics["text"])
        self.assertEqual("TextC", out_b.characteristics["text"])
        self.assertEqual("TextA", out_c.characteristics["text"])
