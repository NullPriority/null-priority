"""Backend projection tests for generalized restriction/requirement attribution in card viewer."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.ability_fragments import ActivationProhibitionSpec
from quorune.bound_declaration_model import BoundStaticDeclarationRulesSpec
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageRedirectionEffect,
    DamageSubject,
    PreventionDamageKind,
    PreventionMode,
)
from quorune.declaration_fragments import (
    AttachedGoadSpec,
    DeclarationCostTemplate,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
)
from quorune.declaration_rule_effects import (
    ResolutionDeclarationRuleEffect,
    ResolvedActivationProhibition,
    live_opponent_attack_query,
)
from quorune.model import CardInstance, GoadDesignation
from quorune.next_turn_attack_restriction_model import ResolvedNextTurnAttackRestriction
from quorune.object_predicate import ObjectQuerySpec
from quorune.projection import StateProjector
from quorune.protected_attack_payment_model import ResolvedProtectedAttackPayment
from quorune.sacrifice_prohibition_model import ResolvedSacrificeProhibition
from quorune.source_continuity import SourceContinuitySnapshot
from quorune.source_untap_rule_model import ResolvedSourceUntapRestraint


def _record(
    oracle_id: str,
    name: str,
    type_line: str,
    oracle_text: str = "",
    *,
    mana_cost: str = "",
    mana_value: int = 0,
    power: str | None = None,
    toughness: str | None = None,
    keywords: tuple[str, ...] = (),
    colors: tuple[str, ...] = (),
) -> SimpleNamespace:
    return SimpleNamespace(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=mana_value,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        keywords=keywords,
        colors=colors,
        faces=(),
        layout="normal",
    )


class _StubCardDB:
    def __init__(self, records: dict[str, SimpleNamespace]):
        self._records = records

    def by_oracle_id(self, oracle_id: str) -> SimpleNamespace:
        return self._records[oracle_id]


def _make_card(
    object_id: str,
    ref: str,
    oracle_id: str,
    name: str,
    owner: str,
    zone: str = "battlefield",
    *,
    face_down: bool = False,
    phased_out: bool = False,
    attached_to: str | None = None,
    logical_suffix: str = "@1",
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=owner,
        zone=zone,
        face_down=face_down,
        phased_out=phased_out,
        attached_to=attached_to,
        zone_change_counter=1,
    )
    return card


def _make_projector(
    records: dict[str, SimpleNamespace],
    cards: list[CardInstance],
    *,
    continuous_effects: list | None = None,
    shields: list | None = None,
    redirections: list | None = None,
    active_player: str = "B",
    fragments_by_id: dict[str, tuple] | None = None,
    display_effects_by_id: dict[str, tuple] | None = None,
    oracle_overrides: dict[str, str] | None = None,
) -> StateProjector:
    cards_map = {card.object_id: card for card in cards}
    players = {
        seat: SimpleNamespace(in_game=True, turns_begun=1)
        for seat in ("A", "B", "C")
    }
    state = SimpleNamespace(
        cards=cards_map,
        players=players,
        active_player=active_player,
        continuous_effects=list(continuous_effects or ()),
        damage_prevention_shields=list(shields or ()),
        damage_redirections=list(redirections or ()),
        events=[],
        turn_sequence=1,
        stack=[],
        pending_trigger_batches=[],
        pending_decision=None,
        revision=1,
        event_sequence=0,
        continuous_dependency_order_version=1,
        cast_face_offers_version=None,
    )
    fragments_map = fragments_by_id or {}
    effects_map = display_effects_by_id or {}
    overrides = oracle_overrides or {}

    def resolver(card: CardInstance) -> dict:
        rec = records[card.oracle_id]
        eff_effects = effects_map.get(card.object_id, ())
        wiped = any(
            op.op == "remove_all_abilities"
            for eff in eff_effects
            if eff.layer is Layer.ABILITY
            for op in eff.operations
        )
        text = overrides.get(card.object_id, "" if wiped else rec.oracle_text)
        keywords = list(rec.keywords)
        if not wiped:
            for eff in eff_effects:
                if eff.layer is Layer.ABILITY:
                    for op in eff.operations:
                        if op.op == "add_ability" and op.value not in keywords:
                            keywords.append(op.value)
        return {
            "name": rec.name,
            "mana_cost": rec.mana_cost,
            "mana_value": rec.mana_value,
            "type_line": rec.type_line,
            "oracle_text": text,
            "power": rec.power,
            "toughness": rec.toughness,
            "keywords": [] if wiped else keywords,
            "colors": list(rec.colors),
            "ability_fragments": () if wiped else fragments_map.get(card.object_id, ()),
            "_display_effects": eff_effects,
        }

    return StateProjector(
        _StubCardDB(records),
        state,
        characteristic_resolver=resolver,
    )


def _inspect_card(projector: StateProjector, card: CardInstance) -> dict:
    effective = projector._effective(card)
    obj: dict = {"id": card.ref, "n": effective["n"]}
    if card.zone == "battlefield" and not card.face_down:
        projector._add_battlefield_details(obj, card, effective)
    return obj


class CardViewerAttributionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.records = {
            "wars-toll": _record(
                "wars-toll",
                "War's Toll",
                "Enchantment",
                "Whenever an opponent taps a land for mana, tap all lands that player controls.\n"
                "If a creature an opponent controls attacks, all creatures that opponent controls attack if able.",
                mana_cost="{3}{R}",
                mana_value=4,
                colors=("R",),
            ),
            "bear": _record(
                "bear",
                "Grizzly Bears",
                "Creature — Bear",
                "",
                mana_cost="{1}{G}",
                mana_value=2,
                power="2",
                toughness="2",
                colors=("G",),
            ),
            "pacifism": _record(
                "pacifism",
                "Pacifism",
                "Enchantment — Aura",
                "Enchant creature\nEnchanted creature can't attack or block.",
                mana_cost="{1}{W}",
                mana_value=2,
                colors=("W",),
            ),
            "arrest": _record(
                "arrest",
                "Arrest",
                "Enchantment — Aura",
                "Enchant creature\nEnchanted creature can't attack or block, and its activated abilities can't be activated.",
                mana_cost="{2}{W}",
                mana_value=3,
                colors=("W",),
            ),
            "ghostly-prison": _record(
                "ghostly-prison",
                "Ghostly Prison",
                "Enchantment",
                "Creatures can't attack you unless their controller pays {2} for each creature they control that's attacking you.",
                mana_cost="{2}{W}",
                mana_value=3,
                colors=("W",),
            ),
            "goad-aura": _record(
                "goad-aura",
                "Ghoulish Impetus",
                "Enchantment — Aura",
                "Enchant creature\nEnchanted creature gets +1/+1 and is goaded.",
                mana_cost="{2}{B}",
                mana_value=3,
                colors=("B",),
            ),
            "kardur": _record(
                "kardur",
                "Kardur, Doomscourge",
                "Legendary Creature — Demon Berserker",
                "When Kardur enters, until your next turn, creatures your opponents control attack each combat if able and attack a player other than you if able.",
                mana_cost="{2}{B}{R}",
                mana_value=4,
                power="4",
                toughness="3",
                colors=("B", "R"),
            ),
            "fog": _record(
                "fog",
                "Fog",
                "Instant",
                "Prevent all combat damage that would be dealt this turn.",
                mana_cost="{G}",
                mana_value=1,
                colors=("G",),
            ),
            "hidden-spell": _record(
                "hidden-spell",
                "Secret Force Spell",
                "Instant",
                "Target creature can't block this turn.",
                mana_cost="{1}{R}",
                mana_value=2,
                colors=("R",),
            ),
            "humility": _record(
                "humility",
                "Humility",
                "Enchantment",
                "All creatures lose all abilities and have base power and toughness 1/1.",
                mana_cost="{2}{W}{W}",
                mana_value=4,
                colors=("W",),
            ),
            "bound-lock": _record(
                "bound-lock",
                "Tidehold Beacon",
                "Artifact",
                "Creatures your opponents control can't block.",
                mana_cost="{3}",
                mana_value=3,
            ),
            "relic": _record(
                "relic",
                "Solemn Simulacrum",
                "Artifact Creature — Golem",
                "",
                mana_cost="{4}",
                mana_value=4,
                power="2",
                toughness="2",
            ),
        }

    def test_cva_wars_toll_attributes_must_attack_to_opponents_creatures_only(self) -> None:
        wars_toll = _make_card("wt-1", "A1", "wars-toll", "War's Toll", "A")
        own_bear = _make_card("b-a", "A2", "bear", "Grizzly Bears", "A")
        opp_bear = _make_card("b-b", "B1", "bear", "Grizzly Bears", "B")

        projector = _make_projector(self.records, [wars_toll, own_bear, opp_bear])

        opp_obj = _inspect_card(projector, opp_bear)
        changes = opp_obj["display_v1"]["changes"]
        req = [row for row in changes if row.get("operation") == "requirement"]
        self.assertEqual(len(req), 1)
        self.assertEqual(req[0]["value"], "Must attack if able if another creature you control attacks")
        self.assertEqual(req[0]["source"], "War's Toll")
        self.assertEqual(req[0]["source_ref"], "A1")
        self.assertEqual(req[0]["source_seat"], "A")
        self.assertEqual(req[0]["source_zone"], "bf")
        self.assertEqual(req[0]["category"], "combat")
        self.assertEqual(req[0]["duration"], "while_source_present")

        own_obj = _inspect_card(projector, own_bear)
        own_changes = own_obj.get("display_v1", {}).get("changes", [])
        self.assertFalse(any(row.get("source") == "War's Toll" for row in own_changes))

    def test_cva_wars_toll_disappears_when_left_phased_or_abilities_removed(self) -> None:
        wars_toll = _make_card("wt-1", "A1", "wars-toll", "War's Toll", "A")
        opp_bear = _make_card("b-b", "B1", "bear", "Grizzly Bears", "B")
        humility = _make_card("hum-1", "C1", "humility", "Humility", "C")

        # 1. Leaves battlefield
        wars_toll.zone = "graveyard"
        proj_gy = _make_projector(self.records, [wars_toll, opp_bear])
        self.assertFalse(
            any(
                row.get("source") == "War's Toll"
                for row in _inspect_card(proj_gy, opp_bear).get("display_v1", {}).get("changes", [])
            )
        )

        # 2. Phased out
        wars_toll.zone = "battlefield"
        wars_toll.phased_out = True
        proj_ph = _make_projector(self.records, [wars_toll, opp_bear])
        self.assertFalse(
            any(
                row.get("source") == "War's Toll"
                for row in _inspect_card(proj_ph, opp_bear).get("display_v1", {}).get("changes", [])
            )
        )

        # 3. Loses all abilities in Layer 6
        wars_toll.phased_out = False
        wipe = ContinuousEffect(
            effect_id="hum:wipe",
            source_id=humility.object_id,
            timestamp=1,
            layer=Layer.ABILITY,
            sublayer="6",
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        proj_wiped = _make_projector(
            self.records,
            [wars_toll, opp_bear, humility],
            display_effects_by_id={wars_toll.object_id: (wipe,)},
        )
        self.assertFalse(
            any(
                row.get("source") == "War's Toll"
                for row in _inspect_card(proj_wiped, opp_bear).get("display_v1", {}).get("changes", [])
            )
        )

    def test_cva_pacifism_and_arrest_fragments_attribute_combat_and_activation_locks(self) -> None:
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        other_bear = _make_card("b-2", "B2", "bear", "Grizzly Bears", "B")
        arrest = _make_card("ar-1", "A1", "arrest", "Arrest", "A", attached_to=bear.object_id)
        bear.attachments.append(arrest.object_id)

        restriction = DeclarationRestrictionTemplate(
            template_id="attached-attack-block-prohibition-v1",
            declarations=("attack", "block"),
            scope="attached",
        )
        activation_lock = ActivationProhibitionSpec("all", schema_version=2, relation="attached")
        projector = _make_projector(
            self.records,
            [bear, other_bear, arrest],
            fragments_by_id={arrest.object_id: (restriction, activation_lock)},
        )

        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        values = {(row["operation"], row["value"], row.get("source")) for row in changes}
        self.assertIn(("restriction", "Can't attack or block", "Arrest"), values)
        self.assertIn(("restriction", "Can't activate abilities", "Arrest"), values)

        other_changes = _inspect_card(projector, other_bear).get("display_v1", {}).get("changes", [])
        self.assertEqual([], other_changes)

    def test_cva_ghostly_prison_attack_tax_applies_only_to_opponents(self) -> None:
        prison = _make_card("gp-1", "A1", "ghostly-prison", "Ghostly Prison", "A")
        own_bear = _make_card("b-a", "A2", "bear", "Grizzly Bears", "A")
        opp_bear = _make_card("b-b", "B1", "bear", "Grizzly Bears", "B")

        tax = DeclarationCostTemplate(
            template_id="source-controller-fixed-mana-attack-tax-player-v1",
            declarations=("attack",),
            scope="source_controller",
            mana=(("GENERIC", 2),),
            printed_cost="{2}",
            source_condition=None,
            includes_planeswalkers=False,
        )
        projector = _make_projector(
            self.records,
            [prison, own_bear, opp_bear],
            fragments_by_id={prison.object_id: (tax,)},
        )

        opp_changes = _inspect_card(projector, opp_bear)["display_v1"]["changes"]
        self.assertEqual(len(opp_changes), 1)
        self.assertEqual(opp_changes[0]["operation"], "tax")
        self.assertEqual(opp_changes[0]["value"], "Pay {2} to attack A")
        self.assertEqual(opp_changes[0]["source"], "Ghostly Prison")
        self.assertEqual(opp_changes[0]["source_ref"], "A1")

        own_changes = _inspect_card(projector, own_bear).get("display_v1", {}).get("changes", [])
        self.assertEqual([], own_changes)

    def test_cva_attached_goad_and_timed_goad_attribute_cleanly_without_duplicate(self) -> None:
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        aura = _make_card("g-1", "A1", "goad-aura", "Ghoulish Impetus", "A", attached_to=bear.object_id)
        bear.attachments.append(aura.object_id)
        # Same seat A also has a timed designation; attached source should deduplicate seat A.
        bear.goaded_by = [
            GoadDesignation(player="A", expires_at_turns_begun=2, created_turn_sequence=1),
            GoadDesignation(player="C", expires_at_turns_begun=2, created_turn_sequence=1),
        ]

        projector = _make_projector(
            self.records,
            [bear, aura],
            fragments_by_id={aura.object_id: (AttachedGoadSpec(source_subtype="aura"),)},
        )
        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        goad_rows = [row for row in changes if row.get("category") == "goad"]
        self.assertEqual(len(goad_rows), 2)
        by_seat = {row["seat"]: row for row in goad_rows}
        self.assertEqual(by_seat["A"]["source"], "Ghoulish Impetus")
        self.assertEqual(by_seat["A"]["source_ref"], "A1")
        self.assertIn("other than A", by_seat["A"]["value"])
        self.assertNotIn("source", by_seat["C"])
        self.assertNotIn("source_ref", by_seat["C"])
        self.assertIn("other than C", by_seat["C"]["value"])

    def test_cva_resolution_declaration_rules_and_bound_static_rules(self) -> None:
        kardur = _make_card("k-1", "A1", "kardur", "Kardur, Doomscourge", "A")
        bound = _make_card("bl-1", "A2", "bound-lock", "Tidehold Beacon", "A")
        opp_bear = _make_card("b-b", "B1", "bear", "Grizzly Bears", "B")
        own_bear = _make_card("b-a", "A3", "bear", "Grizzly Bears", "A")

        kardur_rule = ResolutionDeclarationRuleEffect(
            effect_id="res:kardur",
            source_id=kardur.object_id,
            timestamp=1,
            restriction=DeclarationRequirementTemplate(
                template_id="intrinsic-attack-each-combat-if-able-v1",
                declaration="attack",
                kind="attack_each_combat",
            ),
            locked_objects=(),
            duration=ContinuousEffectDuration.UNTIL_NEXT_TURN,
            live_query=live_opponent_attack_query("A"),
            expires_on_next_turn_of="A",
        )
        bound_spec = BoundStaticDeclarationRulesSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            controller="source_opponents",
            scope="fixed_query",
            rules=(
                DeclarationRestrictionTemplate(
                    template_id="intrinsic-block-prohibition-v1",
                    declarations=("block",),
                    scope="self",
                ),
            ),
        )
        projector = _make_projector(
            self.records,
            [kardur, bound, opp_bear, own_bear],
            continuous_effects=[kardur_rule],
            fragments_by_id={bound.object_id: (bound_spec,)},
        )

        opp_changes = _inspect_card(projector, opp_bear)["display_v1"]["changes"]
        pairs = {(row["operation"], row["value"], row.get("source")) for row in opp_changes}
        self.assertIn(("requirement", "Must attack a player other than A if able", "Kardur, Doomscourge"), pairs)
        self.assertIn(("restriction", "Can't block", "Tidehold Beacon"), pairs)

        own_changes = _inspect_card(projector, own_bear).get("display_v1", {}).get("changes", [])
        self.assertEqual([], own_changes)

    def test_cva_noncombat_locks_tax_and_damage_prevention(self) -> None:
        prison = _make_card("gp-1", "A1", "ghostly-prison", "Ghostly Prison", "A")
        fog = _make_card("fog-1", "A2", "fog", "Fog", "A", zone="graveyard")
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        ident = ContinuousObjectIdentity(bear.object_id, bear.logical_object_id)
        prison_ident = ContinuousObjectIdentity(prison.object_id, prison.logical_object_id)

        effects = [
            ResolvedSacrificeProhibition(effect_id="sac:1", timestamp=1, subject=ident),
            ResolvedActivationProhibition(effect_id="act:1", source_id=prison.object_id, timestamp=2, subject=ident),
            ResolvedSourceUntapRestraint(
                effect_id="unt:1",
                timestamp=3,
                duration_source=prison_ident,
                duration_history=SourceContinuitySnapshot(
                    control_epoch=1,
                    untap_epoch=0,
                    phase_epoch=0,
                ),
                locked_objects=(ident,),
            ),
            ResolvedNextTurnAttackRestriction(
                effect_id="nt:1",
                source_id=prison.object_id,
                timestamp=4,
                restricted_player="B",
                protected_player="A",
                own_turn=1,
            ),
            ResolvedProtectedAttackPayment(
                effect_id="tax:1",
                source_id=prison.object_id,
                timestamp=5,
                expires_on_next_turn_of="A",
                cost=DeclarationCostTemplate(
                    template_id="source-controller-fixed-mana-attack-tax-player-v1",
                    declarations=("attack",),
                    scope="source_controller",
                    mana=(("GENERIC", 3),),
                    printed_cost="{3}",
                    source_condition=None,
                    includes_planeswalkers=False,
                ),
            ),
        ]
        shields = [
            DamagePreventionShield(
                shield_id="sh:1",
                source_id=fog.object_id,
                controller="A",
                subject=DamageSubject(ref="any", kind="any", controller="A"),
                mode=PreventionMode.ALL,
                remaining=None,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=1,
                damage_kind=PreventionDamageKind.COMBAT,
            ),
        ]
        redirections = [
            DamageRedirectionEffect(
                redirection_id="rd:1",
                source_id=prison.object_id,
                controller="A",
                subject=DamageSubject(
                    ref=bear.ref, kind="permanent", controller="B",
                    object_id=bear.object_id, logical_object_id=bear.logical_object_id, owner="B",
                ),
                destination=DamageSubject(
                    ref=prison.ref, kind="permanent", controller="A",
                    object_id=prison.object_id, logical_object_id=prison.logical_object_id, owner="A",
                ),
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=1,
                maximum_damage=1,
            ),
        ]
        projector = _make_projector(
            self.records,
            [prison, fog, bear],
            continuous_effects=effects,
            shields=shields,
            redirections=redirections,
            active_player="B",
        )
        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        rows = {(row["operation"], row["value"], row.get("source")) for row in changes}
        self.assertIn(("restriction", "Can't be sacrificed", "Grizzly Bears"), rows)
        self.assertIn(("restriction", "Can't activate abilities", "Ghostly Prison"), rows)
        self.assertIn(("restriction", "Doesn't untap", "Ghostly Prison"), rows)
        self.assertIn(("restriction", "Can't attack A", "Ghostly Prison"), rows)
        self.assertIn(("tax", "Pay {3} to attack A", "Ghostly Prison"), rows)
        self.assertIn(("prevention", "Prevent all combat damage", "Fog"), rows)
        self.assertIn(("prevention", "Next 1 damage redirected", "Ghostly Prison"), rows)

    def test_cva_privacy_never_leaks_hidden_or_facedown_sources(self) -> None:
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        fd_source = _make_card("fd-1", "A1", "wars-toll", "War's Toll", "A", face_down=True)
        hand_source = _make_card("hd-1", "A2", "hidden-spell", "Secret Force Spell", "A", zone="hand")
        ident = ContinuousObjectIdentity(bear.object_id, bear.logical_object_id)

        hidden_rule = ResolutionDeclarationRuleEffect(
            effect_id="res:secret-internal-id",
            source_id=hand_source.object_id,
            timestamp=1,
            restriction=DeclarationRestrictionTemplate(
                template_id="intrinsic-block-prohibition-v1",
                declarations=("block",),
                scope="self",
            ),
            locked_objects=(ident,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        missing_rule = ResolutionDeclarationRuleEffect(
            effect_id="res:missing-source",
            source_id="nonexistent-object-id",
            timestamp=2,
            restriction=DeclarationRestrictionTemplate(
                template_id="intrinsic-attack-prohibition-v1",
                declarations=("attack",),
                scope="self",
            ),
            locked_objects=(ident,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        projector = _make_projector(
            self.records,
            [bear, fd_source, hand_source],
            continuous_effects=[hidden_rule, missing_rule],
        )
        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        self.assertEqual(len(changes), 2)
        for row in changes:
            self.assertNotIn("source", row)
            self.assertNotIn("source_ref", row)
            self.assertNotIn("source_seat", row)
            self.assertNotIn("source_zone", row)
            self.assertNotIn("match", row)
            serialized = str(row)
            self.assertNotIn("Secret Force Spell", serialized)
            self.assertNotIn("War's Toll", serialized)
            self.assertNotIn("hd-1", serialized)
            self.assertNotIn("fd-1", serialized)
            self.assertNotIn("nonexistent-object-id", serialized)
            self.assertNotIn("res:secret-internal-id", serialized)
        values = {row["value"] for row in changes}
        self.assertEqual(values, {"Can't block", "Can't attack"})

    def test_cva_external_rules_coexist_with_layer6_ability_changes(self) -> None:
        wars_toll = _make_card("wt-1", "A1", "wars-toll", "War's Toll", "A")
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        grant_flying = ContinuousEffect(
            effect_id="grant:flying",
            source_id=wars_toll.object_id,
            timestamp=1,
            layer=Layer.ABILITY,
            sublayer="6",
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            operations=(ContinuousOperation("add_ability", "Flying"),),
        )
        projector = _make_projector(
            self.records,
            [wars_toll, bear],
            display_effects_by_id={bear.object_id: (grant_flying,)},
        )
        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        ops = [row["operation"] for row in changes]
        self.assertIn("add_ability", ops)
        self.assertIn("requirement", ops)
        added = next(row for row in changes if row["operation"] == "add_ability")
        self.assertEqual(added["value"], "Flying")
        self.assertEqual(added["source"], "War's Toll")
        req = next(row for row in changes if row["operation"] == "requirement")
        self.assertEqual(req["value"], "Must attack if able if another creature you control attacks")
        self.assertEqual(req["source"], "War's Toll")

    def test_cva_face_down_target_emits_no_external_rules(self) -> None:
        wars_toll = _make_card("wt-1", "A1", "wars-toll", "War's Toll", "A")
        fd_bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B", face_down=True)
        projector = _make_projector(self.records, [wars_toll, fd_bear])
        self.assertEqual([], projector._external_rule_changes(fd_bear, projector._effective(fd_bear)))

    def test_cva_public_nonpermanent_zone_sources_emit_seat_zone_and_duration(self) -> None:
        self.records["panic-attack"] = _record(
            "panic-attack", "Panic Attack", "Sorcery",
            "Up to three target creatures can't block this turn.",
            mana_cost="{2}{R}", mana_value=3, colors=("R",),
        )
        self.records["fog"] = _record(
            "fog", "Fog", "Instant",
            "Prevent all combat damage that would be dealt this turn.",
            mana_cost="{G}", mana_value=1, colors=("G",),
        )
        panic = _make_card("pa-1", "A5", "panic-attack", "Panic Attack", "A", zone="graveyard")
        fog = _make_card("fg-1", "A6", "fog", "Fog", "A", zone="exile")
        bear = _make_card("b-1", "B1", "bear", "Grizzly Bears", "B")
        ident = ContinuousObjectIdentity(bear.object_id, bear.logical_object_id)
        panic_effect = ResolutionDeclarationRuleEffect(
            effect_id="res:panic",
            source_id=panic.object_id,
            timestamp=1,
            restriction=DeclarationRestrictionTemplate(
                template_id="intrinsic-block-prohibition-v1",
                declarations=("block",),
                scope="self",
            ),
            locked_objects=(ident,),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        fog_shield = DamagePreventionShield(
            shield_id="sh:fog",
            source_id=fog.object_id,
            controller="A",
            subject=DamageSubject(ref="any", kind="any", controller="A"),
            mode=PreventionMode.ALL,
            remaining=None,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=1,
            damage_kind=PreventionDamageKind.COMBAT,
        )
        projector = _make_projector(
            self.records,
            [panic, fog, bear],
            continuous_effects=[panic_effect],
            shields=[fog_shield],
        )
        changes = _inspect_card(projector, bear)["display_v1"]["changes"]
        by_op = {row["operation"]: row for row in changes}
        self.assertEqual(by_op["restriction"]["source"], "Panic Attack")
        self.assertEqual(by_op["restriction"]["source_ref"], "A5")
        self.assertEqual(by_op["restriction"]["source_seat"], "A")
        self.assertEqual(by_op["restriction"]["source_zone"], "gy")
        self.assertEqual(by_op["restriction"]["duration"], "until_end_of_turn")
        self.assertEqual(by_op["prevention"]["source"], "Fog")
        self.assertEqual(by_op["prevention"]["source_ref"], "A6")
        self.assertEqual(by_op["prevention"]["source_seat"], "A")
        self.assertEqual(by_op["prevention"]["source_zone"], "ex")
        self.assertEqual(by_op["prevention"]["duration"], "until_end_of_turn")


if __name__ == "__main__":
    unittest.main()
