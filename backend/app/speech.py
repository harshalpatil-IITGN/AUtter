"""Optional, memory-only Sarvam transcription with bounded input and output."""
import asyncio
import io
import os
from pathlib import Path
import time
import wave

import httpx2 as httpx
from dotenv import dotenv_values
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .guardrails.mask import mask_question


def install_speech(app, *, fixture=False, settings=None, transcribe=None):
    values = dict(settings) if settings is not None else {
        **dotenv_values(Path(__file__).resolve().parents[2] / '.env', interpolate=False),
        **os.environ,
    }
    try:
        seconds = int(values.get('AUTTAR_VOICE_MAX_SECONDS') or 30)
        if not 1 <= seconds <= 30:
            raise ValueError()
    except ValueError:
        raise ValueError('AUTTAR_VOICE_MAX_SECONDS must be an integer from 1 to 30') from None
    enabled = fixture or (values.get('AUTTAR_SPEECH_PROVIDER') == 'sarvam' and bool(values.get('SARVAM_API_KEY')))
    active = asyncio.Semaphore(2)
    recent = []  # Global cap avoids trusting forwarded IPs and unbounded client maps.
    max_bytes = seconds * 32000 + 4096

    def error(code, status):
        return JSONResponse({'code': code}, status_code=status, headers={'Cache-Control': 'no-store'})

    def provider(audio, mode):
        if fixture:
            return 'Synthetic voice fixture: savings account information'
        with httpx.stream('POST', 'https://api.sarvam.ai/speech-to-text',
                           headers={'api-subscription-key': values['SARVAM_API_KEY']},
                           files={'file': ('speech.wav', audio, 'audio/wav')},
                           data={'model': values.get('AUTTAR_SARVAM_MODEL') or 'saaras:v4',
                                 'mode': mode, 'language_code': 'unknown'},
                           timeout=httpx.Timeout(30, connect=5), follow_redirects=False) as response:
            if response.status_code != 200:
                raise RuntimeError('speech_unavailable' if response.status_code in (401, 402, 403) else
                                   'rate_limited' if response.status_code == 429 else 'speech_failed')
            data = bytearray()
            for part in response.iter_bytes(4096):
                data.extend(part)
                if len(data) > 65536:
                    raise RuntimeError('speech_failed')
            import json
            return json.loads(data)['transcript']

    @app.get('/v1/speech/config')
    def config():
        return JSONResponse({'enabled': enabled, 'max_seconds': seconds, 'fixture': fixture},
                            headers={'Cache-Control': 'no-store'})

    @app.post('/v1/speech/transcriptions')
    async def transcription(request: Request, output_mode: str = 'transcribe'):
        if not enabled:
            return error('speech_unavailable', 503)
        if output_mode not in {'transcribe', 'translit', 'codemix'}:
            return error('invalid_audio', 400)
        now = time.monotonic()
        recent[:] = [at for at in recent if now - at < 60]
        if len(recent) >= 10 or active.locked():
            return error('rate_limited', 429)
        recent.append(now)
        async with active:
            audio = bytearray()
            try:
                async with asyncio.timeout(15):
                    async for part in request.stream():
                        audio.extend(part)
                        if len(audio) > max_bytes:
                            return error('too_large', 413)
                if request.headers.get('content-type', '').split(';')[0] != 'audio/wav':
                    return error('invalid_audio', 400)
                with wave.open(io.BytesIO(audio), 'rb') as wav:
                    frames = wav.getnframes()
                    if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth()) != (1, 16000, 2):
                        return error('invalid_audio', 400)
                    if not 0 < frames <= seconds * 16000 or len(wav.readframes(frames)) != frames * 2:
                        return error('invalid_audio', 400)
                raw = await run_in_threadpool(transcribe or provider, bytes(audio), output_mode)
                if not isinstance(raw, str) or len(raw) > 10000:
                    return error('speech_failed', 502)
                masked = mask_question(raw)
                del raw
                return JSONResponse({'text': '[Sensitive question omitted]' if masked.sensitive else masked.text,
                                     'sensitive': masked.sensitive},
                                    headers={'Cache-Control': 'no-store'})
            except Exception as exc:
                code = str(exc) if isinstance(exc, RuntimeError) else ''
                code = code if code in {'speech_unavailable', 'rate_limited'} else 'speech_failed'
                if isinstance(exc, (wave.Error, EOFError)):
                    return error('invalid_audio', 400)
                return error(code, {'speech_unavailable': 503, 'rate_limited': 429}.get(code, 502))
            finally:
                audio.clear()

    return enabled
