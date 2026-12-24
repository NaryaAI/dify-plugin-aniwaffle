from collections.abc import Mapping

from dify_plugin import ModelProvider
from dify_plugin.entities.model import ModelType


class AniwaffleProvider(ModelProvider):
    def validate_provider_credentials(self, credentials: Mapping) -> None:
        self.get_model_instance(ModelType.TTS).validate_credentials(model="", credentials=credentials)
