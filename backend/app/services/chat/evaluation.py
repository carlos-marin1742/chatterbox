"""Load versioned manual evaluation scenarios bundled with the backend."""

from functools import lru_cache
from importlib.resources import files

from pydantic import TypeAdapter

from app.schemas.llm import EvaluationScenario


@lru_cache
def load_scenarios() -> tuple[EvaluationScenario, ...]:
    data = files(__package__).joinpath("scenarios.json").read_bytes()
    scenarios = TypeAdapter(tuple[EvaluationScenario, ...]).validate_json(data)
    ids = {scenario.id for scenario in scenarios}
    if len(ids) != len(scenarios):
        raise ValueError("Evaluation scenario IDs must be unique.")
    return scenarios
