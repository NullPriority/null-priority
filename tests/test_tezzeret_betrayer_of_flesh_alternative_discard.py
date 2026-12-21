"""Real CommanderEngine E2E and compiler-gate tests for Tezzeret, Betrayer of Flesh +1.

Verifies that Tezzeret's ``+1: Draw two cards. Then discard two cards unless you discard
an artifact card.`` compiles exact natively via ``draw-then-alternative-quality-discard-v1``
without weakening any mechanic gate, and executes end-to-end as a real loyalty ability
across matching/normal branches, <2-card and empty-hand cases, validation rejections,
privacy, and deterministic replay.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import tempfile
import unittest

from tests.common import ROOT, resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.activated_mana_nodes import activated_oracle_node
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession

TEZZERET_NAME = "Tezzeret, Betrayer of Flesh"
TEZZERET_ORACLE_ID = "5dedd5a9-bc5d-47bb-9ae1-7d683843d041"
TEZZERET_PLUS_ONE_TEXT = (
    "+1: Draw two cards. Then discard two cards unless you discard an artifact card."
)
TEZZERET_PLUS_ONE_TEMPLATE = "draw-then-alternative-quality-discard-v1"
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "tezzeret_betrayer_of_flesh.json"
REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
RULE_INDEX_PATH = ROOT / "rules" / "rule-index.json"


def _add_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    seq = getattr(engine, "_tezzeret_test_seq", 0) + 1
    engine._tezzeret_test_seq = seq  # type: ignore[attr-defined]
    object_id = f"tezobj{seq:08d}"
    safe = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe}-{seq:04d}"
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
        is_token=False,
        zone_timestamp=engine._next_zone_timestamp(),
        counters=dict(counters or {}),
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=(
            max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None
        ),
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _build_session(
    db: CardDatabase,
    registry: CapabilityRegistry,
    *,
    extra_card_names: tuple[str, ...] = (),
    seed: int = 290101,
) -> CommanderSession:
    deck = DeckDefinition(
        "Tezzeret Betrayer Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    sem = SemanticRegistry()
    card_names = (TEZZERET_NAME, *extra_card_names)
    records = [db.lookup(name) for name in card_names]
    register_generated_programs(
        db,
        sem,
        records,
        capability_registry=registry,
        capability_profile="commander_review",
        promote_exact_runtime_handlers=True,
        promote_exact_trigger_programs=True,
        promote_exact_effect_programs=True,
        promote_exact_capability_declarations=True,
    )
    engine = CommanderEngine.create(
        db, decks, first_player="A", config=GameConfig(seed=seed), semantics=sem
    )
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals or dec.kind != "mulligan.declare":
            break
        res = session.act(principals[0], {"action_id": "keep"})
        if not res.ok:
            break
    for _ in range(24):
        if engine.state.phase == "precombat_main" and engine.state.active_player == "A":
            break
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break
    return session


def _clear_hand(engine: CommanderEngine, seat: str) -> None:
    for oid in tuple(engine.state.players[seat].zones["hand"]):
        engine.move_card(oid, "library", log=False)


def _set_top_library(engine: CommanderEngine, seat: str, records: list[CardRecord]) -> list[CardInstance]:
    placed: list[CardInstance] = []
    lib = engine.state.players[seat].zones["library"]
    for idx, rec in enumerate(records):
        card = _add_card(engine, rec, seat, "library", ref=f"{seat}-top-draw-{idx}")
        lib.remove(card.object_id)
        placed.append(card)
    # Library top is the end of the list in CommanderEngine.
    for card in reversed(placed):
        lib.append(card.object_id)
    return placed


def _find_plus_one_action(session: CommanderSession, tezzeret_ref: str) -> dict:
    pkt = session.packet("pilot:A", full=True)
    decision = pkt.get("decision") or {}
    ctx_actions = list(((decision.get("ctx") or {}).get("legal") or {}).get("actions") or ())
    legal_actions = list(decision.get("legal_actions") or ())
    candidates = ctx_actions + legal_actions
    for action in candidates:
        aid = str(action.get("id", ""))
        text = json.dumps(action)
        if (
            (aid.startswith(f"activate:{tezzeret_ref}:") or action.get("card") == tezzeret_ref)
            and action.get("action") == "activate"
            and ("+1" in text or "Draw two cards" in text or "draw" in text.lower())
        ):
            return action
    for action in candidates:
        aid = str(action.get("id", ""))
        if aid.startswith(f"activate:{tezzeret_ref}:") and ":+1" in aid:
            return action
    raise AssertionError(
        f"Tezzeret +1 activate action not found among: {candidates}"
    )


def _checkpoint(session: CommanderSession) -> None:
    session.engine.state.pending_decision = None
    session.engine.pump()
    session.initial_checkpoint = checkpoint_envelope(session.state)
    session.commands.clear()
    session.decisions.clear()


def _resolve_until_decision_or_empty(session: CommanderSession, *, max_steps: int = 32):
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is None:
            return None
        if dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"Priority pass failed: {res.summary}")
    raise AssertionError("Stack did not resolve within max_steps")


def _with_withheld_capability(
    base_registry: CapabilityRegistry, capability_id: str
) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_PATH)
    row = next(c for c in raw["capabilities"] if c["id"] == capability_id)
    row["status"] = "blocked"
    row["blockers"] = ["Withheld for fail-closed gate verification"]
    reg = CapabilityRegistry(raw)
    if base_registry.evidence_fingerprint is not None:
        reg.mark_evidence_verified(base_registry.evidence_fingerprint)
    return reg


class TezzeretAlternativeDiscardCompilerGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.record = cls.db.lookup(TEZZERET_NAME)

    def test_all_five_nodes_compile_exact_without_mechanic_overrides(self) -> None:
        ir = compile_oracle_card(self.record, capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        nodes = ir.faces[0].nodes
        self.assertEqual(5, len(nodes))
        self.assertTrue(all(n.exact for n in nodes), [(n.template_id, n.exact) for n in nodes])

        plus_one = nodes[1]
        self.assertEqual("activated_ability", plus_one.kind)
        self.assertEqual(TEZZERET_PLUS_ONE_TEMPLATE, plus_one.template_id)
        self.assertEqual(TEZZERET_PLUS_ONE_TEXT, plus_one.text)
        self.assertEqual(
            (
                "activation.loyalty.positive_counter_cost",
                "choice.affected_player.alternative_discard",
                "choice.affected_player.fixed_discard",
                "counter.placement.quantity_replacement",
                "zone.change.destination_replacement",
                "zone.draw.library_to_hand",
            ),
            tuple(plus_one.capability_closure),
        )

    def test_plus_one_fails_closed_without_registry_or_required_capabilities(self) -> None:
        no_reg = compile_oracle_card(self.record, capability_registry=None)
        self.assertNotEqual("exact", no_reg.status)
        plus_one_no_reg = no_reg.faces[0].nodes[1]
        self.assertFalse(plus_one_no_reg.exact)
        blockers = {b for r in no_reg.material_residuals for b in r.blockers}
        self.assertIn("mechanic:alternative-quality-discard", blockers)
        self.assertIn("mechanic:cr-121-drawing-a-card", blockers)
        self.assertIn("mechanic:cr-402-hand", blockers)
        self.assertIn("mechanic:fixed-affected-player-discard", blockers)

        for cap_id in (
            "choice.affected_player.alternative_discard",
            "choice.affected_player.fixed_discard",
            "zone.draw.library_to_hand",
            "zone.change.destination_replacement",
            "activation.loyalty.positive_counter_cost",
        ):
            with self.subTest(withheld=cap_id):
                withheld = _with_withheld_capability(self.registry, cap_id)
                ir = compile_oracle_card(self.record, capability_registry=withheld)
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(ir.faces[0].nodes[1].exact)

    def test_tampered_alternative_discard_activation_stays_fail_closed(self) -> None:
        ir = compile_oracle_card(self.record, capability_registry=self.registry)
        plus_one = ir.faces[0].nodes[1]
        base_draw, base_discard = plus_one.effects

        tampered_cases = (
            ("hidden_false", (base_draw, {**base_discard, "hidden": False}), plus_one.mechanics),
            ("wrong_zone", (base_draw, {**base_discard, "zone": "battlefield"}), plus_one.mechanics),
            (
                "extra_unmapped_mechanic",
                plus_one.effects,
                (*plus_one.mechanics, "unmapped-extra-mechanic"),
            ),
            (
                "bad_count_schema",
                (base_draw, {**base_discard, "count": {**base_discard["count"], "schema_version": 2}}),
                plus_one.mechanics,
            ),
        )
        for label, effects, mechanics in tampered_cases:
            with self.subTest(case=label):
                residuals = []
                node = activated_oracle_node(
                    node_id="t-tamper",
                    line=TEZZERET_PLUS_ONE_TEXT,
                    span=SourceSpan(start=0, end=len(TEZZERET_PLUS_ONE_TEXT), line=1),
                    card_name=TEZZERET_NAME,
                    type_line=self.record.type_line,
                    keywords=(),
                    effect_template=lambda _text, *_args, e=effects, m=mechanics, **_kwargs: (
                        TEZZERET_PLUS_ONE_TEMPLATE,
                        e,
                        None,
                        m,
                    ),
                    trusted_mechanics=frozenset(),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertFalse(node.exact, f"Tampered case {label!r} must stay fail-closed")
                self.assertTrue(residuals)

    def test_generated_program_registration_trusts_plus_one(self) -> None:
        sem = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem,
            [self.record],
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        matching = [
            p
            for p in sem.programs_for_oracle(TEZZERET_ORACLE_ID)
            if p.provenance.get("template_id") == TEZZERET_PLUS_ONE_TEMPLATE
        ]
        self.assertEqual(1, len(matching))
        self.assertEqual("trusted", matching[0].trust_level)

    def test_fragment_declaration_schema_and_rule_ids(self) -> None:
        self.assertTrue(FRAGMENT_PATH.exists(), f"Missing fragment: {FRAGMENT_PATH}")
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_index = json.loads(RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rules = {r["rule_id"] for r in rule_index["rules"]}
        self.assertEqual(TEZZERET_ORACLE_ID, frag["oracle_id"])
        self.assertTrue(frag["capabilities"])
        for cap in frag["capabilities"]:
            self.assertEqual("passed", cap["dependency_fail_closed_status"])
            for rid in cap["official_rules"]:
                self.assertIn(rid, known_rules, f"Unknown CR rule {rid!r}")


class TezzeretAlternativeDiscardRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.tezzeret_rec = cls.db.lookup(TEZZERET_NAME)
        cls.sol_ring_rec = cls.db.lookup("Sol Ring")
        cls.plains_rec = cls.db.lookup("Plains")
        cls.spirit_rec = cls.db.lookup("Spirit of the Labyrinth")

    def _reject_preserving_state(self, session: CommanderSession, actor: str, command: dict) -> None:
        before = authoritative_state_hash(session.state)
        res = session.act(actor, command)
        self.assertFalse(res.ok, f"Expected rejection for {command!r}, got ok: {res.summary}")
        self.assertEqual(before, authoritative_state_hash(session.state))

    def _replay_and_check_hash(self, session: CommanderSession) -> CommanderSession:
        expected = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tezzeret-plus-one"
            session.save(path)
            result = replay_record(path, self.db, verify=True)
            self.assertTrue(result["ok"], result)
            self.assertEqual(expected, result["final_state_hash"])
            resumed = CommanderSession.load(self.db, path)
            self.assertEqual(expected, authoritative_state_hash(resumed.state))
        return resumed

    def test_plus_one_draws_two_offers_both_branches_validates_privacy_and_replay(self) -> None:
        for choose_artifact in (True, False):
            with self.subTest(choose_artifact=choose_artifact):
                session = _build_session(
                    self.db, self.registry, seed=290200 + int(choose_artifact)
                )
                eng = session.engine
                _clear_hand(eng, "A")
                tez = _add_card(
                    eng, self.tezzeret_rec, "A", "battlefield", counters={"loyalty": 4}
                )
                land_in_hand = _add_card(eng, self.plains_rec, "A", "hand", ref="A-initial-land")
                drawn_cards = _set_top_library(eng, "A", [self.sol_ring_rec, self.plains_rec])
                artifact_ref = drawn_cards[0].ref
                nonartifact_drawn_ref = drawn_cards[1].ref
                _checkpoint(session)

                activate_action = _find_plus_one_action(session, tez.ref)
                res = session.act("pilot:A", {"action_id": activate_action["id"]})
                self.assertTrue(res.ok, res.summary)
                self.assertEqual(5, eng.state.cards[tez.object_id].counters["loyalty"])

                dec = _resolve_until_decision_or_empty(session)
                self.assertIsNotNone(dec)
                self.assertEqual("choice.apnap", dec.kind)
                self.assertEqual(["A"], dec.actors)

                # Hand now has 1 initial land + 2 drawn cards = 3 cards.
                hand_ids = set(eng.state.players["A"].zones["hand"])
                self.assertEqual(3, len(hand_ids))
                self.assertIn(drawn_cards[0].object_id, hand_ids)
                self.assertIn(drawn_cards[1].object_id, hand_ids)

                # Privacy: opponents do not see A's private hand refs.
                for viewer in ("pilot:B", "pilot:C", "pilot:D"):
                    serialized = json.dumps(session.packet(viewer, full=True))
                    self.assertNotIn(land_in_hand.ref, serialized)
                    self.assertNotIn(artifact_ref, serialized)
                    self.assertNotIn(nonartifact_drawn_ref, serialized)

                ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual(
                    ["normal", "matching"],
                    [row["id"] for row in ctx["discard_options"]],
                )

                # Validation rejections preserve exact authoritative hash.
                self._reject_preserving_state(
                    session,
                    "pilot:B",
                    {"action_id": "choose", "cards": [artifact_ref], "discard_mode": "matching"},
                )
                self._reject_preserving_state(
                    session,
                    "pilot:A",
                    {"action_id": "choose", "cards": [land_in_hand.ref], "discard_mode": "matching"},
                )
                self._reject_preserving_state(
                    session,
                    "pilot:A",
                    {"action_id": "choose", "cards": [land_in_hand.ref], "discard_mode": "normal"},
                )
                self._reject_preserving_state(
                    session,
                    "pilot:A",
                    {
                        "action_id": "choose",
                        "cards": [land_in_hand.ref, land_in_hand.ref],
                        "discard_mode": "normal",
                    },
                )
                self._reject_preserving_state(
                    session,
                    "pilot:A",
                    {"action_id": "choose", "cards": [artifact_ref], "discard_mode": "bogus"},
                )

                # Deterministic replay before choice.
                self._replay_and_check_hash(session)

                if choose_artifact:
                    choice = {
                        "action_id": "choose",
                        "cards": [artifact_ref],
                        "discard_mode": "matching",
                    }
                    expected_hand = 2
                    expected_gy = 1
                else:
                    choice = {
                        "action_id": "choose",
                        "cards": [land_in_hand.ref, nonartifact_drawn_ref],
                        "discard_mode": "normal",
                    }
                    expected_hand = 1
                    expected_gy = 2

                res = session.act("pilot:A", choice)
                self.assertTrue(res.ok, res.summary)
                self.assertIsNone(_resolve_until_decision_or_empty(session))
                self.assertEqual(expected_hand, len(eng.state.players["A"].zones["hand"]))
                self.assertEqual(expected_gy, len(eng.state.players["A"].zones["graveyard"]))
                if choose_artifact:
                    self.assertEqual("graveyard", eng.state.cards[drawn_cards[0].object_id].zone)
                    self.assertEqual("hand", eng.state.cards[land_in_hand.object_id].zone)
                else:
                    self.assertEqual("hand", eng.state.cards[drawn_cards[0].object_id].zone)
                    self.assertEqual("graveyard", eng.state.cards[land_in_hand.object_id].zone)

                # Deterministic replay after choice.
                self._replay_and_check_hash(session)

    def test_plus_one_without_artifact_in_hand_offers_only_normal_mode(self) -> None:
        session = _build_session(self.db, self.registry, seed=290210)
        eng = session.engine
        _clear_hand(eng, "A")
        tez = _add_card(eng, self.tezzeret_rec, "A", "battlefield", counters={"loyalty": 4})
        land0 = _add_card(eng, self.plains_rec, "A", "hand", ref="A-only-land-0")
        drawn = _set_top_library(eng, "A", [self.plains_rec, self.plains_rec])
        _checkpoint(session)

        activate_action = _find_plus_one_action(session, tez.ref)
        res = session.act("pilot:A", {"action_id": activate_action["id"]})
        self.assertTrue(res.ok, res.summary)

        dec = _resolve_until_decision_or_empty(session)
        self.assertIsNotNone(dec)
        self.assertEqual("choice.apnap", dec.kind)
        ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["normal"], [row["id"] for row in ctx["discard_options"]])

        self._reject_preserving_state(
            session,
            "pilot:A",
            {"action_id": "choose", "cards": [land0.ref], "discard_mode": "matching"},
        )
        res = session.act(
            "pilot:A",
            {"action_id": "choose", "cards": [land0.ref, drawn[0].ref], "discard_mode": "normal"},
        )
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_resolve_until_decision_or_empty(session))
        self.assertEqual([drawn[1].object_id], eng.state.players["A"].zones["hand"])
        self._replay_and_check_hash(session)

    def test_plus_one_with_less_than_two_cards_and_empty_hand_after_prevented_draws(self) -> None:
        # Case 1: 1 non-artifact card in hand after draws prevented by Spirit of the Labyrinth.
        for with_artifact in (False, True):
            with self.subTest(cards_in_hand=1, with_artifact=with_artifact):
                session = _build_session(
                    self.db,
                    self.registry,
                    extra_card_names=("Spirit of the Labyrinth",),
                    seed=290220 + int(with_artifact),
                )
                eng = session.engine
                _clear_hand(eng, "A")
                tez = _add_card(
                    eng, self.tezzeret_rec, "A", "battlefield", counters={"loyalty": 4}
                )
                _add_card(eng, self.spirit_rec, "B", "battlefield")
                # Seat A already drew 1 card this turn -> Spirit prevents both Tezzeret draws.
                eng.state.players["A"].stats["cards_drawn_by_turn"] = {
                    str(eng.state.turn_sequence): 1
                }
                rec = self.sol_ring_rec if with_artifact else self.plains_rec
                sole = _add_card(eng, rec, "A", "hand", ref="A-sole-card")
                _checkpoint(session)

                activate_action = _find_plus_one_action(session, tez.ref)
                res = session.act("pilot:A", {"action_id": activate_action["id"]})
                self.assertTrue(res.ok, res.summary)

                dec = _resolve_until_decision_or_empty(session)
                self.assertIsNotNone(dec)
                self.assertEqual("choice.apnap", dec.kind)
                ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
                expected_modes = ["normal", "matching"] if with_artifact else ["normal"]
                self.assertEqual(expected_modes, [row["id"] for row in ctx["discard_options"]])
                self.assertEqual(1, ctx["discard_options"][0]["choice_schema"]["cards"]["minimum"])

                mode = "matching" if with_artifact else "normal"
                res = session.act(
                    "pilot:A",
                    {"action_id": "choose", "cards": [sole.ref], "discard_mode": mode},
                )
                self.assertTrue(res.ok, res.summary)
                self.assertIsNone(_resolve_until_decision_or_empty(session))
                self.assertEqual([], eng.state.players["A"].zones["hand"])
                self.assertEqual("graveyard", eng.state.cards[sole.object_id].zone)
                self._replay_and_check_hash(session)

        # Case 2: 0 cards in hand after draws prevented -> resolves cleanly with no discard choice.
        session_empty = _build_session(
            self.db,
            self.registry,
            extra_card_names=("Spirit of the Labyrinth",),
            seed=290225,
        )
        eng_empty = session_empty.engine
        _clear_hand(eng_empty, "A")
        tez_empty = _add_card(
            eng_empty, self.tezzeret_rec, "A", "battlefield", counters={"loyalty": 4}
        )
        _add_card(eng_empty, self.spirit_rec, "B", "battlefield")
        eng_empty.state.players["A"].stats["cards_drawn_by_turn"] = {
            str(eng_empty.state.turn_sequence): 1
        }
        _checkpoint(session_empty)

        activate_action = _find_plus_one_action(session_empty, tez_empty.ref)
        res = session_empty.act("pilot:A", {"action_id": activate_action["id"]})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_resolve_until_decision_or_empty(session_empty))
        self.assertEqual([], eng_empty.state.players["A"].zones["hand"])
        self.assertEqual([], eng_empty.state.players["A"].zones["graveyard"])
        self._replay_and_check_hash(session_empty)


if __name__ == "__main__":
    unittest.main()
