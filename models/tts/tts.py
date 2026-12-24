import logging
from collections.abc import Iterator, Mapping

import httpx
from dify_plugin import TTSModel
from dify_plugin.errors.model import (
    CredentialsValidateFailedError,
    InvokeConnectionError,
    InvokeError,
)

from ..aniwaffle_api import InvalidTextError, list_voices, speak
from ..script import requests_for

logger = logging.getLogger(__name__)


class AniwaffleText2SpeechModel(TTSModel):
    def _invoke(
        self, model: str, tenant_id: str, credentials: dict, content_text: str, voice: str, user: str | None = None
    ) -> Iterator[bytes]:
        voice = voice or self._get_model_default_voice(model, credentials)
        # Nothing is sent, and nothing is heard, for a piece of an answer that holds only a closing tag.
        for text in requests_for(content_text):
            try:
                yield from speak(credentials["api_key"], model, voice, text)
            except InvalidTextError:
                as_text = requests_for(text, strict=True)
                if as_text == [text]:
                    raise
                for part in as_text:
                    yield from speak(credentials["api_key"], model, voice, part)

    def get_tts_model_voices(self, model: str, credentials: dict, language: str | None = None) -> list[dict]:
        """The workspace's voices. Aniwaffle does not sort them by language."""
        try:
            voices = list_voices(credentials["api_key"])
        except InvokeError as error:
            logger.warning("Showing the built-in voices only: %s", error)
            return super().get_tts_model_voices(model, credentials)
        default = self._get_model_default_voice(model, credentials)

        def position(voice: dict) -> tuple:  # Dify preselects the first voice
            built_in = voice["id"].startswith("builtin_")
            return (
                voice["id"] != default,
                not built_in,
                voice["commercial_use"] == "prohibited",
                voice["name"].casefold(),
            )

        return [
            {"name": v["name"] + (" (non-commercial)" if v["commercial_use"] == "prohibited" else ""), "value": v["id"]}
            for v in sorted(voices, key=position)
        ]

    def validate_credentials(self, model: str, credentials: Mapping) -> None:
        try:
            list_voices(credentials["api_key"])
        except InvokeError as error:
            raise CredentialsValidateFailedError(str(error)) from error

    def _transform_invoke_error(self, error: Exception) -> InvokeError:
        # The SDK would replace Aniwaffle's explanation of a refused key with a general sentence.
        return error if isinstance(error, InvokeError) else super()._transform_invoke_error(error)

    @property
    def _invoke_error_mapping(self) -> dict[type[InvokeError], list[type[Exception]]]:
        return {InvokeConnectionError: [httpx.TransportError]}
