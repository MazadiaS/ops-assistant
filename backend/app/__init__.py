import os

# The same as in pyproject.toml.
__version__ = "1.0.0"

# ONNX Runtime finds out when somebody speaks and which passages fit. It also tells Microsoft how it is used, unless
# this is set before it is loaded: https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md
os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
