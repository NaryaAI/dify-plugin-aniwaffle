import logging
import time
from collections.abc import Iterator, Mapping

from dify_plugin import TTSModel
from dify_plugin.errors.model import (
    CredentialsValidateFailedError,
    InvokeBadRequestError,
    InvokeError,
)

from ..aniwaffle_api import list_voices, speak
from ..script import requests_for

logger = logging.getLogger(__name__)

# Dify stops a plugin after 600 seconds. Ending earlier lets the user read why.
TOTAL_SECONDS = 570.0


class AniwaffleText2SpeechModel(TTSModel):
    def _invoke(
        self, model: str, tenant_id: str, credentials: dict, content_text: str, voice: str, user: str | None = None
    ) -> Iterator[bytes]:
        give_up = time.monotonic() + TOTAL_SECONDS
        voice = voice or self._get_model_default_voice(model, credentials)
        try:
            requests = requests_for(content_text)
        except ValueError as error:
            raise InvokeBadRequestError(str(error)) from None
        # Nothing is sent, and nothing is heard, for a piece of an answer that holds only a closing tag.
        for text in requests:
            yield from speak(credentials.get("api_key"), model, voice, text, give_up)

    def get_tts_model_voices(self, model: str, credentials: dict, language: str | None = None) -> list[dict]:
        """The workspace's voices. Aniwaffle does not sort them by language."""
        try:
            voices = list_voices(credentials.get("api_key"))
        except InvokeError as error:
            # Dify needs at least one voice. If the key is the problem, speaking says so.
            logger.warning("Showing the built-in voices only: %s", type(error).__name__)
            return super().get_tts_model_voices(model, credentials)
        default = self._get_model_default_voice(model, credentials)

        def position(voice: dict) -> tuple:  # Dify preselects the first voice
            built_in = voice["id"].startswith("builtin_")
            return (
                voice["id"] != default,
                not built_in,
                voice.get("commercial_use") == "prohibited",
                voice["name"].casefold(),
            )

        return [
            {
                "name": v["name"] + (" (non-commercial)" if v.get("commercial_use") == "prohibited" else ""),
                "value": v["id"],
            }
            for v in sorted(voices, key=position)
        ]

    def validate_credentials(self, model: str, credentials: Mapping) -> None:
        try:
            list_voices(credentials.get("api_key"))
        except InvokeError as error:
            raise CredentialsValidateFailedError(str(error)) from None

    def _transform_invoke_error(self, error: Exception) -> InvokeError:
        # The SDK would replace Aniwaffle's explanation of a refused key with a general sentence.
        return error if isinstance(error, InvokeError) else super()._transform_invoke_error(error)

    @property
    def _invoke_error_mapping(self) -> dict[type[InvokeError], list[type[Exception]]]:
        return {}  # aniwaffle_api raises InvokeErrors only
