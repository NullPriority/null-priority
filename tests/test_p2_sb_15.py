"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-15`` (2 Bobbleheads, PIP).

Covers:
1. Luck Bobblehead (d870a93a-8399-4004-9b45-2b49b001f165, PIP)
   - {1}, {T}: Roll X six-sided dice, where X is the number of Bobbleheads you control.
     Create a tapped Treasure token for each even result. If you rolled 6 exactly seven
     times, you win the game.
   - Official Scryfall rulings (2024-03-08):
     * 68462: The value of X is determined only once, as the ability resolves.
     * 68464: Win only if you rolled 6 exactly seven times during this single resolution;
       previous die rolls don't matter.

2. Perception Bobblehead (f0bcdc43-c43d-4ce7-a283-b8dcab4fc497, PIP)
   - {3}, {T}: Look at the top X cards of your library, where X is the number of
     Bobbleheads you control. You may cast a spell with mana value 3 or less from among
     them without paying its mana cost. Put the rest on the bottom of your library in a
     random order.
   - Official Scryfall rulings (2024-03-08):
     * 76055: If a spell cast has {X} in its mana cost, X must be 0.
     * 76056: No alternative costs allowed; additional costs may/must be paid.
     * 76057: Choice is made during resolution; card-type timing restrictions are ignored.
     * 76058: The value of X is determined only once, as the ability resolves.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.die_roll_occurrence import FixedDieRollOccurrence
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.p2_mana_casting_02_runtime import (
    LUCK_BOBBLEHEAD_CAPABILITY,
    LUCK_BOBBLEHEAD_NAME,
    LUCK_BOBBLEHEAD_OP,
    LUCK_BOBBLEHEAD_ORACLE_ID,
    LUCK_BOBBLEHEAD_RUNTIME_DEPS,
    LUCK_BOBBLEHEAD_TEMPLATE_ID,
    PERCEPTION_BOBBLEHEAD_CAPABILITY,
    PERCEPTION_BOBBLEHEAD_NAME,
    PERCEPTION_BOBBLEHEAD_OP,
    PERCEPTION_BOBBLEHEAD_ORACLE_ID,
    PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS,
    PERCEPTION_BOBBLEHEAD_TEMPLATE_ID,
    count_controlled_bobbleheads,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_15.json"

_TARGET_ORACLE_IDS = (LUCK_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_ORACLE_ID)
_TARGET_OPS = frozenset({LUCK_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_OP})


def _cloned_registry_with_sb15_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (LUCK_BOBBLEHEAD_CAPABILITY, list(LUCK_BOBBLEHEAD_RUNTIME_DEPS)),
        (PERCEPTION_BOBBLEHEAD_CAPABILITY, list(PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb15_program(prog) -> bool:
    return any(hasattr(e, "get") and e.get("op") in _TARGET_OPS for e in (prog.effects or ()))


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    include_platinum_angel: bool = False,
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB15 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb15_trusted()
    sem = SemanticRegistry()

    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    extra_oracle_ids: list[str] = []
    if include_platinum_angel:
        pa_rec = db.lookup("Platinum Angel")
        records.append(pa_rec)
        extra_oracle_ids.append(pa_rec.oracle_id)

    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in (*_TARGET_ORACLE_IDS, *extra_oracle_ids):
        for prog in list(sem.programs_for_oracle(oid)):
            if oid in extra_oracle_ids or _is_sb15_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb15_seq"):
        engine._p2_sb15_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb15_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb15obj{engine._p2_sb15_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref)


def _set_library_top(engine: CommanderEngine, seat: str, card_names_top_first: list[str]) -> list[CardInstance]:
    """Place specific real cards on top of ``seat``'s library in top-first order."""
    library = engine.state.players[seat].zones["library"]
    placed: list[CardInstance] = []
    # Append in reverse so index 0 of card_names_top_first ends up at library[-1] (the top).
    for name in reversed(card_names_top_first):
        card = _add_card(engine, name, seat=seat, zone="library")
        placed.append(card)
    # Confirm top-first ordering matches library[-len(placed):].
    assert library[-len(placed):] == [c.object_id for c in placed]
    return list(reversed(placed))


def _program_for_op(engine: CommanderEngine, oracle_id: str, op: str):
    return next(
        p
        for p in engine.semantics.programs_for_oracle(oracle_id)
        if any(hasattr(e, "get") and e.get("op") == op for e in (p.effects or ()))
    )


def _make_activation_item(
    engine: CommanderEngine,
    source: CardInstance,
    oracle_id: str,
    op: str,
    label: str,
    *,
    ref: str = "s-sb15-1",
    controller: str = "A",
    stack_id: int = 1,
) -> StackItem:
    prog = _program_for_op(engine, oracle_id, op)
    return StackItem(
        stack_id=stack_id,
        ref=ref,
        kind="activated_ability",
        controller=controller,
        label=label,
        source_object_id=source.object_id,
        semantic_key=prog.key,
        targets=[],
        context={"source_logical_object_id": source.logical_object_id},
    )


def _push_and_pass_until_choice_or_clear(session: CommanderSession, item: StackItem, *, max_steps: int = 40):
    engine = session.engine
    engine.state.stack.append(item)
    engine._grant_priority(engine.state.active_player)
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def _treasure_tokens(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.controller == seat
        and c.is_token
        and "treasure" in c.printed_name.lower()
    ]


class P2Sb15WireAndCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.trusted_reg = _cloned_registry_with_sb15_trusted()

    def test_native_rules_extension_and_wire_discovery_p2_sb_15(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        native_name = Path(str(_quorune_rules_native.__file__)).name
        self.assertTrue(
            native_name.startswith("_quorune_rules_native")
            and native_name.endswith((".pyd", ".so")),
            f"Unexpected native extension filename: {native_name}",
        )
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)
        handlers = [h for h in discover_p2_face_handlers(refresh=True) if "p2_b1_25" in h.source]
        self.assertEqual(len(handlers), 2)

    def test_compile_register_and_bind_both_bobbleheads(self) -> None:
        hreg = default_semantic_handler_registry()
        creg = default_semantic_choice_registry()
        self.assertIsNotNone(hreg.describe(LUCK_BOBBLEHEAD_OP))
        self.assertIn(PERCEPTION_BOBBLEHEAD_OP, creg.operations)

        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        sem = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        for rec, expected_op, expected_tpl, expected_generic in (
            (records[0], LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_TEMPLATE_ID, 1),
            (records[1], PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_TEMPLATE_ID, 3),
        ):
            ir = compile_oracle_card(
                rec,
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            face = ir.faces[0]
            self.assertEqual(len(face.nodes), 2)
            self.assertEqual(face.nodes[0].kind, "mana_ability")
            self.assertEqual(face.nodes[1].kind, "activated_ability")
            self.assertTrue(face.nodes[1].lowerable)
            self.assertEqual(face.nodes[1].template_id, expected_tpl)
            self.assertEqual(face.nodes[1].cost["mana"]["GENERIC"], expected_generic)
            self.assertTrue(face.nodes[1].cost["tap_source"])
            self.assertEqual(face.nodes[1].effects[0]["op"], expected_op)
            progs = [p for p in sem.programs_for_oracle(rec.oracle_id) if _is_sb15_program(p)]
            self.assertEqual(len(progs), 1)
            bound = bind_semantic_program_runtime(
                progs[0],
                capability_registry=self.trusted_reg,
                profile="commander_review",
            )
            self.assertIsNotNone(bound)
            # Only pre-promotion closure_untrusted is expected before Hub capability promotion.
            real_blockers = [b for b in bound.get("blockers", []) if b != "capability:closure_untrusted"]
            self.assertEqual(real_blockers, [])

    def test_cap_fragment_schema_and_test_references(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"Untracked local cap fragment not present in clean snapshot: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-15")
        self.assertEqual(doc["base_bundle"], "p2-b1-25")
        cap_ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(cap_ids, {LUCK_BOBBLEHEAD_CAPABILITY, PERCEPTION_BOBBLEHEAD_CAPABILITY})
        for cap in doc["capabilities"]:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for field in (
                "positive_tests",
                "negative_tests",
                "interaction_tests",
                "multiplayer_tests",
                "privacy_tests",
                "replay_tests",
            ):
                self.assertTrue(cap[field], f"{cap['id']} missing {field}")
                for dotted in cap[field]:
                    _, _, cls_name, method_name = dotted.split(".")
                    self.assertTrue(hasattr(globals()[cls_name], method_name), f"Missing test {dotted}")


class P2Sb15LuckBobbleheadEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_luck_bobblehead_rolls_x_and_creates_tapped_treasures_for_evens(self) -> None:
        session, _ = _build_session(self.db, seed=42)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        self.assertEqual(count_controlled_bobbleheads(engine, "A"), 3)

        item = _make_activation_item(
            engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-1"
        )
        _push_and_pass_until_choice_or_clear(session, item)

        roll_events = [e for e in engine.state.events if e.code == "die.roll"]
        self.assertEqual(len(roll_events), 3)
        results = [int(e.details["result"]) for e in roll_events]
        self.assertTrue(all(1 <= r <= 6 for r in results))
        expected_evens = sum(1 for r in results if r % 2 == 0)
        treasures = _treasure_tokens(engine, "A")
        self.assertEqual(len(treasures), expected_evens)
        self.assertTrue(all(t.tapped for t in treasures))
        self.assertFalse(engine.state.game_over)

    def test_luck_bobblehead_wins_on_exact_seven_sixes(self) -> None:
        session, _ = _build_session(self.db, seed=7)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        for _ in range(6):
            _add_card(engine, "Strength Bobblehead", seat="A")
        self.assertEqual(count_controlled_bobbleheads(engine, "A"), 7)

        fake_occ = FixedDieRollOccurrence("A", "s-luck-win:0", 6, (6,) * 7, (), (6,) * 7)
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=fake_occ):
            item = _make_activation_item(
                engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-win"
            )
            _push_and_pass_until_choice_or_clear(session, item)

        self.assertEqual(len(_treasure_tokens(engine, "A")), 7)
        self.assertTrue(all(t.tapped for t in _treasure_tokens(engine, "A")))
        self.assertTrue(engine.state.game_over)
        self.assertEqual(engine.state.winner, "A")

    def test_luck_bobblehead_six_or_eight_sixes_does_not_win_and_prior_rolls_ignored(self) -> None:
        # Scryfall 2024-03-08 (68464): 5 sixes + 2 sixes across two resolutions does NOT win;
        # 6 sixes in one resolution does NOT win; 8 sixes in one resolution does NOT win.
        for rolls_seq in (
            [(6, 6, 6, 6, 6, 1), (6, 6, 2, 2, 2, 2)],
            [(6, 6, 6, 6, 6, 6)],
            [(6,) * 8],
        ):
            with self.subTest(rolls_seq=rolls_seq):
                session, _ = _build_session(self.db, seed=19)
                engine = session.engine
                luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
                for _ in range(len(rolls_seq[0]) - 1):
                    _add_card(engine, "Strength Bobblehead", seat="A")
                for idx, results in enumerate(rolls_seq, start=1):
                    fake_occ = FixedDieRollOccurrence("A", f"s-luck-{idx}:0", 6, results, (), results)
                    with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=fake_occ):
                        item = _make_activation_item(
                            engine,
                            luck,
                            LUCK_BOBBLEHEAD_ORACLE_ID,
                            LUCK_BOBBLEHEAD_OP,
                            LUCK_BOBBLEHEAD_NAME,
                            ref=f"s-luck-{idx}",
                            stack_id=idx,
                        )
                        _push_and_pass_until_choice_or_clear(session, item)
                self.assertFalse(engine.state.game_over)
                self.assertIsNone(engine.state.winner)

    def test_luck_bobblehead_x_zero_rolls_nothing(self) -> None:
        session, _ = _build_session(self.db, seed=5)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        item = _make_activation_item(
            engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-0"
        )
        # Destroy Luck Bobblehead before resolution -> X is 0 as ability resolves (ruling 68462).
        engine.state.players["A"].zones["battlefield"].remove(luck.object_id)
        luck.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(luck.object_id)

        _push_and_pass_until_choice_or_clear(session, item)
        self.assertEqual([e for e in engine.state.events if e.code == "die.roll"], [])
        self.assertEqual(len(_treasure_tokens(engine, "A")), 0)
        self.assertFalse(engine.state.game_over)

    def test_luck_bobblehead_counts_x_at_resolution_not_activation(self) -> None:
        session, _ = _build_session(self.db, seed=101)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        item = _make_activation_item(
            engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-res"
        )
        engine.state.stack.append(item)
        # Add 2 more Bobbleheads after activation, before resolution -> rolls 3 dice.
        _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)

        engine._grant_priority(engine.state.active_player)
        for _ in range(16):
            if not session.state.stack:
                break
            res = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        roll_events = [e for e in engine.state.events if e.code == "die.roll"]
        self.assertEqual(len(roll_events), 3)

    def test_luck_bobblehead_respects_cannot_win_restriction(self) -> None:
        session, _ = _build_session(self.db, seed=33, include_platinum_angel=True)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        for _ in range(6):
            _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, "Platinum Angel", seat="B")

        fake_occ = FixedDieRollOccurrence("A", "s-luck-pa:0", 6, (6,) * 7, (), (6,) * 7)
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=fake_occ):
            item = _make_activation_item(
                engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-pa"
            )
            _push_and_pass_until_choice_or_clear(session, item)

        self.assertEqual(len(_treasure_tokens(engine, "A")), 7)
        self.assertFalse(engine.state.game_over)
        self.assertIsNone(engine.state.winner)

    def test_luck_bobblehead_ignores_opponent_bobbleheads_and_wins_multiplayer(self) -> None:
        session, _ = _build_session(self.db, seed=55)
        engine = session.engine
        luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="B")
        _add_card(engine, "Strength Bobblehead", seat="C")
        self.assertEqual(count_controlled_bobbleheads(engine, "A"), 1)

        item = _make_activation_item(
            engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-mp"
        )
        _push_and_pass_until_choice_or_clear(session, item)
        self.assertEqual(len([e for e in engine.state.events if e.code == "die.roll"]), 1)

        # Verify winning ends the 4-player game with A as winner.
        for _ in range(6):
            _add_card(engine, "Strength Bobblehead", seat="A")
        fake_occ = FixedDieRollOccurrence("A", "s-luck-mp-win:0", 6, (6,) * 7, (), (6,) * 7)
        with patch("quorune.rules.night_shift_dice.roll_adjusted_game_die", return_value=fake_occ):
            item2 = _make_activation_item(
                engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-mp-win", stack_id=2
            )
            _push_and_pass_until_choice_or_clear(session, item2)
        self.assertTrue(engine.state.game_over)
        self.assertEqual(engine.state.winner, "A")

    def test_luck_bobblehead_replay_determinism(self) -> None:
        from quorune.model import GameState

        outcomes: list[tuple[list[int], int, bool]] = []
        roundtrip_hashes: list[tuple[str, str]] = []
        for _ in range(2):
            session, _ = _build_session(self.db, seed=777)
            engine = session.engine
            luck = _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
            _add_card(engine, "Strength Bobblehead", seat="A")
            _add_card(engine, "Strength Bobblehead", seat="A")
            item = _make_activation_item(
                engine, luck, LUCK_BOBBLEHEAD_ORACLE_ID, LUCK_BOBBLEHEAD_OP, LUCK_BOBBLEHEAD_NAME, ref="s-luck-det"
            )
            _push_and_pass_until_choice_or_clear(session, item)
            results = [int(e.details["result"]) for e in engine.state.events if e.code == "die.roll"]
            treasures = _treasure_tokens(engine, "A")
            outcomes.append((results, len(treasures), all(t.tapped for t in treasures)))
            h_before = authoritative_state_hash(engine.state)
            restored = GameState.from_dict(engine.state.to_dict(include_ephemeral=False))
            h_after = authoritative_state_hash(restored)
            roundtrip_hashes.append((h_before, h_after))
        self.assertEqual(outcomes[0], outcomes[1])
        for h_before, h_after in roundtrip_hashes:
            self.assertEqual(len(h_before), 64)
            self.assertEqual(h_before, h_after)


class P2Sb15PerceptionBobbleheadEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_perception_casts_mv3_sorcery_free_during_resolution_and_bottoms_rest(self) -> None:
        session, _ = _build_session(self.db, seed=123)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        untouched, divination, hill_giant, sol_ring = _set_library_top(
            engine, "A", ["Opt", "Divination", "Hill Giant", "Sol Ring"]
        )
        # Re-put Opt at index -4 and top 3 = [Divination, Hill Giant, Sol Ring]
        lib = engine.state.players["A"].zones["library"]
        lib.remove(untouched.object_id)
        idx = min(lib.index(c.object_id) for c in (divination, hill_giant, sol_ring))
        lib.insert(idx, untouched.object_id)
        self.assertEqual(lib[-3:], [sol_ring.object_id, hill_giant.object_id, divination.object_id])
        self.assertEqual(lib[-4], untouched.object_id)

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-1"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        opts = dec.payload_by_actor["A"]["cast_options"]
        offered_cards = {o["card"] for o in opts}
        # MV 3 Divination & MV 1 Sol Ring eligible; MV 4 Hill Giant excluded.
        self.assertEqual(offered_cards, {divination.ref, sol_ring.ref})

        div_opt = next(o for o in opts if o["card"] == divination.ref)
        res = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "cost_option": div_opt["id"]})
        self.assertTrue(res.ok, res.summary)

        # Divination is on the stack as a cast spell; rest are on bottom; Opt untouched at top.
        self.assertEqual(divination.zone, "stack")
        self.assertTrue(any(s.kind == "spell" and s.card_object_id == divination.object_id for s in engine.state.stack))
        lib = engine.state.players["A"].zones["library"]
        self.assertEqual(set(lib[:2]), {hill_giant.object_id, sol_ring.object_id})
        self.assertEqual(lib[-1], untouched.object_id)

    def test_perception_x_spell_cast_with_x_zero(self) -> None:
        session, _ = _build_session(self.db, seed=21)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        (ballista,) = _set_library_top(engine, "A", ["Walking Ballista"])

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-x"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["cast_options"]
        self.assertEqual(len(opts), 1)
        self.assertEqual(opts[0]["card"], ballista.ref)
        res = session.act("pilot:A", {"action_id": "choose", "choice": "cast", "cost_option": opts[0]["id"]})
        self.assertTrue(res.ok, res.summary)
        cast_events = [
            e for e in engine.state.events
            if e.code == "stack.cast" and e.details.get("object") == ballista.ref
        ]
        self.assertEqual(len(cast_events), 1)
        self.assertEqual(cast_events[0].details.get("from"), "library")
        self.assertEqual(int(cast_events[0].details.get("x") or 0), 0)
        self.assertEqual(cast_events[0].details.get("payment", {}), {})
        # Permanent spell auto-resolves with X=0 (0/0, zero +1/+1 counters) and dies to SBA.
        self.assertIn(ballista.zone, {"stack", "graveyard"})
        if ballista.zone == "stack":
            spell_item = next(s for s in engine.state.stack if s.kind == "spell" and s.card_object_id == ballista.object_id)
            self.assertEqual(int(spell_item.x_value or 0), 0)

    def test_perception_rejects_mv4_and_lands_auto_bottoms_all(self) -> None:
        session, _ = _build_session(self.db, seed=29)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, "Strength Bobblehead", seat="A")
        serra, hill, plains, opt = _set_library_top(engine, "A", ["Serra Angel", "Hill Giant", "Plains", "Opt"])
        lib = engine.state.players["A"].zones["library"]
        # Move Opt just below the top 3.
        lib.remove(opt.object_id)
        idx = min(lib.index(c.object_id) for c in (serra, hill, plains))
        lib.insert(idx, opt.object_id)

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-none"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        # No eligible spell -> auto-continued cleanly without prompting.
        self.assertIsNone(dec)
        lib = engine.state.players["A"].zones["library"]
        self.assertEqual(set(lib[:3]), {serra.object_id, hill.object_id, plains.object_id})
        self.assertEqual(lib[-1], opt.object_id)

    def test_perception_decline_puts_all_looked_on_bottom_and_keeps_top(self) -> None:
        session, _ = _build_session(self.db, seed=31)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="A")
        sol_ring, bears, opt = _set_library_top(engine, "A", ["Sol Ring", "Grizzly Bears", "Opt"])
        lib = engine.state.players["A"].zones["library"]
        lib.remove(opt.object_id)
        idx = min(lib.index(c.object_id) for c in (sol_ring, bears))
        lib.insert(idx, opt.object_id)

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-dec"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        self.assertIsNotNone(dec)
        res = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(res.ok, res.summary)

        lib = engine.state.players["A"].zones["library"]
        self.assertEqual(set(lib[:2]), {sol_ring.object_id, bears.object_id})
        self.assertEqual(lib[-1], opt.object_id)

    def test_perception_counts_x_at_resolution_not_activation(self) -> None:
        session, _ = _build_session(self.db, seed=41)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        c1, c2, c3 = _set_library_top(engine, "A", ["Sol Ring", "Grizzly Bears", "Opt"])

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-res"
        )
        engine.state.stack.append(item)
        # Add 2 more Bobbleheads after activation, before resolution -> looks at 3 cards.
        _add_card(engine, "Strength Bobblehead", seat="A")
        _add_card(engine, LUCK_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        engine._grant_priority(engine.state.active_player)

        dec = None
        for _ in range(16):
            if session.state.pending_decision is not None and session.state.pending_decision.kind != "priority":
                dec = session.state.pending_decision
                break
            res = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertIsNotNone(dec)
        looked_ids = {row["id"] for row in dec.payload_by_actor["A"]["looked_cards"]}
        self.assertEqual(looked_ids, {c1.ref, c2.ref, c3.ref})

    def test_perception_excludes_alternative_costs_and_ignores_timing(self) -> None:
        session, _ = _build_session(self.db, seed=61)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        # Provide a legal target artifact controlled by an opponent so Vandalblast is castable.
        _add_card(engine, "Sol Ring", seat="B")
        # Opponent's turn / non-main-phase -> normal sorcery timing would forbid Vandalblast.
        engine.state.active_player = "B"
        engine.state.step = "upkeep"
        (vandal,) = _set_library_top(engine, "A", ["Vandalblast"])

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-alt"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        self.assertIsNotNone(dec)
        opts = dec.payload_by_actor["A"]["cast_options"]
        self.assertTrue(opts)
        # Scryfall 2024-03-08 (76056): no alternative costs (e.g. overload) allowed.
        self.assertTrue(all(o.get("cast_method") is None for o in opts))
        self.assertTrue(all(o["card"] == vandal.ref for o in opts))

    def test_perception_privacy_opponents_never_see_looked_cards(self) -> None:
        session, _ = _build_session(self.db, seed=88)
        engine = session.engine
        perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
        _add_card(engine, "Strength Bobblehead", seat="A")
        divination, hill_giant = _set_library_top(engine, "A", ["Divination", "Hill Giant"])

        item = _make_activation_item(
            engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-priv"
        )
        dec = _push_and_pass_until_choice_or_clear(session, item)
        self.assertIsNotNone(dec)
        self.assertIn("A", dec.payload_by_actor)
        self.assertNotIn("B", dec.payload_by_actor)

        for card in (divination, hill_giant):
            self.assertEqual(card.known_to, ["A"])
            self.assertEqual(card.revealed_to, [])

        projector = StateProjector(engine.card_db, engine.state)
        self.assertTrue(projector._card_visible(divination, "pilot:A"))
        self.assertFalse(projector._card_visible(divination, "pilot:B"))
        self.assertFalse(projector._card_visible(hill_giant, "pilot:B"))
        opp_view = json.dumps(projector._snapshot("pilot:B"))
        self.assertNotIn(divination.ref, opp_view)
        self.assertNotIn(hill_giant.ref, opp_view)

    def test_perception_replay_determinism(self) -> None:
        from quorune.model import GameState

        bottom_names: list[list[str]] = []
        roundtrip_hashes: list[tuple[str, str]] = []
        for _ in range(2):
            session, _ = _build_session(self.db, seed=909)
            engine = session.engine
            perc = _add_card(engine, PERCEPTION_BOBBLEHEAD_ORACLE_ID, seat="A", by_oid=True)
            _add_card(engine, "Strength Bobblehead", seat="A")
            _add_card(engine, "Strength Bobblehead", seat="A")
            _set_library_top(engine, "A", ["Sol Ring", "Grizzly Bears", "Hill Giant"])
            item = _make_activation_item(
                engine, perc, PERCEPTION_BOBBLEHEAD_ORACLE_ID, PERCEPTION_BOBBLEHEAD_OP, PERCEPTION_BOBBLEHEAD_NAME, ref="s-perc-det"
            )
            dec = _push_and_pass_until_choice_or_clear(session, item)
            self.assertIsNotNone(dec)
            res = session.act("pilot:A", {"action_id": "choose", "choice": "decline"})
            self.assertTrue(res.ok, res.summary)
            bottom_oids = list(engine.state.players["A"].zones["library"][:3])
            bottom_names.append([engine.state.cards[oid].printed_name for oid in bottom_oids])
            h_before = authoritative_state_hash(engine.state)
            restored = GameState.from_dict(engine.state.to_dict(include_ephemeral=False))
            h_after = authoritative_state_hash(restored)
            roundtrip_hashes.append((h_before, h_after))
        self.assertEqual(bottom_names[0], bottom_names[1])
        for h_before, h_after in roundtrip_hashes:
            self.assertEqual(len(h_before), 64)
            self.assertEqual(h_before, h_after)


if __name__ == "__main__":
    unittest.main()
