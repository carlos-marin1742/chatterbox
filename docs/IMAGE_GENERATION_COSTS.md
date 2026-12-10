# Chatterbox | Image generation costs

**Planning reference · December 10, 2026 · Phase 3B**

Status: OpenAI adapter implemented and mock-verified; live access, billed costs, image quality and ComfyUI performance remain unverified. This is a historical planning snapshot, not a current price guarantee or approved subscription plan. All amounts are USD.

## 1. How billing works

OpenAI API billing is separate from ChatGPT subscriptions. Image requests consume text input, reference-image input (when supplied), and generated image output tokens. Model, quality, resolution and reference processing affect usage. Actual charges should be checked against the billing dashboard. A locally cancelled cloud job may still incur charges.

### Recorded pricing assumptions

The December 10 discussion and Phase 3B report used the following standard uncached rates for `gpt-image-2.6-flare` and `gpt-image-2.6-sunburst`. These rates are preserved from that discussion, not independently reverified for this document. Confirm current model availability and pricing before paid tests.

| Token category | USD per million tokens (both models) |
|---|---:|
| Text input | $5.00 |
| Image input | $8.00 |
| Image output | $30.00 |

Formula: estimated cost = (text input tokens × 5 + image input tokens × 8 + image output tokens × 30) / 1,000,000. Do not double-count aggregate token totals. Missing usage is unknown, not zero; cached or other applicable rates can change the bill.

## 2. Per-image example

The prior discussion recorded an estimated 824 output tokens for a low-quality 1024 × 1024 generation. At $30 per million output tokens, this is $0.02472 (about 2.47 cents), excluding inputs. This token count is illustrative, not a measured Chatterbox result.

| Images | Estimated output-only cost |
|---:|---:|
| 1 | $0.02472 |
| 10 | $0.25 |
| 100 | $2.47 |
| 500 | $12.36 |
| 1,000 | $24.72 |
| 10,000 | $247.20 |

| Feature | Billable components |
|---|---|
| Initial solo portrait | Text + output |
| Character selfie or new outfit | Text + character reference + output |
| Couple photo | Text + participant references + output |
| Family photo | Text + reference inputs, if used + output |

The number of people alone does not determine cost. Reference quality, resolution and token usage matter.

## 3. Monthly cost planning

Cloud image expense = subscribers × images per subscriber per month × average total cost per cloud image × cloud share (0–1).

Example: 1,000 subscribers × 30 images × $0.05 × 100% cloud = $1,500/month. At $14.99 per subscriber, monthly gross revenue is $14,990; $13,490 remains after cloud image costs only. At 50% cloud share, cloud image expense is $750, excluding local inference costs.

| Average total cost/image | 500,000 cloud images/month |
|---:|---:|
| $0.025 | $12,500 |
| $0.05 | $25,000 |
| $0.10 | $50,000 |
| $0.20 | $100,000 |

Scale example: 10,000 users × 50 images/month = 500,000 images. These are planning scenarios, not forecasts. Revenue remaining after image expense is not profit; LLM inference, local GPU costs, hosting, storage, payment fees, taxes, voice and other expenses are excluded.

## 4. Hybrid provider strategy

| Consideration | OpenAI cloud | Self-hosted ComfyUI |
|---|---|---|
| Inference charge | Usage-based API | No external model API fee for local inference |
| Hardware | Provider-managed | GPU capacity and electricity required |
| Scaling | Provider limits and billing | Own capacity, queues and maintenance |
| Customization | API-supported controls | Workflow/model-dependent controls |
| Licensing | Provider terms | Model and component licenses |
| Identity consistency | Pending evaluation | Pending evaluation |

Approved direction (ADR-012): OpenAI is the first real image provider, ComfyUI follows hardware verification. No production model or routing strategy is final. Compare cost per usable image, including rejected outputs and retries, rather than raw cost alone.

## 5. Illustrative monetization (not approved)

| Plan | Monthly price | Included image credits |
|---|---:|---:|
| Free | $0 | 5 |
| Plus | $14.99 | 50 |
| Premium | $24.99 | 150 |

| Image type | Proposed credits |
|---|---:|
| Standard selfie | 1 |
| High-quality portrait | 2 |
| Couple photo | 3 |
| Family photo | 4 |
| Premium high-resolution photo | 5 |

Credits are not necessarily one image each. Avoid unlimited paid cloud generation until unit economics are understood. Final tiers and credit weights depend on real usage, retention, other expenses and business validation.

## 6. Development testing budget

| Budget | At $0.025/image | At $0.10/image | At $0.20/image |
|---:|---:|---:|---:|
| $5 | 200 | 50 | 25 |
| $10 | 400 | 100 | 50 |
| $20 | 800 | 200 | 100 |
| $50 | 2,000 | 500 | 250 |

Counts assume constant all-in cost per image. Proposed initial budget: $10, with owner authorization before paid calls. Project budget alerts are not guaranteed hard spending limits. Begin with one low-quality fictional adult portrait, inspect usage and billing, then authorize individual reference edits and comparisons. Do not automatically retry ambiguous failures.

Record model, quality, dimensions, reference count, input/output token usage, estimated cost, actual billing where reconcilable, latency, and manual quality/identity ratings. Compare solo portraits, single-reference edits, couple/family scenes and both model candidates. Track ComfyUI resource usage after Legion 7A hardware verification.

## 7. Reference links and maintenance

- [OpenAI API pricing](https://platform.openai.com/pricing/)
- [Image generation guide and cost calculator](https://developers.openai.com/api/docs/guides/image-generation#calculating-costs)
- [API usage dashboard](https://platform.openai.com/usage)
- [Billing settings](https://platform.openai.com/settings/organization/billing/overview)
- Repository references: `docs/OPENAI_IMAGE_PROVIDER.md`, `docs/IMAGE_EVALUATION.md`, `docs/DECISIONS.md` (ADR-012), `docs/ROADMAP.md`.

Refresh this reference after live Phase 3C testing and again after local provider benchmarking. Keep historical assumptions separate from measured results. Never include credentials or personal reference images in this document.
