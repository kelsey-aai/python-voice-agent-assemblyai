# voice_agent.py (part 1): configuration and speech-to-text
import asyncio
import base64
import contextlib
import json
import os
from urllib.parse import urlencode

import httpx
import pyaudio
import websockets
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.environ["ASSEMBLYAI_API_KEY"]

MIC_RATE = 16000   # audio we send to speech-to-text
TTS_RATE = 24000   # audio text-to-speech sends back
CHUNK = 1600       # 100 ms of 16 kHz audio per WebSocket message
BARGE_IN = False   # set to True when you wear headphones

GREETING = "Hi! I'm your voice agent. What can I help you with?"
SYSTEM_PROMPT = (
    "You are a friendly voice agent. Reply in one or two short sentences. "
    "Write plain sentences with punctuation and no lists, markdown or emojis, "
    "because your reply is read aloud. "
    f"You have already greeted the user with: {GREETING}"
)

STT_URL = "wss://streaming.assemblyai.com/v3/ws?" + urlencode({
    "speech_model": "assemblyai-stt-3-7-realtime-agent",
    "sample_rate": MIC_RATE,
    "mode": "balanced",
})

LLM_URL = "https://llm-gateway.assemblyai.com/v1/chat/completions"
LLM_MODEL = "claude-haiku-5-5"  # any model from the LLM Gateway model list

TTS_URL = "wss://tts.us.assemblyai.com/v1/ws?" + urlencode({
    "model_id": "assemblyai-tts-1-1",
    "voice_id": "aai-kyla",
    "language": "english",
    "sample_rate": TTS_RATE,
    "encoding": "pcm_s16le",
})


class VoiceAgent:
    def __init__(self, stt, tts, http):
        self.stt, self.tts, self.http = stt, tts, http
        self.audio = pyaudio.PyAudio()
        self.mic = self.audio.open(
            format=pyaudio.paInt16, channels=1, rate=MIC_RATE,
            input=True, frames_per_buffer=CHUNK,
        )
        self.speaker = self.audio.open(
            format=pyaudio.paInt16, channels=1, rate=TTS_RATE, output=True,
        )
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]
        self.playback = asyncio.Queue()
        self.speaking = False    # the agent is talking
        self.dropping = False    # True between our Cancel and the server's Cancelled
        self.reply_task = None

    async def send_mic(self):
        """Read 100 ms of microphone audio at a time and send it as a binary frame."""
        while True:
            data = await asyncio.to_thread(
                self.mic.read, CHUNK, exception_on_overflow=False
            )
            if self.speaking and not BARGE_IN:
                continue  # don't let the agent hear itself through the speakers
            await self.stt.send(data)

    async def receive_stt(self):
        """Print partial transcripts and act on finished turns."""
        async for raw in self.stt:
            msg = json.loads(raw)
            kind = msg.get("type")

            if kind == "SpeechStarted":
                if self.speaking and BARGE_IN:
                    await self.interrupt()
            elif kind == "Turn":
                text = msg.get("transcript", "").strip()
                if not text:
                    continue
                if msg.get("end_of_turn"):
                    print(f"\rYou: {text}")
                    self.start_reply(text)
                else:
                    print(f"\r... {text}", end="", flush=True)
            elif kind == "Termination":
                break
            elif kind == "Error":
                print(f"\nSpeech-to-text error {msg.get('error_code')}: {msg.get('error')}")
                break

    def start_reply(self, user_text):
        """Answer a finished turn. A newer turn replaces a reply still in progress."""
        if self.reply_task and not self.reply_task.done():
            self.reply_task.cancel()
        self.reply_task = asyncio.create_task(self.respond(user_text))

    async def respond(self, user_text):
        if self.history[-1]["role"] == "user":
            # The user kept talking before we answered: treat it as one message.
            self.history[-1]["content"] += " " + user_text
        else:
            self.history.append({"role": "user", "content": user_text})

        reply = await self.ask_llm()
        self.history.append({"role": "assistant", "content": reply})
        print(f"Agent: {reply}")
        await self.say(reply)

    async def ask_llm(self):
        try:
            response = await self.http.post(
                LLM_URL,
                headers={"authorization": API_KEY},
                json={"model": LLM_MODEL, "messages": self.history, "max_tokens": 300},
            )
            response.raise_for_status()
            choices = response.json().get("choices") or []
            text = "".join(c["message"].get("content") or "" for c in choices)
            return text.strip() or "Sorry, I didn't catch that. Could you say it again?"
        except httpx.HTTPError as err:
            print(f"LLM error: {err}")
            return "Sorry, I'm having trouble right now. Could you say that again?"

    async def say(self, text):
        """Send one reply to text-to-speech and tell speech-to-text what was said."""
        self.speaking = True
        await self.tts.send(json.dumps({"type": "Generate", "text": text}))
        await self.tts.send(json.dumps({"type": "Flush"}))
        await self.stt.send(json.dumps({
            "type": "UpdateConfiguration",
            "agent_context": text[-1750:],
        }))

    async def receive_tts(self):
        """Queue audio as it arrives. Keep reading so the server never waits on us."""
        async for raw in self.tts:
            msg = json.loads(raw)
            kind = msg.get("type")

            if kind == "Audio" and not self.dropping:
                self.playback.put_nowait(base64.b64decode(msg["audio"]))
            elif kind == "FlushDone" and not self.dropping:
                self.playback.put_nowait(None)  # marks the end of this reply
            elif kind == "Cancelled":
                self.dropping = False
            elif kind == "Error":
                print(f"\nText-to-speech error {msg.get('error_code')}: {msg.get('error')}")
                break

    async def play_audio(self):
        """Play queued audio in order: raw 24 kHz, 16-bit mono PCM."""
        while True:
            chunk = await self.playback.get()
            if chunk is None:
                await asyncio.sleep(0.3)  # let the speaker buffer drain
                self.speaking = False
                continue
            await asyncio.to_thread(self.speaker.write, chunk)

    async def keep_tts_alive(self):
        """A text-to-speech session closes after two idle minutes. Reset the timer."""
        while True:
            await asyncio.sleep(60)
            await self.tts.send(json.dumps({"type": "KeepAlive"}))

    async def interrupt(self):
        """Barge-in: stop synthesis on the server and drop audio we haven't played."""
        self.dropping = True
        await self.tts.send(json.dumps({"type": "Cancel"}))
        while not self.playback.empty():
            self.playback.get_nowait()
        self.speaking = False

    async def run(self):
        print(f"Agent: {GREETING}")
        await self.say(GREETING)
        tasks = [
            asyncio.create_task(job)
            for job in (
                self.send_mic(), self.receive_tts(),
                self.play_audio(), self.keep_tts_alive(),
            )
        ]
        try:
            await self.receive_stt()
        finally:
            for task in tasks:
                task.cancel()
            with contextlib.suppress(Exception):
                # Streaming is billed for as long as the session is open, so close it.
                await self.stt.send(json.dumps({"type": "Terminate"}))
                await self.tts.send(json.dumps({"type": "Terminate"}))
            self.mic.close()
            self.speaker.close()
            self.audio.terminate()


async def main():
    headers = {"Authorization": API_KEY}
    async with websockets.connect(STT_URL, additional_headers=headers) as stt, \
               websockets.connect(TTS_URL, additional_headers=headers) as tts, \
               httpx.AsyncClient(timeout=30) as http:
        # Each server speaks first: Begin on success, Error on a bad key or parameter.
        for name, ws in (("Speech-to-text", stt), ("Text-to-speech", tts)):
            first = json.loads(await ws.recv())
            if first.get("type") != "Begin":
                raise SystemExit(f"{name} refused the session: {first}")

        print("Voice agent ready. Start speaking...")
        await VoiceAgent(stt, tts, http).run()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nGoodbye.")
