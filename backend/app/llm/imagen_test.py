from __future__ import annotations
import io, logging, os, time
from typing import Optional
logger = logging.getLogger(__name__)
DEFAULT_IMAGEN_MODEL = 'imagen-3.0-generate-002'
DEFAULT_GEMINI_IMAGE_MODEL = 'gemini-2.0-flash-preview-image-generation'
_RETRY_BACKOFF = 1.5
_RATIO_TO_SIZE = {'1:1':(1024,1024),'9:16':(768,1344),'16:9':(1344,768),'A4':(832,1152)}
def _api_key():
    return (os.getenv('GEMINI_API_KEY') or '').strip()
def _imagen_model():
    return (os.getenv('IMAGEN_MODEL') or '').strip() or DEFAULT_IMAGEN_MODEL
def is_image_gen_available():
    return bool(_api_key())
