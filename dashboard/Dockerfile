# Image du tableau de bord (D25) : Python, le package power_forecast et Streamlit.
# Ni Airflow, ni dbt, ni LightGBM, ni MLflow : il ne fait que lire la base et des fichiers.
FROM python:3.12-slim

WORKDIR /opt/project
COPY requirements.txt pyproject.toml ./
COPY src/ src/
# Mêmes versions qu'en développement : requirements.txt sert de fichier de contraintes
# (pip refuse les extras comme psycopg[binary] dans des contraintes : on les retire).
RUN sed 's/\[.*\]//' requirements.txt > /tmp/constraints.txt \
    && pip install --no-cache-dir -e ".[dashboard]" -c /tmp/constraints.txt

COPY .streamlit/ .streamlit/
COPY dashboard/ dashboard/
RUN useradd --create-home dashboard  # jamais root : il ne fait que lire
USER dashboard
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "dashboard/app.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--server.runOnSave=false"]
