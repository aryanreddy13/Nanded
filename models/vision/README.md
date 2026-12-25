# Photo classifier (teammate's model)

Source: https://github.com/Abhinav2501-coder/NAYAYA-SETU, version `1.2-rival-boost-mlp-ensemble`. That repository has
no licence file; settle one with its author before publishing this project.

| File | What it is |
|---|---|
| `classifier_head.npz`, `classifier_meta.json` | Trained head: 119 classes on SigLIP image embeddings (unchanged) |
| `labels.yaml` | Their `labels_master.yaml`: 77 district and 58 college labels (unchanged) |
| `rules.yaml` | The day/night and face blur settings from their `fusion_rules.yaml` |
| `face_detection_yunet_2023mar.onnx` | YuNet face detector from OpenCV Zoo (unchanged) |

The backbone, `google/siglip-base-patch16-224` (Apache-2.0, 775 MB), is not in the repository:
`scripts/get_vision_model.py` fetches it once. The code is in `backend/app/vision/`; photo class to category maps are in
`config/<domain>/photo_categories.yaml`.

Left out on purpose:
- Cloud fallback (Gemini/Groq): it would send citizens' photos to a third party.
- Keyword list for sensitive cases: the Category Master decides that here (RULE-2).
- Mixing the complaint text into the photo score: the photo stays an independent opinion.

Its author reports 83.2% top-1 and 93.1% precision at confidence 0.70 on cleaned web photos, and expects 5 to 10 points
less on phone photos. This project has not measured accuracy on its own photos.
