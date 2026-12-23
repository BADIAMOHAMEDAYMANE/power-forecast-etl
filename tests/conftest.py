from __future__ import annotations

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def _unavailable(reason: str) -> None:
    """Sans base de test : test sauté sur ta machine, mais ÉCHEC en intégration continue.

    GitHub Actions définit CI=true. Y sauter ces tests donnerait un faux vert : la CI
    annoncerait un succès sans avoir rien vérifié.
    """
    if os.getenv("CI"):
        pytest.fail(reason, pytrace=False)
    pytest.skip(reason)


@pytest.fixture(scope="session")
def engine():
    """Moteur SQLAlchemy sur la base de TEST (jamais la vraie)."""
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        _unavailable("TEST_DATABASE_URL non défini (voir .env.example)")
    eng = create_engine(url, future=True)
    try:
        with eng.begin() as conn:
            # Schéma et migrations, dans l'ordre (000 crée la base de test elle-même : sauté).
            for script in sorted((ROOT / "sql").glob("0*.sql"))[1:]:
                conn.execute(text(script.read_text()))
    except Exception as exc:  # base éteinte, mauvais mot de passe...
        _unavailable(f"PostgreSQL de test injoignable : {exc}")
    yield eng
    eng.dispose()


@pytest.fixture
def clean_db(engine):
    """Vide les tables silver avant chaque test d'intégration."""
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE silver.consumption_hourly, silver.weather_hourly"))
    return engine
