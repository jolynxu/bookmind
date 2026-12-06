"""GET /voices: the narrator voices the player can offer."""
from fastapi import APIRouter

from app.config import get_settings
from app.schemas import VoiceOut, VoicesOut
from app.services import ai

router = APIRouter(tags=["voices"])


@router.get("/voices", response_model=VoicesOut)
def list_voices():
    s = get_settings()
    return VoicesOut(default=s.tts_voice, voices=[VoiceOut(id=v, label=ai.voice_label(v)) for v in s.voice_list])
