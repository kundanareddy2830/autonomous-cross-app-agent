"""Bounded Groq transcription, with no recording storage or automatic dispatch."""
from base64 import b64decode
from collections import deque
from io import BytesIO
import json
from time import monotonic
import wave

import httpx

from .accounts import AccountError

VOICE_LIMIT = 960_044
VOICE_SECONDS = 30
MODELS = ("whisper-large-v3-turbo", "whisper-large-v3")
DESTINATION = "https://api.groq.com/openai/v1/audio/transcriptions"


class Transcriber:
    def __init__(self, key, model=MODELS[0], *, transport=None):
        if model not in MODELS:
            raise ValueError("Unsupported transcription model")
        self.key, self.model, self.transport = key, model, transport
        self.requests = deque()

    def capabilities(self):
        return {"provider": "Groq", "model": self.model, "available": bool(self.key),
                "max_seconds": VOICE_SECONDS}

    def transcribe(self, value):
        if value.get("authorize_audio") is not True or value.get("model") != self.model:
            raise AccountError("Review and authorize audio disclosure first.", 403)
        if not self.key:
            raise AccountError("The local Groq key is unavailable.", 503)
        text = value.get("audio")
        if (value.get("format") != "audio/wav" or not isinstance(text, str)
                or len(text) > 4 * ((VOICE_LIMIT + 2) // 3)):
            raise AccountError("Use a WAV recording of up to 30 seconds.")
        try:
            audio = b64decode(text, validate=True)
            if not 44 < len(audio) <= VOICE_LIMIT:
                raise ValueError
            with wave.open(BytesIO(audio), "rb") as recording:
                frames = recording.getnframes()
                if recording.getparams()[:3] != (1, 2, 16000) or not 1 <= frames <= VOICE_SECONDS * 16000:
                    raise ValueError
                pcm = recording.readframes(frames)
                if len(pcm) != frames * 2:
                    raise ValueError
        except (ValueError, EOFError, wave.Error):
            raise AccountError("That recording format or duration is unsupported.") from None
        # Rebuild a small canonical WAV without arbitrary metadata or trailing bytes.
        output = BytesIO()
        with wave.open(output, "wb") as canonical:
            canonical.setparams((1, 2, 16000, frames, "NONE", "not compressed"))
            canonical.writeframes(pcm)
        now = monotonic()
        while self.requests and self.requests[0] <= now - 60:
            self.requests.popleft()
        if len(self.requests) >= 20:
            raise AccountError("Dictation is rate limited. Try again shortly.", 429)
        self.requests.append(now)
        try:
            with httpx.Client(timeout=30, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                with client.stream("POST", DESTINATION, headers={"Authorization": "Bearer " + self.key},
                                   files={"file": ("dictation.wav", output.getvalue(), "audio/wav")},
                                   data={"model": self.model, "response_format": "json"}) as response:
                    if response.status_code == 429:
                        raise AccountError("Groq is rate limited. Try again later.", 429)
                    if response.status_code in {401, 403}:
                        raise AccountError("Groq denied transcription. Check the local key and model access.", 502)
                    if response.status_code != 200:
                        raise AccountError("Groq could not transcribe this recording.", 502)
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 65536:
                            raise ValueError
                    result = json.loads(raw).get("text")
        except AccountError:
            raise
        except httpx.TimeoutException:
            raise AccountError("Transcription timed out.", 504) from None
        except (httpx.HTTPError, AttributeError, ValueError):
            raise AccountError("The transcription service returned an unusable response.", 502) from None
        if not isinstance(result, str) or not result.strip() or len(result) > 3000:
            raise AccountError("No usable transcript was returned.", 502)
        return result.strip()
