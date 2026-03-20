from __future__ import annotations

import csv
from pathlib import Path

import matplotlib.pyplot as plt


ANNUAL_PEAK_MW = 2850.0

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


def season_for_week(week_number: int) -> str:
    if 1 <= week_number <= 8 or 44 <= week_number <= 52:
        return "winter"
    if 18 <= week_number <= 30:
        return "summer"
    return "spring_fall"


def day_type(day_name: str) -> str:
    return "weekend" if day_name in {"Saturday", "Sunday"} else "weekday"


def build_hourly_rows() -> list[dict[str, float | int | str]]:
    rows: list[dict[str, float | int | str]] = []
    hour_index = 1

    for week_index, weekly_percent in enumerate(WEEKLY_PEAK_PERCENT, start=1):
        season = season_for_week(week_index)
        weekly_peak_mw = ANNUAL_PEAK_MW * weekly_percent / 100.0

        for day_name in DAYS:
            daily_peak_mw = weekly_peak_mw * DAILY_PEAK_PERCENT[day_name] / 100.0
            factors = HOURLY_PEAK_PERCENT[season][day_type(day_name)]

            for hour_of_day, hourly_percent in enumerate(factors):
                load_mw = daily_peak_mw * hourly_percent / 100.0
                rows.append(
                    {
                        "hour_index": hour_index,
                        "week": week_index,
                        "day": day_name,
                        "hour_of_day": hour_of_day,
                        "season": season,
                        "load_mw": round(load_mw, 3),
                    }
                )
                hour_index += 1

    return rows


def write_csv(rows: list[dict[str, float | int | str]], csv_path: Path) -> None:
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["hour_index", "week", "day", "hour_of_day", "season", "load_mw"])
        writer.writeheader()
        writer.writerows(rows)


def draw_plot(rows: list[dict[str, float | int | str]], image_path: Path) -> None:
    x_values = [int(row["hour_index"]) for row in rows]
    y_values = [float(row["load_mw"]) for row in rows]

    plt.figure(figsize=(16, 5))
    plt.plot(x_values, y_values, linewidth=0.75, color="#1565C0")
    plt.title("IEEE-RTS Hourly Load Through the Year")
    plt.xlabel("Hour of year (1-8736)")
    plt.ylabel("Load (MW)")
    plt.grid(True, alpha=0.25)
    plt.tight_layout()
    plt.savefig(image_path, dpi=160)
    plt.close()


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    csv_path = base_dir / "ieee_rts_hourly_load.csv"
    image_path = base_dir / "ieee_rts_hourly_load.png"

    rows = build_hourly_rows()
    write_csv(rows, csv_path)
    draw_plot(rows, image_path)

    print(
        {
            "hours": len(rows),
            "csv": str(csv_path),
            "plot": str(image_path),
            "min_load_mw": min(float(row["load_mw"]) for row in rows),
            "max_load_mw": max(float(row["load_mw"]) for row in rows),
        }
    )


if __name__ == "__main__":
    main()
