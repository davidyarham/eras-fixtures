# Eras Football fixtures

Fixtures, results and league tables for the clubs in the Eras Football app, one file per club in `data/`
(served by GitHub Pages at `https://<owner>.github.io/eras-fixtures/data/<club>.json`, and uploaded to the Redcar Rocks
web space over SFTP when the `SFTP_HOST`, `SFTP_USER`, `SFTP_PASSWORD` and `SFTP_PATH` secrets are set). Fetched every four hours
from [API-Football](https://www.api-football.com) by `fetch.py` (`.github/workflows/update.yml`); the API key is
the `API_FOOTBALL_KEY` repository secret. Data only: no app code lives here.
