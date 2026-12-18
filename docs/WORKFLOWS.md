# Workflow catalog

| Flow | Trace sequence |
|---|---|
| Password login and renewal | auth.login, auth.session, auth.password, auth.logout |
| Google | oauth.start then oauth.callback in separate requests |
| Chat | chat.turn, workflow, graph.infer, model.call, graph.execute, tool.dispatch |
| Upload | upload.receive, document.stage, document.extract, optional ocr.command |
| Read | record.query or document.read |
| Proposal | review.preview, operation, operation.step, graph.review |
| Decision | review.transaction, review.decision, then operation on confirmation only |
| Invitation and delivery | account.change, mail.batch, mail.send |
| Offer file | offer.generate, document.stage |

## Per-operation trace lookup

Search the operation field using the ID below. Inspect child operation.step spans for each command. Roles are baseline candidates. Tenant policy, ownership, record versions and validation can narrow access. configuration.publish_document is disabled. For plan.execute, nested operations run in order under one review.

| Operation | Purpose | Roles | Commands in order |
|---|---|---|---|
| `company.setup` | Set up company | super_admin | tenant.create → account.invite → account.assign_tenant |
| `invite.owner` | Invite owner | super_admin | account.invite |
| `invite.hr_admin` | Invite hr admin | owner | account.invite |
| `invite.operation` | Invite operation | owner | account.invite |
| `invite.hr_approver` | Invite approver | owner | account.invite |
| `invite.recruiter` | Invite recruiter | owner | account.invite |
| `invite.employee` | Invite employee | hr_admin | account.invite |
| `account.update` | Update account | super_admin, owner, hr_admin | account.update |
| `account.reset` | Reset account | super_admin, owner, hr_admin | account.reset |
| `account.disable` | Disable account | super_admin, owner, hr_admin | account.disable |
| `account.resend` | Resend account | super_admin, owner, hr_admin | account.resend |
| `employee.create` | Add employee | hr_admin | account.invite → record.create |
| `employee.update` | Update employee | hr_admin, employee | record.patch → account.update |
| `onboarding.submit` | Submit onboarding | employee, hr_admin | record.transition |
| `onboarding.onboard` | Approve onboarding | hr_admin, operation, hr_approver | record.transition |
| `onboarding.reopen` | Return for correction | hr_admin, operation, hr_approver | record.transition |
| `onboarding.offboard` | Offboard employee | super_admin, owner, hr_admin | record.transition → record.patch → account.disable |
| `onboarding.restore` | Restore employee | super_admin, owner, hr_admin | record.transition → record.unarchive → record.patch → account.enable |
| `employee.archive` | Archive employee | super_admin, owner, hr_admin | record.patch → record.archive → account.disable |
| `document.attach` | Attach extracted evidence | hr_admin, employee | blob.link → record.create → record.patch |
| `document.correct` | Correct extracted fields | hr_admin, employee | record.patch → record.patch |
| `document.name_review` | Review document name | hr_admin, operation, hr_approver | record.patch |
| `document.audit` | Run consistency audit | super_admin, owner, hr_admin, employee | record.patch |
| `employee.bulk_create` | Import workbook | hr_admin | bulk.import |
| `request.create` | Request a correction | employee | record.create |
| `request.cancel` | Cancel request | employee | record.patch |
| `request.reject` | Reject request | owner, hr_admin | record.patch |
| `request.approve` | Approve request | owner, hr_admin | record.patch → account.update → record.patch |
| `offer.generate` | Generate offer letter | super_admin, owner, hr_admin | record.create → artifact.render → record.patch |
| `offer.send` | Send offer | super_admin, owner, hr_admin | record.transition → email.enqueue |
| `offer.verify` | Verify offer | super_admin, owner, hr_admin | record.transition |
| `offer.reject` | Reject offer | super_admin, owner, hr_admin | record.transition |
| `offer.withdraw` | Withdraw offer | super_admin, owner, hr_admin | record.transition |
| `offer.expire` | Expire offer | super_admin, owner, hr_admin | record.transition |
| `offer.signed` | Upload signed offer | super_admin, owner, hr_admin, employee | blob.link → record.transition → record.patch |
| `employment.change` | Change employment state | super_admin, owner, hr_admin | record.patch → account.status |
| `workflow.start` | Start configured workflow | hr_admin | workflow.start |
| `workflow.advance` | Advance workflow | hr_admin, operation, employee | workflow.advance |
| `configuration.publish` | Publish company configuration | super_admin, owner | config.publish |
| `configuration.restore` | Restore company settings | super_admin, owner | config.restore |
| `employee.restore` | Restore employee | super_admin, owner, hr_admin | record.transition → record.unarchive → record.patch → account.enable |
| `configuration.publish_document` | Publish settings document | super_admin, owner | config.publish |
| `delivery.resolve` | Resolve uncertain delivery | super_admin, owner, hr_admin | job.resolve |
| `plan.execute` | Review a multi-step plan | super_admin, owner, hr_admin, operation, hr_approver, recruiter, employee | operation.sequence |
| `offer.mark_sent` | Record manually sent offer | super_admin, owner, hr_admin | record.transition → record.patch |
