"""The teammate's photo classifier: faces are blurred first, a frozen SigLIP backbone embeds the blurred photo and
`PhotoHead` classifies it. Needs requirements-vision.txt and the weights fetched once by scripts/get_vision_model.py;
nothing is downloaded at run time."""
import io
import logging
import os
import threading
from pathlib import Path

import numpy as np

from app.core.models.evidence import MAX_PIXELS
from app.vision.base import PhotoError, PhotoReading, VisionError
from app.vision.head import PhotoHead

BACKBONE = "google/siglip-base-patch16-224"
REVISION = "7fd15f0689c79d79e38b1c2e2e2370a7bf2761ed"
YUNET = "face_detection_yunet_2023mar.onnx"
_EXIF_TIMES = (306, 0x9003)  # DateTime, DateTimeOriginal
log = logging.getLogger("nyaya.vision")


def _hour(im) -> int | None:
    """Hour the photo was taken, from EXIF; nothing else of the EXIF data (GPS, device) is read."""
    exif = im.getexif()
    raw = exif.get_ifd(0x8769).get(_EXIF_TIMES[1]) or exif.get(_EXIF_TIMES[0])
    try:
        return int(str(raw)[11:13]) if raw else None
    except ValueError:
        return None


class SiglipVision:
    def __init__(self, folder: Path):
        self.folder = folder
        self.head = PhotoHead(folder)
        self.model = f"{BACKBONE.split('/')[1]} + head v{self.head.meta['version']}"
        self._lock = threading.Lock()  # one photo at a time: the model is large and the detector is stateful
        self._ready = None

    def _load_backbone(self):
        import torch
        from transformers import AutoImageProcessor, SiglipVisionModel

        opts = {"revision": REVISION, "local_files_only": True}
        net = SiglipVisionModel.from_pretrained(BACKBONE, **opts).float().eval()
        return torch, AutoImageProcessor.from_pretrained(BACKBONE, **opts), net

    def _load(self):
        if self._ready is None:
            try:
                self._ready = self._load_backbone()
            except (ImportError, OSError) as e:
                raise VisionError("photo model not installed: see requirements-vision.txt and "
                                  f"scripts/get_vision_model.py ({type(e).__name__})") from e
        return self._ready

    def warm(self) -> None:
        """Load in the background at startup, so the first citizen does not wait."""
        try:
            with self._lock:
                self._load()
            log.info("photo model ready")
        except VisionError as e:
            log.warning("%s", e)

    def _open(self, data: bytes) -> tuple[np.ndarray, int | None]:
        from PIL import Image, ImageOps

        side = self.head.rules["blur"]["max_side"]
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > MAX_PIXELS:
                    raise PhotoError("photo has too many pixels")
                hour = _hour(im)
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((side, side), Image.Resampling.LANCZOS)
                return np.array(im), hour
        except PhotoError:
            raise
        except Exception as e:  # Pillow raises many types on a damaged file
            raise PhotoError("this file is not a readable photo") from e

    def blur_faces(self, rgb: np.ndarray) -> tuple[np.ndarray, int]:
        """Pixelate and blur every face found. A detector failure is an error, never an unblurred photo."""
        os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")  # OpenCV 5 prints a harmless warning per photo
        import cv2

        cfg = self.head.rules["blur"]
        img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        h, w = img.shape[:2]
        try:
            det = cv2.FaceDetectorYN.create(str(self.folder / YUNET), "", (w, h), score_threshold=cfg["score_threshold"],
                                            nms_threshold=0.3, top_k=50)
            faces = det.detect(img)[1]
        except (cv2.error, AttributeError) as e:
            raise VisionError("face detector failed") from e
        faces = [] if faces is None else faces
        for f in faces:
            x, y, fw, fh = (int(v) for v in f[:4])
            x1, y1 = max(0, x - int(fw * 0.18)), max(0, y - int(fh * 0.22))
            x2, y2 = min(w, x + fw + int(fw * 0.18)), min(h, y + fh + int(fh * 0.22))
            if x2 <= x1 or y2 <= y1:
                continue
            roi = img[y1:y2, x1:x2]
            size = (x2 - x1, y2 - y1)
            small = cv2.resize(roi, tuple(max(4, min(10, s // 10)) for s in size), interpolation=cv2.INTER_LINEAR)
            k = max(cfg["min_kernel"], int(max(fw, fh) * cfg["kernel_scale"])) | 1
            img[y1:y2, x1:x2] = cv2.GaussianBlur(cv2.resize(small, size, interpolation=cv2.INTER_NEAREST), (k, k), 0)
        return cv2.cvtColor(img, cv2.COLOR_BGR2RGB), len(faces)

    def _embed(self, rgb: np.ndarray) -> np.ndarray:
        torch, processor, net = self._load()
        with torch.no_grad():
            v = net(**processor(images=[rgb], return_tensors="pt")).pooler_output[0].numpy()
        return v / max(float(np.linalg.norm(v)), 1e-8)

    def read(self, data: bytes, domain: str) -> PhotoReading:
        with self._lock:
            self._load()
            rgb, hour = self._open(data)
            rgb, _ = self.blur_faces(rgb)
            try:
                emb = self._embed(rgb)
            except RuntimeError as e:
                raise VisionError("photo model failed") from e
        brightness = float((rgb @ np.array([0.299, 0.587, 0.114])).mean())
        return self.head.read(emb, domain, brightness=brightness, hour=hour)
