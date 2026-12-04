# Applying the rbac-config fixes

Base: `BL-Arpit/AI.DO_Onboarding`, `rbac-config`, `e27eb9831e6983cca09d4923c94e5a6c10b5997b`.

The archive includes a Git patch and the changed/new files. Apply the patch to that base checkout, or use the included files to review the changes. Do not apply both methods to the same working tree.

```bash
git switch rbac-config
git apply --check rbac-config-fixes.patch
git apply rbac-config-fixes.patch
python -m pip install -r requirements-dev.txt
cd frontend
npm ci
npm run build
npm test
cd ..
python -m pytest tests/test_roleplay_regressions.py tests/test_v2_offers.py tests/test_groq_provider.py -q
```

Rebuild the frontend before running the application or asset-serving checks. No database migration is required. Existing model/store/email credentials remain external configuration. There is no API key in this archive.

The full repository still contains the 25 documented legacy test failures; see FIXES.md and the original baseline triage. These changes do not reintroduce the removed legacy APIs merely to satisfy those old tests.
