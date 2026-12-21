"""Tests for Compelling Deterrence and Liliana's Indignation semantic runtime & choices."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.bounce_discard_mill_drain import (
    BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS,
    BounceDiscardOwnerCardChoiceHandler,
    CompellingDeterrenceChoiceHandler,
    LilianasIndignationChoiceHandler,
)
from quorune.semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.bounce_discard_mill_drain import (
    COMPELLING_DETERRENCE_CAPABILITY,
    COMPELLING_DETERRENCE_EVENT,
    COMPELLING_DETERRENCE_OP,
    COMPELLING_DETERRENCE_STATS_KEY,
    LILIANAS_INDIGNATION_CAPABILITY,
    LILIANAS_INDIGNATION_EVENT,
    LILIANAS_INDIGNATION_OP,
    LILIANAS_INDIGNATION_STATS_KEY,
    BounceNonlandIntent,
    MillXDrainCreatureCountIntent,
    OwnerDiscardIntent,
    controller_controls_zombie,
    execute_bounce_discard_mill_drain_intent,
    is_nonland_permanent,
)
import atexit
from tempfile import TemporaryDirectory
from scripts.build_test_database import build_fixture_database

_RECOVERY_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "functional01-recovery-cards.json"
_RECOVERY_TMPDIR: TemporaryDirectory[str] | None = None
_RECOVERY_DB_PATH: Path | None = None
_RECOVERY_DB_CACHE: CardDatabase | None = None


def _open_recovery_db() -> CardDatabase:
    global _RECOVERY_TMPDIR, _RECOVERY_DB_PATH, _RECOVERY_DB_CACHE
    if _RECOVERY_DB_PATH is None:
        _RECOVERY_TMPDIR = TemporaryDirectory(ignore_cleanup_errors=True)
        atexit.register(_RECOVERY_TMPDIR.cleanup)
        _RECOVERY_DB_PATH = Path(_RECOVERY_TMPDIR.name) / "functional01-recovery.sqlite3"
        build_fixture_database([_RECOVERY_FIXTURE_PATH], _RECOVERY_DB_PATH)
    if _RECOVERY_DB_CACHE is None:
        _RECOVERY_DB_CACHE = CardDatabase(_RECOVERY_DB_PATH)
        atexit.register(_RECOVERY_DB_CACHE.close)
    return _RECOVERY_DB_CACHE

COMPELLING_DETERRENCE_OID = "fb0c9048-73ee-434b-a018-dbfbe32e56f5"
LILIANAS_INDIGNATION_OID = "c724dd2e-c62d-4a20-a1b9-54264d0b811a"
SPEC_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "compiler"
    / "p2_wire_specs"
    / "bounce_discard_mill_drain.json"
)
REGISTRY_PATH = (
    Path(__file__).resolve().parents[1]
    / "quorune"
    / "rules"
    / "capability-registry.json"
)


class _TestSink:
    def __init__(self, state: GameState, card_db: CardDatabase) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2"), seed: int = 17) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True, life=20) for seat in seats}
    state = GameState(
        game_id="test-bounce-discard-mill-drain",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    oracle_id: str = "",
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = "",
    annotations: dict | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann = dict(annotations or {})
    if type_line:
        ann.setdefault("type_line", type_line)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations=ann,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    state.players[ctrl if zone == "battlefield" else owner].zones.setdefault(zone, []).append(
        object_id
    )
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    label: str,
    controller: str,
    op: str,
    context: dict | None = None,
) -> StackItem:
    return StackItem(
        stack_id=stack_id,
        ref=ref,
        label=label,
        kind="spell",
        controller=controller,
        source_object_id=stack_id,
        context=dict(context or {"op": op}),
    )


def _registry_with_candidate_caps() -> CapabilityRegistry:
    raw = json.loads(json.dumps(read_capability_registry_document(REGISTRY_PATH)))
    existing_ids = {entry["id"] for entry in raw.get("capabilities", ())}
    for cap_id, comps, rules in (
        (
            COMPELLING_DETERRENCE_CAPABILITY,
            [
                "quorune.semantic_runtime.bounce_discard_mill_drain.execute_bounce_nonland",
                "quorune.semantic_runtime.bounce_discard_mill_drain.execute_owner_discard",
                "quorune.semantic_choices.bounce_discard_mill_drain.CompellingDeterrenceChoiceHandler",
                "quorune.semantic_choices.bounce_discard_mill_drain.BounceDiscardOwnerCardChoiceHandler",
            ],
            ["115.1a", "608.2", "608.2b", "701.8"],
        ),
        (
            LILIANAS_INDIGNATION_CAPABILITY,
            [
                "quorune.semantic_runtime.bounce_discard_mill_drain.execute_mill_x_drain",
                "quorune.semantic_choices.bounce_discard_mill_drain.LilianasIndignationChoiceHandler",
            ],
            ["115.1a", "608.2", "608.2b", "701.13", "704.5b"],
        ),
    ):
        if cap_id in existing_ids:
            continue
        raw.setdefault("capabilities", []).append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": [],
                "implementation_components": comps,
                "official_rules": rules,
                "blockers": [],
                "applicability": {
                    "summary": f"Candidate capability {cap_id} for unit compilation check.",
                    "inputs": ["Resolving spell stack item and legal game state"],
                    "outputs": ["Deterministic bounce/discard or mill/life-loss resolution"],
                    "exclusions": [],
                },
                "dependency_fail_closed_rationale": "Withholding capability disables exact wiring.",
                "dependency_fail_closed_status": "passed",
                "implementation_mutation_rationale": "Mutating rulings behavior fails targeted tests.",
                "implementation_mutation_status": "killed",
                "required_evidence": ["positive", "negative", "interaction", "replay"],
                "positive_tests": ["tests.test_bounce_discard_mill_drain"],
                "negative_tests": ["tests.test_bounce_discard_mill_drain"],
                "interaction_tests": ["tests.test_bounce_discard_mill_drain"],
                "multiplayer_tests": ["tests.test_bounce_discard_mill_drain"],
                "privacy_tests": [],
                "replay_tests": ["tests.test_bounce_discard_mill_drain"],
            }
        )
    return CapabilityRegistry(raw)


def _choice_registry() -> SemanticChoiceRegistry:
    reg = SemanticChoiceRegistry()
    for handler in BOUNCE_DISCARD_MILL_DRAIN_CHOICE_HANDLERS:
        reg.register(handler)
    return reg


class BounceDiscardMillDrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = _open_recovery_db()
        cls.choice_registry = _choice_registry()

    def test_wire_spec_schema_and_compile_exact(self) -> None:
        spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        cap_reg = _registry_with_candidate_caps()
        expected = {
            COMPELLING_DETERRENCE_OID: (
                "bounce-discard-compelling-deterrence-v1",
                (COMPELLING_DETERRENCE_CAPABILITY,),
            ),
            LILIANAS_INDIGNATION_OID: (
                "mill-drain-lilianas-indignation-v1",
                (LILIANAS_INDIGNATION_CAPABILITY,),
            ),
        }
        for oid, (tpl_id, cap_deps) in expected.items():
            rec = self.card_db.by_oracle_id(oid)
            ir = compile_oracle_card(rec, capability_registry=cap_reg)
            nodes = [n for f in ir.faces for n in f.nodes]
            self.assertEqual(len(nodes), 1, rec.name)
            self.assertTrue(nodes[0].lowerable, rec.name)
            self.assertEqual(nodes[0].template_id, tpl_id, rec.name)
            self.assertEqual(nodes[0].capability_dependencies, cap_deps, rec.name)

    def test_compelling_deterrence_bounces_without_zombie_no_discard(self) -> None:
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            type_line="Basic Land — Forest",
        )
        item = _make_stack_item(
            stack_id="10",
            ref="stk:10",
            label="Compelling Deterrence",
            controller="p1",
            op=COMPELLING_DETERRENCE_OP,
            context={"op": COMPELLING_DETERRENCE_OP, "target_ref": "obj:1"},
        )
        handler = self.choice_registry.handler_for_operation(COMPELLING_DETERRENCE_OP)
        self.assertIsInstance(handler, CompellingDeterrenceChoiceHandler)
        self.assertFalse(is_nonland_permanent(sink, state.cards["2"]))
        prep = handler.prepare(sink, item, {"op": COMPELLING_DETERRENCE_OP, "target_ref": "obj:1"})
        self.assertIsNone(prep.request)
        execute_bounce_discard_mill_drain_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.cards["1"].zone, "hand")
        self.assertEqual(state.players["p2"].zones["hand"], ["1"])
        self.assertEqual(state.players["p2"].zones.get("graveyard", []), [])
        self.assertTrue(any(e.code == COMPELLING_DETERRENCE_EVENT for e in state.events))

    def test_compelling_deterrence_ruling_1_returned_card_is_sole_discard(self) -> None:
        """Ruling 1: returned card may be discarded; if sole card in hand, must be discarded."""
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            printed_name="Walking Corpse",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Zombie",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Runeclaw Bear",
            zone="battlefield",
            owner="p2",
            type_line="Creature — Bear",
        )
        self.assertTrue(controller_controls_zombie(sink, "p1"))
        item = _make_stack_item(
            stack_id="11",
            ref="stk:11",
            label="Compelling Deterrence",
            controller="p1",
            op=COMPELLING_DETERRENCE_OP,
            context={"target_ref": "obj:2"},
        )
        handler = self.choice_registry.handler_for_operation(COMPELLING_DETERRENCE_OP)
        prep = handler.prepare(sink, item, {"target_ref": "obj:2"})
        self.assertIsNone(prep.request)
        execute_bounce_discard_mill_drain_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.cards["2"].zone, "graveyard")
        self.assertEqual(state.players["p2"].zones["hand"], [])
        self.assertEqual(
            state.players["p1"].stats[COMPELLING_DETERRENCE_STATS_KEY][-1]["discarded_ref"],
            "obj:2",
        )

    def test_compelling_deterrence_ruling_1_owner_chooses_including_bounced_card(self) -> None:
        """Ruling 1: with another card in hand, owner chooses between existing hand and bounced card."""
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            printed_name="Walking Corpse",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Zombie",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Hill Giant",
            zone="battlefield",
            owner="p2",
            controller="p1",  # stolen permanent: owner p2 still discards, not controller p1!
            type_line="Creature — Giant",
        )
        _add_card(
            state,
            object_id="3",
            ref="obj:3",
            printed_name="Swamp",
            zone="hand",
            owner="p2",
            type_line="Basic Land — Swamp",
        )
        item = _make_stack_item(
            stack_id="12",
            ref="stk:12",
            label="Compelling Deterrence",
            controller="p1",
            op=COMPELLING_DETERRENCE_OP,
            context={"target_ref": "obj:2"},
        )
        handler = self.choice_registry.handler_for_operation(COMPELLING_DETERRENCE_OP)
        prep = handler.prepare(sink, item, {"target_ref": "obj:2"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["owner_seat"], "p2")
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:2", "obj:3"))
        with self.assertRaises(SemanticChoiceError):
            handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_ref": "obj:1"})
        comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"discard_ref": "obj:2"})
        execute_bounce_discard_mill_drain_intent(sink, comp.intents[0])
        self.assertEqual(state.cards["2"].zone, "graveyard")
        self.assertEqual(state.cards["3"].zone, "hand")

    def test_compelling_deterrence_ruling_2_bounce_only_zombie_no_discard(self) -> None:
        """Ruling 2: targeting your only Zombie checks Zombie control *after* bounce -> no discard."""
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            printed_name="Walking Corpse",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Zombie",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Island",
            zone="hand",
            owner="p1",
            type_line="Basic Land — Island",
        )
        item = _make_stack_item(
            stack_id="13",
            ref="stk:13",
            label="Compelling Deterrence",
            controller="p1",
            op=COMPELLING_DETERRENCE_OP,
            context={"target_ref": "obj:1"},
        )
        handler = self.choice_registry.handler_for_operation(COMPELLING_DETERRENCE_OP)
        prep = handler.prepare(sink, item, {"target_ref": "obj:1"})
        self.assertIsNone(prep.request)
        execute_bounce_discard_mill_drain_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.cards["1"].zone, "hand")
        self.assertEqual(state.cards["2"].zone, "hand")
        self.assertEqual(state.players["p1"].zones.get("graveyard", []), [])
        rec = state.players["p1"].stats[COMPELLING_DETERRENCE_STATS_KEY][-1]
        self.assertFalse(rec["controls_zombie_after_bounce"])
        self.assertIsNone(rec["discarded_ref"])

    def test_compelling_deterrence_ruling_3_illegal_target_fizzles_no_discard(self) -> None:
        """Ruling 3: illegal target on resolution -> fizzles, nobody discards."""
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(
            state,
            object_id="1",
            ref="obj:1",
            printed_name="Walking Corpse",
            zone="battlefield",
            owner="p1",
            type_line="Creature — Zombie",
        )
        _add_card(
            state,
            object_id="2",
            ref="obj:2",
            printed_name="Forest",
            zone="battlefield",
            owner="p2",
            type_line="Basic Land — Forest",
        )
        _add_card(
            state,
            object_id="3",
            ref="obj:3",
            printed_name="Shock",
            zone="hand",
            owner="p2",
            type_line="Instant",
        )
        item = _make_stack_item(
            stack_id="14",
            ref="stk:14",
            label="Compelling Deterrence",
            controller="p1",
            op=COMPELLING_DETERRENCE_OP,
            context={"target_ref": "obj:2"},
        )
        handler = self.choice_registry.handler_for_operation(COMPELLING_DETERRENCE_OP)
        prep = handler.prepare(sink, item, {"target_ref": "obj:2"})
        self.assertIsNone(prep.request)
        execute_bounce_discard_mill_drain_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.cards["2"].zone, "battlefield")
        self.assertEqual(state.cards["3"].zone, "hand")
        self.assertTrue(state.players["p1"].stats[COMPELLING_DETERRENCE_STATS_KEY][-1]["fizzled"])

    def test_lilianas_indignation_mills_x_and_drains_2_per_creature(self) -> None:
        def run_once() -> str:
            state = _make_state(seed=99)
            sink = _TestSink(state, self.card_db)
            # Bottom -> Top order: lib[-1] is top of library.
            _add_card(state, object_id="1", ref="obj:1", printed_name="Swamp", zone="library", owner="p1", type_line="Basic Land — Swamp")
            _add_card(state, object_id="2", ref="obj:2", printed_name="Ravenous Rats", zone="library", owner="p1", type_line="Creature — Rat")
            _add_card(state, object_id="3", ref="obj:3", printed_name="Duress", zone="library", owner="p1", type_line="Sorcery")
            _add_card(state, object_id="4", ref="obj:4", printed_name="Walking Corpse", zone="library", owner="p1", type_line="Creature — Zombie")
            item = _make_stack_item(
                stack_id="20",
                ref="stk:20",
                label="Liliana's Indignation",
                controller="p1",
                op=LILIANAS_INDIGNATION_OP,
                context={"x_value": 3},
            )
            handler = self.choice_registry.handler_for_operation(LILIANAS_INDIGNATION_OP)
            self.assertIsInstance(handler, LilianasIndignationChoiceHandler)
            prep = handler.prepare(sink, item, {"x_value": 3})
            self.assertIsNotNone(prep.request)
            self.assertIsInstance(prep.request.choice, ScalarChoice)
            self.assertEqual(prep.request.choice.legal_values, ("p1", "p2"))
            comp = handler.complete(sink, item, prep.continuation_effect, prep.request, {"target_seat": "p2"})
            execute_bounce_discard_mill_drain_intent(sink, comp.intents[0])
            # Milled obj:4 (creature), obj:3 (sorcery), obj:2 (creature); obj:1 stays in library.
            self.assertEqual(state.players["p1"].zones["library"], ["1"])
            self.assertEqual(state.players["p2"].life, 16)
            rec = state.players["p1"].stats[LILIANAS_INDIGNATION_STATS_KEY][-1]
            self.assertEqual(rec["creature_milled_refs"], ["obj:4", "obj:2"])
            self.assertEqual(rec["life_lost"], 4)
            self.assertTrue(any(e.code == LILIANAS_INDIGNATION_EVENT for e in state.events))
            return authoritative_state_hash(state)

        self.assertEqual(run_once(), run_once())

    def test_lilianas_indignation_ruling_x_exceeds_library_no_game_loss(self) -> None:
        """Ruling 1: X >= library size does not cause the player to lose the game."""
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(state, object_id="1", ref="obj:1", printed_name="Diregraf Ghoul", zone="library", owner="p1", type_line="Creature — Zombie")
        _add_card(state, object_id="2", ref="obj:2", printed_name="Swamp", zone="library", owner="p1", type_line="Basic Land — Swamp")
        intent = MillXDrainCreatureCountIntent(
            controller="p1",
            source_ref="stk:21",
            target_seat="p2",
            x_value=10,
        )
        execute_bounce_discard_mill_drain_intent(sink, intent)
        self.assertEqual(state.players["p1"].zones["library"], [])
        self.assertTrue(state.players["p1"].in_game)
        self.assertEqual(state.players["p2"].life, 18)

    def test_lilianas_indignation_illegal_target_fizzles_no_mill(self) -> None:
        state = _make_state()
        state.players["p2"].in_game = False
        sink = _TestSink(state, self.card_db)
        _add_card(state, object_id="1", ref="obj:1", printed_name="Diregraf Ghoul", zone="library", owner="p1", type_line="Creature — Zombie")
        intent = MillXDrainCreatureCountIntent(
            controller="p1",
            source_ref="stk:22",
            target_seat="p2",
            x_value=1,
        )
        execute_bounce_discard_mill_drain_intent(sink, intent)
        self.assertEqual(state.players["p1"].zones["library"], ["1"])
        self.assertTrue(state.players["p1"].stats[LILIANAS_INDIGNATION_STATS_KEY][-1]["fizzled"])

    def test_standalone_owner_discard_handler(self) -> None:
        state = _make_state()
        sink = _TestSink(state, self.card_db)
        _add_card(state, object_id="1", ref="obj:1", printed_name="Walking Corpse", zone="battlefield", owner="p1", type_line="Creature — Zombie")
        _add_card(state, object_id="2", ref="obj:2", printed_name="Swamp", zone="hand", owner="p2", type_line="Basic Land — Swamp")
        handler = BounceDiscardOwnerCardChoiceHandler()
        item = _make_stack_item(stack_id="30", ref="stk:30", label="Compelling Deterrence", controller="p1", op="bounce_discard_owner_card_choice")
        prep = handler.prepare(sink, item, {"controller": "p1", "owner_seat": "p2", "bounced_ref": "obj:2"})
        self.assertIsNone(prep.request)
        self.assertIsInstance(prep.preparation_intents[0], OwnerDiscardIntent)
        execute_bounce_discard_mill_drain_intent(sink, prep.preparation_intents[0])
        self.assertEqual(state.cards["2"].zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
