# Excel workspace

Upload a workbook through + → Upload document → Upload. The first sheet opens beside chat. Search uses saved rows, Enter and Shift+Enter move vertically, and Tab moves between cells. Use the expand button for a full view or open the saved version in a new tab. Reopen any saved version from its chat message.

Each save creates a separate private revision. Another tab stays on its original version. Saving does not import employees or change the original file. The editor works on extracted values, not formatting, formulas, macros or extra sheets. Use unique headers. Up to 2,000 nonempty data rows, 100 columns, 10 MB per upload and 2,000 edited cells per save are supported within the request size limit. Import up to 100 employees at a time.

Review with AI checks all rows locally for missing required fields and duplicate emails. Only the counts, row numbers, missing field names and up to twelve issue examples are used as review context. No tools are available to that review. Ordinary chat can request authorized cell data through read_file in bounded batches. Ask for an import explicitly and check the proposed changes before confirming.

GET /api/sheets/{key} returns extracted data to the uploader. POST /api/sheets/{key}/revisions accepts thread_id and edits with zero-based row, column key and string value. Session, ownership and CSRF checks apply. Raw uploads are excluded from the download route. Authorized users can still copy visible values. Generated offer artifacts retain separate access.

Groq and Ollama use a shared estimated turn budget of 20,000 tokens and a response cap of 1,200 per model call. GROQ_TURN_TOKENS and GROQ_OUTPUT_TOKENS can lower those defaults. These settings do not enforce account-wide daily or per-minute quotas.
