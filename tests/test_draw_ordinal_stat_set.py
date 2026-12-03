"""Original replay witnesses for a committed draw ordinal and a locked public recipient set."""
from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.player_result_events import CardDrawEvent
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.draw_ordinal_stat_set import (
    CAPABILITY, EVENT, FIELD, DrawOrdinalStatSet, capture_draw_ordinal_stat_source,
)
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
MATCHED = "Tern Ledger, Pass Keeper"
OUTSIDE = "Larch Ledger, Night Keeper"
DRAW_THREE = "Long Mile Calendar"
DRAW_TWO = "Short Mile Calendar"
MEMBER = "Ridge Pack Horse"
OTHER = "Grove Young Cat"
BOUNCE = "Trail Suspension"
SECOND = "Silver Surveyor"


def source_rule(short_name, ordinal="fifth"):
    return (
        f"Whenever you draw your {ordinal} card each turn, {short_name} and Horses you control each get "
        "+X/+X until end of turn, where X is the number of cards in your hand."
    )


def _original_record():
    return CardRecord(
        oracle_id="15bb3c34-1dd8-4499-92a7-7e0b60c74001",
        name=MATCHED, mana_cost="{0}", mana_value=0,
        type_line="Legendary Creature — Horse", oracle_text=source_rule("Tern Ledger"),
        power="2", toughness="3", loyalty=None, defense=None,
        colors=(), color_identity=(), keywords=(), produced_mana=(),
        layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


def fixture(folder):
    def row(index, name, types, rules, *, keywords=()):
        value = {"name": name, "type_line": types, "oracle_text": rules,
                 "oracle_id": f"15bb3c34-1dd8-4499-92a7-7e0b60c7400{index}", "mana_cost": "{0}", "cmc": 0,
                 "keywords": list(keywords), "layout": "normal", "colors": [], "color_identity": [],
                 "legalities": {"commander": "legal"}}
        if "Creature" in types:
            value.update(power="2", toughness="3")
        return value
    rows = [
        row(1, MATCHED, "Legendary Creature — Horse", "Flash\n" + source_rule("Tern Ledger"), keywords=("Flash",)),
        row(2, OUTSIDE, "Legendary Creature — Cat", "Flash\n" + source_rule("Larch Ledger"), keywords=("Flash",)),
        row(3, DRAW_THREE, "Instant", "Draw three cards."),
        row(4, DRAW_TWO, "Instant", "Draw two cards."),
        row(5, MEMBER, "Creature — Horse", "Flash", keywords=("Flash",)),
        row(6, OTHER, "Creature — Cat", ""),
        row(7, BOUNCE, "Instant", "Return target creature to its owner's hand."),
        row(8, SECOND, "Artifact", "Whenever you draw your second card each turn, you gain 1 life."),
    ]
    path = folder / "synthetic-catalog.json"
    path.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows}, ensure_ascii=False),
                    encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(path, output)
    return output


def compile_controls(record, registry):
    for ordinal, counted in (("third", 3), ("fifth", 5), ("tenth", 10), ("second", 2)):
        compiled = compile_oracle_card(replace(record, oracle_text=source_rule("Tern Ledger", ordinal)),
                                     capability_registry=registry, capability_profile=PROFILE)
        assert compiled.status == "exact", compiled.material_residuals
        node, = compiled.faces[0].nodes
        assert node.event == EVENT and node.event_condition == DrawOrdinalStatSet(counted, "horse").condition()
        assert node.effects[0][FIELD]["ordinal"] == counted and node.target_schema is None

    text = source_rule("Tern Ledger")
    for old, changed in (
        ("fifth", "eleventh"),
        ("Tern Ledger", "Another original object"),
        ("Horses you control", "Horses an opponent controls"),
        ("your hand", "your graveyard"),
        ("cards in", "creature cards in"),
    ):
        compiled = compile_oracle_card(replace(record, oracle_text=text.replace(old, changed)),
                                     capability_registry=registry, capability_profile=PROFILE)
        assert all(CAPABILITY not in node.capability_dependencies
                   for face in compiled.faces for node in face.nodes), (old, changed)
    try:
        DrawOrdinalStatSet.from_effect({"op": "modify_all_matching_permanents_until_end_of_turn",
                                        FIELD: {"schema_version": 1, "ordinal": True, "subtype": "horse"}})
    except ValueError:
        pass
    else:
        raise AssertionError("The ordinal must be a real integer")


def act(game, seat, command):
    reply = game.act(f"pilot:{seat}", command)
    assert reply.ok, reply.summary


def advance(game, reached):
    for _ in range(20):
        if reached(game.state):
            return
        active = game.state.pending_decision
        assert active is not None and active.kind == "priority", active
        actor, = game.pending_principals()
        act(game, actor.removeprefix("pilot:"), {"action_id": "pass"})
    raise AssertionError("Native priority did not reach a required boundary")


def cast(game, seat, ref, targets=None):
    advance(game, lambda state: state.priority_player == seat)
    act(game, seat, {"action_id": f"cast:{ref}", "pay": "auto", **({"targets": targets} if targets else {})})
    return game.state.stack[-1].ref


def resolve(game, ref):
    advance(game, lambda state: all(item.ref != ref for item in state.stack))


def setup(db, registry, mode):
    semantics = SemanticRegistry(include_builtin_packs=False)
    names = (MATCHED, OUTSIDE, DRAW_THREE, DRAW_TWO, MEMBER, OTHER, BOUNCE, SECOND)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in names), capability_registry=registry,
        capability_profile=PROFILE, trust_level="provisional", promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in ("A", "B")}
    configs = [
        ("source", "R1", OUTSIDE if mode == "stale_nonmember" else MATCHED, "A", "hand"),
        ("draw_first", "R2", DRAW_THREE, "A", "hand"),
        ("draw_turn", "R3", DRAW_THREE, "A", "hand"),
        ("draw_extra", "R4", DRAW_TWO, "A", "hand"),
        ("late", "R5", MEMBER, "A", "hand"),
        ("member", "R6", MEMBER, "A", "battlefield"),
        ("other", "R7", OTHER, "A", "battlefield"),
        ("foreign", "R8", MEMBER, "B", "battlefield"),
        ("second", "R9", SECOND, "A", "battlefield"),
        ("bounce", "R10", BOUNCE, "B", "hand"),
        *((f"filler{index}", f"L{index}", OTHER, "A", "library") for index in range(12)),
    ]
    cards = {}
    for oid, ref, name, actor, zone in configs:
        printed = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, printed.oracle_id, printed.name, actor, actor, zone)
        players[actor].zones[zone].append(oid)
    state = GameState(
        game_id="synthetic-draw-ordinal-stat-set",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B"],
        current_turn=TurnEntry("synthetic-other-turn", "B", False), last_normal_turn_player="B", active_player="B",
        turn_sequence=1, started=True, phase="precombat_main", step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    program, = (row for row in semantics.programs_for_oracle(cards["source"].oracle_id)
                if CAPABILITY in row.capability_dependencies)
    bound = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert bound["strict"], bound
    assert engine.semantic_program_is_current_trusted(program)
    engine._grant_priority("B")
    engine.pump()
    return CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state)), program


def run_case(db, registry, mode, folder):
    game, program = setup(db, registry, mode)
    engine = game.engine
    dispatch = engine._dispatch_semantic_event
    seen = []
    hand_at_ordinal = []

    def inspect_draw(event, context, **kwargs):
        if event in {EVENT, "card.second_draw"} and context["player"] == "A":
            assert set(context) == {"player", "draw_ordinal", "in_own_draw_step", "draw_step_ordinal"}
            seen.append((event, context["draw_ordinal"]))
            if event == EVENT and context["draw_ordinal"] == 5:
                hand_at_ordinal.append(len(game.state.players["A"].zones["hand"]))
        return dispatch(event, context, **kwargs)

    with patch.object(engine, "_dispatch_semantic_event", side_effect=inspect_draw):
        resolve(game, cast(game, "A", "R2"))
        # The previous second-draw fixture still uses its existing alias and resolves once.
        alias, = (item for item in game.state.stack if item.source_object_id == "second")
        resolve(game, alias.ref)
        assert game.state.players["A"].life == 41
        if mode != "absent_at_ordinal":
            resolve(game, cast(game, "A", "R1"))
        resolve(game, cast(game, "A", "R3"))
        triggered = [item for item in game.state.stack if item.semantic_key == program.key]
        if mode == "absent_at_ordinal":
            assert not triggered
            resolve(game, cast(game, "A", "R1"))
            resolve(game, cast(game, "A", "R4"))
            assert not [item for item in game.state.stack if item.semantic_key == program.key]
            assert not game.state.continuous_effects
            amount = 0
        else:
            item, = triggered
            assert item.controller == "A" and game.state.active_player == "B"
            assert item.context["draw_ordinal"] == 5
            audience = game.packet("spectator", full=True)
            assert audience["decision"] is None
            public_actor = audience["state"]["players"]["A"]
            assert "hand" not in public_actor and "known_hand" not in public_actor
            assert public_actor["hand_n"] == len(game.state.players["A"].zones["hand"])
            assert item.context["source_logical_object_id"] == game.state.cards["source"].logical_object_id
            try:
                capture_draw_ordinal_stat_source(
                    game.state.cards["source"], program, EVENT,
                    {**CardDrawEvent("A", 5, False, None).semantic_context(), "card": "private-test"},
                )
            except ValueError:
                pass
            else:
                raise AssertionError("The semantic receipt must stay free of card identity")
            for wrong in (
                replace(program, event="card.second_draw"),
                replace(program, event_condition={"field": "draw_ordinal", "op": "eq", "value": 5}),
                replace(program, effects=[{**program.effects[0], "power": 99}]),
                replace(program, effects=[DrawOrdinalStatSet(1, "horse").effect()],
                        event_condition={"all": [{"field": "player", "op": "eq", "value": "$source.controller"},
                                                 {"field": "draw_ordinal", "op": "eq", "value": True}]}),
            ):
                assert not bind_semantic_program_runtime(wrong, capability_registry=registry, profile=PROFILE)["strict"]
            before = authoritative_state_hash(game.state)
            refused = game.act("pilot:A", {"action_id": "cast:R10", "pay": "auto"})
            assert not refused.ok and authoritative_state_hash(game.state) == before
            if mode in {"stale_nonmember", "stale_member"}:
                original_id = game.state.cards["source"].logical_object_id
                resolve(game, cast(game, "B", "R10", ["R1"]))
                resolve(game, cast(game, "A", "R1"))
                assert game.state.cards["source"].logical_object_id != original_id
            resolve(game, cast(game, "A", "R4"))
            amount = len(game.state.players["A"].zones["hand"])
            assert amount == 9 and hand_at_ordinal == [7]
            resolve(game, item.ref)
            def power(oid):
                return int(engine._effective_card_data(game.state.cards[oid])["power"])
            member_power = power("member")
            assert member_power == 2 + amount, f"Expected subtype power {2 + amount}, got {member_power}"
            assert power("source") == (2 if mode == "stale_nonmember" else 2 + amount)
            assert power("other") == power("foreign") == 2
            late = cast(game, "A", "R5")
            resolve(game, late)
            assert len(game.state.players["A"].zones["hand"]) == amount - 1
            assert power("member") == 2 + amount and power("late") == 2
    assert [ordinal for event, ordinal in seen if event == EVENT] == list(range(1, 9))
    assert [(event, ordinal) for event, ordinal in seen if event == "card.second_draw"] == [("card.second_draw", 2)]
    folder.mkdir()
    game.save(folder, include_review=False)
    replay = replay_record(folder, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"replay": replay, "amount_at_resolution": amount, "committed_ordinals": seen, "active_player": "B"}


class DrawOrdinalStatSetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.db = CardDatabase(fixture(Path(temporary.name)))
        cls.addClassCleanup(cls.db.close)

    def play(self, mode, commands):
        with TemporaryDirectory() as temporary, _capability_validation_snapshot():
            result = run_case(self.db, self.registry, mode, Path(temporary) / "record")
        self.assertEqual(commands, result["replay"]["commands"])

    def test_draw_ordinal_stat_set_overlapping_source_locks_one_modifier(self):
        self.play("overlap", 24)

    def test_draw_ordinal_stat_set_stale_nonmember_leaves_other_recipients(self):
        self.play("stale_nonmember", 31)

    def test_draw_ordinal_stat_set_reentered_member_qualifies_independently(self):
        self.play("stale_member", 31)

    def test_draw_ordinal_stat_set_absent_source_cannot_catch_up(self):
        self.play("absent_at_ordinal", 18)

    def test_draw_ordinal_stat_set_compiler_uses_its_exact_verified_authority(self):
        record = _original_record()
        compile_controls(record, self.registry)
        raw = json.loads(Path("quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [capability for capability in raw["capabilities"] if capability["id"] != CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertTrue(withheld.closure(("trigger.event.normalized_card_draw",), profile=PROFILE).trusted)
        blocked = compile_oracle_card(record, capability_registry=withheld, capability_profile=PROFILE)
        self.assertNotEqual("exact", blocked.status)
        self.assertIn(
            "capability:missing:" + CAPABILITY,
            {blocker for residual in blocked.material_residuals for blocker in residual.blockers},
        )
