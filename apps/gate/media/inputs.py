"""Validate the small set of fields accepted from local clients."""
import base64

IMAGES = {"image/png", "image/jpeg", "image/webp"}
AUDIO = {"audio/mpeg", "audio/wav", "audio/mp4", "audio/aac", "audio/flac", "audio/ogg"}


class InvalidInput(ValueError):
    pass


def fields(data, required, optional=()):
    if not set(required) <= data.keys() <= set(required).union(optional):
        raise InvalidInput
    for value in data.values():
        if not isinstance(value, str) or not value.strip():
            raise InvalidInput


def asset(url, allowed):
    header, _, encoded = url.partition(",")
    mime = header.removeprefix("data:").removesuffix(";base64")
    if mime not in allowed or header != f"data:{mime};base64" or not encoded:
        raise InvalidInput
    try:
        raw = base64.b64decode(encoded, validate=True)
    except ValueError:
        raise InvalidInput from None
    return mime, encoded, raw
