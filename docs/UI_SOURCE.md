# UI source and restoration

Source: https://github.com/BL-Arpit/AI.DO_Onboarding/tree/RBAC-vision

Commit: `7bcc883878559c8c042ba5e3ad8bbd4bffa973b2` (`Added: Full chat feature`).

The production entry is `frontend/src/main.jsx`, based on this branch and adapted at the request/result boundary. Its continuous chat, Onboarding selector, + menu and runtime cards remain the baseline. The requested update changes the palette to white with neutral surfaces, restrained rounded rectangles and an original AI.DO SVG logo.

Original main.jsx SHA-256: `fda18486ee61c344c9320bed2fb267a3a2182cb18d63bc926f071e34863979d1`.

Original style.css SHA-256: `fe6b79b33c57ed0f622c3f7c237903abcb9b8d70707fb17ca1cb3aee2034599c`.

Changes from the reference: remove the account rail; place authenticated identity, role/company and Sign out in the top-right header; remove starter suggestions, welcome marketing and composer helper copy; bind requests to the agent runtime; adapt result cards; apply plain assistant text; recognize checker roles; preserve server password-length requirements. There is no history picker or multi-chat navigation.

The user clarified that the intended behavior is one ongoing chat. `/api/conversation-home` supplies a stable, private conversation per user/company. Its timeline reads original Mongo/private archive messages and earlier runtime SQL messages in place. New replies are appended to the ongoing conversation. Source messages are not migrated or deleted, and old pending confirmations are not reactivated.

The older AgentWorkspace components remain compatibility source modules; they are not mounted or imported by the restored production entry. The application was not pushed to GitHub or deployed to Render.
