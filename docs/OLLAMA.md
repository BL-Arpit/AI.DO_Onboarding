# Groq or another PC's Ollama

Use the Model provider selector in the chat header. Choices appear only when configured on the server. It selects the provider for subsequent messages and file-review turns, not already pending confirmations. Reload restores the deployment default (`LLM_PROVIDER`). There is no automatic cloud fallback on local connection errors. Credentials and endpoints never come from a browser request; only a configured profile ID is accepted.

Qwen only: the local default is `qwen3.5:4b`, a newer Qwen model below the requested 7B ceiling. The preset list in `config/runtime.json` is `qwen3.5:4b`, `qwen3:4b`, and `qwen2.5:7b`. No 8B/9B local preset is included. These are model-size classes, not guaranteed exact parameter counts; quantization reduces memory, not the parameter count. If you specifically need the 7B class rather than a smaller model, use `qwen2.5:7b`. Tool-calling support does not guarantee equivalent accuracy to the configured Groq model; test your onboarding requests before relying on local inference.

On the model PC, install a current Ollama release. Quit any background Ollama process first if the port is in use.

Windows Command Prompt:

```cmd
set OLLAMA_HOST=0.0.0.0:11434
ollama serve
```

macOS/Linux:

```sh
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

In a second terminal:

```sh
ollama pull qwen3.5:4b
ollama run qwen3.5:4b
```

On the AI.DO application server, preserve the existing Groq credentials and add:

```dotenv
LLM_PROVIDER=groq
OLLAMA_BASE_URL=http://192.168.1.50:11434/v1
OLLAMA_MODEL=qwen3.5:4b
OLLAMA_ALLOW_PRIVATE_HTTP=1
OLLAMA_REASONING_EFFORT=none
```

Replace the example IP with the model PC's reachable LAN/VPN IP. Restart or redeploy AI.DO so the Python and JavaScript processes receive the settings. Both Groq and Local Ollama then appear in the selector. To start with local inference selected, use `LLM_PROVIDER=ollama`. To use your existing Qwen 2.5 instead, set `OLLAMA_MODEL=qwen2.5:7b`.

The caller is the AI.DO backend, not the user's browser. Render cannot reach a home LAN IP directly. For Render, provide a reachable authenticated HTTPS reverse proxy/tunnel (`https://your-model-host/v1`), set `OLLAMA_API_KEY` to its bearer token, and leave `OLLAMA_ALLOW_PRIVATE_HTTP=0`; alternatively connect Render and the host through a properly configured VPN. Binding 0.0.0.0 alone does not create that connection. Restrict port 11434 to trusted LAN/VPN callers; Ollama's normal local API does not authenticate requests. Do not expose that unauthenticated port directly to the public internet. No Groq key is sent to Ollama.

The current 60-second per-turn budget still applies, so CPU-only inference can time out. Test endpoint reachability from the application host, then test tool selection, record lookup and a reviewed action. This package was tested with simulated Ollama responses; no model download, PC connection or live inference benchmark was performed.

Official references:
- https://ollama.com/library/qwen3.5
- https://ollama.com/library/qwen3
- https://docs.ollama.com/api/openai-compatibility
