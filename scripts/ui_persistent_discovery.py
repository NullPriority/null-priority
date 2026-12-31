"""Index principal-scoped snapshot keys, reviewed readers and unresolved display work.

Only literal projected fields and explicit helper joins are in scope. Generic JSON
access, translation layers and names in prose do not establish a visible reader.
No card, credential, record, event detail or private player value enters this report.
"""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PROJECTION = "quorune/projection.py"
OBJECTS = "quorune/projection_objects.py"
INSPECTION = "quorune/card_inspection_projection.py"
DESIGNATIONS = "quorune/semantic_runtime/player_designation_projection.py"

# Function -> output variables. The empty name represents a direct dictionary return.
OWNERS = {
    PROJECTION: {
        "_snapshot": {"summary": "player", "combat": "combat", "snapshot": "state"},
        "_turn_snapshot": {"": "turn"},
        "_hand_summary": {"": "player"},
        "_stack_snapshot": {"row": "stack"},
        "_emblem_display": {"result": "card"},
    },
    OBJECTS: {
        "project_object": {"obj": "card", "": "card"},
        "_populate_visible_object": {"obj": "card"},
        "_populate_face_down_object": {"obj": "card"},
        "_populate_object_counters_and_relations": {"obj": "card"},
    },
    INSPECTION: {
        "_add_activation_rows": {"obj": "card"},
        "_add_printed_sides": {"obj": "card"},
        "_project_permanent_designations": {"obj": "card"},
        "_add_battlefield_details": {"obj": "card"},
    },
    DESIGNATIONS: {"public_player_designations": {"result": "player"}},
}

# Group by projected scope, never by globally matching field names. "cmd", for
# example, represents a zone on a player and a designation on a card.
FAMILIES = {
    "F34": "game.monarch game.initiative game.day_night player.citys_blessing player.enduring_story card.goad",
    "F35": "player.mana player.mana_detail player.restricted_mana player.energy player.poison player.counters "
           "player.lands player.life card.ctr card.dmg card.damage_sources card.regen card.temp_pt",
    "F36": "player.cmd_dmg player.cmd card.cmd card.cmd_tax card.cmd_id",
    "F37": "player.dungeon_journey player.dungeon_room_v1",
    "F38": "card.prepared card.solved card.monstrous card.suspected card.renowned card.harnessed card.saddled "
           "card.class_level card.saddle_payments_this_turn card.room_doors card.activation_rows card.incarnation "
           "card.chosen_name card.chosen_number card.chosen_faction card.tap card.summoning_sick card.display_v1",
    "F39": "card.face card.flip card.printed_sides card.printed_side_indices card.colors card.k card.t card.m "
           "card.p card.q card.o card.n card.cid card.id card.printing card.tok card.kind",
    "F40": "card.at card.linked_exile card.paired_with card.component_printed_sides card.ctl card.owner "
           "card.protect player.exile_piles",
    "F41": "player.hand player.known_hand player.hand_n player.known_top player.public_top player.lib_n "
           "card.fd card.fd_base card.fd_method card.fd_entry_order card.fd_cast_order card.fd_attacked_last_turn "
           "card.held_during card.reveal_deferred card.owner_visible_slot card.characteristics",
    "F42": "card.foretold card.foretell_order card.foretell_cost card.unearthed state.action_explanations "
           "state.assist_cast stack.fetch_search stack.source_priority_yield",
    "F43": "player.sticker_sheets player.companion player.left card.stickers card.printed_markers",
    "F44": "game.over game.winner game.id player.in player.turns_begun player.bf player.gy player.ex "
           "turn.seq turn.active turn.number turn.phase turn.step turn.priority turn.passes turn.graveyard_activity "
           "turn.next_player turn.fast_empty_priority turn.extra_q card.phased_out state.rev state.event state.game "
           "state.turn state.players state.stack state.combat",
    "F28": "combat.atk combat.bands card.atk",
    "F29": "combat.blk",
    "F30": "combat.damage_step combat.first_strike_step",
    "F33": "stack.id stack.kind stack.ctl stack.label stack.targets stack.from stack.graveyard_interaction "
           "stack.modes stack.x stack.trace stack.counter_shares stack.damage_shares",
}

# Reviewed access points are still source evidence only. The same-named
# companion inspection map and CSS bands class must never count as readers.
READERS = {
    "TableFacts.tsx": "combat.bands player.left player.companion player.sticker_sheets player.exile_piles state.assist_cast game.monarch game.initiative game.day_night player.citys_blessing player.enduring_story "
                      "player.dungeon_journey player.dungeon_room_v1",
    "CardDesignations.tsx": "card.cmd_id card.component_printed_sides card.printed_sides card.printed_side_indices "
                            "card.fd_cast_order card.fd_entry_order card.foretell_order card.held_during "
                            "card.reveal_deferred card.owner_visible_slot card.fd_method card.fd_base card.fd_attacked_last_turn card.saddle_payments_this_turn "
                            "card.stickers card.printed_markers card.room_doors card.paired_with card.chosen_name card.chosen_number card.chosen_faction card.solved card.monstrous "
                            "card.suspected card.renowned card.harnessed card.saddled card.goad card.unearthed "
                            "card.foretell_cost card.regen card.prepared card.class_level",
    "GameSessionHost.tsx": "state.action_explanations state.game state.turn state.players state.stack state.combat "
                           "turn.passes turn.seq turn.active turn.number turn.phase turn.step turn.priority player.hand "
                           "player.known_hand player.bf player.cmd player.turns_begun combat.damage_step "
                           "combat.first_strike_step stack.trace stack.targets",
    "tabletop/scene/selectSceneSeats.ts": "player.counters player.energy player.poison player.mana player.mana_detail "
                                         "player.life player.cmd_dmg player.cmd player.gy player.ex player.hand_n "
                                         "player.lib_n player.known_hand player.known_top card.cmd_tax",
    "PlayerBoard.tsx": "player.lands player.cmd_dmg player.counters player.poison player.energy player.mana "
                       "player.mana_detail player.bf player.in card.cmd card.at card.atk",
    "TableZones.tsx": "player.known_hand player.known_top player.hand_n player.lib_n card.foretold card.fd",
    "tabletop/LibraryWitness.tsx": "player.known_top player.public_top",
    "CardSurface.tsx": "card.id card.cid card.tok card.face card.n card.o card.k card.t card.p card.q card.m "
                       "card.flip card.printing card.ctr card.dmg card.temp_pt card.damage_sources card.prepared "
                       "card.summoning_sick card.cmd_tax card.tap card.phased_out card.fd card.kind card.foretold "
                       "stack.counter_shares stack.damage_shares",
    "CardConditions.tsx": "card.display_v1",
    "table/inspection/LiveInspectionUpdate.tsx": "card.owner card.ctl card.at",
    "tabletop/motion/landingWeight.ts": "card.colors",
    "combatPresentation.ts": "combat.atk combat.blk",
    "StackPanel.tsx": "stack.id stack.label stack.kind stack.ctl stack.targets stack.trace stack.modes stack.x",
    "tabletop/seatDeparture.ts": "game.id",
    "tabletop/AbilitySummary.tsx": "card.class_level",
    "CombatAssignment.tsx": "card.protect",
    "table/inspection/relatedCards.ts": "card.linked_exile",
    "table/inspection/usePermanentViewer.ts": "card.incarnation",
    "table/responseIntent.ts": "card.activation_rows",
    "table/inspection/InlineActivation.tsx": "card.activation_rows",
    "table/session/tableStream.ts": "state.event",
    "loopShortcuts.ts": "turn.extra_q",
    "useTablePriority.ts": "turn.graveyard_activity turn.next_player turn.fast_empty_priority stack.graveyard_interaction "
                           "stack.from stack.fetch_search stack.source_priority_yield combat.atk",
}

# Keep direct field discovery separate from reviewed alternative contracts.
# A matching name elsewhere must never promote the raw field to a visible read.
ALTERNATES = {
    "card.characteristics": ("redacted", "quorune/drawing/coordinator.py", '"characteristics": {}',
                             "The held draw deliberately has no characteristics. Show only its hold status."),
    "game.over": ("lifecycle", "web/src/table/session/SessionBanners.tsx", 'lifecycle?.status === "complete"',
                  "The completion banner follows the released lifecycle."),
    "game.winner": ("lifecycle", "web/src/tabletop/MatchResult.tsx", "const { winner, draw, seat } = lifecycle",
                    "The lifecycle distinguishes a draw from a winning seat."),
    "state.rev": ("transport", "web/src/protocol.ts", "viewRevision: packet.view_revision",
                  "The browser uses the authorized packet revision."),
    "player.restricted_mana": ("public_label", "web/src/seatManaPoolModel.ts", "lot.restriction_label",
                               "Only the public mana lot label is displayed. Raw restrictions remain internal."),
}


def alternative_reader(root, key):
    if key not in ALTERNATES:
        return None
    kind, path, fragment, explanation = ALTERNATES[key]
    source = root / path
    if not source.is_file():
        return None
    for number, line in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
        if fragment in line and not line.lstrip().startswith(("//", "#")):
            return {"kind": kind, "source": f"{path}:{number}", "scope": explanation}
    return None


LIMITS = {
    "player.known_hand": "Only projected public, team or disclosed cards. Never infer the remaining hand.",
    "player.hand": "Private hand scope follows the projector's principal and controlled seat checks.",
    "player.known_top": "At most five authorized cards. Only public_top indicates continuing public reveal.",
    "player.exile_piles": "Display only projected pile information and authorized member identities.",
    "player.companion": "Public outside-game role subject to visibility. Separate from the detached companion view.",
    "player.restricted_mana": "Use public mana_detail restriction labels. Do not expose raw restriction structures.",
    "player.cmd_dmg": "Damage by commander identity. Do not merge equal names or infer owner for legacy rows.",
    "player.dungeon_journey": "Use active.room dungeon and index together with incarnation and completion counts.",
    "card.cmd_tax": "Only present in the command zone when nonzero. Never add tax to printed cost.",
    "card.activation_rows": "Controller-only planning hints. A command still needs an issued action.",
    "card.incarnation": "Identity for control and inspection. Not player-facing text.",
    "card.fd_method": "Public method on eligible battlefield or stack cards only. Do not reveal the hidden face.",
    "card.fd_base": "Use only the listed public characteristics, not hidden rules text or definitions.",
    "card.fd": "A concealed card must not gain artwork or name through definitions or related-card lookup.",
    "card.foretell_cost": "Only show the authorized lifecycle cost, never derive it from hidden identity.",
    "card.linked_exile": "Only public linked references. Do not resolve them against unprojected zones.",
    "state.action_explanations": "Own-seat explanations only. They confer no action authority.",
    "card.characteristics": "Empty reserved mask on a held draw. No card text or identity may be derived from it.",
    "card.cmd_id": "Stable designation for matching damage. Display the projected owner, not an internal key.",
    "turn.passes": "Seat sequence since the last action. Never infer a pending capability or phase advance.",
    "game.winner": "MatchResult consumes the separate lifecycle winner. No direct snapshot reader established.",
    "game.over": "The session uses lifecycle status. The projected game flag is distinct.",
    "state.rev": "Packet viewRevision is a separate protocol field. Do not derive command authority from this key.",
    "card.colors": "Used in landing motion. This alone does not establish a readable text display.",
    "combat.bands": "Band members resolve only against the current projected battlefield. Concealed members do not reveal names.",
    "player.left": "Only publicly known outside cards after departure. Do not disclose the private outside zone.",
    "turn.extra_q": "Loop comparison consumes the queue. A visible turn preview needs separate evidence.",
    "stack.fetch_search": "Issued to the controller only.",
}


def projected_fields(source, methods, constants=None):
    """Yield (scope.key, line, owner) and an explicit marker for nonliteral writes."""
    constants = constants or {}
    tree = ast.parse(source)

    def emit(scope, key, line):
        if isinstance(key, ast.Constant) and isinstance(key.value, str):
            field = key.value
        elif isinstance(key, ast.Name) and key.id in constants:
            field = constants[key.id]
        else:
            field = "*"
        return f"{scope}.{field}", line, method.name

    def dictionary(scope, value):
        if isinstance(value, ast.Dict):
            for key, item in zip(value.keys, value.values):
                if key is None:
                    yield from dictionary(scope, item)
                else:
                    field = emit(scope, key, key.lineno)
                    yield field
                    if field[0] == "state.game":
                        yield from dictionary("game", item)
        elif isinstance(value, ast.IfExp):
            yield from dictionary(scope, value.body)
            yield from dictionary(scope, value.orelse)
        else:
            yield emit(scope, None, value.lineno)

    for method in ast.walk(tree):
        if not isinstance(method, ast.FunctionDef) or method.name not in methods:
            continue
        names = methods[method.name]
        for node in ast.walk(method):
            if isinstance(node, ast.Return) and "" in names and isinstance(node.value, (ast.Dict, ast.IfExp)):
                yield from dictionary(names[""], node.value)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in names and node.value is not None:
                        yield from dictionary(names[target.id], node.value)
                    if isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id in names:
                        yield emit(names[target.value.id], target.slice, node.lineno)
            elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                  and node.func.attr == "update" and isinstance(node.func.value, ast.Name)
                  and node.func.value.id in names):
                scope = names[node.func.value.id]
                for arg in node.args:
                    yield from dictionary(scope, arg)
                for keyword in node.keywords:
                    yield emit(scope, ast.Constant(keyword.arg), node.lineno)


def browser_index(root):
    """Direct and literal-indexed reads. Retain paths separately from reviewed mappings."""
    result = defaultdict(dict)
    pattern = re.compile(r"""\.(\w+)\b|\[\s*["'](\w+)["']\s*\]""")
    web = root / "web/src"
    for file in sorted(web.rglob("*.ts*")):
        if file.suffix not in {".ts", ".tsx"} or {"dev", "generated", "tutorials"} & set(file.parts):
            continue
        path = file.relative_to(web).as_posix()
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("//", "*", "/*", "import ")):
                continue
            for match in pattern.finditer(line):
                result[match[1] or match[2]].setdefault(path, number)
    return result


def report(root=ROOT):
    root = Path(root)
    family = {field: key for key, fields in FAMILIES.items() for field in fields.split()}
    mapped = defaultdict(set)
    for path, fields in READERS.items():
        for field in fields.split():
            mapped[field].add(path)
    model = ast.parse((root / "quorune/model.py").read_text(encoding="utf-8"))
    constants = {node.targets[0].id: node.value.value for node in model.body
                 if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                 and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)}
    sources = defaultdict(list)
    dynamic = []
    for path, methods in OWNERS.items():
        for key, line, symbol in projected_fields((root / path).read_text(encoding="utf-8"), methods, constants):
            site = f"{path}#{symbol}:{line}"
            if key.endswith(".*"):
                dynamic.append(site)
            else:
                sources[key].append(site)
    shares = "quorune/announced_counter_allocation.py"
    share_source = (root / shares).read_text(encoding="utf-8")
    for key, line, symbol in projected_fields(share_source,
                                              {"public_target_allocation_shares": {"result": "stack"}}):
        if key.endswith(".*"):
            dynamic.append(f"{shares}#{symbol}:{line}")
    for name in ("counter_shares", "damage_shares"):
        if f'"{name}"' in share_source:
            sources[f"stack.{name}"].append(f"{shares}#public_target_allocation_shares")

    index = browser_index(root)
    reader_sources = {path: (root / "web/src" / path).read_text(encoding="utf-8").splitlines()
                      for path in READERS if (root / "web/src" / path).is_file()}

    def anchor(path, key, fallback):
        # Prefer a scoped read over an earlier, homonymous property (e.g. chapter.active).
        scope, name = key.split(".")
        receiver = {"stack": "(?:row|object|item)", "player": "(?:player|row)"}.get(scope, scope)
        pattern = re.compile(rf"\b{receiver}\??\.{name}\b")
        number = next((n for n, line in enumerate(reader_sources[path], 1) if pattern.search(line)), fallback)
        return f"web/src/{path}:{number}"

    fields = {}
    for key, owners in sorted(sources.items()):
        hits = index[key.split(".")[1]]
        readers = sorted(set(hits) & mapped[key])
        status = "source_found" if readers else "unclassified" if hits or key not in family else "missing_reader"
        fields[key] = {
            "family": family.get(key), "status": status, "producers": sorted(set(owners)),
            "readers": [anchor(path, key, hits[path]) for path in readers],
            "candidate_files": len(hits), "limits": LIMITS.get(key),
            "alternative": alternative_reader(root, key) if not readers else None,
        }
    return {
        "fields": fields, "counts": dict(Counter(row["status"] for row in fields.values())),
        "unclassified": [key for key, row in fields.items() if row["status"] == "unclassified"],
        "missing_reader": [key for key, row in fields.items() if row["status"] == "missing_reader"],
        "needs_reader_review": [key for key, row in fields.items()
                                if not row["readers"] and not row["alternative"]],
        "dynamic_sources": sorted(set(dynamic)),
        "notes": [
            "Literal snapshot keys plus reviewed helper joins. Nested display payloads are not expanded.",
            "Only source evidence. A direct access can feed logic without presenting text to a user.",
            "Missing reader means no direct member or bracket access observed. Dynamic access needs review.",
            "Same-name hits outside reviewed files stay unclassified. No status grants visibility or command authority.",
        ],
    }
