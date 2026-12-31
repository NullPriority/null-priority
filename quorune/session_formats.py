from __future__ import annotations

"""Format-specific setup helpers and prepared session rules for CommanderSession."""

import copy
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .carddb import CardDatabase
from .commander import OpponentShuffle, initial_review_state
from .deck import DeckDefinition
from .draft import DraftRegistration
from .engine import CommanderEngine
from .model import GameConfig
from .record import database_fingerprint
from .rules.capabilities import CapabilityRegistry
from .semantics import SemanticRegistry
from .variant_setup import Card, FirstChoice, Profile, Seat, VariantSetup


def deck_rule_names(deck: DeckDefinition) -> tuple[str, ...]:
    return tuple(entry.name for entry in deck.entries if entry.board in {"mainboard", "commander", "companion"})


def deck_program_names(decks: Mapping[str, DeckDefinition]) -> tuple[tuple[str, ...], ...]:
    return tuple(deck_rule_names(deck) for deck in decks.values())


def assemble_submitted_deck_rules(
    card_db: CardDatabase,
    database_hash: str,
    deck_names: tuple[tuple[str, ...], ...],
    capabilities: CapabilityRegistry,
    review_profile: str,
    submitted_decks: tuple[Any, ...],
) -> SemanticRegistry | None:
    if len(submitted_decks) != len(deck_names):
        return None
    semantics = SemanticRegistry()
    packs = tuple((pack["path"], pack["hash"]) for pack in semantics.loaded_packs)
    capability_fingerprints = (capabilities.fingerprint, capabilities.evidence_fingerprint)
    for names, deck in zip(deck_names, submitted_decks, strict=True):
        if deck.deck_names != names or not deck.matches_runtime_inputs(
            card_db, database_hash, review_profile, capability_fingerprints, packs,
        ):
            return None
    if not semantics.install_prepared_oracle_programs(deck.oracle_programs for deck in submitted_decks):
        return None
    return semantics


@dataclass(frozen=True, slots=True)
class PreparedSessionRules:
    """An in-memory seed for a new session on the same rule and card inputs."""

    _card_db: CardDatabase
    _database_hash: str
    _deck_names: tuple[tuple[str, ...], ...]
    _review_profile: str
    _capability_fingerprints: tuple[str, str | None]
    _pack_fingerprints: tuple[tuple[str, str], ...]
    _semantics: SemanticRegistry

    def matches_runtime_inputs(
        self, card_db: CardDatabase, decks: Mapping[str, DeckDefinition], review_profile: str,
        capability_fingerprints: tuple[str, str | None],
    ) -> bool:
        return (
            self._card_db is card_db
            and self._database_hash == database_fingerprint(card_db)["metadata_hash"]
            and self._deck_names == deck_program_names(decks)
            and self._review_profile == review_profile
            and self._capability_fingerprints == capability_fingerprints
            and self._pack_fingerprints == SemanticRegistry.builtin_pack_fingerprints()
        )

    def _copy_for(
        self,
        card_db: CardDatabase,
        decks: Mapping[str, DeckDefinition],
        capabilities: CapabilityRegistry,
        review_profile: str,
    ) -> SemanticRegistry | None:
        if not self.matches_runtime_inputs(
            card_db, decks, review_profile, (capabilities.fingerprint, capabilities.evidence_fingerprint),
        ):
            return None
        return copy.deepcopy(self._semantics)


def prepare_planechase(
    prep_cls: type[Any],
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    seats: tuple[Seat, ...],
    *,
    seed: int,
    die: tuple[str, ...],
    decision: FirstChoice | None = None,
    communal_deck: tuple[Card, ...] = (),
    operations: tuple[OpponentShuffle, ...] = (),
    library_operations: tuple[OpponentShuffle, ...] = (),
    multiplayer: Any = None,
    semantics: Any = None,
) -> Any:
    if tuple(decks) != tuple(seat.name for seat in seats):
        raise ValueError("Deck and supplement seat orders must agree")
    if multiplayer is None:
        plan = VariantSetup.resolve(
            Profile.PLANECHASE, seats, seed, die=die, decision=decision,
            operations=operations, communal_deck=communal_deck,
        )
    else:
        from .rules.variant_spec import Variant, VariantSpec, resolve_setup

        if communal_deck or not (
            multiplayer is Variant.GRAND_MELEE
            or (type(multiplayer) is VariantSpec and multiplayer.variant is Variant.GRAND_MELEE)
        ):
            raise ValueError("Expected individual Grand Melee plane decks")
        plan = resolve_setup(
            Profile.PLANECHASE, seats, seed, die=die, decision=decision,
            operations=operations, multiplayer=multiplayer,
        )
        multiplayer = plan.multiplayer
        decks = {seat: decks[seat] for seat in multiplayer.seats}
    config = GameConfig(seed=seed, format_name="planechase", multiplayer=multiplayer)
    if multiplayer is not None:
        config.max_players = max(config.max_players, len(seats))
    state = initial_review_state(
        card_db, decks, decision=plan.decision, operations=library_operations,
        config=config, semantics=semantics,
    )
    return prep_cls(plan, state, bool(communal_deck))


def open_planechase_engine(
    prep_cls: type[Any],
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    seats: tuple[Seat, ...],
    *,
    printed: Any = None,
    compile_rules: Callable[..., SemanticRegistry],
    load_capabilities: Callable[[], CapabilityRegistry],
    **options: Any,
) -> CommanderEngine:
    if printed is not None:
        if not isinstance(printed, Mapping):
            raise ValueError("Expected a printed planar catalog")
        printed = dict(printed)
    if options.get("multiplayer") is not None:
        raise ValueError("Melee requires separate turn markers")
    with card_db.pinned_reads():
        semantics = compile_rules(
            card_db, deck_program_names(decks), load_capabilities(),
            GameConfig().review_profile,
        )
        setup = prep_cls.prepare(card_db, decks, seats, semantics=semantics, **options)

        class PlanarHost(CommanderEngine):
            def _priority_action_hints(self, seat: Any) -> Any:
                from .planar import PlanarTable

                return PlanarTable.with_offer(self, seat, super()._priority_action_hints(seat))

            def finish_planar_opening(self) -> Any:
                # Rollback may replace the state since preparation.
                return prep_cls(setup.plan, self.state, setup.communal).finish_opening(printed=printed)

        return PlanarHost._open_initialized_game(card_db, setup.state, semantics, "Planechase")


def finish_planechase_opening(prep: Any, *, printed: Any = None) -> Any:
    from .planar import PlanarSetup

    if prep.state.planar_table is not None or prep.melee_opening is not None:
        raise ValueError("Starting plane already set")
    if prep.state.config.multiplayer is not None:
        if printed is not None or prep.communal:
            raise ValueError("Unsupported Grand Melee supplement")
        opening = PlanarSetup.open_melee(prep.plan, prep.state)
        object.__setattr__(prep, "melee_opening", opening)
        return opening
    table = PlanarSetup.open_table(prep.plan, prep.state, printed=printed, communal=prep.communal)
    prep.state.planar_table = table
    return table


def prepare_archenemy(
    prep_cls: type[Any],
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    seats: tuple[Seat, ...],
    *,
    archenemy: str | None,
    seed: int,
    operations: tuple[OpponentShuffle, ...] = (),
    profile: Profile = Profile.ARCHENEMY_COMMANDER,
    semantics: Any = None,
) -> Any:
    if (type(profile) is not Profile or profile not in (
            Profile.ARCHENEMY_COMMANDER, Profile.ARCHENEMY, Profile.RUMBLE)
            or tuple(decks) != tuple(seat.name for seat in seats)):
        raise ValueError("Expected matching scheme profile and seat order")
    plan = VariantSetup.resolve(profile, seats, seed, archenemy=archenemy, operations=operations)
    config = GameConfig(
        seed=seed, format_name=profile.value, archenemy_seat=archenemy,
        starting_life=plan.life_pools[0][1],
    )
    state = initial_review_state(
        card_db, decks, config=config, decision=plan.decision, semantics=semantics,
    )
    from .schemes import SchemeEngine

    state._scheme_registration = plan.command
    SchemeEngine.validate_registration(state, plan)
    return prep_cls(plan, state)


def open_archenemy_engine(
    prep_cls: type[Any],
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    seats: tuple[Seat, ...],
    *,
    catalog: Any,
    compile_rules: Callable[..., SemanticRegistry],
    load_capabilities: Callable[[], CapabilityRegistry],
    **options: Any,
) -> Any:
    from .schemes import SchemeEngine

    with card_db.pinned_reads():
        semantics = compile_rules(
            card_db, deck_program_names(decks), load_capabilities(),
            GameConfig().review_profile,
        )
        setup = prep_cls.prepare(card_db, decks, seats, semantics=semantics, **options)
        return SchemeEngine._open_initialized_game(
            card_db, setup.commander, semantics, setup.plan.profile.value,
            plan=setup.plan, catalog=catalog,
        )


def prepare_conspiracy_draft_inputs(
    card_db: CardDatabase,
    draft: Any,
    builds: Any,
    *,
    sealed_rounds: Any = None,
    programs: Any = (),
    checkpoint: Any = None,
) -> tuple[dict[Any, Any], dict[str, tuple[int, ...]], DraftRegistration, Any, Any]:
    from .deck import MatchPool
    from .draft import DraftSession, Instruction

    if type(draft) is not DraftSession or draft.profile is not Profile.CONSPIRACY_DRAFT:
        raise ValueError("Expected a sealed Conspiracy draft")
    if sealed_rounds is None and (draft.instructions or programs != () or checkpoint is not None):
        raise ValueError("Expected sealed manifest for draft instructions")
    with card_db.pinned_reads():
        if sealed_rounds is not None:
            draft.validate_manifest(card_db, sealed_rounds, programs)
        if any(action not in (Instruction.REVEAL_COLOR, Instruction.REVEAL_PICK_NUMBER)
               for _, action in draft.instructions):
            raise ValueError("Use detached review for other draft effects")
        plan = draft.prepare_conspiracy(card_db, builds)
        if checkpoint is not None:
            draft._check_conspiracy(checkpoint, plan, builds, ())
        elif sealed_rounds is not None:
            checkpoint = draft._conspiracy_bytes(plan, builds, ())
        else:
            plan.seal(())
        groups: dict[Any, Any] = {}
        placements: dict[str, tuple[int, ...]] = {}
        products = (len(draft.rounds),) * len(draft.seats)
        for build, reserve, library in zip(builds, plan.reserves, plan.libraries, strict=True):
            main = set(build.main)
            indexes = {card.uid: i for i, card in enumerate(reserve)}
            placements[build.actor] = tuple(indexes[uid] for uid in build.selected)
            pool = MatchPool(
                "conspiracy",
                library + tuple(c.english_name for c in reserve),
                product_counts=products,
                added_basics=tuple(range(len(main), len(library))),
            )
            groups[(build.actor,)] = (pool, (tuple(range(len(library))),))
        registration = DraftRegistration.capture(draft, builds, plan, groups)
    return groups, placements, registration, checkpoint, plan
