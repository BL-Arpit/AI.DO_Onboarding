// Render password access and configured Google authentication.
import React from "react";
import { useState, useEffect } from "react";
import { ArrowRight } from "lucide-react";
import { formValues, Mark, Field, ErrorLine } from "./ui";
import { GoogleButton } from "./AuthScreen";
import { runtimeRequest } from "./vision-transport";
export function Access({ change, error, busy, onSubmit }) {
  const [google, setGoogle] = useState(false);
  useEffect(() => {
    if (!change)
      runtimeRequest("/api/features")
        .then((flags) => setGoogle(!!flags.FEATURE_GOOGLE_LOGIN))
        .catch(() => setGoogle(false));
  }, [change]);
  return (
    <div className="access-page">
      <div className="access-wordmark">AI.DO</div>
      <div className="access-card">
        <Mark large />
        <h1>{change ? "Make it yours." : "Welcome back."}</h1>
        <p>
          {change
            ? "Choose your password to open your workspace."
            : "Your people. Your process. One conversation."}
        </p>
        {!change && google && <GoogleButton disabled={busy} />}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onSubmit(formValues(e.currentTarget));
          }}
        >
          {change ? (
            <>
              <Field
                label="Temporary password"
                name="old_password"
                type="password"
                autoComplete="current-password"
                required
              />
              <Field
                label="New password"
                name="new_password"
                type="password"
                autoComplete="new-password"
                minLength={12}
                required
              />
            </>
          ) : (
            <>
              <Field
                label="Email address"
                name="email"
                type="email"
                placeholder="you@company.com"
                autoComplete="username"
                required
              />
              <Field
                label="Password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
              />
            </>
          )}
          <ErrorLine text={error} />
          <button className="btn primary" disabled={busy}>
            {busy ? "Please wait…" : change ? "Set password" : "Continue"}
            <ArrowRight size={16} />
          </button>
        </form>
      </div>
    </div>
  );
}
