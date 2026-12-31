"""Build immutable stack views for semantic choices."""

from ..rules.announced_ability_copies import active_copy_scope, copy_prohibited
from ..rules.opponent_library_shuffle import admitted_opponent_shuffle_scope
from ..rules.zoyowas_justice import admitted_owner_discover
from .context import ChoiceStackView


def project_choice_stack(host, source) -> tuple[ChoiceStackView, ...]:
    referenced=source.item() if source is not None else None
    items=tuple(i for i in host.state.stack if referenced is None or i.ref!=referenced.ref)+((referenced,) if referenced is not None else ())
    return tuple(
        ChoiceStackView(
            ref=item.ref,
            controller=item.controller,
            label=item.label,
            semantic_key=item.semantic_key,
            targets=tuple(item.targets),
            modes=tuple(item.modes),
            target_groups=dict(item.context.get("target_groups") or {}),
            target_snapshots=dict(item.context.get("target_snapshots") or {}),
            copy_source=source.to_dict() if source is not None and item.ref==referenced.ref else None,
            upkeep_player=item.context.get("player") if (item.context.get("event"), item.context.get("step")) == ("step.begin", "upkeep") else None,
            library_shuffle=admitted_opponent_shuffle_scope(host, item),
            owner_discover=admitted_owner_discover(host, item),
            kind=item.kind,
            x_value=item.x_value,
            copy_prohibited=protected,
            announced_copy_scope=active_copy_scope(host, item, protected=protected),
            resolving_graveyard_original=(
                item is not referenced and item.kind == "spell"
                and item.context.get("currently_resolving") is True
                and item.context.get("cast_origin") == "graveyard"
            ),
        )
        for item in items
        for protected in (copy_prohibited(host, item),)
    )
