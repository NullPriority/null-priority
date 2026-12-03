"""Original native evidence for an attached source returning to its owner's hand."""
from common import fixture_card_named

from copy import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.attachment_source_return_model import (
    CAPABILITY, SOURCE_FIELD, AttachmentDepartureSource, AttachmentSourceReturnSpec,
    compile_attachment_source_return_body, validate_attachment_source_return,
)
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
AURA = "Rainline Mantle"
BODY = "Azure Loom Porter"
REMOVAL = "Hollow Mill Collapse"
EXILE = "Ridgegate Seal"
PRIVATE = "Switchyard Schematic"


def fixture(folder):
    def card(number, name, type_line, text, keywords=()):
        out = {"name": name, "oracle_id": f"2334005a-49ce-4f92-a87d-3611625b820{number}",
               "type_line": type_line, "oracle_text": text, "mana_cost": "{0}", "cmc": 0,
               "colors": [], "color_identity": [], "keywords": list(keywords), "layout": "normal",
               "legalities": {"commander": "legal"}}
        if "Creature" in type_line:
            out.update(power="2", toughness="3")
        return out
    rows = [
        card(1, AURA, "Enchantment — Aura",
             "Flash\nEnchant creature\nEnchanted creature gets +0/+1.\n"
             "When enchanted creature dies, return this card to its owner’s hand.",
             ("Flash", "Enchant")),
        card(2, BODY, "Artifact Creature — Construct", ""),
        card(3, REMOVAL, "Instant", "Destroy target creature."),
        card(4, EXILE, "Instant", "Exile target card from a graveyard."),
        card(5, PRIVATE, "Artifact", ""),
    ]
    source = folder / "synthetic-catalog.json"
    source.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows},
                                 ensure_ascii=False), encoding="utf-8")
    output = folder / "synthetic-catalog.sqlite3"
    build_fixture_database(source, output)
    return output


def controls():
    v1 = (("controller", "immediate", False), ("any", "next_end_step", False), ("any", "immediate", True))
    for graveyard, timing, transformed in v1:
        spec = AttachmentSourceReturnSpec(graveyard, timing, transformed)
        previous = {"schema_version": 1, "graveyard_scope": graveyard, "timing": timing, "transformed": transformed}
        assert spec.to_dict() == previous and AttachmentSourceReturnSpec.from_dict(previous) == spec
        assert validate_attachment_source_return(spec.effect(), compiled=True) == spec
    spec = compile_attachment_source_return_body("return this card to its owner’s hand.")
    assert spec.destination == "hand" and spec.schema_version == 2
    assert "attachment.aura.simple_object" not in spec.capabilities
    assert validate_attachment_source_return(spec.effect(), compiled=True) == spec
    assert AttachmentSourceReturnSpec.from_dict(spec.to_dict()) == spec
    for raw in (
        {key: value for key, value in spec.to_dict().items() if key != "destination"},
        {**spec.to_dict(), "schema_version": 1},
        {**spec.to_dict(), "graveyard_scope": "controller"},
        {**spec.to_dict(), "timing": "next_end_step"},
        {**spec.to_dict(), "transformed": True},
    ):
        try:
            AttachmentSourceReturnSpec.from_dict(raw)
        except ValueError:
            pass
        else:
            raise AssertionError("An unrepresented return was admitted")
    for body in (
        "you may return this card to its owner's hand.",
        "return this card to your hand.",
        "return target Aura to its owner's hand.",
    ):
        assert compile_attachment_source_return_body(body) is None
    link = AttachmentDepartureSource("aura", "R1", "aura@0", 0, "A")
    effect = {**spec.effect(), "source": link.to_dict(), "_aura_target_ref": "R2"}
    try:
        validate_attachment_source_return(effect)
    except ValueError:
        return
    raise AssertionError("Hand returns cannot introduce an Aura-entry choice")


def act(game, seat, command):
    result = game.act(f"pilot:{seat}", command)
    assert result.ok, result.summary


def advance(game, reached):
    for _ in range(24):
        if reached(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None and decision.kind == "priority", decision
        actor, = game.pending_principals()
        act(game, actor.removeprefix("pilot:"), {"action_id": "pass"})
    raise AssertionError("Priority did not reach the requested boundary")


def cast(game, seat, reference, target):
    advance(game, lambda current: current.priority_player == seat)
    act(game, seat, {"action_id": f"cast:{reference}", "pay": "auto", "targets": [target]})
    return game.state.stack[-1].ref


def resolve(game, reference):
    advance(game, lambda current: all(item.ref != reference for item in current.stack))


def play(db, registry, folder, mode):
    record = fixture_card_named(db, AURA)
    oracle = compile_oracle_card(record, capability_registry=registry, capability_profile=PROFILE)
    assert oracle.status == "exact", oracle.material_residuals
    printed, = (node for face in oracle.faces for node in face.nodes if CAPABILITY in node.capability_dependencies)
    assert printed.event == "creature.dies" and printed.target_schema is None
    assert printed.effects[0]["attachment_return"]["destination"] == "hand"
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in (AURA, BODY, REMOVAL, EXILE, PRIVATE)),
        capability_registry=registry, capability_profile=PROFILE, trust_level="provisional",
        promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    program, = (semantic for semantic in semantics.programs_for_oracle(record.oracle_id)
                if CAPABILITY in semantic.capability_dependencies)
    admission = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert admission["strict"], admission
    players = {seat: PlayerState(seat, seat) for seat in ("A", "B", "C")}
    aura_controller = "A" if mode == "unresolved" else "B"
    aura_origin = "hand" if mode == "unresolved" else "battlefield"
    configs = [
        ("aura", "R1", AURA, "A", aura_controller, aura_origin),
        ("body", "R2", BODY, "B", "B", "battlefield"),
        ("removal", "R3", REMOVAL, "C", "C", "hand"),
        ("exile", "R4", EXILE, "C", "C", "hand"),
        ("concealed", "R5", PRIVATE, "A", "A", "hand"),
    ]
    cards = {}
    for oid, ref, name, owner, controller, zone in configs:
        row = fixture_card_named(db, name)
        cards[oid] = CardInstance(oid, ref, row.oracle_id, row.name, owner, controller, zone)
        players[controller].zones[zone].append(oid)
    if mode != "unresolved":
        attach_objects(cards, cards["aura"], cards["body"], source_timestamp=1, players=players)
    state = GameState(
        game_id=f"original-attachment-return-{mode}",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=["A", "B", "C"],
        current_turn=TurnEntry("synthetic-third-seat-turn", "C", False),
        last_normal_turn_player="C", active_player="C", turn_sequence=1, started=True,
        phase="precombat_main", step="main", phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    assert engine.semantic_program_is_current_trusted(program)
    engine._grant_priority("C")
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))
    before = authoritative_state_hash(engine.state)
    denied = session.act("pilot:B", {"action_id": "cast:R3", "pay": "auto", "targets": ["R2"]})
    assert not denied.ok and authoritative_state_hash(engine.state) == before
    original_age = engine.state.cards["aura"].zone_change_counter
    pending_aura = cast(session, "A", "R1", "R2") if mode == "unresolved" else None
    resolve(session, cast(session, "C", "R3", "R2"))
    assert engine.state.cards["body"].zone == "graveyard"
    pending = [item for item in engine.state.stack if item.semantic_key == program.key]
    if mode == "unresolved":
        assert not pending
        resolve(session, pending_aura)
        assert engine.state.cards["aura"].zone == "graveyard"
        assert not engine.state.stack
    else:
        trigger, = pending
        assert trigger.controller == "B" and not trigger.targets
        link = AttachmentDepartureSource.from_dict(trigger.context[SOURCE_FIELD])
        assert link.owner == "A" and link.battlefield_counter == original_age
        aura = engine.state.cards["aura"]
        assert aura.zone == "graveyard" and link.matches_first_graveyard(aura)
        later_copy = copy(aura)
        later_copy.zone_change_counter += 2
        assert not link.matches_first_graveyard(later_copy)
        if mode == "exiled":
            resolve(session, cast(session, "C", "R4", "R1"))
            assert engine.state.cards["aura"].zone == "exile"
        resolve(session, trigger.ref)
        final = engine.state.cards["aura"].zone
        expected = "hand" if mode == "borrowed" else "exile"
        assert final == expected, f"Expected original Aura in {expected}, found {final}"
        assert "aura" not in engine.state.players["B"].zones["hand"]
    owner_view = session.packet("pilot:A", full=True)["state"]["players"]["A"]
    owner_objects = {card["id"] for card in owner_view["hand"]}
    assert "R5" in owner_objects
    assert ("R1" in owner_objects) == (mode == "borrowed")
    for principal in ("pilot:B", "pilot:C", "spectator"):
        foreign = session.packet(principal, full=True)["state"]["players"]["A"]
        assert "hand" not in foreign
        assert "R5" not in {card["id"] for card in foreign.get("known_hand", ())}
    tape = folder / mode
    session.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(engine.state), replay
    return {"mode": mode, "result_zone": engine.state.cards["aura"].zone, "replay": replay}


class SyntheticAttachmentOwnerHandTests(unittest.TestCase):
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

    def test_synthetic_attachment_owner_hand_preserves_v1_and_closes_v2(self):
        controls()

    def test_synthetic_borrowed_attachment_returns_to_owner_hand_and_replays(self):
        self.play("borrowed", 7)

    def test_synthetic_attachment_owner_hand_ignores_exiled_incarnation_and_replays(self):
        self.play("exiled", 11)

    def test_synthetic_attachment_spell_has_no_death_return_before_entry_and_replays(self):
        self.play("unresolved", 11)
