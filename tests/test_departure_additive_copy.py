"""Original native and replay witness for additive copies of committed deaths."""
from common import fixture_card_named

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.linked_death_token_copy import (
    DEATH_EVENT, DEPARTURE_CHARACTERISTIC_COPY_CAPABILITY,
    departure_characteristic_copy_condition, departure_characteristic_copy_reference,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.token_copy_recipes import (
    ADDITIVE_COPY_COLORS_VERSION, TokenCopyExceptionSpec, TokenCopyRecipeError, TokenCopyRecipeSpec,
    apply_copy_exception,
)
from scripts.build_test_database import build_fixture_database

PROFILE = "commander_review"
WATCH = "Crucible Trail Keeper"
ALLY = "Cantilever Rescue Pilot"
RIVAL = "Sounding Line Captain"
COMMON = "Kiln Field Apprentice"
DESTROY = "Gleamwell Breakdown"
EXILE = "Cairnway Seal"
ABILITY = (
    "Whenever another legendary creature you control dies, "
    "create a token that's a copy of it, except it isn't legendary and it's a "
    "3/4 red Bird in addition to its other colors and types."
)


def _watch_record():
    return CardRecord(
        oracle_id="76207a5e-1fc1-4f61-bea1-52be2dd53001",
        name=WATCH, mana_cost="{1}", mana_value=1.0,
        type_line="Legendary Creature — Human Artificer", oracle_text=ABILITY,
        power="2", toughness="2", loyalty=None, defense=None,
        colors=(), color_identity=(), keywords=(), produced_mana=(),
        layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


def fixture(directory):
    def card(index, name, type_line, text, *, cost="{1}", colors=(), power="2", toughness="2", keywords=()):
        value = {
            "oracle_id": f"76207a5e-1fc1-4f61-bea1-52be2dd5300{index}", "name": name,
            "type_line": type_line, "oracle_text": text, "mana_cost": cost,
            "cmc": 2 if name == ALLY else 1, "colors": list(colors), "color_identity": list(colors),
            "keywords": list(keywords), "layout": "normal", "legalities": {"commander": "legal"},
        }
        if "Creature" in type_line:
            value.update(power=power, toughness=toughness)
        return value

    rows = [
        card(1, WATCH, "Legendary Creature — Human Artificer", ABILITY),
        card(2, ALLY, "Legendary Artifact Creature — Pilot", "Flying", cost="{W}{U}", colors=("W", "U"),
             power="1", toughness="5", keywords=("Flying",)),
        card(3, RIVAL, "Legendary Creature — Human Soldier", ""),
        card(4, COMMON, "Creature — Human Artificer", ""),
        card(5, DESTROY, "Instant", "Destroy target creature.", cost="{B}", colors=("B",)),
        card(6, EXILE, "Instant", "Exile target card from a graveyard.", cost="{B}", colors=("B",)),
    ]
    source = directory / "synthetic-catalog.json"
    source.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows},
                                 ensure_ascii=False), encoding="utf-8")
    output = directory / "synthetic-catalog.sqlite3"
    build_fixture_database(source, output)
    return output


def check_model_and_compiler(watch, registry):
    ir = compile_oracle_card(watch, capability_registry=registry, capability_profile=PROFILE)
    assert ir.status == "exact", ir.material_residuals
    node, = (node for face in ir.faces for node in face.nodes if node.effects)
    assert node.event == DEATH_EVENT and node.event_condition == departure_characteristic_copy_condition()
    assert node.target_schema is None and DEPARTURE_CHARACTERISTIC_COPY_CAPABILITY in node.capability_dependencies
    recipe = TokenCopyRecipeSpec.from_dict(node.effects[0]["copy_spec"])
    assert recipe.exception.add_colors == ("R",) and recipe.exception.colors is None
    assert recipe.exception.add_subtypes == ("bird",)
    for old, substitute in (
        ("you control dies", "an opponent controls dies"),
        ("another legendary", "a legendary"),
        ("legendary creature you control dies", "legendary creature you control leaves the battlefield"),
        ("3/4 red Bird", "3/4 colorless Bird"),
        ("in addition to its other colors and types", "with a name of your choice"),
    ):
        candidate = replace(watch, oracle_text=watch.oracle_text.replace(old, substitute))
        rejected = compile_oracle_card(candidate, capability_registry=registry, capability_profile=PROFILE)
        assert all(DEPARTURE_CHARACTERISTIC_COPY_CAPABILITY not in candidate_node.capability_dependencies
                   for face in rejected.faces for candidate_node in face.nodes), substitute
    previous = TokenCopyExceptionSpec(colors=("B",), power=1, toughness=4)
    assert "add_colors" not in previous.to_dict()
    assert TokenCopyExceptionSpec.from_dict(previous.to_dict()) == previous
    assert apply_copy_exception({"type_line": "Creature — Bird", "colors": ["W"]}, previous)["colors"] == ["B"]
    for illegal in (
        {**recipe.exception.to_dict(), "colors": ["W"]},
        {**recipe.exception.to_dict(), "add_colors": ["R", "W"]},
        {**recipe.exception.to_dict(), "schema_version": ADDITIVE_COPY_COLORS_VERSION - 1},
    ):
        try:
            TokenCopyExceptionSpec.from_dict(illegal)
        except TokenCopyRecipeError:
            pass
        else:
            raise AssertionError("Malformed additive palette was accepted")
    for bad_arguments in ({"origin": "source"}, {"cleanup": "exile_next_end_step"}):
        try:
            replace(recipe, **bad_arguments)
        except TokenCopyRecipeError:
            pass
        else:
            raise AssertionError("The additive palette requires its ordinary sealed event source")
    for definition, palette in (
        ("colorless_characteristic_definition", ["R"]),
        ("all_colors_characteristic_definition", list("WUBRG")),
    ):
        values = {"type_line": "Legendary Creature — Pilot", "colors": ["W", "U"],
                  "ability_fragments": [{"kind": definition}], "keywords": ["Devoid"] if len(palette) == 1 else []}
        changed = apply_copy_exception(values, recipe.exception)
        assert changed["colors"] == palette and not changed["ability_fragments"]
    return recipe


def act(game, seat, command):
    result = game.act(f"pilot:{seat}", command)
    assert result.ok, result.summary


def advance(game, reached):
    for _ in range(18):
        if reached(game.state):
            return
        decision = game.state.pending_decision
        assert decision is not None and decision.kind == "priority", decision
        actor = game.pending_principals()[0].removeprefix("pilot:")
        act(game, actor, {"action_id": "pass"})
    raise AssertionError("Native priority did not reach the expected boundary")


def play(db, registry, directory):
    watch = fixture_card_named(db, WATCH)
    semantics = SemanticRegistry(include_builtin_packs=False)
    register_generated_programs(
        db, semantics, tuple(fixture_card_named(db, name) for name in (WATCH, ALLY, RIVAL, COMMON, DESTROY, EXILE)),
        capability_registry=registry, capability_profile=PROFILE, trust_level="provisional",
        promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
    )
    program, = (row for row in semantics.programs_for_oracle(watch.oracle_id) if row.effects)
    binding = bind_semantic_program_runtime(program, capability_registry=registry, profile=PROFILE)
    assert binding["strict"], binding
    recipe = TokenCopyRecipeSpec.from_dict(program.effects[0]["copy_spec"])
    for forged in (
        replace(program, event="creature.enter"),
        replace(program, event_condition={"field": "controller", "op": "eq", "value": "$source.controller"}),
        replace(program, effects=[{**program.effects[0], "controller": "$opponent", "quantity": 2}]),
    ):
        assert not bind_semantic_program_runtime(forged, capability_registry=registry, profile=PROFILE)["strict"]

    seats = ["A", "B"]
    players = {seat: PlayerState(seat, seat) for seat in seats}
    cards = {}
    configs = [
        ("watch", "D1", WATCH, "A", "battlefield"),
        ("model", "D2", ALLY, "A", "battlefield"),
        ("rival", "D3", RIVAL, "B", "battlefield"),
        ("common", "D4", COMMON, "A", "battlefield"),
        ("response", "D5", EXILE, "B", "hand"),
        *((f"removal{index}", f"T{index}", DESTROY, "B", "hand") for index in range(1, 5)),
    ]
    for identity, ref, name, seat, zone in configs:
        row = fixture_card_named(db, name)
        cards[identity] = CardInstance(identity, ref, row.oracle_id, row.name, seat, seat, zone)
        players[seat].zones[zone].append(identity)
    cards["model"].counters["+1/+1"] = 2
    cards["model"].tapped = True
    state = GameState(
        game_id="synthetic-departed-copiable-characteristics",
        config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                          review_profile=PROFILE),
        players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=seats,
        current_turn=TurnEntry("synthetic-turn", "B", False), last_normal_turn_player="B", active_player="B",
        turn_sequence=1, started=True, phase="precombat_main", step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, semantics)
    assert engine.semantic_program_is_current_trusted(program)
    engine._add_mana_to_pool("B", {"B": 5})
    engine._grant_priority("B")
    engine.pump()
    session = CommanderSession(db, engine, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))
    ready = lambda current: not current.stack and current.priority_player == "B"
    tokens = lambda: [item for item in engine.state.cards.values() if item.is_token]

    denied = authoritative_state_hash(engine.state)
    assert not session.act("pilot:A", {"action_id": "cast:T1", "targets": ["D3"], "pay": "auto"}).ok
    assert authoritative_state_hash(engine.state) == denied
    for slot, target in ((1, "D3"), (2, "D4")):
        act(session, "B", {"action_id": f"cast:T{slot}", "targets": [target], "pay": "auto"})
        advance(session, ready)
        assert not tokens()
    act(session, "B", {"action_id": "cast:T3", "targets": ["D2"], "pay": "auto"})
    advance(session, lambda current: any(item.source_object_id == "watch" for item in current.stack))
    watch_item, = (item for item in engine.state.stack if item.source_object_id == "watch")
    assert watch_item.controller == "A" and not watch_item.targets
    facts = watch_item.context.get("event_context", watch_item.context)
    assert facts["card_object_identity"] != engine.state.cards["model"].logical_object_id
    assert "copiable_snapshot" in facts, "Copy requires the sealed former battlefield values"
    assert tuple(facts["copiable_snapshot"]["characteristics"]["colors"]) == ("W", "U")
    assert facts["copiable_snapshot"]["characteristics"]["power"] == "1"
    forged = deepcopy(watch_item)
    forged.context["currently_resolving"] = True
    forged_facts = forged.context.get("event_context", forged.context)
    forged_facts["copiable_snapshot"]["annotations"]["copied_from"] = "rival"
    try:
        departure_characteristic_copy_reference(engine, forged, program, recipe)
    except TokenCopyRecipeError:
        pass
    else:
        raise AssertionError("Another physical object must not replace the departed model")

    valid = deepcopy(watch_item)
    valid.context["currently_resolving"] = True
    foreign_recipe = replace(recipe, exception=replace(recipe.exception, add_colors=("U",)))
    for unapproved_program, unapproved_recipe in ((None, recipe), (program, foreign_recipe)):
        try:
            departure_characteristic_copy_reference(engine, valid, unapproved_program, unapproved_recipe)
        except TokenCopyRecipeError:
            pass
        else:
            raise AssertionError("A substitute recipe or missing program cannot use the sealed occurrence")

    advance(session, lambda current: current.priority_player == "B")
    act(session, "B", {"action_id": "cast:D5", "targets": ["D2"], "pay": "auto"})
    advance(session, ready)
    assert engine.state.cards["model"].zone == "exile"
    token, = tokens()
    assert (token.controller, token.owner, token.zone) == ("A", "A", "battlefield")
    assert not token.tapped and not token.counters
    values = engine._copyable_characteristics(token)
    assert values["colors"] == ["W", "U", "R"], "The addition must preserve both copiable colors"
    assert values["mana_cost"] == "{W}{U}" and "Flying" in values["keywords"], values
    assert (values["power"], values["toughness"]) == ("3", "4")
    assert str(values["type_line"]) == "Artifact Creature — Bird Pilot", values["type_line"]
    act(session, "B", {"action_id": "cast:T4", "targets": ["D1"], "pay": "auto"})
    advance(session, ready)
    assert len(tokens()) == 1 and engine.state.cards["watch"].zone == "graveyard"
    tape = directory / "synthetic-replay-record"
    session.save(tape, include_review=False)
    replay = replay_record(tape, db, verify=True)
    assert replay["ok"] and replay["commands"] == 17, replay
    assert replay["final_state_hash"] == authoritative_state_hash(engine.state), replay
    return replay


class DepartureAdditiveCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def test_departure_additive_copy_preserves_palette_and_closed_compiler_shape(self):
        check_model_and_compiler(_watch_record(), self.registry)

    def test_departure_additive_copy_executes_only_owned_death_and_replays_exactly(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with CardDatabase(fixture(directory)) as db, _capability_validation_snapshot():
                replay = play(db, self.registry, directory)
        self.assertEqual(17, replay["commands"])

    def test_departure_additive_copy_requires_its_explicit_authority(self):
        registry_path = Path("quorune/rules/capability-registry.json")
        raw = json.loads(registry_path.read_bytes())
        raw["capabilities"] = [
            row for row in raw["capabilities"] if row["id"] != DEPARTURE_CHARACTERISTIC_COPY_CAPABILITY
        ]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertTrue(withheld.closure(("token.creation.fixed_copy",), profile=PROFILE).trusted)
        ir = compile_oracle_card(_watch_record(), capability_registry=withheld, capability_profile=PROFILE)
        self.assertNotEqual("exact", ir.status)
        self.assertIn(
            "capability:missing:" + DEPARTURE_CHARACTERISTIC_COPY_CAPABILITY,
            {blocker for residual in ir.material_residuals for blocker in residual.blockers},
        )
