"""CR 613.7. Native batch ordering through attachment and component commitment."""
import unittest
from dataclasses import replace

from inherited_composition_fixture import InheritedNativeFixture
import test_announced_permanent_reveal as reveal
from quorune import continuous_effects as ce
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.entry_results import EntryCharacteristicAddition
from quorune.record import authoritative_state_hash
from quorune.zone_transitions import ZoneTransitionOwner


class NativeTimestampTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(reveal.AnnouncedPermanentRevealTests.setUpClass.__func__)

    def test_component_precedes_attachment_and_survives_retry(self):
        game = self.session(2876137)
        engine = game.engine
        target = self.add(engine, "Grizzly Bears", seat="B", ref="target-existing")
        body = self.add(engine, "Grizzly Bears", zone="graveyard", ref="animated-body")
        aura = self.add(engine, "Pacifism", zone="graveyard", ref="attaching-aura")
        addition = EntryCharacteristicAddition(ResolutionEffectSource("entry-source"), (), (), True, (4, 5))

        def resolve():
            ZoneTransitionOwner(engine).move_cards_simultaneously(
                [(aura.object_id, "battlefield"), (body.object_id, "battlefield")],
                reason="animated entry", aura_target_refs={aura.object_id: target.ref},
                timestamp_orders=(("A", (aura.ref, body.ref)),),
                entry_characteristic_additions={body.object_id: addition},
            )
            arrived = engine.state.cards[body.object_id]
            attached = engine.state.cards[aura.object_id]
            self.assertEqual(target.object_id, attached.attached_to)
            parts = [row for row in engine.state.continuous_effects if row.source_id == "entry-source"]
            self.assertEqual(2, len(parts))
            self.assertEqual({arrived.zone_timestamp + 1}, {row.timestamp for row in parts})
            setter, = (row for row in parts if row.sublayer == "7b")
            self.assertLess(setter.timestamp, attached.zone_timestamp)
            identity = ce.ContinuousObjectIdentity(arrived.object_id, arrived.logical_object_id)
            own = ce.ContinuousEffect(
                "own", arrived.object_id, ce.Layer.POWER_TOUGHNESS, "7b", arrived.zone_timestamp,
                (ce.ContinuousOperation("set_power_toughness", [3, 3]),),
                origin=ce.ContinuousEffectOrigin.STATIC_ABILITY,
                relation=ce.ContinuousEffectRelation.SOURCE_OBJECT, related_object=identity,
            )
            later = replace(own, effect_id="later", timestamp=engine._next_zone_timestamp(),
                            operations=(ce.ContinuousOperation("set_power_toughness", [7, 8]),))
            for effects, expected in (((own,), (3, 3)), ((setter, own), (4, 5)),
                                      ((later, setter, own), (7, 8))):
                result = ce.evaluate_continuous_effects(
                    ce.CharacteristicState("Grizzly Bears", power=2, toughness=2), effects,
                    context=dict(zone="battlefield", object_id=arrived.object_id,
                                 logical_object_id=arrived.logical_object_id),
                )
                self.assertEqual((result.base_power, result.base_toughness), expected)
            return arrived.zone_timestamp, setter.timestamp, attached.zone_timestamp, later.timestamp

        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(RuntimeError, "abort after setting"):
            with engine.transaction():
                first = resolve()
                raise RuntimeError("abort after setting")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual(first, resolve())

    def test_implicit_apnap_reserves_sticker_block_and_keeps_historical_batch(self):
        from quorune.rules.name_stickers import PLACEMENTS, placements
        from test_source_name_sticker import HOT_DOG_SLOT

        for version in (None, 1):
            game = self.session(2876138)
            engine = game.engine
            engine.state.entry_timestamp_version = version
            active, following = engine.apnap_order()[:2]
            a = self.add(engine, "Grizzly Bears", seat=active, zone="graveyard", ref="earlier")
            b = self.add(engine, "Grizzly Bears", seat=following, zone="graveyard", ref="later")
            a.annotations[PLACEMENTS] = [
                {"sticker": HOT_DOG_SLOT, "position": 0, "timestamp": engine._next_zone_timestamp()},
            ]
            ZoneTransitionOwner(engine).move_cards_simultaneously(
                [(b.object_id, "battlefield"), (a.object_id, "battlefield")], reason="return pair",
            )
            first, second = (engine.state.cards[row.object_id] for row in (a, b))
            sticker, = placements(first)
            self.assertEqual(first.zone_timestamp + 1, sticker.timestamp)
            self.assertEqual(first.zone_timestamp if version is None else sticker.timestamp + 1,
                             second.zone_timestamp)
