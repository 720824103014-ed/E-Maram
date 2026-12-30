from io import BytesIO
from PIL import Image, UnidentifiedImageError
from rest_framework import serializers


ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}


def detect_file_kind(uploaded_file) -> str | None:
    """Inspect magic bytes to confirm real JPEG, PNG, or PDF."""
    pos = uploaded_file.tell()
    uploaded_file.seek(0)
    header = uploaded_file.read(16)
    uploaded_file.seek(pos)

    if header.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if header.startswith(b"%PDF-"):
        return "pdf"
    return None


def validate_uploaded_document(uploaded_file, max_size_mb: int = 5) -> None:
    """Validate uploaded document size and real file signature."""
    if uploaded_file is None:
        raise serializers.ValidationError("A file is required.")

    max_bytes = int(max_size_mb) * 1024 * 1024
    if uploaded_file.size <= 0:
        raise serializers.ValidationError("Uploaded file is empty.")
    if uploaded_file.size > max_bytes:
        raise serializers.ValidationError(
            f"File size exceeds the {max_size_mb} MB placeholder limit."
        )

    kind = detect_file_kind(uploaded_file)
    if kind is None:
        raise serializers.ValidationError(
            "Unsupported or invalid file content. Only real JPEG, PNG, or PDF files are allowed."
        )

    if kind in {"jpeg", "png"}:
        pos = uploaded_file.tell()
        uploaded_file.seek(0)
        try:
            with Image.open(BytesIO(uploaded_file.read())) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, ValueError):
            raise serializers.ValidationError("Image file appears corrupted or invalid.")
        finally:
            uploaded_file.seek(pos)
