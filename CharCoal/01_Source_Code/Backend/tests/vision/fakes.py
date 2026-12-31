from app.vision.base import PhotoLabel, PhotoReading


class FakeVision:
    """Returns a fixed reading, or raises; counts calls."""
    model = "fake-vision"

    def __init__(self, *pairs, clear=True, error=None):
        self.reading = PhotoReading(clear_issue=clear, labels=tuple(PhotoLabel(n, n.replace("_", " "), c) for n, c in pairs))
        self.error, self.calls = error, 0

    def read(self, data, domain):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reading
