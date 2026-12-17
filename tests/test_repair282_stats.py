from types import SimpleNamespace
from unittest import TestCase

from quorune.characteristic_evaluation import evaluate_card_characteristics, type_parts
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.characteristic_read_frames import characteristic_read_frame, release_characteristic_reads
from quorune.continuous_effects import ContinuousObjectIdentity as Identity
from tests import test_opponent_keyword_prohibition as denial
from tests.test_changeling_characteristics import changeling_base
from tests.test_object_domains import card
from tests.test_repair277_rules import edit


class Stats(TestCase):
    def test_board_order_tracks_visible_text(self):
        a, b = card("a", "battlefield"), card("b", "graveyard")
        plain = dict(name="Test", type_line="Creature", oracle_text="Plain")
        donor = changeling_base()

        class Host(CharacteristicEvaluationHostMixin):
            def _effective_card_evaluation(self, value, **options):
                return plain if value is a else donor

        host = Host()
        host.state = SimpleNamespace(cards={"a": a, "b": b}, continuous_effects=[])
        transfer = edit("transfer_text", dict(
            mode="full_text", recipient=Identity("a", a.logical_object_id).to_dict(),
            donor=Identity("b", b.logical_object_id).to_dict(),
        ))
        with characteristic_read_frame(host):
            for zone in ("graveyard", "hand", "graveyard"):
                with release_characteristic_reads(host):
                    b.zone = zone
                order = host._type_effect_order_for_recipients(a, plain, (transfer,), ignore_face_down=False)
                self.assertEqual("a:all-creature-types-definition" in order.effect_ids, zone == "graveyard")
                data = evaluate_card_characteristics(
                    a, plain, runtime_effects=[transfer], type_order=order,
                    text_subject_reader=host._visible_text_subjects,
                )
                self.assertEqual("elf" in type_parts(data["type_line"])[1], zone == "graveyard")

    def test_counter_and_resolving_grant(self):
        fixture = denial.OpponentKeywordProhibitionRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        harness = fixture()
        session = harness.session(28211311)
        engine = session.engine
        source = harness.add(engine, "Archetype of Imagination", ref="stats-deny")
        bodies = [harness.add(engine, "Generic Bound Body", seat="B", ref=f"stats-body-{i}")
                  for i in range(2)]
        bodies[0].counters["flying"] = 1
        leap = harness.add(engine, "Leap", zone="hand", ref="stats-leap")
        removal = harness.add(engine, "Doom Blade", zone="hand", ref="stats-remove")
        harness.prepare(session, mana={"U": 1, "B": 2})
        harness.checkpoint(session)

        def flying():
            return ["flying" in engine._combat_keywords(session.state.cards[c.object_id]) for c in bodies]

        hand = len(session.state.players["A"].zones["hand"])
        harness.cast(session, leap, (bodies[1].ref,))
        self.assertEqual(hand, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(flying(), [False, False])
        harness.cast(session, removal, (source.ref,))
        self.assertEqual(flying(), [True, False])
        harness.replay(session, load=True)
