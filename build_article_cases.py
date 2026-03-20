from __future__ import annotations

import json
import random
from pathlib import Path


WEEKLY_PEAK_PERCENT = [
    86.2, 90.0, 87.8, 83.4, 88.0, 84.1, 83.2, 80.6, 74.0, 73.7, 71.5, 72.7, 70.4,
    75.0, 72.1, 80.0, 75.4, 83.7, 87.0, 88.0, 85.6, 81.1, 90.0, 88.7, 89.6, 86.1,
    75.5, 81.6, 80.1, 88.0, 72.2, 77.6, 80.0, 72.9, 72.6, 70.5, 78.0, 69.5, 72.4,
    72.4, 74.3, 74.4, 80.0, 88.1, 88.5, 90.9, 94.0, 89.0, 94.2, 97.0, 100.0, 95.2,
]

DAILY_PEAK_PERCENT = {
    "Monday": 93.0,
    "Tuesday": 100.0,
    "Wednesday": 98.0,
    "Thursday": 96.0,
    "Friday": 94.0,
    "Saturday": 77.0,
    "Sunday": 75.0,
}

HOURLY_PEAK_PERCENT = {
    "winter": {
        "weekday": [67, 63, 60, 59, 59, 60, 74, 86, 95, 96, 96, 95, 95, 95, 93, 94, 99, 100, 100, 96, 91, 83, 73, 63],
        "weekend": [78, 72, 68, 66, 64, 65, 66, 70, 80, 88, 90, 91, 90, 88, 87, 87, 91, 100, 99, 97, 94, 92, 87, 81],
    },
    "summer": {
        "weekday": [64, 60, 58, 56, 56, 58, 64, 76, 87, 95, 99, 100, 99, 100, 100, 97, 96, 96, 93, 92, 92, 93, 87, 72],
        "weekend": [74, 70, 66, 65, 64, 62, 62, 66, 81, 86, 91, 93, 93, 92, 91, 91, 92, 94, 95, 95, 100, 93, 88, 80],
    },
    "spring_fall": {
        "weekday": [63, 62, 60, 58, 59, 65, 72, 85, 95, 99, 100, 99, 93, 92, 90, 88, 90, 92, 96, 98, 96, 90, 80, 70],
        "weekend": [75, 73, 69, 66, 65, 65, 68, 74, 83, 89, 92, 94, 91, 90, 90, 86, 85, 88, 92, 100, 97, 95, 90, 85],
    },
}

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


A4_UNITS = [
    [1, 24.389, 25.547, 2.4, 12, 1, 1, -1, 255470, 1000],
    [2, 24.411, 25.675, 2.4, 12, 1, 1, -1, 256750, 800],
    [3, 24.638, 25.803, 2.4, 12, 1, 1, -1, 258030, 1200],
    [4, 24.761, 25.932, 2.4, 12, 1, 1, -1, 259320, 1300],
    [5, 24.888, 26.061, 2.4, 12, 1, 1, -1, 260610, 2100],
    [6, 117.755, 37.551, 4, 20, 1, 1, -1, 375510, 100],
    [7, 118.108, 37.664, 4, 20, 1, 1, -1, 376640, 1900],
    [8, 118.458, 37.777, 4, 20, 1, 1, -1, 377770, 1900],
    [9, 118.821, 37.890, 4, 20, 1, 1, -1, 378900, 800],
    [10, 81.136, 13.327, 15.2, 76, 3, 2, 3, 133270, 540],
    [11, 81.298, 13.354, 15.2, 76, 3, 2, 3, 133540, 800],
    [12, 81.464, 13.381, 15.2, 76, 3, 2, 3, 133810, 3100],
    [13, 81.626, 13.407, 15.2, 76, 3, 2, 3, 134070, 2300],
    [14, 217.895, 18.0, 25, 100, 4, 2, -3, 180000, 200],
    [15, 218.335, 18.1, 25, 100, 4, 2, -3, 181000, 600],
    [16, 218.775, 18.2, 25, 100, 4, 7, -3, 182000, 1800],
    [17, 142.735, 10.694, 54.25, 155, 5, 3, 5, 106940, 900],
    [18, 143.029, 10.715, 54.25, 155, 5, 3, 5, 107150, 1200],
    [19, 143.318, 10.737, 54.25, 155, 5, 3, 5, 107370, 300],
    [20, 143.597, 10.758, 54.25, 155, 5, 3, 5, 107580, 500],
    [21, 259.131, 23.0, 68.95, 197, 5, 10, -4, 230000, 2000],
    [22, 259.649, 23.1, 68.95, 197, 5, 4, -4, 231000, 3450],
    [23, 260.176, 23.2, 68.95, 197, 5, 4, -4, 232000, 1000],
    [24, 177.058, 10.862, 140, 350, 8, 5, 10, 108620, 700],
    [25, 310.002, 7.492, 100, 400, 8, 5, 10, 74920, 500],
    [26, 311.910, 7.503, 100, 400, 8, 5, 10, 75030, 1450],
]

A5_UNITS = [
    [1, 24.38, 25.5, 2.4, 12, 1, 1, -1, 24380, 1000],
    [2, 118.9, 37.9, 4, 20, 1, 1, -1, 118900, 800],
    [3, 118.45, 37.7, 4, 20, 1, 1, -1, 118450, 1200],
    [4, 118.9, 37.9, 4, 20, 1, 1, -1, 118900, 1300],
    [5, 119.45, 38.7, 4, 20, 1, 1, -1, 119450, 2100],
    [6, 117.75, 37.5, 4, 20, 1, 1, -1, 117750, 100],
    [7, 118.10, 37.66, 4, 20, 1, 1, -1, 118100, 1900],
    [8, 81.8, 13.5, 15.2, 76, 3, 2, -1, 81800, 1900],
    [9, 81.13, 13.32, 15.2, 76, 3, 2, -1, 81130, 800],
    [10, 81.29, 13.35, 15.2, 76, 3, 2, 3, 81290, 540],
    [11, 81.62, 13.4, 15.2, 76, 3, 2, 3, 81620, 800],
    [12, 217.89, 18.0, 25, 100, 4, 2, 3, 217890, 3100],
    [13, 219.77, 18.6, 25, 100, 4, 2, 3, 219770, 2300],
    [14, 218.33, 18.1, 25, 100, 4, 2, -3, 218330, 200],
    [15, 216.77, 18.2, 25, 100, 4, 2, -3, 216770, 600],
    [16, 218.77, 18.2, 25, 100, 4, 2, -3, 218770, 1800],
    [17, 216.775, 17.2, 25, 100, 4, 2, 5, 216775, 900],
    [18, 218.775, 19.2, 25, 100, 4, 2, 5, 218775, 1200],
    [19, 143.02, 10.71, 54.25, 155, 5, 3, 5, 143020, 300],
    [20, 143.31, 10.73, 54.25, 155, 5, 3, 5, 143310, 500],
    [21, 143.59, 10.75, 54.25, 155, 5, 3, -4, 143590, 2000],
    [22, 259.13, 23.0, 68.95, 197, 5, 4, -4, 259130, 3450],
    [23, 259.64, 23.1, 68.95, 197, 5, 4, -4, 259640, 1000],
    [24, 260.17, 23.2, 68.95, 197, 5, 4, 10, 260170, 700],
    [25, 260.57, 23.4, 68.95, 197, 5, 4, 10, 260570, 500],
    [26, 261.17, 23.5, 68.95, 197, 5, 4, 10, 261170, 1450],
    [27, 260.07, 23.04, 68.95, 197, 5, 4, 10, 260070, 1900],
    [28, 176.05, 10.84, 140, 350, 8, 5, 10, 176050, 800],
    [29, 177.05, 10.86, 140, 350, 8, 5, 10, 177050, 300],
    [30, 176.05, 10.66, 140, 350, 8, 5, 10, 176050, 500],
    [31, 177.95, 10.96, 140, 350, 8, 5, 10, 177950, 2000],
    [32, 310.0, 7.49, 100, 400, 8, 5, 10, 310000, 3450],
    [33, 311.9, 7.5, 100, 400, 8, 5, 10, 311900, 200],
    [34, 312.9, 7.51, 100, 400, 8, 5, 10, 312900, 600],
    [35, 314.9, 7.53, 100, 400, 8, 5, 10, 314900, 1800],
    [36, 313.9, 7.61, 100, 400, 8, 5, 10, 313900, 900],
]


def season_for_week(week_number: int) -> str:
    if 1 <= week_number <= 8 or 44 <= week_number <= 52:
        return "winter"
    if 18 <= week_number <= 30:
        return "summer"
    return "spring_fall"


def day_type(day_name: str) -> str:
    return "weekend" if day_name in {"Saturday", "Sunday"} else "weekday"


def build_hourly_demand(annual_peak_mw: float) -> list[list[float]]:
    demand: list[list[float]] = []
    for week_index, weekly_percent in enumerate(WEEKLY_PEAK_PERCENT, start=1):
        season = season_for_week(week_index)
        week_values: list[float] = []
        weekly_peak_mw = annual_peak_mw * weekly_percent / 100.0
        for day_name in DAYS:
            daily_peak_mw = weekly_peak_mw * DAILY_PEAK_PERCENT[day_name] / 100.0
            hourly_factors = HOURLY_PEAK_PERCENT[season][day_type(day_name)]
            for hourly_percent in hourly_factors:
                week_values.append(round(daily_peak_mw * hourly_percent / 100.0, 3))
        demand.append(week_values)
    return demand


def build_reserve(demand: list[list[float]], factor: float = 0.05) -> list[list[float]]:
    return [[round(value * factor, 3) for value in week] for week in demand]


def build_units(raw_units: list[list[float]], min_hours: int, max_hours: int, startup_seed: int) -> list[dict[str, float | int | bool | str]]:
    rng = random.Random(startup_seed)
    units: list[dict[str, float | int | bool | str]] = []
    for unit_id, cfx, cp, pmin, pmax, up, down, ini_hours, cm, sini in raw_units:
        unit = {
            "name": f"U{int(unit_id)}",
            "max_capacity": pmax,
            "min_capacity": pmin,
            "fixed_cost": cfx,
            "variable_cost": cp,
            "maintenance_cost": cm,
            "min_operating_hours_between_maintenance": min_hours,
            "max_operating_hours_between_maintenance": max_hours,
            "maintenance_duration_periods": 2,
            "startup_cost": round(rng.uniform(100.0, 200.0), 3),
            "min_up_time": int(up),
            "min_down_time": int(down),
            "initial_operating_hours": int(sini),
            "initial_online": ini_hours >= 0,
            "initial_up_hours": int(ini_hours) if ini_hours >= 0 else 0,
            "initial_down_hours": abs(int(ini_hours)) if ini_hours < 0 else 0,
        }
        units.append(unit)
    return units


def build_case(name: str, raw_units: list[list[float]], annual_peak_mw: float, min_hours: int, max_hours: int, startup_seed: int) -> dict:
    demand = build_hourly_demand(annual_peak_mw)
    reserve = build_reserve(demand)
    return {
        "metadata": {
            "source": "Fattahi et al. (2014), Appendix A + IEEE-RTS demand tables",
            "case_name": name,
            "annual_peak_mw": annual_peak_mw,
            "maintenance_window_hours": [min_hours, max_hours],
            "assumptions": [
                "Startup costs are not listed in the paper tables; they are generated uniformly in [100, 200] with a fixed seed.",
                "OCR artifacts in Table A5 were reconstructed conservatively from the appendix text.",
            ],
            "startup_seed": startup_seed,
        },
        "periods": 52,
        "hours_per_period": 168,
        "demand": demand,
        "reserve": reserve,
        "max_units_on_maintenance": [3 for _ in range(52)],
        "units": build_units(raw_units, min_hours, max_hours, startup_seed),
    }


def main() -> None:
    root = Path(__file__).resolve().parent
    case_26 = build_case("article_26_units_window_2000_3500", A4_UNITS, 2850.0, 2000, 3500, 2014)
    case_36 = build_case("article_36_units_window_2000_3500", A5_UNITS, 5850.0, 2000, 3500, 2014)

    path_26 = root / "article_case_26_2000_3500.json"
    path_36 = root / "article_case_36_2000_3500.json"
    path_26.write_text(json.dumps(case_26, indent=2), encoding="utf-8")
    path_36.write_text(json.dumps(case_36, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "generated": [str(path_26), str(path_36)],
                "hours_per_case": 52 * 168,
                "units": {"26_case": len(case_26["units"]), "36_case": len(case_36["units"])},
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
