"""Review one private np-sim JSONL trial and optionally grade its decisions.

Run this after np-sim writes a complete command trial. Benchmark summaries,
faults, truncated traces and incomplete replay reports are rejected. The
checker verifies the recorded fields and trusts the simulator's replay flag.
It does not run a game. Keep traces, queues and worksheets off shared systems
and outside version control. They may combine several seats' private choices.

Review labels are deterministic within a roster. Use python aliases.py FILE.jsonl
for a seat or benchmark input-slot legend. Keep commands and original pack
registrations unchanged. Labels do not provide anonymity.

Default JSON reports grouped human grades and coverage. A positive shadow_gap
means an independent evaluator preferred a different offer. A policy fallback
means a higher ranked offer could not be selected. Neither proves a mistake.
In the private detail view, each heuristic score is for a single decision.
Combat details compare candidates in the same stage and slot only.

To review a trial, run these from this folder with the worktree interpreter.

    python review.py trial.jsonl --queue 10
    python review.py trial.jsonl --inspect 3
    python review.py trial.jsonl --export grades.csv
    python review.py trial.jsonl --grades grades.csv
    python review.py trial.jsonl --grades grades.csv --queue 10

Use zero-based decision and offer indices. Keep row identity columns intact.
The export refuses to overwrite an existing worksheet. You may sort or submit
a subset. Fill reviewer_grade with 0 (blunder), 1 (mistake), 2 (inaccuracy),
3 (sound), 4 (excellent), uncertain or blank. Only numeric grades enter the
human mean. Compare the chosen move against legally completable alternatives
using the actor's information at that time. Optionally set alternative to a
different offered index. This records reviewer intent, without assuming the
alternative can be completed. Use review_note for target, payment or combat
corrections on the same offer. Tag choices include opening, sequencing,
target, payment, combat, threat, timing, combo, continuation and other.
"""

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .aliases import deck_aliases
    from .trial import read_trial, require
else:
    from aliases import deck_aliases
    from trial import read_trial, require


TAGS = {
    "opening", "sequencing", "target", "payment", "combat", "threat",
    "timing", "combo", "continuation", "other",
}
GRADES = {"0", "1", "2", "3", "4", "uncertain"}


def cell(text):
    # External card names and user-generated labels are not formulas.
    value = str(text or "").strip()
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def project(header, r):
    chosen = r["chosen_index"]
    kinds, logits = r["offer_kinds"], r["shadow_logits"]
    best = max(logits)
    # A tie for the maximum is agreement even if an earlier offer also won.
    top = chosen if logits[chosen] == best else logits.index(best)
    row = dict(
        index=r["index"], turn=r["turn"], step=cell(r["step"]), actor=r["actor"],
        deck_alias=deck_aliases(header["decks"])[header["decks"][r["actor"]]],
        policy=header["policies"][r["actor"]], selected=kinds[chosen],
        chosen_index=chosen, offers=len(kinds), event_count=r["events"],
        top_shadow=kinds[top], top_shadow_index=top, shadow_gap=best - logits[chosen],
        nonconcede_offers=sum(kind != "Concede" for kind in kinds),
        choice_slots=len(r["command"]["selection"]["choices"]),
    )
    if header["format"] == 2:
        trace = r["policy_trace"]
        candidates = trace["offers"]
        winner = candidates[chosen]
        # Untried offers might lack a legal payment or choice completion.
        # Exclude them from any claim of a proven better move.
        pending = [o["score"] for o in candidates if o["status"] == "untried"]
        row.update(
            policy_rank=winner["rank"], policy_score=winner["score"],
            policy_reason=cell(winner["reason"]),
            margin_to_next_untried=winner["score"] - max(pending) if pending else None,
            policy_excluded=sum(o["status"] == "excluded" for o in candidates),
            quote_calls=trace["quote_calls"], shadow_top_status=candidates[top]["status"],
            subdecision_rows=len(trace["details"]),
        )
    return row


def export(trial, path):
    require(trial.rows, "trial has no decisions to grade")
    names = ["trace_sha256", *trial.rows[0], "reviewer_grade", "tag", "alternative", "review_note"]
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=names)
        writer.writeheader()
        for row in trial.rows:
            writer.writerow(dict(trace_sha256=trial.digest, **row))


def load_grades(trial, path):
    """Bind labels to exact input bytes and an immutable decision, even after sorting."""
    grades = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        required = {"trace_sha256", "index", "actor", "chosen_index", "policy",
                    "selected", "reviewer_grade", "tag", "alternative"}
        require(len(set(fields)) == len(fields) and required <= set(fields), "invalid CSV columns")
        for row in reader:
            require(None not in row and None not in row.values(), "malformed CSV")
            require(row["trace_sha256"] == trial.digest, "grades belong to a different trace")
            require(row["index"].isdecimal(), "invalid review index")
            i = int(row["index"])
            require(0 <= i < len(trial.rows) and i not in grades, "unknown or duplicate review")
            original = trial.rows[i]
            # Previously exported sheets have no deck_alias column.
            if "deck_alias" in row:
                require(row["deck_alias"] == original["deck_alias"], f"decision {i} deck changed")
            require(all(row[k] == str(original[k])
                        for k in ("actor", "chosen_index", "policy", "selected")),
                    f"decision {i} changed")
            grade = row["reviewer_grade"].strip()
            tag, alternative = row["tag"].strip(), row["alternative"].strip()
            require(not grade or grade in GRADES, f"decision {i} has an invalid grade")
            require(not tag or (grade and tag in TAGS), f"decision {i} has an invalid tag")
            if alternative:
                require(grade and alternative.isdecimal()
                        and int(alternative) in range(original["offers"])
                        and int(alternative) != original["chosen_index"],
                        f"decision {i} needs a different issued index")
            grades[i] = (grade, tag)
    return grades


def metrics(rows, grades):
    reviewed = [grades.get(r["index"], ("", "")) for r in rows]
    numeric = [int(grade) for grade, _ in reviewed if grade.isdigit()]
    disagreements = [r for r in rows if r["shadow_gap"] > 0]
    summary = dict(
        decisions=len(rows),
        multiple_nonconcede=sum(r["nonconcede_offers"] > 1 for r in rows),
        with_slot_choices=sum(r["choice_slots"] > 0 for r in rows),
        shadow_disagreements=len(disagreements),
        human_graded=len(numeric),
        human_uncertain=sum(g == "uncertain" for g, _ in reviewed),
        human_unreviewed=sum(not g for g, _ in reviewed),
        human_mean_0_to_4=round(sum(numeric) / len(numeric), 3) if numeric else None,
        human_mistakes=sum(g <= 1 for g in numeric),
        review_tags=dict(Counter(tag for _, tag in reviewed if tag)),
    )
    if rows and "policy_rank" in rows[0]:
        summary.update(
            policy_fallbacks=sum(r["policy_rank"] > 0 for r in rows),
            tied_with_next_untried=sum(r["margin_to_next_untried"] == 0 for r in rows),
            shadow_disagreement_status=dict(Counter(r["shadow_top_status"] for r in disagreements)),
        )
    return summary


def summarize(trial, grades):
    def groups(key):
        grouped = defaultdict(list)
        for row in trial.rows:
            grouped[row[key]].append(row)
        return {k: metrics(v, grades) for k, v in sorted(grouped.items())}

    return dict(
        format=trial.header["format"], seats=len(trial.header["policies"]),
        stop=trial.result["stop"], simulator_reported_replay=True,
        issued_offer_ids_checked=trial.header["format"] == 2,
        coach=trial.header["evaluation"], total=metrics(trial.rows, grades),
        by_policy=groups("policy"), by_action=groups("selected"),
        by_deck=groups("deck_alias"),
    )


def queue(rows, grades, limit):
    """Take one case per policy, action and signal before repeating a group."""
    require(1 <= limit <= 1000, "queue size must be 1 through 1000")
    buckets = defaultdict(list)
    for row in rows:
        if grades.get(row["index"], ("", ""))[0]:
            continue
        flags = []
        if row.get("policy_rank", 0) > 0:
            flags.append("higher_rank_unselectable")
        if row.get("subdecision_rows", 0):
            flags.append("scored_subdecision")
        if row["shadow_gap"] > 0:
            flags.append("shadow_disagreement")
        if row.get("margin_to_next_untried") == 0:
            flags.append("policy_tie")
        if row["choice_slots"]:
            flags.append("slot_choice")
        if not flags and row["nonconcede_offers"] > 1:
            flags.append("comparison")
        if flags:
            buckets[row["policy"], row["selected"], flags[0]].append((flags, row))

    def priority(item):
        flags, row = item
        return -len(flags), -row["shadow_gap"], row["index"]

    ordered = []
    for group in buckets.values():
        for depth, item in enumerate(sorted(group, key=priority)):
            ordered.append((depth, priority(item), item))
    return [dict(flags=flags, **row) for _, _, (flags, row) in sorted(ordered)[:limit]]


def inspect(trial):
    """Join all first-person review evidence in issued order, preserving the exact choice."""
    r = trial.inspection
    trace = r.get("policy_trace", {})
    context = r.get("review", {})
    shadow = r.get("shadow", {})
    offers = []
    for i, kind in enumerate(r["offer_kinds"]):
        offer = dict(index=i, kind=kind, chosen=i == r["chosen_index"],
                     shadow_logit=r["shadow_logits"][i])
        if trace:
            offer.update(offer_id=r["offer_ids"][i], heuristic=trace["offers"][i],
                         shadow_terms=shadow["offers"][i]["terms"])
        if context:
            offer["actor_view"] = context["offers"][i]
        offers.append(offer)
    return dict(
        privacy="private_actor_decision", decision=trial.rows[r["index"]], offers=offers,
        actor_view={k: v for k, v in context.items() if k != "offers"},
        chosen_selection=r["command"]["selection"], subdecisions=trace.get("details"),
        shadow_values_actor_first=r["shadow_values_actor_first"],
        seat_evidence=shadow.get("seats"),
    )


def main(argv=None):
    cli = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    cli.add_argument("trace", type=Path)
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--export", type=Path, help="New private reviewer worksheet (CSV)")
    group.add_argument("--queue", type=int, metavar="N", help="Private list of ungraded decisions")
    cli.add_argument("--grades", type=Path, help="Graded worksheet from this exact trial")
    group.add_argument("--inspect", type=int, help="Private actor detail for one zero-based index")
    args = cli.parse_args(argv)
    if args.grades and (args.export or args.inspect is not None):
        cli.error("--grades accepts a summary or --queue")
    try:
        trial = read_trial(args.trace, project, args.inspect)
        if args.export:
            export(trial, args.export)
        grades = load_grades(trial, args.grades) if args.grades else {}
        if args.inspect is not None:
            report = inspect(trial)
        elif args.queue is not None:
            report = queue(trial.rows, grades, args.queue)
        else:
            report = summarize(trial, grades)
        print(json.dumps(report, allow_nan=False, indent=2))
    except (OSError, ValueError, csv.Error) as error:
        print(f"review failed ({error})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
