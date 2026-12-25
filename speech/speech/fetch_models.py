"""Downloads the models while the image is built, so that the server starts without the internet."""

from speech import models

models.whisper()
for voice in models.VOICES:
    models.voice_state(voice)
print(f"Whisper {models.WHISPER_MODEL} and {len(models.VOICES)} voices are in place.")
