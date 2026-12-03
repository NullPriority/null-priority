"""Original signed self-cast reveal, exact receipts, and native replay."""
from common import fixture_card_named

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.announced_permanent_reveal import (
    CAST_RECEIPT, SELF_CAST_CAPABILITY, SELF_CAST_NONLAND_VERSION, SELF_CAST_VERSION,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_selection_capability_shapes import NONLAND_PERMANENT_LIBRARY_QUERY
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


NAMES = ("Pylon Broker", "Tin Rook", "Copper Crane", "Granite Bull", "Glass Works", "Idle Pond")
SEATS = ("A", "B", "C")
SOURCE = (
    "When you cast this spell, reveal the top X cards of your library. "
    "You may put a creature card with mana value X or less from among them onto the battlefield. "
    "Then shuffle your library."
)


PROFILE = "commander_review"


def make_db(folder, *, nonland=False):
    rows = []
    for idx, (name, kind, cost) in enumerate(zip(
        NAMES, ("Artifact", "Artifact Creature — Bird", "Artifact Creature — Bird",
                "Artifact Creature — Ox", "Artifact", "Land"), (0, 2, 3, 5, 1, 0),
    )):
        if idx == 0 and nonland:
            text = SOURCE.replace("a creature card", "a nonland permanent card")
        else:
            text = SOURCE if idx == 0 else ""
        if idx == 4 and nonland:
            kind, cost = "Artifact Land", 0
        rows.append({
            "oracle_id": f"00000000-0000-4000-8000-041000000{idx:03}", "name": name,
            "type_line": kind, "mana_cost": "{X}" if idx == 0 else "" if "Land" in kind else "{" + str(cost) + "}",
            "cmc": cost, "oracle_text": text, "layout": "normal",
            "legalities": {"commander": "legal"}, **({"power":"2","toughness":"3"} if "Creature" in kind else {}),
        })
    path = folder / "original.json"
    path.write_text(json.dumps({"schema_version":1,"cards":rows,"rulings":[]}), encoding="utf-8")
    database = folder / "original.sqlite3"
    build_fixture_database(path, database)
    return CardDatabase(database)


def want(session, seat, command):
    result = session.act("pilot:" + seat, command)
    assert result.ok, result.summary


def pass_priority(session):
    for _ in range(18):
        state = session.engine.state
        pending = state.pending_decision
        if not state.stack or pending is None or pending.kind != "priority":
            return pending
        seat = session.pending_principals()[0].removeprefix("pilot:")
        want(session, seat, {"action_id":"pass"})
    raise AssertionError("Stack did not advance")


def authority_denials(engine, trigger, bound):
    base = dict(trigger.context)
    bad = (
        (replace(trigger, x_value=None), bound),
        (replace(trigger, x_value=True), bound),
        (replace(trigger, x_value=bound["amount"] + 1), bound),
        (replace(trigger, context={key: value for key, value in base.items() if key != CAST_RECEIPT}), bound),
        (replace(trigger, context={**base, "logical_object_id": "unrelated@99"}), bound),
        (trigger, {**bound, "amount":bound["amount"] + 1}),
        (trigger, {**{k:v for k,v in bound.items() if k != "quality"}, "schema_version":1}),
    )
    with patch.object(engine, "_semantic_choice_object_rows", wraps=engine._semantic_choice_object_rows) as queried:
        for item, effect in bad:
            try:
                engine._semantic_choice_query("A", effect=effect, stack_item=item)
            except SemanticChoiceError:
                pass
            else:
                raise AssertionError("The forged self-cast receipt was accepted")
        assert queried.call_count == 0
    return len(bad)


def play(db, registry, folder, *, announced, choose, check_receipts=False, nonland=False):
    semantics = SemanticRegistry(include_builtin_packs=False)
    source = fixture_card_named(db, NAMES[0])
    program = compile_card_program(db, source, capability_registry=registry,
                                   capability_profile=PROFILE, trust_level="trusted")
    bound = bind_card_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert bound["strict_capability_ready"], bound["blockers"]
    ability, = program.abilities
    effect, = ability.effects
    version = SELF_CAST_NONLAND_VERSION if nonland else SELF_CAST_VERSION
    assert ability.event == "spell.cast" and effect["schema_version"] == version
    if nonland:
        assert effect["quality"] == NONLAND_PERMANENT_LIBRARY_QUERY.to_dict()
    assert SELF_CAST_CAPABILITY in ability.capability_dependencies
    assert "zone.graveyard.ordered_simultaneous_arrival" not in ability.capability_dependencies
    needed = [value for value in ability.capability_dependencies if value != SELF_CAST_CAPABILITY]
    for forged, reason in (
        (replace(ability, capability_dependencies=needed, capability_closure=registry.closure(needed,profile=PROFILE).to_dict()),
         "undeclared_runtime_dependency:" + SELF_CAST_CAPABILITY),
        (replace(ability, active_zone="battlefield"), "self-cast"),
        (replace(ability, effects=[{**ability.effects[0],"quality":"nonland permanent"}]), "cast_x_amount"),
    ):
        rejected = bind_semantic_program_runtime(forged,capability_registry=registry,profile=PROFILE)
        assert not rejected["strict"] and any(reason.casefold() in item.casefold() for item in rejected["blockers"]), rejected
    register_generated_programs(
        db, semantics, tuple(db.iter_cards()), trust_level="provisional",
        capability_registry=registry, capability_profile=PROFILE, promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    game = GameState(
        game_id=f"pylon-x-{announced}-{choose}", config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
        players={seat:PlayerState(seat, seat) for seat in SEATS}, cards={}, deck_names={},
        commander_oracle_ids={}, turn_order=list(SEATS), turn_sequence=5, last_normal_turn_player="A",
        active_player="A", current_turn=TurnEntry("pylon-five","A",False), started=True,
        phase="precombat_main", step="main",
    )
    engine = CommanderEngine(db, game, semantics)

    def add(index, seat, ref, zone):
        row = fixture_card_named(db, NAMES[index])
        instance = CardInstance(object_id=ref+":physical", ref=ref, oracle_id=row.oracle_id, printed_name=row.name,
                                owner=seat, controller=seat, zone=zone, zone_timestamp=engine._next_zone_timestamp(),
                                known_to=[seat])
        game.cards[instance.object_id] = instance
        game.players[seat].zones[zone].append(instance.object_id)
        return instance

    spell = add(0,"A","pylon-source","hand")
    distant = add(5,"A","pylon-deeper","library")
    ineligible = add(4, "A", "pylon-mixed-land" if nonland else "pylon-noncreature", "library")
    costly = add(3,"A","pylon-too-expensive","library")
    crane = add(2,"A","pylon-crane","library")
    rook = add(1,"A","pylon-rook","library")
    foreign = add(1,"B","pylon-foreign","library")
    game.players["A"].mana_pool["C"] = announced
    engine._grant_priority("A")
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, game), initial_checkpoint=checkpoint_envelope(game))
    offers = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
    key = next(row["id"] for row in offers if row.get("card")==spell.ref)
    want(session,"A",{"action_id":key,"pay":"auto","x":announced})
    trigger = next(item for item in engine.state.stack if item.kind == "triggered_ability")
    assert trigger.x_value == announced and trigger.context[CAST_RECEIPT]["amount"] == announced
    pending = pass_priority(session)
    checked_denials = 0
    if announced:
        packet = session.packet("pilot:B", full=True)
        assert distant.ref not in json.dumps(packet)
        assert packet["decision"] is None
        assert pending is not None and pending.kind != "priority"
        assert session.pending_principals() == ["pilot:A"]
        trigger = next(item for item in engine.state.stack if item.kind == "triggered_ability")
        if check_receipts:
            checked_denials = authority_denials(engine, trigger, {**ability.effects[0], "player": "A", "amount": announced})
        before = authoritative_state_hash(engine.state)
        for seat, refs in (("A",[costly.ref]),("A",[ineligible.ref]),("A",[foreign.ref]),
                           ("A",[rook.ref,crane.ref]),("B",[rook.ref])):
            denied = session.act("pilot:"+seat,{"action_id":"choose","cards":refs})
            assert not denied.ok, ("Accepted an ineligible choice", seat, refs)
            assert authoritative_state_hash(engine.state)==before
        want(session,"A",{"action_id":"choose","cards":[rook.ref] if choose else []})
        pass_priority(session)
    assert not engine.state.stack, (announced, choose, engine.state.pending_decision.kind, [(item.kind,item.ref,item.context) for item in engine.state.stack])
    library = engine.state.players["A"].zones["library"]
    expected = {distant.object_id, ineligible.object_id, costly.object_id, crane.object_id}
    if not choose:
        expected.add(rook.object_id)
    assert set(library) == expected
    assert engine.state.players["A"].stats.get("shuffle_count") == 1
    assert [engine.state.cards[ref].known_to for ref in library] == [[]] * len(library)
    assert engine.state.cards[rook.object_id].zone == ("battlefield" if choose else "library")
    assert engine.state.cards[foreign.object_id].zone == "library"
    capture = folder / f"x-tape-{announced}-{choose}"
    session.save(capture, include_review=False)
    replay = replay_record(capture, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(engine.state)
    return checked_denials


class OriginalCastXLibraryShuffleTests(unittest.TestCase):
    def run_case(self, *, announced, choose, check_receipts=False, nonland=False):
        registry = load_default_capability_registry()
        with TemporaryDirectory(prefix="original-cast-x-shuffle-") as temporary:
            folder = Path(temporary)
            with make_db(folder, nonland=nonland) as db:
                return play(db, registry, folder, announced=announced, choose=choose,
                            check_receipts=check_receipts, nonland=nonland)

    def test_original_self_cast_reveal_enters_one_and_strictly_replays_shuffle(self):
        self.run_case(announced=4, choose=True)

    def test_original_self_cast_reveal_decline_and_paid_zero_still_shuffle(self):
        self.run_case(announced=4, choose=False)
        self.run_case(announced=0, choose=False)

    def test_original_self_cast_reveal_rejects_absent_or_forged_x_before_materialization(self):
        self.assertEqual(7, self.run_case(announced=4, choose=True, check_receipts=True))

    def test_original_self_cast_nonland_reveal_excludes_an_artifact_land_and_replays(self):
        self.assertEqual(7, self.run_case(announced=4, choose=True, check_receipts=True, nonland=True))
