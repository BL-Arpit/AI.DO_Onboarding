// Display user and assistant messages.
import React from "react";
import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { Mark } from "../shared/ui";
import { plainAssistantText } from "./message-text";
/** Render a conversation entry and its associated controls. */
export function Message({ message: original, fresh, children }) {
  const message = {
    ...original,
    text:
      original.role === "assistant"
        ? plainAssistantText(original.text)
        : original.text,
  };
  const [copied, setCopied] = useState(false);
  const mine = message.role === "user";
  return (
    <article
      className={
        (mine ? "user-message" : "assistant-message") + (fresh ? " arrive" : "")
      }
    >
      {!mine && <Mark />}
      <div className="message-body">
        <p className="message-text">{message.text}</p>
        {children}
        {!mine && message.text && (
          <button
            className="copy-button"
            aria-label="Copy response"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(message.text);
                setCopied(true);
                setTimeout(() => setCopied(false), 1800);
              } catch {
                setCopied(false);
              }
            }}
          >
            {copied ? <Check size={14} /> : <Copy size={14} />}
          </button>
        )}
      </div>
    </article>
  );
}
