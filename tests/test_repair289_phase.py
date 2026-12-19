import test_spell_history_transformations as history
from quorune.permanent_transform import commit_transform_batch, set_transform_prohibition


class FaceChanges(history.SpellHistoryTransformationTests):
    def test_bound_faces_settle_before_batch_returns(self):
        for conversion, designation, start, end in (
            (False, "night", "Sunlit Adept", "Moonlit Adept"),
            (True, "day", "Moonlit Adept", "Sunlit Adept"),
        ):
            game = self.session(289145 + int(conversion))
            engine = game.engine
            game.state.day_night = designation
            source = self.add_card(game, name="Village Watcher", owner="A", ref="change")
            bound = self.add_card(game, name="Sunlit Adept", owner="B", ref="bound", active_face=start)
            blocked = self.add_card(game, name="Sunlit Adept", owner="C", ref="blocked", active_face=start)
            set_transform_prohibition(blocked, effect_id="stop", active=True)

            def change(count):
                return commit_transform_batch(
                    engine, (source,), reason="face change", day_night_instruction=False,
                    expected_transform_counts={source.object_id: count}, conversion=conversion,
                    trigger_batch=[],
                )

            self.assertEqual((), change(1))
            self.assertEqual(start, bound.active_face)
            result, = change(0)
            self.assertEqual(source.object_id, result.object_id)
            self.assertEqual((end, 1), (bound.active_face, bound.transform_count))
            self.assertEqual((start, 0), (blocked.active_face, blocked.transform_count))
            self.assertEqual((), change(0))
            self.assertEqual(1, bound.transform_count)
