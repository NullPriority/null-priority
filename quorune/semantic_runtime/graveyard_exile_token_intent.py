"""Keep the immutable token recipe with the announced graveyard target."""

from dataclasses import dataclass

from ..graveyard_exile_token_model import GraveyardExileCopyTokenSpec, GraveyardExileTokenSpec
from .zone_move_intent import ExilePublicGraveyardCardIntent


@dataclass(frozen=True, slots=True)
class GraveyardExileTokenIntent(ExilePublicGraveyardCardIntent):
    result: GraveyardExileTokenSpec | GraveyardExileCopyTokenSpec | None = None
    stack_ref: str | None = None
    announced_refs: tuple[str, ...] | None = None
    create_from_receipt: bool = False

    def __post_init__(self) -> None:
        ExilePublicGraveyardCardIntent.__post_init__(self)
        if any(type(value) is not str for value in (self.actor, self.object_ref, self.reason)):
            raise ValueError('Graveyard exile token identities and reason must be strings')
        if not isinstance(self.result, (GraveyardExileTokenSpec, GraveyardExileCopyTokenSpec)):
            raise ValueError('Graveyard exile token requires a closed result recipe')
        if type(self.create_from_receipt) is not bool:
            raise ValueError("Graveyard copy stage must be explicit")
        if isinstance(self.result, GraveyardExileCopyTokenSpec) and self.result.announced_set:
            refs = self.announced_refs
            if (type(self.stack_ref) is not str or self.object_ref != self.stack_ref
                    or type(refs) is not tuple or any(type(ref) is not str or not ref for ref in refs)
                    or len(set(refs)) != len(refs) or self.linked_source is not None or self.linked_pair is not None):
                raise ValueError("Graveyard copy set requires one stack source and distinct targets")
        elif self.stack_ref is not None or self.announced_refs is not None or self.create_from_receipt:
            raise ValueError("Single-card graveyard recipes cannot consume a copy set")
