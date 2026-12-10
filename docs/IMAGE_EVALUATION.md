# Character image evaluation

Phase 3A introduced a versioned fixture and record format. Phase 3B expands the fictional adult
scenes for future OpenAI and local comparisons. Real image quality evaluation is planned for
Phases 3C and 3F.
The fake provider verifies job, media and metadata handling using labeled synthetic PNGs.
Its outputs receive no manual image quality scores. Provider and GPU performance values
that the engine cannot measure or obtain remain null.

## Versioned fixture

`backend/app/services/images/scenarios.json` carries `schema_version` for the file shape,
an `id` and `version` for the fixture contents, canonical appearance for the fictional adults,
and scenarios with stable IDs, titles, scene instructions and the option to include a second
fictional adult. The CLI assembles a prompt from the character descriptions and the scene
and attaches the fixture ID, version and scenario ID to the request. Increase the fixture
version when changing character canon or scene text.

The fixture, `mira-solis-continuity` v2, features Mira Solis, a fictional 32-year-old adult.
Her canonical appearance specifies face shape, eye spacing and color, complexion, a consistent
beauty mark under her left eye, hair length and texture, and build. Jonah Vale is the fictional
34-year-old adult in the shared experiences. Version 1 remains available at the Phase 3A commit.

| Scenario ID | What it tests |
|---|---|
| `canonical-portrait` | Front-facing anchor with readable facial features |
| `clothing` | Wardrobe change with comparable framing and light |
| `expression` | Open smile against the portrait baseline |
| `environment` | Greenhouse background with comparable appearance |
| `lighting` | Evening side light and visibility of the same features |
| `full-body` | Head-to-toe visibility and body proportions |
| `coffee-at-home` | Everyday action with a mug and kettle |
| `restaurant-date` | Seated restaurant scene and warm ambient light |
| `coastal-walk` | Outdoor composition, windbreaker and overcast light |
| `pottery-class` | Two distinguishable fictional adults and a shared activity |
| `three-quarter-portrait` | A second view to pair with the canonical reference |
| `greenhouse-selfie` | Selfie framing, outerwear and a new environment |
| `coffee-shop-together` | Two distinct identities and poses in daylight |
| `dinner-date-together` | Two distinct identities under warm, mixed lighting |
| `vacation-together` | Full-body continuity for two characters outdoors |
| `family-portrait` | Wholesome group composition with three fictional adults |
| `cooking-together` | An everyday activity with two adults and complex hand placement |

## Evaluate a real candidate

1. Record the fixture version, target, model revision, runtime, workflow revision, experiment
   settings, ordered reference IDs and hashes, and any available hardware and cost information.
2. Generate and retain a canonical portrait. Use a common reference set where candidate
   capabilities allow it. Score each scenario against the character description, the scene
   request and the canonical portrait. Record missing or incompatible capabilities.
3. Repeat runs with a documented order and cold/warm conditions. Use a seed set when the
   provider supports seeds. Compare the
   exports for measured queue, generation and total latency. Keep raw observations and
   provider-reported metrics alongside timing. A reported seed does not guarantee identical
   results across versions or identity consistency across scenes.
4. Record one manual review for each scenario run or inspected image group. The
   `EvaluationMetadata` schema stores the fixture reference, job ID, asset IDs, criterion
   scores and observations. The manual review validator rejects synthetic results. Use
   `null` with an explanation when a criterion cannot be judged, such as physical proportions
   in a tight portrait. Save an observation supporting every numeric rating.

| Criterion | Compare |
|---|---|
| Facial identity consistency | Eye spacing, face shape, nose, lips and location of the beauty mark |
| Physical characteristic consistency | Build, proportions, hair and complexion across poses and light |
| Prompt adherence | Requested clothing, expression, action, setting and composition |
| Image realism | Credible textures, surfaces, perspective and depth |
| Visual artifacts | Duplicated details, seams, inconsistent outlines, distortions and hallucinated objects |
| Anatomy | Limb count and placement, hands, faces, proportions and plausible posture |
| Composition | Framing, spacing, readability and interaction between subjects |
| Lighting | Direction, exposure, shadows and consistency with the scene |
| Overall visual quality | Clarity, coherence and suitability for the intended scenario |

Apply the following scale independently per criterion. For visual artifacts, a higher score
means fewer or less visible artifacts.

| Score | Rubric |
|---|---|
| 1 | Fails the criterion. The requested characteristic or scene element is absent or clearly wrong. |
| 2 | Shows some evidence of the criterion with a major error or several visible inconsistencies. |
| 3 | Meets the main intent with at least one noticeable issue. |
| 4 | Meets the criterion clearly with a minor issue that does not disrupt the scene. |
| 5 | Meets the criterion clearly throughout the image, with specific visual evidence and no material issue. |

There are no approved aggregate weights or pass thresholds. Keep quality ratings separate
from performance and cost, and report the number of trials and any missing measurements.

For future OpenAI evaluation, compare each selected solo scene using the canonical reference
and, where authorized, the canonical reference plus `three-quarter-portrait`. Check the second
view against the original before using it. Use one independent portrait per character in the
shared scenarios and preserve their order. Ask the reviewer to look for identity drift and
appearance blending. Compare formatted results and standard-rate estimates from the exported
`provider_metrics`. The fixtures never trigger automatic paid evaluation. Use only fictional
adults in the initial live runs. [OpenAI live testing procedure](OPENAI_IMAGE_PROVIDER.md#live-verification-procedure)
