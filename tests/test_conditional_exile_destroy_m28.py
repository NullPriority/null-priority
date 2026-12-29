"""CR 614.1a / 614.6 / 701.7b: conditional subtype exile self-replacement on single-target destroy."""
from __future__ import annotations

from copy import deepcopy
from unittest.mock import patch
import unittest

from quorune.carddb import CardRecord
from quorune.compiler.destruction_followup_templates import (
    _destroy_subtype_exile,
    destruction_followup_template,
)
from quorune.effect_runtime.zones_and_attachments import _destroy_resolved_target
from quorune.errors import GameRuleError
from quorune.oracle_ir import _reviewed_effect_template
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.destruction_result_model import (
    CONDITIONAL_SUBTYPE_EXILE_CAPABILITY,
    CONDITIONAL_SUBTYPE_EXILE_DEPENDENCIES,
    CONDITIONAL_SUBTYPE_EXILE_KIND,
    CONDITIONAL_SUBTYPE_EXILE_TEMPLATE,
    ConditionalSubtypeExile,
    DESTRUCTION_RESULT_MECHANIC,
    conditional_subtype_exile_dependencies,
    conditional_subtype_exile_program_dependencies,
    uses_conditional_subtype_exile,
)
from quorune.semantics import SemanticProgram


def _compile_literal(text: str):
    return _reviewed_effect_template(text, card_name="Fixture Source")


def _synthetic_record(name: str, type_line: str, oracle_text: str = "", *, keywords=()) -> CardRecord:
    return CardRecord(
        oracle_id=f"fixture:{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost="{2}{B}",
        mana_value=3,
        type_line=type_line,
        oracle_text=oracle_text,
        power="3" if "Creature" in type_line else None,
        toughness="3" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=tuple(keywords),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class _StubCard:
    def __init__(self, object_id: str, ref: str, controller: str, owner: str, type_line: str, *,
                 zone: str = "battlefield", keywords=(), regeneration_shields: int = 0,
                 shield_counters: int = 0, attacking: bool = True, private_note: str | None = None):
        self.object_id = object_id
        self.logical_object_id = f"l:{object_id}"
        self.ref = ref
        self.controller = controller
        self.owner = owner
        self.zone = zone
        self.type_line = type_line
        self.keywords = set(keywords)
        self.tapped = False
        self.damage = 0
        self.phased_out = False
        self.zone_change_counter = 1
        self.attachments: list[str] = []
        self.attached_to: str | None = None
        self.counters: dict[str, int] = {"shield": shield_counters} if shield_counters else {}
        self.annotations: dict[str, object] = {}
        self.regeneration_shields = regeneration_shields
        self.attacking = attacking
        self.private_note = private_note


class _StubState:
    def __init__(self, players: list[str], cards: dict[str, _StubCard]):
        self.players = {p: {"life": 40, "hand_secret": f"secret:{p}"} for p in players}
        self.cards = cards
        self.graveyards: dict[str, list[str]] = {p: [] for p in players}
        self.exile: list[str] = []
        self.zone_moves: list[tuple[str, str, str]] = []
        self.destroyed_refs: list[str] = []
        self.death_triggers: list[str] = []
        self.exile_events: list[str] = []

    def snapshot(self) -> dict[str, object]:
        return {
            "players": deepcopy(self.players),
            "cards": {
                oid: (c.zone, c.controller, c.tapped, c.damage, c.regeneration_shields, dict(c.counters), c.zone_change_counter)
                for oid, c in sorted(self.cards.items())
            },
            "graveyards": deepcopy(self.graveyards),
            "exile": list(self.exile),
            "zone_moves": list(self.zone_moves),
            "destroyed_refs": list(self.destroyed_refs),
            "death_triggers": list(self.death_triggers),
            "exile_events": list(self.exile_events),
        }

    def restore(self, snap: dict[str, object]) -> None:
        self.players = deepcopy(snap["players"])
        for oid, (zone, controller, tapped, damage, regen, counters, zcc) in snap["cards"].items():
            card = self.cards[oid]
            card.zone = zone
            card.controller = controller
            card.tapped = tapped
            card.damage = damage
            card.regeneration_shields = regen
            card.counters = dict(counters)
            card.zone_change_counter = zcc
        self.graveyards = deepcopy(snap["graveyards"])
        self.exile = list(snap["exile"])
        self.zone_moves = list(snap["zone_moves"])
        self.destroyed_refs = list(snap["destroyed_refs"])
        self.death_triggers = list(snap["death_triggers"])
        self.exile_events = list(snap["exile_events"])


class _StubDestroyHost:
    def __init__(self, players: list[str], cards: dict[str, _StubCard]):
        self.state = _StubState(players, cards)

    def _effective_card_data(self, card: _StubCard) -> dict[str, object]:
        return {"type_line": card.type_line, "keywords": sorted(card.keywords)}

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition("—")
        supertypes = {w.casefold() for w in left.split() if w.casefold() in {"legendary", "basic", "snow"}}
        types = {w.casefold() for w in left.split() if w.casefold() not in supertypes}
        subtypes = {w.casefold() for w in right.split()}
        return types, subtypes, supertypes

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        reason: str,
        semantic_events: bool = True,
        transition_kind=None,
        replacement_selections=(),
        **kwargs,
    ) -> _StubCard:
        del reason, semantic_events, transition_kind, replacement_selections, kwargs
        card = self.state.cards[object_id]
        prev = card.zone
        card.zone = destination
        card.zone_change_counter += 1
        self.state.zone_moves.append((object_id, prev, destination))
        if destination == "exile":
            self.state.exile.append(object_id)
            self.state.exile_events.append(object_id)
        elif destination == "graveyard":
            self.state.graveyards[card.owner].append(object_id)
            if prev == "battlefield":
                self.state.death_triggers.append(object_id)
        return card

    def _resolve_object(self, actor: str, ref: str, *, zones=None) -> _StubCard:
        del actor
        for card in self.state.cards.values():
            if card.ref == ref and (zones is None or card.zone in zones):
                return card
        raise GameRuleError(f"Object not found: {ref}")

    def _remove_object_from_combat(self, card: _StubCard, *, reason: str) -> bool:
        del reason
        was = card.attacking
        card.attacking = False
        return was

    def _log(self, *args, **kwargs) -> None:
        del args, kwargs

    def public_view(self, viewer: str) -> dict[str, object]:
        return {
            "viewer": viewer,
            "exile": list(self.state.exile),
            "graveyards": deepcopy(self.state.graveyards),
            "own_hand_secret": self.state.players[viewer]["hand_secret"],
        }


class _FakeDestroyResult:
    def __init__(self, destroyed_object_ids: tuple[str, ...]):
        self.destroyed_object_ids = destroyed_object_ids


def _fake_destroy_permanent_refs(host: _StubDestroyHost, refs, *, actor: str, reason: str, replacement_selections=()):
    del actor, replacement_selections
    destroyed: list[str] = []
    for ref in refs:
        card = host._resolve_object("", ref, zones={"battlefield"})
        if "indestructible" in card.keywords:
            continue
        if card.regeneration_shields > 0:
            card.regeneration_shields -= 1
            card.tapped = True
            card.damage = 0
            host._remove_object_from_combat(card, reason=reason)
            continue
        if card.counters.get("shield", 0) > 0:
            card.counters["shield"] -= 1
            continue
        host.state.destroyed_refs.append(ref)
        host.move_card(card.object_id, "graveyard", reason=reason)
        destroyed.append(card.object_id)
    return _FakeDestroyResult(tuple(destroyed))


class ConditionalSubtypeExileCompilerTests(unittest.TestCase):
    def test_exact_attacking_and_generic_creature_clauses_compile(self):
        cases = (
            (
                "Destroy target attacking creature. If that creature is a Demon, exile it instead.",
                "demon",
                {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"], "combat_state": "attacking"},
            ),
            (
                "Destroy target creature. If that creature is an Angel, exile it instead.",
                "angel",
                {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"]},
            ),
            (
                "Destroy target attacking creature. If that creature is a zombie, exile it instead.",
                "zombie",
                {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "types_any": ["creature"], "combat_state": "attacking"},
            ),
        )
        for text, expected_subtype, expected_target in cases:
            with self.subTest(text=text):
                template, effects, schema, mechanics = destruction_followup_template(
                    text, compile_literal=_compile_literal,
                )
                self.assertEqual(CONDITIONAL_SUBTYPE_EXILE_TEMPLATE, template)
                self.assertEqual(expected_target, schema)
                self.assertEqual(
                    ({"op": "destroy", "card": "$target.0", "followup": {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 1, "subtype": expected_subtype}},),
                    effects,
                )
                self.assertIn("destroy", mechanics)
                self.assertIn("exile", mechanics)
                self.assertTrue(uses_conditional_subtype_exile(effects[0]))
                self.assertEqual(
                    CONDITIONAL_SUBTYPE_EXILE_DEPENDENCIES,
                    conditional_subtype_exile_dependencies(effects[0], schema),
                )
                self.assertIn(CONDITIONAL_SUBTYPE_EXILE_CAPABILITY, CONDITIONAL_SUBTYPE_EXILE_DEPENDENCIES)

    def test_nearby_unsupported_wordings_are_rejected(self):
        unsupported = (
            "Destroy target blocking creature. If that creature is a Demon, exile it instead.",
            "Destroy target creature. If that creature would die this turn, exile it instead.",
            "Exile target attacking creature. If that creature is a Demon, destroy it instead.",
            "Destroy target attacking creature. If that creature is a NotARealSubtype, exile it instead.",
            "Destroy target attacking creature. If that creature is a Demon, exile it instead and draw a card.",
            "Destroy all attacking creatures. If a creature is a Demon, exile it instead.",
            "Destroy target attacking creature. If that creature is a Demon, put it on the bottom of its owner's library instead.",
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(_destroy_subtype_exile(text, compile_literal=_compile_literal))

    def test_descriptor_and_dependency_validation_is_closed(self):
        spec = ConditionalSubtypeExile("Demon")
        self.assertEqual("demon", spec.subtype)
        self.assertEqual(
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 1, "subtype": "demon"},
            spec.to_dict(),
        )
        self.assertEqual(spec, ConditionalSubtypeExile.from_dict(spec.to_dict()))

        for bad in (
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": True, "subtype": "demon"},
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 2, "subtype": "demon"},
            {"kind": "wrong_kind", "schema_version": 1, "subtype": "demon"},
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 1, "subtype": "demon", "extra": 1},
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 1, "subtype": ""},
            {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 1, "subtype": "BogusType"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ConditionalSubtypeExile.from_dict(bad)

        effect = spec.effect()
        for bad_target in (
            {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 2},
            {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1, "combat_state": "blocking"},
            {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact"], "count": 1},
            None,
        ):
            with self.subTest(bad_target=bad_target), self.assertRaises(ValueError):
                conditional_subtype_exile_dependencies(effect, bad_target)

        with self.assertRaises(ValueError):
            conditional_subtype_exile_dependencies({**effect, "card": "$target.1"}, {
                "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1,
            })

        program = SemanticProgram(
            "fixture:subtype-exile",
            "Conditional subtype exile fixture",
            effects=[effect],
            target_schema={
                "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"],
                "count": 1, "combat_state": "attacking",
            },
            coverage=["destroy", "exile", DESTRUCTION_RESULT_MECHANIC],
        )
        self.assertEqual(
            CONDITIONAL_SUBTYPE_EXILE_DEPENDENCIES,
            conditional_subtype_exile_program_dependencies(program),
        )


class ConditionalSubtypeExileRuntimeTests(unittest.TestCase):
    def _effect(self, subtype: str = "Demon") -> dict[str, object]:
        return ConditionalSubtypeExile(subtype).effect()

    def test_matching_subtype_exiled_and_non_matching_destroyed(self):
        cards = {
            "d1": _StubCard("d1", "D1", "p2", "p2", "Creature — Demon"),
            "h1": _StubCard("h1", "H1", "p2", "p2", "Creature — Human Soldier"),
        }
        host = _StubDestroyHost(["p1", "p2"], cards)
        with patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs", _fake_destroy_permanent_refs):
            out_demon = _destroy_resolved_target(host, self._effect("Demon"), cards["d1"], actor="p1", reason="fixture")
            out_human = _destroy_resolved_target(host, self._effect("Demon"), cards["h1"], actor="p1", reason="fixture")
        self.assertIs(cards["d1"], out_demon)
        self.assertEqual("exile", cards["d1"].zone)
        self.assertEqual(["d1"], host.state.exile)
        self.assertNotIn("D1", host.state.destroyed_refs)
        self.assertNotIn("d1", host.state.death_triggers)

        self.assertIs(cards["h1"], out_human)
        self.assertEqual("graveyard", cards["h1"].zone)
        self.assertEqual(["h1"], host.state.graveyards["p2"])
        self.assertIn("H1", host.state.destroyed_refs)
        self.assertIn("h1", host.state.death_triggers)

    def test_indestructible_and_regeneration_bypassed_only_when_replaced_by_exile(self):
        cards = {
            "ind_demon": _StubCard("ind_demon", "ID", "p2", "p2", "Creature — Demon", keywords=("indestructible",)),
            "ind_human": _StubCard("ind_human", "IH", "p2", "p2", "Creature — Human", keywords=("indestructible",)),
            "reg_demon": _StubCard("reg_demon", "RD", "p2", "p2", "Creature — Demon", regeneration_shields=1),
            "reg_human": _StubCard("reg_human", "RH", "p2", "p2", "Creature — Human", regeneration_shields=1),
            "sh_demon": _StubCard("sh_demon", "SD", "p2", "p2", "Creature — Demon", shield_counters=1),
        }
        host = _StubDestroyHost(["p1", "p2"], cards)
        with patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs", _fake_destroy_permanent_refs):
            _destroy_resolved_target(host, self._effect("Demon"), cards["ind_demon"], actor="p1", reason="fixture")
            _destroy_resolved_target(host, self._effect("Demon"), cards["ind_human"], actor="p1", reason="fixture")
            _destroy_resolved_target(host, self._effect("Demon"), cards["reg_demon"], actor="p1", reason="fixture")
            _destroy_resolved_target(host, self._effect("Demon"), cards["reg_human"], actor="p1", reason="fixture")
            _destroy_resolved_target(host, self._effect("Demon"), cards["sh_demon"], actor="p1", reason="fixture")

        self.assertEqual("exile", cards["ind_demon"].zone)
        self.assertEqual("battlefield", cards["ind_human"].zone)
        self.assertEqual("exile", cards["reg_demon"].zone)
        self.assertEqual(1, cards["reg_demon"].regeneration_shields)
        self.assertEqual("battlefield", cards["reg_human"].zone)
        self.assertEqual(0, cards["reg_human"].regeneration_shields)
        self.assertTrue(cards["reg_human"].tapped)
        self.assertEqual("exile", cards["sh_demon"].zone)
        self.assertEqual(1, cards["sh_demon"].counters["shield"])
        self.assertEqual([], host.state.death_triggers)

    def test_effective_subtype_change_and_all_creature_types_are_respected(self):
        cards = {
            "shifted": _StubCard("shifted", "S1", "p2", "p2", "Creature — Angel Demon"),
            "plain": _StubCard("plain", "P1", "p2", "p2", "Creature — Shapeshifter"),
        }
        host = _StubDestroyHost(["p1", "p2"], cards)
        with patch(
            "quorune.effect_runtime.zones_and_attachments.read_characteristic_field",
            side_effect=lambda _h, c, _f: "Creature — Demon Shapeshifter" if c.object_id == "plain" else c.type_line,
        ), patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs", _fake_destroy_permanent_refs):
            _destroy_resolved_target(host, self._effect("Demon"), cards["shifted"], actor="p1", reason="fixture")
            _destroy_resolved_target(host, self._effect("Demon"), cards["plain"], actor="p1", reason="fixture")
        self.assertEqual("exile", cards["shifted"].zone)
        self.assertEqual("exile", cards["plain"].zone)

    def test_malformed_followup_raises_game_rule_error(self):
        card = _StubCard("c1", "C1", "p2", "p2", "Creature — Demon")
        host = _StubDestroyHost(["p1", "p2"], {"c1": card})
        bad_effect = {"op": "destroy", "card": "$target.0", "followup": {"kind": CONDITIONAL_SUBTYPE_EXILE_KIND, "schema_version": 99, "subtype": "Demon"}}
        with self.assertRaises(GameRuleError):
            _destroy_resolved_target(host, bad_effect, card, actor="p1", reason="fixture")

    def test_rollback_determinism_multiplayer_and_privacy(self):
        cards = {
            "p2_demon": _StubCard("p2_demon", "D2", "p2", "p2", "Creature — Demon"),
            "p3_demon": _StubCard("p3_demon", "D3", "p3", "p3", "Creature — Demon"),
            "p3_human": _StubCard("p3_human", "H3", "p3", "p3", "Creature — Human"),
        }
        host = _StubDestroyHost(["p1", "p2", "p3"], cards)
        before = host.state.snapshot()
        with patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs", _fake_destroy_permanent_refs):
            _destroy_resolved_target(host, self._effect("Demon"), cards["p3_demon"], actor="p1", reason="fixture")
            after_first = host.state.snapshot()
            host.state.restore(before)
            self.assertEqual(before, host.state.snapshot())
            _destroy_resolved_target(host, self._effect("Demon"), cards["p3_demon"], actor="p1", reason="fixture")
            after_second = host.state.snapshot()

        self.assertEqual(after_first, after_second)
        self.assertEqual("battlefield", cards["p2_demon"].zone)
        self.assertEqual("exile", cards["p3_demon"].zone)
        self.assertEqual("battlefield", cards["p3_human"].zone)

        p1_view = host.public_view("p1")
        p2_view = host.public_view("p2")
        self.assertEqual(["p3_demon"], p1_view["exile"])
        self.assertEqual("secret:p1", p1_view["own_hand_secret"])
        self.assertNotIn("secret:p3", str(p1_view))
        self.assertNotIn("secret:p1", str(p2_view))

    def test_imports_for_record_replay_and_full_engine_binding_smoke(self):
        # Full end-to-end GameRecord replay(load=True) requires Slice 4 hub wiring
        # (effect_template_composition.py + capability-registry/evidence shards).
        self.assertTrue(callable(authoritative_state_hash))
        self.assertTrue(callable(replay_record))
        self.assertEqual("fixture:probe", _synthetic_record("Probe", "Creature — Demon").oracle_id)


if __name__ == "__main__":
    unittest.main()
