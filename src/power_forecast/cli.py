"""Point d'entrée en ligne de commande.

Exemples :
    python -m power_forecast.cli run --start 2022-01-01
    python -m power_forecast.cli extract --start 2025-01-01 --end 2025-01-31
    python -m power_forecast.cli transform-load --start 2025-01-01 --end 2025-01-31
    python -m power_forecast.cli train
    python -m power_forecast.cli evaluate
    python -m power_forecast.cli export-model
    python -m power_forecast.cli prepare-forecast --day 2026-12-20
    python -m power_forecast.cli predict --day 2026-12-20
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
    sub.add_parser("export-model", help="exporte le modèle « champion » de MLflow vers models/")
    for name, help_text in [
        ("prepare-forecast", "données de la prévision : temps réel, météo prévue, silver"),
        ("predict", "prévoit les 24 heures UTC d'un jour (défaut : demain)"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--day", type=date.fromisoformat, default=None, help="jour prévu, en UTC")

    args = parser.parse_args(argv)
    if args.command == "train":
        from power_forecast.model import train  # LightGBM et MLflow ne sont chargés qu'ici

        train.main()
        return
    if args.command == "evaluate":
        from power_forecast.model import evaluate

        evaluate.main(force=args.force)
        return
    if args.command == "export-model":
        from power_forecast.model import export

        export.main()
        return
    if args.command == "prepare-forecast":
        pipeline.prepare_forecast(args.day or pipeline.tomorrow_utc())
        return
    if args.command == "predict":
        from power_forecast.model import predict  # LightGBM n'est chargé qu'à la prévision

        predict.main(args.day)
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
