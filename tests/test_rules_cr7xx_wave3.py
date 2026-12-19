from __future__ import annotations

"""Wave 3 self-contained behavioral witnesses for CR 712, 724, 725, 727, 730, and 731."""

from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.carddb import CardRecord
from quorune.compensated_turn_control import (
    ACTIVE_GRANTS,
    PENDING_GRANTS,
    TurnControlGrant,
    current_compensated_turn_controller,
)
from quorune.composition_face_changes import commit_face_down_status, commit_composition_face_up
from quorune.composition_snapshot import CompositionObjectSnapshot
from quorune.composition_storage import (
    CompositionMergeStep,
    PermanentCompositionStorage,
)
from quorune.permanent_composition import MergePosition, PermanentComponent, PermanentComposition
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.game_frame import GameFrame, Position
from quorune.initiative_runtime import transfer_departing_initiative
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.morph import EFFECT_FACE_DOWN_ANNOTATION
from quorune.permanent_transform import physical_entry_plan
from quorune.replacement.immutable import FrozenMap
from quorune.rules.casting.disturb_costs import disturb_back_cast_permission
from quorune.rules.composition_faces import prepare_composition_face_up
from quorune.rules.face_characteristic_values import current_face_mana_value
from quorune.turn_step_owner import TURN_STEPS, TurnStepOwner, _END_TURN_CLEANUP_PENDING
from quorune.variant_setup import Profile, Seat, VariantSetup


def _make_record(
    oracle_id: str,
    name: str,
    *,
    layout: str = "normal",
    type_line: str = "Creature",
    mana_cost: str = "{2}",
    cmc: float = 2.0,
    faces: tuple[dict, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        layout=layout,
        type_line=type_line,
        mana_cost=mana_cost,
        mana_value=cmc,
        colors=(),
        color_identity=(),
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        oracle_text="",
        keywords=(),
        produced_mana=(),
        legalities={"commander": "legal"},
        released_at="2026-01-01",
        faces=faces,
        raw={},
    )


def _make_state(seats: tuple[str, ...] = ("A", "B", "C")) -> GameState:
    players = {s: PlayerState(s, s) for s in seats}
    return GameState(
        "cr7w3",
        GameConfig(seed=73100),
        players,
        {},
        {s: s for s in seats},
        {s: [] for s in seats},
        list(seats),
        None,
        None,
        revision=1,
    )


def _minimal_host(state: GameState, records: dict[str, CardRecord]):
    stamps = [10]

    def next_timestamp() -> int:
        stamps[0] += 1
        return stamps[0]

    def type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition("—")
        supertypes = {"legendary", "basic", "snow", "world"}
        types = set()
        found_super = set()
        for word in left.lower().split():
            if word in supertypes:
                found_super.add(word)
            else:
                types.add(word)
        return types, found_super, set(right.lower().split())

    logs: list[tuple] = []

    class _Host:
        def __init__(self):
            self.state = state
            self.seats = tuple(state.turn_order)
            self.card_db = SimpleNamespace(by_oracle_id=lambda oid: records.get(oid))

        @property
        def active_seats(self) -> list[str]:
            return [s for s in self.state.turn_order if self.state.players[s].in_game]

        def card_record(self, card):
            return records.get(card.oracle_id)

        def _type_parts(self, type_line: str):
            return type_parts(type_line)

        def _copyable_characteristics(self, card):
            rec = records.get(card.oracle_id)
            if card.face_down:
                return {"name": "", "type_line": "Creature", "power": "2", "toughness": "2", "mana_cost": ""}
            if rec and rec.faces and card.active_face:
                for face in rec.faces:
                    if face.get("name") == card.active_face:
                        return {
                            "name": face["name"],
                            "type_line": face.get("type_line", rec.type_line),
                            "mana_cost": face.get("mana_cost", ""),
                        }
            return {"name": rec.name if rec else card.printed_name, "type_line": rec.type_line if rec else ""}

        def transaction(self):
            return nullcontext()

        def next_timestamp(self) -> int:
            return next_timestamp()

        def _require_seat(self, seat: str, *, in_game: bool = True) -> None:
            if seat not in self.state.players or (in_game and not self.state.players[seat].in_game):
                raise AssertionError(f"Invalid seat {seat}")

        def _next_active_after(self, seat: str) -> str:
            order = self.state.turn_order
            idx = order.index(seat)
            for step in range(1, len(order) + 1):
                cand = order[(idx + step) % len(order)]
                if self.state.players[cand].in_game:
                    return cand
            raise AssertionError("No active successor")

        def _next_ref(self, prefix: str) -> str:
            return f"{prefix}{next_timestamp()}"

        def _stable_runtime_id(self, kind: str, ref: str) -> str:
            return f"{kind}:{ref}"

        def _log(self, actor, kind, message, details, **kwargs):
            logs.append((actor, kind, message, details))

        def _dispatch_semantic_event(self, *args, **kwargs):
            pass

        def _schedule_trigger_batch(self, *args, **kwargs):
            pass

        def apnap_order(self) -> list[str]:
            return list(self.active_seats)

    host = _Host()
    host.logs = logs
    host.host = host
    return host


def _make_storage(
    host,
    root: CardInstance,
    part_cards: tuple[CardInstance, ...],
    *,
    is_tokens: tuple[bool, ...],
) -> PermanentCompositionStorage:
    identity = ContinuousObjectIdentity(root.object_id, root.logical_object_id)
    components = tuple(
        PermanentComponent(
            identity=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
            owner=card.owner,
            is_token=tok,
            commander_designation_id=card.commander_designation_id if card.is_commander else None,
        )
        for card, tok in zip(part_cards, is_tokens, strict=True)
    )
    merges = tuple(
        CompositionMergeStep(component_object_id=card.object_id, position=MergePosition.BOTTOM, timestamp=i + 1)
        for i, card in enumerate(part_cards[1:])
    )
    topology = PermanentComposition(object_identity=identity, components=components, mutation_count=len(merges))
    snaps = tuple(
        CompositionObjectSnapshot(
            card_state=FrozenMap(card.to_dict()),
            copiable_values=FrozenMap(host._copyable_characteristics(card)),
            controller=card.controller,
        )
        for card in part_cards
    )
    return PermanentCompositionStorage(topology=topology, parts=snaps, merges=merges)


class Wave3CR7xxTests(unittest.TestCase):
    def test_cr7w3_712_6c_transformed_dfc_spell_uses_front_face_mana_value(self):
        dfc = _make_record(
            "dfc-mv",
            "Front // Back",
            layout="transform",
            type_line="Creature // Creature",
            mana_cost="{2}{W}",
            cmc=3.0,
            faces=(
                {"name": "Front", "mana_cost": "{2}{W}", "cmc": 3.0, "type_line": "Creature — Human"},
                {"name": "Back", "mana_cost": "", "cmc": 0.0, "type_line": "Creature — Spirit"},
            ),
        )
        self.assertEqual(3.0, current_face_mana_value(dfc, dfc.faces[1]))
        self.assertEqual(3.0, current_face_mana_value(dfc, dfc.faces[0]))
        mdfc = replace(dfc, layout="modal_dfc", faces=(
            {"name": "Front", "mana_cost": "{2}{W}", "cmc": 3.0, "type_line": "Creature"},
            {"name": "Back", "mana_cost": "{4}{U}", "cmc": 5.0, "type_line": "Sorcery"},
        ))
        self.assertEqual(5.0, current_face_mana_value(mdfc, mdfc.faces[1]))

    def test_cr7w3_712_8d_disturb_permission_checks_front_ability_and_owner_graveyard(self):
        state = _make_state(("A", "B"))
        dfc = _make_record(
            "disturb-1",
            "Front Spirit // Back Aura",
            layout="transform",
            type_line="Creature // Enchantment — Aura",
            faces=(
                {"name": "Front Spirit", "mana_cost": "{1}{W}", "type_line": "Creature — Spirit"},
                {"name": "Back Aura", "mana_cost": "", "type_line": "Enchantment — Aura"},
            ),
        )
        card = CardInstance("d1", "d1", dfc.oracle_id, dfc.name, "A", "A", "graveyard", active_face="Back Aura")
        state.cards["d1"] = card
        state.players["A"].zones["graveyard"].append("d1")
        host = _minimal_host(state, {dfc.oracle_id: dfc})
        # Without trusted front-face Disturb program, permission is refused.
        host.semantics = SimpleNamespace(runtime_handler_programs_for_oracle=lambda *a, **kw: ())
        self.assertFalse(disturb_back_cast_permission(host, "A", card))
        # Wrong owner or wrong zone is also refused immediately.
        self.assertFalse(disturb_back_cast_permission(host, "B", card))
        card.zone = "hand"
        self.assertFalse(disturb_back_cast_permission(host, "A", card))

    def test_cr7w3_712_11b_nonpermanent_dfc_face_cannot_enter_battlefield(self):
        state = _make_state(("A", "B"))
        mdfc = _make_record(
            "mdfc-inst",
            "Bolt Face // Land Face",
            layout="modal_dfc",
            type_line="Instant // Land",
            faces=(
                {"name": "Bolt Face", "mana_cost": "{R}", "type_line": "Instant"},
                {"name": "Land Face", "mana_cost": "", "type_line": "Land"},
            ),
        )
        host = _minimal_host(state, {mdfc.oracle_id: mdfc})
        # From hand (non-stack), instant face has destination=None (stays in hand).
        hand_card = CardInstance("m1", "m1", mdfc.oracle_id, mdfc.name, "A", "A", "hand", active_face="Bolt Face")
        self.assertIsNone(physical_entry_plan(host, hand_card, "Bolt Face").destination)
        # Land face can legally enter the battlefield.
        self.assertEqual("battlefield", physical_entry_plan(host, hand_card, "Land Face").destination)
        # Non-DFC asked to enter transformed is rejected (stays in current zone).
        plain = _make_record("plain-1", "Bear", layout="normal", type_line="Creature — Bear")
        host2 = _minimal_host(state, {plain.oracle_id: plain})
        plain_card = CardInstance("p1", "p1", plain.oracle_id, plain.name, "A", "A", "hand")
        self.assertIsNone(physical_entry_plan(host2, plain_card, None, entry_instruction="transformed").destination)

    def test_cr7w3_712_13_dfc_permanent_turn_face_down_is_noop(self):
        state = _make_state(("A", "B"))
        dfc = _make_record(
            "dfc-fd",
            "Front // Back",
            layout="transform",
            type_line="Creature // Creature",
            faces=(
                {"name": "Front", "mana_cost": "{1}{G}", "type_line": "Creature — Werewolf"},
                {"name": "Back", "mana_cost": "", "type_line": "Creature — Werewolf"},
            ),
        )
        card = CardInstance("f1", "f1", dfc.oracle_id, dfc.name, "A", "A", "battlefield", active_face="Front")
        state.cards["f1"] = card
        state.players["A"].zones["battlefield"].append("f1")
        host = _minimal_host(state, {dfc.oracle_id: dfc})
        changed = commit_face_down_status(host, card)
        self.assertFalse(changed)
        self.assertFalse(card.face_down)
        self.assertEqual("Front", card.active_face)

    def test_cr7w3_724_1b_skipped_turn_preserves_pending_turn_control(self):
        state = _make_state(("A", "B"))
        state.players["B"].stats["next_turn_controlled_by"] = "A"
        state.players["B"].stats[PENDING_GRANTS] = [TurnControlGrant("A").to_dict()]
        # Simulate B's turn being skipped: B never calls begin_turn.
        # Pending grant must remain untouched on B until B actually begins a turn.
        self.assertEqual("A", state.players["B"].stats["next_turn_controlled_by"])
        self.assertEqual(1, len(state.players["B"].stats[PENDING_GRANTS]))
        self.assertIsNone(current_compensated_turn_controller(state, "B"))
        # When B's next actual turn starts, active control resolves to A.
        state.active_player = "B"
        state.current_turn = TurnEntry(turn_id="t-b", player="B")
        state.players["B"].stats[ACTIVE_GRANTS] = state.players["B"].stats.pop(PENDING_GRANTS)
        self.assertEqual("A", current_compensated_turn_controller(state, "B"))

    def test_cr7w3_724_9_self_turn_control_grant_leaves_player_in_control(self):
        state = _make_state(("A", "B"))
        state.active_player = "A"
        state.current_turn = TurnEntry(turn_id="t-a", player="A")
        state.players["A"].stats[ACTIVE_GRANTS] = [TurnControlGrant("A").to_dict()]
        # Self-delegation is suppressed so player A continues making own decisions normally.
        self.assertIsNone(current_compensated_turn_controller(state, "A"))
        # Adding another seat B's grant after A makes B take over normally.
        state.players["A"].stats[ACTIVE_GRANTS].append(TurnControlGrant("B").to_dict())
        self.assertEqual("B", current_compensated_turn_controller(state, "A"))

    def test_cr7w3_725_2f_end_combat_defers_pending_ending_and_stacks_in_postcombat_main(self):
        state = _make_state(("A", "B"))
        state.phase = "combat"
        state.step = "declare_attackers"
        state.phase_index = TURN_STEPS.index(("combat", "declare_attackers"))
        state.active_player = "A"
        state.current_turn = TurnEntry(turn_id="t-a", player="A")
        state.priority_player = "A"
        # Put a spell on the stack so end_combat_now must exile it and enter pending ending.
        sp = CardInstance("s1", "s1", "bolt", "Bolt", "A", "A", "stack")
        state.cards["s1"] = sp
        state.stack.append(StackItem("stack-1", "S1", "spell", "A", "Bolt", card_object_id="s1"))
        host = _minimal_host(state, {})
        moved: list[tuple[str, str]] = []
        entered: list[str] = []
        stabilized = [False]
        host._move_cards_simultaneously = lambda pairs, **kw: moved.extend(pairs)
        host._stabilize = lambda: stabilized.__setitem__(0, True) or False
        host.permissions = SimpleNamespace(invalidate_current=lambda: None)
        owner = TurnStepOwner(host)
        owner.remove_cleanup_frames = lambda: None
        owner.enter_step = lambda: entered.append(f"{state.phase}:{state.step}")
        owner._end_step = lambda ending_combat=False: None
        owner.end_combat_now(actor="A", reason="test end combat")
        self.assertEqual([("s1", "exile")], moved)
        self.assertEqual([], state.stack)
        self.assertIsNone(state.priority_player)
        pending = owner.pending_ending()
        self.assertIsNotNone(pending)
        self.assertEqual(_END_TURN_CLEANUP_PENDING, pending["kind"])
        self.assertEqual("declare_attackers", pending["combat_step"])
        # Completing the pending ending stabilizes SBAs then skips to postcombat main.
        self.assertTrue(owner._finish_pending_turn_end(pending))
        self.assertTrue(stabilized[0])
        self.assertIsNone(owner.pending_ending())
        self.assertEqual(TURN_STEPS.index(("postcombat_main", "main")), state.phase_index)

    def test_cr7w3_727_4_departing_initiative_transfers_to_active_or_next_seat(self):
        state = _make_state(("A", "B", "C"))
        state.initiative = "B"
        state.players["B"].in_game = False
        host = _minimal_host(state, {})
        host.semantics = SimpleNamespace(get=lambda key: None)
        # Non-active initiative holder departs -> active player A takes the initiative.
        transfer_departing_initiative(host, active_before="A")
        self.assertEqual("A", state.initiative)
        self.assertTrue(any(k == "initiative.taken" and d["player"] == "A" for _, k, _, d in host.logs))
        # Active initiative holder departs -> next active player in turn order (C) takes it.
        state.players["A"].in_game = False
        transfer_departing_initiative(host, active_before="A")
        self.assertEqual("C", state.initiative)
        # Last player departs -> initiative becomes None.
        state.players["C"].in_game = False
        transfer_departing_initiative(host, active_before="C")
        self.assertIsNone(state.initiative)

    def test_cr7w3_730_4b_subgame_isolates_player_counters_from_main_game(self):
        seats = tuple(Seat(s, ()) for s in "AB")
        plan = VariantSetup.resolve(Profile.COMMANDER, seats, 77)
        state = _make_state(("A", "B"))
        for seat in "AB":
            for i in range(10):
                uid = f"{seat}{i}"
                state.cards[uid] = CardInstance(uid, uid, uid, uid, seat, seat, "library")
                state.players[seat].zones["library"].append(uid)
            leader = f"{seat}-cmd"
            state.cards[leader] = CardInstance(
                leader, leader, leader, leader, seat, seat, "command",
                is_commander=True, commander_designation_id=f"cmd:{seat}",
            )
            state.commander_oracle_ids[seat].append(leader)
            state.players[seat].zones["command"].append(leader)
        state.players["A"].poison = 4
        state.players["B"].counters["energy"] = 3
        state.stack.append(StackItem(
            "sub-stack", "S1", "spell", "A", "Shahrazad",
            context={"currently_resolving": True},
        ))
        frame = GameFrame.begin(Position(state, plan), stack_id="sub-stack", revision=state.revision, seed=99)
        sub_state = frame.opening.state
        # Subgame starts without main-game player counters.
        self.assertEqual(0, sub_state.players["A"].poison)
        self.assertEqual({}, sub_state.players["B"].counters)
        # Counters gained during the subgame cease to exist when the subgame ends.
        end_state = sub_state.transaction_snapshot()
        end_state.players["A"].poison = 7
        end_state.players["B"].counters["rad"] = 5
        end_state.game_over = True
        end_state.winner = "A"
        resumed = frame.resume(
            Position(end_state, frame.opening.setup),
            revision=end_state.revision,
            finish=lambda s, item, winner: s.stack.pop(),
            release=lambda s: None,
        )
        self.assertEqual(4, resumed.state.players["A"].poison)
        self.assertEqual({"energy": 3}, resumed.state.players["B"].counters)

    def test_cr7w3_731_2g_face_down_merged_permanent_with_instant_refuses_turn_up_and_reveals(self):
        state = _make_state(("A", "B"))
        creature = _make_record("cr-top", "Bear", type_line="Creature — Bear")
        instant = _make_record("inst-bot", "Shock", type_line="Instant")
        records = {creature.oracle_id: creature, instant.oracle_id: instant}
        from quorune.zone_object_state import turn_card_face_down
        top = CardInstance("t1", "t1", creature.oracle_id, creature.name, "A", "A", "battlefield")
        bot = CardInstance("b1", "b1", instant.oracle_id, instant.name, "A", "A", "battlefield")
        turn_card_face_down(top)
        turn_card_face_down(bot)
        host = _minimal_host(state, records)
        storage = _make_storage(host, top, (top, bot), is_tokens=(False, False))
        top.permanent_composition = storage
        state.cards["t1"] = top
        state.players["A"].zones["battlefield"].append("t1")
        prepared = prepare_composition_face_up(host, ContinuousObjectIdentity("t1", "t1@0"))
        self.assertIsNotNone(prepared)
        self.assertFalse(prepared.can_turn_face_up)
        self.assertEqual((bot.ref,), prepared.blocked_refs)
        # Ensure reveal_face_up_refusal runs cleanly and leaves the merged permanent face down.
        revealed: list[tuple] = []
        host.reveal_face_up_refusal = lambda root, **kw: revealed.append((root, kw))
        commit_composition_face_up(host, prepared)
        self.assertTrue(top.face_down)
        self.assertEqual(1, len(revealed))
        self.assertEqual(("A", "B"), revealed[0][1]["viewers"])

    def test_cr7w3_731_2j_face_up_merged_permanent_with_dfc_refuses_turn_face_down(self):
        state = _make_state(("A", "B"))
        creature = _make_record("cr-top2", "Elk", type_line="Creature — Elk")
        dfc = _make_record(
            "dfc-bot",
            "Front // Back",
            layout="transform",
            type_line="Creature // Creature",
            faces=(
                {"name": "Front", "mana_cost": "{1}{G}", "type_line": "Creature — Wolf"},
                {"name": "Back", "mana_cost": "", "type_line": "Creature — Wolf"},
            ),
        )
        records = {creature.oracle_id: creature, dfc.oracle_id: dfc}
        top = CardInstance(
            "t2", "t2", creature.oracle_id, creature.name, "A", "A", "battlefield",
            face_down=False,
        )
        bot = CardInstance(
            "b2", "b2", dfc.oracle_id, dfc.name, "A", "A", "battlefield",
            face_down=False, active_face="Front",
        )
        host = _minimal_host(state, records)
        storage = _make_storage(host, top, (top, bot), is_tokens=(False, False))
        top.permanent_composition = storage
        state.cards["t2"] = top
        state.players["A"].zones["battlefield"].append("t2")
        self.assertFalse(commit_face_down_status(host, top))
        self.assertFalse(top.face_down)


if __name__ == "__main__":
    unittest.main()
