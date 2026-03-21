from __future__ import annotations

import argparse
import json
import math
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

import matplotlib.pyplot as plt


EPS = 1e-9


@dataclass(slots=True)
class UnitSpec:
    name: str
    max_capacity: float
    min_capacity: float
    fixed_cost: float
    variable_cost: float
    maintenance_cost: float
    min_operating_hours_between_maintenance: int
    max_operating_hours_between_maintenance: int
    maintenance_duration_periods: int = 1
    startup_cost: float = 0.0
    min_up_time: int = 1
    min_down_time: int = 1
    initial_operating_hours: int = 0
    initial_online: bool = False
    initial_up_hours: int = 0
    initial_down_hours: int = 999999


@dataclass(slots=True)
class SystemCase:
    periods: int
    hours_per_period: int
    demand: list[list[float]]
    reserve: list[list[float]]
    max_units_on_maintenance: list[int]
    units: list[UnitSpec]


@dataclass(slots=True)
class ACOConfig:
    iterations: int = 30
    ants_per_iteration: int = 16
    evaporation: float = 0.15
    local_evaporation: float = 0.05
    exploit_probability: float = 0.7
    pheromone_start: float = 1.0
    pheromone_strength: float = 200.0
    seed: int | None = None


@dataclass(slots=True)
class RuntimeState:
    is_on: list[bool]
    on_streak: list[int]
    off_streak: list[int]

    def copy(self) -> "RuntimeState":
        return RuntimeState(
            is_on=self.is_on[:],
            on_streak=self.on_streak[:],
            off_streak=self.off_streak[:],
        )


@dataclass(slots=True)
class PeriodResult:
    feasible: bool
    maintenance_active: list[bool]
    optional_starts_kept: set[int]
    resurrected_previous: set[int]
    online: list[list[int]]
    dispatch: list[list[float]]
    startup_count: list[int]
    online_hours: list[int]
    runtime_state: RuntimeState
    cost: float
    infeasibility_reason: str = ""


@dataclass(slots=True)
class GMSSolution:
    objective_cost: float
    maintenance_schedule: list[list[int]]
    maintenance_starts: list[list[int]]
    online_schedule: list[list[list[int]]]
    dispatch_schedule: list[list[list[float]]]
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective_cost": self.objective_cost,
            "maintenance_schedule": self.maintenance_schedule,
            "maintenance_starts": self.maintenance_starts,
            "online_schedule": self.online_schedule,
            "dispatch_schedule": self.dispatch_schedule,
            "metadata": self.metadata,
        }


class InfeasibleConstruction(Exception):
    pass


def load_case(path: str | Path) -> SystemCase:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    units = [UnitSpec(**unit) for unit in raw["units"]]
    case = SystemCase(
        periods=raw["periods"],
        hours_per_period=raw["hours_per_period"],
        demand=raw["demand"],
        reserve=raw["reserve"],
        max_units_on_maintenance=raw["max_units_on_maintenance"],
        units=units,
    )
    validate_case(case)
    return case


def validate_case(case: SystemCase) -> None:
    if case.periods <= 0:
        raise ValueError("periods must be positive")
    if case.hours_per_period <= 0:
        raise ValueError("hours_per_period must be positive")
    if len(case.demand) != case.periods or len(case.reserve) != case.periods:
        raise ValueError("demand and reserve must contain one row per period")
    if len(case.max_units_on_maintenance) != case.periods:
        raise ValueError("max_units_on_maintenance must contain one value per period")
    for period_values in case.demand + case.reserve:
        if len(period_values) != case.hours_per_period:
            raise ValueError("each demand/reserve row must contain hours_per_period values")
    for unit in case.units:
        if unit.min_capacity > unit.max_capacity:
            raise ValueError(f"invalid capacity range for unit {unit.name}")
        if unit.min_operating_hours_between_maintenance > unit.max_operating_hours_between_maintenance:
            raise ValueError(f"invalid maintenance window for unit {unit.name}")
        if unit.maintenance_duration_periods <= 0:
            raise ValueError(f"invalid maintenance duration for unit {unit.name}")
        if unit.min_up_time <= 0 or unit.min_down_time <= 0:
            raise ValueError(f"minimum up/down times must be positive for unit {unit.name}")


def default_runtime_state(case: SystemCase) -> RuntimeState:
    return RuntimeState(
        is_on=[unit.initial_online for unit in case.units],
        on_streak=[unit.initial_up_hours for unit in case.units],
        off_streak=[unit.initial_down_hours for unit in case.units],
    )


def solve_gms_with_aco(
    case: SystemCase,
    config: ACOConfig | None = None,
    progress_callback: Callable[[list[dict[str, int | float | None]], Sequence[Sequence[float]], Sequence[Sequence[float]]], None] | None = None,
) -> GMSSolution:
    validate_case(case)
    cfg = config or ACOConfig()
    rng = random.Random(cfg.seed)
    unit_count = len(case.units)
    period_count = case.periods

    pheromone_yes = [[cfg.pheromone_start for _ in range(period_count)] for _ in range(unit_count)]
    pheromone_no = [[cfg.pheromone_start for _ in range(period_count)] for _ in range(unit_count)]

    best_solution: GMSSolution | None = None
    best_cost = math.inf
    iteration_history: list[dict[str, int | float | None]] = []

    for iteration in range(cfg.iterations):
        iteration_best: tuple[GMSSolution, list[tuple[int, int, bool]]] | None = None
        feasible_ants = 0

        for _ in range(cfg.ants_per_iteration):
            try:
                solution, decisions = _construct_ant_solution(case, cfg, pheromone_yes, pheromone_no, rng)
            except InfeasibleConstruction:
                continue

            feasible_ants += 1

            for unit_idx, period_idx, choose_maintenance in decisions:
                if choose_maintenance:
                    pheromone_yes[unit_idx][period_idx] = (
                        (1.0 - cfg.local_evaporation) * pheromone_yes[unit_idx][period_idx]
                        + cfg.local_evaporation * cfg.pheromone_start
                    )
                else:
                    pheromone_no[unit_idx][period_idx] = (
                        (1.0 - cfg.local_evaporation) * pheromone_no[unit_idx][period_idx]
                        + cfg.local_evaporation * cfg.pheromone_start
                    )

            if solution.objective_cost < best_cost:
                best_solution = solution
                best_cost = solution.objective_cost

            if iteration_best is None or solution.objective_cost < iteration_best[0].objective_cost:
                iteration_best = (solution, decisions)

        for unit_idx in range(unit_count):
            for period_idx in range(period_count):
                pheromone_yes[unit_idx][period_idx] *= 1.0 - cfg.evaporation
                pheromone_no[unit_idx][period_idx] *= 1.0 - cfg.evaporation

        if iteration_best is not None:
            reinforce = cfg.pheromone_strength / max(iteration_best[0].objective_cost, 1.0)
            for unit_idx, period_idx, choose_maintenance in iteration_best[1]:
                if choose_maintenance:
                    pheromone_yes[unit_idx][period_idx] += reinforce
                else:
                    pheromone_no[unit_idx][period_idx] += reinforce * 0.25

        iteration_history.append(
            {
                "iteration": iteration + 1,
                "iteration_best_cost": None if iteration_best is None else iteration_best[0].objective_cost,
                "global_best_cost": None if best_solution is None else best_cost,
                "feasible_ants": feasible_ants,
            }
        )
        if progress_callback is not None:
            progress_callback(iteration_history, pheromone_yes, pheromone_no)

    if best_solution is None:
        raise RuntimeError("the ACO solver could not build a feasible schedule for the provided case")

    best_solution.metadata.update(
        {
            "solver": "ACO + UC heuristic",
            "iterations": cfg.iterations,
            "ants_per_iteration": cfg.ants_per_iteration,
            "seed": cfg.seed,
            "paper_mapping": "Operational-hours GMS with ACO and UC heuristic based on Fattahi et al. (2014)",
            "iteration_history": iteration_history,
            "notes": [
                "The PDF pseudocode was reconstructed into executable logic.",
                "Feasibility rules 3 and 4 are implemented as practical repair heuristics.",
            ],
        }
    )
    return best_solution


def _construct_ant_solution(
    case: SystemCase,
    cfg: ACOConfig,
    pheromone_yes: Sequence[Sequence[float]],
    pheromone_no: Sequence[Sequence[float]],
    rng: random.Random,
) -> tuple[GMSSolution, list[tuple[int, int, bool]]]:
    unit_count = len(case.units)
    runtime = default_runtime_state(case)
    operating_hours = [unit.initial_operating_hours for unit in case.units]
    maintenance_remaining = [0 for _ in case.units]

    maintenance_schedule = [[0 for _ in range(case.periods)] for _ in range(unit_count)]
    maintenance_starts = [[0 for _ in range(case.periods)] for _ in range(unit_count)]
    online_schedule = [
        [[0 for _ in range(case.hours_per_period)] for _ in range(case.periods)] for _ in range(unit_count)
    ]
    dispatch_schedule = [
        [[0.0 for _ in range(case.hours_per_period)] for _ in range(case.periods)] for _ in range(unit_count)
    ]

    decisions: list[tuple[int, int, bool]] = []
    total_cost = 0.0
    previous_optional_starts: set[int] = set()

    for period_idx in range(case.periods):
        active_maintenance = [remaining > 0 for remaining in maintenance_remaining]
        active_count = sum(1 for value in active_maintenance if value)
        available_slots = case.max_units_on_maintenance[period_idx] - active_count
        if available_slots < 0:
            raise InfeasibleConstruction("maintenance capacity exceeded before constructing period")

        optional_starts_current: set[int] = set()
        period_start_operating_hours = operating_hours[:]
        ordered_units = sorted(
            range(unit_count),
            key=lambda idx: period_start_operating_hours[idx]
            / max(case.units[idx].max_operating_hours_between_maintenance, 1),
            reverse=True,
        )

        for unit_idx in ordered_units:
            if active_maintenance[unit_idx]:
                continue

            unit = case.units[unit_idx]
            pend = period_start_operating_hours[unit_idx]
            forced_threshold = max(unit.max_operating_hours_between_maintenance - case.hours_per_period, 0)

            if pend >= forced_threshold:
                if available_slots <= 0:
                    raise InfeasibleConstruction("forced maintenance could not be placed because period capacity is exhausted")
                active_maintenance[unit_idx] = True
                maintenance_remaining[unit_idx] = unit.maintenance_duration_periods
                maintenance_schedule[unit_idx][period_idx] = 1
                maintenance_starts[unit_idx][period_idx] = 1
                available_slots -= 1
                decisions.append((unit_idx, period_idx, True))
                continue

            if pend < unit.min_operating_hours_between_maintenance or available_slots <= 0:
                decisions.append((unit_idx, period_idx, False))
                continue

            spread = max(
                unit.max_operating_hours_between_maintenance - unit.min_operating_hours_between_maintenance,
                1,
            )
            eta_yes = max(
                0.0,
                (pend - unit.min_operating_hours_between_maintenance) / spread,
            ) + 0.01
            eta_no = max(
                0.0,
                (unit.max_operating_hours_between_maintenance - pend) / spread,
            ) + 0.01

            tau_yes = pheromone_yes[unit_idx][period_idx]
            tau_no = pheromone_no[unit_idx][period_idx]
            probability_yes = (tau_yes * eta_yes) / max((tau_yes * eta_yes) + (tau_no * eta_no), EPS)

            if rng.random() < cfg.exploit_probability:
                choose_maintenance = probability_yes > 0.5
            else:
                choose_maintenance = rng.random() < probability_yes

            decisions.append((unit_idx, period_idx, choose_maintenance))
            if choose_maintenance:
                active_maintenance[unit_idx] = True
                maintenance_remaining[unit_idx] = unit.maintenance_duration_periods
                maintenance_schedule[unit_idx][period_idx] = 1
                maintenance_starts[unit_idx][period_idx] = 1
                optional_starts_current.add(unit_idx)
                available_slots -= 1

        period_result = _run_uc_heuristic_for_period(
            case=case,
            period_idx=period_idx,
            maintenance_active=active_maintenance,
            maintenance_starts_current=optional_starts_current,
            previous_optional_starts=previous_optional_starts,
            period_start_operating_hours=period_start_operating_hours,
            runtime=runtime,
        )
        if not period_result.feasible:
            raise InfeasibleConstruction(period_result.infeasibility_reason or "UC heuristic could not repair the period")

        runtime = period_result.runtime_state
        total_cost += period_result.cost

        kept_optional = period_result.optional_starts_kept
        canceled_optional = optional_starts_current - kept_optional
        resurrected_previous = period_result.resurrected_previous

        for unit_idx in canceled_optional:
            maintenance_schedule[unit_idx][period_idx] = 0
            maintenance_starts[unit_idx][period_idx] = 0
            maintenance_remaining[unit_idx] = 0

        for unit_idx in resurrected_previous:
            maintenance_schedule[unit_idx][period_idx] = 0
            maintenance_remaining[unit_idx] = 0

        previous_optional_starts = set(kept_optional)

        for unit_idx in range(unit_count):
            for hour_idx in range(case.hours_per_period):
                online_schedule[unit_idx][period_idx][hour_idx] = period_result.online[unit_idx][hour_idx]
                dispatch_schedule[unit_idx][period_idx][hour_idx] = period_result.dispatch[unit_idx][hour_idx]

            if period_result.maintenance_active[unit_idx]:
                maintenance_schedule[unit_idx][period_idx] = 1

            if period_result.maintenance_active[unit_idx]:
                maintenance_remaining[unit_idx] = max(maintenance_remaining[unit_idx] - 1, 0)
                operating_hours[unit_idx] = 0
            else:
                operating_hours[unit_idx] += period_result.online_hours[unit_idx]

            if operating_hours[unit_idx] > case.units[unit_idx].max_operating_hours_between_maintenance + case.hours_per_period:
                raise InfeasibleConstruction("a unit exceeded its maintenance window during solution construction")

    solution = GMSSolution(
        objective_cost=round(total_cost, 6),
        maintenance_schedule=maintenance_schedule,
        maintenance_starts=maintenance_starts,
        online_schedule=online_schedule,
        dispatch_schedule=dispatch_schedule,
    )
    return solution, decisions


def _run_uc_heuristic_for_period(
    case: SystemCase,
    period_idx: int,
    maintenance_active: Sequence[bool],
    maintenance_starts_current: set[int],
    previous_optional_starts: set[int],
    period_start_operating_hours: Sequence[int],
    runtime: RuntimeState,
) -> PeriodResult:
    unit_count = len(case.units)
    hours = case.hours_per_period
    work_runtime = runtime.copy()
    work_maintenance = list(maintenance_active)
    online = [[0 for _ in range(hours)] for _ in range(unit_count)]
    dispatch = [[0.0 for _ in range(hours)] for _ in range(unit_count)]
    startup_count = [0 for _ in range(unit_count)]
    online_hours = [0 for _ in range(unit_count)]
    resurrected_previous: set[int] = set()
    kept_optional = set(maintenance_starts_current)
    period_cost = 0.0

    for unit_idx, active in enumerate(work_maintenance):
        if active:
            period_cost += case.units[unit_idx].maintenance_cost

    for hour_idx in range(hours):
        demand = case.demand[period_idx][hour_idx]
        reserve = case.reserve[period_idx][hour_idx]

        status = [False for _ in range(unit_count)]
        flexible_candidates: set[int] = set()
        forced_down_candidates: set[int] = set()
        must_on: set[int] = set()

        for unit_idx, unit in enumerate(case.units):
            if work_maintenance[unit_idx]:
                continue

            prev_on = work_runtime.is_on[unit_idx]
            if prev_on and work_runtime.on_streak[unit_idx] < unit.min_up_time:
                status[unit_idx] = True
                must_on.add(unit_idx)
            elif (not prev_on) and work_runtime.off_streak[unit_idx] < unit.min_down_time:
                forced_down_candidates.add(unit_idx)
            else:
                flexible_candidates.add(unit_idx)

        _turn_on_until_reserve(status, flexible_candidates, case.units, demand, reserve)

        if not _reserve_satisfied(status, case.units, demand, reserve):
            rescue_order = sorted(
                [u for u in kept_optional if work_maintenance[u]],
                key=lambda u: _maintenance_cancel_priority(case.units[u], period_start_operating_hours[u]),
            )
            for unit_idx in rescue_order:
                work_maintenance[unit_idx] = False
                kept_optional.discard(unit_idx)
                flexible_candidates.add(unit_idx)
                _turn_on_until_reserve(status, {unit_idx}, case.units, demand, reserve)
                if _reserve_satisfied(status, case.units, demand, reserve):
                    break

        if not _reserve_satisfied(status, case.units, demand, reserve):
            emergency_order = sorted(
                forced_down_candidates,
                key=lambda u: (
                    -(case.units[u].max_capacity / max(case.units[u].variable_cost, 0.01)),
                    case.units[u].fixed_cost,
                ),
            )
            for unit_idx in emergency_order:
                status[unit_idx] = True
                if _reserve_satisfied(status, case.units, demand, reserve):
                    break

        if not _reserve_satisfied(status, case.units, demand, reserve):
            rescue_previous = sorted(
                [u for u in previous_optional_starts if work_maintenance[u]],
                key=lambda u: _maintenance_cancel_priority(case.units[u], period_start_operating_hours[u]),
            )
            for unit_idx in rescue_previous:
                work_maintenance[unit_idx] = False
                resurrected_previous.add(unit_idx)
                status[unit_idx] = True
                if _reserve_satisfied(status, case.units, demand, reserve):
                    break

        if not _reserve_satisfied(status, case.units, demand, reserve):
            return PeriodResult(
                feasible=False,
                maintenance_active=work_maintenance,
                optional_starts_kept=kept_optional,
                resurrected_previous=resurrected_previous,
                online=online,
                dispatch=dispatch,
                startup_count=startup_count,
                online_hours=online_hours,
                runtime_state=runtime,
                cost=0.0,
                infeasibility_reason=f"reserve could not be satisfied in period {period_idx + 1}, hour {hour_idx + 1}",
            )

        _reduce_overcommitment(status, must_on, case.units, demand, reserve)
        hour_dispatch = _economic_dispatch(status, case.units, demand)
        if hour_dispatch is None:
            return PeriodResult(
                feasible=False,
                maintenance_active=work_maintenance,
                optional_starts_kept=kept_optional,
                resurrected_previous=resurrected_previous,
                online=online,
                dispatch=dispatch,
                startup_count=startup_count,
                online_hours=online_hours,
                runtime_state=runtime,
                cost=0.0,
                infeasibility_reason=f"demand balancing failed in period {period_idx + 1}, hour {hour_idx + 1}",
            )

        for unit_idx, unit in enumerate(case.units):
            prev_on = work_runtime.is_on[unit_idx]
            now_on = status[unit_idx]
            if now_on:
                online[unit_idx][hour_idx] = 1
                dispatch[unit_idx][hour_idx] = hour_dispatch[unit_idx]
                online_hours[unit_idx] += 1
                period_cost += unit.fixed_cost + (unit.variable_cost * hour_dispatch[unit_idx])
                if not prev_on:
                    startup_count[unit_idx] += 1
                    period_cost += unit.startup_cost
                    work_runtime.on_streak[unit_idx] = 1
                    work_runtime.off_streak[unit_idx] = 0
                else:
                    work_runtime.on_streak[unit_idx] += 1
                    work_runtime.off_streak[unit_idx] = 0
                work_runtime.is_on[unit_idx] = True
            else:
                if prev_on:
                    work_runtime.off_streak[unit_idx] = 1
                else:
                    work_runtime.off_streak[unit_idx] += 1
                work_runtime.on_streak[unit_idx] = 0
                work_runtime.is_on[unit_idx] = False

    return PeriodResult(
        feasible=True,
        maintenance_active=work_maintenance,
        optional_starts_kept=kept_optional,
        resurrected_previous=resurrected_previous,
        online=online,
        dispatch=dispatch,
        startup_count=startup_count,
        online_hours=online_hours,
        runtime_state=work_runtime,
        cost=round(period_cost, 6),
    )


def _turn_on_until_reserve(
    status: list[bool],
    candidates: Iterable[int],
    units: Sequence[UnitSpec],
    demand: float,
    reserve: float,
) -> None:
    ordered = sorted(
        [idx for idx in candidates if not status[idx]],
        key=lambda idx: (
            units[idx].variable_cost,
            units[idx].fixed_cost,
            -units[idx].max_capacity,
        ),
    )
    for unit_idx in ordered:
        if _reserve_satisfied(status, units, demand, reserve):
            break
        status[unit_idx] = True


def _reserve_satisfied(status: Sequence[bool], units: Sequence[UnitSpec], demand: float, reserve: float) -> bool:
    return sum(unit.max_capacity for unit, on in zip(units, status) if on) + EPS >= demand + reserve


def _reduce_overcommitment(status: list[bool], must_on: set[int], units: Sequence[UnitSpec], demand: float, reserve: float) -> None:
    removable = sorted(
        [idx for idx, on in enumerate(status) if on and idx not in must_on],
        key=lambda idx: (
            -(units[idx].fixed_cost + units[idx].variable_cost * units[idx].min_capacity),
            units[idx].max_capacity,
        ),
    )
    for unit_idx in removable:
        status[unit_idx] = False
        if not _reserve_satisfied(status, units, demand, reserve) or _economic_dispatch(status, units, demand) is None:
            status[unit_idx] = True


def _economic_dispatch(status: Sequence[bool], units: Sequence[UnitSpec], demand: float) -> list[float] | None:
    dispatch = [0.0 for _ in units]
    min_total = 0.0
    max_total = 0.0
    active_units: list[int] = []
    for idx, (on, unit) in enumerate(zip(status, units)):
        if on:
            active_units.append(idx)
            dispatch[idx] = unit.min_capacity
            min_total += unit.min_capacity
            max_total += unit.max_capacity

    if demand + EPS < min_total or demand - EPS > max_total:
        return None

    remaining = demand - min_total
    for idx in sorted(active_units, key=lambda i: units[i].variable_cost):
        if remaining <= EPS:
            break
        extra = min(units[idx].max_capacity - units[idx].min_capacity, remaining)
        dispatch[idx] += extra
        remaining -= extra

    if remaining > 1e-6:
        return None
    return dispatch


def _maintenance_cancel_priority(unit: UnitSpec, operating_hours_at_period_start: int) -> float:
    slack = max(unit.max_operating_hours_between_maintenance - operating_hours_at_period_start, 1)
    return unit.variable_cost / max(unit.max_capacity * slack, 1.0)


def build_demo_case(unit_count: int = 4) -> SystemCase:
    if unit_count <= 0:
        raise ValueError("unit_count must be positive")

    base_units = [
        UnitSpec(
            name="GT",
            max_capacity=110,
            min_capacity=25,
            fixed_cost=85,
            variable_cost=14,
            maintenance_cost=1800,
            min_operating_hours_between_maintenance=18,
            max_operating_hours_between_maintenance=38,
            maintenance_duration_periods=1,
            startup_cost=120,
            min_up_time=2,
            min_down_time=2,
            initial_operating_hours=10,
            initial_online=True,
            initial_up_hours=3,
            initial_down_hours=0,
        ),
        UnitSpec(
            name="GT",
            max_capacity=95,
            min_capacity=20,
            fixed_cost=72,
            variable_cost=16,
            maintenance_cost=1500,
            min_operating_hours_between_maintenance=16,
            max_operating_hours_between_maintenance=34,
            maintenance_duration_periods=1,
            startup_cost=110,
            min_up_time=2,
            min_down_time=2,
            initial_operating_hours=8,
        ),
        UnitSpec(
            name="ST",
            max_capacity=140,
            min_capacity=40,
            fixed_cost=92,
            variable_cost=11,
            maintenance_cost=2100,
            min_operating_hours_between_maintenance=20,
            max_operating_hours_between_maintenance=42,
            maintenance_duration_periods=1,
            startup_cost=90,
            min_up_time=3,
            min_down_time=2,
            initial_operating_hours=12,
        ),
        UnitSpec(
            name="CC",
            max_capacity=125,
            min_capacity=35,
            fixed_cost=88,
            variable_cost=12,
            maintenance_cost=1900,
            min_operating_hours_between_maintenance=18,
            max_operating_hours_between_maintenance=40,
            maintenance_duration_periods=1,
            startup_cost=100,
            min_up_time=2,
            min_down_time=2,
            initial_operating_hours=6,
        ),
    ]

    units: list[UnitSpec] = []
    name_counters: dict[str, int] = {}
    for idx in range(unit_count):
        template = base_units[idx % len(base_units)]
        clone_index = idx // len(base_units)
        capacity_factor = 1.0 + (0.03 * (clone_index % 4))
        variable_shift = (idx % 5) * 0.35
        fixed_shift = (idx % 4) * 2.5
        operating_shift = idx % 7
        duration = 1 if idx % 6 else 2

        prefix = template.name
        name_counters[prefix] = name_counters.get(prefix, 0) + 1
        units.append(
            UnitSpec(
                name=f"{prefix}-{name_counters[prefix]}",
                max_capacity=round(template.max_capacity * capacity_factor, 2),
                min_capacity=round(template.min_capacity * capacity_factor, 2),
                fixed_cost=round(template.fixed_cost + fixed_shift, 2),
                variable_cost=round(template.variable_cost + variable_shift, 2),
                maintenance_cost=round(template.maintenance_cost * (1.0 + 0.02 * clone_index), 2),
                min_operating_hours_between_maintenance=template.min_operating_hours_between_maintenance + operating_shift,
                max_operating_hours_between_maintenance=template.max_operating_hours_between_maintenance + operating_shift,
                maintenance_duration_periods=duration,
                startup_cost=round(template.startup_cost + 5 * (idx % 3), 2),
                min_up_time=template.min_up_time,
                min_down_time=template.min_down_time,
                initial_operating_hours=max(0, template.initial_operating_hours + (idx % 6) - 2),
                initial_online=(idx % 3 == 0),
                initial_up_hours=template.initial_up_hours if idx % 3 == 0 else 0,
                initial_down_hours=0 if idx % 3 == 0 else 4 + (idx % 5),
            )
        )

    total_capacity = sum(unit.max_capacity for unit in units)
    load_factors = [
        [0.52, 0.56, 0.60, 0.63, 0.67, 0.71],
        [0.50, 0.54, 0.58, 0.62, 0.66, 0.69],
        [0.49, 0.53, 0.57, 0.60, 0.64, 0.68],
        [0.54, 0.58, 0.61, 0.65, 0.69, 0.73],
    ]
    reserve_factors = [0.08, 0.08, 0.09, 0.09, 0.10, 0.10]
    demand = [
        [round(total_capacity * factor, 2) for factor in period_factors]
        for period_factors in load_factors
    ]
    reserve = [
        [round(total_capacity * factor, 2) for factor in reserve_factors]
        for _ in range(len(load_factors))
    ]
    max_units_on_maintenance = [max(1, unit_count // 12) for _ in range(len(load_factors))]

    return SystemCase(
        periods=len(load_factors),
        hours_per_period=6,
        demand=demand,
        reserve=reserve,
        max_units_on_maintenance=max_units_on_maintenance,
        units=units,
    )


def save_solution(solution: GMSSolution, path: str | Path) -> None:
    Path(path).write_text(json.dumps(solution.to_dict(), indent=2), encoding="utf-8")


def save_case(case: SystemCase, path: str | Path) -> None:
    payload = asdict(case)
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")


def save_convergence_plot(solution: GMSSolution, path: str | Path) -> None:
    history = solution.metadata.get("iteration_history", [])
    if not history:
        raise ValueError("solution does not contain iteration history")

    save_history_plot(history, path)


def save_history_plot(history: list[dict[str, int | float | None]], path: str | Path) -> None:
    if not history:
        raise ValueError("history is empty")

    x_values, iteration_best, global_best = _extract_history_series(history)

    plt.figure(figsize=(10, 5))
    plt.plot(x_values, iteration_best, marker="o", linewidth=1.2, label="Iteration best")
    plt.plot(x_values, global_best, marker="s", linewidth=1.4, label="Global best")
    plt.title("ACO convergence history")
    plt.xlabel("Iteration")
    plt.ylabel("Objective cost")
    plt.grid(True, alpha=0.25)
    plt.legend()
    plt.tight_layout()
    plt.savefig(path, dpi=160)
    plt.close()


def _extract_history_series(
    history: list[dict[str, int | float | None]],
) -> tuple[list[int], list[float], list[float]]:
    x_values = [int(item["iteration"]) for item in history]
    iteration_best = [
        math.nan if item["iteration_best_cost"] is None else float(item["iteration_best_cost"])
        for item in history
    ]
    global_best = [
        math.nan if item["global_best_cost"] is None else float(item["global_best_cost"])
        for item in history
    ]

    return x_values, iteration_best, global_best


def _draw_history_axis(ax: Any, history: list[dict[str, int | float | None]]) -> None:
    x_values, iteration_best, global_best = _extract_history_series(history)

    ax.plot(x_values, iteration_best, marker="o", linewidth=1.2, label="Iteration best")
    ax.plot(x_values, global_best, marker="s", linewidth=1.4, label="Global best")
    ax.set_title("ACO convergence history")
    ax.set_xlabel("Iteration")
    ax.set_ylabel("Objective cost")
    ax.grid(True, alpha=0.25)
    ax.legend()


def save_pheromone_heatmap(
    pheromone_yes: Sequence[Sequence[float]],
    pheromone_no: Sequence[Sequence[float]],
    path: str | Path,
    mode: str = "yes",
    annotate: bool = False,
    history: list[dict[str, int | float | None]] | None = None,
) -> None:
    def _annotate(ax: Any, data: Sequence[Sequence[float]]) -> None:
        if not annotate:
            return
        for row_idx, row in enumerate(data):
            for col_idx, value in enumerate(row):
                ax.text(col_idx, row_idx, f"{value:.2f}", ha="center", va="center", fontsize=5, color="white")

    if mode == "both":
        if history:
            figure = plt.figure(figsize=(16, 10))
            grid = figure.add_gridspec(2, 2, height_ratios=[3, 2])
            axes = [figure.add_subplot(grid[0, 0]), figure.add_subplot(grid[0, 1])]
            history_axis = figure.add_subplot(grid[1, :])
        else:
            figure, axes = plt.subplots(1, 2, figsize=(16, 6), sharey=True)
            history_axis = None
        yes_image = axes[0].imshow(pheromone_yes, aspect="auto", cmap="viridis")
        no_image = axes[1].imshow(pheromone_no, aspect="auto", cmap="magma")
        axes[0].set_title("Pheromone: YES maintenance")
        axes[1].set_title("Pheromone: NO maintenance")
        axes[0].set_xlabel("Period")
        axes[1].set_xlabel("Period")
        axes[0].set_ylabel("Unit")
        figure.colorbar(yes_image, ax=axes[0], label="YES pheromone")
        figure.colorbar(no_image, ax=axes[1], label="NO pheromone")
        _annotate(axes[0], pheromone_yes)
        _annotate(axes[1], pheromone_no)
        if history_axis is not None:
            _draw_history_axis(history_axis, history)
        figure.tight_layout()
        figure.savefig(path, dpi=160)
        plt.close(figure)
        return

    if mode == "yes":
        data = pheromone_yes
        title = "Pheromone heatmap: maintenance choice"
        cmap = "viridis"
    elif mode == "no":
        data = pheromone_no
        title = "Pheromone heatmap: no-maintenance choice"
        cmap = "magma"
    else:
        data = [
            [yes_value - no_value for yes_value, no_value in zip(yes_row, no_row)]
            for yes_row, no_row in zip(pheromone_yes, pheromone_no)
        ]
        title = "Pheromone heatmap: yes minus no"
        cmap = "coolwarm"

    if history:
        figure = plt.figure(figsize=(12, 9))
        grid = figure.add_gridspec(2, 1, height_ratios=[3, 2])
        axis = figure.add_subplot(grid[0, 0])
        history_axis = figure.add_subplot(grid[1, 0])
    else:
        figure, axis = plt.subplots(figsize=(12, 6))
        history_axis = None
    image = axis.imshow(data, aspect="auto", cmap=cmap)
    figure.colorbar(image, ax=axis, label="Pheromone level")
    axis.set_title(title)
    axis.set_xlabel("Period")
    axis.set_ylabel("Unit")
    _annotate(axis, data)
    if history_axis is not None:
        _draw_history_axis(history_axis, history)
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


class LivePlotter:
    def __init__(self, image_path: str | Path | None = None, show_window: bool = False) -> None:
        self.image_path = None if image_path is None else Path(image_path)
        self.show_window = show_window
        self.figure = None
        self.axis = None
        self.iteration_line = None
        self.global_line = None

        if self.show_window:
            plt.ion()
            self.figure, self.axis = plt.subplots(figsize=(10, 5))
            (self.iteration_line,) = self.axis.plot([], [], marker="o", linewidth=1.2, label="Iteration best")
            (self.global_line,) = self.axis.plot([], [], marker="s", linewidth=1.4, label="Global best")
            self.axis.set_title("ACO live convergence")
            self.axis.set_xlabel("Iteration")
            self.axis.set_ylabel("Objective cost")
            self.axis.grid(True, alpha=0.25)
            self.axis.legend()
            self.figure.tight_layout()
            self.figure.show()

    def update(self, history: list[dict[str, int | float | None]]) -> None:
        if not history:
            return

        if self.image_path is not None:
            save_history_plot(history, self.image_path)

        if not self.show_window or self.figure is None or self.axis is None:
            return

        x_values = [int(item["iteration"]) for item in history]
        iteration_best = [
            math.nan if item["iteration_best_cost"] is None else float(item["iteration_best_cost"])
            for item in history
        ]
        global_best = [
            math.nan if item["global_best_cost"] is None else float(item["global_best_cost"])
            for item in history
        ]
        self.iteration_line.set_data(x_values, iteration_best)
        self.global_line.set_data(x_values, global_best)
        self.axis.relim()
        self.axis.autoscale_view()
        self.figure.canvas.draw_idle()
        self.figure.canvas.flush_events()
        plt.pause(0.01)

    def finalize(self) -> None:
        if self.show_window:
            plt.ioff()


class LivePheromonePlotter:
    def __init__(
        self,
        image_path: str | Path | None = None,
        show_window: bool = False,
        mode: str = "yes",
        annotate: bool = False,
    ) -> None:
        self.image_path = None if image_path is None else Path(image_path)
        self.show_window = show_window
        self.mode = mode
        self.annotate = annotate
        self.figure = None
        self.axis = None
        self.axes = None
        self.image = None
        self.images = None

        if self.show_window:
            plt.ion()
            if self.mode == "both":
                self.figure, self.axes = plt.subplots(1, 2, figsize=(16, 6), sharey=True)
                self.axes[0].set_title("Live pheromone: YES")
                self.axes[1].set_title("Live pheromone: NO")
                self.axes[0].set_xlabel("Period")
                self.axes[1].set_xlabel("Period")
                self.axes[0].set_ylabel("Unit")
            else:
                self.figure, self.axis = plt.subplots(figsize=(12, 6))
                self.axis.set_title("Live pheromone heatmap")
                self.axis.set_xlabel("Period")
                self.axis.set_ylabel("Unit")
            self.figure.tight_layout()
            self.figure.show()

    def update(
        self,
        pheromone_yes: Sequence[Sequence[float]],
        pheromone_no: Sequence[Sequence[float]],
        history: list[dict[str, int | float | None]] | None = None,
    ) -> None:
        if self.image_path is not None:
            save_pheromone_heatmap(
                pheromone_yes,
                pheromone_no,
                self.image_path,
                self.mode,
                self.annotate,
                history,
            )

        if not self.show_window or self.figure is None:
            return

        if self.mode == "both":
            if self.axes is None:
                return
            if self.images is None:
                yes_image = self.axes[0].imshow(pheromone_yes, aspect="auto", cmap="viridis")
                no_image = self.axes[1].imshow(pheromone_no, aspect="auto", cmap="magma")
                self.figure.colorbar(yes_image, ax=self.axes[0], label="YES pheromone")
                self.figure.colorbar(no_image, ax=self.axes[1], label="NO pheromone")
                self.images = (yes_image, no_image)
            else:
                self.images[0].set_data(pheromone_yes)
                self.images[0].autoscale()
                self.images[1].set_data(pheromone_no)
                self.images[1].autoscale()
            self.figure.canvas.draw_idle()
            self.figure.canvas.flush_events()
            plt.pause(0.01)
            return

        if self.axis is None:
            return

        if self.mode == "yes":
            data = pheromone_yes
            title = "Live pheromone heatmap: maintenance choice"
            cmap = "viridis"
        elif self.mode == "no":
            data = pheromone_no
            title = "Live pheromone heatmap: no-maintenance choice"
            cmap = "magma"
        else:
            data = [
                [yes_value - no_value for yes_value, no_value in zip(yes_row, no_row)]
                for yes_row, no_row in zip(pheromone_yes, pheromone_no)
            ]
            title = "Live pheromone heatmap: yes minus no"
            cmap = "coolwarm"

        if self.image is None:
            self.image = self.axis.imshow(data, aspect="auto", cmap=cmap)
            self.figure.colorbar(self.image, ax=self.axis, label="Pheromone level")
        else:
            self.image.set_data(data)
            self.image.autoscale()

        self.axis.set_title(title)
        self.figure.canvas.draw_idle()
        self.figure.canvas.flush_events()
        plt.pause(0.01)

    def finalize(self) -> None:
        if self.show_window:
            plt.ioff()


class ProgressTracker:
    def __init__(
        self,
        convergence_plotter: LivePlotter | None = None,
        pheromone_plotter: LivePheromonePlotter | None = None,
    ) -> None:
        self.convergence_plotter = convergence_plotter
        self.pheromone_plotter = pheromone_plotter

    def update(
        self,
        history: list[dict[str, int | float | None]],
        pheromone_yes: Sequence[Sequence[float]],
        pheromone_no: Sequence[Sequence[float]],
    ) -> None:
        if self.convergence_plotter is not None:
            self.convergence_plotter.update(history)
        if self.pheromone_plotter is not None:
            self.pheromone_plotter.update(pheromone_yes, pheromone_no, history)

    def finalize(self) -> None:
        if self.convergence_plotter is not None:
            self.convergence_plotter.finalize()
        if self.pheromone_plotter is not None:
            self.pheromone_plotter.finalize()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Operational-hours generator maintenance scheduling based on the PDF method.",
    )
    parser.add_argument("--input", help="Path to a JSON case file.")
    parser.add_argument("--output", default="solution.json", help="Path to write the solution JSON.")
    parser.add_argument("--demo-case", help="Write a demo input case to the provided path and exit.")
    parser.add_argument("--demo-units", type=int, default=4, help="Number of units to generate for the built-in demo case.")
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--ants", type=int, default=16)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--show-progress", action="store_true", help="Print the best objective value after each iteration.")
    parser.add_argument("--plot-history", help="Optional path to save a convergence plot image.")
    parser.add_argument("--live-plot", action="store_true", help="Open a live convergence chart window during optimization.")
    parser.add_argument("--live-plot-path", help="Optional image path to update after every iteration for near-live convergence viewing.")
    parser.add_argument("--live-pheromone", action="store_true", help="Open a live pheromone heatmap window during optimization.")
    parser.add_argument("--live-pheromone-path", help="Optional image path to update after every iteration for pheromone tracking.")
    parser.add_argument("--pheromone-mode", choices=["yes", "no", "diff", "both"], default="yes", help="Which pheromone values to draw.")
    parser.add_argument("--annotate-pheromone", action="store_true", help="Write pheromone values inside heatmap cells. Best for small demo cases.")
    args = parser.parse_args()

    if args.demo_case:
        save_case(build_demo_case(args.demo_units), args.demo_case)
        print(f"demo case written to {args.demo_case}")
        return

    if args.input:
        case = load_case(args.input)
    else:
        case = build_demo_case(args.demo_units)

    progress_tracker = None
    if args.live_plot or args.live_plot_path or args.live_pheromone or args.live_pheromone_path:
        progress_tracker = ProgressTracker(
            convergence_plotter=LivePlotter(image_path=args.live_plot_path, show_window=args.live_plot)
            if args.live_plot or args.live_plot_path
            else None,
            pheromone_plotter=LivePheromonePlotter(
                image_path=args.live_pheromone_path,
                show_window=args.live_pheromone,
                mode=args.pheromone_mode,
                annotate=args.annotate_pheromone,
            )
            if args.live_pheromone or args.live_pheromone_path
            else None,
        )

    solution = solve_gms_with_aco(
        case,
        ACOConfig(
            iterations=args.iterations,
            ants_per_iteration=args.ants,
            seed=args.seed,
        ),
        progress_callback=None if progress_tracker is None else progress_tracker.update,
    )

    if progress_tracker is not None:
        progress_tracker.finalize()

    if args.show_progress:
        for item in solution.metadata.get("iteration_history", []):
            print(
                json.dumps(
                    {
                        "iteration": item["iteration"],
                        "iteration_best_cost": item["iteration_best_cost"],
                        "global_best_cost": item["global_best_cost"],
                        "feasible_ants": item["feasible_ants"],
                    }
                )
            )

    save_solution(solution, args.output)
    if args.plot_history:
        save_convergence_plot(solution, args.plot_history)
    print(json.dumps({
        "objective_cost": solution.objective_cost,
        "output": str(args.output),
        "solver": solution.metadata.get("solver"),
    }, indent=2))


if __name__ == "__main__":
    main()
