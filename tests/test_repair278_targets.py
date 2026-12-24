from unittest import TestCase
from unittest.mock import patch

import test_repair276_target as prior
from quorune.errors import GameRuleError
from quorune.selection.copy_targets import TargetChange, copy_target_public_schema, prepare_copy_targets
from quorune.rules.target_announcements import TARGET_ANNOUNCEMENT_EVENT


class HistoryTests(TestCase):
    fixture = prior.TargetTests.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    make_session = fixture.make_session
    card = staticmethod(fixture.card)

    def test_repair278_targets_HistoryTests_history(self):
        host = self.make_session().engine
        card = self.card(host, "A", "Birds of Paradise")
        host.move_card(card.object_id, "battlefield", controller="A")
        ref = card.ref
        schema = {"groups": [{"id": "x", "count": 1, "creature": True}]}
        groups = {"x": [ref]}
        original = host._target_snapshot(ref)
        history = {ref: original}

        def offer():
            return copy_target_public_schema(host, "A", schema, (), [ref], groups, None,
                                             original_snapshots=history)

        def commit(policy):
            return prepare_copy_targets(
                host, actor="A", schema=schema, modes=(), source_ref=None,
                original_targets=[ref], original_groups=groups, original_snapshots=history,
                submitted=[{"ref": ref}], change=policy,
            )

        self.assertIn(ref, offer()["groups"][0]["legal_refs"])
        for invalid in ({"zone_change_counter": True}, {"stack_id": "alien"},
                        {"zone_change_counter": card.zone_change_counter + 1}, {"category": "player"}):
            history[ref] = {**original, **invalid}
            with self.assertRaisesRegex(GameRuleError, "contradicts"):
                offer()
            for policy in TargetChange:
                with self.assertRaisesRegex(GameRuleError, "contradicts"):
                    commit(policy)
        history[ref] = original
        host.move_card(card.object_id, "graveyard")
        host.move_card(card.object_id, "battlefield", controller="A")
        for policy in TargetChange:
            self.assertEqual((ref,), commit(policy).targets)


class AnnouncementTests(TestCase):
    support = prior.AuraTests.support
    setUpClass = classmethod(support.setUpClass.__func__)
    tearDownClass = classmethod(support.tearDownClass.__func__)
    make_session = support.make_session
    card = staticmethod(support.card)
    fixture = support.fixture

    def test_aura_events(self):
        session, spell, target, records = self.fixture()
        host = session.engine
        host.state.players["A"].mana_pool["U"] = 1
        cls = type(host)
        dispatch = cls._dispatch_semantic_event
        events = []

        def observe(engine, *args, **kwargs):
            if args and args[0] == TARGET_ANNOUNCEMENT_EVENT:
                events.append(args[1])
            return dispatch(engine, *args, **kwargs)

        with patch.object(cls, "_dispatch_semantic_event", observe):
            with records:
                host._cast("A", {"card": spell.ref, "targets": [target.ref],
                                 "pay": "manual", "payment": {"U": 1}})
            self.assertEqual(1, len(events))
            events.clear()
            prior.fixtures.AuraTests.test_shroud_blocks_cast_but_not_attachment(self)
            self.assertEqual([], events)
