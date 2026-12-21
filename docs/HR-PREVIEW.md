# Review submitted documents

Sign in as an HR admin or HR verifier. Select the shield beside Employees or choose Review documents from the plus menu. Search by employee name or document type. Select a row to open a read-only page and use the arrows to move through a PDF. Expand for a larger view.

Only active, usable PDF, JPEG and PNG evidence linked to a submitted or onboarded employee is eligible. A private upload by itself stays hidden. Existing employee read permissions still apply. Previewing does not approve a document.

GET /api/hr/documents lists authorized entries. GET /api/hr/documents/{evidence_id}?page=1 returns a rendered JPEG with X-Page-Count. Each request checks the session, role, tenant, record ownership, file digest and submission status. The original upload remains unavailable through the download endpoint. Displayed pixels can still be captured.

Deploy the updated requirements and rebuild the Docker image. The standard image already includes Poppler. No database changes or model calls are required.
