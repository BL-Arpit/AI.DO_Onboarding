// Render the Google sign-in link.
import React from "react";
import { ArrowUpRight } from "lucide-react";
/** Start Google sign-in when the login form permits it. */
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
