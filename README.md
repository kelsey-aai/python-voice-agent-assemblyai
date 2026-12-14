# Python voice agent with AssemblyAI

A complete voice agent in one Python file. It listens through your microphone, answers out loud through your speakers, keeps context across the conversation, and (with headphones) stops talking when you interrupt it.

- **Speech-to-text:** AssemblyAI-STT-3.7-Realtime-Agent (`assemblyai-stt-3-7-realtime-agent`) over the streaming WebSocket, with built-in turn detection (`mode=balanced`).
- **LLM:** a model called through AssemblyAI's [LLM Gateway](https://www.assemblyai.com/docs/llm-gateway/quickstart) (`claude-haiku-5-5` by default).
- **Text-to-speech:** AssemblyAI-TTS-1.1 (`assemblyai-tts-1-1`, voice `aai-kyla`) over the text-to-speech WebSocket, played as it streams back.

After each reply, the agent sends its own words to speech-to-text as `agent_context`, so the next user turn is transcribed in context.

## Prerequisites

- Python 3.9 or later
- PortAudio for `pyaudio` (macOS: `brew install portaudio`; Debian/Ubuntu: `sudo apt install portaudio19-dev`)
- An AssemblyAI API key. [Sign up](https://www.assemblyai.com/dashboard/signup) for $50 in free credits, which cover speech-to-text and text-to-speech.
- **LLM Gateway needs a paid account.** The free credits don't cover it, so add funds before you run the full agent, or replace the body of `ask_llm` with your own LLM provider's call.

## Quick start

```bash
git clone https://github.com/kelsey-aai/python-voice-agent-assemblyai.git
cd python-voice-agent-assemblyai

python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and set ASSEMBLYAI_API_KEY

python voice_agent.py
```

You'll see "Voice agent ready. Start speaking...", hear the greeting, and the microphone goes live. Press Ctrl+C to end the session.

## Speakers or headphones

`BARGE_IN = False` (the default) mutes the microphone feed while the agent speaks, so it doesn't transcribe itself through your speakers. With headphones on, set `BARGE_IN = True` at the top of `voice_agent.py`: the microphone stays live, and when you start talking the agent sends `Cancel` to text-to-speech and drops the audio it hasn't played.

## Rate limits

Streaming limits how many **new** sessions you can open per minute: 5 on the free tier and 200 on paid accounts, rising automatically with usage. Sessions that are already open aren't capped. Each run opens one speech-to-text session and one text-to-speech session, so if a session is refused after several quick restarts, wait a minute and reconnect. See [rate limits](https://www.assemblyai.com/docs/streaming/rate-limits).

## Notes

- Streaming speech-to-text is billed for the time the WebSocket stays open. Ctrl+C sends `Terminate` to both sessions.
- The model ID in `LLM_MODEL` is an example. Pick any model from the [LLM Gateway model list](https://www.assemblyai.com/docs/llm-gateway/choose-a-model); a small, fast one suits conversation.
- `mode` accepts `min_latency`, `balanced` and `max_accuracy`. The [turn detection guide](https://www.assemblyai.com/docs/streaming/turn-detection) explains each preset and when to set `min_turn_silence` and `max_turn_silence` yourself.

## Docs

- [Streaming speech-to-text](https://www.assemblyai.com/docs/streaming/getting-started/transcribe-streaming-audio)
- [Streaming message sequence](https://www.assemblyai.com/docs/streaming/message-sequence)
- [Text-to-speech message frames](https://www.assemblyai.com/docs/tts/message-frames)
- [Text-to-speech voices](https://www.assemblyai.com/docs/tts/voices)
- [Conversation context](https://www.assemblyai.com/docs/streaming/universal-3-5-pro/context-carryover)

## License

MIT
