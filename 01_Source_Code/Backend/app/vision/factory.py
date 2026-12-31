def get_vision(settings):
    """The configured photo reader, or None when photo checks are off."""
    name = settings.vision_provider.lower()
    if name == "off":
        return None
    if name == "siglip":
        from app.vision.siglip import SiglipVision

        return SiglipVision(settings.repo_root / "models" / "vision")
    raise ValueError(f"unknown VISION_PROVIDER {name!r}: use off or siglip")
