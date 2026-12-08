# Local and third-party models

[Main documentation](../README.md)

Configure providers in **SETUP -> ENGINE & PROVIDERS**. Online and Offline keep separate provider choices, endpoint URLs, models, and credentials. Switching tabs edits that profile; **SAVE & APPLY** saves the selected profile and reconnects JARVIS with that exact configuration. Offline provider failures are reported instead of silently switching to a cloud provider.

## Local LLM

1. Install and start a model server separately: Ollama, LM Studio, llama.cpp server, vLLM, Jan, or another OpenAI Chat Completions compatible server.
2. Download a model in that app and enable its API server.
3. Open the **Offline** profile and select **MY OWN SETUP**, then the matching LLM entry.
4. For Atomic Chat, choose **Atomic Chat (Qwen 3.5)**. Its preset uses `http://127.0.0.1:1337/v1` and the Qwen model ID shown by the server. Enter the server token in **API key** when Atomic Chat requires one, then press **REFRESH** to verify access and update the model list. For another compatible server, choose **Custom local endpoint**, enter its address, and select a model from **REFRESH** or type its exact ID. Other presets: Ollama `http://127.0.0.1:11434/v1`, LM Studio `http://127.0.0.1:1234/v1`, llama.cpp `:8080/v1`, vLLM `:8000/v1`, Jan `:1337/v1`.
5. Press **TEST**, review the connection result, then **SAVE & APPLY**. Offline custom endpoints accept loopback/private network addresses and `.local`/`.lan` names. This keeps the Offline profile from pointing at a hosted service by mistake.

The server must support OpenAI Chat Completions. The same `OpenAICompatLLM` adapter provides model discovery, streaming, and tool-call parsing for local and hosted endpoints. JARVIS passes those calls through its existing pipeline engine, so its Actions and enabled Plugins remain available; successful tool use still depends on the server and model supporting compatible tool calls. Advanced settings include a smaller tool budget for some local models.

## Hosted and custom APIs

The catalogue includes OpenAI, Groq, DeepSeek, Mistral, xAI, OpenRouter, Together, and Cerebras. Enter the endpoint, model ID, and key if required. A custom endpoint must be compatible with OpenAI Chat Completions; an incompatible proprietary API needs a dedicated adapter. Check provider pricing and data policies.

## STT -> LLM -> TTS pipeline

The three slots are configured independently and can mix local and cloud services:

- **STT / HEARING:** local faster-whisper (`tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`; CPU and `base` by default), or a remote OpenAI-compatible transcription endpoint. The faster-whisper runtime is included in source setup and release builds; model weights download when first selected.
- **LLM / THINKING:** a local or hosted model from the catalogue.
- **TTS / SPEAKING:** local Piper (the runtime is included in source setup and release builds; voice download may be needed), OS-installed voices, or ElevenLabs (key and internet required).

A fully local pipeline requires local implementations in all three slots. It does not automatically make search, network actions, or plugins offline. The pipeline is usually slower than Gemini Live because recognition, generation, and synthesis are separate steps. Tool availability depends on the engine and model.

## Sidecar

An additional LLM can serve as a sidecar for short background requests. **Sidecar first** controls whether it is preferred for those tasks; the main conversation model does not change.

## Troubleshooting

- **Connection refused/timeout:** start the server and verify its API URL.
- **No model list:** download a model; check model-list support or enter the model ID manually if the field is available.
- **Poor transcription:** check STT model, language, and microphone.
- **No spoken answer:** check TTS, selected voice, and output device.
- **Tool not called:** the model or engine may lack tool-calling support.
- **HTTP 401/403:** enter the local server's token in **API key**, then press **REFRESH** again. Keep the token private and replace it if it was shared.
- **Local speech install button in a frozen app:** release builds include the Python speech runtimes. If the package is reported missing, install a complete/repaired JARVIS release; the app does not invoke pip inside its frozen runtime.

Provider fields are defined in `providers/`; settings are stored under `providers` in `config/api_keys.json`. Never publish keys.
