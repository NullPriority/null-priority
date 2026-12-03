"""Original caster-scoped private discard journey and strict replay."""
from common import fixture_card_named

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.compiler.affected_player_discard_templates import (
    AffectedPlayerDiscardSubject, FixedAffectedPlayerDiscardTemplate,
)
from quorune.compiler.program_generation import register_generated_programs
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.original_caster_discard import CAPABILITY, FIELD, PLAYERS, bound_original_caster_discard_player
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


profile = "commander_review"
count = 2
trigger_text = "Whenever an opponent casts a blue spell, that player discards two cards."
source_name = "Copper Observatory Audit"
qualifier = "Glass Harbor Signal"
card_name = "Siltbound Survey Sheet"
seats = ("A", "B", "C")


def synthetic_database(artifact):
    definitions = [
        ("95740804-3ff1-4ee8-a21e-41271724f24a", source_name, "Artifact", trigger_text, []),
        ("117a69db-2dd5-43c0-9dbc-63ea1e02ec70", qualifier, "Instant", "You gain 2 life.", ["U"]),
        ("2f92a0d1-9a75-4dcf-9de7-d25b27637eed", card_name, "Artifact", "", []),
    ]
    cards = [
        {"oracle_id": identifier, "name": name, "type_line": type_line, "oracle_text": text, "colors": colors,
         "color_identity": colors, "mana_cost": "{0}", "cmc": 0, "layout": "normal", "legalities": {"commander": "legal"}}
        for identifier, name, type_line, text, colors in definitions
    ]
    path = artifact / "original-fixture.json"
    path.write_text(json.dumps({"schema_version": 1, "cards": cards, "rulings": []}), encoding="utf-8")
    database = artifact / "original-fixture.sqlite3"
    build_fixture_database(path, database)
    return CardDatabase(database)


def install(db, registry):
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(db.iter_cards()), trust_level="provisional",
        capability_registry=registry, capability_profile=profile, promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True, promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    return semantics


def session_for(db, semantics, branch):
    game = GameState(
        game_id=f"observatory-{branch}", config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
        players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
        commander_oracle_ids={}, turn_order=list(seats), turn_sequence=5, last_normal_turn_player="B",
        active_player="B", current_turn=TurnEntry("observatory-five", "B", False), started=True,
        phase="precombat_main", step="main",
    )
    engine = CommanderEngine(db, game, semantics)

    fixture_cards = {record.name: record for record in db.iter_cards()}

    def add(name, owner, ref, zone):
        printed = fixture_cards[name]
        public = zone in {"battlefield", "graveyard"}
        instance = CardInstance(
            object_id=ref + ":physical", ref=ref, oracle_id=printed.oracle_id, printed_name=printed.name,
            owner=owner, controller=owner, zone=zone, zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(seats) if public else [owner], revealed_to=list(seats) if public else [],
        )
        game.cards[instance.object_id] = instance
        game.players[owner].zones[zone].append(instance.object_id)
        return instance

    source = add(source_name, "A", "audit-source", "battlefield")
    spell = add(qualifier, "B", "public-qualifying-cast", "hand")
    independent = [add(card_name, seat, f"{seat}-independent-hand-ref", "hand") for seat in ("A", "C")]
    stale = add(card_name, "B", "B-former-hand-ref", "graveyard")
    choice_cards = [add(card_name, "B", f"B-private-sheet-{index}", "hand")
                    for index in range(0 if branch == "empty" else count + 1)]
    engine._grant_priority("B")
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, game), initial_checkpoint=checkpoint_envelope(game))
    return session, source, spell, independent, stale, choice_cards


def act(session, seat, command):
    result = session.act("pilot:" + seat, command)
    assert result.ok, result.summary


def resolve_to_choice_or_idle(session):
    for _ in range(24):
        live = session.engine.state
        decision = live.pending_decision
        if not live.stack or decision is None or decision.kind != "priority":
            return decision
        actor = session.pending_principals()[0].removeprefix("pilot:")
        act(session, actor, {"action_id": "pass"})
    raise AssertionError("The synthetic stack stayed unresolved")


def detached_receipt_controls(session, trigger):
    engine = session.engine
    current = next(item for item in engine.state.stack if item.ref == trigger.ref)
    assert current.context["currently_resolving"] is True
    program = engine.semantics.get(current.semantic_key)
    descriptor, = program.effects
    effect = engine._semantic_value(descriptor, current)
    before = authoritative_state_hash(engine.state)
    assert bound_original_caster_discard_player(engine, current, effect) == "B"
    original_cast = current.context["event_context"]
    probes = (
        ("flat_foreign_caster", replace(current, context={**current.context, "controller": "C"}), effect),
        ("stale_cast_incarnation", replace(current, context={
            **current.context, "logical_object_id": original_cast["logical_object_id"] + ":stale",
        }), effect),
        ("missing_nested_cast", replace(current, context={
            key: value for key, value in current.context.items() if key != "event_context"
        }), effect),
        ("foreign_effect_actor", current, {**effect, "actor": "C"}),
    )
    denied = {}
    for name, item, altered in probes:
        try:
            bound_original_caster_discard_player(engine, item, altered)
        except ValueError as exc:
            denied[name] = str(exc)
        else:
            raise AssertionError(f"Forged original-caster binding was accepted: {name}")
    assert authoritative_state_hash(engine.state) == before
    return denied


def branch_control(db, semantics, branch, artifact):
    session, source, spell, independent, stale, choice_cards = session_for(db, semantics, branch)
    engine = session.engine
    starting_life = {seat: state.life for seat, state in engine.state.players.items()}
    offers = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
    spell_id = next(row["id"] for row in offers if row.get("card") == spell.ref)
    act(session, "B", {"action_id": spell_id, "pay": "auto"})
    owned = [item for item in engine.state.stack if item.source_object_id == source.object_id]
    trigger, = owned
    assert trigger.kind == "triggered_ability" and trigger.controller == "A"
    assert trigger.context["event"] == "spell.cast" and trigger.context["controller"] == "B"
    if branch == "left":
        assert session.pending_principals() == ["pilot:B"]
        act(session, "B", {"action_id": "concede", "choices": {"confirm_concede": True}})
        assert "B" not in engine.state.active_seats()

    decision = resolve_to_choice_or_idle(session)
    denials = []
    private_signature = None
    receipt_denials = {}
    if branch == "commit":
        assert decision.kind == "choice.apnap" and decision.actors == ["B"]
        receipt_denials = detached_receipt_controls(session, trigger)
        packet = session.packet("pilot:B", full=True)["decision"]["ctx"]
        offered = tuple(packet["options"])
        expected = {card.ref for card in choice_cards}
        assert set(offered) == expected and packet["count"] == count
        assert not packet.get("declined_life_loss") and not packet.get("optional")
        for seat in ("A", "C"):
            projection = session.packet("pilot:" + seat, full=True)
            assert projection["decision"] is None
            assert all(ref not in json.dumps(projection) for ref in expected)
        private_signature = {"seat": "B", "count": count, "options": len(offered), "hidden_from_other_seats": True}
        selected = [card.ref for card in choice_cards[:count]]
        attacks = (
            ("A", selected), ("C", selected), ("B", []),
            ("B", [independent[-1].ref, *selected[1:]]),
            ("B", [stale.ref, *selected[1:]]),
        )
        before = authoritative_state_hash(engine.state)
        for pilot, refs in attacks:
            failure = session.act("pilot:" + pilot, {"action_id": "choose", "cards": refs})
            assert not failure.ok, (pilot, refs)
            assert authoritative_state_hash(engine.state) == before
            assert engine.state.pending_decision.kind == "choice.apnap"
            assert session.pending_principals() == ["pilot:B"]
            denials.append({"seat": pilot, "summary": failure.summary})
        act(session, "B", {"action_id": "choose", "cards": selected})
        assert [engine.state.cards[card.object_id].zone for card in choice_cards] == ["graveyard"] * count + ["hand"]
        resolve_to_choice_or_idle(session)
    else:
        assert (decision is None or decision.kind != "choice.apnap") and not engine.state.stack

    assert set(engine.state.players["A"].zones["hand"]) == {independent[0].object_id}
    assert set(engine.state.players["C"].zones["hand"]) == {independent[1].object_id}
    assert engine.state.players["A"].life == starting_life["A"] and engine.state.players["C"].life == starting_life["C"]
    assert engine.state.players["B"].life == starting_life["B"] + (0 if branch == "left" else 2)
    record = artifact / branch
    session.save(record, include_review=False)
    replay = replay_record(record, db, verify=True)
    assert replay["ok"] and replay["final_state_hash"] == authoritative_state_hash(engine.state)
    assert not json.loads((record / "semantics.json").read_bytes())["include_builtin_packs"]
    return {"branch": branch, "expected_chooser": "B" if branch == "commit" else None,
            "private_offer": private_signature, "denials": denials, "detached_receipt_denials": receipt_denials,
            "other_hands_unmodified": True,
            "caster_no_extra_life_result": True, "replay": replay}


class OriginalCasterFixedDiscardTests(unittest.TestCase):
    def test_original_caster_mandatory_private_discard_replays_owned_choice(self):
        with TemporaryDirectory() as temporary:
            artifact = Path(temporary)
            with synthetic_database(artifact) as database:
                registry = load_default_capability_registry()
                semantics = install(database, registry)
                for branch in ("commit", "empty", "left"):
                    with self.subTest(branch=branch):
                        result = branch_control(database, semantics, branch, artifact)
                        self.assertTrue(result["replay"]["ok"])
                        self.assertTrue(result["other_hands_unmodified"])

    def test_original_caster_discard_gates_exact_program_and_new_authority(self):
        registry = load_default_capability_registry()
        with TemporaryDirectory() as temporary, synthetic_database(Path(temporary)) as database:
            record = fixture_card_named(database, source_name)
            ir = compile_oracle_card(record, capability_registry=registry, capability_profile=profile)
            self.assertEqual("exact", ir.status)
            program = compile_card_program(
                database, record, capability_registry=registry, capability_profile=profile, trust_level="trusted",
            )
            binding = bind_card_program_runtime(program, capability_registry=registry, profile=profile)
            self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
            ability, = program.abilities
            effect, = ability.effects
            self.assertEqual((PLAYERS, 1, True, count), (effect["players"], effect[FIELD], effect["hidden"], effect["count"]))
            self.assertIsNone(ability.target_schema)
            remaining = tuple(item for item in ability.capability_dependencies if item != CAPABILITY)
            self.assertIn("choice.affected_player.fixed_discard", remaining)
            self.assertIn("trigger.event.normalized_spell_cast", remaining)
            withheld = replace(ability, capability_dependencies=remaining,
                               capability_closure=registry.closure(remaining, profile=profile).to_dict())
            rejected = bind_semantic_program_runtime(withheld, capability_registry=registry, profile=profile)
            self.assertFalse(rejected["strict"])
            self.assertTrue(any(CAPABILITY in blocker for blocker in rejected["blockers"]), rejected)
            for bad in (
                replace(ability, event="step.begin"),
                replace(ability, effects=[{**effect, "players": ["$context.player"]}]),
                replace(ability, effects=[{**effect, "hidden": False}]),
                replace(ability, effects=[{**effect, "declined_life_loss": 1}]),
            ):
                self.assertFalse(bind_semantic_program_runtime(bad, capability_registry=registry, profile=profile)["strict"])

    def test_original_caster_discard_rejects_forged_receipt_controller(self):
        leaf = FixedAffectedPlayerDiscardTemplate(AffectedPlayerDiscardSubject.CONTROLLER, count)
        descriptor = {**leaf.effects[0], "players": PLAYERS, FIELD: 1}
        program = SimpleNamespace(
            effects=(descriptor,), coverage=leaf.mechanics, event="spell.cast", active_zone="battlefield",
            event_condition={"field": "controller", "op": "ne", "value": "$source.controller"},
            cost_schema=None, target_schema=None, handlers=(), trigger_limit=None, capability_dependencies=(CAPABILITY,),
        )
        host = SimpleNamespace(
            semantics={"first": program}, state=SimpleNamespace(players={seat: object() for seat in seats}),
            active_seats=seats, semantic_program_is_current_trusted=lambda row: row is program,
        )
        cast = SpellCastEvent(
            card_ref="quartz", object_id="quartz-oid", logical_object_id="quartz-oid@2", controller="B",
            origin="hand", stack_ref="S1", types=("instant",), schema_version=3, mana_value=0,
            owner="B", active_player="B", caster_spell_number=1, kicked=False,
            has_x_cost=False, has_adventure=False, keywords=(),
        ).to_context()
        context = {**cast, "event": "spell.cast", "currently_resolving": True, "event_context": cast}
        item = SimpleNamespace(semantic_key="first", kind="triggered_ability", targets=(), controller="A", context=context)
        effect = {**descriptor, "actor": "A"}
        self.assertEqual("B", bound_original_caster_discard_player(host, item, effect))
        for field, value in (("controller", "C"), ("logical_object_id", "quartz-oid@1"),
                             ("event_context", None), ("player", "C")):
            forged = SimpleNamespace(**{**vars(item), "context": {**context, field: value}})
            with self.subTest(field=field), self.assertRaises(ValueError):
                bound_original_caster_discard_player(host, forged, effect)
