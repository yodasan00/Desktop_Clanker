"""Voice interaction pipeline: PTT, wake-word, VAD, STT, TTS, and barge-in."""

import asyncio
import logging
from uuid import uuid4

from clanker_core.audio.models import (
    AudioSource,
    InteractionState,
    TTSRequest,
)
from clanker_core.audio.playback import AudioPlaybackQueue
from clanker_core.audio.vad import VADProvider
from clanker_core.audio.wakeword import WakeWordDetector
from clanker_core.bus.event_bus import Event, EventBus
from clanker_core.orchestrator.conversation import ConversationOrchestrator
from clanker_core.providers.base import LLMEventType, TurnCancellationToken
from clanker_core.providers.stt import STTProvider
from clanker_core.providers.tts import LocalTTSRouter

logger = logging.getLogger(__name__)

_SENTENCE_ENDINGS = (".", "!", "?", "\n")


class VoicePipeline:
    """Coordinates voice capture, STT, LLM orchestration, local TTS, and barge-in."""

    def __init__(
        self,
        orchestrator: ConversationOrchestrator,
        stt: STTProvider,
        tts: LocalTTSRouter,
        playback: AudioPlaybackQueue,
        vad: VADProvider,
        event_bus: EventBus | None = None,
        wake_word: WakeWordDetector | None = None,
        wake_word_threshold: float = 0.5,
        barge_in_enabled: bool = True,
        sample_rate: int = 16000,
    ) -> None:
        self._orchestrator = orchestrator
        self._stt = stt
        self._tts = tts
        self._playback = playback
        self._vad = vad
        self._bus = event_bus or EventBus()
        self._wake_word = wake_word
        self._wake_threshold = wake_word_threshold
        self._barge_in_enabled = barge_in_enabled
        self._sample_rate = sample_rate

        self._state = InteractionState.IDLE
        self._muted = False
        self._active_turn_id: str | None = None
        self._active_tts_token: TurnCancellationToken | None = None

    @property
    def state(self) -> InteractionState:
        return self._state

    @property
    def muted(self) -> bool:
        return self._muted

    @muted.setter
    def muted(self, value: bool) -> None:
        self._muted = value

    async def trigger_barge_in(self) -> None:
        """Cancel active speech output and LLM/TTS work immediately."""
        if not self._barge_in_enabled:
            return
        self._state = InteractionState.INTERRUPTED
        self._orchestrator.cancel_active_turn()
        if self._active_tts_token is not None:
            self._active_tts_token.cancel()
        if self._active_turn_id is not None:
            await self._playback.cancel_turn(self._active_turn_id)
        self._state = InteractionState.LISTENING

    async def process_wake_frame(self, frame_pcm16: bytes) -> bool:
        """Feed a frame to the wake-word detector; returns True if triggered."""
        if self._muted or self._wake_word is None:
            return False
        score = self._wake_word.process_frame(frame_pcm16)
        if score >= self._wake_threshold:
            await self._bus.publish(
                Event(
                    name="audio.wake_detected",
                    payload={"keyword": self._wake_word.keyword, "score": score},
                )
            )
            if self._state == InteractionState.SPEAKING and self._barge_in_enabled:
                await self.trigger_barge_in()
            else:
                self._state = InteractionState.LISTENING
            return True
        return False

    async def process_utterance(
        self,
        frames_pcm16: list[bytes],
        source: AudioSource = AudioSource.PUSH_TO_TALK,
    ) -> str:
        """Run VAD -> STT -> Orchestrator -> Local TTS -> Playback for one utterance."""
        if self._muted:
            return ""

        if source == AudioSource.PUSH_TO_TALK:
            await self._bus.publish(Event(name="audio.ptt_pressed"))
            if self._state == InteractionState.SPEAKING and self._barge_in_enabled:
                await self.trigger_barge_in()

        self._state = InteractionState.LISTENING
        speech_frames = [
            f for f in frames_pcm16 if self._vad.is_speech(f, self._sample_rate)
        ]
        if not speech_frames:
            self._state = InteractionState.IDLE
            return ""

        await self._bus.publish(Event(name="audio.speech_started"))
        await self._bus.publish(Event(name="audio.speech_ended"))

        self._state = InteractionState.TRANSCRIBING
        audio_bytes = b"".join(frames_pcm16)
        transcript = await self._stt.transcribe(
            audio_bytes, sample_rate=self._sample_rate, source=source
        )
        await self._bus.publish(
            Event(
                name="speech.transcribed",
                payload={"text": transcript.text, "source": source.value},
            )
        )
        if not transcript.text.strip():
            self._state = InteractionState.IDLE
            return ""

        self._state = InteractionState.THINKING
        turn_id = uuid4().hex
        self._active_turn_id = turn_id
        tts_token = TurnCancellationToken()
        self._active_tts_token = tts_token

        full_reply: list[str] = []
        sentence_buf = ""

        try:
            async for event in self._orchestrator.handle_user_message(transcript.text):
                if tts_token.is_cancelled:
                    break
                if event.type == LLMEventType.TOKEN and event.text_delta:
                    full_reply.append(event.text_delta)
                    sentence_buf += event.text_delta
                    if sentence_buf.rstrip().endswith(_SENTENCE_ENDINGS):
                        await self._speak_segment(sentence_buf.strip(), turn_id, tts_token)
                        sentence_buf = ""

            if sentence_buf.strip() and not tts_token.is_cancelled:
                await self._speak_segment(sentence_buf.strip(), turn_id, tts_token)

            if not tts_token.is_cancelled:
                self._state = InteractionState.FOLLOW_UP
            return "".join(full_reply).strip()
        except Exception:
            self._state = InteractionState.ERROR
            logger.exception("VoicePipeline error during turn %s", turn_id)
            raise
        finally:
            if self._active_tts_token is tts_token:
                self._active_tts_token = None
            if self._active_turn_id == turn_id:
                self._active_turn_id = None

    async def _speak_segment(
        self,
        text: str,
        turn_id: str,
        cancel_token: TurnCancellationToken,
    ) -> None:
        if not text or cancel_token.is_cancelled:
            return
        self._state = InteractionState.SPEAKING
        mood = self._orchestrator.mood_manager.state.mood.value
        req = TTSRequest(turn_id=turn_id, text=text, emotion=mood)
        async for chunk in self._tts.synthesize(req, cancel_token=cancel_token):
            if cancel_token.is_cancelled:
                return
            await self._bus.publish(
                Event(
                    name="tts.chunk_ready",
                    turn_id=turn_id,
                    payload={"sequence": chunk.sequence, "bytes": len(chunk.payload)},
                )
            )
            await self._playback.enqueue(chunk)
            await asyncio.sleep(0)
