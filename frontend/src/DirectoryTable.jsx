import React from "react";
import {
  ArrowUpRight,
  UsersThree,
  UserCircleGear,
} from "@phosphor-icons/react";
const statusLabel = (s) =>
  ({
    draft: "Awaiting submission",
    submitted: "Submitted for review",
    onboarded: "Onboarded",
    active: "Active",
    invited: "Invited",
    password_change_required: "Invited",
    disabled: "Access disabled",
  })[s] ||
  s?.replaceAll("_", " ") ||
  "—";
export default function DirectoryTable({
  kind = "employees",
  rows = [],
  busy = false,
  onOpen,
}) {
  const hr = kind === "hr";
  return (
    <section
      className="directory-card"
      aria-label={hr ? "HR administrators" : "Employees"}
    >
      <header className="directory-heading">
        <span className="directory-heading-icon">
          {hr ? (
            <UserCircleGear size={23} weight="duotone" />
          ) : (
            <UsersThree size={23} weight="duotone" />
          )}
        </span>
        <div>
          <h3>{hr ? "HR administrators" : "Employees"}</h3>
          <p>
            {hr
              ? "Your company’s HR team."
              : "People in this view and their onboarding progress."}
          </p>
        </div>
        <span className="directory-total">
          {rows.length} {rows.length === 1 ? "person" : "people"}
        </span>
      </header>
      <div className="directory-scroll">
        <table>
          <caption className="sr-only">
            {hr ? "HR administrator directory" : "Employee directory"}
          </caption>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">Work email</th>
              {!hr && <th scope="col">Phone</th>}
              <th scope="col">Status</th>
              {!hr && (
                <th scope="col">
                  <span className="sr-only">Actions</span>
                </th>
              )}
            </tr>
          </thead>
          <tbody>
            {rows.length ? (
              rows.map((person) => (
                <tr key={person.id || person.email}>
                  <th scope="row">
                    <span className="directory-name">
                      <span className="directory-initial" aria-hidden="true">
                        {person.name?.[0]?.toUpperCase() || "—"}
                      </span>
                      {person.name || "Unnamed"}
                    </span>
                  </th>
                  <td>{person.email || "—"}</td>
                  {!hr && <td>{person.phone || "—"}</td>}
                  <td>
                    <span
                      className={"directory-status " + (person.status || "")}
                    >
                      <i aria-hidden="true" />
                      {statusLabel(person.status)}
                    </span>
                  </td>
                  {!hr && (
                    <td>
                      <button
                        type="button"
                        className="directory-open"
                        disabled={busy}
                        aria-label={"View " + person.name}
                        onClick={() => onOpen?.(person)}
                      >
                        View
                        <ArrowUpRight size={15} />
                      </button>
                    </td>
                  )}
                </tr>
              ))
            ) : (
              <tr>
                <td className="directory-empty" colSpan={hr ? 3 : 5}>
                  {hr
                    ? "No HR administrators yet. Ask to appoint an HR administrator."
                    : "No employees in this view. Ask “List employees” to see everyone."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}
