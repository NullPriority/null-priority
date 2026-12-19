"""Direct contrasts for November CR card forms, using the existing native fixtures."""
from dataclasses import replace
import unittest

import test_activated_self_transform as transform
import test_morph_rules as morph
import test_omen_resolution as omen
import test_prototype_rules as prototype
import test_saga_counter_progression as saga
import test_station_symbol_native as station

from quorune.carddb_characteristics import base_card_characteristics
from quorune.continuous_effect_model import Layer
from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from quorune.continuous_effects import ContinuousOperation
from quorune.permanent_transform import commit_source_flip
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.rules.morph_actions import build_turn_face_up_offer
from quorune.rules.prototype import prototype_characteristic_values
from quorune.semantic_runtime.intents import FlipSourcePermanentIntent


class CardFormContrasts(unittest.TestCase):
    def fixture(self, base):
        class Isolated(base):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def test_spell_cannot_use_permanent_turn_up(self):
        f = self.fixture(morph.FixedManaMorphRuntimeTests)
        s = f.session(2150701, players=4)
        e = s.engine
        c = f.add_card(s, name="Lumithread Field", ref="MORPH215", zone="hand")
        e.state.players["B"].mana_pool.update({"W": 1, "C": 4})
        f.prepare_priority(s)
        s.initial_checkpoint = checkpoint_envelope(e.state)
        s.commands.clear()
        s.decisions.clear()
        result = s.act("pilot:B", {"action_id": "cast-morph:" + c.ref})
        self.assertTrue(result.ok, result.summary)
        current = e.state.cards[c.object_id]
        self.assertEqual(("stack", True, "B"), (current.zone, current.face_down, e.state.priority_player))
        command = {"action_id": "turn-face-up:" + current.ref}
        self.assertIsNone(build_turn_face_up_offer(e, "B", current))
        self.assertNotIn(command["action_id"],
                         [a["id"] for a in e._priority_action_hints("B")["actions"]])
        before = authoritative_state_hash(e.state)
        self.assertFalse(s.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(e.state))
        f.resolve_spell_with_passes(s, e.state.cards[c.object_id])
        current = e.state.cards[c.object_id]
        self.assertEqual(("battlefield", True), (current.zone, current.face_down))
        self.assertIsNone(build_turn_face_up_offer(e, "A", current))
        self.assertIsNotNone(build_turn_face_up_offer(e, "B", current))
        command = {"action_id": "turn-face-up:" + current.ref}
        before = authoritative_state_hash(e.state)
        self.assertFalse(s.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(e.state))
        result = s.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        current = e.state.cards[c.object_id]
        self.assertFalse(current.face_down)
        self.assertEqual("Enchantment", e._effective_card_data(current)["type_line"])

    def test_chapter_numerals_and_invalid_combinations(self):
        numerals = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
        for number, symbol in enumerate(numerals, start=1):
            parsed = saga.saga_chapter_line(symbol + " — Draw a card.")
            self.assertEqual((number,), parsed.chapters)
        for malformed in ("IIII", "VX", "III, III", "IV, I"):
            self.assertIsNone(saga.saga_chapter_line(malformed + " — Draw a card."))

    def test_jump_and_shared_chapters(self):
        f = self.fixture(saga.SagaCounterProgressionTests)
        e = f.session(2150702, players=4).engine
        record = f.register_ordinary_saga_chapters(e)
        c = f.add_saga(e, seat="A", ref="jump215", zone="battlefield",
                       oracle_id=record.oracle_id)
        effects = {}
        for before, after, expected in (
            (0, 0, []), (0, 1, [1]), (0, 2, [1, 2]), (0, 3, [1, 2, 3]),
            (1, 2, [2]), (1, 3, [2, 3]), (2, 3, [3]), (3, 3, []), (3, 4, []),
        ):
            c.counters["lore"] = after
            batch = []
            saga.dispatch_saga_chapters(e, c, previous_lore=before, trigger_batch=batch)
            programs = [e.semantics.get(item.semantic_key) for item in batch]
            self.assertCountEqual(["saga.chapter." + str(n) for n in expected],
                                  [p.event for p in programs])
            effects.update({p.event: p.effects for p in programs})
        self.assertTrue(effects["saga.chapter.2"])
        self.assertEqual(effects["saga.chapter.2"], effects["saga.chapter.3"])

    def test_ordinary_and_prototype_stack_and_battlefield(self):
        f = self.fixture(prototype.PrototypeRuntimeTests)
        for selected, expected in ((False, ("{7}", 7, [], "6", "4")),
                                   (True, ("{2}{R}", 3, ["R"], "3", "2"))):
            s = f.session(2150703 + int(selected))
            e = s.engine
            c = f.add(e, "Blitz Automaton", zone="hand")
            original = e._effective_card_data(c)
            self.assertEqual(("Blitz Automaton", "Artifact Creature — Construct"),
                             (original["name"], original["type_line"]))
            f.ready(s, c, {"C": 8, "R": 2})
            f.checkpoint(s)
            action = f.action(s, c, selected)
            result = s.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            for zone in ("stack", "battlefield"):
                if zone == "battlefield":
                    f.resolve(s)
                current = e.state.cards[c.object_id]
                self.assertEqual(zone, current.zone)
                data = e._effective_card_data(current)
                self.assertEqual(expected, tuple(data[k] for k in
                                 ("mana_cost", "mana_value", "colors", "power", "toughness")))
                for key in ("name", "type_line", "oracle_text", "keywords"):
                    self.assertEqual(original[key], data[key], key)
                if selected:
                    self.assertTrue(prototype_characteristic_values(current))
                    for other in ("hand", "library", "exile", "graveyard", "command"):
                        self.assertEqual({}, prototype_characteristic_values(replace(current, zone=other)))
                else:
                    self.assertEqual({}, prototype_characteristic_values(current))
            self.assertIn("haste", e._combat_keywords(current))
            f.replay(s, load=True)

    def test_omen_and_dragon_face_contrast(self):
        f = self.fixture(omen.OmenRuntimeTests)
        normal = ("Twinmaw Stormbrood", "Creature — Dragon", "{5}{W}", 6, ["W"], "5", "4")
        alternative = ("Charring Bite", "Sorcery — Omen", "{1}{R}", 2, ["R"], None, None)
        fields = ("name", "type_line", "mana_cost", "mana_value", "colors", "power", "toughness")
        for i, face in enumerate((normal, alternative)):
            s = f.session(2150705 + i)
            c = f.add(s.engine, f.name, zone="hand")
            bear = f.add(s.engine, "Grizzly Bears", seat="C")
            if i:
                other = f.add(s.engine, "Grizzly Bears", seat="D", ref="second-omen-target")
                copier = f.add(s.engine, "Reverberate", seat="B", zone="hand")
            f.prepare(s, mana={"C": 5, "W": 1} if not i else {"C": 1, "R": 1})
            if i:
                s.state.players["B"].mana_pool["R"] = 2
            f.checkpoint(s)

            def values(card):
                data = s.engine._effective_card_data(card)
                return tuple(data[k] for k in fields)

            record = s.engine.card_record(c)
            for zone in ("hand", "library", "graveyard", "battlefield", "command", "exile"):
                data = base_card_characteristics(replace(c, zone=zone), record)
                self.assertEqual(normal, tuple(data[k] for k in fields))
            self.assertEqual(normal, values(c))
            f.cast_face(s, c, face[0], [bear.ref] if i else [])
            current = s.state.cards[c.object_id]
            self.assertEqual("stack", current.zone)
            self.assertEqual(face, values(current))
            self.assertEqual(record.faces[i]["oracle_text"], s.engine._effective_card_data(current)["oracle_text"])
            original = s.state.stack[-1]
            if i:
                f.cast(s, "B", copier, [original.ref])
                self.assertEqual("semantic.choice", f.resolve(s).kind)
                result = s.act("pilot:B", {"action_id": "choose", "targets": [other.ref]})
                self.assertTrue(result.ok, result.summary)
                copied = s.state.stack[-1]
                self.assertEqual(("spell_copy", "Charring Bite"), (copied.kind, copied.chosen_face))
                self.assertEqual(alternative, values(s.state.cards[copied.card_object_id]))
                self.assertEqual(original.context[omen.OMEN_CONTEXT], copied.context[omen.OMEN_CONTEXT])
                f.resolve_top(s)
                self.assertEqual("graveyard", s.state.cards[other.object_id].zone)
                self.assertEqual("battlefield", s.state.cards[bear.object_id].zone)
            else:
                self.assertNotIn(omen.OMEN_CONTEXT, original.context)
            f.settle(s)
            resolved = s.state.cards[c.object_id]
            self.assertEqual("library" if i else "battlefield", resolved.zone)
            self.assertEqual(normal, values(resolved))
            self.assertEqual("graveyard" if i else "battlefield", s.state.cards[bear.object_id].zone)
            f.replay(s, load=True)

    def test_flip_zone_status_and_visibility(self):
        f = self.fixture(transform.TriggeredTransformRuntimeTests)
        s = f.session(2150707)
        e = s.engine
        c = f.add(e, "Faithful Squire // Kaiso, Memory of Loyalty")
        record = e.card_record(c)
        intent = FlipSourcePermanentIntent("A", c.object_id, c.logical_object_id, c.ref, "flip")
        effect = create_resolution_continuous_effect(
            e, source=ResolutionEffectSource(stack_ref="test:external-boost"),
            targets=(c,), layer=Layer.POWER_TOUGHNESS, sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", [2, 1]),),
        )
        self.assertIsNotNone(effect)
        for flipped in (False, True):
            if flipped:
                self.assertEqual(c.ref, commit_source_flip(e, intent))
                self.assertIsNone(commit_source_flip(e, intent))
            for zone in ("hand", "library", "graveyard", "exile", "command", "stack", "battlefield"):
                data = base_card_characteristics(replace(c, zone=zone), record)
                back = flipped and zone == "battlefield"
                expected = (("Kaiso, Memory of Loyalty", "Legendary Creature — Spirit", "3", "4")
                            if back else ("Faithful Squire", "Creature — Human Soldier", "2", "2"))
                self.assertEqual(expected, tuple(data[k] for k in
                                 ("name", "type_line", "power", "toughness")))
                self.assertEqual(record.faces[int(back)]["oracle_text"], data["oracle_text"])
                self.assertEqual(("{1}{W}{W}", ["W"]), (data["mana_cost"], data["colors"]))
            self.assertEqual((5, 5) if flipped else (4, 3), tuple(
                e._numeric_stat(c.object_id, key) for key in ("power", "toughness")))
            for tapped in (False, True):
                c.tapped = tapped
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D"):
                    obj = s.projector._obj(c, viewer)
                    self.assertEqual((int(flipped), int(tapped)),
                                     (obj.get("flip", 0), obj.get("tap", 0)))
        e.move_card(c.object_id, "hand", reason="Flip status departure")
        current = e.state.cards[c.object_id]
        self.assertNotEqual(intent.incarnation, current.logical_object_id)
        self.assertIsNone(commit_source_flip(e, intent))
        self.assertEqual("Faithful Squire", e._effective_card_data(current)["name"])

    def test_station_remains_available_after_animation(self):
        f = self.fixture(station.StationSymbolNativeTests)
        s = f.session(2230708)
        source = f.add(s.engine, "Lumen-Class Frigate")
        source.counters["charge"] = 12
        first = f.add(s.engine, "Grizzly Bears", ref="first-worker")
        second = f.add(s.engine, "Grizzly Bears", ref="second-worker")
        f.ready(s, {})
        for worker, charge in ((first, 12), (second, 15)):
            current = s.state.cards[source.object_id]
            self.assertIn("creature", s.engine._effective_card_data(current)["type_line"].casefold())
            self.assertEqual(charge, current.counters["charge"])
            self.assertFalse(s.state.cards[worker.object_id].tapped)
            f.station(s, source, worker, pending=True)
            self.assertEqual(charge, s.state.cards[source.object_id].counters["charge"])
            self.assertTrue(s.state.cards[worker.object_id].tapped)
            f.settle(s)
            self.assertEqual(charge + 3, s.state.cards[source.object_id].counters["charge"])
        f.private(s)
        f.replay(s, load=True)
