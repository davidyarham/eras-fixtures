# Eras Football fixtures

Fixtures, results and league tables for the clubs in the Eras Football app, one file per club in `data/`
(served by GitHub Pages at `https://<owner>.github.io/eras-fixtures/data/<club>.json`). Fetched every four hours
from [API-Football](https://www.api-football.com) by `fetch.py` (`.github/workflows/update.yml`); the API key is
the `API_FOOTBALL_KEY` repository secret. Data only: no app code lives here.
