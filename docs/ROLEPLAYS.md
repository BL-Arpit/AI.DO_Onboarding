# Acceptance role plays

1. New super admin: Register BridgeLabz -> confirm -> provide Arpit Sahu and owner email -> confirm. Verify only one owner and company exist. A second company or owner invitation fails.
2. Owner: invite Sooryavanshi at rishikesh.kharade@example.org -> confirm -> change Sooryavanshi to Rishikesh Kharade -> confirm. Ask “what is my name” and “who is owner”: Arpit remains owner; Rishikesh is HR. Equal names are allowed, roles are determined by IDs.
3. Owner edits employee name -> confirm; HR edits employee name -> confirm. Owner/HR attempts to edit owner fail. Employee requests correction; HR reviews it separately. No changes on a mere status question.
4. HR asks for owner/admin context: denied. Employee asks for another employee: denied. Owner context query always includes company filter. Same names in another company cannot become write targets.
5. Simulate Groq rate limit: common identity questions still read SQL. Free-form mutations may wait for Groq; never report an update without a committed handler result.
6. Simulate Qdrant outage during rename: SQL change succeeds, outbox retains retry. On recovery, reindex. Old vector signatures never return stale SQL names. Raw documents and private chats never enter the business index.

Automated tests use real application authentication and SQL against SQLite, mocked Mongo/email/OCR, and controlled model/Qdrant responses. They are not a live Groq capability benchmark or a PostgreSQL deployment validation.
