# Validation — AI.DO Agentic Full

Validated 14 December 2026 with Python 3.12 on Linux.

| Check | Result |
| --- | --- |
| Backend: `RUN_LOCAL_POSTGRES=1 pytest -q` | **83 passed**, 0 failed, 0 skipped |
| Frontend: `npm test` | **15 passed** across 3 files |
| Frontend: `npm run build` | Passed; built assets included |
| Python: `ruff check app tests scripts` | Passed |
| Python: `python -m compileall -q app scripts` | Passed |
| Real local OCR | Tesseract extracted synthetic PAN data through the full pipeline |
| Database migration | SQLite and real local PostgreSQL checks passed |
| Source preservation | All 117 original Python files and all original backend/frontend tests retained |
| Setup helper | Generated random credentials and refused to overwrite existing .env |
| Compose and deployment JSON | Parsed successfully; Docker runtime not exercised |

Two upstream test deprecation warnings remain (AnyIO/pytest and Starlette/httpx); they did not fail tests.

The original 74-test backend suite is retained. Nine restoration tests were added, including generic model transport, typed runtime settings, pipeline separation, local OCR, context behavior and master workbook access. The frontend includes one additional test for the master workbook link.

External services were not called with real account credentials. Model-provider HTTP is replayed with synthetic responses; invitation/offer delivery is mocked; cloud OCR responses are mocked; conversation tests use mongomock. Qdrant/encoder retrieval and Google/Gmail/model deployment connectivity remain configuration checks for the operator. No real-browser acceptance suite or Docker build/run was performed here.

The supported older SQL layouts were tested; this does not claim arbitrary database schema compatibility. The compact package's different SQLite schema is not directly interchangeable with the full application's database.
