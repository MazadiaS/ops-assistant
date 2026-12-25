"""A small speech server for the voice mode, for people who do not want to send audio to anybody else.

It speaks the same language as the audio endpoints of OpenAI. Whisper listens and
Pocket TTS speaks, both on an ordinary processor.
"""

import os

# ONNX Runtime comes with Whisper, and would tell Microsoft how it is used:
# https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
