"""The classifier on top of the SigLIP image embedding: linear probe + small MLP + zero-shot text prototypes, with
a domain mask and a "no clear issue" gate. Pure numpy. Ported from the teammate's `app/vision_engine.py` and
`app/context_signals.py` (see models/vision/README.md); the numbers must stay as trained."""
import json
from pathlib import Path

import numpy as np
import yaml

from app.vision.base import PhotoLabel, PhotoReading

TOP_K = 3


class PhotoHead:
    def __init__(self, folder: Path):
        self.meta = json.loads((folder / "classifier_meta.json").read_text(encoding="utf-8"))
        self.rules = yaml.safe_load((folder / "rules.yaml").read_text(encoding="utf-8"))
        labels = yaml.safe_load((folder / "labels.yaml").read_text(encoding="utf-8"))
        with np.load(folder / "classifier_head.npz", allow_pickle=False) as z:
            self.arrays = {k: z[k].astype(np.float32) for k in z.files}
        self.classes: list[str] = self.meta["class_names"]
        self._text: dict[str, dict[str, str]] = {}
        for entry in labels["labels"]:  # the first label of a class names it
            self._text.setdefault(entry["domain"], {}).setdefault(entry["model_class"], entry["description"])
        self._mask = {d: np.array([c in names for c in self.classes]) for d, names in self._text.items()}

    def domain_classes(self, domain: str) -> list[str]:
        return [c for c in self.classes if c in self._text[domain]]

    def _logits(self, emb: np.ndarray) -> np.ndarray:
        a, m = self.arrays, self.meta
        linear = (emb @ a["lp_W"].T + a["lp_b"]) * m["lp_scale_ratio"]
        zero_shot = (emb @ a["text_mat"].T) * m["zs_scale"]
        h = emb @ a["mlp_W1"].T + a["mlp_b1"]
        h = (h - h.mean()) / (h.std() + 1e-5) * a["mlp_ln_w"] + a["mlp_ln_b"]
        h = 0.5 * h * (1 + np.tanh(np.sqrt(2 / np.pi) * (h + 0.044715 * h**3)))  # GELU
        mlp = (h @ a["mlp_W2"].T + a["mlp_b2"]) * m["mlp_scale_ratio"]
        out = m["zs_alpha"] * zero_shot + m["lp_alpha"] * linear + m["mlp_alpha"] * mlp
        beta = m["group_beta"]
        if beta > 0:
            group = (emb @ a["group_text_mat"].T) * m["zs_scale"] @ a["class_to_group_mat"].T
            out = (1 - beta) * out + beta * group
        return out

    def _lighting(self, brightness: float, hour: int | None) -> str | None:
        r = self.rules
        if hour in r["night_hours"]:
            return "night"
        if hour in r["day_hours"]:
            return "day"
        return "night" if brightness <= r["low_brightness"] else "day" if brightness >= r["high_brightness"] else None

    def read(self, emb: np.ndarray, domain: str, *, brightness: float, hour: int | None = None) -> PhotoReading:
        if domain not in self._mask:
            raise ValueError(f"the photo model has no labels for domain {domain!r}")
        best = float((emb @ self.arrays["text_mat"].T).max())
        ordinary = float((emb @ self.arrays["ood_neg_mat"].T).max())
        if best - ordinary < self.meta["ood_min_margin"] or best < self.meta["ood_min_pos_sim"]:
            return PhotoReading(clear_issue=False)
        logits = self._logits(emb)
        light = self._lighting(brightness, hour)
        for name, rule in self.rules["time_sensitive"].items():
            if light:
                logits[self.classes.index(name)] += 5 * (rule["boost"] if light == rule["prefer"] else rule["penalty"])
        z = np.where(self._mask[domain], logits / max(self.meta["temperature"], 0.25), -np.inf)
        p = np.exp(z - z.max())
        p /= p.sum()
        top = np.argsort(-p)[:TOP_K]
        return PhotoReading(clear_issue=True, labels=tuple(
            PhotoLabel(self.classes[i], self._text[domain][self.classes[i]], round(float(p[i]), 4)) for i in top))
