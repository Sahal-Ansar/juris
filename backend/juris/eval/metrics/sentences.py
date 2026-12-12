"""The judge behind ``answer_faithfulness`` (D-075, D-076): one summary sentence, one call.

It labels only what the sentence says the law is or its cited sources hold, against the whole
passages it cites. The facts of the case, the state of the record and confidence are set aside:
no passage can contain them, and configs differ in how much of them they write.

The prompt is a versioned template (``grader_answer_sentence.md``). The model is a parameter.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from string import Template
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from juris.config import ModelSpec
from juris.llm.errors import StructuredOutputError
from juris.llm.gateway import LLMGateway
from juris.llm.types import ChatMessage
from juris.prompts import load_prompt

SENTENCE_PROMPT = "grader_answer_sentence"

SentenceLabel = Literal[
    "supports", "partially_supports", "does_not_support", "contradicts", "nothing_to_check"
]
LABELS: tuple[SentenceLabel, ...] = (
    "supports",
    "partially_supports",
    "does_not_support",
    "contradicts",
    "nothing_to_check",
)
NOTHING: SentenceLabel = "nothing_to_check"


@dataclass(frozen=True)
class Source:
    evidence_id: str
    title: str
    passage: str


@dataclass(frozen=True)
class CitedSentence:
    """A summary sentence with the whole passage of each evidence item it cites."""

    number: int  # in its summary, from 1
    text: str
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class SentenceJudgement:
    label: SentenceLabel
    unused: tuple[str, ...] = ()  # cited evidence whose passage supports no part
    says: str = ""
    set_aside: str = ""
    reason: str = ""


@dataclass(frozen=True)
class Unjudged:
    """The model gave no usable judgement; the sentence is left out and counted."""

    reason: str = field(default="no structured output")


class SentenceJudge(Protocol):
    """Judgements in the order of the sentences."""

    async def __call__(
        self, sentences: Sequence[CitedSentence]
    ) -> list[SentenceJudgement | Unjudged]: ...


class SentenceGrade(BaseModel):
    model_config = ConfigDict(extra="forbid")

    says: str = Field(description="The checked content, in the sentence's own words; may be empty")
    set_aside: str = Field(description="The content set aside; may be empty")
    label: SentenceLabel
    unused: list[str] = Field(description="Cited IDs whose passage supports no part of it")
    reason: str = Field(description="One sentence")


def render_sources(sources: Sequence[Source]) -> str:
    return "\n\n".join(
        f'<source id="{s.evidence_id}">\nTitle: {s.title}\n\n{s.passage}\n</source>'
        for s in sources
    )


def sentence_prompt_id() -> str:
    template = load_prompt(SENTENCE_PROMPT)
    return f"{template.id}@v{template.version}"


@dataclass
class LLMSentenceJudge:
    gateway: LLMGateway
    model: ModelSpec
    seed: int = 0

    @property
    def prompt(self) -> str:
        return sentence_prompt_id()

    async def _judge(self, sentence: CitedSentence) -> SentenceJudgement | Unjudged:
        template = load_prompt(SENTENCE_PROMPT)
        content = Template(template.body).substitute(
            sentence=sentence.text, sources=render_sources(sentence.sources)
        )
        try:
            result = await self.gateway.complete(
                [ChatMessage(role="user", content=content)],
                model=self.model,
                response_model=SentenceGrade,
                temperature=0.0,
                seed=self.seed,
                tags={"agent": SENTENCE_PROMPT, "prompt": self.prompt},
            )
        except StructuredOutputError as exc:
            return Unjudged(str(exc))
        grade = result.parsed
        if grade is None:
            return Unjudged()
        if (grade.label == NOTHING) != (not grade.says.strip()):
            return Unjudged(f"label {grade.label!r} does not match what is checked: {grade.says!r}")
        cited = [s.evidence_id for s in sentence.sources]
        return SentenceJudgement(
            label=grade.label,
            unused=tuple(e for e in cited if e in grade.unused),
            says=grade.says,
            set_aside=grade.set_aside,
            reason=grade.reason,
        )

    async def __call__(
        self, sentences: Sequence[CitedSentence]
    ) -> list[SentenceJudgement | Unjudged]:
        return list(await asyncio.gather(*(self._judge(s) for s in sentences)))
