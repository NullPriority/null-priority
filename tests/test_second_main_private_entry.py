"""Original native and replay evidence for second-main private permanent entry."""
from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.extra_combat_model import LATER_MAIN_PHASE_FIELD
from quorune.hand_entry_queries import PERMANENT_TYPES, decode_hand_entry_queries, permanent_hand_entry_query
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.trigger_source_information import recheck_original_source_tap
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
WATCH = "Sedgeway Gate Tender"
ARTIFACT = "Cairn Signal Box"
BATTLE = "Highford Crossing"
CREATURE = "Mosswatch Scout"
ENCHANTMENT = "Lattice Evening"
LAND = "Shale Landing"
WALKER = "Harbor Essayist"
SORCERY = "Sunlit Account"
BOUNCE = "Trail Reversal"
TAP = "Winter Counterweight"
UNTAP = "Morning Reset"
ABILITY = (
    "At the beginning of your second main phase, if this creature is tapped, "
    "you may put a permanent card from your hand onto the battlefield."
)
ENTRY_CAP = "zone.move.fixed_private_hand_choice"
GATE_CAP = "trigger.condition.fixed_public_state"


def fixture(folder):
    def card(index, name, types, rules="", keys=(), **stats):
        return {"oracle_id": f"7931f70a-a845-4136-9a75-5ca9b561{index:04d}", "name": name,
                "type_line": types, "oracle_text": rules, "mana_cost": "{0}", "cmc": 0,
                "keywords": list(keys), "layout": "normal", "colors": [], "color_identity": [],
                "legalities": {"commander": "legal"}, **stats}
    rows = [
        card(1, WATCH, "Creature — Merfolk Scout", "Flash\n" + ABILITY, ("Flash",), power="1", toughness="4"),
        card(2, ARTIFACT, "Artifact"),
        card(3, BATTLE, "Battle — Siege", defense="4"),
        card(4, CREATURE, "Creature — Scout", power="1", toughness="2"),
        card(5, ENCHANTMENT, "Enchantment"),
        card(6, LAND, "Land"),
        card(7, WALKER, "Planeswalker — Clerk", loyalty="2"),
        card(8, SORCERY, "Legendary Sorcery"),
        card(9, BOUNCE, "Instant", "Return target creature to its owner's hand."),
        card(10, TAP, "Instant", "Tap target creature."),
        card(11, UNTAP, "Instant", "Untap target creature."),
    ]
    path = folder / "synthetic-catalog.json"
    path.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows},
                               ensure_ascii=False), encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(path, output)
    return output


def compiler_controls(record, registry):
    ir = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
    assert ir.status == "exact", ir.material_residuals
    node, = (node for face in ir.faces for node in face.nodes if node.event == "step.begin")
    assert {ENTRY_CAP, GATE_CAP} <= set(node.capability_dependencies)
    assert node.target_schema is None
    query, = decode_hand_entry_queries(node.effects[0]["query"])
    assert query == permanent_hand_entry_query() and query.types_any == PERMANENT_TYPES
    for invalid in (
        {**query.canonical_dict(), "zones": ["library"]},
        {**query.canonical_dict(), "types_any": [*PERMANENT_TYPES, "instant"]},
        {**query.canonical_dict(), "controller": "$opponent"},
    ):
        try:
            decode_hand_entry_queries(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("A different private hand query was admitted")
    nonpermanent = replace(record, oracle_text=record.oracle_text.replace("a permanent card", "a sorcery card"))
    bad = compile_oracle_card(nonpermanent, capability_registry=registry, capability_profile=PROFILE)
    assert bad.status != "exact"


def act(game, seat, command):
    outcome = game.act(f"pilot:{seat}", command)
    assert outcome.ok, outcome.summary


def advance(game, reached):
    for _ in range(24):
        if reached(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None and decision.kind == "priority", decision
        actor, = game.pending_principals()
        act(game, actor.removeprefix("pilot:"), {"action_id": "pass"})
    raise AssertionError("Priority did not reach the required boundary")


def cast(game, seat, reference, targets=None):
    advance(game, lambda state: state.priority_player == seat)
    act(game, seat, {"action_id": f"cast:{reference}", "pay": "auto", **({"targets": targets} if targets else {})})
    return game.state.stack[-1].ref


def resolve(game, reference):
    advance(game, lambda state: all(item.ref != reference for item in state.stack)
            or (state.pending_decision is not None and state.pending_decision.kind == "semantic.choice"))


def setup(db, registry, mode):
    semantics = SemanticRegistry(include_builtin_packs=False)
    names = (WATCH, ARTIFACT, BATTLE, CREATURE, ENCHANTMENT, LAND, WALKER, SORCERY, BOUNCE, TAP, UNTAP)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in names),
        capability_registry=registry, capability_profile=PROFILE, trust_level="provisional",
        promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in ("A", "B")}
    configs = [
        ("watch", "R1", WATCH, "A", "battlefield"),
        ("artifact", "R2", ARTIFACT, "A", "hand"),
        ("battle", "R3", BATTLE, "A", "hand"),
        ("creature", "R4", CREATURE, "A", "hand"),
        ("enchantment", "R5", ENCHANTMENT, "A", "hand"),
        ("land", "R6", LAND, "A", "hand"),
        ("walker", "R7", WALKER, "A", "hand"),
        ("sorcery", "R8", SORCERY, "A", "hand"),
        ("foreign", "R9", ARTIFACT, "B", "hand"),
        ("bounce", "R10", BOUNCE, "B", "hand"),
        ("tap", "R11", TAP, "B", "hand"),
        ("untap", "R12", UNTAP, "B", "hand"),
    ]
    cards = {}
    for oid, ref, name, actor, zone in configs:
        record = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, record.oracle_id, record.name, actor, actor, zone)
        players[actor].zones[zone].append(oid)
    cards["watch"].tapped = mode != "late_tap"
    active = "B" if mode == "opponent_main" else "A"
    phase, step = ("beginning", "draw") if mode == "first_main" else ("combat", "end_combat")
    state = GameState(
        game_id=f"original-second-main-entry-{mode}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B"],
        current_turn=TurnEntry("original-turn", active, False), active_player=active, last_normal_turn_player=active,
        turn_sequence=1, started=True, phase=phase, step=step, phase_index=TURN_STEPS.index((phase, step)),
    )
    if mode == "later_main":
        state.inserted_main_phase_count = 1
    engine = CommanderEngine(db, state, semantics)
    program, = (row for row in semantics.programs_for_oracle(cards["watch"].oracle_id)
                if row.event == "step.begin")
    bound = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert bound["strict"], bound
    assert engine.semantic_program_is_current_trusted(program)
    engine._grant_priority(active)
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state)), program


def native_case(db, registry, folder, mode):
    game, program = setup(db, registry, mode)
    phase = "precombat_main" if mode == "first_main" else "postcombat_main"
    advance(game, lambda state: (state.phase, state.step) == (phase, "main"))
    items = [item for item in game.state.stack if item.semantic_key == program.key]
    selected = None
    if mode in {"first_main", "opponent_main", "later_main", "late_tap"}:
        assert not items
        if mode == "late_tap":
            resolve(game, cast(game, "B", "R11", ["R1"]))
            assert game.state.cards["watch"].tapped
            assert not [item for item in game.state.stack if item.semantic_key == program.key]
        assert game.state.cards["artifact"].zone == "hand"
    else:
        item, = items
        original = game.state.cards["watch"].logical_object_id
        assert item.context["source_logical_object_id"] == original
        assert item.context["phase"] == "postcombat_main" and LATER_MAIN_PHASE_FIELD not in item.context
        if mode == "live_artifact":
            for wrong in (
                {"player": "B"}, {"phase": "precombat_main"}, {LATER_MAIN_PHASE_FIELD: True}, {"step": "draw"},
            ):
                try:
                    recheck_original_source_tap(
                        game.engine, {**item.context, **wrong}, event=program.event, controller="A",
                        source_object_id="watch", expected_tapped=True, program=program,
                    )
                except ValueError:
                    pass
                else:
                    raise AssertionError("A substituted second-main occurrence was accepted")
        if mode == "response_untap":
            resolve(game, cast(game, "B", "R12", ["R1"]))
            assert not game.state.cards["watch"].tapped
            resolve(game, item.ref)
            assert not game.state.stack and game.state.pending_decision.kind == "priority"
        else:
            if mode == "departed_returned":
                resolve(game, cast(game, "B", "R10", ["R1"]))
                assert game.state.cards["watch"].zone == "hand"
                resolve(game, cast(game, "A", "R1"))
                assert game.state.cards["watch"].logical_object_id != original and not game.state.cards["watch"].tapped
                occurrence, = (current for current in game.state.stack if current.ref == item.ref)
                assert occurrence.context["original_source_tap_status"]["departure_tapped"] is True
            resolve(game, item.ref)
            assert game.state.pending_decision.kind == "semantic.choice", "The original tapped source must offer the private choice"
            assert tuple(game.pending_principals()) == ("pilot:A",)
            actor = game.packet("pilot:A", full=True)["decision"]
            eligible = {row["id"] for row in actor["ctx"]["objects"]}
            assert eligible == {"R2", "R3", "R4", "R5", "R6", "R7"}, f"Expected exactly six eligible permanent references, got {sorted(eligible)}"
            for principal in ("pilot:B", "spectator"):
                packet = game.packet(principal, full=True)
                assert packet["decision"] is None and "hand" not in packet["state"]["players"]["A"]
                assert '"R2"' not in json.dumps(packet, ensure_ascii=False)
            before = authoritative_state_hash(game.state)
            for seat, ref in (("A", "R8"), ("A", "R9"), ("B", "R2")):
                rejected = game.act(f"pilot:{seat}", {"action_id": "choose", "card": ref})
                assert not rejected.ok and authoritative_state_hash(game.state) == before
            pending_tape = folder / f"{mode}-pending"
            game.save(pending_tape, include_review=False)
            game = CommanderSession.load(db, pending_tape, verify_rules=True)
            assert authoritative_state_hash(game.state) == before
            land_plays = game.state.players["A"].land_plays_remaining
            if mode == "decline":
                act(game, "A", {"action_id": "choose"})
                assert game.state.cards["artifact"].zone == "hand"
            else:
                selected, ref = ("land", "R6") if mode == "departed_returned" else ("artifact", "R2")
                act(game, "A", {"action_id": "choose", "card": ref})
                assert game.state.cards[selected].zone == "battlefield" and not game.state.cards[selected].tapped
                assert game.state.players["A"].land_plays_remaining == land_plays

    tape = folder / mode
    game.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"native_replay": replay, "selected": selected, "land_plays_remaining": game.state.players["A"].land_plays_remaining}


def _original_record():
    return CardRecord(
        oracle_id="7931f70a-a845-4136-9a75-5ca9b5610001",
        name=WATCH, mana_cost="{0}", mana_value=0,
        type_line="Creature — Merfolk Scout", oracle_text="Flash\n" + ABILITY,
        power="1", toughness="4", loyalty=None, defense=None,
        colors=(), color_identity=(), keywords=("Flash",), produced_mana=(),
        layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class SecondMainPrivateEntryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.db = CardDatabase(fixture(Path(temporary.name)))
        cls.addClassCleanup(cls.db.close)

    def play(self, mode, commands):
        with TemporaryDirectory() as temporary, _capability_validation_snapshot():
            answer = native_case(self.db, self.registry, Path(temporary), mode)
        self.assertEqual(commands, answer["native_replay"]["commands"])

    def test_second_main_permanent_entry_compiler_uses_closed_private_query(self):
        compiler_controls(_original_record(), self.registry)

    def test_second_main_permanent_entry_private_choice_reloads_and_remains_optional(self):
        self.play("live_artifact", 5)
        self.play("decline", 5)

    def test_second_main_permanent_entry_preserves_departed_tap_across_reentry(self):
        self.play("departed_returned", 12)

    def test_second_main_permanent_entry_denies_untap_and_late_tap(self):
        self.play("response_untap", 8)
        self.play("late_tap", 6)

    def test_second_main_permanent_entry_excludes_first_later_and_foreign_main(self):
        for mode in ("first_main", "later_main", "opponent_main"):
            with self.subTest(mode=mode):
                self.play(mode, 2)
