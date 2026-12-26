// Share labels, form fields, buttons and reusable card primitives.
import React from "react";
import { AlertCircle } from "lucide-react";
export const TYPES = {
  PAN_CARD: "PAN card",
  AADHAAR_CARD: "Aadhaar",
  BANK_PASSBOOK: "Bank passbook",
  CHEQUE: "Cancelled cheque",
};
export const ROLES = {
  super_admin: "Super Admin",
  owner: "Owner",
  hr_admin: "HR admin",
  employee: "Employee",
  hr_approver: "HR checker",
  operation: "HR checker",
};
/** Collect submitted form fields into a plain object. */
export const formValues = (form) => Object.fromEntries(new FormData(form));
/** Render the brand mark at the requested size. */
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
/** Apply shared button styling and forward native button properties. */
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
/** Pair a form control with its visible label. */
export function Field({ label, ...props }) {
  return (
    <label className="field">
      <span>{label}</span>
      <input {...props} />
    </label>
  );
}
/** Display a form error when one is present. */
export function ErrorLine({ text }) {
  return text ? (
    <div className="error-line" role="alert">
      <AlertCircle size={16} />
      <span>{text}</span>
    </div>
  ) : null;
}
