"""LLM router — multi-model routing with a mock fallback.

`structured(tier, Schema, ...)` returns a validated Pydantic object, which is
how every node gets schema-safe output. The tier ("cheap" | "mid" | "strong")
selects the model per the strategy's cost-aware routing.
"""

from __future__ import annotations

from typing import Type, TypeVar

from pydantic import BaseModel

from .config import settings

T = TypeVar("T", bound=BaseModel)


class LLMRouter:
    def __init__(self) -> None:
        self.mock = settings.mock_mode
        self._cache: dict[str, object] = {}
        if not self.mock:
            settings.export_key_to_env()

    def _model(self, tier: str):
        model_id = settings.tier_models[tier]
        if model_id not in self._cache:
            # Imported lazily so the package works in mock mode without any
            # provider integration installed.
            from langchain.chat_models import init_chat_model

            self._cache[model_id] = init_chat_model(
                model_id, model_provider=settings.llm_provider, temperature=0
            )
        return self._cache[model_id]

    def structured(self, tier: str, schema: Type[T], system: str, user: str) -> T:
        """Invoke the tier's model and coerce output into `schema`.

        Should only be called when `self.mock` is False — nodes branch on that.
        """
        model = self._model(tier).with_structured_output(schema)
        result = model.invoke([("system", system), ("user", user)])
        # with_structured_output already returns a validated schema instance.
        return result  # type: ignore[return-value]


# Single shared router for the process.
router = LLMRouter()
