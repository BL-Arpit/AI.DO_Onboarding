# Apply settings flow and Stitch palette fix

Copy frontend/, app/ and docs/ from this ZIP into your repository root, replacing matching files. Commit/push and redeploy your Render service. The entire current frontend is included so it works with either the previous offer build or light UI build. No Python files change.

Keep your existing environment values, including FEATURE_COMPANY_CONFIG_MD=true. No purge is needed to install this update. Optional destructive development purge instructions are in docs/ui/SETTINGS_AND_THEME.md. No live purge has been run.

Fixed: settings stay in their original chat position; saved editor becomes a short receipt; Onboarding settings is the only setup action; Past settings is separate; file checks are automatic; Save/Keep editing replace Review/Validate/Rollback labels. Supplied Stitch palette and locally bundled fonts are applied without importing its navigation.

16 UI tests passed and the production build passed. Browser visual/live provider testing was not performed.

Delete these superseded built asset files if they exist (only these exact filenames):

- app/static/react/assets/FeaturePanels-DiwbabIO.js
- app/static/react/assets/FeaturePanels-FUMM5fOF.js
- app/static/react/assets/SheetViewer-BCeytoos.js
- app/static/react/assets/SheetViewer-Bg7NqYjb.js
- app/static/react/assets/index-B_IUFTlQ.css
- app/static/react/assets/index-CaAwAyFO.js
- app/static/react/assets/index-D_KhsGGf.css
- app/static/react/assets/index-SHmYNSrU.js
