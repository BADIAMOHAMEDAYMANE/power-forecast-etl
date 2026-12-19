"""Point d'entrée en ligne de commande.

Exemples :
    python -m power_forecast.cli run --start 2022-01-01
    python -m power_forecast.cli extract --start 2025-01-01 --end 2025-01-31
    python -m power_forecast.cli transform-load --start 2025-01-01 --end 2025-01-31
    python -m power_forecast.cli train
    python -m power_forecast.cli evaluate
"""

from __future__ import annotations

import argparse
from datetime import date

from power_forecast import pipeline

WEATHER_SOURCES = ["previous_runs", "historical_forecast", "archive", "forecast"]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="power_forecast")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("extract", "transform-load", "run"):
        p = sub.add_parser(name)
        p.add_argument("--start", type=date.fromisoformat, required=True)
        p.add_argument("--end", type=date.fromisoformat, default=date.today())
        # Par défaut, la météo d'entraînement : la prévision émise la veille (D15).
        p.add_argument("--weather-source", choices=WEATHER_SOURCES, default="previous_runs")
    sub.add_parser("train", help="entraîne sur 2022-2024, compare sur la validation 2025 (MLflow)")
    p = sub.add_parser("evaluate", help="évaluation finale sur le test 2026, une seule fois (D21)")
    p.add_argument("--force", action="store_true", help="réévaluer malgré une première évaluation")

    args = parser.parse_args(argv)
    if args.command == "train":
        from power_forecast.model import train  # LightGBM et MLflow ne sont chargés qu'ici

        train.main()
        return
    if args.command == "evaluate":
        from power_forecast.model import evaluate

        evaluate.main(force=args.force)
        return
    if args.start > args.end:
        parser.error("--start doit être antérieur ou égal à --end")

    step = {
        "extract": pipeline.extract,
        "transform-load": pipeline.transform_load,
        "run": pipeline.run,
    }[args.command]
    step(args.start, args.end, args.weather_source)


if __name__ == "__main__":
    main()
