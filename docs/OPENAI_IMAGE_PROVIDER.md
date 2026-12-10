# OpenAI image provider

Phase 3B integrates OpenAI as Chatterbox's first cloud image provider. The adapter uses the
same development playground, job queue and private storage as the synthetic provider.
The request mapping is verified with mocked HTTP. Project access, live behavior, and visual
quality require an owner-authorized run. Production model selection is open.

## API contract checked December 10, 2026

| Capability | Chatterbox support for GPT-Image-2.6 Flare and Sunburst |
|---|---|
| Model IDs | `gpt-image-2.6-flare` (development default), `gpt-image-2.6-sunburst` |
| Generation | JSON `POST https://api.openai.com/v1/images/generations` |
| Reference edits | Multipart `POST https://api.openai.com/v1/images/edits` with ordered `image[]` files for one or more inputs |
| Request fields | `model`, `prompt`, `n`, `size`, `quality`, `output_format`, and `image[]` for edits |
| Dimensions | `1024x1024`, `1024x1536`, `1536x1024`, `auto`, or a `WIDTHxHEIGHT` pair in multiples of 16, at most 3840 px on either edge, a maximum 3:1 aspect ratio, and 655,360–8,294,400 total pixels |
| Quality and formats | `auto`, `low`, `medium`, `high`, `xhigh`, `max`. Still PNG, JPEG and WebP |
| References | Locally validated PNG, JPEG and WebP bytes, resolved by asset ID. Two by default and up to four in Chatterbox. The edit reference documents up to 16 upstream |
| Outputs | Base64 in `data[].b64_json`, with optional `model`, `quality`, `output_format`, `size` and `usage`. The `x-request-id` response header identifies the upstream request |

The guide's overview and some descriptions in the endpoint reference still name GPT-Image-2.5.
The model pages and current requests in the API reference identify both GPT-Image-2.6 IDs.
The guide's size and quality section explicitly extends `xhigh`, `max` and constrained custom
dimensions to GPT-Image-2.6. The generic edit schema lists `input_fidelity`, documents
configurable values on older models, and tells callers to omit it on `gpt-image-2`. The 2.6
documentation gives no configurable fidelity contract for either model. Chatterbox rejects
explicit `input_fidelity` for both and lets the provider handle references at its default fidelity.
Reference conditioning does not guarantee identity consistency. [Image generation guide](https://developers.openai.com/api/docs/guides/image-generation) · [Generation API](https://developers.openai.com/api/reference/resources/images/methods/generate) · [Edits API](https://developers.openai.com/api/reference/resources/images/methods/edit) · [Flare](https://developers.openai.com/api/docs/models/gpt-image-2.6-flare) · [Sunburst](https://developers.openai.com/api/docs/models/gpt-image-2.6-sunburst)

The API documents up to ten outputs per request. Chatterbox defaults to one output and a
2048 px local edge cap. It checks normalized reference bytes against the local upload cap
(8 MiB by default) and accepts a 4,000-character prompt. With `size: "auto"`, the provider
chooses dimensions and local storage still enforces its decode and dimension limits. For a
fixed output, submit `settings.width` and `settings.height`. The default is 1024 × 1024.
OpenAI documents SVG and animated GIF on supported projects. The playground's still-raster
contract rejects both. It also rejects separate negative prompts, seeds, inference steps and
guidance scale. The API does not supply local GPU metrics or measurable job progress.

Organization verification may be required for model access. The model pages do not give
universal numerical rate limits. Check model access and the limits shown for the specific
organization and project. OpenAI filters prompts and outputs. The adapter uses default
moderation and returns a normalized policy error when a request is blocked. [API organization verification](https://help.openai.com/en/articles/10910291-api-organization-verification) · [Rate limits](https://developers.openai.com/api/docs/guides/rate-limits) · [API errors](https://developers.openai.com/api/docs/guides/error-codes)

## Configuration

| Variable | Default | Effect |
|---|---|---|
| `CHATTERBOX_OPENAI_IMAGE_ENABLED` | `false` | Registers the provider in development/test |
| `CHATTERBOX_OPENAI_IMAGE_API_KEY` | unset | Secret project API key used by this adapter |
| `CHATTERBOX_OPENAI_IMAGE_MODEL` | `gpt-image-2.6-flare` | Default model for `openai` |
| `CHATTERBOX_OPENAI_IMAGE_ALLOWED_MODELS` | `gpt-image-2.6-flare,gpt-image-2.6-sunburst` | Comma-separated subset of the supported IDs. Include the default and omit duplicates |
| `CHATTERBOX_OPENAI_IMAGE_CONNECT_TIMEOUT_SECONDS` | `5` | Connection deadline |
| `CHATTERBOX_OPENAI_IMAGE_GENERATION_TIMEOUT_SECONDS` | `90` | Total HTTP request deadline, including download |
| `CHATTERBOX_OPENAI_IMAGE_DEFAULT_QUALITY` | `low` | Effective quality when a job omits it |
| `CHATTERBOX_OPENAI_IMAGE_MAX_IMAGES` | `1` | Per-request count, further capped by `CHATTERBOX_IMAGE_MAX_IMAGES` |
| `CHATTERBOX_OPENAI_IMAGE_MAX_REFERENCES` | `2` | Per-request reference count, from 1 to 4 |
| `CHATTERBOX_OPENAI_IMAGE_LIVE_TESTING_ENABLED` | `false` | Allows paid submissions once the owner authorizes live testing |

Set `CHATTERBOX_IMAGE_PLAYGROUND_ENABLED=true` to expose the local development API. The job
deadline `CHATTERBOX_IMAGE_JOB_TIMEOUT_SECONDS` defaults to 60 seconds and also covers reference
loading. The earlier deadline wins. The default image provider remains `fake`. Explicitly select
`openai` per job or set `CHATTERBOX_IMAGE_PROVIDER=openai` with provider registration enabled.
Discovery works without a key and sends no request to OpenAI. A model's `access_verified` is
initially `false` and turns `true` after that model returns a successful Image API response with
decodable outputs in the current server process. Restarting resets the observation. Text-to-image
success alone does not verify edit behavior, project access can change, and a response can still
fail Chatterbox's raster or storage checks.

### Start a local server for an authorized live test

After the owner authorizes paid generation, use an existing restricted OpenAI project key with
image endpoint access and review the project's usage limits. From the repository root in Windows
PowerShell, with the development environment already installed as described in the README:

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
$env:CHATTERBOX_ENVIRONMENT = 'development'
$env:CHATTERBOX_IMAGE_PLAYGROUND_ENABLED = 'true'
$env:CHATTERBOX_OPENAI_IMAGE_ENABLED = 'true'
$env:CHATTERBOX_OPENAI_IMAGE_LIVE_TESTING_ENABLED = 'true'
$env:CHATTERBOX_OPENAI_IMAGE_MAX_IMAGES = '1'
$env:CHATTERBOX_IMAGE_JOB_TIMEOUT_SECONDS = '120'
$OpenAIKey = Read-Host 'OpenAI project API key' -AsSecureString
$env:CHATTERBOX_OPENAI_IMAGE_API_KEY = [pscredential]::new('openai', $OpenAIKey).GetNetworkCredential().Password
Remove-Variable OpenAIKey
try {
    python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
} finally {
    Remove-Item Env:CHATTERBOX_OPENAI_IMAGE_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:CHATTERBOX_OPENAI_IMAGE_LIVE_TESTING_ENABLED -ErrorAction SilentlyContinue
}
```

The environment variable is plaintext inside the server process. Keep the key in an approved
secret store between sessions. Running discovery, the offline fixture commands, and tests
requires no OpenAI key. Uvicorn and the existing Ollama and fake integrations can start without it.

## CLI examples in Windows PowerShell

In a second PowerShell window from the repository root, set up the local CLI. It does not
require a provider key. The helper stops the example when a command fails.

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
function Invoke-ImageCli {
    $Output = python -m app.image_playground_cli @args
    if ($LASTEXITCODE -ne 0) { throw ($Output | Out-String) }
    $Output | Out-String | ConvertFrom-Json
}
$Model = 'gpt-image-2.6-flare'
Invoke-ImageCli providers
Invoke-ImageCli capabilities --provider openai
```

Generate one fictional adult portrait, then inspect the saved image, status and usage before
submitting further requests. The job is submitted once and `--wait` polls the existing job ID.

```powershell
$Mira = Invoke-ImageCli submit --provider openai --model $Model --scenario canonical-portrait --quality low --output-format png --wait --wait-timeout 180
$MiraPath = (Invoke-ImageCli download $Mira.outputs[0].asset_id).download
$Mira.metadata.provider_metrics
```

Upload the canonical portrait as a reference and change the setting. Downloaded PNGs go under
the Git-ignored `outputs/` directory. Upload creates a new reference asset ID for editing.

```powershell
$MiraRef = Invoke-ImageCli upload $MiraPath
$Greenhouse = Invoke-ImageCli submit --provider openai --model $Model --scenario environment --mode image_to_image --reference $MiraRef.asset_id --reference-authorization fictional --quality low --wait --wait-timeout 180
Invoke-ImageCli download $Greenhouse.outputs[0].asset_id
```

Generate an independent portrait of the second fictional adult, then submit the two ordered
references for a shared scene. This block makes two paid requests.

```powershell
$JonahPrompt = 'Natural shoulders-up portrait of Jonah Vale, a fictional 34-year-old adult with pale freckled skin, a long oval face, straight red hair cut close at the sides, green eyes, thin arched eyebrows, and a tall, lean build. He wears a charcoal cotton shirt. His face is fully visible in soft window light against a plain gray wall.'
$Jonah = Invoke-ImageCli submit --provider openai --model $Model --prompt $JonahPrompt --quality low --output-format png --wait --wait-timeout 180
$JonahPath = (Invoke-ImageCli download $Jonah.outputs[0].asset_id).download
$JonahRef = Invoke-ImageCli upload $JonahPath
$Shared = Invoke-ImageCli submit --provider openai --model $Model --scenario coffee-shop-together --mode image_to_image --reference $MiraRef.asset_id --reference $JonahRef.asset_id --reference-authorization fictional --width 1536 --height 1024 --quality low --wait --wait-timeout 180
Invoke-ImageCli download $Shared.outputs[0].asset_id
```

Poll, inspect and export the shared image's generation record without another generation call.

```powershell
Invoke-ImageCli status $Shared.job.job_id
$Run = Invoke-ImageCli result $Shared.job.job_id
$Run.metadata.provider_metrics
Invoke-ImageCli export $Shared.job.job_id "coffee-shop-$($Shared.job.job_id).json"
```

### Same API in Windows PowerShell

The following submits one new paid job. Use the previously uploaded fictional reference IDs,
or upload local fictional images as raw bytes with `POST /references` first.

```powershell
$Base = 'http://127.0.0.1:8000/api/v1/playground/images'
Invoke-RestMethod -Uri "$Base/providers/openai/models"
$ApiRef = Invoke-RestMethod -Uri "$Base/references" -Method Post -ContentType 'image/png' -InFile $MiraPath
$Body = @{
    provider = 'openai'
    model = 'gpt-image-2.6-flare'
    prompt = 'Mira Solis, a fictional 32-year-old adult from the reference, poses in a quiet greenhouse in soft daylight. Keep her facial features and hair consistent with the reference.'
    mode = 'image_to_image'
    reference_asset_ids = @($ApiRef.asset_id)
    reference_authorization = 'fictional'
    settings = @{ width = 1024; height = 1024; quality = 'low'; output_format = 'png' }
} | ConvertTo-Json -Depth 5
$Job = Invoke-RestMethod -Uri "$Base/jobs" -Method Post -ContentType 'application/json' -Body $Body
do {
    Start-Sleep -Milliseconds 500
    $Status = Invoke-RestMethod -Uri "$Base/jobs/$($Job.job_id)"
} while ($Status.state -in 'queued', 'running')
$ApiRun = Invoke-RestMethod -Uri "$Base/jobs/$($Job.job_id)/result"
if ($ApiRun.job.state -ne 'succeeded') { throw ($ApiRun.job.error | ConvertTo-Json -Depth 5) }
$AssetId = $ApiRun.outputs[0].asset_id
Invoke-WebRequest -UseBasicParsing -Uri "$Base/assets/$AssetId" -OutFile ".\outputs\$AssetId.png"
Invoke-ImageCli export $Job.job_id "greenhouse-api-$($Job.job_id).json"
```

For text-to-image over HTTP, submit `provider`, `model`, `prompt` and `settings` to the same
`POST /jobs` endpoint. Omit the reference fields and use the default `text_to_image` mode.

## Reference privacy and job behavior

OpenAI receives the prompt and the normalized bytes of each selected reference. Local upload
strips embedded metadata and Chatterbox resolves reference asset IDs internally. The adapter
accepts no caller-provided file paths, URLs or OpenAI Files identifiers. For each cloud edit,
developers must supply `fictional` for rights-cleared fictional imagery or explicitly supply
`authorized_personal` after obtaining applicable permission to transmit real photographs.
This is an attestation on a trusted loopback development service. Chatterbox does not infer
whether an image is fictional, identify anyone in it, or verify consent. All initial live
experiments use non-explicit fictional adults. Local deletion removes the local asset and does
not control upstream retention. [OpenAI API data controls](https://developers.openai.com/api/docs/guides/your-data)

OpenAI jobs have `progress: null`. Cancelling a running job closes the local HTTP operation
and discards outputs, including an already-written batch when local rollback is needed.
OpenAI inference may continue and may incur charges after local cancellation or timeout.
Chatterbox sends no automatic retry or provider fallback. Check the terminal record, upstream
request ID when available, and project usage before manually resubmitting an ambiguous job.
Normalized errors distinguish credential, access, rate, quota, moderation, input, network,
timeout, response and image failures. Raw error bodies and credentials are excluded from
errors, logs and exports. Exports contain prompts and reference provenance and remain local.

## Usage and estimated costs

The exported record includes resolved model/settings, ordered reference IDs and hashes, job
result, output count and each output's measured dimensions, plus queue, generation and total
wall time. `metadata.provider_metrics` carries the upstream request ID, HTTP duration,
reported format, dimensions and quality when available, and the reported input/output token
breakdown and total. An HTTP duration measures the round trip, including response transfer.
It is distinct from provider inference time and the complete job time.

The two models share standard list rates as verified December 10, 2026. They cost $5 per
million text input tokens, $8 per million image input tokens and $30 per million image output
tokens. Published cached input rates are $1.25 and $2 per million text and image input tokens
respectively. The direct Image API estimate always applies standard uncached rates and excludes
discounts, taxes and project adjustments. Equal token rates can still yield different prices per
image. `estimated_cost_usd` requires a sufficient, consistent usage breakdown and stays `null`
when usage or pricing is unavailable. Actual billed cost comes from OpenAI billing. [Platform pricing](https://platform.openai.com/pricing/) · [Readable API pricing table](https://developers.openai.com/api/docs/pricing)

The December 10, 2026 financial planning snapshot records per-image calculations, monthly cost
scenarios and a proposed testing budget. [Image generation costs](IMAGE_GENERATION_COSTS.md)

## Live verification procedure

After owner approval, confirm model access in discovery is initially unverified. Submit a single
low-quality portrait with one output and capture the request ID, timings, returned usage and
image. Review the output and billing before authorizing a one-reference edit, followed by a
two-reference edit. Repeat the smoke sequence for the other model only within the agreed budget.
Record restrictions or unavailable fields as observed. Phase 3C uses the
[versioned character scenarios and manual scoring rubric](IMAGE_EVALUATION.md).
