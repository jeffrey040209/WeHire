"""Candidate photo from a resume, found by face detection. Runs in an isolated, secret-free subprocess.

Candidate images are those embedded on the first page (PDF) or among the first body images (DOCX). Each is
checked with OpenCV's YuNet face detector, which runs locally from a bundled model file: it only reports
whether and where a face is, and never identifies anyone. An image counts as the photo when it shows exactly
one clear face; logos, screenshots and group photos are skipped. Page placement is not used, because resume
templates often clip a larger photo into a small frame. The chosen photo is cropped to a square centred on
the face and returned as a small JPEG, or null.
"""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import resource
import sys
import zipfile

from PIL import Image
import numpy
import pypdfium2 as pdfium
import pypdfium2.raw as raw

try:
    import cv2
except ImportError:  # main() reports a missing OpenCV as DETECTOR_UNAVAILABLE, not as a bad resume
    cv2 = None

SIDE = 192                 # output avatar size in pixels
MIN_PX = 64                # smaller embedded images are icons
MAX_CANDIDATES = 8         # largest images checked per resume
DETECT_MAX = 480           # longest side fed to the detector; YuNet finds faces of about 10-300 px
MIN_SCORE = 0.8            # detector confidence for a clear face
MIN_FACE = 0.08            # face width as a share of the image's shorter side; smaller faces are background
GROUP = 0.5                # a second face at least half the main face's width means a group photo
MODEL = Path(__file__).resolve().parents[1] / "assets" / "face_detection_yunet_2026may.onnx"
MODEL_SHA256 = "ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0"   # opencv_zoo release

Image.MAX_IMAGE_PIXELS = 40_000_000


def detector():
    """YuNet from the bundled model, refused if the file is not the published one."""
    if cv2 is None:
        raise RuntimeError("OpenCV is not installed")
    if hashlib.sha256(MODEL.read_bytes()).hexdigest() != MODEL_SHA256:
        raise RuntimeError("Face model checksum mismatch")
    cv2.setNumThreads(1)
    return cv2.FaceDetectorYN.create(str(MODEL), "", (320, 320), MIN_SCORE, 0.3, 20)


def face(image, model):
    """The single clear face in an image as (x, y, width, height, score) in image pixels, or None."""
    image = image.convert("RGB")
    width, height = image.size
    if min(width, height) < MIN_PX:
        return None
    scale = min(1.0, DETECT_MAX / max(width, height))
    small = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.BILINEAR) if scale < 1 else image
    model.setInputSize(small.size)
    _, found = model.detect(numpy.ascontiguousarray(numpy.asarray(small)[:, :, ::-1]))   # RGB -> BGR
    faces = sorted((row for row in (found if found is not None else []) if row[14] >= MIN_SCORE), key=lambda row: -row[2])
    if not faces:
        return None
    main = faces[0]
    if any(other[2] >= main[2] * GROUP for other in faces[1:]):
        return None
    x, y, w, h = (float(value) / scale for value in main[:4])
    if w < MIN_FACE * min(width, height):
        return None
    return x, y, w, h, float(main[14])


def best(images, model):
    """The image most like a headshot (largest face relative to the image), with its face."""
    found = []
    for image in images:
        try:
            box = face(image, model)
        except Exception:  # unusual modes or sizes: skip that image only
            continue
        if box:
            found.append((box[2] / min(image.size), image, box))
    if not found:
        return None
    _, image, box = max(found, key=lambda item: item[0])
    return image, box


def avatar(image, box):
    """Square crop centred on the face, with the face about 40% of the width, resized to SIDE."""
    image = image.convert("RGB")
    width, height = image.size
    x, y, w, h, _ = box
    side = min(max(w, h) * 2.4, width, height)
    left = min(max(x + w / 2 - side / 2, 0), width - side)
    top = min(max(y + h / 2 - side * 0.5, 0), height - side)
    crop = image.crop((round(left), round(top), round(left + side), round(top + side)))
    output = BytesIO()
    crop.resize((SIDE, SIDE), Image.LANCZOS).save(output, format="JPEG", quality=85)
    return output.getvalue()


def from_pdf(data):
    """Images embedded on the first page, largest first."""
    with pdfium.PdfDocument(data) as document:
        if not len(document):
            return []
        page = document[0]
        try:
            images = []
            for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
                left, bottom, right, top = item.get_bounds()
                if right - left < 36 or top - bottom < 36:   # drawn as a tiny icon
                    continue
                try:
                    image = item.get_bitmap(render=False).to_pil()
                except Exception:  # unusual colour spaces or filters: skip that image only
                    continue
                if min(image.size) >= MIN_PX:
                    images.append(image)
            return sorted(images, key=lambda image: -image.size[0] * image.size[1])[:MAX_CANDIDATES]
        finally:
            page.close()


def from_docx(data, max_uncompressed):
    """The first few images in the document body (header logos live in other parts)."""
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > max_uncompressed:
            return []
        names = set(archive.namelist())
        if "word/document.xml" not in names or "word/_rels/document.xml.rels" not in names:
            return []
        rels = archive.read("word/_rels/document.xml.rels").decode("utf-8", "replace")
        targets = dict(re.findall(r'Id="([^"]+)"[^>]*?Target="(media/[^"]+)"', rels))
        targets.update({rid: target for target, rid in re.findall(r'Target="(media/[^"]+)"[^>]*?Id="([^"]+)"', rels)})
        body = archive.read("word/document.xml").decode("utf-8", "replace")
        images = []
        for rid in re.findall(r'r:embed="([^"]+)"', body)[:4]:
            name = "word/" + targets.get(rid, "")
            if name not in names:
                continue
            try:
                image = Image.open(BytesIO(archive.read(name)))
                image.load()
            except Exception:
                continue
            if min(image.size) >= MIN_PX:
                images.append(image)
        return images


def main():
    # Limits are applied before any untrusted input is read.
    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))
    try:
        model = detector()
    except Exception:  # OpenCV missing or the model file changed: report it, the resume is not at fault
        sys.exit(3)
    limits = json.loads(sys.argv[1])
    data = sys.stdin.buffer.read(limits["max_bytes"] + 1)
    if len(data) > limits["max_bytes"]:
        raise ValueError("Photo limit")
    images = from_pdf(data) if limits["kind"] == "pdf" else from_docx(data, limits["max_uncompressed"])
    chosen = best(images, model)
    print(json.dumps({"jpeg": base64.b64encode(avatar(*chosen)).decode("ascii") if chosen else None}))


if __name__ == "__main__":
    main()
