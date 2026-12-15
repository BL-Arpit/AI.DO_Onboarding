import React, { useState } from "react";
import {
  ArrowRight,
  Eye,
  EyeSlash,
  LockKey,
  ArrowUpRight,
} from "@phosphor-icons/react";
export function BrandMark() {
  return (
    <span className="brand-symbol" aria-hidden="true">
      <svg viewBox="0 0 32 32" fill="none">
        <path
          d="M7 6h12v12H7zM13 14h12v12H13z"
          stroke="currentColor"
          strokeWidth="2.2"
        />
        <path d="M13 14h6v4h-6z" fill="currentColor" />
      </svg>
    </span>
  );
}
export function GoogleButton({ disabled = false }) {
  return (
    <a
      className="google-signin"
      href="/api/auth/google/start"
      aria-disabled={disabled}
      onClick={(e) => {
        if (disabled) e.preventDefault();
      }}
    >
      <svg aria-hidden="true" width="19" height="19" viewBox="0 0 48 48">
        <path
          fill="#4285F4"
          d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11c-.5 2.5-1.9 4.6-4.1 6v5h6.6c3.9-3.6 6.1-8.7 6.1-14.7z"
        />
        <path
          fill="#34A853"
          d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5c-1.8 1.2-4.1 1.9-6.9 1.9-5.3 0-9.8-3.6-11.4-8.4H5.8v5.2C9.2 39.5 16.1 44 24 44z"
        />
        <path
          fill="#FBBC05"
          d="M12.6 27.6c-.4-1.1-.6-2.3-.6-3.6s.2-2.5.6-3.6v-5.2H5.8C4.6 17.8 4 20.8 4 24s.6 6.2 1.8 8.8l6.8-5.2z"
        />
        <path
          fill="#EA4335"
          d="M24 12c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6 29.5 4 24 4 16.1 4 9.2 8.5 5.8 15.2l6.8 5.2C14.2 15.6 18.7 12 24 12z"
        />
      </svg>
      <span>Continue with Google</span>
      <ArrowUpRight size={17} className="google-arrow" />
    </a>
  );
}
export function LoginLayout({ children }) {
  return (
    <main className="login-page">
      <header className="login-brand">
        <BrandMark />
        <span>AI.DO</span>
        <span className="login-brand-label">Onboarding</span>
      </header>
      <div className="login-content">{children}</div>
      <footer className="login-footer">
        <LockKey size={15} weight="duotone" />
        <span>A private workspace for your team.</span>
      </footer>
    </main>
  );
}
function Password({ name, label, autoComplete, minLength }) {
  const [visible, setVisible] = useState(false);
  return (
    <label className="login-field">
      <span>{label}</span>
      <div className="login-password">
        <input
          name={name}
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          minLength={minLength}
          required
        />
        <button
          type="button"
          aria-label={visible ? "Hide password" : "Show password"}
          onClick={() => setVisible(!visible)}
        >
          {visible ? <EyeSlash size={19} /> : <Eye size={19} />}
        </button>
      </div>
    </label>
  );
}
export default function AuthScreen({
  change,
  error,
  busy,
  onSubmit,
  googleEnabled = false,
}) {
  return (
    <LoginLayout>
      <section className="login-card">
        <span className="login-kicker">YOUR PEOPLE, IN GOOD COMPANY</span>
        <h1>{change ? "Make yourself at home." : "Good work starts here."}</h1>
        <p className="login-description">
          {change
            ? "Set your password to continue to your workspace."
            : "Sign in to your onboarding workspace. Everything you need, in one conversation."}
        </p>
        {googleEnabled && !change && (
          <>
            <GoogleButton disabled={busy} />
            <div className="login-divider">
              <span>or sign in with email</span>
            </div>
          </>
        )}
        <form
          className="login-form"
          onSubmit={(e) => {
            e.preventDefault();
            onSubmit(Object.fromEntries(new FormData(e.currentTarget)));
          }}
        >
          {change ? (
            <>
              <Password
                name="old_password"
                label="Temporary password"
                autoComplete="current-password"
              />
              <Password
                name="new_password"
                label="New password"
                autoComplete="new-password"
                minLength={12}
              />
            </>
          ) : (
            <>
              <label className="login-field">
                <span>Work email</span>
                <input
                  name="email"
                  type="email"
                  autoComplete="username"
                  placeholder="you@company.com"
                  required
                />
              </label>
              <Password
                name="password"
                label="Password"
                autoComplete="current-password"
              />
            </>
          )}
          {error && (
            <p className="login-error" role="alert">
              {error}
            </p>
          )}
          <button className="login-submit" disabled={busy}>
            {busy ? "Signing you in…" : change ? "Set password" : "Sign in"}
            <ArrowRight size={18} />
          </button>
        </form>
        <p className="login-help">
          {change
            ? "Your password must have at least 8 characters."
            : "New to the team? Open the invitation sent to your work email."}
        </p>
      </section>
    </LoginLayout>
  );
}
