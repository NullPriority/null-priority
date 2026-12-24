"""Unit tests for block-pair burn triggers and fixed-mana Escalate modes:

1. Assembled Alphas (151a681d-a350-4d1d-86cd-b80d58602810)
2. Blessed Alliance (48b67778-6616-4563-8456-62f302649768)
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.record import authoritative_state_hash
from quorune.semantic_choices.block_burn_and_escalate_modes import (
    BlessedAllianceModesChoiceHandler,
    BlessedAllianceSacrificeChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.block_burn_and_escalate_modes import (
    ASSEMBLED_ALPHAS_CAPABILITY,
    ASSEMBLED_ALPHAS_DAMAGE,
    ASSEMBLED_ALPHAS_EVENT,
    ASSEMBLED_ALPHAS_ORACLE_ID,
    ASSEMBLED_ALPHAS_STATS_KEY,
    BLESSED_ALLIANCE_CAPABILITY,
    BLESSED_ALLIANCE_EVENT,
    BLESSED_ALLIANCE_LIFE_GAIN,
    BLESSED_ALLIANCE_MODE_GAIN_LIFE,
    BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,
    BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
    BLESSED_ALLIANCE_ORACLE_ID,
    BLESSED_ALLIANCE_STATS_KEY,
    BlessedAllianceIntent,
    BlockBurnIntent,
    bind_block_burn_or_escalate_effect,
    blessed_alliance_mana_value,
    blessed_alliance_total_cost,
    build_block_burn_intents,
    execute_block_burn_or_escalate_intent,
    remains_blocked_after_blocker_destruction,
)
from quorune.semantic_runtime.context import SemanticNodeError
from tests.common import resolve_pinned_card_db

FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "block_burn_and_escalate_modes.json"
)
CREATURE_TYPE_LINE = "Creature — Wolf"
SMALL_CREATURE_TYPE_LINE = "Creature — Human Soldier"


class _FakeSink:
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
                phase="combat",
                step="declare_blockers",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(seats: tuple[str, ...] = ("p1", "p2", "p3"), seed: int = 7) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True, life=40) for seat in seats}
    state = GameState(
        game_id="test-block-burn-escalate",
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
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    type_line: str = SMALL_CREATURE_TYPE_LINE,
    tapped: bool = False,
    attacking: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    ann: dict = {"type_line": type_line, "tapped": tapped}
    if attacking:
        ann["attacking"] = True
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
    card.tapped = tapped
    if attacking:
        card.attacking = True
    state.cards[ref] = card
    if zone == "battlefield":
        bf = getattr(state.players[ctrl], "battlefield", None)
        if isinstance(bf, list) and ref not in bf:
            bf.append(ref)
    return card


def _cloned_registry_with_fragment() -> CapabilityRegistry:
    base = load_default_capability_registry()
    doc = base.to_dict() if hasattr(base, "to_dict") else json.loads(
        (Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json").read_text(encoding="utf-8")
    )
    for k in ("capability_count", "format", "shard_count", "shards"):
        doc.pop(k, None)
    if "capabilities" not in doc:
        doc["capabilities"] = base.capabilities()
    fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing = {row["id"] for row in doc["capabilities"]}
    for cap in fragment["capabilities"]:
        if cap["id"] not in existing:
            doc["capabilities"].append(cap)
            existing.add(cap["id"])
    reg = CapabilityRegistry(doc)
    ev_fp = base.evidence_fingerprint
    if ev_fp:
        reg.mark_evidence_verified(ev_fp)
    return reg


class BlockBurnAndEscalateModesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    # ------------------------------------------------------------------
    # Assembled Alphas
    # ------------------------------------------------------------------

    def test_assembled_alphas_blocks_and_becomes_blocked_damage_both(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="alphas",
            oracle_id=ASSEMBLED_ALPHAS_ORACLE_ID,
            printed_name="Assembled Alphas",
            zone="battlefield",
            owner="p1",
            type_line=CREATURE_TYPE_LINE,
        )
        blocker = _add_card(
            state,
            object_id="2",
            ref="blocker_1",
            oracle_id="fake-creature-1",
            printed_name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )
        intent = BlockBurnIntent(
            controller="p1",
            source_ref="alphas",
            counterpart_ref="blocker_1",
            counterpart_controller="p2",
            block_role="becomes_blocked",
        )
        actor, details = execute_block_burn_or_escalate_intent(sink, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(blocker.marked_damage, ASSEMBLED_ALPHAS_DAMAGE)
        self.assertEqual(state.players["p2"].life, 37)
        self.assertEqual(details["creature_damage_dealt"], 3)
        self.assertEqual(details["controller_damage_dealt"], 3)
        self.assertEqual(state.events[-1].code, ASSEMBLED_ALPHAS_EVENT)
        self.assertEqual(len(state.players["p1"].stats[ASSEMBLED_ALPHAS_STATS_KEY]), 1)

    def test_assembled_alphas_controller_damaged_even_if_creature_left_or_prevented(self) -> None:
        # Ruling 1: creature left battlefield
        state = _make_state()
        sink = _FakeSink(state, self.db)
        left_intent = BlockBurnIntent(
            controller="p1",
            source_ref="alphas",
            counterpart_ref="gone_creature",
            counterpart_controller="p2",
            block_role="blocks",
        )
        _, details_left = execute_block_burn_or_escalate_intent(sink, left_intent)
        self.assertEqual(details_left["creature_damage_dealt"], 0)
        self.assertEqual(details_left["creature_reason"], "creature_left_battlefield")
        self.assertEqual(details_left["controller_damage_dealt"], 3)
        self.assertEqual(state.players["p2"].life, 37)

        # Ruling 1: damage to creature prevented
        c2 = _add_card(
            state,
            object_id="3",
            ref="shielded",
            oracle_id="fake-creature-2",
            printed_name="Shielded Knight",
            zone="battlefield",
            owner="p3",
        )
        prev_intent = BlockBurnIntent(
            controller="p1",
            source_ref="alphas",
            counterpart_ref="shielded",
            counterpart_controller="p3",
            block_role="becomes_blocked",
            damage_prevented=True,
        )
        _, details_prev = execute_block_burn_or_escalate_intent(sink, prev_intent)
        self.assertEqual(c2.marked_damage, 0)
        self.assertEqual(details_prev["creature_reason"], "creature_damage_prevented")
        self.assertEqual(details_prev["controller_damage_dealt"], 3)
        self.assertEqual(state.players["p3"].life, 37)

    def test_assembled_alphas_multi_blocker_triggers_once_per_creature(self) -> None:
        # Ruling 2: triggers once per blocking creature; destroying all keeps attacker blocked
        intents = build_block_burn_intents(
            controller="p1",
            source_ref="alphas",
            block_pairs=[
                {"counterpart_ref": "b1", "counterpart_controller": "p2"},
                {"counterpart_ref": "b2", "counterpart_controller": "p3"},
                {"counterpart_ref": "b1", "counterpart_controller": "p2"},  # duplicate ignored
            ],
            block_role="becomes_blocked",
        )
        self.assertEqual(len(intents), 2)
        self.assertEqual([i.counterpart_ref for i in intents], ["b1", "b2"])
        self.assertTrue(remains_blocked_after_blocker_destruction(had_blockers=True, blockers_remaining=0))
        self.assertFalse(remains_blocked_after_blocker_destruction(had_blockers=False, blockers_remaining=0))

    def test_assembled_alphas_rejects_invalid_block_role(self) -> None:
        with self.assertRaises(SemanticNodeError):
            BlockBurnIntent(
                controller="p1",
                source_ref="alphas",
                counterpart_ref="b1",
                counterpart_controller="p2",
                block_role="attacks",
            )

    # ------------------------------------------------------------------
    # Blessed Alliance (CR 702.120 Escalate)
    # ------------------------------------------------------------------

    def test_blessed_alliance_costs_and_mana_value_rulings(self) -> None:
        # Base MV is always 2 regardless of Escalate additional cost
        self.assertEqual(blessed_alliance_mana_value(), 2)
        # 1 mode: {1}{W}
        self.assertEqual(
            blessed_alliance_total_cost([BLESSED_ALLIANCE_MODE_GAIN_LIFE]),
            {"GENERIC": 1, "W": 1},
        )
        # 2 modes: {3}{W}
        self.assertEqual(
            blessed_alliance_total_cost(
                [BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_UNTAP_CREATURES]
            ),
            {"GENERIC": 3, "W": 1},
        )
        # 3 modes: {5}{W}
        self.assertEqual(
            blessed_alliance_total_cost(
                [
                    BLESSED_ALLIANCE_MODE_GAIN_LIFE,
                    BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
                    BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,
                ]
            ),
            {"GENERIC": 5, "W": 1},
        )
        # Ruling: cost reduction reduces total cost including escalate
        self.assertEqual(
            blessed_alliance_total_cost(
                [BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_UNTAP_CREATURES],
                generic_reduction=2,
            ),
            {"GENERIC": 1, "W": 1},
        )
        # Ruling: free-cast (without paying mana cost) still pays escalate cost for extra modes
        self.assertEqual(
            blessed_alliance_total_cost(
                [BLESSED_ALLIANCE_MODE_GAIN_LIFE],
                without_paying_mana_cost=True,
            ),
            {},
        )
        self.assertEqual(
            blessed_alliance_total_cost(
                [BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER],
                without_paying_mana_cost=True,
            ),
            {"GENERIC": 2},
        )

    def test_blessed_alliance_all_three_modes_resolve(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        attacker_keep = _add_card(
            state,
            object_id="1",
            ref="att_keep",
            oracle_id="fake-att-1",
            printed_name="Soldier A",
            zone="battlefield",
            owner="p2",
            tapped=True,
            attacking=True,
        )
        _add_card(
            state,
            object_id="2",
            ref="att_sac",
            oracle_id="fake-att-2",
            printed_name="Soldier B",
            zone="battlefield",
            owner="p2",
            tapped=True,
            attacking=True,
        )
        intent = BlessedAllianceIntent(
            controller="p1",
            source_ref="ba_1",
            modes=(
                BLESSED_ALLIANCE_MODE_GAIN_LIFE,
                BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
                BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,
            ),
            target_player="p2",  # Ruling: same player may be targeted by mode 1 and mode 3
            untap_target_refs=("att_keep",),
            target_opponent="p2",
            sacrifice_ref="att_sac",
        )
        _, details = execute_block_burn_or_escalate_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(state.players["p2"].life, 40 + BLESSED_ALLIANCE_LIFE_GAIN)
        self.assertFalse(attacker_keep.tapped)
        # Ruling: untapping an attacking creature does NOT remove it from combat
        self.assertTrue(attacker_keep.attacking)
        self.assertEqual(state.cards["att_sac"].zone, "graveyard")
        self.assertEqual(details["sacrificed_ref"], "att_sac")
        self.assertEqual(state.events[-1].code, BLESSED_ALLIANCE_EVENT)
        self.assertEqual(len(state.players["p1"].stats[BLESSED_ALLIANCE_STATS_KEY]), 1)

    def test_blessed_alliance_rejects_duplicate_and_empty_modes(self) -> None:
        with self.assertRaises(SemanticNodeError):
            BlessedAllianceIntent(controller="p1", source_ref="ba", modes=())
        with self.assertRaises(SemanticNodeError):
            BlessedAllianceIntent(
                controller="p1",
                source_ref="ba",
                modes=(BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_GAIN_LIFE),
                target_player="p1",
            )
        with self.assertRaises(SemanticNodeError):
            BlessedAllianceIntent(
                controller="p1",
                source_ref="ba",
                modes=(BLESSED_ALLIANCE_MODE_SACRIFICE_ATTACKER,),
                target_opponent="p1",
            )

    def test_blessed_alliance_partial_illegal_targets_still_resolves_legal(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        intent = BlessedAllianceIntent(
            controller="p1",
            source_ref="ba",
            modes=(
                BLESSED_ALLIANCE_MODE_GAIN_LIFE,
                BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,
            ),
            target_player="p1",
            untap_target_refs=("missing_creature",),
        )
        _, details = execute_block_burn_or_escalate_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(state.players["p1"].life, 44)
        self.assertEqual(details["untapped_refs"], [])

    def test_blessed_alliance_fizzles_when_all_targets_illegal(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        state.players["p2"].in_game = False
        intent = BlessedAllianceIntent(
            controller="p1",
            source_ref="ba",
            modes=(BLESSED_ALLIANCE_MODE_GAIN_LIFE,),
            target_player="p2",
        )
        _, details = execute_block_burn_or_escalate_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["reason"], "all_targets_illegal")
        self.assertEqual(state.players["p2"].life, 40)

    def test_blessed_alliance_untapping_attacker_keeps_in_combat(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        atk = _add_card(
            state,
            object_id="1",
            ref="atk",
            oracle_id="fake-atk",
            printed_name="Knight",
            zone="battlefield",
            owner="p1",
            tapped=True,
            attacking=True,
        )
        intent = BlessedAllianceIntent(
            controller="p1",
            source_ref="ba",
            modes=(BLESSED_ALLIANCE_MODE_UNTAP_CREATURES,),
            untap_target_refs=("atk",),
        )
        _, details = execute_block_burn_or_escalate_intent(sink, intent)
        self.assertEqual(details["untapped_refs"], ["atk"])
        self.assertFalse(atk.tapped)
        self.assertTrue(atk.attacking)

    def test_blessed_alliance_opponent_chooses_attacker_to_sacrifice(self) -> None:
        state = _make_state()
        sink = _FakeSink(state, self.db)
        _add_card(
            state,
            object_id="1",
            ref="a1",
            oracle_id="fake-1",
            printed_name="Attacker 1",
            zone="battlefield",
            owner="p2",
            attacking=True,
        )
        _add_card(
            state,
            object_id="2",
            ref="a2",
            oracle_id="fake-2",
            printed_name="Attacker 2",
            zone="battlefield",
            owner="p2",
            attacking=True,
        )
        sac_handler = BlessedAllianceSacrificeChoiceHandler()
        prep = sac_handler.prepare(sink, {"target_opponent": "p2", "source_ref": "ba"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.public_context["actor"], "p2")
        self.assertEqual(set(prep.request.choice.legal_refs), {"a1", "a2"})
        comp = sac_handler.complete(prep.request, {"sacrifice_ref": "a2"}, sink)
        self.assertEqual(dict(comp.prepend_effects[0]), {"sacrifice_ref": "a2"})
        with self.assertRaises(SemanticChoiceError):
            sac_handler.complete(prep.request, {"sacrifice_ref": "not_attacking"}, sink)

        # No attacking creatures -> auto_continue with request=None
        prep_empty = sac_handler.prepare(sink, {"target_opponent": "p3", "source_ref": "ba"})
        self.assertIsNone(prep_empty.request)
        self.assertEqual(dict(prep_empty.auto_continue.prepend_effects[0]), {"sacrifice_ref": ""})

        # Mode handler validation
        modes_handler = BlessedAllianceModesChoiceHandler()
        mprep = modes_handler.prepare(sink, {"controller": "p1", "source_ref": "ba"})
        self.assertIsNotNone(mprep.request)
        mcomp = modes_handler.complete(
            mprep.request,
            {
                "modes": [BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_UNTAP_CREATURES],
                "target_player": "p1",
                "untap_target_refs": ["a1", "a2"],
            },
            sink,
        )
        self.assertEqual(mcomp.prepend_effects[0]["target_player"], "p1")
        self.assertEqual(list(mcomp.prepend_effects[0]["untap_target_refs"]), ["a1", "a2"])

    def test_bind_effect_passthrough(self) -> None:
        class _Item:
            controller = "p1"
            ref = "ba_1"
            context = {"target_player": "p2", "modes": [BLESSED_ALLIANCE_MODE_GAIN_LIFE]}

        bound = bind_block_burn_or_escalate_effect(
            None, _Item(), {"op": "escalate_blessed_alliance_resolve"}
        )
        self.assertEqual(bound["controller"], "p1")
        self.assertEqual(bound["target_player"], "p2")
        self.assertIsNone(bind_block_burn_or_escalate_effect(None, _Item(), {"op": "other_op"}))

    def test_replay_hash_is_deterministic(self) -> None:
        def _run() -> str:
            state = _make_state(seed=99)
            sink = _FakeSink(state, self.db)
            _add_card(
                state,
                object_id="1",
                ref="c1",
                oracle_id="fake-1",
                printed_name="Bear",
                zone="battlefield",
                owner="p2",
                tapped=True,
                attacking=True,
            )
            execute_block_burn_or_escalate_intent(
                sink,
                BlockBurnIntent(
                    controller="p1",
                    source_ref="alphas",
                    counterpart_ref="c1",
                    counterpart_controller="p2",
                    block_role="blocks",
                ),
            )
            execute_block_burn_or_escalate_intent(
                sink,
                BlessedAllianceIntent(
                    controller="p1",
                    source_ref="ba",
                    modes=(BLESSED_ALLIANCE_MODE_GAIN_LIFE, BLESSED_ALLIANCE_MODE_UNTAP_CREATURES),
                    target_player="p1",
                    untap_target_refs=("c1",),
                ),
            )
            return authoritative_state_hash(state)

        self.assertEqual(_run(), _run())

    def test_both_cards_compile_exact_with_fragment(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
        reg = _cloned_registry_with_fragment()
        self.assertIsNotNone(reg.capability(ASSEMBLED_ALPHAS_CAPABILITY))
        self.assertIsNotNone(reg.capability(BLESSED_ALLIANCE_CAPABILITY))
        for oid in (ASSEMBLED_ALPHAS_ORACLE_ID, BLESSED_ALLIANCE_ORACLE_ID):
            rec = self.db.by_oracle_id(oid)
            compiled = compile_oracle_card(rec, capability_registry=reg)
            for face in compiled.faces:
                self.assertTrue(face.exact, f"{face.face_name} not exact: {face.residuals!r}")


if __name__ == "__main__":
    unittest.main()
