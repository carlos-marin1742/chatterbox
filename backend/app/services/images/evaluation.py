"""Versioned fictional adult fixtures and manual review validation."""

from functools import lru_cache
from importlib.resources import files
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.exceptions import NotFoundError
from app.schemas.images import (
    EvaluationMetadata,
    ImageGenerationResult,
    JobState,
    Label,
    ManualImageScores,
    Prompt,
    ScenarioReference,
)
from app.services.images.engine import ImageInputError


class FictionalAdult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Label
    name: Label
    age: Annotated[int, Field(strict=True, ge=18, le=120)]
    appearance: Prompt


class ImageScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Label
    title: Label
    scene: Prompt
    companion: FictionalAdult | None = None
    include_companion: bool = False


class ImageFixture(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Annotated[int, Field(ge=1, le=2)]
    id: Label
    version: Annotated[int, Field(ge=1)]
    character: FictionalAdult
    companion: FictionalAdult | None = None
    scenarios: Annotated[tuple[ImageScenario, ...], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def validate_scenarios(self) -> "ImageFixture":
        if len({scenario.id for scenario in self.scenarios}) != len(self.scenarios):
            raise ValueError("Image scenario IDs must be unique.")
        if any(
            scenario.include_companion and (self.companion is None or scenario.companion)
            for scenario in self.scenarios
        ):
            raise ValueError("Shared scenarios must identify exactly one fixture companion.")
        return self

    def request_fields(self, scenario_id: str) -> dict[str, object]:
        scenario = next((item for item in self.scenarios if item.id == scenario_id), None)
        if scenario is None:
            raise NotFoundError("Image evaluation scenario was not found.")
        people = [self.character]
        companion = self.companion if scenario.include_companion else scenario.companion
        if companion is not None:
            people.append(companion)
        descriptions = " ".join(
            f"{person.name} is a fictional {person.age}-year-old adult. {person.appearance}"
            for person in people
        )
        return {
            "character_label": self.character.id,
            "prompt": f"{descriptions} {scenario.scene}",
            "evaluation_scenario": ScenarioReference(
                fixture_id=self.id, fixture_version=self.version, scenario_id=scenario.id
            ).model_dump(),
        }


@lru_cache(maxsize=1)
def load_fixture() -> ImageFixture:
    return ImageFixture.model_validate_json(
        files(__package__).joinpath("scenarios.json").read_bytes()
    )


def record_manual_review(
    result: ImageGenerationResult, scores: ManualImageScores, observations: str
) -> EvaluationMetadata:
    scenario = result.metadata.request.evaluation_scenario
    if result.metadata.synthetic or any(output.synthetic for output in result.outputs):
        raise ImageInputError(
            "Synthetic test artifacts cannot receive manual image quality scores."
        )
    if result.job.state != JobState.SUCCEEDED or scenario is None:
        raise ImageInputError("Manual review requires a successful evaluation scenario run.")
    return EvaluationMetadata(
        scenario=scenario,
        job_id=result.job.job_id,
        asset_ids=tuple(output.asset_id for output in result.outputs),
        scores=scores,
        observations=observations,
    )
