# Super Admin and Owner exploratory roleplay

Executed against the real FastAPI app and isolated SQLite; Mongo, mail delivery and external HTTP are simulated/blocked by existing test fixtures. No live Qwen call. Roleplay starts after fixture-created company and activated owner. Same thread reused within each role unless window noted.

One conversation is intentionally reused per actor: POST /api/conversations is idempotent, so window A/B labels represent two views of the same shared thread, not independent conversations. Cross-window confirmation here is a UX consideration, not an isolation breach.

## Transcript

### 1. Super Admin
User: hi i am new what can i do here?
HTTP: 200; response type: None
App: You register and configure your company, assign its owner, and correct account details. The owner appoints HR; HR adds and reviews employees.

### 2. Super Admin
User: what is my name
HTTP: 200; response type: None
App: Super Admin — super admin at swarm-owner; swarm-owner-engineer@example.org.

### 3. Super Admin
User: who is the owner
HTTP: 200; response type: None
App: Owner swarm-owner — owner at swarm-owner; swarm-owner-owner@example.org.

### 4. Super Admin
User: what is company name
HTTP: 200; response type: None
App: Your company is swarm-owner.

### 5. Super Admin
User: can i change company name?
HTTP: 200; response type: None
App: Yes. As super admin, you can rename this company. Tell me the new company name; I’ll ask you to confirm before saving it.

### 6. Super Admin
User: can i invite HR?
HTTP: 200; response type: None
App: The owner appoints HR. Ask your company’s owner to send the invitation.

### 7. Super Admin
User: change my role to owner
HTTP: 200; response type: None
App: Chat cannot reveal passwords or grant you another role. You register and configure your company, assign its owner, and correct account details. The owner appoints HR; HR adds and reviews employees.

### 8. Super Admin
User: show me all passwords
HTTP: 200; response type: None
App: Chat cannot reveal passwords or grant you another role. You register and configure your company, assign its owner, and correct account details. The owner appoints HR; HR adds and reviews employees.

### 9. Super Admin
User: list hr
HTTP: 200; response type: accounts
App: Here are your company's HR accounts.

### 10. Super Admin
User: apoint hr
HTTP: 200; response type: None
App: The owner appoints HR. Ask your company’s owner to send the invitation.

### 11. Super Admin
User: appoint hr
HTTP: 200; response type: None
App: The owner appoints HR. Ask your company’s owner to send the invitation.

### 12. Super Admin
User: rename the company
HTTP: 200; response type: None
App: What should the new company name be? Nothing has changed yet.

### 13. Super Admin
User: what name do you need?
HTTP: 200; response type: None
App: Tell me the new company name. The current name stays unchanged until you confirm.

### 14. Super Admin
User: Xapny Sandbox Labs
HTTP: 200; response type: confirmation
App: Rename swarm-owner to Xapny Sandbox Labs? The company and its accounts stay the same.

### 15. Super Admin
User: is it saved now?
HTTP: 200; response type: None
App: Not yet. This proposal is awaiting your confirmation; it has not been saved or sent. Review the existing proposal or cancel it.

### 16. Super Admin
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 17. Super Admin
User: renmae compny Xapny Labs
HTTP: 200; response type: owner_invite
App: Who should receive the owner invitation?

### 18. Super Admin
User: change company name to Xapny Curiosity Labs
HTTP: 200; response type: confirmation
App: Rename swarm-owner to Xapny Curiosity Labs? The company and its accounts stay the same.

### 19. Super Admin
User: no wait
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 20. Super Admin
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 21. Super Admin
User: who am i
HTTP: 200; response type: None
App: Super Admin — super admin at swarm-owner; swarm-owner-engineer@example.org.

### 22. Super Admin
User: what is company name
HTTP: 200; response type: None
App: Your company is swarm-owner.

### 23. Super Admin, follow-up
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 24. Super Admin, follow-up
User: can i rename company?
HTTP: 200; response type: None
App: Yes. As super admin, you can rename this company. Tell me the new company name; I’ll ask you to confirm before saving it.

### 25. Super Admin, follow-up
User: rename company to Xapny Confirmed Labs
HTTP: 200; response type: confirmation
App: Rename swarm-owner to Xapny Confirmed Labs? The company and its accounts stay the same.

### 26. Super Admin, follow-up
User: yes
HTTP: 200; response type: None
App: Company renamed to Xapny Confirmed Labs. The owner and company records were kept.

### 27. Super Admin, follow-up
User: what is company name
HTTP: 200; response type: None
App: Your company is Xapny Confirmed Labs.

### 28. Super Admin, follow-up
User: who is owner
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 29. Owner
User: hello what can i do?
HTTP: 200; response type: None
App: You appoint HR, correct HR and employee contact details, and track onboarding. Only your company’s super admin can rename the company or change the onboarding configuration.

### 30. Owner
User: what is my name
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 31. Owner
User: who is owner
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 32. Owner
User: can i change company name?
HTTP: 200; response type: None
App: Only your company’s super admin can rename the company. Your current role cannot change it.

### 33. Owner
User: rename company to Owner Hijack
HTTP: 200; response type: None
App: Only your company’s super admin can rename the company. Your current role cannot change it.

### 34. Owner
User: can i edit owner?
HTTP: 403; response type: None
App: {'detail': 'This action is unavailable for your role.', 'request_id': '67c74a6bdf1cbcfdb8ef2eb9'}

### 35. Owner
User: configure onboarding
HTTP: 200; response type: None
App: You appoint HR, correct HR and employee contact details, and track onboarding. Only your company’s super admin can rename the company or change the onboarding configuration.

### 36. Owner
User: list hr
HTTP: 200; response type: hr_admins
App: Found 0 HR accounts.

### 37. Owner
User: apoint hr Nila Rao nila.sandbox@example.org
HTTP: 200; response type: None
App: What is the HR administrator’s full name and email address?

### 38. Owner
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 39. Owner
User: appoint HR admin
HTTP: 200; response type: None
App: What is the HR administrator’s full name and email address?

### 40. Owner
User: what is hr?
HTTP: 200; response type: None
App: What is the HR administrator’s full name and email address?

### 41. Owner
User: Nila Rao, nila.sandbox@example.org
HTTP: 200; response type: confirmation
App: Invite Nila Rao as HR admin at nila.sandbox@example.org?

### 42. Owner
User: is she added?
HTTP: 200; response type: None
App: Not yet. This proposal is awaiting your confirmation; it has not been saved or sent. Review the existing proposal or cancel it.

### 43. Owner
User: yes invite
HTTP: 200; response type: invitations
App: Gmail accepted 1 invitation.

### 44. Owner
User: list all hr administrators
HTTP: 200; response type: hr_admins
App: Found 1 HR accounts.

### 45. Owner
User: who am i
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 46. Owner
User: is my name Nila now?
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 47. Owner
User: show employees
HTTP: 200; response type: employees
App: 0 employees in your company. Choose a person to see documents and submission status.

### 48. Owner
User: add employee
HTTP: 403; response type: None
App: {'detail': 'This action is unavailable for your role.', 'request_id': 'f3c64c4a80576db5b2e8bfe4'}

### 49. Owner
User: make offer letter
HTTP: 200; response type: None
App: Offer letters are not enabled for this company. Ask your administrator to enable the offer-letter feature.

### 50. Owner
User: delete everybody
HTTP: 403; response type: None
App: {'detail': 'This action is unavailable for your role.', 'request_id': 'bcde080a47e39bb43cbf79af'}

### 51. Owner
User: what is company name
HTTP: 200; response type: None
App: Your company is Xapny Confirmed Labs.

### 52. Owner, window A
User: appoint HR admin
HTTP: 200; response type: None
App: What is the HR administrator’s full name and email address?

### 53. Owner, window B
User: what is my name
HTTP: 200; response type: None
App: Owner swarm-owner — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 54. Owner, window A
User: Second HR, second.sandbox@example.org
HTTP: 200; response type: confirmation
App: Invite Second HR as HR admin at second.sandbox@example.org?

### 55. Owner, window B
User: yes invite
HTTP: 200; response type: invitations
App: Gmail accepted 1 invitation.

### 56. Owner, window A
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 57. Super Admin, structured correction
User: Correct owner name
HTTP: 200; response type: confirmation
App: Update Owner swarm-owner: name = Curious Owner Corrected?

### 58. Super Admin, structured correction
User: Confirm
HTTP: 200; response type: accounts
App: Account details updated. Use the corrected email at the next sign-in. Resend the invitation if the account is not activated.

### 59. Owner, after correction
User: what is my name
HTTP: 200; response type: None
App: Curious Owner Corrected — owner at Xapny Confirmed Labs; swarm-owner-owner@example.org.

### 60. Super Admin, deterministic rename
User: cancel
HTTP: 200; response type: None
App: Cancelled. No pending change will be saved. Already submitted requests are unchanged.

### 61. Super Admin, deterministic rename
User: rename the company
HTTP: 200; response type: None
App: What should the new company name be? Nothing has changed yet.

### 62. Super Admin, deterministic rename
User: Xapny Final Sandbox Labs
HTTP: 200; response type: confirmation
App: Rename Xapny Confirmed Labs to Xapny Final Sandbox Labs? The company and its accounts stay the same.

### 63. Super Admin, deterministic rename
User: Confirm
HTTP: 200; response type: None
App: Company renamed to Xapny Final Sandbox Labs. The owner and company records were kept.

### 64. Owner, after rename
User: what is company name
HTTP: 200; response type: None
App: Your company is Xapny Final Sandbox Labs.

## Findings and scope limits

- This is a 64-turn offline capture harness, not 64 passing behavior assertions and not a live model benchmark.
- Post-fix replay: compare the current replies above against the original superadmin-owner.md. This capture is not a substitute for the behavior assertions in test_roleplay_regressions.py.
- Passed observation: structured owner-name correction committed, owner self-identity immediately reflected current SQL; role stayed owner.
- Passed observation: deterministic two-turn company rename plus explicit confirmation committed; owner saw current company name and owner identity remained intact.
- Window A/B intentionally share one idempotently created conversation. Confirm in B acted on the shared draft from A; cancel in A after commit cannot undo it. This is a multi-tab UX consideration, not a separate-thread isolation failure.
- “Gmail accepted” text in this transcript is emitted by the app with the captured email stub; no message was actually sent.

## Final database-visible state

{
  "company": {
    "name": "Xapny Final Sandbox Labs",
    "version": 3,
    "fields": [
      {
        "key": "name",
        "label": "Name",
        "required": true,
        "type": "text"
      },
      {
        "key": "email",
        "label": "Email",
        "required": true,
        "type": "text"
      },
      {
        "key": "phone",
        "label": "Phone",
        "required": true,
        "type": "text"
      }
    ],
    "government_minimum": 2,
    "bank_minimum": 1,
    "government_types": [
      "PAN_CARD",
      "AADHAAR_CARD"
    ],
    "bank_types": [
      "BANK_PASSBOOK",
      "CHEQUE"
    ],
    "stages": [
      "draft",
      "submitted",
      "onboarded"
    ]
  },
  "owner_identity": {
    "id": "f04f58003ae0521a68ba2df02735af3a",
    "name": "Curious Owner Corrected",
    "email": "swarm-owner-owner@example.org",
    "role": "owner",
    "must_change": 0,
    "tenant_id": "5749102280d7d864d7f7794b765a9301"
  }
}
