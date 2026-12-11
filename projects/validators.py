import os
from django.conf import settings
from django.core.exceptions import ValidationError


def validate_safe_document(uploaded_file):
    """Validate file size and extension, rejecting executables and disallowed types."""
    if not uploaded_file:
        return

    filename = uploaded_file.name or ''
    ext = os.path.splitext(filename)[1].lower()

    if ext in settings.BLOCKED_EXECUTABLE_EXTENSIONS:
        raise ValidationError(f'Executable or script files ({ext}) are strictly prohibited.')

    if ext not in settings.ALLOWED_DOCUMENT_EXTENSIONS:
        allowed = ', '.join(sorted(settings.ALLOWED_DOCUMENT_EXTENSIONS))
        raise ValidationError(f'Unsupported file type ({ext}). Allowed types: {allowed}')

    if uploaded_file.size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise ValidationError(
            f'File size exceeds the maximum limit of {settings.MAX_UPLOAD_SIZE_MB} MB.'
        )


def validate_safe_image(uploaded_file):
    """Validate uploaded screenshot or profile image."""
    if not uploaded_file:
        return
    ext = os.path.splitext(uploaded_file.name or '')[1].lower()
    if ext not in {'.png', '.jpg', '.jpeg', '.webp'}:
        raise ValidationError('Only PNG, JPG, JPEG, or WEBP images are allowed.')
    if uploaded_file.size > 10 * 1024 * 1024:
        raise ValidationError('Image size must not exceed 10 MB.')
