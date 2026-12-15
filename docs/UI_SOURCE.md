# UI source and restoration

Source: https://github.com/BL-Arpit/AI.DO_Onboarding/tree/RBAC-vision

Commit: `7bcc883878559c8c042ba5e3ad8bbd4bffa973b2` (`Added: Full chat feature`).

The production entry is `frontend/src/main.jsx`, copied from this branch and adapted at the request/result boundary. The branch's `frontend/src/style.css` is retained byte-for-byte as the beginning of the production stylesheet. Its dark palette, chat shell, agent selector, welcome area, composer, icons and + action menu remain the UI baseline.

Original main.jsx SHA-256: `fda18486ee61c344c9320bed2fb267a3a2182cb18d63bc926f071e34863979d1`.

Original style.css SHA-256: `fe6b79b33c57ed0f622c3f7c237903abcb9b8d70707fb17ca1cb3aee2034599c`.

Changes from the reference: remove the account rail; place Sign out beneath the composer; bind requests to the authenticated agent runtime; adapt review/result cards to the reference card classes; apply plain assistant text; recognize approver roles; preserve server password-length requirements. No history picker or multi-chat navigation is added.

The user clarified that the intended behavior is one ongoing chat. `/api/conversation-home` supplies a stable, private conversation per user/company. Its timeline reads original Mongo/private archive messages and earlier runtime SQL messages in place. New replies are appended to the ongoing conversation. Source messages are not migrated or deleted, and old pending confirmations are not reactivated.

The older AgentWorkspace components remain compatibility source modules; they are not mounted or imported by the restored production entry. The application was not pushed to GitHub or deployed to Render.
