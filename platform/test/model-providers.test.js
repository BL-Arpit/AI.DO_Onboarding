// Regression tests for model-providers — Expose configured provider labels and calculate lease deadlines.
import test from "node:test";
import assert from "node:assert/strict";
import {
  modelProviders,
  selectProvider,
  turnTimeoutSeconds,
} from "../src/model-providers.js";
test("provider choices expose labels only, select configured profiles, and reject arbitrary endpoints", () => {
  const saved = { ...process.env };
  try {
    delete process.env.LLM_API_KEY;
    delete process.env.GROQ_API_KEY;
    delete process.env.LLM_PROVIDER;
    process.env.OLLAMA_BASE_URL = "http://192.168.1.50:11434/v1";
    assert.deepEqual(modelProviders(), {
      options: [{ id: "ollama", label: "Local Ollama" }],
      default: "ollama",
    });
    assert.equal(selectProvider(), "ollama");
    assert.equal(turnTimeoutSeconds("ollama"), 300);
    assert.equal(turnTimeoutSeconds("groq"), 60);
    process.env.OLLAMA_TURN_TIMEOUT_SECONDS = "180";
    assert.equal(turnTimeoutSeconds("ollama"), 180);
    process.env.OLLAMA_TURN_TIMEOUT_SECONDS = "0";
    assert.throws(() => turnTimeoutSeconds("ollama"));
    delete process.env.OLLAMA_TURN_TIMEOUT_SECONDS;
    process.env.GROQ_API_KEY = "private-test-key";
    assert.equal(modelProviders().options.length, 2);
    assert.equal(selectProvider("groq"), "groq");
    assert.ok(!JSON.stringify(modelProviders()).includes("private-test-key"));
    assert.ok(!JSON.stringify(modelProviders()).includes("192.168"));
    assert.throws(() => selectProvider("http://arbitrary.example/v1"));
    delete process.env.OLLAMA_BASE_URL;
    assert.throws(() => selectProvider("ollama"));
  } finally {
    for (const key of Object.keys(process.env))
      if (!(key in saved)) delete process.env[key];
    Object.assign(process.env, saved);
  }
});
