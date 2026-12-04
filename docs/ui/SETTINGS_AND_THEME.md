# Settings flow and Stitch palette update

## What changed

The supplied Stitch HTML and AI.DO design-system Markdown were read as visual references. This release uses their warm linen (#FFF8EF), soft linen (#F9F3E9), white (#FFFFFF), terracotta (#8F4227 / #AE593D), teal (#006460), Gelasio headings, Lato body text and Source Code Pro editor typography. Fonts are bundled locally with their licenses; no Google Fonts or Tailwind CDN script is required. The reference navigation, mock data, artifact layout and inline JavaScript were not copied.

Existing role permissions, Google sign-in, document processing, offers and server confirmation APIs are unchanged. UMANG remains unfinished and disabled.

## One way to edit settings

As super admin, use **+ → Onboarding settings**. The old duplicate Configure company / Configure onboarding actions are combined when Markdown configuration is enabled. The existing chat setup-choice card also points to this same editor.

The latest saved Markdown loads automatically. You can upload a replacement .md file or edit the file text, then click **Save settings → Save**. The server still checks required fields, permissions and schema compatibility automatically. **Keep editing** cancels the prepared change without applying it. There is no separate Validate or Review step in the settings UI.

After saving, the editor collapses to **Settings saved** with the saved version. Later chat turns render below it. An unsaved editor also stays at the position where it was opened, including in an initially empty chat. Saving no longer reloads/replaces the entire conversation. These settings cards are session-local UI; the saved Markdown and versions persist in SQL and can be reopened after refresh.

## Past settings are separate

Use **+ → Past settings** to see previous files. **View file** and **Download file** do not change current settings. **Use these settings → Use settings** prepares and confirms an older file through the existing migration safeguards; it cannot silently replace data. The technical rollback endpoint is retained internally, but the interface does not call this action Review rollback.

## Apply

Copy the complete frontend and built React files from the UI update ZIP, commit, push and redeploy Render. The full-project ZIP is an alternative. Keep FEATURE_COMPANY_CONFIG_MD=true for the unified file-based setup. No new environment values or database migration are required for this UI update. Do not purge just to install it.

Frontend tests cover the previous login/offer/directory scenarios plus fixed message order before and after saving, an empty conversation, one setup entry, persistent saved file contents, cancel-without-write and confirmation before using a past file. The production React build is checked. No Python files changed, so the backend test suite was not rerun for this UI-only change. Browser visual testing and live provider calls were not performed.

## Requested development purge (optional, destructive)

The purge has NOT been run against your Render service. To deliberately start fresh, add these in Render Environment:

```dotenv
AIDO_RESET_ID=dev-stitch-reset-20261204-01
AIDO_RESET_CONFIRM=DELETE_ALL_AIDO_DATA
```

Keep SUPER_ADMIN_EMAIL and SUPER_ADMIN_PASSWORD set to your intended super-admin login, and remove SUPER_ADMIN_COMPANY_ID if present. Keep SQL/Mongo/Qdrant connections and provider credentials. Save and redeploy. This resets application users, company setup, employee documents, offers, chats and the configured application vector collections. It does not delete your cloud accounts or API keys.

Wait for `AI.DO reset completed. Configured super admin will be recreated at startup.` Then remove BOTH AIDO_RESET_ID and AIDO_RESET_CONFIRM and redeploy again. Log in as the configured super admin and register/setup the company afresh. If reset fails, retry with the SAME reset ID; a completed ID is intentionally idempotent and will not purge again.
