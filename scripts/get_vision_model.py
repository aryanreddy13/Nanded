"""Download the SigLIP backbone (~775 MB, Apache-2.0) for photo checks into the Hugging Face cache. Run once, after
`pip install -r backend/requirements-vision.txt`; the server itself never downloads anything."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from huggingface_hub import snapshot_download  # noqa: E402

from app.vision.siglip import BACKBONE, REVISION  # noqa: E402

print(snapshot_download(BACKBONE, revision=REVISION,
                        allow_patterns=["config.json", "model.safetensors", "preprocessor_config.json"]))
