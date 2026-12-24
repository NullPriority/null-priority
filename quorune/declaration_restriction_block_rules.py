from __future__ import annotations

from .declaration_fragments import (
    DeclarationKind,
    DeclarationObjectPredicate,
    DeclarationRestrictionScope,
    DeclarationRestrictionTemplate,
)


def _parse_block_evasion_tail(line: str, parser):
    parse_cls = parser.DeclarationRestrictionParse
    number = parser._number
    matching_filter = parser._matching_creature_filter
    nonmatching_filter = parser._nonmatching_creature_filter

    match = parser._SELF_BLOCKED_BY_MORE_THAN.fullmatch(line)
    if match:
        return parse_cls(
            True,
            DeclarationRestrictionTemplate(
                template_id="intrinsic-maximum-blockers-v1",
                declarations=("block",),
                scope="source_option",
                mode="maximum_option_uses",
                count=number(match.group("count")),
            ),
            declarations=("block",),
            scope="source_option",
        )
    match = parser._SELF_BLOCKED_EXCEPT_COUNT.fullmatch(line)
    if match:
        return parse_cls(
            True,
            DeclarationRestrictionTemplate(
                template_id="intrinsic-minimum-blockers-v1",
                declarations=("block",),
                scope="source_option",
                mode="minimum_option_uses",
                count=number(match.group("count")),
            ),
            declarations=("block",),
            scope="source_option",
        )
    match = parser._SELF_BLOCKED_BY_FILTER.fullmatch(line)
    if match:
        predicate = matching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="intrinsic-blocker-filter-evasion-v1",
                    declarations=("block",),
                    scope="source_option",
                    subject=predicate,
                ),
                declarations=("block",),
                scope="source_option",
            )
    match = parser._ATTACHED_BLOCKED_BY_FILTER.fullmatch(line)
    if match:
        predicate = matching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="attached-blocker-filter-evasion-v1",
                    declarations=("block",),
                    scope="attached_option",
                    subject=predicate,
                ),
                declarations=("block",),
                scope="attached_option",
            )
    match = parser._SELF_BLOCKED_EXCEPT_FILTER.fullmatch(line)
    if match:
        predicate = nonmatching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="intrinsic-allowed-blocker-filter-v1",
                    declarations=("block",),
                    scope="source_option",
                    subject=predicate,
                ),
                declarations=("block",),
                scope="source_option",
            )
    match = parser._ATTACHED_BLOCKED_EXCEPT_FILTER.fullmatch(line)
    if match:
        predicate = nonmatching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="attached-allowed-blocker-filter-v1",
                    declarations=("block",),
                    scope="attached_option",
                    subject=predicate,
                ),
                declarations=("block",),
                scope="attached_option",
            )
    return None


def _parse_block_prohibition_tail(line: str, parser):
    parse_cls = parser.DeclarationRestrictionParse
    matching_filter = parser._matching_creature_filter
    nonmatching_filter = parser._nonmatching_creature_filter
    colors = parser._COLORS

    match = parser._SELF_CAN_BLOCK_ONLY_KEYWORD.fullmatch(line)
    if match:
        return parse_cls(
            True,
            DeclarationRestrictionTemplate(
                template_id="intrinsic-block-only-keyword-v1",
                declarations=("block",),
                scope="self",
                opposing=DeclarationObjectPredicate(
                    keywords_none=(match.group("keyword").title(),)
                ),
            ),
            declarations=("block",),
            scope="self",
        )
    match = parser._ATTACHED_CAN_BLOCK_ONLY_FILTER.fullmatch(line)
    if match:
        predicate = nonmatching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="attached-block-only-filter-v1",
                    declarations=("block",),
                    scope="attached",
                    opposing=predicate,
                ),
                declarations=("block",),
                scope="attached",
            )
    match = parser._SELF_COLOR_BLOCK.fullmatch(line)
    if match:
        return parse_cls(
            True,
            DeclarationRestrictionTemplate(
                template_id="intrinsic-color-block-prohibition-v1",
                declarations=("block",),
                scope="self",
                opposing=DeclarationObjectPredicate(
                    colors_any=(colors[match.group("color")],)
                ),
            ),
            declarations=("block",),
            scope="self",
        )
    match = parser._SELF_BLOCK_FILTER.fullmatch(line)
    if match:
        predicate = matching_filter(match.group("filter"))
        if predicate is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="intrinsic-block-filter-prohibition-v1",
                    declarations=("block",),
                    scope="self",
                    opposing=predicate,
                ),
                declarations=("block",),
                scope="self",
            )
    match = parser._GLOBAL_CAN_BLOCK_ONLY_FILTER.fullmatch(line)
    if match and not match.group("subject").startswith(
        ("this creature", "enchanted creature")
    ):
        subject = matching_filter(match.group("subject"))
        opposing = nonmatching_filter(match.group("opposing"))
        if subject is not None and opposing is not None:
            return parse_cls(
                True,
                DeclarationRestrictionTemplate(
                    template_id="global-block-only-filter-v1",
                    declarations=("block",),
                    scope="global",
                    subject=subject,
                    opposing=opposing,
                ),
                declarations=("block",),
                scope="global",
            )
    match = parser._SUBTYPE_BLOCK.fullmatch(line)
    if match and match.group("blocker") != "creature":
        return parse_cls(
            True,
            DeclarationRestrictionTemplate(
                template_id="subtype-pair-block-prohibition-v1",
                declarations=("block",),
                scope="global",
                subject=DeclarationObjectPredicate(
                    subtypes_any=(match.group("blocker").title(),)
                ),
                opposing=DeclarationObjectPredicate(
                    subtypes_any=(match.group("attacker").title(),)
                ),
            ),
            declarations=("block",),
            scope="global",
        )
    return None


def parse_block_tail_declaration_restriction(line: str, parser):
    """Parse trailing static blocking and unresolved restriction families."""
    parsed = _parse_block_evasion_tail(line, parser)
    if parsed is not None:
        return parsed
    parsed = _parse_block_prohibition_tail(line, parser)
    if parsed is not None:
        return parsed
    parse_cls = parser.DeclarationRestrictionParse
    if parser._STATIC_RESTRICTION_PREFIX.match(line):
        declarations: list[DeclarationKind] = []
        if "attack" in line:
            declarations.append("attack")
        if "block" in line or "be blocked" in line:
            declarations.append("block")
        scope: DeclarationRestrictionScope = (
            "attached_option"
            if line.startswith("enchanted ") and "be blocked" in line
            else "source_option"
            if "be blocked" in line or line.endswith("block it.")
            else "self"
            if line.startswith("this creature")
            else "attached"
            if line.startswith("enchanted ")
            else "source_opponents"
            if line.startswith("goaded creatures your opponents")
            else "global"
        )
        return parse_cls(
            True,
            reason="static declaration restriction grammar is unresolved",
            declarations=tuple(dict.fromkeys(declarations)),
            scope=scope,
        )
    return parse_cls(False)
