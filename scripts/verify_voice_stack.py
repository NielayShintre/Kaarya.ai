"""Phase 1 Voice Stack Probe & End-to-End Capability Verifier.

Tests live credentials from .env for:
1. Sarvam TTS (bulbul:v4-flash, hi-IN, aparna_hi_customer)
2. Sarvam STTRealtime entitlement check (saaras:v4, mode=codemix) & standard STT
3. Gemini models via OpenRouter (OPENROUTER_API_KEY) + tool calling
4. LiveKit Cloud API & AccessToken generation
5. Optional WebRTC live round-trip (--e2e) when an agent worker is running
"""
from __future__ import annotations

import argparse
import asyncio
import os
import time
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from livekit import api as lkapi
from livekit import rtc
from livekit.agents import RunContext, function_tool, llm as lk_llm
from livekit.agents import stt as lk_stt
from livekit.plugins import openai as lk_openai
from livekit.plugins import sarvam

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

SAMPLE_HINGLISH = "Namaste, mere bathroom ka pipe leak ho raha hai Andheri West mein."


def _resample_22050_to_16000(frames: list[rtc.AudioFrame]) -> list[rtc.AudioFrame]:
    resampler = rtc.AudioResampler(input_rate=22050, output_rate=16000, num_channels=1)
    out: list[rtc.AudioFrame] = []
    for frame in frames:
        out.extend(resampler.push(frame))
    out.extend(resampler.flush())
    return out


async def probe_sarvam(http_session: aiohttp.ClientSession) -> list[rtc.AudioFrame]:
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        print("[SARVAM] SKIPPED: SARVAM_API_KEY not set")
        return []

    print("\n--- 1. Sarvam TTS (bulbul:v4-flash, hi-IN, aparna_hi_customer) ---")
    tts = sarvam.TTS(
        target_language_code="hi-IN",
        model="bulbul:v4-flash",
        speaker="aparna_hi_customer",
        speech_sample_rate=22050,
        pace=1.0,
        api_key=api_key,
        http_session=http_session,
    )
    t0 = time.perf_counter()
    tts_frames: list[rtc.AudioFrame] = []
    async with tts.synthesize(SAMPLE_HINGLISH) as stream:
        async for ev in stream:
            tts_frames.append(ev.frame)
    dt = time.perf_counter() - t0
    total_samples = sum(f.samples_per_channel for f in tts_frames)
    duration_sec = total_samples / 22050.0
    print(f"[SARVAM TTS] OK in {dt:.2f}s | frames={len(tts_frames)} | audio={duration_sec:.2f}s")

    frames_16k = _resample_22050_to_16000(tts_frames)
    combined_bytes = b"".join(bytes(f.data) for f in frames_16k)
    full_16k = rtc.AudioFrame(
        data=combined_bytes,
        sample_rate=16000,
        num_channels=1,
        samples_per_channel=len(combined_bytes) // 2,
    )

    print("\n--- 2. Sarvam STTRealtime Entitlement Probe ---")
    for model_name in ("saaras:v4", "saaras:v3-realtime"):
        try:
            rt_stt = sarvam.STTRealtime(
                language="hi-IN",
                model=model_name,
                mode="codemix",
                api_key=api_key,
                http_session=http_session,
            )
            stream = rt_stt.stream()
            chunk_size = 1600  # 100ms at 16kHz int16
            for i in range(0, len(combined_bytes), chunk_size * 2):
                chunk = combined_bytes[i : i + chunk_size * 2]
                if not chunk:
                    continue
                stream.push_frame(
                    rtc.AudioFrame(
                        data=chunk,
                        sample_rate=16000,
                        num_channels=1,
                        samples_per_channel=len(chunk) // 2,
                    )
                )
            silence = b"\x00" * (16000 * 2)
            stream.push_frame(
                rtc.AudioFrame(
                    data=silence,
                    sample_rate=16000,
                    num_channels=1,
                    samples_per_channel=16000,
                )
            )
            stream.end_input()

            transcripts: list[str] = []

            async def _read_rt(rt_stream=stream, out_list=transcripts) -> None:
                async for ev in rt_stream:
                    if ev.type == lk_stt.SpeechEventType.FINAL_TRANSCRIPT and ev.alternatives:
                        out_list.append(ev.alternatives[0].text)

            await asyncio.wait_for(_read_rt(), timeout=12.0)
            await stream.aclose()
            print(f"[SARVAM STTRealtime ({model_name})] OK -> {transcripts}")
            break
        except Exception as exc:
            print(f"[SARVAM STTRealtime ({model_name})] UNAVAILABLE/ERROR: {type(exc).__name__}: {exc}")

    print("\n--- 3. Sarvam Standard STT (saaras:v4, mode=codemix) ---")
    try:
        std_stt = sarvam.STT(
            language="hi-IN",
            model="saaras:v4",
            mode="codemix",
            api_key=api_key,
            http_session=http_session,
        )
        t0 = time.perf_counter()
        event = await std_stt.recognize(full_16k)
        dt = time.perf_counter() - t0
        text = event.alternatives[0].text if event.alternatives else ""
        print(f"[SARVAM STT standard] OK in {dt:.2f}s -> '{text}'")
    except Exception as exc:
        print(f"[SARVAM STT standard] ERROR: {type(exc).__name__}: {exc}")

    return tts_frames


@function_tool(description="Check supported plumbing services.")
async def _probe_tool(context: RunContext, query: str) -> str:
    return f"Pipe leakage repair supported for {query}"


async def probe_openrouter_gemini() -> None:
    or_key = os.getenv("OPENROUTER_API_KEY")
    if not or_key:
        print("\n[OPENROUTER GEMINI] SKIPPED: OPENROUTER_API_KEY not set")
        return

    print("\n--- 4. OpenRouter Latest Gemini Model & Tool Calling ---")
    chosen = os.getenv("GEMINI_MODEL", "google/gemini-4-hydrogen")
    if "/" not in chosen:
        chosen = f"google/{chosen}"

    or_llm = lk_openai.LLM.with_openrouter(
        model=chosen,
        api_key=or_key,
        app_name="Kaarya.ai",
        fallback_models=["google/gemini-3.8-flash", "google/gemini-3-flash-preview"],
        reasoning_effort=os.getenv("GEMINI_REASONING_EFFORT", "minimal"),
        temperature=0.3,
    )
    chat_ctx = lk_llm.ChatContext()
    chat_ctx.add_message(
        role="system",
        content="You are Kaarya.ai for Shree Plumbing Services. Reply in 1 short Hinglish sentence.",
    )
    chat_ctx.add_message(role="user", content=SAMPLE_HINGLISH)

    t0 = time.perf_counter()
    chunks: list[str] = []
    async with or_llm.chat(chat_ctx=chat_ctx, tools=[_probe_tool]) as stream:
        async for chunk in stream:
            if chunk.delta and chunk.delta.content:
                chunks.append(chunk.delta.content)
            if chunk.delta and chunk.delta.tool_calls:
                chunks.append(f"[TOOL:{[tc.name for tc in chunk.delta.tool_calls]}]")
    dt = time.perf_counter() - t0
    print(f"[OPENROUTER {chosen}] OK in {dt:.2f}s -> {''.join(chunks).strip()}")
    await or_llm.aclose()


async def probe_livekit() -> None:
    url = os.getenv("LIVEKIT_URL")
    key = os.getenv("LIVEKIT_API_KEY")
    secret = os.getenv("LIVEKIT_API_SECRET")
    if not (url and key and secret):
        print("\n[LIVEKIT] SKIPPED: LIVEKIT_URL / API_KEY / API_SECRET not set")
        return

    print("\n--- 5. LiveKit Cloud API & Token Dispatch Check ---")
    try:
        lk = lkapi.LiveKitAPI(url=url, api_key=key, api_secret=secret)
        rooms = await lk.room.list_rooms(lkapi.ListRoomsRequest())
        print(f"[LIVEKIT API] OK | url={url} | active_rooms={len(rooms.rooms)}")
        token = (
            lkapi.AccessToken(key, secret)
            .with_identity("probe-customer")
            .with_name("Probe Customer")
            .with_grants(
                lkapi.VideoGrants(
                    room_join=True,
                    room="kaarya-probe-room",
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .with_room_config(
                lkapi.RoomConfiguration(
                    agents=[lkapi.RoomAgentDispatch(agent_name="kaarya-voice-agent")]
                )
            )
            .to_jwt()
        )
        print(f"[LIVEKIT AccessToken] OK | jwt_len={len(token)}")
        await lk.aclose()
    except Exception as exc:
        print(f"[LIVEKIT] ERROR: {type(exc).__name__}: {exc}")


async def run_e2e_webrtc_roundtrip(http_session: aiohttp.ClientSession) -> None:
    """Connect as a WebRTC participant to backend-minted room, publish Hinglish speech, verify agent replies with audio."""
    import httpx

    print("\n--- 6. End-to-End LiveKit WebRTC Agent Round-Trip ---")
    backend_url = os.getenv("KAARYA_BACKEND_URL", "http://127.0.0.1:8000")
    async with httpx.AsyncClient(timeout=15.0) as client:
        r = await client.post(
            f"{backend_url}/api/livekit/token",
            json={"participant_name": "E2E Probe Customer", "language_hint": "codemix"},
        )
        r.raise_for_status()
        tok = r.json()
    print(f"[E2E] Token minted for room={tok['room_name']} | agent_dispatched={tok['agent_dispatched']}")

    room = rtc.Room()
    agent_joined = asyncio.Event()
    agent_audio_frames: list[rtc.AudioFrame] = []
    agent_reply_audio_done = asyncio.Event()
    agent_reply_text: list[str] = []
    agent_reply_text_done = asyncio.Event()
    collect_reply = False

    @room.on("participant_connected")
    def _on_participant(p: rtc.RemoteParticipant) -> None:
        print(f"[E2E] Participant connected: {p.identity} (kind={p.kind})")
        if "agent" in p.identity.lower() or p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT:
            agent_joined.set()

    @room.on("transcription_received")
    def _on_transcription(segments, participant, publication) -> None:
        for seg in segments:
            if seg.text.strip():
                who = participant.identity if participant else "unknown"
                print(f"[E2E TRANSCRIPT] {who}: {seg.text} (final={seg.final})")
                if collect_reply and who.startswith("agent-") and seg.final:
                    agent_reply_text.append(seg.text)
                    agent_reply_text_done.set()

    @room.on("track_subscribed")
    def _on_track(track: rtc.Track, publication, participant: rtc.RemoteParticipant) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            print(f"[E2E] Subscribed to agent audio track from {participant.identity}")
            audio_stream = rtc.AudioStream(track)

            async def _consume() -> None:
                async for ev in audio_stream:
                    agent_audio_frames.append(ev.frame)
                    if collect_reply and len(agent_audio_frames) >= 20:
                        agent_reply_audio_done.set()

            asyncio.create_task(_consume())

    await room.connect(tok["server_url"], tok["token"])
    print("[E2E] Browser-sim client connected to LiveKit room")

    # Publish 16kHz mono mic track
    source = rtc.AudioSource(16000, 1)
    track = rtc.LocalAudioTrack.create_audio_track("microphone", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )

    try:
        await asyncio.wait_for(agent_joined.wait(), timeout=20.0)
    except asyncio.TimeoutError:
        print("[E2E] FAIL: Agent did not join room within 20s")
        await room.disconnect()
        raise

    # Wait for the full initial greeting to finish playing before customer speaks
    await asyncio.sleep(8.0)
    greeting_frames = len(agent_audio_frames)
    print(f"[E2E] Initial agent greeting frames received: {greeting_frames}")

    # Synthesize customer Hinglish request via Sarvam TTS and stream at real-time cadence
    tts = sarvam.TTS(
        target_language_code="hi-IN",
        model="bulbul:v3",
        speaker="ritu",
        speech_sample_rate=22050,
        pace=1.0,
        api_key=os.getenv("SARVAM_API_KEY"),
        http_session=http_session,
    )
    tts_frames: list[rtc.AudioFrame] = []
    async with tts.synthesize(SAMPLE_HINGLISH) as stream:
        async for ev in stream:
            tts_frames.append(ev.frame)
    frames_16k = _resample_22050_to_16000(tts_frames)
    raw = b"".join(bytes(f.data) for f in frames_16k)

    agent_audio_frames.clear()
    agent_reply_audio_done.clear()
    agent_reply_text_done.clear()
    collect_reply = True

    # Stream 20ms chunks (320 samples = 640 bytes)
    step = 640
    for i in range(0, len(raw), step):
        chunk = raw[i : i + step]
        if len(chunk) < step:
            chunk = chunk + b"\x00" * (step - len(chunk))
        await source.capture_frame(
            rtc.AudioFrame(data=chunk, sample_rate=16000, num_channels=1, samples_per_channel=320)
        )
        await asyncio.sleep(0.02)

    # Push 2.5s silence for VAD endpointing
    silence_chunk = b"\x00" * step
    for _ in range(125):
        await source.capture_frame(
            rtc.AudioFrame(
                data=silence_chunk, sample_rate=16000, num_channels=1, samples_per_channel=320
            )
        )
        await asyncio.sleep(0.02)

    try:
        await asyncio.wait_for(
            asyncio.gather(agent_reply_audio_done.wait(), agent_reply_text_done.wait()),
            timeout=30.0,
        )
        print(
            f"[E2E] SUCCESS! Agent responded with {len(agent_audio_frames)} audio frames "
            f"and transcript: {agent_reply_text}"
        )
    except asyncio.TimeoutError:
        print(
            f"[E2E] PARTIAL/TIMEOUT: frames={len(agent_audio_frames)} reply_text={agent_reply_text}"
        )
        raise
    finally:
        await room.disconnect()


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--e2e", action="store_true", help="Run live WebRTC room round-trip against running backend+agent")
    args = parser.parse_args()

    async with aiohttp.ClientSession() as http_session:
        if args.e2e:
            await run_e2e_webrtc_roundtrip(http_session)
        else:
            await probe_sarvam(http_session)
            await probe_openrouter_gemini()
            await probe_livekit()


if __name__ == "__main__":
    asyncio.run(main())
