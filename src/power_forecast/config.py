"""Configuration : chemins, variables d'environnement et liste des villes météo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / os.getenv("DATA_DIR", "data")
BRONZE_DIR = DATA_DIR / "bronze"  # données brutes, jamais modifiées après écriture
CITIES_FILE = ROOT / "config" / "cities.yaml"


@dataclass(frozen=True)
class City:
    name: str
    latitude: float
    longitude: float
    weight: float


def load_cities(path: Path = CITIES_FILE) -> list[City]:
    """Lit config/cities.yaml et renvoie la liste des villes."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    cities = [City(**c) for c in raw["cities"]]
    if not cities:
        raise ValueError(f"Aucune ville dans {path}")
    return cities


def database_url(test: bool = False) -> str:
    """URL SQLAlchemy de la base (ou de la base de test)."""
    key = "TEST_DATABASE_URL" if test else "DATABASE_URL"
    url = os.getenv(key)
    if not url:
        raise RuntimeError(f"{key} n'est pas défini : copie .env.example en .env")
    return url
