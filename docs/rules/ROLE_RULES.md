# Enforced role rules

These rules describe `app/security/policy.py` and the authenticated API handlers. Markdown is documentation, not executable authority. A model, prompt, recalled message, or browser payload cannot grant permission.

| Operation | Super admin | Owner | HR admin | Employee |
|---|---|---|---|---|
| Register one company | Yes, once | No | No | No |
| Rename registered company | Yes, confirmation | No | No | No |
| Assign company's one owner | Yes, once | No | No | No |
| Correct owner's name/email | Yes, confirmation | No | No | No |
| Invite HR | No | Yes, confirmation | No | No |
| Correct HR name/email | Yes | Yes | No | No |
| Add/import employees | No | No | Yes | No |
| Correct employee name/contact | Yes | Yes | Yes | Request only |
| Configure employee fields/document rules | Yes | No | No | No |
| Upload employee documents | No | No | No | Own profile only |
| Submit documents | No | No | No | Own profile only |
| Review/approve submission or correction request | No | No | Yes | No |
| Read own signed-in identity | Yes | Yes | Yes | Yes |
| Read other current business identities/context | Company-wide | Company-wide | HR + employees | No |
| Read another user's private conversation | No | No | No | No |
| Transfer account to another company/change role through chat | No | No | No | No |

All writes retain explicit review/confirmation. Every edit resolves an exact account ID/email/name and checks its current revision. Duplicate names are allowed; ambiguous names require an email or account selection. A name equal to another person's name is not a permission violation.

Super admin can also correct its own account through the existing contact-edit flow. A super admin cannot edit another super admin.

One company has one owner and one super admin. SQL partial unique indexes enforce these cardinalities for registered companies, in addition to transaction/role guards. `default` is the pre-registration staging tenant, not a customer company. Registration binds the super admin's account to one tenant permanently; a rename changes that tenant's name, not its identity.

Enforcement locations:
- `app/security/policy.py`: account read/edit roles and vector view filters.
- `app/api/administration.py`: fresh row, company, allowed target role, fields, revision, transaction.
- `app/api/organizations.py`: company registration/name/schema/owner boundaries.
- `app/api/onboarding.py`: invitations, self-only uploads, submission/review responsibilities.
- `app/services/identity.py`: SQL identity reads and deterministic fact rendering.
- `app/chat/smollm_agent.py`: model tool proposals; cannot execute arbitrary SQL or self-confirm.

SQL account operations are parameterized. Dynamic employee fields remain restricted to the company's validated schema. No model-produced SQL, code, role assignment or tenant selector is executed.
