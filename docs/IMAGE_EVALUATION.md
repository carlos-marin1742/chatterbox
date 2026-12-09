# Character image evaluation

Phase 3A ships a versioned fixture and record format. Real image quality evaluation remains open.
The fake provider verifies job, media and metadata handling using labeled synthetic PNGs.
Its outputs receive no manual image quality scores. Provider and GPU performance values
that the engine cannot measure or obtain remain null.

## Versioned fixture

`backend/app/services/images/scenarios.json` carries `schema_version` for the file shape,
an `id` and `version` for the fixture contents, one fictional adult character with canonical
appearance, and scenarios with stable IDs, titles, scene instructions and an optional second
fictional adult. The CLI assembles a prompt from the character descriptions and the scene
and attaches the fixture ID, version and scenario ID to the request. Increase the fixture
version when changing character canon or scene text.

The initial fixture, `mira-solis-continuity` v1, features Mira Solis, a fictional 32-year-old adult.
Her canonical appearance specifies face shape, eye spacing and color, complexion, a consistent
beauty mark under her left eye, hair length and texture, and build. Jonah Vale is the fictional
34-year-old adult in the shared experience.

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

## Evaluate a real candidate

1. Record the fixture version, target, model revision, runtime, workflow revision, experiment
   settings, ordered reference IDs and hashes, and any available hardware and cost information.
2. Generate and retain a canonical portrait. Use a common reference set where candidate
   capabilities allow it. Score each scenario against the character description, the scene
   request and the canonical portrait. Record missing or incompatible capabilities.
3. Repeat runs with a documented seed set, order and cold/warm conditions. Compare the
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
