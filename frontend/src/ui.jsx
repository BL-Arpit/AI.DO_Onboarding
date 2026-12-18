// Share labels, form fields, buttons and reusable card primitives.
import React from "react";
import { UserPlus, ArrowRight, CheckCheck, AlertCircle } from "lucide-react";
export const TYPES = {
  PAN_CARD: "PAN card",
  AADHAAR_CARD: "Aadhaar",
  BANK_PASSBOOK: "Bank passbook",
  CHEQUE: "Cancelled cheque",
};
export const ROLES = {
  super_admin: "Forward engineer",
  owner: "Owner",
  hr_admin: "HR admin",
  employee: "Employee",
  hr_approver: "HR checker",
  operation: "HR checker",
};
export const formValues = (form) => Object.fromEntries(new FormData(form));
export function Mark({ large = false }) {
  return (
    <span className={"mark " + (large ? "large" : "")}>
      <svg
        viewBox="0 0 32 32"
        width={large ? 34 : 20}
        height={large ? 34 : 20}
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M9.5 25L15.5 8.5L21.5 25M11.8 19.5C14 17.5 17 17.5 19.2 19.5"
          stroke="currentColor"
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <circle cx="23.5" cy="9.5" r="2.2" fill="currentColor" />
      </svg>
    </span>
  );
}
export function Btn({ children, primary = false, className = "", ...props }) {
  return (
    <button
      type="button"
      className={(primary ? "btn primary" : "btn") + " " + className}
      {...props}
    >
      {children}
    </button>
  );
}
export function Field({ label, ...props }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input {...props} />
    </label>
  );
}
export function ErrorLine({ text }) {
  return text ? (
    <div className="error-line" role="alert">
      <AlertCircle size={16} />
      <span>{text}</span>
    </div>
  ) : null;
}
export function Card({ children }) {
  return <section className="result-card">{children}</section>;
}
export function InlineForm({
  title,
  subtitle,
  children,
  submit,
  cancel,
  busy,
}) {
  return (
    <Card>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!busy) submit(formValues(e.currentTarget));
        }}
      >
        <div className="card-heading">
          <span className="soft-icon">
            <UserPlus size={17} />
          </span>
          <h3>{title}</h3>
        </div>
        <p className="card-subtitle">{subtitle}</p>
        <fieldset disabled={busy} className="form-fields">
          {children}
        </fieldset>
        <div className="card-actions">
          <button className="btn primary" disabled={busy}>
            Review invitation
            <ArrowRight size={15} />
          </button>
          <Btn onClick={cancel} disabled={busy}>
            Cancel
          </Btn>
        </div>
      </form>
    </Card>
  );
}
export function Delivery({ invitations = [] }) {
  return invitations.map((i, n) => (
    <div key={i.email + n} className="delivery">
      <span className={i.email_accepted ? "success-icon" : "failure-icon"}>
        {i.email_accepted ? (
          <CheckCheck size={17} />
        ) : (
          <AlertCircle size={17} />
        )}
      </span>
      <span>
        <strong>{i.email}</strong>
        <small>
          {i.email_accepted
            ? "Accepted by Gmail"
            : "Delivery failed — check email setup"}
        </small>
      </span>
    </div>
  ));
}
export function Badge({ status }) {
  const labels = {
    draft: "Awaiting submission",
    submitted: "Submitted · HR review pending",
    onboarded: "Onboarded",
    active: "Active",
    password_change_required: "Invited",
  };
  return (
    <span className={"badge " + status}>
      {labels[status] || status?.replaceAll("_", " ")}
    </span>
  );
}
