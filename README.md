# Operational-hours GMS implementation

This workspace now contains a Python implementation of the method described in the PDF:

- operational-hours generator maintenance scheduling
- ant-colony-based maintenance construction
- unit-commitment heuristic with reserve-repair rules
- hourly economic dispatch for feasible online units

## Main file

See [gms_method.py](gms_method.py).

## What is implemented

The code reconstructs the paper's practical method into an executable solver:

1. Build weekly/periodic maintenance decisions from operational hours.
2. Respect per-period maintenance limits.
3. Run a unit-commitment heuristic for each hour.
4. Repair infeasible hours using reserve-oriented feasibility rules.
5. Dispatch online units with a merit-order economic dispatch.
6. Minimize maintenance, startup, fixed, and variable generation costs.

## Notes

This is a pragmatic implementation of the paper logic, not a verbatim reproduction of every equation in the MILP section.
A few feasibility details in the PDF figures were reconstructed from OCR text and implemented as practical repair heuristics.

## Quick start

Run the built-in demo case:

- `python gms_method.py --output demo_solution.json`
- `python gms_method.py --demo-units 26 --output solution_26.json`
- `python gms_method.py --demo-units 36 --output solution_36.json`

Write a demo input file:

- `python gms_method.py --demo-case example_case.json`
- `python gms_method.py --demo-units 26 --demo-case example_case_26.json`
- `python gms_method.py --demo-units 36 --demo-case example_case_36.json`

Run with your own JSON case:

- `python gms_method.py --input example_case.json --output solution.json --iterations 40 --ants 20 --seed 7`
- `python gms_method.py --input example_case.json --output solution.json --iterations 40 --ants 20 --seed 7 --show-progress --plot-history convergence.png`

## Input schema

Top-level JSON fields:

- `periods`
- `hours_per_period`
- `demand`
- `reserve`
- `max_units_on_maintenance`
- `units`

Each unit object supports:

- `name`
- `max_capacity`
- `min_capacity`
- `fixed_cost`
- `variable_cost`
- `maintenance_cost`
- `min_operating_hours_between_maintenance`
- `max_operating_hours_between_maintenance`
- `maintenance_duration_periods`
- `startup_cost`
- `min_up_time`
- `min_down_time`
- `initial_operating_hours`
- `initial_online`
- `initial_up_hours`
- `initial_down_hours`
