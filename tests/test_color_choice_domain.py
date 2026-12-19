"""November 2026 CR 105.1 and 105.4. Color choices exclude mana-only values."""

from copy import deepcopy
import json
import unittest

import test_chosen_color_mana as entry
import test_scoped_target_colors as scoped
from inherited_composition_fixture import InheritedNativeFixture

from quorune.all_colors import ALL_COLORS
from quorune.compiler.fixed_target_color import fixed_target_color_template
from quorune.entry_designations import EntryDesignationKind, validate_designation
from quorune.record import authoritative_state_hash
from quorune.resolution_characteristic_model import decode_fixed_target_color
from quorune.resolution_color_model import decode_resolution_color, targeted_color_choice, targeted_color_response
from quorune.rules.resolution_colors import target_color_choice_capabilities


# Independent expected order, symbols and names from CR 105.1 and 107.4.
EXPECTED = (("W", "White"), ("U", "Blue"), ("B", "Black"), ("R", "Red"), ("G", "Green"))
INVALID = ("C", "GENERIC", "1", "colorless", "multicolored", "WU", "artifact", "", "u")


class ColorChoiceDomainTests(unittest.TestCase):
    def test_five_colors_have_exact_labels_and_singleton_results(self):
        self.assertEqual(tuple("WUBRG"), ALL_COLORS)
        self.assertEqual(tuple("WUBRG"), EntryDesignationKind.COLOR.values)
        for duration in ("zone_object", "until_end_of_turn"):
            choice = targeted_color_choice(duration)
            self.assertEqual([{"id": symbol, "label": name} for symbol, name in EXPECTED], choice["options"])
            self.assertEqual(tuple("WUBRG"), tuple(choice["then_by_choice"]))
            for symbol, _ in EXPECTED:
                with self.subTest(duration=duration, symbol=symbol):
                    self.assertEqual(symbol, validate_designation(EntryDesignationKind.COLOR, symbol))
                    effect, = choice["then_by_choice"][symbol]
                    refs, colors, lifetime, mode = decode_resolution_color(effect)
                    self.assertEqual((("$target.0",), (symbol,), duration, "set"),
                                     (refs, colors, lifetime.value, mode))
                    resolved = {**effect, "card": "target-instance"}
                    self.assertEqual((("target-instance",), colors, lifetime, mode),
                                     decode_resolution_color(resolved, materialized=True))

    def test_fixed_colorless_remains_a_valid_operation_but_never_a_choice(self):
        _, (fixed,), _, _ = fixed_target_color_template("Target spell or permanent becomes colorless.")
        self.assertEqual(14, fixed["schema_version"])
        self.assertEqual((), decode_fixed_target_color(fixed)[1])
        for symbol, _ in EXPECTED:
            self.assertEqual((symbol,), decode_fixed_target_color({**fixed, "colors": [symbol]})[1])
        for value in INVALID:
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_fixed_target_color({**fixed, "colors": [value]})

    def test_single_legacy_option_and_choice_have_identical_closed_responses(self):
        for duration in ("zone_object", "until_end_of_turn"):
            saved = targeted_color_choice(duration)
            saved.update(player="D", _choice_actor="D", _legal_values=list("WUBRG"))
            for branch in saved["then_by_choice"].values():
                branch[0]["card"] = "announced"
            original = deepcopy(saved)
            for field in ("choice", "option"):
                for symbol, _ in EXPECTED:
                    self.assertEqual(symbol, targeted_color_response(
                        saved, {field: symbol}, controller="D", targets=("announced",)
                    ))
                for invalid in (*INVALID, None, False, ["R"], ["W", "B"], {"choice": "U"}):
                    with self.subTest(field=field, invalid=invalid), self.assertRaises(ValueError):
                        targeted_color_response(saved, {field: invalid}, controller="D", targets=("announced",))
            for targets in ((), ("other",), ("announced", "other"), (None,)):
                with self.subTest(targets=targets), self.assertRaises(ValueError):
                    targeted_color_response(saved, {"choice": "G"}, controller="D", targets=targets)
            self.assertEqual(original, saved)

    def test_invalid_colors_cannot_enter_as_designations_or_branched_choices(self):
        _, (choice,), schema, mechanics = fixed_target_color_template(
            "Target creature becomes the color of your choice until end of turn."
        )
        self.assertTrue(target_color_choice_capabilities(choice, schema, mechanics))
        for value in (*INVALID, None, True, ["U"], ["U", "B"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_designation(EntryDesignationKind.COLOR, value)
        for colors in ([], ["U", "B"], ["U", "U"], ["R"], *([value] for value in INVALID)):
            with self.subTest(colors=colors):
                altered = targeted_color_choice("until_end_of_turn")
                altered["then_by_choice"]["U"][0]["colors"] = colors
                self.assertFalse(target_color_choice_capabilities(altered, schema, mechanics))
                self.assertEqual(["U"], choice["then_by_choice"]["U"][0]["colors"])
        for value in INVALID:
            extra = targeted_color_choice("until_end_of_turn")
            extra["options"].append({"id": value, "label": value})
            extra["then_by_choice"][value] = extra["then_by_choice"]["U"]
            self.assertFalse(target_color_choice_capabilities(extra, schema, mechanics))


def assert_private_pending(case, game, private):
    for seat in "ABD":
        packet = game.packet("pilot:" + seat, full=True)
        case.assertNotIn(private.ref, json.dumps(packet))
        if seat != "A":
            decision = packet.get("decision") or {}
            case.assertNotIn("choose", [action["id"] for action in decision.get("legal_actions", ())])
            case.assertNotIn("then_by_choice", json.dumps(packet))


class TargetColorChoiceTests(InheritedNativeFixture, unittest.TestCase):
    # Reuse the native four-seat database and action helpers without inheriting its tests.
    setUpClass = classmethod(scoped.ScopedColorNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(scoped.ScopedColorNativeTests.tearDownClass.__func__)
    activate = scoped.ScopedColorNativeTests.activate
    colors = scoped.ScopedColorNativeTests.colors
    reject = scoped.ScopedColorNativeTests.reject

    def pending_color(self):
        game = self.session(105041)
        source = self.add(game.engine, "Tidal Visionary")
        source.acquired_control_turn_count = -1
        body = self.add(game.engine, "Grizzly Bears", seat="B")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-counter-105")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.activate(game, source, body.ref)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(list("WUBRG"), list(decision.continuation["effect"]["_legal_values"]))
        return game, body, private

    def test_ambiguous_response_and_tampered_continuations_do_not_record_a_choice(self):
        game, body, private = self.pending_color()
        command = {"action_id": "choose", "choice": "U"}
        self.reject(game, "A", {**command, "option": "R"})
        self.reject(game, "A", {**command, "choice": "", "option": "G"})
        self.reject(game, "A", {**command, "choice_schema": {"field": "choice", "legal_values": ["U"]}})
        original = deepcopy(game.state.pending_decision.continuation)
        for field, value in (
            ("_legal_values", list("WUBRGC")),
            ("_choice_actor", "C"),
            ("prompt", "Choose something."),
            ("options", original["effect"]["options"][:-1]),
        ):
            with self.subTest(field=field):
                forged = deepcopy(original)
                forged["effect"][field] = value
                game.state.pending_decision.continuation = forged
                self.reject(game, "A", command)
        for change in ({"card": "another-target"}, {"colors": []}, {"colors": ["R"]}, {"color_mode": "add"}):
            with self.subTest(change=change):
                forged = deepcopy(original)
                forged["effect"]["then_by_choice"]["U"][0].update(change)
                game.state.pending_decision.continuation = forged
                self.reject(game, "A", command)
        game.state.pending_decision.continuation = original
        self.assertFalse(any(event.code in {"semantic.option.chosen", "effect.color"} for event in game.state.events))
        self.assertEqual({"G"}, self.colors(game, body))
        assert_private_pending(self, game, private)

    def test_controller_chooses_once_per_color_after_replay_and_invalid_answers_roll_back(self):
        for symbol, _ in EXPECTED:
            with self.subTest(symbol=symbol):
                game, body, private = self.pending_color()
                assert_private_pending(self, game, private)
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "choice": symbol}
                self.reject(game, "B", command)
                for invalid in INVALID:
                    self.reject(game, "A", {**command, "choice": invalid})
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual({"G"}, self.colors(game, body))
                assert_private_pending(self, game, private)
                game = self.replay(game, load=True)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual({symbol}, self.colors(game, body))
                self.assertFalse(game.state.stack)
                chosen, applied = [event for event in game.state.events
                                   if event.code in {"semantic.option.chosen", "effect.color"}]
                self.assertEqual(("semantic.option.chosen", "A", symbol),
                                 (chosen.code, chosen.actor, chosen.details["choice"]))
                self.assertEqual(("effect.color", [body.ref], [symbol]),
                                 (applied.code, applied.details["targets"], applied.details["colors"]))
                self.reject(game, "A", command)
                self.assertEqual({symbol}, self.colors(self.replay(game, load=True), body))


class EntryColorChoiceTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    setUpClass = classmethod(entry.ChosenColorManaRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(entry.ChosenColorManaRuntimeTests.tearDownClass.__func__)
    session = entry.ChosenColorManaRuntimeTests.session
    add = entry.ChosenColorManaRuntimeTests.add
    checkpoint = entry.ChosenColorManaRuntimeTests.checkpoint
    prepare = entry.ChosenColorManaRuntimeTests.prepare
    assert_closed = entry.ChosenColorManaRuntimeTests.assert_closed
    cast = entry.ChosenColorManaRuntimeTests.cast
    resolve = entry.ChosenColorManaRuntimeTests.resolve
    replay = entry.ChosenColorManaRuntimeTests.replay
    reject = entry.ChosenColorManaRuntimeTests.reject

    def test_entry_rejects_unoffered_colors_then_commits_each_valid_color_once(self):
        for symbol, _ in EXPECTED:
            with self.subTest(symbol=symbol):
                game = self.session(105042)
                source = self.add(game.engine, "Sol Grail", zone="hand")
                private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand", ref="private-growth-105")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3})
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.resolve(game)
                self.assertEqual("replacement.order", game.state.pending_decision.kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                ids = [row["id"] for row in options]
                self.assertCountEqual(list("WUBRG"), [key.rsplit(":", 1)[1] for key in ids])
                selected = next(key for key in ids if key.endswith(":" + symbol))
                prefix = selected.rsplit(":", 1)[0]
                self.reject(game, "choose", "D", choices={"replacement": selected})
                for invalid in INVALID:
                    self.reject(game, "choose", choices={"replacement": prefix + ":" + invalid})
                assert_private_pending(self, game, private)
                self.assertNotIn("chosen_color", game.state.cards[source.object_id].annotations)
                game = self.replay(game, load=True)
                command = {"choices": {"replacement": selected}}
                result = game.act("pilot:A", {"action_id": "choose", **command})
                self.assertTrue(result.ok, result.summary)
                self.resolve(game)
                grail = game.state.cards[source.object_id]
                self.assertEqual(("battlefield", symbol), (grail.zone, grail.annotations["chosen_color"]))
                self.reject(game, "choose", **command)
                self.replay(game)
