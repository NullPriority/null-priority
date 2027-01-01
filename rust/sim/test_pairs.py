"""Synthetic traces only. Exercise the comparator independently of engine runs."""
import io
import json
import unittest

if __package__:
    from . import pairs
else:
    import pairs

OLD = "bounded-combinations-v6"
NEW = "bounded-combat-v7"


def schedule(policies, winners=None, count=1):
    """Winners are absolute seats, None means draw."""
    names = ["A", "A", "B", "C"]
    manifest = [dict(name=n, commander="commander", main=[dict(card="land", quantity=99)])
                for n in names]
    header = dict(type="benchmark", format=1, schedule="cyclic_seats_cross_first_v1",
                  catalog="demo", schema=6, profile="commander_review", provenance=dict(test=True),
                  sim_version="0.1.0", debug_assertions=False, manifest=manifest,
                  policies=policies, decks=names, start_seed=99, seed_count=count,
                  games=count * 16, budget=101, starting_life=40, load_ms=1,
                  replay_verified=False, scoring_trace=False)
    rows = [header]
    summary = dict(type="benchmark_summary", format=1, attempts=count * 16, terminal=0, budget=0,
                   faults=0, complete=True, all_decisions=0, draws=0, wins_by_input_slot=[0]*4)
    for i in range(count * 16):
        rotation = i % 16 // 4
        slots = list(range(4))
        slots = slots[rotation:] + slots[:rotation]
        win = (winners or {}).get(i)
        row = dict(type="benchmark_game", index=i, seed=99 + i // 16, first=i % 4,
                   input_slots=slots, decks=[names[k] for k in slots],
                   policies=[policies[k] for k in slots], budget=101, decisions=80, turns=12,
                   stop="terminal", outcome=None, error=None)
        if win == "fault":
            row.update(stop="fault", error="seat 2 failed")
            summary["faults"] += 1
            summary["complete"] = False
        elif win == "budget":
            row.update(stop="budget", decisions=101)
            summary["budget"] += 1
            summary["complete"] = False
        else:
            summary["terminal"] += 1
            if win is None:
                row.update(outcome="draw")
                summary["draws"] += 1
            else:
                row.update(outcome=dict(winner=win))
                summary["wins_by_input_slot"][slots[win]] += 1
        summary["all_decisions"] += row["decisions"]
        rows.append(row)
    rows.append(summary)
    return rows


def stream(rows):
    return io.StringIO("".join(json.dumps(row) + "\n" for row in rows))


class CompareTest(unittest.TestCase):
    def test_one_replacement_preserves_slot_identity_for_repeated_names(self):
        a = schedule([OLD]*4, {0: 0, 1: 1, 4: 0}, 2)
        b = schedule([NEW, OLD, OLD, OLD], {1: 0, 4: 3, 16: 0}, 2)
        b[0]["load_ms"] = 2
        result = pairs.compare(stream(a), stream(b))
        self.assertEqual(result["changed_slots"], [0])
        self.assertEqual(result["changed_winner_pairs"], 4)
        self.assertEqual(result["terminal_pairs"], 32)
        self.assertEqual(result["gained"], 3)
        self.assertEqual(result["lost"], 1)
        self.assertEqual(result["by_input_slot"][0]["candidate_wins"], 3)
        self.assertEqual(result["by_input_slot"][1]["left_wins"], 2)
        self.assertEqual([r["gained"] for r in result["seed_clusters"]], [2, 1])

    def test_crossover_correctly_attributes_both_sides(self):
        a = schedule([NEW, NEW, OLD, OLD], {0: 0, 1: 1, 2: 2})
        b = schedule([OLD, OLD, NEW, NEW], {0: 2, 1: 1, 2: 1})
        result = pairs.compare(stream(a), stream(b))
        self.assertEqual(result["changed_slot_comparisons"], 64)
        self.assertEqual(result["changed_winner_pairs"], 2)
        self.assertEqual((result["gained"], result["lost"]), (2, 2))
        self.assertEqual(result["by_input_slot"][1]["won_both"], 1)

    def test_partial_pair_does_not_turn_an_incomplete_run_into_a_loss(self):
        a = schedule([OLD]*4, {0: "fault", 1: 0})
        b = schedule([NEW, OLD, OLD, OLD], {0: 0, 1: "budget"})
        result = pairs.compare(stream(a), stream(b))
        self.assertEqual(result["terminal_pairs"], 14)
        self.assertEqual(result["incomplete_by_left_right_stop"],
                         {"fault/terminal": 1, "terminal/budget": 1})
        self.assertEqual(result["by_input_slot"][0]["baseline_wins"], 0)
        self.assertEqual(result["by_input_slot"][0]["candidate_wins"], 0)

    def test_mismatched_settings_malformed_rows_and_false_summaries(self):
        a = schedule([OLD]*4)
        for index, changes in [
            (0, dict(catalog="other")), (0, dict(debug_assertions=True)),
            (0, dict(provenance=dict(test=False))), (0, dict(budget=102)),
            (0, dict(manifest=[])), (0, dict(start_seed=101)),
            (1, dict(index=False)), (1, dict(seed=101)), (2, dict(first=0)),
            (3, dict(input_slots=[1, 0, 2, 3])), (1, dict(policies=[OLD]*4)),
            (2, dict(outcome=dict(winner=4))), (2, dict(stop="budget", outcome=None)),
            (-1, dict(terminal=15)), (-1, dict(wins_by_input_slot=[1, 1, 1, 1])),
        ]:
            b = schedule([NEW, OLD, OLD, OLD])
            b[index].update(changes)
            with self.subTest(index=index, changes=changes), self.assertRaises(ValueError):
                pairs.compare(stream(a), stream(b))

    def test_truncated_extra_duplicate_fields_or_unmatched_policies(self):
        a = schedule([OLD]*4)
        b = schedule([NEW, OLD, OLD, OLD])
        for bad in [stream(b[:-1]), stream(b + [b[-1]]), stream(a), stream(schedule([NEW]*4)),
                    io.StringIO('{"type":"benchmark","type":"benchmark"}')]:
            with self.assertRaises(ValueError):
                pairs.compare(stream(a), bad)

    def test_only_full_crossover_can_reverse_candidate_assignment(self):
        a = schedule([OLD]*4)
        b = schedule([NEW, OLD, OLD, OLD])
        with self.assertRaises(ValueError):
            pairs.compare(stream(a), stream(b), candidate=OLD)


if __name__ == "__main__":
    unittest.main()
