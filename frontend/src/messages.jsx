// Display user and assistant messages.
import React from "react";
import { useState, useEffect } from "react";
import { Check, Copy } from "lucide-react";
import { Mark } from "./ui";
import { plainAssistantText } from "./message-text";
export function Message({ message: original, fresh, children, onResize }) {
  const message = {
    ...original,
    text:
      original.role === "assistant"
        ? plainAssistantText(original.text)
        : original.text,
  };
  const [shown, setShown] = useState(
      message.role === "assistant"
        ? plainAssistantText(message.text)
        : message.text,
    ),
    [copied, setCopied] = useState(false);
  useEffect(() => {
    if (
      !fresh ||
      message.role === "user" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      setShown(message.text);
      return;
    }
    let n = 0;
    const words = message.text.match(/\S+\s*/g) || [];
    setShown("");
    const timer = setInterval(() => {
      n += 4;
      setShown(words.slice(0, n).join(""));
      onResize?.();
      if (n >= words.length) clearInterval(timer);
    }, 18);
    return () => clearInterval(timer);
  }, [fresh, message.text]);
  const mine = message.role === "user";
  return (
    <article
      className={
        (mine ? "user-message" : "assistant-message") + (fresh ? " arrive" : "")
      }
    >
      {!mine && <Mark />}
      <div className="message-body">
        <p className="message-text">{shown}</p>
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
