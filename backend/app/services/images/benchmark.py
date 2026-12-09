"""Compute wall-clock timings independently of provider metrics and manual scores."""

from app.schemas.images import GenerationTimings


def measure_generation(
    submitted: float, started: float | None, generation_ended: float | None, finished: float
) -> GenerationTimings:
    queue_end = started if started is not None else finished
    return GenerationTimings(
        queue_duration_ms=(queue_end - submitted) * 1000,
        generation_duration_ms=(
            (generation_ended - started) * 1000
            if generation_ended is not None and started is not None
            else None
        ),
        total_duration_ms=(finished - submitted) * 1000,
    )
