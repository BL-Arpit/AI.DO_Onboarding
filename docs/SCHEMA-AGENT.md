# Describe, review and approve

Apply over the company setup, HR preview and parser patches. Keep both reset flags unset. On deployment the included migration recognizes the original PostgreSQL users_role_check list and adds the roles required by AI.DO. It leaves other constraints alone. The application database role needs DDL privileges. No purge is required.

At first login paste company Markdown in Company setup. Include names, email addresses and roles for the owner, HR admin and verifier. Describe the records and processes you want, without SQL. The configured default model receives the submitted description and schema metadata. Do not include credentials or employee documents.

For example, “We lend staff laptops. Keep a list of laptops with serial numbers and purchase prices. Track each loan separately with the employee, laptop, issue date and actual return date.”

Choose Generate structure. Review the inferred names, data types, links, employee fields and invitations. Complete missing items in the editable draft. Review structure and approve to create tables and queue invitations. Generated references use the target record_id. Circular references are rejected. Only the approved Markdown is applied. Existing setup templates remain available without a model.

In chat use “List company tables”, then “Show” or “Count” followed by an actual table name. Direct reads return up to 25 rows. Filtered questions use the model's read tool, up to 100 rows per call. Access is limited to owners and super admins. Tenant-specific names are resolved on the server. Custom tables start empty. Data-entry workflows and imports for new services are separate work.

For changes choose + → Company setup. Describe additions, for example “Track the condition of the laptop when returned.” Review and approve the changes. Removal, renaming, type conversions and arbitrary SQL are excluded. Keep the existing table and column names. Use Edit current configuration for changes to company settings.
