"""Printed spell self-shuffle uses the successful stack completion."""

from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import inherited_composition_fixture as actions
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_self_exile import SELF_SHUFFLE
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record


class TerminalSpellShuffleCompilerTests(unittest.TestCase):
    def test_terminal_shuffle_closes_only_its_own_final_instruction_and_body(self):
        caps = load_default_capability_registry()
        text = "Draw a card. Shuffle Generic Bound Compiler Fixture into its owner's library."
        ir = compile_oracle_card(record(text, "Instant"), capability_registry=caps)
        self.assertEqual("exact", ir.status)
        node, = (node for face in ir.faces for node in face.nodes if node.effects)
        self.assertEqual(text, text[node.span.start:node.span.end])
        self.assertEqual(["draw"], [effect["op"] for effect in node.effects])
        self.assertIn(SELF_SHUFFLE.mechanic, node.mechanics)
        self.assertIn(SELF_SHUFFLE.capability, node.capability_dependencies)
        for invalid in (
            text.replace("Generic Bound Compiler Fixture", "another card"),
            text.replace("its owner's library", "your library"),
            text.replace("Draw a card.", "Perform an unsupported operation."),
            text + " Draw a card.",
        ):
            with self.subTest(invalid=invalid):
                self.assertNotEqual("exact", compile_oracle_card(record(invalid, "Instant"), capability_registry=caps).status)

    def test_omitting_the_terminal_shuffle_compiler_is_detected(self):
        with patch("quorune.compiler.spell_self_exile.terminal_self_shuffle_body", return_value=None):
            with self.assertRaises(AssertionError):
                self.test_terminal_shuffle_closes_only_its_own_final_instruction_and_body()


class TerminalSpellShuffleRuntimeTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "terminal-spell-shuffle.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/fixed-stack-spell-copy-cards.json",
            ROOT / "tests/fixtures/miracle-cards.json",
            ROOT / "tests/fixtures/state-based-destination-cards.json",
            ROOT / "tests/fixtures/terminal-spell-shuffle-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Terminal shuffle", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def prepare(self, session, **kwargs):
        session.state.config.semantic_policy = "trusted_only"
        super().prepare(session, **kwargs)

    def counts(self, session):
        return {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}

    def assert_current_shuffle_program(self, session, card):
        self.assert_closed(session, card)
        program, = (program for program in session.engine.semantics.programs_for_oracle(card.oracle_id)
                    if SELF_SHUFFLE.mechanic in program.coverage)
        self.assertEqual("library", program.destination)
        required = [value for value in program.capability_dependencies if value != SELF_SHUFFLE.capability]
        stripped = replace(program, capability_dependencies=required,
                           capability_closure=self.registry.closure(required, profile="commander_review").to_dict())
        invalid = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(invalid["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{SELF_SHUFFLE.capability}", invalid["blockers"])
        for malformed in (replace(program, destination="graveyard"),
                          replace(program, coverage=[value for value in program.coverage if value != SELF_SHUFFLE.mechanic])):
            self.assertFalse(bind_semantic_program_runtime(
                malformed, capability_registry=self.registry, profile="commander_review",
            )["strict"])

    def test_beacon_and_opponents_copy_shuffle_separate_owner_libraries(self):
        session = self.session(7012401)
        beacon = self.add(session.engine, "Beacon of Destruction", zone="hand")
        copier = self.add(session.engine, "Reverberate", seat="B", zone="hand")
        self.assert_current_shuffle_program(session, beacon)
        self.prepare(session, mana={"C": 3, "R": 2})
        session.state.players["B"].mana_pool["R"] = 2
        counts = self.counts(session)
        life = {seat: session.state.players[seat].life for seat in "CD"}
        self.checkpoint(session)

        self.cast(session, "A", beacon, ["C"])
        original = session.state.stack[-1]
        self.cast(session, "B", copier, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(counts, self.counts(session))
        command = {"action_id": "choose", "targets": ["D"]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        copied = session.state.stack[-1]
        self.assertEqual("spell_copy", copied.kind)
        self.assertEqual("B", session.state.cards[copied.card_object_id].owner)
        self.resolve_top(session)
        self.assertEqual({**counts, "B": counts["B"] + 1}, self.counts(session))
        self.assertNotIn(copied.card_object_id, session.state.players["B"].zones["library"])
        self.assertEqual("stack", session.state.cards[beacon.object_id].zone)
        self.assertEqual(life["D"] - 5, session.state.players["D"].life)
        self.assertEqual(life["C"], session.state.players["C"].life)
        self.settle(session)
        self.assertEqual({**counts, "A": counts["A"] + 1, "B": counts["B"] + 1}, self.counts(session))
        self.assertEqual(life["C"] - 5, session.state.players["C"].life)
        self.assertEqual("library", session.state.cards[beacon.object_id].zone)
        self.replay(session, load=True)

    def test_zenith_shuffles_once_after_foreign_draw_choice_resumes(self):
        session = self.session(7012402)
        zenith = self.add(session.engine, "Blue Sun's Zenith", zone="hand")
        miracle = self.add(session.engine, "Thunderous Wrath", seat="B", zone="library", ref="zenith-private-draw")
        self.assert_current_shuffle_program(session, zenith)
        self.assert_closed(session, miracle)
        self.prepare(session, mana={"C": 2, "U": 3})
        counts = self.counts(session)
        hand = len(session.state.players["B"].zones["hand"])
        self.checkpoint(session)
        action = self.action(session, "A", zenith)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("draw.miracle_reveal", self.resolve(session).kind)
        self.assertEqual(["B"], session.state.pending_decision.actors)
        self.assertEqual(counts, self.counts(session))
        self.assertEqual("stack", session.state.cards[zenith.object_id].zone)
        for viewer in "ACD":
            self.assertNotIn(miracle.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
        self.assertIn(miracle.ref, json.dumps(session.packet("pilot:B", full=True)))
        session = self.replay(session, load=True)
        result = session.act("pilot:B", {"action_id": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.settle(session)
        self.assertEqual(hand + 2, len(session.state.players["B"].zones["hand"]))
        self.assertEqual({**counts, "A": counts["A"] + 1}, self.counts(session))
        self.assertEqual("library", session.state.cards[zenith.object_id].zone)
        self.replay(session, load=True)

    def test_announced_counters_cover_all_creatures_before_zenith_shuffles(self):
        for amount in (0, 2):
            with self.subTest(amount=amount):
                session = self.session(7012410 + amount)
                zenith = self.add(session.engine, "Black Sun's Zenith", zone="hand")
                bear = self.add(session.engine, "Grizzly Bears")
                survivor = self.add(session.engine, "Fogwalker", seat="B")
                indestructible = self.add(session.engine, "Darksteel Myr", seat="C")
                land = self.add(session.engine, "Generic Bound Plains", seat="D")
                self.assert_current_shuffle_program(session, zenith)
                self.prepare(session, mana={"C": amount, "B": 2})
                self.checkpoint(session)
                counts = self.counts(session)
                start = len(session.state.events)
                action = self.action(session, "A", zenith)
                result = session.act("pilot:A", {"action_id": action["id"], "x": amount, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(amount, session.state.stack[-1].x_value)
                self.settle(session)

                expected = {(card.ref, amount) for card in (bear, survivor, indestructible)} if amount else set()
                additions = [event for event in session.state.events[start:] if event.code == "counter.add"]
                self.assertEqual(len(expected), len(additions))
                self.assertEqual(expected, {(event.details["object"], event.details["placed"]) for event in additions})
                self.assertEqual({**counts, "A": counts["A"] + 1}, self.counts(session))
                self.assertEqual("library", session.state.cards[zenith.object_id].zone)
                self.assertEqual(amount, session.state.cards[survivor.object_id].counters.get("-1/-1", 0))
                self.assertEqual({}, session.state.cards[land.object_id].counters)
                for lethal in (bear, indestructible):
                    self.assertEqual("graveyard" if amount else "battlefield", session.state.cards[lethal.object_id].zone)
                if amount:
                    codes = [event.code for event in session.state.events[start:]]
                    last_placement = len(codes) - 1 - codes[::-1].index("counter.add")
                    self.assertLess(last_placement, codes.index("state.creatures_died"))
                self.replay(session, load=True)

    def test_countered_announced_counter_spell_preserves_battlefield_and_library(self):
        session = self.session(7012413)
        zenith = self.add(session.engine, "Black Sun's Zenith", zone="hand")
        counter = self.add(session.engine, "Counterspell", seat="B", zone="hand")
        creature = self.add(session.engine, "Grizzly Bears", seat="C")
        self.prepare(session, mana={"C": 2, "B": 2})
        session.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(session)
        counts = self.counts(session)
        action = self.action(session, "A", zenith)
        result = session.act("pilot:A", {"action_id": action["id"], "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.cast(session, "B", counter, [session.state.stack[-1].ref])
        self.settle(session)
        self.assertEqual("graveyard", session.state.cards[zenith.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[creature.object_id].zone)
        self.assertEqual({}, session.state.cards[creature.object_id].counters)
        self.assertEqual(counts, self.counts(session))
        self.replay(session, load=True)

    def test_countered_and_all_illegal_beacons_skip_the_shuffle(self):
        session = self.session(7012403)
        first = self.add(session.engine, "Beacon of Destruction", zone="hand", ref="countered-beacon")
        second = self.add(session.engine, "Beacon of Destruction", zone="hand", ref="fizzled-beacon")
        target = self.add(session.engine, "Grizzly Bears", seat="C")
        counter = self.add(session.engine, "Counterspell", seat="B", zone="hand")
        bolt = self.add(session.engine, "Lightning Bolt", seat="B", zone="hand")
        self.prepare(session, mana={"C": 6, "R": 4})
        session.state.players["B"].mana_pool.update({"U": 2, "R": 1})
        counts = self.counts(session)
        self.checkpoint(session)

        self.cast(session, "A", first, [target.ref])
        self.cast(session, "B", counter, [session.state.stack[-1].ref])
        self.settle(session)
        self.assertEqual("graveyard", session.state.cards[first.object_id].zone)
        self.assertEqual(("battlefield", 0), (session.state.cards[target.object_id].zone,
                                             session.state.cards[target.object_id].marked_damage))
        self.cast(session, "A", second, [target.ref])
        self.cast(session, "B", bolt, [target.ref])
        self.settle(session)
        self.assertEqual("graveyard", session.state.cards[second.object_id].zone)
        self.assertEqual(counts, self.counts(session))
        self.replay(session, load=True)


_COPY_MANA_PROFILE = "commander_review"
_COPY_MANA_RIDER = "Dusk Ferry Kiln"
_COPY_MANA_ORDINARY = "Prism Mooring"
_COPY_MANA_QUALIFYING = "Shoreline Pulse"
_COPY_MANA_OTHER = "Copperwing Lookout"
_COPY_MANA_BODY = "Add {R}. Whenever you spend this mana to cast an instant or sorcery spell that's red, copy it. You may select new targets for that copy."
_COPY_MANA_SEATS = ("A", "B", "C")


def _copy_mana_database(folder, *, rider_body=_COPY_MANA_BODY):
    cards = (
        (_COPY_MANA_RIDER, "Artifact", "{3}", "{T}: " + rider_body, {}),
        (_COPY_MANA_ORDINARY, "Artifact", "{1}", "{T}: Add {R}.", {}),
        (_COPY_MANA_QUALIFYING, "Sorcery", "{1}{R}", _COPY_MANA_QUALIFYING + " deals 2 damage to target opponent.", {"colors": ["R"]}),
        (_COPY_MANA_OTHER, "Creature — Bird", "{1}{R}", "", {"colors": ["R"], "power": "1", "toughness": "2"}),
    )
    path = folder / "original-spend-copy.json"
    path.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [
        {"oracle_id": f"fa0b0467-15b3-42c3-9823-a713ef0eb{index:03}", "name": title,
         "type_line": kind, "mana_cost": mana, "oracle_text": effects, "cmc": 3 if title == _COPY_MANA_RIDER else (1 if title == _COPY_MANA_ORDINARY else 2),
         "layout": "normal", "legalities": {"commander": "legal"}, **extra}
        for index, (title, kind, mana, effects, extra) in enumerate(cards, 1)
    ]}), encoding="utf-8")
    dbpath = folder / "original-spend-copy.sqlite3"
    build_fixture_database(path, dbpath)
    return CardDatabase(dbpath)


def _copy_mana_session(db, registry, selected):
    from quorune.card_programs.adapters import compile_card_program
    from quorune.card_programs.binding import bind_card_program_runtime
    from quorune.compiler.program_generation import register_generated_programs
    from quorune.engine import CommanderEngine
    from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
    from quorune.record import checkpoint_envelope
    from quorune.semantics import SemanticRegistry
    from quorune.session import CommanderSession, _state_projector

    records = tuple(db.iter_cards())
    source_record = fixture_card_named(db, _COPY_MANA_RIDER)
    ir = compile_oracle_card(source_record, capability_registry=registry, capability_profile=_COPY_MANA_PROFILE)
    assert ir.status == "exact", [(r.kind, r.reason, r.blockers) for r in ir.material_residuals]
    compiled = compile_card_program(db, source_record, capability_registry=registry,
                                   capability_profile=_COPY_MANA_PROFILE, trust_level="trusted")
    bound = bind_card_program_runtime(compiled, capability_registry=registry, profile=_COPY_MANA_PROFILE)
    assert bound["strict_capability_ready"], bound["blockers"]
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, records, trust_level="provisional", capability_registry=registry,
        capability_profile=_COPY_MANA_PROFILE, promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    state = GameState(
        game_id="original-ferry-spend-" + selected, config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
        players={seat: PlayerState(seat, seat) for seat in _COPY_MANA_SEATS}, cards={}, deck_names={}, commander_oracle_ids={},
        turn_order=list(_COPY_MANA_SEATS), turn_sequence=6, last_normal_turn_player="A", active_player="A",
        current_turn=TurnEntry("ferry-six", "A", False), started=True, phase="precombat_main", step="main",
    )
    engine = CommanderEngine(db, state, semantics)

    fixture_cards = {record.name: record for record in db.iter_cards()}

    def seed(name, ref, zone):
        record = fixture_cards[name]
        card = CardInstance(
            object_id=ref + ":physical", ref=ref, oracle_id=record.oracle_id, printed_name=record.name,
            owner="A", controller="A", zone=zone, zone_timestamp=engine._next_zone_timestamp(),
            acquired_control_turn_count=-1, known_to=list(_COPY_MANA_SEATS) if zone == "battlefield" else ["A"],
            revealed_to=list(_COPY_MANA_SEATS) if zone == "battlefield" else [],
        )
        state.cards[card.object_id] = card
        state.players["A"].zones[zone].append(card.object_id)
        return card

    rider = seed(_COPY_MANA_RIDER, "ferry-rider", "battlefield")
    ordinary = seed(_COPY_MANA_ORDINARY, "ferry-ordinary", "battlefield")
    spell = seed(selected, "ferry-spell", "hand")
    engine._grant_priority("A")
    engine.pump()
    session = CommanderSession(db, engine, _state_projector(db, engine), initial_checkpoint=checkpoint_envelope(state))
    return session, rider, ordinary, spell


def _copy_mana_submit(session, actor, payload):
    result = session.act("pilot:" + actor, payload)
    assert result.ok, (actor, payload, result.summary)
    return result


def _copy_mana_act_card(session, card, *, targets=None):
    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
    candidates = [row["id"] for row in actions if row.get("card") == card.ref or card.ref in row["id"]]
    assert len(candidates) == 1, (card.ref, actions)
    command = {"action_id": candidates[0], "pay": "auto"}
    if targets is not None:
        command["targets"] = targets
    _copy_mana_submit(session, "A", command)


def _exercise_copy_mana(folder, db, registry, selected):
    from quorune.event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
    from quorune.record import replay_record

    session, rider, ordinary, spell = _copy_mana_session(db, registry, selected)
    before_life = {seat: session.state.players[seat].life for seat in _COPY_MANA_SEATS}
    _copy_mana_act_card(session, rider)
    _copy_mana_act_card(session, ordinary)
    assert session.state.players["A"].mana_pool["R"] == 2
    assert all(session.state.cards[obj.object_id].tapped for obj in (rider, ordinary))
    _copy_mana_act_card(session, spell, targets=["B"] if selected == _COPY_MANA_QUALIFYING else None)
    assert not any(session.state.players["A"].mana_pool.values())
    triggers = [item for item in session.state.stack if item.kind == "triggered_ability"]
    if selected == _COPY_MANA_QUALIFYING:
        assert len(triggers) == 1, "One qualifying paid unit must create one copy trigger"
        trigger, = triggers
        assert trigger.controller == "A" and trigger.source_object_id == rider.object_id
        assert trigger.context["source_logical_object_id"] == rider.logical_object_id
        original = next(item for item in session.state.stack if item.kind == "spell")
        assert trigger.context[EVENT_SPELL_COPY_CONTEXT]["stack_item"]["ref"] == original.ref
        assert trigger.context[EVENT_SPELL_COPY_CONTEXT]["logical_object_id"] == session.state.cards[spell.object_id].logical_object_id
    else:
        assert not triggers
    retargeted = False
    for _ in range(20):
        if not session.state.stack:
            break
        pending = session.state.pending_decision
        assert pending is not None, session.pending_principals()
        if pending.kind == "priority":
            active, = session.pending_principals()
            _copy_mana_submit(session, active.removeprefix("pilot:"), {"action_id": "pass"})
            continue
        assert selected == _COPY_MANA_QUALIFYING and not retargeted and pending.actors == ["A"]
        scoped = session.packet("pilot:A", full=True)["decision"]["ctx"]
        for forbidden in ("B", "C"):
            assert session.packet("pilot:" + forbidden, full=True)["decision"] is None
            held = authoritative_state_hash(session.state)
            rejected = session.act("pilot:" + forbidden, {"action_id":"choose","targets":["C"]})
            assert not rejected.ok and held == authoritative_state_hash(session.state)
        command = {"action_id": "choose", "targets": ["C"]}
        answer = session.act("pilot:A", command)
        assert answer.ok, (pending.kind, list(scoped), answer.summary)
        copy, = [item for item in session.state.stack if item.kind == "spell_copy"]
        assert copy.controller == "A" and copy.targets == ["C"], copy
        retargeted = True
    assert not session.state.stack
    final = {seat: session.state.players[seat].life for seat in _COPY_MANA_SEATS}
    if selected == _COPY_MANA_QUALIFYING:
        assert retargeted and final == {"A":before_life["A"],"B":before_life["B"]-2,"C":before_life["C"]-2}, final
    else:
        assert final == before_life and not retargeted
    tape = folder / ("qualifying" if selected == _COPY_MANA_QUALIFYING else "unqualified")
    session.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(session.state), replay
    return {"qualifying": selected==_COPY_MANA_QUALIFYING, "retargeted": retargeted, "replay": replay}

class OriginalPaidManaSpellCopyTests(unittest.TestCase):
    def test_original_bound_copy_mana_requires_actual_paid_origin_and_replays(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with _copy_mana_database(folder) as db:
                result = _exercise_copy_mana(
                    folder, db, load_default_capability_registry(), _COPY_MANA_QUALIFYING,
                )
        self.assertTrue(result["retargeted"])
        self.assertTrue(result["replay"]["ok"])

    def test_original_joined_optional_retarget_preserves_paid_copy_and_replays(self):
        from quorune.fixed_mana_spend_templates import fixed_mana_spend_rule_template

        separate = fixed_mana_spend_rule_template(_COPY_MANA_BODY)
        self.assertIsNotNone(separate)
        joined = _COPY_MANA_BODY.replace(". You may", " and you may")
        self.assertEqual(separate, fixed_mana_spend_rule_template(joined))
        for invalid in (
            joined.replace(" and you may", " or you may"),
            joined.replace(" and you may", ", and you may"),
            joined.replace(" and you may", " then you may"),
            joined.replace("you may select", "you must select"),
            joined + " Draw a card.",
        ):
            with self.subTest(invalid=invalid):
                self.assertIsNone(fixed_mana_spend_rule_template(invalid))
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with _copy_mana_database(folder, rider_body=joined) as db:
                result = _exercise_copy_mana(
                    folder, db, load_default_capability_registry(), _COPY_MANA_QUALIFYING,
                )
        self.assertTrue(result["retargeted"])
        self.assertTrue(result["replay"]["ok"])
        self.assertEqual(13, result["replay"]["commands"])

    def test_original_only_qualifying_cast_can_consume_copy_rider_and_other_inputs_denied(self):
        from quorune.fixed_mana_abilities import FixedManaMode, compile_fixed_activated_mana_ability
        from quorune.fixed_mana_spend_templates import fixed_red_spell_copy_output
        from quorune.mana_spend_rules import RedSpellCopyMana
        from quorune.abilities import parse_activated_abilities

        for invalid in (
            _COPY_MANA_BODY.replace("{R}", "{U}"),
            _COPY_MANA_BODY.replace("instant or sorcery", "creature"),
            _COPY_MANA_BODY.replace("that's red", "that's blue"),
            _COPY_MANA_BODY + " Draw a card.",
            _COPY_MANA_BODY.replace("You may select", "You must select"),
        ):
            with self.subTest(invalid=invalid):
                self.assertIsNone(fixed_red_spell_copy_output(invalid))

        parsed, = parse_activated_abilities(oracle_text="{T}: " + _COPY_MANA_BODY, card_name=_COPY_MANA_RIDER)
        fixed = compile_fixed_activated_mana_ability(parsed)
        self.assertIsNotNone(fixed)
        with self.assertRaises(ValueError):
            replace(fixed, modes=(FixedManaMode(blue=1),))
        with self.assertRaises(ValueError):
            replace(fixed, tap_source=False)
        exact = RedSpellCopyMana("A", "original-source", "original-source:logical")
        self.assertEqual(exact, RedSpellCopyMana.decode(exact.encode()))
        with self.assertRaises(ValueError):
            RedSpellCopyMana.decode(exact.encode() + " ")

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            with _copy_mana_database(folder) as db:
                result = _exercise_copy_mana(
                    folder, db, load_default_capability_registry(), _COPY_MANA_OTHER,
                )
        self.assertFalse(result["retargeted"])
        self.assertTrue(result["replay"]["ok"])


class OriginalLifeDoublingShuffleTests(actions.InheritedNativeFixture, unittest.TestCase):
    spell = "Aster Echo Almanac"
    response = "Plain Reed Remedy"
    counter = "Rain Thread Nullification"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name)
        commander, land = "Archivist of Arc Lamps", "Foldplain"
        records = (
            (cls.spell, "{2}{W}", 3, "Instant",
             "Double target player’s life total. Shuffle this spell into its owner’s library.",
             ["W"], {}),
            (cls.response, "{W}", 1, "Instant", "You gain 5 life.", ["W"], {}),
            (cls.counter, "{U}", 1, "Instant", "Counter target spell.", ["U"], {}),
            (commander, "{W}{U}", 2, "Legendary Creature — Human Scout", "Vigilance", ["W", "U"],
             {"power": "2", "toughness": "3", "keywords": ["Vigilance"]}),
            (land, "", 0, "Basic Land — Plains", "({T}: Add {W}.)", [],
             {"color_identity": ["W"], "produced_mana": ["W"]}),
        )
        cards = []
        for index, (name, cost, cmc, type_line, text, colors, extras) in enumerate(records, 1):
            cards.append({
                "oracle_id": f"927d134b-ef86-4562-ba63-21deca75dc{index:02x}",
                "name": name, "mana_cost": cost, "cmc": cmc,
                "type_line": type_line, "oracle_text": text, "layout": "normal", "colors": colors,
                "color_identity": colors, "keywords": [], "released_at": "2026-12-01",
                "legalities": {"commander": "legal"}, **extras,
            })
        fixture = path / "original.json"
        fixture.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        database = path / "original.sqlite3"
        build_fixture_database(fixture, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original life doubling", [
            DeckEntry(commander, 1, "commander"), DeckEntry(land, 30),
        ], [commander])

    def test_original_response_changes_doubled_total_and_owner_shuffles_once(self):
        from quorune.effect_runtime import life_total_setting
        from quorune.life_total_setting_model import DOUBLE_RECIPIENT_LIFE_KIND, DOUBLE_TARGET_LIFE_CAPABILITY, LifeTotalTransition

        session = self.session(419404)
        spell = self.add(session.engine, self.spell, seat="A", zone="hand")
        remedy = self.add(session.engine, self.response, seat="B", zone="hand")
        hidden = self.add(session.engine, self.counter, seat="D", zone="hand")
        self.assert_closed(session, spell)
        program, = (item for item in session.engine.semantics.programs_for_oracle(spell.oracle_id)
                    if SELF_SHUFFLE.mechanic in item.coverage)
        self.assertIn(DOUBLE_TARGET_LIFE_CAPABILITY, program.capability_dependencies)
        remaining = [item for item in program.capability_dependencies if item != DOUBLE_TARGET_LIFE_CAPABILITY]
        stripped = replace(
            program, capability_dependencies=remaining,
            capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict(),
        )
        binding = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{DOUBLE_TARGET_LIFE_CAPABILITY}", binding["blockers"])

        session.state.players["B"].life = 17
        self.prepare(session, mana={"C": 2, "W": 1})
        session.state.players["B"].mana_pool["W"] = 1
        counts = {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"}
        before = {seat: session.state.players[seat].life for seat in "ABCD"}
        self.checkpoint(session)
        self.cast(session, "A", spell, ["B"])
        self.cast(session, "B", remedy)
        self.resolve_top(session)
        self.assertEqual(22, session.state.players["B"].life)
        self.assertEqual(counts, {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"})

        mutant = self.replay(session, load=True)
        normal_planner = life_total_setting.plan_life_total_setting

        def stale_total(value, players, life_totals, **facts):
            if value.kind == DOUBLE_RECIPIENT_LIFE_KIND:
                player, = players
                return (LifeTotalTransition(player, life_totals[player], 34),)
            return normal_planner(value, players, life_totals, **facts)

        with patch.object(life_total_setting, "plan_life_total_setting", side_effect=stale_total):
            self.resolve_top(mutant)
        self.assertEqual(34, mutant.state.players["B"].life)

        def expect_current_life(game):
            self.assertEqual({**before, "B": 44}, {seat: game.state.players[seat].life for seat in "ABCD"})

        with self.assertRaises(AssertionError):
            expect_current_life(mutant)
        self.resolve_top(session)
        expect_current_life(session)
        self.assertEqual("library", session.state.cards[spell.object_id].zone)
        self.assertEqual({**counts, "A": counts["A"] + 1},
                         {seat: session.state.players[seat].stats.get("shuffle_count", 0) for seat in "ABCD"})
        for observer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(session.packet(observer, full=True))
            self.assertNotIn(hidden.ref, packet)
            self.assertNotIn(self.counter, packet)
        replayed = self.replay(session, load=True)
        self.assertEqual(authoritative_state_hash(session.state), authoritative_state_hash(replayed.state))

    def test_original_countered_doubling_skips_life_and_shuffle(self):
        session = self.session(419405)
        spell = self.add(session.engine, self.spell, seat="A", zone="hand")
        counter = self.add(session.engine, self.counter, seat="C", zone="hand")
        self.prepare(session, mana={"C": 2, "W": 1})
        session.state.players["C"].mana_pool["U"] = 1
        before = session.state.players["B"].life
        shuffles = session.state.players["A"].stats.get("shuffle_count", 0)
        self.checkpoint(session)
        self.cast(session, "A", spell, ["B"])
        self.cast(session, "C", counter, [session.state.stack[-1].ref])
        self.resolve_top(session)
        self.assertEqual(before, session.state.players["B"].life)
        self.assertEqual(shuffles, session.state.players["A"].stats.get("shuffle_count", 0))
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        replayed = self.replay(session, load=True)
        self.assertEqual(authoritative_state_hash(session.state), authoritative_state_hash(replayed.state))
