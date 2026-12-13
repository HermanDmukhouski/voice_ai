MIME_EXTENSIONS: dict[str, str] = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/wave": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "video/mp4": "mp4",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/flac": "flac",
}


def resolve_mime(content_type: str | None, filename: str | None) -> str | None:
    if content_type:
        found = _base_mime(content_type)
        if found:
            return found
    if filename and "." in filename:
        extension = filename.rsplit(".", 1)[1].lower()
        for mime, candidate in MIME_EXTENSIONS.items():
            if candidate == extension:
                return mime
    return None


def extension_for(mime: str) -> str:
    return MIME_EXTENSIONS[mime]


def _base_mime(value: str) -> str | None:
    base = value.split(";", 1)[0].strip().lower()
    if base not in MIME_EXTENSIONS:
        return None
    return base
