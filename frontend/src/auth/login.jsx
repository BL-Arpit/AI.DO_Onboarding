// Render password access and configured Google authentication.
import React from "react";
import { useState, useEffect } from "react";
import { ArrowRight, Sun, Moon } from "lucide-react";
import { formValues, Mark, Field, ErrorLine } from "../shared/ui";
import { GoogleButton } from "./AuthScreen";
import { runtimeRequest } from "../shared/api";
/** Show the account form and check whether Google login is enabled. */
export function Access({ change, error, busy, onSubmit }) {
  const [dark, toggle] = useState(false);
  const [google, setGoogle] = useState(false);
  useEffect(() => {
    if (!change)
      runtimeRequest("/api/features")
        .then((flags) => setGoogle(!!flags.FEATURE_GOOGLE_LOGIN))
        .catch(() => setGoogle(false));
  }, [change]);
  return (
    <div className={dark ? "access-page night" : "access-page"}>
      <button
        className="theme-key"
        aria-label="Toggle dark mode"
        onClick={() => toggle(!dark)}
      >
        {dark ? <Sun size={18} /> : <Moon size={18} />}
      </button>
      <div className="access-wordmark">
        <Mark /> AI.DO
      </div>
      <div className="identity">
        <Mark large />
        <small>Enterprise Automation OS</small>
        <strong>AI.DO</strong>
        <p>Intelligent workspace operations.</p>
      </div>
      <div className="access-card">
        <h1>{change ? "Make it yours." : "Sign in to workspace"}</h1>
        <p>
          {change
            ? "Choose your password to open your workspace."
            : "Continue to your onboarding workspace."}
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
            {busy ? "Please wait…" : change ? "Set password" : "Sign in"}
            <ArrowRight size={16} />
          </button>
        </form>
      </div>
    </div>
  );
}
