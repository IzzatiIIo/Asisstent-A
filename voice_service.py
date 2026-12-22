"""Ovozli javob yaratish (edge-tts) va vaqtinchalik fayllarni tozalash."""

import asyncio
import logging
from pathlib import Path
import shutil
import uuid

import edge_tts

logger = logging.getLogger(__name__)


def detect_language(text: str, hint: str = "") -> str:
    if hint in {"uz", "ru", "en"}:
        return hint
    if any("\u0400" <= ch <= "\u04ff" for ch in text):
        # O'zbek kirill harflari
        if any(ch in text for ch in "ўқғҳЎҚҒҲ"):
            return "uz"
        return "ru"
    lowered = text.lower()
    uz_markers = ("salom", "assalomu", "rahmat", "qanday", "yaxshi", "egam", "xabar", "hozir", "uchun")
    if any(word in lowered for word in uz_markers):
        return "uz"
    return "en" if all(ord(ch) < 128 for ch in text if ch.isalpha()) else "uz"


class VoiceService:
    def __init__(
        self,
        tmp_dir: Path,
        voice_uz: str,
        voice_ru: str,
        voice_en: str,
    ) -> None:
        self.tmp_dir = Path(tmp_dir)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.voices = {
            "uz": voice_uz,
            "ru": voice_ru,
            "en": voice_en,
        }
        self._ffmpeg_path = shutil.which("ffmpeg")

    def _pick_voice(self, text: str, lang_hint: str = "") -> str:
        lang = detect_language(text, lang_hint)
        return self.voices.get(lang, self.voices["uz"])

    async def synthesize(self, text: str, lang_hint: str = "") -> tuple[Path | None, bool]:
        """Matnni audio faylga aylantiradi.

        Qaytaradi: (fayl_yo'li, voice_note_sifatida_yuborish_mumkinmi)
        Agar ffmpeg mavjud bo'lsa OGG/Opus formatga o'giradi (Telegram ovozli xabar pufakchasi).
        Aks holda MP3 fayl qaytaradi.
        """
        clean_text = text.strip()
        if not clean_text:
            return None, False

        uid = uuid.uuid4().hex
        mp3_path = self.tmp_dir / f"reply_{uid}.mp3"
        ogg_path = self.tmp_dir / f"reply_{uid}.ogg"
        voice = self._pick_voice(clean_text, lang_hint)

        try:
            communicate = edge_tts.Communicate(clean_text, voice=voice)
            await communicate.save(str(mp3_path))
        except Exception:
            logger.exception("edge-tts audio yaratishda xatolik (voice=%s)", voice)
            safe_delete(mp3_path)
            return None, False

        if self._ffmpeg_path:
            try:
                proc = await asyncio.create_subprocess_exec(
                    self._ffmpeg_path,
                    "-y",
                    "-i",
                    str(mp3_path),
                    "-c:a",
                    "libopus",
                    "-b:a",
                    "32k",
                    "-vn",
                    str(ogg_path),
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                await proc.wait()
                if proc.returncode == 0 and ogg_path.exists():
                    safe_delete(mp3_path)
                    return ogg_path, True
            except Exception:
                logger.warning("ffmpeg bilan ogg konvertatsiya amalga oshmadi, mp3 yuboriladi")
                safe_delete(ogg_path)

        return mp3_path, False


def safe_delete(path: Path | None) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        logger.debug("Vaqtinchalik faylni o'chirishda xato: %s", path)


def clear_tmp_dir(tmp_dir: Path) -> int:
    count = 0
    if not tmp_dir.exists():
        return 0
    for item in tmp_dir.iterdir():
        if item.is_file():
            try:
                item.unlink()
                count += 1
            except OSError:
                pass
    return count
