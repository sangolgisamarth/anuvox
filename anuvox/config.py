"""Central configuration: paths, supported file types and language/voice catalogue."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"          # job outputs live here: data/<job-id>/<lang>/
STATIC = ROOT / "static"      # web UI
DATA.mkdir(exist_ok=True)

DOC_EXT = {".pptx", ".ppt", ".odp", ".pdf", ".docx", ".doc", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}

# key -> (label, width, height). "auto" = 1280x720 for documents, original size for dubbed videos.
VIDEO_SIZES = {
    "auto": ("Auto", 1280, 720),
    "480p": ("Landscape 16:9 · 480p", 854, 480),
    "720p": ("Landscape 16:9 · 720p", 1280, 720),
    "1080p": ("Landscape 16:9 · 1080p", 1920, 1080),
    "vertical": ("Vertical 9:16 · Reels / Shorts", 1080, 1920),
    "square": ("Square 1:1", 1080, 1080),
    "portrait": ("Portrait 4:5", 1080, 1350),
}

WHISPER_MODELS = ("tiny", "base", "small", "medium")

# Maximum speed-up applied to a dubbed sentence so it fits its original time slot.
MAX_SPEEDUP = 1.45
# Pitch (Hz) separating male (below) from female (above) voices.
GENDER_PITCH_THRESHOLD = 165.0

# code -> (display name, translator code, Edge-TTS locale, [female voice, male voice])
LANGS = {
    "en": ("English (Indian accent)", "en", "en-IN", ["en-IN-NeerjaNeural", "en-IN-PrabhatNeural"]),
    "hi": ("Hindi", "hi", "hi-IN", ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]),
    "mr": ("Marathi", "mr", "mr-IN", ["mr-IN-AarohiNeural", "mr-IN-ManoharNeural"]),
    "gu": ("Gujarati", "gu", "gu-IN", ["gu-IN-DhwaniNeural", "gu-IN-NiranjanNeural"]),
    "bn": ("Bengali", "bn", "bn-IN", ["bn-IN-TanishaaNeural", "bn-IN-BashkarNeural"]),
    "ta": ("Tamil", "ta", "ta-IN", ["ta-IN-PallaviNeural", "ta-IN-ValluvarNeural"]),
    "te": ("Telugu", "te", "te-IN", ["te-IN-ShrutiNeural", "te-IN-MohanNeural"]),
    "kn": ("Kannada", "kn", "kn-IN", ["kn-IN-SapnaNeural", "kn-IN-GaganNeural"]),
    "ml": ("Malayalam", "ml", "ml-IN", ["ml-IN-SobhanaNeural", "ml-IN-MidhunNeural"]),
    "ur": ("Urdu", "ur", "ur-IN", ["ur-IN-GulNeural", "ur-IN-SalmanNeural"]),
    "es": ("Spanish", "es", "es-ES", ["es-ES-ElviraNeural", "es-ES-AlvaroNeural"]),
    "fr": ("French", "fr", "fr-FR", ["fr-FR-DeniseNeural", "fr-FR-HenriNeural"]),
    "de": ("German", "de", "de-DE", ["de-DE-KatjaNeural", "de-DE-ConradNeural"]),
    "ar": ("Arabic", "ar", "ar-SA", ["ar-SA-ZariyahNeural", "ar-SA-HamedNeural"]),
    "ja": ("Japanese", "ja", "ja-JP", ["ja-JP-NanamiNeural", "ja-JP-KeitaNeural"]),
}
