"""Synthesize plain text as a WAV without accepting caller-supplied SSML."""
import re
from xml.sax.saxutils import escape

from aiohttp import web

from .inputs import InvalidInput, fields
from .upstream import fetch


VOICE = re.compile(r"[a-z]{2,3}-[A-Z]{2}-[A-Za-z0-9-]+")


async def voices(cfg, data):
    fields(data, [], ["locale"])
    items = await fetch(f"https://{cfg['REGION']}.tts.speech.microsoft.com/cognitiveservices/voices/list",
                        method="GET", headers={"Ocp-Apim-Subscription-Key": cfg["key"]})
    names = [v["ShortName"] for v in items if v["Locale"] == data.get("locale", "zh-CN")
             and VOICE.fullmatch(v["ShortName"])]
    return web.json_response(names)


async def synthesize(cfg, data):
    fields(data, ["text"], ["voice"])
    voice = data.get("voice") or cfg.get("VOICE", "")
    if not VOICE.fullmatch(voice):
        raise InvalidInput
    language = "-".join(voice.split("-")[:2])
    xml = (f'<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" xml:lang="{language}">'
           f'<voice name="{voice}">{escape(data["text"])}</voice></speak>')
    audio = await fetch(f"https://{cfg['REGION']}.tts.speech.microsoft.com/cognitiveservices/v1",
                        headers={"Ocp-Apim-Subscription-Key": cfg["key"], "Content-Type": "application/ssml+xml",
                                 "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm"},
                        data=xml.encode(), binary=True)
    if not audio.startswith(b"RIFF") or audio[8:12] != b"WAVE":
        raise ValueError
    return web.Response(body=audio, content_type="audio/wav")
