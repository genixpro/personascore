"""An offline character studio: a designer that answers with a fixed sheet and an illustrator that paints flat colour."""

import json
from io import BytesIO

from PIL import Image
from pydantic_ai import BinaryImage, ModelResponse, TextPart
from pydantic_ai.messages import FilePart, ModelMessage, ModelRequest, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from personascore.general.backend.llm.llm_testing import fast_retry
from personascore.general.backend.llm.runtime import LlmRun
from personascore.personas.backend.characters import CANDIDATES

COLOURS = ("purple", "orange", "green")
SHEET: dict[str, object] = {
    "first_name": "Fizz",
    "silhouette": "tall and narrow",
    "face": "A long face with a strong nose and a small chin.",
    "hair": "A neat chestnut bob.",
    "temperament": "wry and meticulous",
    "concepts": [
        {
            "eyewear_headwear": "none" if n else "a telephone headset",
            "outfit": f"outfit {n}",
            "prop": f"prop {n}",
            "pose_expression": f"pose {n}",
        }
        for n in range(CANDIDATES)
    ],
}


def picture(colour: str) -> bytes:
    """A plain image in one colour, standing in for one drawn candidate."""
    out = BytesIO()
    Image.new("RGB", (800, 900), colour).save(out, "PNG")
    return out.getvalue()


def studio(sheet: dict[str, object] | None = None) -> tuple[LlmRun, list[str]]:
    """A designer that returns `sheet` and an illustrator that paints concept n in COLOURS[n]; and what each was sent."""
    prompts: list[str] = []

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        (part,) = [p for p in request.parts if isinstance(p, UserPromptPart)]
        assert isinstance(part.content, str)
        prompts.append(part.content)
        if not part.content.startswith("{"):  # the designer is sent JSON, the illustrator prose
            n = next(n for n in range(CANDIDATES) if f"prop {n}" in part.content)
            return ModelResponse(parts=[FilePart(BinaryImage(data=picture(COLOURS[n]), media_type="image/png"))])
        return ModelResponse(parts=[TextPart(json.dumps(sheet or SHEET))])

    model = FunctionModel(respond, profile={"supports_image_output": True, "supports_json_schema_output": True})
    return LlmRun(model=model, retry=fast_retry()), prompts
