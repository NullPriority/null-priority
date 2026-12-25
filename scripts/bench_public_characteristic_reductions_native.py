#!/usr/bin/env python3
"""3-arm benchmark & independent parity suite for Rust Pilot #3
(pilot_3_public_characteristic_reductions in python_power_aggregate.rs).

Arms:
  Arm A (pure Python): object_matches_query + Python reductions / max / Counter
  Arm B (previous hybrid): existing query_objects + Python packing + legacy native helpers
  Arm C (Pilot #3 zero-clone Rust): single PyTuple/PyList + intern! direct crossing

Sweeps N in {1, 8, 16, 32, 64, 128, 256} with separate tracemalloc pass.
GO gate: >= 1.5x at N >= 16, >= 1.25x at N = 8, strictly lower tracemalloc bytes/call at N >= 8.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gc
import json
import math
from pathlib import Path
import statistics
import sys
import time
import tracemalloc
from typing import Any, Callable

PLAYERS = ("A", "B", "C", "D")
ACTIVE_SEATS = ("A", "B", "C")
PLAYER_STATES = (("A", True), ("B", True), ("C", True), ("D", False))

STAT_POWER = 0
STAT_TOUGHNESS = 1
STAT_MANA_VALUE = 2

REDUCE_SUM = 0
REDUCE_DISTINCT_COUNT = 1
REDUCE_MAXIMUM = 2
REDUCE_COUNT_AT_LEAST = 3

CMP_LESS_THAN_OWN = 0
CMP_GREATER_THAN_OWN = 1


def _configure_imports(repo: str, native_dir: str, *, allow_candidate_abi: bool) -> Any:
    nd = str(Path(native_dir).resolve())
    rp = str(Path(repo).resolve())
    if rp not in sys.path:
        sys.path.insert(0, rp)
    if nd not in sys.path:
        sys.path.insert(0, nd)
    import _quorune_rules_native as native_mod  # type: ignore

    if allow_candidate_abi and getattr(native_mod, "PUBLIC_POWER_TOTALS_ABI", None) == 3:
        # Load quorune.native_rules with candidate ABI 3 accepted only inside this benchmark process.
        nr_path = Path(rp) / "quorune" / "native_rules.py"
        src = nr_path.read_text(encoding="utf-8")
        if '"PUBLIC_POWER_TOTALS_ABI": 2' in src:
            import types
            mod = types.ModuleType("quorune.native_rules")
            mod.__file__ = str(nr_path)
            mod.__package__ = "quorune"
            exec(compile(src.replace('"PUBLIC_POWER_TOTALS_ABI": 2', '"PUBLIC_POWER_TOTALS_ABI": 3'), str(nr_path), "exec"), mod.__dict__)
            sys.modules["quorune.native_rules"] = mod
    return native_mod


def _stats_ns(samples_ns: list[int]) -> dict[str, float]:
    ordered = sorted(samples_ns)
    n = len(ordered)
    med = statistics.median(ordered)
    p95 = ordered[min(n - 1, max(0, math.ceil(0.95 * n) - 1))]
    q1 = ordered[(n - 1) // 4]
    q3 = ordered[((n - 1) * 3) // 4]
    iqr = q3 - q1
    return {
        "median_us": med / 1000.0,
        "p95_us": p95 / 1000.0,
        "min_us": ordered[0] / 1000.0,
        "iqr_pct": ((iqr / med) * 100.0) if med > 0 else 0.0,
    }


def _time_fn(fn: Callable[[], Any], *, warmup: int, runs: int, iters: int) -> dict[str, float]:
    for _ in range(warmup):
        fn()
    samples: list[int] = []
    for _ in range(runs):
        gc.collect()
        gc.disable()
        try:
            t0 = time.perf_counter_ns()
            for _ in range(iters):
                fn()
            samples.append((time.perf_counter_ns() - t0) // iters)
        finally:
            gc.enable()
    return _stats_ns(samples)


def _alloc_bytes(fn: Callable[[], Any], *, iters: int) -> float:
    for _ in range(10):
        fn()
    gc.collect()
    tracemalloc.start()
    try:
        b0, _ = tracemalloc.get_traced_memory()
        sink = [fn() for _ in range(iters)]
        _, peak = tracemalloc.get_traced_memory()
        del sink
    finally:
        tracemalloc.stop()
    return max(0.0, (peak - b0) / max(1, iters))


def _build_rows(n: int) -> tuple[Any, ...]:
    from quorune.object_query import ObjectQueryResult

    rows: list[ObjectQueryResult] = []
    for i in range(n):
        owner = PLAYERS[i % 4]
        controller = PLAYERS[(i + (1 if i % 11 == 0 else 0)) % 4]
        bucket = i % 20
        if bucket < 8:
            # ~40% creatures (signed/negative/zero/large power & toughness, some phased_out)
            phased = (i % 19 == 5)
            power = (-5 if i % 13 == 0 else (0 if i % 7 == 0 else ((i % 7) + 1)))
            if phased:
                power = 99
            rows.append(ObjectQueryResult(
                object_id=f"obj-{i}",
                ref=f"ref-{i}",
                printed_name=f"Creature {i}",
                owner=owner,
                controller=controller,
                zone="battlefield",
                types=("creature",),
                colors=(("W",) if i % 2 == 0 else ("G", "U")),
                mana_value=float((i % 6) + 1),
                effective_power=power,
                effective_toughness=(i % 6) + 1,
                phased_out=phased,
                face_down=(i % 17 == 0),
                known_to_actor=(i % 17 != 0),
                logical_object_id=f"log-{i}",
            ))
        elif bucket < 15:
            # ~35% lands (some tapped)
            rows.append(ObjectQueryResult(
                object_id=f"obj-{i}",
                ref=f"ref-{i}",
                printed_name=f"Land {i}",
                owner=owner,
                controller=controller,
                zone="battlefield",
                types=("land",),
                colors=(),
                mana_value=0.0,
                tapped=(i % 3 == 0),
                phased_out=(i % 23 == 7),
                logical_object_id=f"log-{i}",
            ))
        else:
            # ~25% artifacts/enchantments/tokens with exact integer mana_value 0..10
            zone = "graveyard" if i % 15 == 0 else "battlefield"
            types = ("artifact",) if i % 2 == 0 else ("enchantment",)
            rows.append(ObjectQueryResult(
                object_id=f"obj-{i}",
                ref=f"ref-{i}",
                printed_name=f"Perm {i}",
                owner=owner,
                controller=controller,
                zone=zone,
                types=types,
                colors=(("U",) if i % 3 == 0 else ()),
                token=(i % 9 == 0),
                mana_value=float(i % 11),
                logical_object_id=f"log-{i}",
            ))
    return tuple(rows)


def _oracle_mana_value(value: Any) -> int:
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or int(value) != value:
        raise ValueError("invalid mana value")
    return int(value)


def _oracle_match(row: Any, *, zones: tuple[str, ...] = (), types_all: tuple[str, ...] = (),
                  controller: str | None = None, excluded_types: tuple[str, ...] = (),
                  excluded_controllers: tuple[str, ...] = (), nonowner_control: bool = False,
                  known_to_actor: bool | None = None, include_phased_out: bool = False) -> bool:
    if not include_phased_out and row.phased_out:
        return False
    if zones and row.zone not in zones:
        return False
    if types_all and not set(types_all).issubset(row.types):
        return False
    if excluded_types and not set(excluded_types).isdisjoint(row.types):
        return False
    if controller is not None and row.controller != controller:
        return False
    if excluded_controllers and row.controller in excluded_controllers:
        return False
    if nonowner_control and (not row.owner or not row.controller or row.owner == row.controller):
        return False
    if known_to_actor is not None and row.known_to_actor is not known_to_actor:
        return False
    return True


def _run_parity_checks(native_mod: Any) -> None:
    from dataclasses import replace
    from quorune.object_predicate import ObjectQuerySpec
    from quorune.object_query import ObjectQueryResult, _native_query_plan

    class RowSub(ObjectQueryResult):
        pass

    class ListSub(list):
        pass

    def mk(**kw: Any) -> ObjectQueryResult:
        base: dict[str, Any] = dict(
            object_id="1", ref="r1", printed_name="X", owner="A", controller="A",
            zone="battlefield", types=("creature",), mana_value=2.0,
            effective_power=1, effective_toughness=1,
        )
        base.update(kw)
        return ObjectQueryResult(**base)

    # 1. Empty board & all phased out
    empty: tuple[ObjectQueryResult, ...] = ()
    all_phased = (mk(phased_out=True, effective_power=10, mana_value=10.0),)
    q_all_bf = ObjectQuerySpec(zones=("battlefield",))
    q_cr = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    q_art = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",))
    q_land = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
    p_all = _native_query_plan(q_all_bf)
    p_cr = _native_query_plan(q_cr)
    p_art = _native_query_plan(q_art)
    p_land = _native_query_plan(q_land)

    assert native_mod.public_power_totals(empty, ObjectQueryResult) == (0, 0)
    assert native_mod.public_power_totals(empty, ObjectQueryResult, p_cr) == (0, 0)
    assert native_mod.public_power_totals(all_phased, ObjectQueryResult) == (0, 0)
    assert native_mod.greatest_power_positions(empty, ObjectQueryResult) == []
    assert native_mod.greatest_power_positions(all_phased, ObjectQueryResult) == []
    assert native_mod.greatest_mana_value_positions(empty, ObjectQueryResult, p_art) == []
    assert native_mod.greatest_mana_value_positions(all_phased, ObjectQueryResult, p_art) == []
    assert native_mod.public_characteristic_reduce(empty, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_SUM) == 0
    assert native_mod.public_characteristic_reduce(empty, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_DISTINCT_COUNT) == 0
    assert native_mod.public_characteristic_reduce(empty, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_MAXIMUM) == 0
    assert native_mod.public_characteristic_reduce(empty, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_COUNT_AT_LEAST, 4) == 0
    assert native_mod.public_seat_count_compare(empty, ObjectQueryResult, p_land, "A", ACTIVE_SEATS, CMP_GREATER_THAN_OWN) == 0
    assert native_mod.public_seat_counts(empty, ObjectQueryResult, p_land, PLAYERS) == [0, 0, 0, 0]

    # 2. Negative powers, tied maxima ordering, phased-out higher creature
    neg_rows = (
        mk(object_id="0", ref="r0", controller="B", effective_power=-5),
        mk(object_id="1", ref="r1", controller="C", effective_power=-1),
        mk(object_id="2", ref="r2", controller="A", effective_power=0),
        mk(object_id="3", ref="r3", controller="A", effective_power=2),
        mk(object_id="4", ref="r4", controller="B", effective_power=2),
        mk(object_id="5", ref="r5", controller="C", effective_power=99, phased_out=True),
    )
    assert native_mod.public_power_totals(neg_rows, ObjectQueryResult) == (-2, 4)
    assert native_mod.public_power_totals(list(neg_rows), ObjectQueryResult) == (-2, 4)
    assert native_mod.greatest_power_positions(neg_rows, ObjectQueryResult) == [3, 4]
    assert native_mod.greatest_power_positions(list(neg_rows), ObjectQueryResult) == [3, 4]
    p_a = _native_query_plan(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller="A"))
    assert native_mod.public_power_totals(neg_rows, ObjectQueryResult, p_a) == (2, 2)
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_MAXIMUM) == 2
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_COUNT_AT_LEAST, 0) == 3

    # Only negative powers -> maximum must be -1, NOT 0
    only_neg = (
        mk(effective_power=-5),
        mk(effective_power=-1),
    )
    assert native_mod.public_characteristic_reduce(only_neg, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_MAXIMUM) == -1
    assert native_mod.greatest_power_positions(only_neg, ObjectQueryResult) == [1]

    # 3. Non-creature row with stat=power/toughness yields 0
    mixed_nc = (
        mk(types=("artifact",), effective_power=None, effective_toughness=None),
        mk(types=("creature",), effective_power=3, effective_toughness=4),
    )
    assert native_mod.public_characteristic_reduce(mixed_nc, ObjectQueryResult, p_all, STAT_POWER, REDUCE_SUM) == 3
    assert native_mod.public_characteristic_reduce(mixed_nc, ObjectQueryResult, p_all, STAT_POWER, REDUCE_DISTINCT_COUNT) == 2
    assert native_mod.public_characteristic_reduce(mixed_nc, ObjectQueryResult, p_all, STAT_TOUGHNESS, REDUCE_COUNT_AT_LEAST, 4) == 1

    # 4. Missing stat => None
    missing_p = (mk(effective_power=None),)
    missing_t = (mk(effective_toughness=None),)
    assert native_mod.public_power_totals(missing_p, ObjectQueryResult) is None
    assert native_mod.public_power_totals(missing_p, ObjectQueryResult, p_cr) is None
    assert native_mod.greatest_power_positions(missing_p, ObjectQueryResult) is None
    assert native_mod.public_characteristic_reduce(missing_p, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_SUM) is None
    assert native_mod.public_characteristic_reduce(missing_t, ObjectQueryResult, p_cr, STAT_TOUGHNESS, REDUCE_MAXIMUM) is None

    # 5. i64::MAX overflow => None
    big_rows = (mk(effective_power=2**62), mk(effective_power=2**62))
    assert native_mod.public_power_totals(big_rows, ObjectQueryResult) is None
    assert native_mod.public_characteristic_reduce(big_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_SUM) is None

    # 6. Invalid mana_value => None (NaN, Inf, -Inf, -1.0, 2.5, 2**53, bool)
    for bad_mv in (float("nan"), float("inf"), float("-inf"), -1.0, 2.5, float(2**53), 2**53, True):
        bad_row = (mk(types=("artifact",), mana_value=bad_mv),)
        assert native_mod.public_characteristic_reduce(bad_row, ObjectQueryResult, p_art, STAT_MANA_VALUE, REDUCE_SUM) is None, bad_mv
        assert native_mod.greatest_mana_value_positions(bad_row, ObjectQueryResult, p_art) is None, bad_mv
    # -0.0 is accepted as 0
    neg_zero = (mk(types=("artifact",), mana_value=-0.0),)
    assert native_mod.public_characteristic_reduce(neg_zero, ObjectQueryResult, p_art, STAT_MANA_VALUE, REDUCE_SUM) == 0
    assert native_mod.greatest_mana_value_positions(neg_zero, ObjectQueryResult, p_art) == [0]

    # 7. controller=None, excluded_controllers, nonowner_control, inactive seat
    ctrl_rows = (
        mk(object_id="0", ref="r0", owner="A", controller="A", types=("land",)),
        mk(object_id="1", ref="r1", owner="B", controller="B", types=("land",)),
        mk(object_id="2", ref="r2", owner="B", controller="B", types=("land",)),
        mk(object_id="3", ref="r3", owner="C", controller="C", types=("land",)),
        mk(object_id="4", ref="r4", owner="D", controller="D", types=("land",)),
        mk(object_id="5", ref="r5", owner="D", controller="D", types=("land",)),
    )
    assert native_mod.public_seat_count_compare(ctrl_rows, ObjectQueryResult, p_land, "A", ACTIVE_SEATS, CMP_GREATER_THAN_OWN) == 1
    assert native_mod.public_seat_counts(ctrl_rows, ObjectQueryResult, p_land, PLAYERS) == [1, 2, 1, 2]
    assert native_mod.public_seat_count_compare(
        (mk(types=("land",), controller=None),), ObjectQueryResult, p_land, "A", ACTIVE_SEATS, CMP_GREATER_THAN_OWN,
    ) is None

    # excluded_controllers & nonowner_control
    p_nonowner = _native_query_plan(ObjectQuerySpec(zones=("battlefield",), controlled_by_nonowner=True))
    p_excl = _native_query_plan(ObjectQuerySpec(zones=("battlefield",), excluded_controllers=("A",)))
    mixed_ctrl = (
        mk(owner="A", controller="A", effective_power=10),
        mk(owner="A", controller="B", effective_power=3),
        mk(owner="B", controller="C", effective_power=4),
    )
    assert native_mod.public_power_totals(mixed_ctrl, ObjectQueryResult, p_nonowner) == (7, 2)
    assert native_mod.public_power_totals(mixed_ctrl, ObjectQueryResult, p_excl) == (7, 2)

    # 8. known_to_actor=False / face_down
    p_known = _native_query_plan(ObjectQuerySpec(zones=("battlefield",), known_to_actor=True))
    fd_rows = (
        mk(known_to_actor=False, face_down=True, effective_power=50),
        mk(known_to_actor=True, face_down=False, effective_power=2),
    )
    assert native_mod.public_power_totals(fd_rows, ObjectQueryResult, p_known) == (2, 1)

    # 9. Subclass & keyword predicate guards => None
    sub_rows = (RowSub(
        object_id="1", ref="r1", printed_name="X", owner="A", controller="A",
        zone="battlefield", types=("creature",), mana_value=2.0, effective_power=1, effective_toughness=1,
    ),)
    assert native_mod.public_power_totals(sub_rows, ObjectQueryResult) is None
    assert native_mod.public_characteristic_reduce(sub_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_SUM) is None
    assert native_mod.public_power_totals(ListSub(neg_rows), ObjectQueryResult) is None
    p_kw = _native_query_plan(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("flying",)))
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_kw, STAT_POWER, REDUCE_SUM) is None

    # 10. Invalid reduction/min_value combinations => None
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_COUNT_AT_LEAST, None) is None
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, STAT_POWER, REDUCE_SUM, 1) is None
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, 9, REDUCE_SUM) is None
    assert native_mod.public_characteristic_reduce(neg_rows, ObjectQueryResult, p_cr, STAT_POWER, 9) is None
    assert native_mod.public_seat_count_compare(ctrl_rows, ObjectQueryResult, p_land, "A", ACTIVE_SEATS, 9) is None
    assert native_mod.public_seat_count_compare(
        ctrl_rows, ObjectQueryResult, _native_query_plan(ObjectQuerySpec(zones=("battlefield",), types_all=("land",), include_phased_out=True)),
        "A", ACTIVE_SEATS, CMP_GREATER_THAN_OWN,
    ) == 1
    # 11. Non-creature-requiring plan on public_power_totals must match Python query_objects + row.effective_power
    # (no extra creature filter): non-creature with effective_power=3 is included; effective_power=None returns None.
    nc_power_rows = (
        mk(object_id="0", ref="r0", owner="A", controller="B", types=("artifact",), effective_power=3),
        mk(object_id="1", ref="r1", owner="B", controller="C", types=("creature",), effective_power=4),
    )
    assert native_mod.public_power_totals(nc_power_rows, ObjectQueryResult, p_all) == (7, 2)
    assert native_mod.public_power_totals(nc_power_rows, ObjectQueryResult, p_nonowner) == (7, 2)
    nc_missing_power = (
        mk(object_id="0", ref="r0", owner="A", controller="B", types=("artifact",), effective_power=None),
        mk(object_id="1", ref="r1", owner="B", controller="C", types=("creature",), effective_power=4),
    )
    assert native_mod.public_power_totals(nc_missing_power, ObjectQueryResult, p_all) is None
    assert native_mod.public_power_totals(nc_missing_power, ObjectQueryResult, p_nonowner) is None
    assert replace(neg_rows[0], effective_power=0).effective_power == 0


def _build_scenarios(native_mod: Any) -> list[dict[str, Any]]:
    from quorune.object_predicate import ObjectQuerySpec
    from quorune.object_query import (
        ObjectQueryResult, _native_query_plan, object_matches_query, query_objects,
        standard_object_matchers_active,
    )
    from quorune.public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY

    q_cr_a = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), controller="A")
    q_cr = CONTROLLED_CREATURES_POWER_QUERY
    q_art = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",))
    q_land = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
    q_nonland_gy = ObjectQuerySpec(zones=("graveyard",), excluded_types=("land",))
    q_bf = ObjectQuerySpec(zones=("battlefield",))

    p_cr_a = _native_query_plan(q_cr_a)
    p_cr = _native_query_plan(q_cr)
    p_art = _native_query_plan(q_art)
    p_land = _native_query_plan(q_land)
    p_nonland_gy = _native_query_plan(q_nonland_gy)
    p_bf = _native_query_plan(q_bf)

    def py_power_totals_filtered(rows: Any) -> tuple[int, int]:
        vals = [r.effective_power for r in rows if object_matches_query(r, q_cr_a)]
        return sum(vals), len(set(vals))

    def hyb_power_totals_filtered(rows: Any) -> tuple[int, int]:
        vals = tuple(r.effective_power for r in query_objects(rows, q_cr_a))
        return sum(vals), len(set(vals))

    def nat_power_totals_filtered(rows: Any) -> tuple[int, int] | None:
        return native_mod.public_power_totals(rows, ObjectQueryResult, p_cr_a)

    def py_power_totals_unfiltered(rows: Any) -> tuple[int, int]:
        vals = [r.effective_power for r in rows if object_matches_query(r, q_cr)]
        return sum(vals), len(set(vals))

    def hyb_power_totals_unfiltered(rows: Any) -> tuple[int, int] | None:
        return native_mod.public_power_totals(rows, ObjectQueryResult)

    def nat_power_totals_unfiltered(rows: Any) -> tuple[int, int] | None:
        return native_mod.public_power_totals(rows, ObjectQueryResult, p_cr)

    def py_greatest_power(rows: Any) -> tuple[Any, ...]:
        crs = [r for r in rows if object_matches_query(r, q_cr)]
        if not crs:
            return ()
        mx = max(r.effective_power for r in crs)
        return tuple(r for r in crs if r.effective_power == mx)

    def nat_greatest_power(rows: Any) -> tuple[Any, ...]:
        pos = native_mod.greatest_power_positions(rows, ObjectQueryResult)
        return tuple(rows[i] for i in pos)

    def py_greatest_artifact_mv(rows: Any) -> tuple[Any, ...]:
        arts = [r for r in rows if object_matches_query(r, q_art)]
        if not arts:
            return ()
        mvs = [_oracle_mana_value(r.mana_value) for r in arts]
        mx = max(mvs)
        return tuple(r for r, mv in zip(arts, mvs) if mv == mx)

    def hyb_greatest_artifact_mv(rows: Any) -> tuple[Any, ...]:
        arts = query_objects(rows, q_art)
        if not arts:
            return ()
        mvs = [_oracle_mana_value(r.mana_value) for r in arts]
        mx = max(mvs)
        return tuple(r for r, mv in zip(arts, mvs) if mv == mx)

    def nat_greatest_artifact_mv(rows: Any) -> tuple[Any, ...]:
        pos = native_mod.greatest_mana_value_positions(rows, ObjectQueryResult, p_art)
        return tuple(rows[i] for i in pos)

    def py_toughness_ge4(rows: Any) -> int:
        return sum(r.effective_toughness >= 4 for r in rows if object_matches_query(r, q_cr))

    def hyb_toughness_ge4(rows: Any) -> int:
        return sum(r.effective_toughness >= 4 for r in query_objects(rows, q_cr))

    def nat_toughness_ge4(rows: Any) -> int | None:
        return native_mod.public_characteristic_reduce(rows, ObjectQueryResult, p_cr, STAT_TOUGHNESS, REDUCE_COUNT_AT_LEAST, 4)

    def py_mv_distinct_gy(rows: Any) -> int:
        return len({_oracle_mana_value(r.mana_value) for r in rows if object_matches_query(r, q_nonland_gy)})

    def hyb_mv_distinct_gy(rows: Any) -> int:
        return len({_oracle_mana_value(r.mana_value) for r in query_objects(rows, q_nonland_gy)})

    def nat_mv_distinct_gy(rows: Any) -> int | None:
        return native_mod.public_characteristic_reduce(rows, ObjectQueryResult, p_nonland_gy, STAT_MANA_VALUE, REDUCE_DISTINCT_COUNT)

    def py_power_sum_bf(rows: Any) -> int:
        return sum((r.effective_power if "creature" in r.types else 0) for r in rows if object_matches_query(r, q_bf))

    def hyb_power_sum_bf(rows: Any) -> int:
        return sum((r.effective_power if "creature" in r.types else 0) for r in query_objects(rows, q_bf))

    def nat_power_sum_bf(rows: Any) -> int | None:
        return native_mod.public_characteristic_reduce(rows, ObjectQueryResult, p_bf, STAT_POWER, REDUCE_SUM)

    def py_more_lands(rows: Any) -> int:
        counts = Counter(r.controller for r in rows if not r.phased_out and object_matches_query(r, q_land))
        own = counts["A"]
        return sum(1 for seat, active in PLAYER_STATES if active and seat != "A" and counts[seat] > own)

    def hyb_more_lands(rows: Any) -> int:
        return native_mod.players_with_more_lands(
            "A", list(PLAYER_STATES),
            [r.controller for r in query_objects(rows, q_land) if not r.phased_out],
        )

    def nat_more_lands(rows: Any) -> int | None:
        return native_mod.public_seat_count_compare(rows, ObjectQueryResult, p_land, "A", ACTIVE_SEATS, CMP_GREATER_THAN_OWN)

    def py_fewer_creatures(rows: Any) -> int:
        counts = Counter(r.controller for r in rows if not r.phased_out and object_matches_query(r, q_cr))
        own = counts["A"]
        return sum(1 for seat, active in PLAYER_STATES if active and seat != "A" and counts[seat] < own)

    def hyb_fewer_creatures(rows: Any) -> int:
        return native_mod.opponents_with_fewer_creatures(
            "A", list(PLAYER_STATES),
            [r.controller for r in query_objects(rows, q_cr) if not r.phased_out],
        )

    def nat_fewer_creatures(rows: Any) -> int | None:
        return native_mod.public_seat_count_compare(rows, ObjectQueryResult, p_cr, "A", ACTIVE_SEATS, CMP_LESS_THAN_OWN)

    def py_seat_counts_lands(rows: Any) -> list[int]:
        counts = Counter(r.controller for r in rows if not r.phased_out and object_matches_query(r, q_land))
        return [counts[s] for s in PLAYERS]

    def hyb_seat_counts_lands(rows: Any) -> list[int]:
        counts = Counter(r.controller for r in query_objects(rows, q_land) if not r.phased_out)
        return [counts[s] for s in PLAYERS]

    def nat_seat_counts_lands(rows: Any) -> list[int] | None:
        return native_mod.public_seat_counts(rows, ObjectQueryResult, p_land, PLAYERS)

    # Wrapped E2E Arm C functions (include standard_object_matchers_active(), _native_query_plan(), active_seats tuple).
    def e2e_power_totals_filtered(rows: Any) -> tuple[int, int] | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_power_totals(rows, ObjectQueryResult, _native_query_plan(q_cr_a))
        return py_power_totals_filtered(rows)

    def e2e_power_totals_unfiltered(rows: Any) -> tuple[int, int] | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_power_totals(rows, ObjectQueryResult)
        return py_power_totals_unfiltered(rows)

    def e2e_greatest_power(rows: Any) -> tuple[Any, ...]:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            pos = native_mod.greatest_power_positions(rows, ObjectQueryResult)
            return tuple(rows[i] for i in pos)
        return py_greatest_power(rows)

    def e2e_greatest_artifact_mv(rows: Any) -> tuple[Any, ...]:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            pos = native_mod.greatest_mana_value_positions(rows, ObjectQueryResult, _native_query_plan(q_art))
            return tuple(rows[i] for i in pos)
        return py_greatest_artifact_mv(rows)

    def e2e_toughness_ge4(rows: Any) -> int | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_characteristic_reduce(
                rows, ObjectQueryResult, _native_query_plan(q_cr), STAT_TOUGHNESS, REDUCE_COUNT_AT_LEAST, 4,
            )
        return py_toughness_ge4(rows)

    def e2e_mv_distinct_gy(rows: Any) -> int | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_characteristic_reduce(
                rows, ObjectQueryResult, _native_query_plan(q_nonland_gy), STAT_MANA_VALUE, REDUCE_DISTINCT_COUNT,
            )
        return py_mv_distinct_gy(rows)

    def e2e_power_sum_bf(rows: Any) -> int | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_characteristic_reduce(
                rows, ObjectQueryResult, _native_query_plan(q_bf), STAT_POWER, REDUCE_SUM,
            )
        return py_power_sum_bf(rows)

    def e2e_more_lands(rows: Any) -> int | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            seats = tuple(seat for seat, active in PLAYER_STATES if active)
            return native_mod.public_seat_count_compare(
                rows, ObjectQueryResult, _native_query_plan(q_land), "A", seats, CMP_GREATER_THAN_OWN,
            )
        return py_more_lands(rows)

    def e2e_fewer_creatures(rows: Any) -> int | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            seats = tuple(seat for seat, active in PLAYER_STATES if active)
            return native_mod.public_seat_count_compare(
                rows, ObjectQueryResult, _native_query_plan(q_cr), "A", seats, CMP_LESS_THAN_OWN,
            )
        return py_fewer_creatures(rows)

    def e2e_seat_counts_lands(rows: Any) -> list[int] | None:
        if type(rows) in (tuple, list) and standard_object_matchers_active():
            return native_mod.public_seat_counts(rows, ObjectQueryResult, _native_query_plan(q_land), PLAYERS)
        return py_seat_counts_lands(rows)

    return [
        {"name": "power_totals_filtered", "arm_a": py_power_totals_filtered, "arm_b": hyb_power_totals_filtered, "arm_c": nat_power_totals_filtered, "arm_c_e2e": e2e_power_totals_filtered},
        {"name": "power_totals_unfiltered", "arm_a": py_power_totals_unfiltered, "arm_b": hyb_power_totals_unfiltered, "arm_c": nat_power_totals_unfiltered, "arm_c_e2e": e2e_power_totals_unfiltered},
        {"name": "greatest_power_ties", "arm_a": py_greatest_power, "arm_b": py_greatest_power, "arm_c": nat_greatest_power, "arm_c_e2e": e2e_greatest_power},
        {"name": "greatest_artifact_mv_ties", "arm_a": py_greatest_artifact_mv, "arm_b": hyb_greatest_artifact_mv, "arm_c": nat_greatest_artifact_mv, "arm_c_e2e": e2e_greatest_artifact_mv},
        {"name": "reduce_toughness_ge4", "arm_a": py_toughness_ge4, "arm_b": hyb_toughness_ge4, "arm_c": nat_toughness_ge4, "arm_c_e2e": e2e_toughness_ge4},
        {"name": "reduce_mv_distinct_gy", "arm_a": py_mv_distinct_gy, "arm_b": hyb_mv_distinct_gy, "arm_c": nat_mv_distinct_gy, "arm_c_e2e": e2e_mv_distinct_gy},
        {"name": "reduce_power_sum_bf", "arm_a": py_power_sum_bf, "arm_b": hyb_power_sum_bf, "arm_c": nat_power_sum_bf, "arm_c_e2e": e2e_power_sum_bf},
        {"name": "seat_compare_more_lands", "arm_a": py_more_lands, "arm_b": hyb_more_lands, "arm_c": nat_more_lands, "arm_c_e2e": e2e_more_lands},
        {"name": "seat_compare_fewer_creatures", "arm_a": py_fewer_creatures, "arm_b": hyb_fewer_creatures, "arm_c": nat_fewer_creatures, "arm_c_e2e": e2e_fewer_creatures},
        {"name": "seat_counts_lands", "arm_a": py_seat_counts_lands, "arm_b": hyb_seat_counts_lands, "arm_c": nat_seat_counts_lands, "arm_c_e2e": e2e_seat_counts_lands},
    ]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=r"F:\NullPriority-development\worktrees\consol-wave1")
    ap.add_argument("--native-dir", required=True)
    ap.add_argument("--sizes", default="1,8,16,32,64,128,256")
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--runs", type=int, default=7)
    ap.add_argument("--iters", type=int, default=500)
    ap.add_argument("--alloc-iters", type=int, default=50)
    ap.add_argument("--allow-candidate-abi", action="store_true")
    ap.add_argument("--json-out", default="")
    args = ap.parse_args()

    native_mod = _configure_imports(args.repo, args.native_dir, allow_candidate_abi=args.allow_candidate_abi)
    print(f"native={native_mod.__file__} PUBLIC_POWER_TOTALS_ABI={getattr(native_mod, 'PUBLIC_POWER_TOTALS_ABI', None)}")
    _run_parity_checks(native_mod)
    print("PARITY CHECKS: ALL PASSED")

    # Decompose _native_query_plan cached vs uncached lookup overhead
    from quorune.object_predicate import ObjectQuerySpec
    from quorune.object_query import _native_query_plan
    sample_q = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
    _native_query_plan.cache_clear()
    t_uncached = _time_fn(lambda: (_native_query_plan.cache_clear(), _native_query_plan(sample_q)), warmup=5, runs=5, iters=100)
    t_cached = _time_fn(lambda: _native_query_plan(sample_q), warmup=50, runs=5, iters=1000)
    print(f"plan_lookup: uncached={t_uncached['median_us']:.2f}us cached={t_cached['median_us']:.3f}us")

    sizes = [int(s.strip()) for s in args.sizes.split(",") if s.strip()]
    scenarios = _build_scenarios(native_mod)

    results: list[dict[str, Any]] = []
    header = f"{'scenario':28s} {'N':>4s} {'A_us':>7s} {'B_us':>7s} {'Craw':>7s} {'Ce2e':>7s} {'E/A':>6s} {'E/B':>6s} {'A_B':>7s} {'B_B':>7s} {'C_B':>7s} {'iqr%':>5s} {'status'}"
    print(header)
    print("-" * len(header))
    for sc in scenarios:
        name = sc["name"]
        fa, fb, fc, fe = sc["arm_a"], sc["arm_b"], sc["arm_c"], sc["arm_c_e2e"]
        for n in sizes:
            rows = _build_rows(n)
            ra, rb, rc, re = fa(rows), fb(rows), fc(rows), fe(rows)
            assert ra == rb == rc == re, f"MISMATCH {name} N={n}: {ra!r} vs {rb!r} vs {rc!r} vs {re!r}"
            # Also verify list container parity
            assert fc(list(rows)) == rc and fe(list(rows)) == rc, f"LIST MISMATCH {name} N={n}"
            ta = _time_fn(lambda: fa(rows), warmup=args.warmup, runs=args.runs, iters=args.iters)
            tb = _time_fn(lambda: fb(rows), warmup=args.warmup, runs=args.runs, iters=args.iters)
            tc = _time_fn(lambda: fc(rows), warmup=args.warmup, runs=args.runs, iters=args.iters)
            te = _time_fn(lambda: fe(rows), warmup=args.warmup, runs=args.runs, iters=args.iters)
            aa = _alloc_bytes(lambda: fa(rows), iters=args.alloc_iters)
            ab = _alloc_bytes(lambda: fb(rows), iters=args.alloc_iters)
            ac = _alloc_bytes(lambda: fe(rows), iters=args.alloc_iters)
            spd_a = ta["median_us"] / te["median_us"] if te["median_us"] > 0 else 0.0
            spd_b = tb["median_us"] / te["median_us"] if te["median_us"] > 0 else 0.0
            if n >= 16:
                if name in ("power_totals_unfiltered", "greatest_power_ties"):
                    go = spd_a >= 1.5 and ac < aa
                else:
                    go = spd_a >= 1.5 and spd_b >= 1.5 and ac < aa and ac < ab
                status = "GO" if go else "NO_GO"
            elif n == 8:
                go = spd_a >= 1.25 and ac < aa
                status = "GO" if go else "NO_GO"
            else:
                status = "INFO_N1"
            if te["iqr_pct"] > 10.0:
                status += "!"
            print(
                f"{name:28s} {n:4d} {ta['median_us']:7.2f} {tb['median_us']:7.2f} {tc['median_us']:7.2f} {te['median_us']:7.2f} "
                f"{spd_a:5.2f}x {spd_b:5.2f}x {aa:7.1f} {ab:7.1f} {ac:7.1f} {te['iqr_pct']:5.1f} {status}"
            )
            results.append({
                "scenario": name, "n": n,
                "arm_a": ta, "arm_b": tb, "arm_c_raw": tc, "arm_c_e2e": te,
                "alloc_a": aa, "alloc_b": ab, "alloc_c_e2e": ac,
                "speedup_e2e_vs_a": spd_a, "speedup_e2e_vs_b": spd_b,
                "status": status,
            })

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps({"native": native_mod.__file__, "plan_lookup": {"uncached": t_uncached, "cached": t_cached}, "results": results}, indent=2),
            encoding="utf-8",
        )
        print(f"wrote {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
