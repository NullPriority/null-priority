"""Original controller-upkeep ordered private surveil and optional transform witness."""
from common import fixture_card_identified, fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.transform_capability_shapes import POST_SURVEIL_TRANSFORM_CAPABILITY, POST_SURVEIL_TRANSFORM_VERSION
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


SOURCE_TEXT = 'At the beginning of your upkeep, surveil 2. Then if there are three or more cards in your graveyard, you may transform this creature.'
profile = "commander_review"
front = "Cloudwell Tally Frame"
back = "Cloudwell Verdict Vessel"
blink_name = "Return Through Orange Glass"
redirect_name = "Copperwell Archive Gate"
source_id = "d3c3ddee-9da3-49f7-8112-8b34daf9ac26"
object_names = ("Loamglass Marker", "Shuttered Relay", "Brass Pinion", "Silvergrain Lens")


def build_database(output):
    source = {
        "oracle_id": source_id, "name": front + " // " + back, "layout": "transform",
        "type_line": "Artifact Creature — Construct // Artifact Creature — Construct",
        "mana_cost": "{2}", "cmc": 2, "legalities": {"commander":"legal"}, "card_faces": [
            {"name": front, "type_line": "Artifact Creature — Construct", "oracle_text": SOURCE_TEXT,
             "mana_cost": "{2}", "power": "1", "toughness": "4"},
            {"name": back, "type_line": "Artifact Creature — Construct", "oracle_text": "{T}: Add {C}.",
             "mana_cost": "", "power": "4", "toughness": "4"},
        ],
    }
    other = [(name, "Artifact", "") for name in object_names]
    other.append((blink_name, "Instant", "Exile target creature, then return it to the battlefield tapped under its owner's control."))
    other.append((redirect_name, "Enchantment", "If a card would be put into an opponent's graveyard from anywhere, exile it instead.\n{T}: Add {C}."))
    cards = [source, *[
        {"oracle_id": f"c23b761e-2401-45be-b0ba-4af124c0{index:04d}", "name": name, "type_line": types,
         "oracle_text": text, "mana_cost": "{0}", "cmc": 0, "layout": "normal", "legalities": {"commander":"legal"}}
        for index, (name, types, text) in enumerate(other, 1)
    ]]
    fixture = output / "original.json"
    fixture.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
    destination = output / "original.sqlite3"
    build_fixture_database(fixture, destination)
    return CardDatabase(destination)


def begin(db, semantics, branch):
    seats = ["A", "B"]
    active = "B"
    game = GameState(game_id="cloudwell-" + branch, config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
        players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={}, commander_oracle_ids={},
        turn_order=seats, turn_sequence=11, last_normal_turn_player=active, active_player=active,
        current_turn=TurnEntry("cloudwell-eleven", active, False), started=True, phase="ending", step="end_step",
        phase_index=TURN_STEPS.index(("ending", "end_step")) + 1)
    engine = CommanderEngine(db, game, semantics)

    def add(row, ref, owner, zone):
        public = zone in {"battlefield", "graveyard"}
        visible = seats if public else [owner] if zone == "hand" else []
        card = CardInstance(object_id=ref + ":physical", ref=ref, oracle_id=row.oracle_id, printed_name=row.name,
            owner=owner, controller=owner, zone=zone, acquired_control_turn_count=-1,
            zone_timestamp=engine._next_zone_timestamp(), known_to=list(visible), revealed_to=seats if public else [])
        game.cards[card.object_id] = card
        game.players[owner].zones[zone].append(card.object_id)
        return card

    source = add(fixture_card_identified(db, source_id), "verdict-frame", "A", "battlefield")
    fillers = [fixture_card_named(db, name) for name in object_names]
    for index, row in enumerate(fillers[:2]):
        add(row, f"owned-before-{index}", "A", "graveyard")
    for index, row in enumerate(fillers):
        add(row, f"foreign-before-{index}", "B", "graveyard")
    deep = add(fillers[0], "deep-hidden-ref", "A", "library")
    lower = add(fillers[2], "surveil-private-lower", "A", "library")
    top = add(fillers[3], "surveil-private-top", "A", "library")
    blink = add(fixture_card_named(db, blink_name), "stale-blink-response", "B", "hand") if branch == "stale" else None
    if branch == "redirected":
        add(fixture_card_named(db, redirect_name), "original-opponent-exile-replacement", "B", "battlefield")
    engine._grant_priority(active)
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, game), initial_checkpoint=checkpoint_envelope(game))
    return session, source, (top, lower, deep), blink


def act(session, pilot, command):
    response = session.act("pilot:" + pilot, command)
    assert response.ok, (command, response.summary)


def pass_until(session, stop):
    for _ in range(42):
        if stop():
            return
        state = session.engine.state
        assert state.pending_decision is not None and state.pending_decision.kind == "priority", (
            state.phase, state.step, state.pending_decision.kind if state.pending_decision else None,
        )
        act(session, session.pending_principals()[0].removeprefix("pilot:"), {"action_id":"pass"})
    raise AssertionError("Priority did not reach the expected source or private continuation")


def original_trigger(session, source):
    return next((item for item in session.engine.state.stack
                 if item.kind == "triggered_ability" and item.source_object_id == source.object_id), None)


def settle_before_choice(session):
    pass_until(session, lambda: not session.engine.state.stack or session.engine.state.pending_decision.kind == "semantic.choice")
    return session.engine.state.pending_decision


def blink_before_resolution(session, source, blink, original_identity):
    pass_until(session, lambda: session.pending_principals() == ["pilot:B"])
    packet = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
    offer = next(row["id"] for row in packet if row.get("card") == blink.ref)
    act(session, "B", {"action_id": offer, "pay":"auto", "targets":[source.ref]})
    pass_until(session, lambda: all(item.card_object_id != blink.object_id for item in session.engine.state.stack))
    new = session.engine.state.cards[source.object_id]
    assert new.zone == "battlefield" and new.logical_object_id != original_identity
    assert new.transform_count == 0 and original_trigger(session, source) is not None
    return new.logical_object_id


def decision_context(session):
    return session.packet("pilot:A", full=True)["decision"]["ctx"]


def deny_without_commit(session, pilot, command, before):
    outcome = session.act("pilot:" + pilot, command)
    assert not outcome.ok and authoritative_state_hash(session.engine.state) == before, outcome.summary
    return outcome.summary


def play(db, semantics, branch, output):
    session, source, (top, lower, deep), blink = begin(db, semantics, branch)
    engine = session.engine
    initial_own = tuple(engine.state.players["A"].zones["graveyard"])
    foreign = tuple(engine.state.players["B"].zones["graveyard"])
    original_identity = source.logical_object_id
    pass_until(session, lambda: original_trigger(session, source) is not None)
    assert engine.state.active_player == "A" and engine.state.step == "upkeep" and engine.state.turn_sequence == 12
    found = original_trigger(session, source)
    assert found.context["event"] == "step.begin"
    expected_identity = blink_before_resolution(session, source, blink, original_identity) if blink else original_identity
    decision = settle_before_choice(session)
    assert engine.state.stack and decision.kind == "semantic.choice" and decision.actors == ["A"]
    private = decision_context(session)
    assert private["operation"] == "surveil"
    assert set(private["legal_actions"][0]["choice_schema"]["partitions"]) == {"top", "graveyard"}
    own = json.dumps(private)
    assert top.ref in own and lower.ref in own and deep.ref not in own
    opponent = session.packet("pilot:B", full=True)
    assert opponent["decision"] is None and top.ref not in json.dumps(opponent) and lower.ref not in json.dumps(opponent)
    assert tuple(engine.state.players["A"].zones["graveyard"]) == initial_own and len(initial_own) == 2
    assert len(foreign) == 4
    assert engine.state.cards[source.object_id].transform_count == 0
    assert not any(event.code == "library.surveil" for event in engine.state.events)
    commit = branch != "under-threshold"
    command = {"action_id":"choose", "cards":{"top":[top.ref] if commit else [top.ref, lower.ref],
                                             "graveyard":[lower.ref] if commit else []}}
    forged = {"action_id":"choose", "cards":{"top":[top.ref], "graveyard":[deep.ref]}}
    before = authoritative_state_hash(engine.state)
    denials = [deny_without_commit(session,"B",command,before), deny_without_commit(session,"A",forged,before)]
    act(session, "A", command)
    decision = settle_before_choice(session)
    reached_graveyard = commit and branch != "redirected"
    assert len(engine.state.players["A"].zones["graveyard"]) == (3 if reached_graveyard else 2)
    assert tuple(engine.state.players["A"].zones["graveyard"]) == (*initial_own, *((lower.object_id,) if reached_graveyard else ()))
    assert tuple(engine.state.players["B"].zones["graveyard"]) == (*foreign, *((blink.object_id,) if blink else ()))
    assert engine.state.players["A"].zones["library"] == ([deep.object_id, top.object_id] if commit
                                                         else [deep.object_id, lower.object_id, top.object_id])
    assert engine.state.cards[lower.object_id].zone == ("graveyard" if reached_graveyard else "exile" if commit else "library")
    assert [event.code for event in engine.state.events].count("library.surveil") == 1
    assert not any(event.code == "library.reveal" for event in engine.state.events)
    offered = decision is not None and decision.kind == "semantic.choice"
    if branch in {"cross", "decline"}:
        assert offered and decision.actors == ["A"]
    if branch in {"under-threshold", "stale", "redirected"}:
        assert not offered, "Transform prompted without the required committed own graveyard count or original incarnation"
    if offered:
        assert engine.state.cards[source.object_id].transform_count == 0
        opts = decision_context(session)["legal_actions"][0]["choice_schema"]
        assert set(opts.get("legal_values", ("apply", "decline"))) == {"apply", "decline"}
        action = {"action_id":"choose", "choice":"decline" if branch == "decline" else "apply"}
        held = authoritative_state_hash(engine.state)
        denials.append(deny_without_commit(session, "B", action, held))
        act(session, "A", action)
    settle_before_choice(session)
    assert not engine.state.stack
    current = engine.state.cards[source.object_id]
    assert current.logical_object_id == expected_identity and current.zone == "battlefield"
    assert current.transform_count == int(branch == "cross"), (branch,current.transform_count)
    if branch == "cross":
        assert current.active_face == back
    else:
        assert current.active_face in (None, front)
    tape = output / f"record-{branch}"
    session.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(engine.state)
    assert not json.loads((tape / "semantics.json").read_bytes())["include_builtin_packs"]
    return {"branch":branch, "prior_own_count":2, "after_own_count":3 if reached_graveyard else 2,"selected_actual_zone":engine.state.cards[lower.object_id].zone,
            "foreign_count_before":4, "offered_transform":offered, "same_incarnation":expected_identity==original_identity,
            "committed_transforms":current.transform_count, "rollback_denials":len(denials), "replay":replay}



class PostSurveilTransformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = TemporaryDirectory(prefix="original-post-surveil-transform-")
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        cls.db = build_database(cls.folder)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        record = fixture_card_identified(cls.db, source_id)
        ir = compile_oracle_card(record, capability_registry=cls.registry, capability_profile=profile)
        assert ir.status == "exact", [(r.kind, r.blockers) for r in ir.material_residuals]
        for neighbor in (blink_name, redirect_name):
            result = compile_oracle_card(
                fixture_card_named(cls.db, neighbor), capability_registry=cls.registry, capability_profile=profile,
            )
            assert result.status == "exact", neighbor
        program = compile_card_program(cls.db, record, capability_registry=cls.registry,
                                       capability_profile=profile, trust_level="trusted")
        result = bind_card_program_runtime(program, capability_registry=cls.registry, profile=profile)
        assert result["strict_capability_ready"], result["blockers"]
        cls.upkeep, = (ability for ability in program.abilities if ability.event == "step.begin")
        prefix, conditional = cls.upkeep.effects
        assert prefix["op"] == "surveil" and prefix["count"] == 2
        assert conditional["op"] == "apply_if_public_condition"
        assert conditional["schema_version"] == POST_SURVEIL_TRANSFORM_VERSION == 67
        cls.semantics = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            cls.db, cls.semantics, tuple(cls.db.iter_cards()), trust_level="provisional",
            capability_registry=cls.registry, capability_profile=profile, promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )

    def test_committed_surveil_crosses_threshold_and_original_transform_replays(self):
        self.assertEqual(1, play(self.db, self.semantics, "cross", self.folder)["committed_transforms"])

    def test_threshold_offer_remains_optional_for_original_principal(self):
        result = play(self.db, self.semantics, "decline", self.folder)
        self.assertTrue(result["offered_transform"])
        self.assertEqual(0, result["committed_transforms"])

    def test_foreign_graveyard_count_does_not_open_transform(self):
        result = play(self.db, self.semantics, "under-threshold", self.folder)
        self.assertGreater(result["foreign_count_before"], result["after_own_count"])
        self.assertFalse(result["offered_transform"])

    def test_reentered_source_cannot_consume_original_transform(self):
        result = play(self.db, self.semantics, "stale", self.folder)
        self.assertEqual(3, result["after_own_count"])
        self.assertFalse(result["same_incarnation"])
        self.assertFalse(result["offered_transform"])

    def test_replacement_adjusted_graveyard_does_not_offer_transform(self):
        result = play(self.db, self.semantics, "redirected", self.folder)
        self.assertEqual("exile", result["selected_actual_zone"])
        self.assertEqual(2, result["after_own_count"])
        self.assertFalse(result["offered_transform"])

    def test_strict_v67_binding_requires_order_scope_and_declared_authority(self):
        prefix, branch = self.upkeep.effects
        required = [key for key in self.upkeep.capability_dependencies if key != POST_SURVEIL_TRANSFORM_CAPABILITY]
        for changed in (
            replace(self.upkeep, effects=[branch, prefix]),
            replace(self.upkeep, event_condition={"field": "step", "op": "eq", "value": "upkeep"}),
            replace(self.upkeep, effects=[prefix, {**branch, "schema_version":40}]),
            replace(self.upkeep, capability_dependencies=required,
                    capability_closure=self.registry.closure(required, profile=profile).to_dict()),
        ):
            with self.subTest(effects=changed.effects, condition=changed.event_condition):
                verdict = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=profile)
                self.assertFalse(verdict["strict"])
