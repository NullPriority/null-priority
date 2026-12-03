"""Focused original Equipment tests for player or battle combat damage."""
from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.trigger_condition_values import equipped_player_or_battle_combat_condition
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_discovery import semantic_event_condition_matches
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
GEAR = "Copper Survey Rod"
ATTACKER = "Nightline Scout"
BATTLE = "Siege of the Mill Gate"
WALKER = "Sorrel the Archivist"
CLAUSE = "Whenever equipped creature deals combat damage to a player or battle, create a Clue token."
BODY = "Equipped creature gets +0/+1.\n" + CLAUSE + "\nEquip {1}"


def fixture(folder):
    def card(index, name, types, text="", **stats):
        return {"oracle_id": f"aaa513bf-3f6b-48c0-b207-c6f7f160{index:04d}", "name": name,
                "type_line": types, "oracle_text": text, "colors": [], "color_identity": [],
                "keywords": ["Equip"] if name == GEAR else [], "mana_cost": "{0}", "cmc": 0,
                "layout": "normal", "legalities": {"commander": "legal"}, **stats}
    rows = [
        card(1, GEAR, "Artifact — Equipment", BODY),
        card(2, ATTACKER, "Creature — Human Scout", power="2", toughness="4"),
        card(3, BATTLE, "Battle — Siege", defense="4"),
        card(4, WALKER, "Planeswalker — Sorrel", loyalty="4"),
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
    trigger, = (node for face in ir.faces for node in face.nodes if node.event == "damage.dealt")
    assert trigger.event_condition == equipped_player_or_battle_combat_condition()
    assert trigger.target_schema is None and "attachment.reference.current_or_lki" in trigger.capability_dependencies
    assert len(ir.faces[0].nodes) >= 3
    previous = compile_oracle_card(replace(record, oracle_text=BODY.replace("a player or battle", "a player")),
                                  capability_registry=registry, capability_profile=PROFILE)
    assert previous.status == "exact", previous.material_residuals
    old, = (node for face in previous.faces for node in face.nodes if node.event == "damage.dealt")
    assert old.event_condition != trigger.event_condition
    for adjacent in (
        BODY.replace("equipped creature", "enchanted creature"),
        BODY.replace("deals combat damage", "deals damage"),
    ):
        changed = compile_oracle_card(replace(record, oracle_text=adjacent),
                                      capability_registry=registry, capability_profile=PROFILE)
        assert all(node.event_condition != trigger.event_condition
                   for face in changed.faces for node in face.nodes)


def act(game, principal, command):
    result = game.act(principal, command)
    assert result.ok, result.summary


def advance(game, reached):
    for _ in range(60):
        if reached(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None
        principal, = game.pending_principals()
        if decision.kind == "combat.blockers":
            act(game, principal, {"action_id": "block", "blocks": {}})
        else:
            assert decision.kind == "priority", (decision.kind, game.state.phase, game.state.step)
            act(game, principal, {"action_id": "pass"})
    raise AssertionError("Native combat did not reach the expected boundary")


def exact_dealer_controls(host, source, dealer, condition):
    good = {"source": dealer.ref, "source_object_id": dealer.object_id,
            "source_logical_object_id": dealer.logical_object_id, "source_zone": "battlefield",
            "source_types": ["creature"], "combat": True, "amount": 2,
            "target_kind": "permanent", "target_types": ["battle"]}
    assert semantic_event_condition_matches(host, condition, source=source, context=good)
    for bad in ({"target_types": ["planeswalker"]}, {"target_types": ["creature"]}, {"combat": False},
                {"source_logical_object_id": dealer.logical_object_id + "-stale"}, {"amount": 0}):
        assert not semantic_event_condition_matches(host, condition, source=source, context={**good, **bad})
    # These synthetic controls run before the saved initial checkpoint.
    # Restore the inverse attachment immediately after probing stale state.
    inverse = dealer.attachments
    dealer.attachments = []
    try:
        assert not semantic_event_condition_matches(host, condition, source=source, context=good)
    finally:
        dealer.attachments = inverse


def play(db, registry, folder, mode):
    names = (GEAR, ATTACKER, BATTLE, WALKER)
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in names), capability_registry=registry,
        capability_profile=PROFILE, trust_level="provisional", promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    players = {seat: PlayerState(seat, seat) for seat in ("A", "B", "C")}
    placements = [
        ("gear", "R1", GEAR, "A"),
        ("attacker", "R2", ATTACKER, "B"),
        ("battle", "R3", BATTLE, "A"),
        ("walker", "R4", WALKER, "C"),
    ]
    cards = {}
    for oid, ref, name, seat in placements:
        record = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, record.oracle_id, record.name, seat, seat, "battlefield")
        players[seat].zones["battlefield"].append(oid)
    cards["attacker"].acquired_control_turn_count = -1
    cards["battle"].battle_protector = "C"
    cards["battle"].counters["defense"] = 4
    cards["walker"].counters["loyalty"] = 4
    attach_objects(cards, cards["gear"], cards["attacker"], source_timestamp=1, players=players)
    state = GameState(
        game_id=f"original-equipped-combat-recipients-{mode}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B", "C"],
        active_player="B", last_normal_turn_player="B", current_turn=TurnEntry("original-other-turn", "B", False),
        turn_sequence=1, started=True, phase="combat", step="beginning_combat",
        phase_index=TURN_STEPS.index(("combat", "beginning_combat")),
    )
    engine = CommanderEngine(db, state, semantics)
    program, = (row for row in semantics.programs_for_oracle(cards["gear"].oracle_id)
                if row.event == "damage.dealt")
    ownership = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert ownership["strict"] and engine.semantic_program_is_current_trusted(program), ownership
    exact_dealer_controls(engine, cards["gear"], cards["attacker"], program.event_condition)
    engine._grant_priority("B")
    engine.pump()
    game = CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))
    target = {"player": "C", "battle": "R3", "planeswalker": "R4"}[mode]
    advance(game, lambda state: state.pending_decision is not None and state.pending_decision.kind == "combat.attackers")
    act(game, "pilot:B", {"action_id": "attack", "attackers": {"R2": target}})
    advance(game, lambda state: state.phase == "postcombat_main")
    damage = {
        "player": 40 - game.state.players["C"].life,
        "battle": 4 - game.state.cards["battle"].counters.get("defense", 0),
        "planeswalker": 4 - game.state.cards["walker"].counters.get("loyalty", 0),
    }
    assert damage == {kind: 2 if kind == mode else 0 for kind in damage}, damage
    tokens = [row for row in game.state.cards.values() if row.is_token]
    count = 0 if mode == "planeswalker" else 1
    assert len(tokens) == count, f"Expected {count} Equipment tokens in {mode}, found {len(tokens)}"
    assert all(token.controller == "A" and token.owner == "A" and token.zone == "battlefield"
               for token in tokens)
    tape = folder / mode
    game.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(game.state), replay
    return {"damage": damage, "equipment_controller_tokens": count, "replay": replay}


def _original_equipment_record():
    return CardRecord(
        oracle_id="aaa513bf-3f6b-48c0-b207-c6f7f1600001",
        name=GEAR, mana_cost="{0}", mana_value=0, type_line="Artifact — Equipment",
        oracle_text=BODY, power=None, toughness=None, loyalty=None, defense=None,
        colors=(), color_identity=(), keywords=("Equip",), produced_mana=(),
        layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class EquippedPlayerBattleDamageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()
        temporary = TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.db = CardDatabase(fixture(Path(temporary.name)))
        cls.addClassCleanup(cls.db.close)

    def play(self, mode, commands):
        with TemporaryDirectory() as temporary, _capability_validation_snapshot():
            result = play(self.db, self.registry, Path(temporary), mode)
        self.assertEqual(commands, result["replay"]["commands"])

    def test_equipped_player_battle_scope_preserves_the_previous_player_clause(self):
        compiler_controls(_original_equipment_record(), self.registry)

    def test_equipped_player_combat_damage_rewards_equipment_controller_and_replays(self):
        self.play("player", 19)

    def test_equipped_battle_combat_damage_rewards_equipment_controller_and_replays(self):
        self.play("battle", 19)

    def test_equipped_planeswalker_combat_damage_has_no_battle_reward_and_replays(self):
        self.play("planeswalker", 16)
