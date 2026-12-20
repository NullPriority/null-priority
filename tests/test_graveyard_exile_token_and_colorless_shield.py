"""Unit tests for graveyard-exile-cost X/X tapped Zombie Horror token creation
(Corpseweft) and temporary +2/+2 pump with dynamic colorless damage prevention
shield (Lithomancer's Focus).
"""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import _CAPABILITY_FIELDS, load_default_capability_registry
from quorune.semantic_choices.graveyard_exile_token_and_colorless_shield import (
    CorpseweftChoiceHandler,
    LithomancersFocusChoiceHandler,
    register_graveyard_exile_token_and_colorless_shield_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.graveyard_exile_token_and_colorless_shield import (
    CORPSEWEFT_CAPABILITY,
    CORPSEWEFT_EVENT,
    CORPSEWEFT_OP,
    CORPSEWEFT_ORACLE_ID,
    CORPSEWEFT_STATS_KEY,
    CorpseweftExileTokenIntent,
    LITHOMANCERS_FOCUS_CAPABILITY,
    LITHOMANCERS_FOCUS_EVENT,
    LITHOMANCERS_FOCUS_OP,
    LITHOMANCERS_FOCUS_ORACLE_ID,
    LITHOMANCERS_FOCUS_SHIELD_KEY,
    LITHOMANCERS_FOCUS_STATS_KEY,
    LITHOMANCERS_FOCUS_STAT_MOD_KEY,
    LithomancersFocusIntent,
    apply_colorless_damage_prevention,
    bind_graveyard_exile_token_and_colorless_shield_effect,
    corpseweft_activation_mana_vector,
    execute_graveyard_exile_token_and_colorless_shield_intent,
    expire_lithomancers_focus_effects,
    is_source_currently_colorless,
    legal_battlefield_creature_refs,
    legal_graveyard_creature_refs,
)
from tests.common import resolve_pinned_card_db

FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "graveyard_exile_token_and_colorless_shield.json"
)
RULE_INDEX_PATH = Path(__file__).resolve().parents[1] / "rules" / "rule-index.json"


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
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


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 11,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-gy-token-colorless-shield",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    printed_name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "",
    colors: list[str] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    annotations: dict = {"type_line": type_line}
    if colors is not None:
        annotations["colors"] = list(colors)
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id or f"oid-{object_id}",
        printed_name=printed_name,
        marked_damage=0,
        annotations=annotations,
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    return card


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    controller: str,
    label: str,
    targets: tuple[str, ...] = (),
    context: dict | None = None,
    kind: str = "spell",
) -> StackItem:
    return StackItem(
        stack_id=stack_id,
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        targets=targets,
        context=context or {},
    )


def _synthetic_card_record(
    *,
    oracle_id: str,
    name: str,
    mana_cost: str,
    mana_value: float,
    type_line: str,
    oracle_text: str,
    colors: tuple[str, ...],
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=mana_value,
        type_line=type_line,
        oracle_text=oracle_text,
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        colors=colors,
        color_identity=colors,
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2015-03-27",
        legalities={},
        faces=(),
        raw={
            "oracle_id": oracle_id,
            "name": name,
            "mana_cost": mana_cost,
            "cmc": mana_value,
            "type_line": type_line,
            "oracle_text": oracle_text,
            "colors": list(colors),
            "color_identity": list(colors),
        },
    )


class GraveyardExileTokenAndColorlessShieldTests(unittest.TestCase):
    def test_wire_spec_and_capability_fragment_metadata(self) -> None:
        sources = {h.source for h in load_p2_wire_spec_handlers()}
        self.assertIn(
            "p2_wire_specs.graveyard_exile_token_and_colorless_shield:graveyard-exile-token-corpseweft",
            sources,
        )
        self.assertIn(
            "p2_wire_specs.graveyard_exile_token_and_colorless_shield:colorless-shield-lithomancers-focus",
            sources,
        )

        fragment = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        entries = fragment.get("capabilities", [])
        self.assertEqual(len(entries), 2)

        rule_index = json.loads(RULE_INDEX_PATH.read_text(encoding="utf-8"))
        known_rule_ids = {r["rule_id"] for r in rule_index["rules"]}
        default_reg = load_default_capability_registry()
        for entry in entries:
            self.assertEqual(set(entry.keys()), set(_CAPABILITY_FIELDS))
            for rule_id in entry["official_rules"]:
                self.assertIn(rule_id, known_rule_ids)
            # Skip already-present cap IDs in registry clones.
            if entry["id"] not in default_reg._capabilities:
                self.assertTrue(entry["implementation_components"])

        # Register both choice handlers in a fresh SemanticChoiceRegistry.
        choice_reg = SemanticChoiceRegistry(())
        register_graveyard_exile_token_and_colorless_shield_choices(choice_reg)
        self.assertIsNotNone(choice_reg.handler_for_operation(CORPSEWEFT_OP))
        self.assertIsNotNone(choice_reg.handler_for_operation(LITHOMANCERS_FOCUS_OP))

    def test_compile_oracle_card_matches_wire_specs(self) -> None:
        db_path = resolve_pinned_card_db()
        if db_path.exists():
            db = CardDatabase(db_path)
            corpseweft = db.by_name("Corpseweft")
            focus = db.by_name("Lithomancer's Focus")
        else:
            corpseweft = _synthetic_card_record(
                oracle_id=CORPSEWEFT_ORACLE_ID,
                name="Corpseweft",
                mana_cost="{2}{B}",
                mana_value=3.0,
                type_line="Enchantment",
                oracle_text=(
                    "{1}{B}, Exile one or more creature cards from your graveyard: "
                    "Create a tapped X/X black Zombie Horror creature token, where X "
                    "is twice the number of cards exiled this way."
                ),
                colors=("B",),
            )
            focus = _synthetic_card_record(
                oracle_id=LITHOMANCERS_FOCUS_ORACLE_ID,
                name="Lithomancer's Focus",
                mana_cost="{W}",
                mana_value=1.0,
                type_line="Instant",
                oracle_text=(
                    "Target creature gets +2/+2 until end of turn. Prevent all damage "
                    "that would be dealt to that creature this turn by colorless sources."
                ),
                colors=("W",),
            )

        load_p2_wire_spec_handlers()
        cw_ir = compile_oracle_card(corpseweft)
        lf_ir = compile_oracle_card(focus)
        self.assertEqual(len(cw_ir.faces[0].nodes), 1)
        self.assertEqual(cw_ir.faces[0].nodes[0].kind, "activated_ability")
        self.assertEqual(len(lf_ir.faces[0].nodes), 1)
        self.assertEqual(lf_ir.faces[0].nodes[0].kind, "spell_ability")

    def test_corpseweft_creates_single_tapped_double_x_black_zombie_horror(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="cw",
            ref="cw-ref",
            printed_name="Corpseweft",
            type_line="Enchantment",
            zone="battlefield",
            owner="p1",
            oracle_id=CORPSEWEFT_ORACLE_ID,
            colors=["B"],
        )
        for i in range(1, 4):
            _add_card(
                state,
                object_id=f"c{i}",
                ref=f"gy-c{i}",
                printed_name=f"Creature {i}",
                type_line="Creature — Zombie",
                zone="graveyard",
                owner="p1",
                colors=["B"],
            )
        _add_card(
            state,
            object_id="inst1",
            ref="gy-inst1",
            printed_name="Dark Ritual",
            type_line="Instant",
            zone="graveyard",
            owner="p1",
            colors=["B"],
        )
        _add_card(
            state,
            object_id="opp-c1",
            ref="opp-gy-c1",
            printed_name="Opp Bear",
            type_line="Creature — Bear",
            zone="graveyard",
            owner="p2",
            colors=["G"],
        )

        self.assertEqual(
            legal_graveyard_creature_refs(sink, "p1"),
            ("gy-c1", "gy-c2", "gy-c3"),
        )
        self.assertEqual(
            corpseweft_activation_mana_vector(),
            {"GENERIC": 1, "W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 0},
        )

        handler = CorpseweftChoiceHandler()
        item = _make_stack_item(
            stack_id="s1",
            ref="cw-ref",
            controller="p1",
            label="Corpseweft",
            kind="ability",
        )
        bound = bind_graveyard_exile_token_and_colorless_shield_effect(
            sink,
            item,
            {"op": CORPSEWEFT_OP, "version": 1},
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 3)

        completion = handler.complete(
            sink,
            prep.request,
            prep.continuation_effect,
            {"exiled_refs": ["gy-c1", "gy-c2", "gy-c3"]},
        )
        self.assertEqual(len(completion.intents), 1)
        intent = completion.intents[0]
        self.assertIsInstance(intent, CorpseweftExileTokenIntent)

        actor, details = execute_graveyard_exile_token_and_colorless_shield_intent(
            sink, intent
        )
        self.assertEqual(actor, "p1")
        self.assertEqual(details["exiled_count"], 3)
        self.assertEqual(details["tokens_created"], 1)
        self.assertEqual(details["token_power"], 6)
        self.assertEqual(details["token_toughness"], 6)
        self.assertTrue(details["token_tapped"])
        self.assertEqual(details["token_colors"], ("B",))
        self.assertEqual(details["token_subtypes"], ("Zombie", "Horror"))

        for i in range(1, 4):
            self.assertEqual(state.cards[f"c{i}"].zone, "exile")
        token = state.cards[details["token_object_id"]]
        self.assertEqual(token.zone, "battlefield")
        self.assertTrue(token.tapped)
        self.assertEqual(token.annotations["power"], 6)
        self.assertEqual(token.annotations["toughness"], 6)
        self.assertEqual(token.annotations["colors"], ["B"])
        self.assertEqual(state.events[-1].code, CORPSEWEFT_EVENT)
        self.assertEqual(len(state.players["p1"].stats[CORPSEWEFT_STATS_KEY]), 1)

    def test_corpseweft_counts_only_current_activation_exiles(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        for i in range(1, 4):
            _add_card(
                state,
                object_id=f"c{i}",
                ref=f"gy-c{i}",
                printed_name=f"Creature {i}",
                type_line="Creature — Skeleton",
                zone="graveyard",
                owner="p1",
                colors=["B"],
            )

        # First activation exiles 2 creatures -> 4/4 token
        _, d1 = execute_graveyard_exile_token_and_colorless_shield_intent(
            sink,
            CorpseweftExileTokenIntent(
                controller="p1",
                source_ref="cw-ref",
                exiled_refs=("gy-c1", "gy-c2"),
            ),
        )
        # Second activation exiles 1 creature -> 2/2 token (NOT 6/6)
        _, d2 = execute_graveyard_exile_token_and_colorless_shield_intent(
            sink,
            CorpseweftExileTokenIntent(
                controller="p1",
                source_ref="cw-ref",
                exiled_refs=("gy-c3",),
            ),
        )
        self.assertEqual(d1["token_power"], 4)
        self.assertEqual(d1["token_toughness"], 4)
        self.assertEqual(d2["token_power"], 2)
        self.assertEqual(d2["token_toughness"], 2)
        self.assertEqual(d2["tokens_created"], 1)

    def test_corpseweft_fails_closed_with_empty_graveyard_or_zero_selection(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        handler = CorpseweftChoiceHandler()
        item = _make_stack_item(
            stack_id="s1",
            ref="cw-ref",
            controller="p1",
            label="Corpseweft",
            kind="ability",
        )
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(sink, item, {"op": CORPSEWEFT_OP, "controller": "p1", "source_ref": "cw-ref"})

        with self.assertRaises(SemanticNodeError):
            execute_graveyard_exile_token_and_colorless_shield_intent(
                sink,
                CorpseweftExileTokenIntent(
                    controller="p1",
                    source_ref="cw-ref",
                    exiled_refs=(),
                ),
            )

    def test_corpseweft_rejects_opponent_graveyard_and_non_creature(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="p1-c1",
            ref="p1-c1",
            printed_name="Mine",
            type_line="Creature — Zombie",
            zone="graveyard",
            owner="p1",
        )
        _add_card(
            state,
            object_id="p1-s1",
            ref="p1-s1",
            printed_name="Sorcery",
            type_line="Sorcery",
            zone="graveyard",
            owner="p1",
        )
        _add_card(
            state,
            object_id="p2-c1",
            ref="p2-c1",
            printed_name="Theirs",
            type_line="Creature — Elf",
            zone="graveyard",
            owner="p2",
        )

        handler = CorpseweftChoiceHandler()
        item = _make_stack_item(
            stack_id="s1",
            ref="cw-ref",
            controller="p1",
            label="Corpseweft",
            kind="ability",
        )
        for bad_refs in (["p1-s1"], ["p2-c1"], ["p1-c1", "p1-c1"], []):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(
                    sink,
                    item,
                    {
                        "op": CORPSEWEFT_OP,
                        "controller": "p1",
                        "source_ref": "cw-ref",
                        "exiled_refs": bad_refs,
                    },
                )

    def test_lithomancers_focus_pumps_and_prevents_colorless_damage(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        target = _add_card(
            state,
            object_id="t1",
            ref="target-1",
            printed_name="Knight",
            type_line="Creature — Human Knight",
            zone="battlefield",
            owner="p1",
            colors=["W"],
        )
        colorless_src = _add_card(
            state,
            object_id="csrc",
            ref="colorless-src",
            printed_name="Eldrazi Drone",
            type_line="Creature — Eldrazi Drone",
            zone="battlefield",
            owner="p2",
            colors=[],
        )
        red_src = _add_card(
            state,
            object_id="rsrc",
            ref="red-src",
            printed_name="Shock",
            type_line="Instant",
            zone="stack",
            owner="p2",
            colors=["R"],
        )

        self.assertEqual(
            legal_battlefield_creature_refs(sink),
            ("colorless-src", "target-1"),
        )
        handler = LithomancersFocusChoiceHandler()
        item = _make_stack_item(
            stack_id="lf1",
            ref="lf-ref",
            controller="p1",
            label="Lithomancer's Focus",
            targets=("target-1",),
        )
        bound = bind_graveyard_exile_token_and_colorless_shield_effect(
            sink,
            item,
            {"op": LITHOMANCERS_FOCUS_OP, "version": 1},
        )
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)

        actor, details = execute_graveyard_exile_token_and_colorless_shield_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["power_delta"], 2)
        self.assertEqual(details["toughness_delta"], 2)
        self.assertTrue(details["shield_applied"])
        self.assertEqual(len(target.annotations[LITHOMANCERS_FOCUS_STAT_MOD_KEY]), 1)
        self.assertEqual(len(target.annotations[LITHOMANCERS_FOCUS_SHIELD_KEY]), 1)
        self.assertEqual(state.events[-1].code, LITHOMANCERS_FOCUS_EVENT)
        self.assertEqual(len(state.players["p1"].stats[LITHOMANCERS_FOCUS_STATS_KEY]), 1)

        # Colorless damage prevented; colored damage passes through.
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", colorless_src, 5),
            (0, 5),
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", red_src, 2),
            (2, 0),
        )

        # End-of-turn cleanup expires both +2/+2 and shield.
        removed = expire_lithomancers_focus_effects(sink, turn_sequence=1)
        self.assertEqual(removed, 2)
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", colorless_src, 5),
            (5, 0),
        )

    def test_lithomancers_focus_dynamic_colorless_check_after_resolution(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="t1",
            ref="target-1",
            printed_name="Ally",
            type_line="Creature — Kor Ally",
            zone="battlefield",
            owner="p1",
            colors=["W"],
        )
        shapeshifter = _add_card(
            state,
            object_id="s1",
            ref="shifting-src",
            printed_name="Shifting Source",
            type_line="Creature — Eldrazi",
            zone="battlefield",
            owner="p2",
            colors=["U"],
        )
        was_colorless = _add_card(
            state,
            object_id="s2",
            ref="becomes-colored-src",
            printed_name="Painted Construct",
            type_line="Artifact Creature — Construct",
            zone="battlefield",
            owner="p2",
            colors=[],
        )

        execute_graveyard_exile_token_and_colorless_shield_intent(
            sink,
            LithomancersFocusIntent(
                controller="p1",
                source_ref="lf-ref",
                target_ref="target-1",
            ),
        )

        # Initially colored -> not prevented; initially colorless -> prevented.
        self.assertFalse(is_source_currently_colorless(sink, shapeshifter))
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", shapeshifter, 4),
            (4, 0),
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", was_colorless, 4),
            (0, 4),
        )

        # Colors change AFTER resolution: Scryfall ruling requires dynamic check!
        shapeshifter.annotations["colors"] = []
        was_colorless.annotations["colors"] = ["G"]
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", shapeshifter, 4),
            (0, 4),
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", was_colorless, 4),
            (4, 0),
        )

        # Source that didn't exist when Lithomancer's Focus resolved.
        late_source = _add_card(
            state,
            object_id="late",
            ref="late-src",
            printed_name="Late Scion",
            type_line="Creature — Eldrazi Scion",
            zone="battlefield",
            owner="p2",
            colors=[],
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "target-1", late_source, 3),
            (0, 3),
        )

    def test_lithomancers_focus_prevents_only_targeted_creature(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="t1",
            ref="protected",
            printed_name="Protected",
            type_line="Creature — Soldier",
            zone="battlefield",
            owner="p1",
            colors=["W"],
        )
        _add_card(
            state,
            object_id="t2",
            ref="unprotected",
            printed_name="Unprotected",
            type_line="Creature — Soldier",
            zone="battlefield",
            owner="p2",
            colors=["W"],
        )
        colorless = _add_card(
            state,
            object_id="c1",
            ref="c1",
            printed_name="Matter Reshaper",
            type_line="Creature — Eldrazi",
            zone="battlefield",
            owner="p2",
            colors=[],
        )

        execute_graveyard_exile_token_and_colorless_shield_intent(
            sink,
            LithomancersFocusIntent(
                controller="p1",
                source_ref="lf-ref",
                target_ref="protected",
            ),
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "protected", colorless, 3),
            (0, 3),
        )
        self.assertEqual(
            apply_colorless_damage_prevention(sink, "unprotected", colorless, 3),
            (3, 0),
        )

    def test_lithomancers_focus_fizzles_when_target_leaves_or_no_creatures(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        handler = LithomancersFocusChoiceHandler()
        item = _make_stack_item(
            stack_id="lf1",
            ref="lf-ref",
            controller="p1",
            label="Lithomancer's Focus",
        )
        prep = handler.prepare(
            sink,
            item,
            {"op": LITHOMANCERS_FOCUS_OP, "controller": "p1", "source_ref": "lf-ref"},
        )
        self.assertIsNone(prep.request)
        _, details = execute_graveyard_exile_token_and_colorless_shield_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertTrue(details["fizzled"])
        self.assertFalse(details["shield_applied"])

    def test_determinism_state_hash_matches_on_replay(self) -> None:
        def _run_once() -> str:
            state = _make_state(seed=42)
            sink = _FakeSink(state)
            _add_card(
                state,
                object_id="c1",
                ref="gy-c1",
                printed_name="Zombie A",
                type_line="Creature — Zombie",
                zone="graveyard",
                owner="p1",
                colors=["B"],
            )
            _add_card(
                state,
                object_id="c2",
                ref="gy-c2",
                printed_name="Zombie B",
                type_line="Creature — Zombie",
                zone="graveyard",
                owner="p1",
                colors=["B"],
            )
            _add_card(
                state,
                object_id="t1",
                ref="target-1",
                printed_name="Guard",
                type_line="Creature — Kor",
                zone="battlefield",
                owner="p1",
                colors=["W"],
            )
            execute_graveyard_exile_token_and_colorless_shield_intent(
                sink,
                CorpseweftExileTokenIntent(
                    controller="p1",
                    source_ref="cw-ref",
                    exiled_refs=("gy-c1", "gy-c2"),
                ),
            )
            execute_graveyard_exile_token_and_colorless_shield_intent(
                sink,
                LithomancersFocusIntent(
                    controller="p1",
                    source_ref="lf-ref",
                    target_ref="target-1",
                ),
            )
            return authoritative_state_hash(state)

        self.assertEqual(_run_once(), _run_once())


if __name__ == "__main__":
    unittest.main()
