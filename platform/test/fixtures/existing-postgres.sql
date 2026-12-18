-- Create synthetic existing-schema PostgreSQL tables for tests.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'hr_admin', 'employee')),
    password TEXT NOT NULL,
    must_change INTEGER NOT NULL DEFAULT 0,
    disabled INTEGER NOT NULL DEFAULT 0,
    temp_expires DOUBLE PRECISION
);
CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    expires DOUBLE PRECISION NOT NULL,
    last_seen DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_auth_sessions_user ON auth_sessions(user_id);
CREATE TABLE IF NOT EXISTS auth_attempts (
    subject TEXT NOT NULL,
    created DOUBLE PRECISION NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_auth_attempts ON auth_attempts(subject, created);
CREATE TABLE IF NOT EXISTS employees (
    id TEXT PRIMARY KEY,
    position BIGINT GENERATED ALWAYS AS IDENTITY,
    user_id TEXT UNIQUE REFERENCES users(id),
    created_by TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    phone TEXT NOT NULL,
    client TEXT NOT NULL,
    track TEXT NOT NULL,
    status TEXT NOT NULL,
    fields TEXT NOT NULL DEFAULT '{}',
    verification TEXT NOT NULL DEFAULT '{}',
    version INTEGER NOT NULL DEFAULT 1,
    deleted_at DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS ix_employees_name ON employees(lower(name)) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_employees_status ON employees(status, position) WHERE deleted_at IS NULL;
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    position BIGINT GENERATED ALWAYS AS IDENTITY,
    employee_id TEXT NOT NULL REFERENCES employees(id),
    kind TEXT NOT NULL,
    classification TEXT NOT NULL,
    extraction TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_documents_employee ON documents(employee_id, position);
CREATE TABLE IF NOT EXISTS document_uploads (
    doc_id TEXT PRIMARY KEY REFERENCES documents(id),
    content BYTEA NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id TEXT REFERENCES employees(id),
    actor TEXT REFERENCES users(id),
    action TEXT NOT NULL,
    details TEXT,
    created TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_audit_employee ON audit(employee_id, id);

CREATE TABLE IF NOT EXISTS feature_confirmations (id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,actor TEXT NOT NULL,operation TEXT NOT NULL,payload TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL,used INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS company_config_md_versions (tenant_id TEXT NOT NULL,version INTEGER NOT NULL,markdown TEXT NOT NULL,configuration TEXT NOT NULL,actor TEXT NOT NULL,created DOUBLE PRECISION NOT NULL,PRIMARY KEY(tenant_id,version));

CREATE TABLE IF NOT EXISTS user_invitations (id TEXT PRIMARY KEY,token_hash TEXT UNIQUE NOT NULL,user_id TEXT NOT NULL,tenant_id TEXT NOT NULL,role TEXT NOT NULL,invited_email TEXT NOT NULL,expires_at DOUBLE PRECISION NOT NULL,used_at DOUBLE PRECISION,created_by TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL);
CREATE INDEX IF NOT EXISTS ix_user_invitation ON user_invitations(user_id);
CREATE TABLE IF NOT EXISTS invitation_claims (claim_hash TEXT PRIMARY KEY,invitation_id TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS user_identities (user_id TEXT NOT NULL,provider TEXT NOT NULL,subject TEXT NOT NULL,email TEXT NOT NULL,linked_at DOUBLE PRECISION NOT NULL,PRIMARY KEY(provider,subject),UNIQUE(user_id,provider));
CREATE TABLE IF NOT EXISTS oauth_login_states (state_hash TEXT PRIMARY KEY,nonce TEXT NOT NULL,verifier TEXT NOT NULL,claim_hash TEXT,link_user TEXT,link_session TEXT,expires DOUBLE PRECISION NOT NULL,used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS feature_invite_attempts (subject TEXT NOT NULL,created DOUBLE PRECISION NOT NULL);
CREATE INDEX IF NOT EXISTS ix_feature_invite_limit ON feature_invite_attempts(subject,created);

CREATE TABLE IF NOT EXISTS sheet_artifacts (id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,created_by TEXT NOT NULL,role_scope TEXT NOT NULL,title TEXT NOT NULL,source TEXT NOT NULL,columns_json TEXT NOT NULL,rows_json TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL,expires_at DOUBLE PRECISION NOT NULL);

CREATE TABLE IF NOT EXISTS offer_letters (id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,employee_id TEXT NOT NULL,letter_version INTEGER NOT NULL,revision INTEGER NOT NULL,status TEXT NOT NULL CHECK(status IN ('draft','sent','signed_copy_received','hr_verified','rejected','expired','withdrawn')),delivery TEXT NOT NULL,reference TEXT NOT NULL,terms TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL,updated_at DOUBLE PRECISION NOT NULL,valid_until TEXT NOT NULL,created_by TEXT NOT NULL,UNIQUE(tenant_id,employee_id,letter_version));
CREATE TABLE IF NOT EXISTS offer_files (id TEXT PRIMARY KEY,offer_id TEXT NOT NULL,category TEXT NOT NULL,content BYTEA NOT NULL,mime TEXT NOT NULL,filename TEXT NOT NULL,size INTEGER NOT NULL,sha256 TEXT NOT NULL,uploader TEXT NOT NULL,created_at DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS offer_upload_staging (id TEXT PRIMARY KEY,offer_id TEXT NOT NULL,tenant_id TEXT NOT NULL,uploader TEXT NOT NULL,content BYTEA NOT NULL,mime TEXT NOT NULL,filename TEXT NOT NULL,expires DOUBLE PRECISION NOT NULL);

ALTER TABLE users ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE users ADD COLUMN account_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE employees ADD COLUMN tenant_id TEXT NOT NULL DEFAULT 'default';
ALTER TABLE employees ADD COLUMN metadata TEXT NOT NULL DEFAULT '{}';
ALTER TABLE employees ADD COLUMN employment_status TEXT NOT NULL DEFAULT 'inactive';
ALTER TABLE employees ADD COLUMN status_reason TEXT;
ALTER TABLE employees ADD COLUMN status_changed_at DOUBLE PRECISION;
ALTER TABLE employees ADD COLUMN status_changed_by TEXT;
CREATE TABLE tenants(id TEXT PRIMARY KEY,name TEXT NOT NULL,config TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS meta_entities(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS meta_fields(tenant_id TEXT, entity TEXT, id TEXT, spec TEXT NOT NULL, archived INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(tenant_id,entity,id));
CREATE TABLE IF NOT EXISTS meta_relations(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS meta_actions(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS meta_views(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS meta_workflows(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS document_requirements(tenant_id TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS policy_rules(tenant_id TEXT, id TEXT, role TEXT NOT NULL, resource TEXT NOT NULL, action TEXT NOT NULL, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS config_versions(tenant_id TEXT, version INTEGER, company_md TEXT NOT NULL, rules_md TEXT NOT NULL, compiled TEXT NOT NULL, actor TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, PRIMARY KEY(tenant_id,version));
CREATE TABLE IF NOT EXISTS meta_records(tenant_id TEXT, entity TEXT, id TEXT, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, archived INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(tenant_id,entity,id));
CREATE TABLE IF NOT EXISTS record_history(tenant_id TEXT, entity TEXT, id TEXT, record_id TEXT NOT NULL, valid_from DOUBLE PRECISION NOT NULL, valid_to DOUBLE PRECISION, data TEXT NOT NULL, actor TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS org_positions(tenant_id TEXT, employee_id TEXT, manager_id TEXT, department TEXT, location TEXT, designation TEXT, grade TEXT, PRIMARY KEY(tenant_id,employee_id));
CREATE TABLE IF NOT EXISTS workflow_instances(tenant_id TEXT, id TEXT, workflow_id TEXT NOT NULL, record_id TEXT NOT NULL, state TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS workflow_tasks(tenant_id TEXT, id TEXT, instance_id TEXT NOT NULL, owner TEXT NOT NULL, state TEXT NOT NULL, due DOUBLE PRECISION, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS domain_events(tenant_id TEXT, id TEXT, kind TEXT NOT NULL, payload TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, PRIMARY KEY(tenant_id,id));
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, idem TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0, available DOUBLE PRECISION NOT NULL, lease_until DOUBLE PRECISION NOT NULL DEFAULT 0, lease_owner TEXT, result TEXT, UNIQUE(tenant_id,idem));
CREATE TABLE IF NOT EXISTS agent_traces(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, actor TEXT NOT NULL, thread_id TEXT NOT NULL, trace TEXT NOT NULL, created DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS agent_step_results(tenant_id TEXT, plan_id TEXT, step INTEGER, result TEXT NOT NULL, PRIMARY KEY(tenant_id,plan_id,step));
CREATE TABLE IF NOT EXISTS engine_audit(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, resource TEXT NOT NULL, details TEXT NOT NULL, created DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS engine_attachments(id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, record_id TEXT NOT NULL, uploaded_by TEXT NOT NULL, mime TEXT NOT NULL, sha256 TEXT NOT NULL, filename TEXT NOT NULL, content TEXT NOT NULL, created DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS personal_views(tenant_id TEXT, actor TEXT, id TEXT, spec TEXT NOT NULL, PRIMARY KEY(tenant_id,actor,id));
CREATE TABLE IF NOT EXISTS employee_requests(id TEXT PRIMARY KEY,tenant_id TEXT NOT NULL,employee_id TEXT NOT NULL,user_id TEXT NOT NULL,message TEXT NOT NULL,fields TEXT NOT NULL,before_values TEXT NOT NULL,status TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1,created DOUBLE PRECISION NOT NULL,reviewed_by TEXT,note TEXT,reviewed DOUBLE PRECISION);