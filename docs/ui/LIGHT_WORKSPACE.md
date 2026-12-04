# Light onboarding workspace

This release changes the React frontend only. It retains the offer-letter, Google authentication, schema, employee and role logic from commit 37172ed. It does not reset data, change API credentials or enable features automatically.

## Changes

- Warm white surfaces, charcoal text, restrained terracotta accents and editorial headings inspired by conversational interfaces. No sparkle icons; Phosphor replaces Lucide with a consistent icon vocabulary.
- Google sign-in is part of the login card rather than a floating link. Google branding, email/password alternatives, password visibility controls, invitation activation and temporary-password change share the light design.
- HR results use an HR administrator table. Employee results use a separate employee table with name, work email, phone, status and the existing View action. Tables scroll horizontally on small screens. No new data or permissions are introduced.
- Super-admin **+ → Configure company** opens the existing validated Markdown configuration inside the conversation, alongside prior messages and the composer. It is not a modal, new browser window or separate chat. Validation, server-owned confirmation and version history remain unchanged.
- Chat list results no longer automatically open the spreadsheet side pane. The explicit Open spreadsheet action remains available.
- Unnecessary badge/pill backgrounds are removed. Logout remains at the bottom left.

## Apply

Copy this release into your existing repository, commit, push and redeploy the Render Docker service. The Dockerfile builds the React app. Keep existing environment values. In particular, FEATURE_GOOGLE_LOGIN controls the Google button and FEATURE_COMPANY_CONFIG_MD controls inline Markdown configuration. These flags have not been renamed.

No database purge or schema migration is needed for this frontend update. Do not add reset variables to apply it.

## Checks

`cd frontend && npm ci && npm test && npm run build`

Ten React interaction tests cover login payloads, password change, Google button gating, directory separation, empty/busy tables, inline configuration, existing offer controls and restricted onboarding. Production Vite build passes. Python source and backend behavior were not changed; the Python suite was not rerun for this frontend-only release. Actual browser visual/layout testing and live OAuth were not available here; verify on your staging URL at desktop/mobile sizes.
