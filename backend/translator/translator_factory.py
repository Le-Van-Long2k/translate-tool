from enum import Enum
from typing import Union

from backend.translator.local_llm_translator import LLMTranslator
from backend.translator.google_translator import GoogleTranslator
from backend.translator.translator import ITranslator


class TranslatorType(str, Enum):
    GoogleTranslator = "google_translator"
    LLMTranslator = "llm_translator"


MODEL_REGISTRY = {
    TranslatorType.GoogleTranslator: GoogleTranslator,
    TranslatorType.LLMTranslator: LLMTranslator,
}


class TranslatorFactory:
    @staticmethod
    def create(model_type: Union[str, TranslatorType]) -> ITranslator:
        if isinstance(model_type, str):
            model_type = TranslatorType(model_type)

        if model_type not in MODEL_REGISTRY:
            raise ValueError(f"Unknown model type: {model_type}")

        return MODEL_REGISTRY[model_type]()
