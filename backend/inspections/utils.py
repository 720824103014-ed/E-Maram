import hashlib
from io import BytesIO
import imagehash
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers


def validate_uploaded_photo(uploaded_file, max_size_mb: int = 5) -> None:
    """Validate that an uploaded photo is a real JPEG or PNG within size limits."""
    if uploaded_file is None:
        raise serializers.ValidationError("A photo file is required.")

    max_bytes = int(max_size_mb) * 1024 * 1024
    if uploaded_file.size <= 0:
        raise serializers.ValidationError("Uploaded photo is empty.")
    if uploaded_file.size > max_bytes:
        raise serializers.ValidationError(
            f"Photo size exceeds the {max_size_mb} MB placeholder limit."
        )

    pos = uploaded_file.tell()
    uploaded_file.seek(0)
    header = uploaded_file.read(16)
    uploaded_file.seek(pos)

    if not (header.startswith(b"\xff\xd8\xff") or header.startswith(b"\x89PNG\r\n\x1a\n")):
        raise serializers.ValidationError("Photo must be a real JPEG or PNG image.")

    uploaded_file.seek(0)
    try:
        with Image.open(BytesIO(uploaded_file.read())) as img:
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        raise serializers.ValidationError("Photo image appears corrupted or invalid.")
    finally:
        uploaded_file.seek(pos)


def compute_photo_fingerprints(uploaded_file) -> tuple[str, str]:
    """Compute SHA-256 and perceptual hash (pHash) on the server without altering the file."""
    pos = uploaded_file.tell()
    uploaded_file.seek(0)
    raw_bytes = uploaded_file.read()
    uploaded_file.seek(pos)

    sha = hashlib.sha256(raw_bytes).hexdigest()
    with Image.open(BytesIO(raw_bytes)) as img:
        ph = str(imagehash.phash(img))
    return sha, ph
