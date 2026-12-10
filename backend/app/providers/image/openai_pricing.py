"""Standard USD rates for the direct Image API, checked 2026-12-10.

Source: https://developers.openai.com/api/docs/pricing
"""

from app.schemas.images import ImageTokenUsage

_STANDARD_RATES = {
    "gpt-image-2.6-flare": (5, 8, 30),
    "gpt-image-2.6-sunburst": (5, 8, 30),
}


def estimate_cost_usd(model: str, usage: ImageTokenUsage | None) -> float | None:
    rates = _STANDARD_RATES.get(model)
    if rates is None or usage is None:
        return None
    text, image = usage.text_input_tokens, usage.image_input_tokens
    if text is None or image is None or usage.text_output_tokens not in (None, 0):
        return None
    output = usage.image_output_tokens
    if output is None:
        # The standard raster Image API has no priced text output for these models.
        output = usage.output_tokens
    if output is None or output == 0:
        return None
    if (
        usage.input_tokens not in (None, text + image)
        or usage.output_tokens not in (None, output)
        or usage.total_tokens not in (None, text + image + output)
    ):
        return None
    text_rate, image_rate, output_rate = rates
    return (text * text_rate + image * image_rate + output * output_rate) / 1_000_000
