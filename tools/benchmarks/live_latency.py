"""Measure how fast Gemini hears, sees and acts.

    python tools/benchmarks/live_latency.py [rounds]

Uses the Gemini key saved in JARVIS and costs a few cents. It sends a sentence
spoken by the Windows system voice and drawn pictures of a window, never the
real screen or microphone. The tools only record that they were called.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import websockets
from google import genai
from google.genai import types
from PIL import Image, ImageDraw, ImageFont

from memory.config_manager import get_gemini_key

LIVE = ("gemini-3.1-flash-live-preview", "gemini-live-1")
STILL = "gemini-3.5-flash-lite"
BUTTONS = ["Save", "Export", "Share", "Settings"]
TOOL = {
    "name": "press",
    "description": "Press a control in the window by its name.",
    "parameters": {
        "type": "OBJECT",
        "properties": {"name": {"type": "STRING"}},
        "required": ["name"],
    },
}
RULES = (
    "You operate a window for the user. Act at once with the press tool. "
    "Do not talk before acting."
)


def speech(text: str) -> bytes:
    path = Path(tempfile.gettempdir()) / "jarvis_bench.wav"
    script = (
        "Add-Type -AssemblyName System.Speech;"
        "$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,"
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,"
        "[System.Speech.AudioFormat.AudioChannel]::Mono);"
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SetOutputToWaveFile('{path}',$f);$s.Speak('{text}');$s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True)
    with wave.open(str(path)) as sound:
        data = sound.readframes(sound.getnframes())
    path.unlink()
    while data.endswith(b"\0\0"):  # the clock starts at the last sound
        data = data[:-2]
    return data


def window(dialog: bool = False) -> bytes:
    image = Image.new("RGB", (1280, 720), "#f4f4f4")
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(28)
    for i, name in enumerate(BUTTONS):
        draw.rectangle((60 + i * 220, 40, 240 + i * 220, 100), "#ffffff", "#888888")
        draw.text((85 + i * 220, 52), name, "#111111", font)
    if dialog:
        draw.rectangle((380, 240, 900, 480), "#ffffff", "#222222", 3)
        draw.text((420, 270), "Update finished", "#111111", font)
        draw.rectangle((700, 400, 860, 450), "#2255cc")
        draw.text((730, 408), "Restart", "#ffffff", font)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=70)
    return out.getvalue()


def config() -> dict:
    return {
        "response_modalities": ["AUDIO"],
        "system_instruction": RULES,
        "tools": [{"function_declarations": [TOOL]}],
    }


async def spoken(client, model: str, sound: bytes) -> dict:
    """From the end of speech to the first tool call and the first sound."""
    async with client.aio.live.connect(model=model, config=config()) as session:
        ended = None

        async def talk():
            nonlocal ended
            for i in range(0, len(sound), 640):
                await session.send_realtime_input(
                    audio=types.Blob(
                        data=sound[i : i + 640], mime_type="audio/pcm;rate=16000"
                    )
                )
                await asyncio.sleep(0.02)
            ended = time.perf_counter()
            while True:  # an open microphone in a quiet room
                await session.send_realtime_input(
                    audio=types.Blob(data=bytes(640), mime_type="audio/pcm;rate=16000")
                )
                await asyncio.sleep(0.02)

        talking = asyncio.create_task(talk())
        found = {}
        try:
            async for message in session.receive():
                now = time.perf_counter()
                if message.tool_call:
                    call = message.tool_call.function_calls[0]
                    found["action"] = now - ended if ended else 0.0
                    found["right"] = "sett" in str(call.args.get("name", "")).lower()
                    break
                if message.data and "voice" not in found:
                    found["voice"] = now - ended if ended else 0.0
        finally:
            talking.cancel()
        return found


async def noticed(key: str, model: str) -> dict:
    """From sending a changed picture to a tool call nobody asked for by voice.

    Speaks to the service directly: google-genai 2.31 does not know
    `proactiveVideo` yet.
    """
    url = (
        "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage"
        ".v1beta.GenerativeService.BidiGenerateContent"
    )
    task = (
        " Watch the window. When a dialog appears, press its button at once."
        " Until then stay silent."
    )
    setup = {
        "model": f"models/{model}",
        "generationConfig": {"responseModalities": ["AUDIO"]},
        "systemInstruction": {"parts": [{"text": RULES + task}]},
        "tools": [{"functionDeclarations": [TOOL]}],
        "proactivity": {"proactiveAudio": True, "proactiveVideo": True},
    }
    async with websockets.connect(
        url, additional_headers={"x-goog-api-key": key}, max_size=None
    ) as socket:
        await socket.send(json.dumps({"setup": setup}))
        await socket.recv()
        changed = None

        def media(kind: str, data: bytes, mime: str) -> str:
            blob = {"data": base64.b64encode(data).decode(), "mimeType": mime}
            return json.dumps({"realtimeInput": {kind: blob}})

        async def film():
            nonlocal changed
            for tick in range(200):  # quiet sound all the time, a picture a second
                if tick % 10 == 0:
                    await socket.send(media("video", window(tick >= 30), "image/jpeg"))
                    if tick == 30:
                        changed = time.perf_counter()
                await socket.send(media("audio", bytes(3200), "audio/pcm;rate=16000"))
                await asyncio.sleep(0.1)

        filming = asyncio.create_task(film())
        try:
            async for text in socket:
                message = json.loads(text)
                if "toolCall" in message:
                    call = message["toolCall"]["functionCalls"][0]
                    if changed is None:
                        return {"right": False}
                    return {
                        "action": time.perf_counter() - changed,
                        "right": "restart" in str(call.get("args")).lower(),
                    }
            return {}
        finally:
            filming.cancel()


async def still(client, with_picture: bool) -> dict:
    """One ordinary request: a picture, or the names of the controls."""
    seen = (
        types.Part.from_bytes(data=window(), mime_type="image/jpeg")
        if with_picture
        else types.Part(text="Controls: " + ", ".join(f"button '{b}'" for b in BUTTONS))
    )
    start = time.perf_counter()
    reply = await client.aio.models.generate_content(
        model=STILL,
        contents=[
            types.Content(
                role="user", parts=[seen, types.Part(text="Open the settings.")]
            )
        ],
        config={
            "system_instruction": RULES,
            "tools": [{"function_declarations": [TOOL]}],
            "tool_config": {"function_calling_config": {"mode": "ANY"}},
        },
    )
    took = time.perf_counter() - start
    calls = reply.function_calls or []
    return {
        "action": took,
        "right": bool(calls) and "sett" in str(calls[0].args).lower(),
    }


async def repeat(label: str, rounds: int, make) -> None:
    results, problem = [], ""
    for _ in range(rounds):
        try:
            results.append(await asyncio.wait_for(make(), 30))
        except Exception as error:  # noqa: BLE001 - a failed round is a result
            problem = f"{type(error).__name__}: {str(error)[:110]}"
    line = f"{label:<46}{sum(r.get('right', False) for r in results)}/{rounds} right"
    for key in ("action", "voice"):
        values = [r[key] for r in results if key in r]
        if values:
            line += f"  {key} {statistics.median(values):.2f} s ({min(values):.2f} to {max(values):.2f})"
    print(line + (f"  [{problem}]" if problem else ""), flush=True)


async def main() -> None:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    key = get_gemini_key()
    if not key:
        raise SystemExit("No Gemini key is saved in JARVIS.")
    client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
    sound = speech("Please open the settings.")
    jobs = []
    if "--video" in sys.argv:
        for model in LIVE[1:]:
            await repeat(
                f"{model}: notices a change", rounds, lambda m=model: noticed(key, m)
            )
        return
    for model in LIVE:
        jobs.append(
            repeat(f"{model}: speech", rounds, lambda m=model: spoken(client, m, sound))
        )
    jobs.append(
        repeat(f"{LIVE[1]}: notices a change", rounds, lambda: noticed(key, LIVE[1]))
    )
    jobs.append(repeat(f"{STILL}: picture", rounds, lambda: still(client, True)))
    jobs.append(
        repeat(f"{STILL}: names of controls", rounds, lambda: still(client, False))
    )
    await asyncio.gather(*jobs)


if __name__ == "__main__":
    asyncio.run(main())
