"""Google Gemini AI xizmati — matn va ovozli xabarlarga aqlli javob berish."""

import asyncio
from dataclasses import dataclass
import json
import logging
import re
from typing import Any

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


@dataclass
class VoiceAIResult:
    transcript: str
    reply: str
    language: str = "uz"


def _parse_json_response(raw_text: str) -> dict[str, Any] | None:
    text = raw_text.strip()
    if not text:
        return None
    # ```json ... ``` blokini tozalash
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


class AIService:
    def __init__(self, api_key: str, model: str, assistant_name: str, owner_name: str) -> None:
        self.api_key = api_key.strip()
        self.model = model
        self.assistant_name = assistant_name
        self.owner_name = owner_name
        self._client: genai.Client | None = None

        placeholders = {"", "your_gemini_api_key_here", "SHU_YERGA_GEMINI_API_KEY_QOYING"}
        if self.api_key not in placeholders and not self.api_key.startswith("http"):
            self._client = genai.Client(api_key=self.api_key)

    @property
    def is_configured(self) -> bool:
        return self._client is not None

    def _build_system_instruction(self, persona: str, busy_note: str, sender_name: str) -> str:
        parts = [
            persona.strip(),
            f"Sening isming: {self.assistant_name}. Egangning ismi: {self.owner_name}.",
            f"Senga yozayotgan odam: {sender_name or 'Noma’lum foydalanuvchi'}.",
            (
                "Qoidalar:\n"
                "1. Javobing qisqa, tabiiy, Telegram xabariga mos va odobli bo'lsin (1-4 gap).\n"
                "2. Markdown jadvallar yoki ortiqcha belgilar ishlatma.\n"
                "3. Egam nomidan yolg'on va'da, pul o'tkazmasi, parol yoki shaxsiy ma'lumot berma.\n"
                "4. Foydalanuvchi qaysi tilda murojaat qilsa, shu tilda javob ber."
            ),
        ]
        if busy_note.strip():
            parts.append(f"Egamning hozirgi holati/eslatmasi: {busy_note.strip()}")
        return "\n\n".join(parts)

    def _format_history(self, history: list[dict[str, Any]]) -> str:
        if not history:
            return "(Oldingi suhbat yo'q)"
        lines: list[str] = []
        for item in history:
            role = "Foydalanuvchi" if item["direction"] == "in" else self.assistant_name
            prefix = "[Ovozli] " if item.get("msg_type") in {"voice", "audio"} else ""
            lines.append(f"{role}: {prefix}{item['content']}")
        return "\n".join(lines)

    def _generate_text_sync(
        self,
        user_text: str,
        history: list[dict[str, Any]],
        persona: str,
        busy_note: str,
        sender_name: str,
    ) -> str:
        if not self._client:
            return (
                f"Assalomu alaykum! Hozir {self.owner_name} band. "
                "Xabaringiz saqlandi, tez orada javob beriladi."
            )

        prompt = (
            f"Oldingi suhbat:\n{self._format_history(history)}\n\n"
            f"Yangi xabar:\n{user_text}\n\n"
            "Foydalanuvchiga mos javob yoz:"
        )
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=self._build_system_instruction(persona, busy_note, sender_name),
                temperature=0.6,
                max_output_tokens=400,
            ),
        )
        return (response.text or "").strip()

    async def generate_text_reply(
        self,
        user_text: str,
        history: list[dict[str, Any]],
        persona: str,
        busy_note: str,
        sender_name: str,
    ) -> str:
        try:
            reply = await asyncio.to_thread(
                self._generate_text_sync,
                user_text,
                history,
                persona,
                busy_note,
                sender_name,
            )
            return reply or (
                f"Xabaringizni qabul qildim. {self.owner_name}ga yetkazaman!"
            )
        except Exception:
            logger.exception("Gemini matnli javob yaratishda xatolik")
            return (
                f"Assalomu alaykum! Xabaringiz qabul qilindi va bazaga saqlandi. "
                f"{self.owner_name} bo'shaganida siz bilan bog'lanadi."
            )

    def _process_voice_sync(
        self,
        audio_bytes: bytes,
        mime_type: str,
        history: list[dict[str, Any]],
        persona: str,
        busy_note: str,
        sender_name: str,
    ) -> VoiceAIResult:
        if not self._client:
            return VoiceAIResult(
                transcript="[GEMINI_API_KEY kiritilmagan — ovozli xabar transkript qilinmadi]",
                reply=(
                    f"Assalomu alaykum! Ovozli xabaringizni qabul qildim. "
                    f"{self.owner_name} tez orada eshitib javob beradi."
                ),
                language="uz",
            )

        instruction = (
            "Senga Telegram'dan kelgan ovozli xabar yuborildi.\n"
            f"Oldingi suhbat:\n{self._format_history(history)}\n\n"
            "Vazifang:\n"
            "1. Audioda aytilgan gaplarni aniq matnga aylantir (transcript).\n"
            "2. O'sha tilga mos holda qisqa, tabiiy yordamchi javobini yoz (reply).\n"
            "3. Til kodini aniqla: 'uz', 'ru' yoki 'en' (language).\n"
            "Faqat quyidagi JSON formatda javob qaytar:\n"
            '{"transcript": "...", "reply": "...", "language": "uz"}'
        )

        audio_part = types.Part.from_bytes(data=audio_bytes, mime_type=mime_type)
        response = self._client.models.generate_content(
            model=self.model,
            contents=[audio_part, instruction],
            config=types.GenerateContentConfig(
                system_instruction=self._build_system_instruction(persona, busy_note, sender_name),
                temperature=0.5,
                max_output_tokens=600,
                response_mime_type="application/json",
            ),
        )

        raw = (response.text or "").strip()
        parsed = _parse_json_response(raw)
        if parsed:
            transcript = str(parsed.get("transcript", "")).strip() or "[Ovozli xabar]"
            reply = str(parsed.get("reply", "")).strip() or (
                f"Ovozli xabaringizni qabul qildim, {self.owner_name}ga yetkazaman."
            )
            lang = str(parsed.get("language", "uz")).strip().lower()
            if lang not in {"uz", "ru", "en"}:
                lang = "uz"
            return VoiceAIResult(transcript=transcript, reply=reply, language=lang)

        return VoiceAIResult(
            transcript="[Ovozli xabar tinglandi]",
            reply=raw or f"Ovozli xabaringizni qabul qildim, {self.owner_name}ga yetkazaman.",
            language="uz",
        )

    async def process_voice_message(
        self,
        audio_bytes: bytes,
        mime_type: str,
        history: list[dict[str, Any]],
        persona: str,
        busy_note: str,
        sender_name: str,
    ) -> VoiceAIResult:
        try:
            return await asyncio.to_thread(
                self._process_voice_sync,
                audio_bytes,
                mime_type,
                history,
                persona,
                busy_note,
                sender_name,
            )
        except Exception:
            logger.exception("Gemini ovozli xabarni qayta ishlashda xatolik")
            return VoiceAIResult(
                transcript="[Ovozli xabarni tahlil qilishda xatolik]",
                reply=(
                    f"Ovozli xabaringizni qabul qildim, lekin hozir tahlil qilib bo'lmadi. "
                    f"{self.owner_name} tez orada eshitib javob beradi."
                ),
                language="uz",
            )
