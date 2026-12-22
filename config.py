"""Ilova konfiguratsiyasini .env faylidan yuklash."""

from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _get_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "ha"}


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    bot_token: str
    owner_id: int | None
    gemini_api_key: str
    gemini_model: str
    db_path: Path
    tmp_dir: Path
    session_dir: Path
    auto_reply_enabled: bool
    voice_reply_enabled: bool
    reply_in_groups: bool
    max_history_messages: int
    max_voice_seconds: int
    retention_days: int
    assistant_name: str
    owner_name: str
    default_persona: str
    tts_voice_uz: str
    tts_voice_ru: str
    tts_voice_en: str

    @property
    def has_valid_gemini_key(self) -> bool:
        key = self.gemini_api_key.strip()
        if not key:
            return False
        placeholders = {
            "your_gemini_api_key_here",
            "SHU_YERGA_GEMINI_API_KEY_QOYING",
        }
        return key not in placeholders and not key.startswith("http")


def load_config() -> Config:
    api_id_raw = os.getenv("TELEGRAM_API_ID", "").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH", "").strip()

    if not api_id_raw.isdigit() or not api_hash:
        raise ValueError(
            ".env faylida TELEGRAM_API_ID va TELEGRAM_API_HASH to'g'ri kiritilgan bo'lishi kerak."
        )

    owner_raw = os.getenv("OWNER_ID", "").strip()
    owner_id = int(owner_raw) if owner_raw.isdigit() else None

    db_path = _resolve_path(os.getenv("DB_PATH", "data/jarvis.db"))
    tmp_dir = _resolve_path(os.getenv("TMP_DIR", "tmp"))
    session_dir = BASE_DIR / "data"

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    session_dir.mkdir(parents=True, exist_ok=True)

    return Config(
        api_id=int(api_id_raw),
        api_hash=api_hash,
        bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        owner_id=owner_id,
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        db_path=db_path,
        tmp_dir=tmp_dir,
        session_dir=session_dir,
        auto_reply_enabled=_get_bool("AUTO_REPLY_ENABLED", True),
        voice_reply_enabled=_get_bool("VOICE_REPLY_ENABLED", True),
        reply_in_groups=_get_bool("REPLY_IN_GROUPS", False),
        max_history_messages=max(2, _get_int("MAX_HISTORY_MESSAGES", 12)),
        max_voice_seconds=max(10, _get_int("MAX_VOICE_SECONDS", 120)),
        retention_days=max(7, _get_int("RETENTION_DAYS", 90)),
        assistant_name=os.getenv("ASSISTANT_NAME", "Jarvis").strip() or "Jarvis",
        owner_name=os.getenv("OWNER_NAME", "egam").strip() or "egam",
        default_persona=os.getenv(
            "DEFAULT_PERSONA",
            "Sen egamning shaxsiy Telegram yordamchisisan (Jarvis). "
            "Kirishimli, madaniyatli, qisqa va foydali javob ber.",
        ).strip(),
        tts_voice_uz=os.getenv("TTS_VOICE_UZ", "uz-UZ-MadinaNeural").strip(),
        tts_voice_ru=os.getenv("TTS_VOICE_RU", "ru-RU-SvetlanaNeural").strip(),
        tts_voice_en=os.getenv("TTS_VOICE_EN", "en-US-JennyNeural").strip(),
    )
