"""Handwritten note transcription using the Gemini API.

Uploads are processed in memory. This view does not create a FAISS index.
Requires: google-genai, pillow, pypdf
"""

import io
import logging
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 12 * 1024 * 1024
MAX_PDF_PAGES = 10


@login_required
def handwritten_notes_page(request):
    return render(request, "StudyMate_handwritten_notes.html")


@login_required
@require_POST
def extract_handwritten_notes(request):
    """Read one handwritten image/PDF and return an editable transcription."""
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return JsonResponse({"error": "Choose a JPG, PNG or PDF file first."}, status=400)

    if not 0 < uploaded.size <= MAX_FILE_BYTES:
        return JsonResponse({"error": "File must be between 1 byte and 12 MB."}, status=400)

    filename = uploaded.name.lower()
    if filename.endswith((".jpg", ".jpeg")):
        mime_type = "image/jpeg"
    elif filename.endswith(".png"):
        mime_type = "image/png"
    elif filename.endswith(".pdf"):
        mime_type = "application/pdf"
    else:
        return JsonResponse({"error": "Only JPG, PNG and PDF files are supported."}, status=400)

    file_bytes = uploaded.read(MAX_FILE_BYTES + 1)
    if len(file_bytes) > MAX_FILE_BYTES:
        return JsonResponse({"error": "The file exceeds the 12 MB limit."}, status=400)

    if mime_type == "application/pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            page_count = len(reader.pages)
            if not 1 <= page_count <= MAX_PDF_PAGES:
                return JsonResponse({
                    "error": f"PDF must contain 1 to {MAX_PDF_PAGES} pages."
                }, status=400)
            if reader.is_encrypted:
                return JsonResponse({"error": "Encrypted PDFs are not supported."}, status=400)
        except Exception:
            return JsonResponse({"error": "Invalid or unreadable PDF."}, status=400)
    else:
        try:
            from PIL import Image
            with Image.open(io.BytesIO(file_bytes)) as picture:
                picture.verify()
            with Image.open(io.BytesIO(file_bytes)) as picture:
                if picture.format not in ("JPEG", "PNG"):
                    raise ValueError("File contents do not match JPG or PNG format.")
                if picture.width * picture.height > 25_000_000:
                    raise ValueError("Image dimensions exceed 25 megapixels.")
        except (ValueError, OSError) as exc:
            return JsonResponse({"error": f"Invalid image: {exc}"}, status=400)
        page_count = 1

    api_key = (
        getattr(settings, "GEMINI_API_KEY", None)
        or os.getenv("GEMINI_API_KEY")
        or os.getenv("GOOGLE_API_KEY")
    )
    if not api_key:
        return JsonResponse({
            "error": "Gemini API key is not configured on the Django server."
        }, status=503)

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        return JsonResponse({
            "error": "Gemini SDK missing. Run: python -m pip install google-genai"
        }, status=503)

    prompt = (
        "You are transcribing handwritten study notes for an accessibility and learning tool. "
        "Transcribe ALL readable handwritten and printed text accurately in original reading order. "
        "Preserve headings, bullet points, lists, equations as plain text, and original language "
        "(including Bangla/English). For a PDF, add a line '--- Page N ---' before each page's text. "
        "For a single image, do not add an artificial page number. "
        "If some writing is unclear, use [unclear] rather than guessing or inventing words. "
        "Briefly describe a diagram in square brackets only if it contains study-relevant content. "
        "Do not answer questions in the notes, summarize, interpret, or add commentary. "
        "Return only the transcription."
    )

    model_name = getattr(settings, "STUDYMATE_VISION_MODEL", None) or "gemini-3.1-flash-lite"

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=[prompt, types.Part.from_bytes(data=file_bytes, mime_type=mime_type)],
            config=types.GenerateContentConfig(temperature=0),
        )
        extracted = (response.text or "").strip()
        if not extracted:
            return JsonResponse({
                "error": "No readable text was returned. Try a clearer image or scan."
            }, status=422)
        return JsonResponse({
            "text": extracted,
            "filename": uploaded.name,
            "pages": page_count,
            "characters": len(extracted),
            "saved": False,
            "indexed": False,
        })
    except Exception as exc:
        # This traceback appears in the local Django server terminal.
        # Do not return upstream exception text or API credentials to the browser.
        logger.exception("Handwritten Gemini extraction failed (model=%s)", model_name)
        return JsonResponse({
            "error": (
                "Gemini handwriting extraction failed. "
                "Check the Django server terminal for the underlying error type "
                "and status (for example 400, 403, 404 or 429)."
            )
        }, status=502)

