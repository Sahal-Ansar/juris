from typing import Protocol

from juris.llm.types import ProviderRequest, ProviderResponse


class Provider(Protocol):
    """One LLM backend. Adapters raise ``juris.llm.errors`` exceptions, never SDK ones.

    An adapter that can cost money also has ``paid = True`` (its calls then need a spending cap,
    ``juris.llm.spend``) and, if it allows more output than ``request.max_tokens``, a
    ``max_output_tokens(request)``.
    """

    name: str

    async def complete(self, request: ProviderRequest) -> ProviderResponse: ...
