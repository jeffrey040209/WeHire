"""Candidate photo extraction by local face detection (YuNet): one clear face is the photo, anything else is not."""
from io import BytesIO
import random
import zipfile

import numpy
import pytest
from PIL import Image, ImageDraw

from app.core.config import Settings
from app.services import resume_photo, resume_photos


def noise(width=240, height=320, seed=1):
    rng = random.Random(seed)
    image = Image.new("RGB", (width, height))
    image.putdata([(rng.randrange(256),) * 3 for _ in range(width * height)])
    return image


def gradient_logo(size=300):
    """App-icon style logo: thousands of colours, which fooled the old colour rule, but no face."""
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    for x in range(size):
        for y in range(size):
            pixels[x, y] = (255 * x // size, 40, 255 * y // size)
    return image


def png(image):
    out = BytesIO(); image.save(out, format="PNG"); return out.getvalue()


def docx(*images):
    rels = "".join(f'<Relationship Id="rId{i}" Type="image" Target="media/image{i}.png"/>' for i, _ in enumerate(images, 1))
    body = "".join(f'<w:drawing><a:blip r:embed="rId{i}"/></w:drawing>' for i, _ in enumerate(images, 1))
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("word/document.xml", f"<w:document><w:body>{body}</w:body></w:document>")
        archive.writestr("word/_rels/document.xml.rels", f"<Relationships>{rels}</Relationships>")
        for i, image in enumerate(images, 1):
            archive.writestr(f"word/media/image{i}.png", png(image))
    return out.getvalue()


class StubDetector:
    """Stands in for YuNet: returns the given faces as (x, y, w, h, score) in detector-input pixels."""
    def __init__(self, *faces):
        self.faces, self.size = faces, None

    def setInputSize(self, size):
        self.size = tuple(size)

    def detect(self, array):
        assert array.shape[:2] == (self.size[1], self.size[0]) and array.flags["C_CONTIGUOUS"]
        if not self.faces:
            return 1, None
        return 1, numpy.array([[x, y, w, h, *[0] * 10, score] for x, y, w, h, score in self.faces], dtype=numpy.float32)


def test_one_clear_face_is_accepted_and_scaled_back():
    image = Image.new("RGB", (720, 960))                      # detector sees it at half size (480 longest side)
    x, y, w, h, score = resume_photo.face(image, StubDetector((150, 100, 120, 150, 0.93)))
    assert (x, y, w, h) == pytest.approx((300, 200, 240, 300)) and score == pytest.approx(0.93)


@pytest.mark.parametrize("faces", [
    (),                                                     # no face: logo, screenshot, scenery
    ((100, 100, 120, 150, 0.6),),                           # unclear face
    ((100, 100, 12, 15, 0.95),),                            # tiny face in the background
    ((40, 60, 80, 100, 0.95), (200, 60, 70, 90, 0.9)),      # group photo
])
def test_anything_but_one_clear_face_is_rejected(faces):
    assert resume_photo.face(Image.new("RGB", (400, 400)), StubDetector(*faces)) is None


def test_tiny_images_are_never_checked():
    assert resume_photo.face(Image.new("RGB", (40, 50)), StubDetector((5, 5, 20, 20, 0.99))) is None


def test_headshot_beats_a_smaller_face_in_another_image():
    class PerImage(StubDetector):
        def detect(self, array):
            self.faces = ((150, 120, 180, 220, 0.9),) if self.size == (480, 480) else ((40, 40, 60, 70, 0.95),)
            return super().detect(array)
    event, headshot = Image.new("RGB", (480, 360)), Image.new("RGB", (480, 480))
    image, box = resume_photo.best([event, headshot], PerImage())
    assert image is headshot and box[2] == pytest.approx(180)


def test_crop_is_square_and_centred_on_the_face():
    image = Image.new("RGB", (800, 1200), (200, 200, 200))
    ImageDraw.Draw(image).rectangle((300, 300, 420, 450), fill=(255, 0, 0))       # the "face"
    crop = Image.open(BytesIO(resume_photo.avatar(image, (300, 300, 120, 150, 0.9))))
    assert crop.size == (resume_photo.SIDE, resume_photo.SIDE)
    r, g, b = crop.getpixel((resume_photo.SIDE // 2, resume_photo.SIDE // 2))
    assert r > 200 and g < 60 and b < 60


def test_changed_model_file_is_refused(tmp_path, monkeypatch):
    fake = tmp_path / "model.onnx"; fake.write_bytes(b"not the published model")
    monkeypatch.setattr(resume_photo, "MODEL", fake)
    with pytest.raises(RuntimeError):
        resume_photo.detector()


def test_bundled_model_is_the_published_one_and_rejects_non_faces():
    model = resume_photo.detector()
    for image in (gradient_logo(), noise(), Image.new("RGB", (300, 300), "white")):
        assert resume_photo.face(image, model) is None


def test_docx_candidates_skip_icons():
    images = resume_photo.from_docx(docx(noise(40, 40), noise(), gradient_logo()), 10_000_000)
    assert [image.size for image in images] == [(240, 320), (300, 300)]


def test_extract_runs_isolated_and_finds_no_face_in_logos_or_junk():
    settings = Settings(_env_file=None)
    assert resume_photos.extract(docx(gradient_logo(), noise()), "docx", settings) is None
    pdf = BytesIO(); gradient_logo().save(pdf, format="PDF")
    assert resume_photos.extract(pdf.getvalue(), "pdf", settings) is None
    assert resume_photos.extract(b"not a resume", "pdf", settings) is None

from test_auth import harness  # noqa: E402,F401


def test_photo_routes_are_scoped_to_assigned_staff(harness, monkeypatch):
    h = harness
    monkeypatch.setattr(resume_photos, "for_application", lambda db, application_id: b"\xff\xd8\xff-photo")
    assigned, other = h.applications["bob"].id, h.applications["carol"].id
    path = lambda application_id: f"/staff/applications/{application_id}/photo"
    assert h.client.get(path(assigned)).status_code == 401
    h.login("bob"); assert h.client.get(path(assigned)).status_code == 403          # candidates never see photos
    h.login("hr")
    response = h.client.get(path(assigned))
    assert response.status_code == 200 and response.content == b"\xff\xd8\xff-photo"
    assert response.headers["content-type"] == "image/jpeg" and response.headers["cache-control"] == "no-store"
    assert h.client.get(path(other)).status_code == 404                              # vacancy not assigned
    assert h.client.get(f"/admin/applications/{assigned}/photo").status_code == 200  # HR runs Administration
    monkeypatch.setattr(resume_photos, "for_application", lambda db, application_id: None)
    assert h.client.get(path(assigned)).status_code == 404                           # no photo found
    h.login("manager"); assert h.client.get(f"/admin/applications/{assigned}/photo").status_code == 403  # hiring managers do not


def test_no_resume_means_no_photo_and_nothing_cached(harness):
    h = harness
    assert resume_photos.for_application(h.db, h.applications["bob"].id) is None


def test_broken_detector_is_not_cached_as_no_photo(harness, monkeypatch):
    """A missing OpenCV or changed model must not leave every resume permanently marked "no photo"."""
    from sqlalchemy import select
    from app.models import DocumentPhoto
    h = harness
    application = h.applications["bob"]
    document = type("Doc", (), {"id": 1, "file_type": "pdf"})()
    monkeypatch.setattr(resume_photos.store, "versions", lambda db, application_id: [document])
    monkeypatch.setattr(resume_photos.store, "content", lambda db, document_id: b"%PDF-1.4")
    def unavailable(data, kind, settings):
        raise resume_photos.PhotoUnavailable("cv2 missing")
    monkeypatch.setattr(resume_photos, "extract", unavailable)
    assert resume_photos.for_application(h.db, application.id) is None
    assert h.db.scalar(select(DocumentPhoto)) is None


def test_extractor_reports_a_missing_detector(tmp_path, monkeypatch):
    import json, subprocess, sys
    from pathlib import Path
    limits = json.dumps({"kind": "pdf", "max_bytes": 1000, "max_uncompressed": 1000})
    code = f"import app.services.resume_photo as rp, pathlib; rp.MODEL = pathlib.Path({str(tmp_path / 'missing.onnx')!r}); import sys; sys.argv = ['x', {limits!r}]; rp.main()"
    result = subprocess.run([sys.executable, "-c", code], input=b"", capture_output=True, cwd=Path(resume_photos.__file__).resolve().parents[2])
    assert result.returncode == resume_photos.DETECTOR_UNAVAILABLE
