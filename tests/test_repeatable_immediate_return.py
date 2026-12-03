"""Original native repeatable return proof with independent occurrence targets."""
from common import fixture_card_named

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.linked_exile_return import _repeatable_exile_target_refs
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.pawprint_modes import FixedRepeatableModeChoices, PawprintModeBudget
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
CALL = "Fisher's Tall Tale"
BODY = "\n".join((
    "Choose three. You may choose the same mode more than once.",
    "• Target creature gets +0/+2 until end of turn.",
    "• Exile target nonland permanent. Then return that card to the battlefield tapped under its owner's control.",
    "• Draw a card.",
))
BOUNCE = "Fold the Mooring"
PERMANENT = "Glass Eel"
LAND = "Brackish Causeway"
FILLER = "Dock Calligrapher"


def fixture(folder):
    def card(index, name, types, rules="", **stats):
        return {"oracle_id": f"635e9faf-add2-4bf6-926c-ba61fbb3{index:04d}", "name": name,
                "type_line": types, "oracle_text": rules, "colors": [], "color_identity": [],
                "keywords": [], "mana_cost": "{0}", "cmc": 0, "layout": "normal",
                "legalities": {"commander": "legal"}, **stats}
    rows = [
        card(1, CALL, "Instant", BODY),
        card(2, BOUNCE, "Instant", "Return target creature to its owner's hand."),
        card(3, PERMANENT, "Artifact Creature — Fish", power="1", toughness="3"),
        card(4, LAND, "Land"),
        card(5, FILLER, "Creature — Human Artificer", power="2", toughness="3"),
    ]
    source = folder / "synthetic-catalog.json"
    source.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows}, ensure_ascii=False), encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(source, output)
    return output


def rejected(function, *args):
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError("An ineligible linked result was approved")


def controls(card, registry):
    ir = compile_oracle_card(card, capability_registry=registry, capability_profile=PROFILE)
    if ir.status != "exact":
        raise AssertionError([result.reason for result in ir.material_residuals])
    node, = ir.faces[0].nodes
    original = node.target_schema
    budget = FixedRepeatableModeChoices()
    budget.validate_schema(original)
    mods = [
        lambda mode: mode["groups"][0].pop("types_none"),
        lambda mode: mode["effects"][0]["spec"].update(timing="next_end_step"),
        lambda mode: mode["effects"][1].update(binding_id="blink:aaaaaaaaaaaaaaaaaaaaaaaa"),
        lambda mode: mode["effects"][0].update(cards="$source.zone_object"),
        lambda mode: mode["effects"][1]["spec"].update(controller="actor"),
        lambda mode: mode["effects"].append({"op": "draw", "player": "$controller", "count": 1}),
    ]
    for mutate in mods:
        altered = deepcopy(original)
        mutate(altered["modes"]["mode_2"])
        rejected(budget.validate_schema, altered)
    rejected(PawprintModeBudget().validate_schema, original)
    slots = budget.selected_schema(original, budget.selection(("mode_2", "mode_2_repeat_2", "mode_2_repeat_3")))
    scoped = tuple(tuple(effect["binding_id"] for effect in mode["effects"]) for mode in slots["modes"].values())
    assert all(exile == restore for exile, restore in scoped) and len({exile for exile, _ in scoped}) == 3
    assert original["modes"]["mode_2"]["effects"][0]["binding_id"] not in {key for key, _ in scoped}


def act(game, seat, action):
    outcome = game.act(f"pilot:{seat}", action)
    assert outcome.ok, outcome.summary


def advance(game, reached):
    for _ in range(32):
        if reached(game.state):
            return
        pending = game.state.pending_decision
        assert pending is not None and pending.kind == "priority", pending
        principal, = game.pending_principals()
        act(game, principal.rsplit(":", 1)[-1], {"action_id": "pass"})
    raise AssertionError("Priority did not reach the requested boundary")


def card_action(game, seat, action_id):
    candidates = game.packet(f"pilot:{seat}", full=True)["decision"]["legal_actions"]
    return next(row for row in candidates if row["id"] == action_id)


def setup(db, registry, label):
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in (CALL, BOUNCE, PERMANENT, LAND, FILLER)),
        capability_registry=registry, capability_profile=PROFILE, trust_level="provisional",
        promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in "ABC"}
    rows = (
        ("spell", "R1", CALL, "A", "A", "hand"),
        ("bounce", "R2", BOUNCE, "B", "B", "hand"),
        ("first", "R3", PERMANENT, "B", "C", "battlefield"),
        ("second", "R4", PERMANENT, "C", "B", "battlefield"),
        ("land", "R5", LAND, "A", "A", "battlefield"),
        ("draw", "R6", FILLER, "A", "A", "library"),
    )
    cards = {}
    for key, ref, name, owner, controller, zone in rows:
        printed = fixture_card_named(db, name)
        cards[key] = CardInstance(key, ref, printed.oracle_id, name, owner, controller, zone)
        players[controller if zone == "battlefield" else owner].zones[zone].append(key)
    state = GameState(
        game_id=f"original-repeatable-immediate-return-{label}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
        current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
        turn_sequence=1, started=True, phase="precombat_main", step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    program, = (program for program in semantics.programs_for_oracle(cards["spell"].oracle_id)
                if program.event == "resolve")
    binding = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert binding["strict"] and engine.semantic_program_is_current_trusted(program), binding
    engine._grant_priority("A")
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))


def run_case(db, registry, output, case):
    game = setup(db, registry, case)
    aliases = ["mode_2", "mode_2_repeat_2", "mode_3"]
    assert game.packet("pilot:B", full=True)["decision"] is None
    spell = card_action(game, "A", "cast:R1")
    option, = (row for row in spell["cost_options"] if row["id"] == "normal+repeatable_modes:" + ",".join(aliases))
    groups = [group["id"] for alias in aliases for group in option["target_schema"]["mode_schemas"][alias]["groups"]]
    assert len(groups) == len(set(groups)) == 2 and not any(option["requirements"].values())
    targets = ["R3", "R3" if case == "same_target" else "R4"]
    command = {"action_id": spell["id"], "cost_option": option["id"], "modes": aliases, "pay": "auto"}
    before = authoritative_state_hash(game.state)
    invalid = {**command, "targets": [{"group": group, "ref": target}
                                     for group, target in zip(groups, ("R3", "R5"), strict=True)]}
    assert not game.act("pilot:A", invalid).ok
    assert authoritative_state_hash(game.state) == before
    legitimate = {**command, "targets": [{"group": group, "ref": target}
                                       for group, target in zip(groups, targets, strict=True)]}
    act(game, "A", legitimate)
    item = game.state.stack[-1]
    assert item.modes == aliases and item.targets == targets
    ref = item.ref
    pending = output / (case + "-pending")
    state_hash = authoritative_state_hash(game.state)
    game.save(pending, include_review=False)
    game = CommanderSession.load(db, pending, verify_rules=True)
    assert authoritative_state_hash(game.state) == state_hash

    if case == "stale_target":
        advance(game, lambda state: state.priority_player == "B")
        act(game, "B", {"action_id": "cast:R2", "pay": "auto", "targets": ["R4"]})
        bounce_ref = game.state.stack[-1].ref
        advance(game, lambda state: all(row.ref != bounce_ref for row in state.stack))
        assert game.state.cards["second"].zone == "hand"

    advance(game, lambda state: all(row.ref != ref for row in state.stack))
    first, second = game.state.cards["first"], game.state.cards["second"]
    assert (first.zone, first.controller, first.tapped) == ("battlefield", "B", True)
    assert first.zone_change_counter == 2, (case, first.zone_change_counter)
    if case == "distinct_targets":
        assert (second.zone, second.controller, second.tapped) == ("battlefield", "C", True)
        assert second.zone_change_counter == 2
    elif case == "same_target":
        assert (second.zone, second.controller, second.tapped, second.zone_change_counter) == ("battlefield", "B", False, 0)
        schema = item.context["target_schema_override"]
        exile = schema["modes"]["mode_2_repeat_2"]["effects"][0]
        # Even if a lower-level caller still carried the old physical ref, the
        # authority was for first@0 and may not move first@2.
        assert _repeatable_exile_target_refs(game.engine, item, schema, {**exile, "cards": ["R3"]}) == ()
    else:
        assert (second.zone, second.owner) == ("hand", "C")
    assert game.state.cards["land"].zone_change_counter == 0
    assert game.state.cards["draw"].zone == "hand"
    complete = output / case
    game.save(complete, include_review=False)
    replay = replay_record(complete, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"replay": replay, "first": str(first.ref), "second": str(second.ref)}


class RepeatableImmediateReturnTests(unittest.TestCase):
    def test_distinct_occurrences_return_to_the_two_original_owners(self):
        self._native("distinct_targets", 4, "d72df8c3ae43dd4af930d272361b9968825ec07e5bc0355c15ffbe6c0e0a77fa")

    def test_stale_slot_does_not_stop_the_other_return_and_draw(self):
        self._native("stale_target", 9, "80e88ff629aa2a2a3251f9e43a3b8a1bcf511559dfb7effc24d24471df8794cf")

    def test_repeated_target_reference_does_not_follow_the_new_incarnation(self):
        self._native("same_target", 4, "186252aff092b2f0b702ed5ecfa0919b6477eb8243ab567efa515e5baf45887a")

    def _native(self, mode, commands, digest):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            with CardDatabase(fixture(output)) as db, _capability_validation_snapshot():
                registry = load_default_capability_registry()
                controls(fixture_card_named(db, CALL), registry)
                proof = run_case(db, registry, output, mode)["replay"]
        self.assertTrue(proof["ok"])
        self.assertEqual(proof["commands"], commands)
        self.assertEqual(proof["final_state_hash"], digest)
