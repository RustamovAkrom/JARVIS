# Local and third-party models

[Main documentation](../README.md)

## The easy way: the guide of the new window

The first start asks which model should answer, shows the steps for it, and tries it before anything is saved. Later the same guide is under **Settings → AI Providers → Choose another model step by step**.

| Choice | What you need |
|---|---|
| Google Gemini (recommended) | A key from AI Studio; has a free plan. Hears and speaks by itself |
| ChatGPT, Claude, Grok, DeepSeek, Groq, OpenRouter, Mistral | A key of that service |
| Another service | Its address in the OpenAI format, and usually a key |
| Ollama, LM Studio, another program | The program with a downloaded model. No key, no internet |

**The quickest way to Ollama:** Settings → AI Providers → "AI without internet: recommended for this computer". It reads memory and graphics card, proposes a model and goes through three steps: get Ollama, choose, download and use. The context length is set by itself there.

**With Ollama by hand:** install it from [ollama.com](https://ollama.com/download), get a model (the guide proposes one that fits the memory of the computer and copies the command), raise **Context length** in its settings to 16k or more, and press **Check**. **With LM Studio:** download a model in it, load it with a context of 16k or more, switch the server on in the Developer page, and press **Check**.

With every model but Gemini, hearing is done by Whisper on this computer; its model is downloaded once, when it is first needed. Speaking uses a voice of the system, or Piper for Russian.

## Your own combination

Hearing, model and voice can be mixed freely, for example Whisper and Piper on this computer with Gemini as the model. Choose the three under **My own combination**, press **Test** at each, and choose it at **Online JARVIS uses**. Gemini needs no second key there. **Everything on this computer** offers only what is local, and never goes to the cloud instead.

**Check everything** tries all three and names the one that does not work, with what to do. The same is said by voice and in the conversation when a part fails, without any model. Details are in `logs/jarvis.log` of the profile, in lines with `jarvis.faults`.

Services differ in what they accept. JARVIS learns it from their answers (`providers/dialects.py`): the newest models of OpenAI are asked in their own format, a setting that a model refuses is left out, and a model that cannot use tools still talks, and JARVIS says that it cannot act.

## By hand, in the previous window

This section and the next describe the previous window (`jarvis classic`). Configure providers in **SETUP -> ENGINE & PROVIDERS**. Online and Offline keep separate provider choices, endpoint URLs, models, and credentials. Switching tabs edits that profile; **SAVE & APPLY** saves the selected profile and reconnects JARVIS with that exact configuration. Offline provider failures are reported instead of silently switching to a cloud provider.

## Local LLM

1. Install and start a model server separately: Ollama, LM Studio, llama.cpp server, vLLM, Jan, or another OpenAI Chat Completions compatible server.
2. Download a model in that app and enable its API server.
3. Open the **Offline** profile and select **MY OWN SETUP**, then the matching LLM entry.
4. For Atomic Chat, choose **Atomic Chat (Qwen 3.5)**. Its preset uses `http://127.0.0.1:1337/v1` and the Qwen model ID shown by the server. Enter the server token in **API key** when Atomic Chat requires one, then press **REFRESH** to verify access and update the model list. For another compatible server, choose **Custom local endpoint**, enter its address, and select a model from **REFRESH** or type its exact ID. Other presets: Ollama `http://127.0.0.1:11434/v1`, LM Studio `http://127.0.0.1:1234/v1`, llama.cpp `:8080/v1`, vLLM `:8000/v1`, Jan `:1337/v1`.
5. Press **TEST**, review the connection result, then **SAVE & APPLY**. Offline custom endpoints accept loopback/private network addresses and `.local`/`.lan` names. This keeps the Offline profile from pointing at a hosted service by mistake.

The server must support OpenAI Chat Completions. The same `OpenAICompatLLM` adapter provides model discovery, streaming, and tool-call parsing for local and hosted endpoints. JARVIS passes those calls through its existing pipeline engine, so its Actions and enabled Plugins remain available; successful tool use still depends on the server and model supporting compatible tool calls. Advanced settings include a smaller tool budget for some local models.

## Hosted and custom APIs

The catalogue includes OpenAI, Anthropic (Claude), Groq, DeepSeek, Mistral, xAI, OpenRouter, Together, and Cerebras. Enter the endpoint, model ID, and key if required. A custom endpoint must be compatible with OpenAI Chat Completions; an incompatible proprietary API needs a dedicated adapter. Check provider pricing and data policies.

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

Provider fields are defined in `providers/`; settings are stored under `providers` in `config/api_keys.json`. The keys in it are protected by the system (on Windows by DPAPI) and only open for the same user on the same computer. Never publish keys.
