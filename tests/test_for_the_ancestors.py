"""Compiler wiring, fail-closed gating, and ruling tests for For the Ancestors (CMM)."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Any
import unittest

from quorune.carddb import CardRecord
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.for_the_ancestors import (
    FOR_THE_ANCESTORS_CHOICE_HANDLERS,
    ForTheAncestorsChoiceHandler,
)
from quorune.semantic_choices.model import (
    AutoContinue,
    ReferenceSetChoice,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.for_the_ancestors import (
    FOR_THE_ANCESTORS_CAPABILITY,
    FOR_THE_ANCESTORS_NAME,
    FOR_THE_ANCESTORS_OP,
    FOR_THE_ANCESTORS_STATS_KEY,
    ForTheAncestorsIntent,
    bind_for_the_ancestors_effect,
    card_matches_chosen_creature_type,
    deterministic_bottom_order,
    execute_for_the_ancestors_intent,
    execute_for_the_ancestors_intent_dispatch,
    look_at_top_cards,
)

FOR_THE_ANCESTORS_ORACLE_ID = "4caa3c55-41b3-48a3-b6a8-4d23aff7d00d"

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "for_the_ancestors.json"
PROFILE = "commander_review"

FOR_THE_ANCESTORS_ORACLE_TEXT = (
    "Choose a creature type. Look at the top six cards of your library. "
    "You may reveal any number of cards of the chosen type from among them "
    "and put the revealed cards into your hand. Put the rest on the bottom "
    "of your library in a random order.\n"
    "Flashback {3}{G} (You may cast this card from your graveyard for its "
    "flashback cost. Then exile it.)"
)


def _for_the_ancestors_record() -> CardRecord:
    return CardRecord(
        name=FOR_THE_ANCESTORS_NAME,
        oracle_id=FOR_THE_ANCESTORS_ORACLE_ID,
        mana_cost="{2}{G}",
        mana_value=3.0,
        type_line="Instant",
        oracle_text=FOR_THE_ANCESTORS_ORACLE_TEXT,
        colors=("G",),
        color_identity=("G",),
        keywords=("Flashback",),
        layout="normal",
        power=None,
        toughness=None,
        loyalty=None,
        defense=None,
        produced_mana=(),
        released_at="2023-08-04",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune" / "rules" / "capability-registry.json")
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field_name in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field_name] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


@dataclass
class _StubPlayer:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(default_factory=lambda: {"library": [], "hand": []})
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubCard:
    ref: str
    name: str
    type_line: str
    owner: str = "p1"
    zone: str = "library"
    keywords: tuple[str, ...] = ()
    oracle_text: str = ""
    annotations: dict[str, Any] = field(default_factory=dict)
    known_to: list[str] = field(default_factory=list)
    revealed_to: list[str] = field(default_factory=list)

    @property
    def object_id(self) -> str:
        return self.ref


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    seed: int = 42


class _StubHost:
    def __init__(self, state: _StubState, seats: tuple[str, ...] = ("p1", "p2", "p3", "p4")) -> None:
        self.state = state
        self.seats = seats
        self.logs: list[dict[str, Any]] = []

    @property
    def active_seats(self) -> list[str]:
        return [s for s in self.seats if self.state.players[s].in_game]

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "type_line": card.type_line,
            "keywords": card.keywords,
            "oracle_text": card.oracle_text,
        }

    def _log(self, seat: str, event_kind: str, message: str, payload: dict[str, Any], importance: int = 1) -> None:
        del importance
        self.logs.append(
            {"seat": seat, "event": event_kind, "message": message, "payload": dict(payload)}
        )


@dataclass
class _StubQuery:
    host: _StubHost

    def library_refs(self, seat: str, *, top_first: bool = True) -> tuple[str, ...]:
        lib = list(self.host.state.players[seat].zones["library"])
        return tuple(reversed(lib)) if top_first else tuple(lib)

    def object(self, ref: str, *, zones: tuple[str, ...] = ()) -> _StubCard | None:
        card = self.host.state.cards.get(ref)
        if card is None:
            return None
        if zones and card.zone not in zones:
            return None
        return card


@dataclass
class _StubChoiceContext:
    actor: str
    query: _StubQuery


def _make_state(*, seed: int = 42, seats: tuple[str, ...] = ("p1", "p2", "p3", "p4")) -> tuple[_StubState, _StubHost]:
    players = {s: _StubPlayer(seat=s) for s in seats}
    cards = {
        "deep_1": _StubCard("deep_1", "Deep Forest", "Basic Land — Forest"),
        "deep_2": _StubCard("deep_2", "Deep Island", "Basic Land — Island"),
        "deep_3": _StubCard("deep_3", "Deep Plains", "Basic Land — Plains"),
        "noncreature_1": _StubCard("noncreature_1", "Growth Spell", "Instant"),
        "elf_1": _StubCard("elf_1", "Llanowar Elves", "Creature — Elf Druid"),
        "changeling_1": _StubCard(
            "changeling_1",
            "Amoeboid Changeling",
            "Creature — Shapeshifter",
            keywords=("Changeling",),
        ),
        "tribal_sliver": _StubCard(
            "tribal_sliver",
            "Sliver Legacy",
            "Tribal Enchantment — Sliver",
        ),
        "kindred_sliver": _StubCard(
            "kindred_sliver",
            "Crib Swap Sliver",
            "Kindred Instant — Sliver",
        ),
        "sliver_1": _StubCard("sliver_1", "Sinew Sliver", "Creature — Sliver"),
    }
    # Index 0 is bottom; index -1 is top.
    players["p1"].zones["library"] = [
        "deep_1",
        "deep_2",
        "deep_3",
        "noncreature_1",
        "elf_1",
        "changeling_1",
        "tribal_sliver",
        "kindred_sliver",
        "sliver_1",
    ]
    state = _StubState(players=players, cards=cards, seed=seed)
    return state, _StubHost(state, seats=seats)


def _state_digest(state: _StubState) -> str:
    payload = {
        "players": {
            seat: {
                "in_game": p.in_game,
                "library": list(p.zones["library"]),
                "hand": list(p.zones["hand"]),
                "stats": p.stats,
            }
            for seat, p in sorted(state.players.items())
        },
        "cards": {
            cid: {
                "zone": c.zone,
                "known_to": list(c.known_to),
                "revealed_to": list(c.revealed_to),
            }
            for cid, c in sorted(state.cards.items())
        },
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


class ForTheAncestorsTests(unittest.TestCase):
    def test_compile_exact_under_fragment_and_fail_closed_without(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability(FOR_THE_ANCESTORS_CAPABILITY)
        rec = _for_the_ancestors_record()

        base_reg = load_default_capability_registry()
        base_ir = compile_oracle_card(rec, capability_registry=withdrawn, capability_profile=PROFILE)
        self.assertEqual(len(base_ir.faces), 1)
        base_face = base_ir.faces[0]
        self.assertEqual(len(base_face.nodes), 2)
        self.assertFalse(base_face.nodes[0].exact)
        self.assertTrue(base_face.nodes[1].exact)
        self.assertEqual(base_face.nodes[1].template_id, "ordinary-fixed-mana-flashback-v1")
        self.assertEqual(base_face.nodes[1].capability_dependencies, ("casting.flashback.fixed_mana",))

        frag_reg = _registry_with_fragment_caps(base_reg)
        frag_ir = compile_oracle_card(rec, capability_registry=frag_reg, capability_profile=PROFILE)
        self.assertEqual(len(frag_ir.faces), 1)
        frag_face = frag_ir.faces[0]
        self.assertEqual(len(frag_face.nodes), 2)
        self.assertEqual(frag_face.residuals, ())
        spell_node, flashback_node = frag_face.nodes
        self.assertTrue(spell_node.lowerable)
        self.assertTrue(spell_node.exact)
        self.assertEqual(spell_node.template_id, "for-the-ancestors-choose-type-look-six-v1")
        self.assertEqual(spell_node.capability_dependencies, (FOR_THE_ANCESTORS_CAPABILITY,))
        self.assertEqual(spell_node.effects[0]["op"], FOR_THE_ANCESTORS_OP)
        # Flashback sibling remains exact and untouched.
        self.assertTrue(flashback_node.lowerable)
        self.assertTrue(flashback_node.exact)
        self.assertEqual(flashback_node.template_id, "ordinary-fixed-mana-flashback-v1")
        self.assertEqual(flashback_node.capability_dependencies, ("casting.flashback.fixed_mana",))

    def test_private_look_top_six_does_not_leak_to_opponents(self) -> None:
        state, host = _make_state(seed=7)
        looked = look_at_top_cards(state, host, "p1", count=6)
        self.assertEqual(
            [c.ref for c in looked],
            ["sliver_1", "kindred_sliver", "tribal_sliver", "changeling_1", "elf_1", "noncreature_1"],
        )
        for card in looked:
            self.assertEqual(card.known_to, ["p1"])
            self.assertEqual(card.revealed_to, [])
        for deep_id in ("deep_1", "deep_2", "deep_3"):
            self.assertEqual(state.cards[deep_id].known_to, [])

        # Reveal none -> public log and stats must not leak unrevealed card identities.
        intent = ForTheAncestorsIntent(
            controller="p1",
            source_ref="fta_1",
            chosen_type="Sliver",
            reveal_refs=(),
        )
        receipt = execute_for_the_ancestors_intent(host, intent)
        self.assertEqual(receipt["revealed_refs"], [])
        self.assertEqual(receipt["bottom_count"], 6)
        self.assertEqual(state.players["p1"].zones["hand"], [])
        self.assertEqual(len(state.players["p1"].zones["library"]), 9)
        self.assertEqual(len(host.logs), 1)
        public_msg = host.logs[0]["message"]
        public_payload = host.logs[0]["payload"]
        self.assertNotIn("bottom_refs", public_payload)
        for secret in ("sliver_1", "kindred_sliver", "tribal_sliver", "changeling_1", "elf_1", "noncreature_1"):
            self.assertNotIn(secret, public_msg)
            self.assertEqual(state.cards[secret].known_to, [])
            self.assertEqual(state.cards[secret].revealed_to, [])

    def test_reveal_subset_includes_kindred_tribal_and_changeling(self) -> None:
        state, host = _make_state(seed=11)
        self.assertTrue(card_matches_chosen_creature_type(host, state.cards["sliver_1"], "Sliver"))
        self.assertTrue(card_matches_chosen_creature_type(host, state.cards["kindred_sliver"], "Sliver"))
        self.assertTrue(card_matches_chosen_creature_type(host, state.cards["tribal_sliver"], "Sliver"))
        self.assertTrue(card_matches_chosen_creature_type(host, state.cards["changeling_1"], "Sliver"))
        # Display-only text must not grant a keyword to a card.
        state.cards["elf_1"].oracle_text = "Changeling"
        self.assertFalse(card_matches_chosen_creature_type(host, state.cards["elf_1"], "Sliver"))
        self.assertFalse(card_matches_chosen_creature_type(host, state.cards["noncreature_1"], "Sliver"))

        # Reveal a partial subset containing creature, kindred, tribal, and changeling.
        chosen = ("sliver_1", "kindred_sliver", "tribal_sliver", "changeling_1")
        intent = ForTheAncestorsIntent(
            controller="p1",
            source_ref="fta_1",
            chosen_type="sliver",
            reveal_refs=chosen,
        )
        receipt = execute_for_the_ancestors_intent(host, intent)
        self.assertEqual(receipt["revealed_refs"], list(chosen))
        self.assertEqual(state.players["p1"].zones["hand"], list(chosen))
        self.assertEqual(sorted(receipt["bottom_refs"]), ["elf_1", "noncreature_1"])
        # Untouched deeper cards remain on top in original order.
        self.assertEqual(state.players["p1"].zones["library"][-3:], ["deep_1", "deep_2", "deep_3"])
        for ref in chosen:
            self.assertEqual(state.cards[ref].zone, "hand")
            self.assertEqual(state.cards[ref].revealed_to, ["p1", "p2", "p3", "p4"])
            self.assertEqual(state.cards[ref].known_to, ["p1", "p2", "p3", "p4"])

        # Reject non-matching card, duplicate ref, and card outside top 6.
        for bad_refs in (("elf_1",), ("noncreature_1",), ("sliver_1", "sliver_1"), ("deep_1",)):
            s2, h2 = _make_state(seed=11)
            with self.assertRaises(SemanticNodeError):
                execute_for_the_ancestors_intent(
                    h2,
                    ForTheAncestorsIntent(
                        controller="p1",
                        source_ref="fta_1",
                        chosen_type="sliver",
                        reveal_refs=bad_refs,
                    ),
                )

    def test_short_library_zero_one_three_five_cards(self) -> None:
        for size in (0, 1, 3, 5):
            state, host = _make_state(seed=19)
            state.players["p1"].zones["library"] = state.players["p1"].zones["library"][-size:] if size else []
            receipt = execute_for_the_ancestors_intent(
                host,
                ForTheAncestorsIntent(
                    controller="p1",
                    source_ref="fta_short",
                    chosen_type="sliver",
                    reveal_refs=("sliver_1",) if size >= 1 else (),
                ),
            )
            self.assertEqual(receipt["looked_count"], size)
            expected_revealed = 1 if size >= 1 else 0
            self.assertEqual(len(receipt["revealed_refs"]), expected_revealed)
            self.assertEqual(len(receipt["bottom_refs"]), size - expected_revealed)
            self.assertEqual(len(state.players["p1"].zones["library"]), size - expected_revealed)

    def test_deterministic_seeded_random_bottom_order(self) -> None:
        refs = ["a", "b", "c", "d", "e", "f"]
        s1, _ = _make_state(seed=101)
        s2, _ = _make_state(seed=101)
        o1 = deterministic_bottom_order(
            s1, source_ref="fta_1", controller="p1", instruction_pointer=0, refs=refs
        )
        o2 = deterministic_bottom_order(
            s2, source_ref="fta_1", controller="p1", instruction_pointer=0, refs=list(reversed(refs))
        )
        self.assertEqual(o1, o2)
        self.assertEqual(sorted(o1), refs)

        distinct_orders = set()
        for seed in range(20):
            s_var, _ = _make_state(seed=seed)
            distinct_orders.add(
                tuple(
                    deterministic_bottom_order(
                        s_var,
                        source_ref="fta_1",
                        controller="p1",
                        instruction_pointer=0,
                        refs=refs,
                    )
                )
            )
        self.assertGreater(len(distinct_orders), 1)

    def test_multiplayer_visibility_and_eliminated_seat(self) -> None:
        state, host = _make_state(seed=23, seats=("p1", "p2", "p3", "p4"))
        receipt = execute_for_the_ancestors_intent(
            host,
            ForTheAncestorsIntent(
                controller="p1",
                source_ref="fta_mp",
                chosen_type="sliver",
                reveal_refs=("sliver_1",),
            ),
        )
        self.assertEqual(state.cards["sliver_1"].revealed_to, ["p1", "p2", "p3", "p4"])
        self.assertEqual(state.cards["sliver_1"].known_to, ["p1", "p2", "p3", "p4"])
        for bottom_ref in receipt["bottom_refs"]:
            self.assertEqual(state.cards[bottom_ref].revealed_to, [])
            self.assertEqual(state.cards[bottom_ref].known_to, [])

        # Eliminated controller does not mutate library or hand.
        state2, host2 = _make_state(seed=23, seats=("p1", "p2", "p3", "p4"))
        state2.players["p1"].in_game = False
        before = list(state2.players["p1"].zones["library"])
        empty = execute_for_the_ancestors_intent(
            host2,
            ForTheAncestorsIntent(
                controller="p1",
                source_ref="fta_mp",
                chosen_type="sliver",
                reveal_refs=(),
            ),
        )
        self.assertEqual(empty["looked_count"], 0)
        self.assertEqual(state2.players["p1"].zones["library"], before)

    def test_replay_state_hash_determinism(self) -> None:
        def _run() -> str:
            state, host = _make_state(seed=999)
            item = StackItem(
                stack_id=1,
                ref="fta_1",
                kind="spell",
                controller="p1",
                label=FOR_THE_ANCESTORS_NAME,
                card_object_id="fta_1",
                source_object_id="fta_1",
                semantic_key=FOR_THE_ANCESTORS_OP,
                targets=(),
                modes=(),
                x_value=None,
            )
            intents = bind_for_the_ancestors_effect(
                host,
                item,
                {
                    "op": FOR_THE_ANCESTORS_OP,
                    "player": "p1",
                    "chosen_type": "sliver",
                    "reveal_refs": ("sliver_1", "kindred_sliver"),
                    "look_count": 6,
                },
            )
            self.assertIsNotNone(intents)
            self.assertEqual(len(intents), 1)
            execute_for_the_ancestors_intent_dispatch(host, intents[0])
            self.assertEqual(len(state.players["p1"].stats[FOR_THE_ANCESTORS_STATS_KEY]), 1)
            return _state_digest(state)

        self.assertEqual(_run(), _run())

    def test_choice_handler_two_stage_and_validation(self) -> None:
        state, host = _make_state(seed=55)
        handler = ForTheAncestorsChoiceHandler()
        registry = SemanticChoiceRegistry(FOR_THE_ANCESTORS_CHOICE_HANDLERS)
        self.assertIn(FOR_THE_ANCESTORS_OP, registry.operations)

        ctx = _StubChoiceContext(actor="p1", query=_StubQuery(host))

        # Stage 1: choose creature type
        prep1 = handler.prepare({"op": FOR_THE_ANCESTORS_OP, "player": "p1", "look_count": 6}, ctx)
        self.assertIsNotNone(prep1.request)
        self.assertIsInstance(prep1.request.choice, ScalarChoice)
        self.assertIn("sliver", prep1.request.choice.legal_values)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep1, {"creature_type": "not_a_real_creature_type"})

        comp1 = handler.complete(prep1, {"creature_type": "Sliver"})
        next_eff = dict(comp1.prepend_effects[0])
        self.assertEqual(next_eff["stage"], "reveal_subset")
        self.assertEqual(next_eff["chosen_type"], "sliver")

        # Stage 2: reveal subset (private look; public_context leaks zero refs)
        prep2 = handler.prepare(next_eff, ctx)
        self.assertIsNotNone(prep2.request)
        self.assertIsInstance(prep2.request.choice, ReferenceSetChoice)
        self.assertEqual(prep2.request.choice.minimum, 0)
        self.assertTrue(prep2.request.choice.distinct)
        self.assertEqual(
            set(prep2.request.choice.legal_refs),
            {"sliver_1", "kindred_sliver", "tribal_sliver", "changeling_1"},
        )
        self.assertEqual(set(prep2.request.public_context.keys()), {"chosen_type", "looked_count"})

        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep2, {"reveal_refs": ["elf_1"]})
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep2, {"reveal_refs": ["sliver_1", "sliver_1"]})

        comp2 = handler.complete(prep2, {"reveal_refs": ["sliver_1", "changeling_1"]})
        final_eff = dict(comp2.prepend_effects[0])
        self.assertEqual(final_eff["reveal_refs"], ("sliver_1", "changeling_1"))

        # Stage 2 with Changeling still on top matches goblin (CR 702.73a).
        prep_changeling = handler.prepare(
            {
                "op": FOR_THE_ANCESTORS_OP,
                "player": "p1",
                "stage": "reveal_subset",
                "chosen_type": "goblin",
                "look_count": 6,
            },
            ctx,
        )
        self.assertIsNotNone(prep_changeling.request)
        self.assertEqual(prep_changeling.request.choice.legal_refs, ("changeling_1",))
        # Stage 2 with no matching cards auto-continues with empty reveal_refs.
        state.cards["changeling_1"].keywords = ()
        prep_zero = handler.prepare(
            {
                "op": FOR_THE_ANCESTORS_OP,
                "player": "p1",
                "stage": "reveal_subset",
                "chosen_type": "goblin",
                "look_count": 6,
            },
            ctx,
        )
        self.assertIsNone(prep_zero.request)
        self.assertIsInstance(prep_zero.auto_continue, AutoContinue)
        self.assertEqual(prep_zero.auto_continue.prepend_effects[0]["reveal_refs"], ())


if __name__ == "__main__":
    unittest.main()
