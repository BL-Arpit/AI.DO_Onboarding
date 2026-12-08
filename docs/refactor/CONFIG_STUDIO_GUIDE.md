# Review the experimental Config Studio

Use a disposable database and a super-admin account. The experimental switch is
`FEATURE_AGENT_V2=true`; keep it false for production until the cutover report is
complete. Put the provider key in the environment only. Guided editing, previews
and confirmation work without a model; chat-assisted changes need the provider.

1. Open **Actions and attachments → Config Studio**.
2. In **Employee details**, choose **+ Emergency contact**. Change its name/type,
   Required and Private as needed. Guided renames retain the saved field identity.
3. Review the live employee form, checklist, tracker and list headers. The right
   preview shows the draft; it is not yet saved.
4. Read **Here is what I understood**, **What this changes**, and any questions.
   Resolve rename uncertainty with the offered answer. Publishing is disabled
   while errors or unresolved questions remain.
5. Choose **Review and publish**, then **Confirm** on the shared proposal card.
   Cancel discards that proposal. Saved versions can be proposed for Undo for
   seven days; undo is another reviewed publish.
6. Sign in as an authorized HR account and open **Employee records**. The new
   create form uses published fields. Lists and downloads recheck the catalog and
   permissions on every read.

To hide a detail, use **Hide** and review its affected employee count. Values remain
stored. **Hidden items → Restore** brings its identity back through the same publish
pipeline. Renaming changes the label, not the stored key. Existing missing required
values appear in the impact preview; no data is invented to fill them.

The raw Markdown tab is the same draft, not another runtime schema. Missing sections
retain safe defaults; explicitly removing required Name or Email is rejected.
Keep one item per line. Supported field hints include required, private, number,
date, email, phone, yes/no and choose from. Unknown or uncertain names are reviewed.

The canonical rules table exposes role, resource, action, scope and privacy grants.
The guided permissions section edits this matrix. It does not automatically grant
a new role access to retained legacy features. Natural rule sentences currently
need reviewed normalization; they do not silently become permissions.

Document and step configuration previews compile to metadata, but the entire old
upload/review/letter workflow is not yet migrated. Offer letter editing, complete
step-mapping controls and a full in-app notification inbox remain incomplete.
See `IMPLEMENTATION_REPORT.md` before reviewing this as a production replacement.
