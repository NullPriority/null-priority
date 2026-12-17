"""Turn-frozen influence in damage and live shared-type effects."""
from dataclasses import dataclass, replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune import fixed_damage_set as damage
from quorune.card_programs.runtime import (
    _descriptor_public_type_objects, _FixedPublicStateSnapshotResolver,
    _scope_shared_anthem,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageRecipientSnapshot
from quorune.fixed_damage_set_model import (
    FixedDamageSetError, FixedDamageSetSpec, PermanentDamageGroup, PlayerDamageGroup,
    PlayerDamageRelation,
)
from quorune.object_query import ObjectQueryResult, ObjectQuerySpec, object_matches_query
from quorune.rules.influence_snapshot import EffectOrigin, InfluenceError, InfluenceSnapshot
from quorune.semantic_runtime.shared_type_anthems import SHARED_TYPE_ANTHEM_HANDLER
from quorune.shared_creature_type_model import SharedCreatureTypeObject, shared_creature_type_count


SEATS = ("A", "B", "C", "D", "E")
ORDER = ("C", "D", "E", "A", "B")
RING = InfluenceSnapshot(SEATS, (1, 1, 1, 1, 1))
CREATURES = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
MASS = FixedDamageSetSpec((PermanentDamageGroup(CREATURES),))


def creature(seat):
    return ObjectQueryResult(
        object_id="id-" + seat, logical_object_id="life-" + seat, ref="ref-" + seat,
        printed_name="Kin", owner="A", controller=seat, zone="battlefield",
        types=("creature",), subtypes=("elf",),
    )


class Host:
    def __init__(self, snapshot=RING):
        self.rows = tuple(map(creature, SEATS))
        self.state = SimpleNamespace(
            influence_snapshot=snapshot, revision=7, event_sequence=4, turn_order=SEATS,
            cards={row.object_id: row for row in self.rows},
        )
        self.logs = []

    def fixed_damage_active_seats(self):
        return SEATS

    def fixed_damage_apnap_order(self):
        return ORDER

    def fixed_damage_object_rows(self, actor):
        return self.rows

    def _log(self, *args, **kwargs):
        self.logs.append((args, kwargs))


@dataclass(frozen=True)
class Anthem:
    applies: ObjectQuerySpec = CREATURES


class InfluenceEffectsTests(TestCase):
    def test_pyroclasm_proposals(self):
        host = Host()
        source = DamageSourceSnapshot("spell", "s", "l", "A", "A", types=("sorcery",))

        def recipient(host, ref, *, actor):
            row = next(row for row in host.rows if row.ref == ref)
            return DamageRecipientSnapshot(
                ref, "permanent", row.controller, row.object_id, row.logical_object_id,
                row.owner, row.types,
            )

        with patch.object(damage, "source_snapshot", return_value=source), \
                patch.object(damage, "recipient_snapshot", side_effect=recipient), \
                patch.object(damage, "resolve_damage_batch", return_value=SimpleNamespace(
                    events=(), changed_objects=(), changed_players=(),
                )) as batch:
            for _ in range(2):
                damage.resolve_fixed_damage_set(
                    host, actor="A", source_ref="spell", amount=2, spec=MASS, reason="Pyroclasm",
                )
                proposals = batch.call_args.args[1]
                self.assertEqual([(p.recipient.controller, p.amount) for p in proposals],
                                 [("E", 2), ("A", 2), ("B", 2)])
                host.rows = tuple(reversed(host.rows))
            self.assertEqual(batch.call_args_list[0], batch.call_args_list[1])
            self.assertEqual(host.logs[0], host.logs[1])

    def test_kin_and_recipient_masks(self):
        state = Host().state
        source = SimpleNamespace(controller="A", types=("artifact",))
        descriptor = {"handler_id": SHARED_TYPE_ANTHEM_HANDLER}
        seen = []

        def read(card):
            seen.append(card.controller)
            return card

        resolver = _FixedPublicStateSnapshotResolver(state, read, None)
        rows = _descriptor_public_type_objects(source, descriptor, state=state, resolver=resolver)
        self.assertEqual(seen, ["A", "B", "E"])
        self.assertFalse(RING.reaches("B", "E"))
        objects = tuple(SharedCreatureTypeObject(
            ContinuousObjectIdentity(row.object_id, row.logical_object_id), row.subtypes,
        ) for row in rows)
        self.assertEqual(shared_creature_type_count(
            objects, recipient=objects[1].identity, creature_types=("elf",),
        ), 2)
        effect, = _scope_shared_anthem(source, descriptor, (Anthem(),), state=state)
        self.assertTrue(object_matches_query(creature("B"), effect.applies))
        self.assertFalse(object_matches_query(creature("C"), effect.applies))

    def test_distant_hand_is_never_read(self):
        from quorune.continuous_conditions import FixedPublicStateFact

        state = Host().state
        state.players = {s: SimpleNamespace(in_game=True, zones={"hand": (s,) if s == "A" else ()})
                         for s in "EAB"}
        resolver = _FixedPublicStateSnapshotResolver(state, None, None)
        source = SimpleNamespace(controller="A")
        fact = FixedPublicStateFact.CONTROLLER_HAND_ADVANTAGE
        self.assertEqual(resolver._player_fact_quantity(source, fact), 1)
        state.players["B"].zones["hand"] = ("card",)
        self.assertEqual(resolver._player_fact_quantity(source, fact), 0)

    def test_history_uses_event_seat(self):
        from quorune.card_programs import runtime
        from quorune.continuous_conditions import FixedPublicStateFact

        state = Host().state
        state.turn_sequence = 8
        state.turn_history = SimpleNamespace(schema_version=1, turn_sequence=8)
        state.players = {seat: SimpleNamespace(in_game=True) for seat in SEATS}
        resolver = _FixedPublicStateSnapshotResolver(state, None, None)
        source = SimpleNamespace(controller="A")
        facts = (SimpleNamespace(actor="C", target="E", amount=2),
                 SimpleNamespace(actor="B", target="C", amount=7),
                 SimpleNamespace(actor="D", target="A", amount=8))
        with patch.object(runtime, "current_turn_history_events", return_value=facts):
            death = SimpleNamespace(fact=FixedPublicStateFact.ANY_CREATURE_DIED_THIS_TURN)
            loss = SimpleNamespace(fact=FixedPublicStateFact.OPPONENT_LOST_LIFE_THIS_TURN)
            self.assertEqual(resolver._history_fact_quantity(source, death), 1)
            self.assertEqual(resolver._history_fact_quantity(source, loss), 2)
            state.influence_snapshot = None
            self.assertEqual(resolver._history_fact_quantity(source, death), 3)
            self.assertEqual(resolver._history_fact_quantity(source, loss), 9)

    def test_battle_protector_and_rotated_ring(self):
        group = PermanentDamageGroup(ObjectQuerySpec(zones=("battlefield",), types_all=("battle",)))
        spec = FixedDamageSetSpec((group,))
        for shift in range(len(SEATS)):
            host = Host(replace(RING, seats=SEATS[shift:] + SEATS[:shift]))
            host.rows = (
                replace(creature("C"), types=("battle",), subtypes=(), battle_protector="E"),
                replace(creature("D"), types=("battle",), subtypes=(), battle_protector="C"),
            )
            snapshot = damage.snapshot_fixed_damage_set(host, actor="A", spec=spec)
            self.assertEqual([r.ref for r in snapshot.recipients], ["ref-C"])

    def test_restart_and_departure(self):
        active = ("C", "D", "E", "A")
        self.assertEqual(RING.participants("A", active), ("E", "A"))
        self.assertEqual(RING.participants("A", active, EffectOrigin.RESTART), active)

    def test_planar_versus_grand_melee(self):
        spec = FixedDamageSetSpec((
            PermanentDamageGroup(CREATURES), PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
        ))
        for kind in ("plane", "phenomenon"):
            for planar, melee, expected in (
                (True, False, set(SEATS)), (True, True, set("EAB")), (False, False, set("EAB")),
            ):
                host = Host(replace(RING, planechase=planar, grand_melee=melee))
                recipients = damage.snapshot_fixed_damage_set(
                    host, actor="A", spec=spec, origin=EffectOrigin.from_types((kind,)),
                ).recipients
                self.assertEqual({r.controller for r in recipients if r.kind == "player"},
                                 expected - {"A"})
                self.assertEqual({r.controller for r in recipients if r.kind == "permanent"},
                                 expected)

    def test_controller_radius_is_directional(self):
        ring = replace(RING, radii=(1, 2, 0, 1, 1))
        self.assertTrue(ring.reaches("B", "D"))
        self.assertFalse(ring.reaches("D", "B"))
        self.assertEqual(ring.scope("C"), ("C",))
        host = Host(ring)
        for actor, expected in (("B", ORDER), ("C", ("C",)), ("D", ("C", "D", "E"))):
            snapshot = damage.snapshot_fixed_damage_set(host, actor=actor, spec=MASS)
            self.assertEqual(tuple(r.controller for r in snapshot.recipients), expected)

    def test_limited_config_cannot_fall_back_to_global(self):
        host = Host(None)
        host.state.config = SimpleNamespace(range_of_influence=1)
        with self.assertRaises(FixedDamageSetError):
            damage.snapshot_fixed_damage_set(host, actor="A", spec=MASS)
        host.state.config.range_of_influence = None
        unrestricted = damage.snapshot_fixed_damage_set(host, actor="A", spec=MASS)
        self.assertEqual(tuple(r.controller for r in unrestricted.recipients), ORDER)

    def test_malformed_or_incomplete_ring(self):
        for radii in ((1,), (1, 1, 1, True, 1), (1, -1, 1, 1, 1)):
            with self.assertRaises(InfluenceError):
                InfluenceSnapshot(SEATS, radii)
        for invalid in ({"seats": SEATS}, InfluenceSnapshot(("A",), (1,))):
            host = Host(invalid)
            with self.assertRaises(FixedDamageSetError):
                damage.snapshot_fixed_damage_set(host, actor="A", spec=MASS)
            self.assertEqual(host.logs, [])
