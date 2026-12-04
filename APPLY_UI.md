# Apply the light UI update

For the previous complete offer-letter build (37172ed). Copy app/, frontend/ and docs/ from this ZIP into your repository root, replacing matching files. Commit, push and redeploy Render; Docker builds React automatically. No backend files, database reset or new environment values are needed. Keep your existing Google and feature flags.

Remove these superseded built assets (only these filenames):

- app/static/react/assets/FeaturePanels-FUMM5fOF.js
- app/static/react/assets/SheetViewer-Bg7NqYjb.js
- app/static/react/assets/index-CaAwAyFO.js
- app/static/react/assets/index-D_KhsGGf.css

Checks: 10 React tests passed; production Vite build passed. No Python source changed. Browser visual/live OAuth tests were unavailable. See docs/ui/LIGHT_WORKSPACE.md.
