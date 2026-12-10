# Image playground

Use the development API and CLI to exercise the image generation pipeline with labeled
synthetic artifacts or the opt-in OpenAI adapter. The image API requires its own opt-in and is
absent in production. [OpenAI configuration and PowerShell examples](OPENAI_IMAGE_PROVIDER.md)
Run a single local server bound to loopback. Job and asset IDs belong to that server and its
local storage. See [lifecycle and storage](IMAGE_ENGINE.md#job-lifecycle-and-records).

## Start the server in Windows PowerShell

From the repository root, in a Python 3.12 environment with the backend installed:

```powershell
Set-Location backend
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
$env:CHATTERBOX_ENVIRONMENT = 'development'
$env:CHATTERBOX_IMAGE_PLAYGROUND_ENABLED = 'true'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Create the virtual environment first using `py -3.12 -m venv .venv` if needed. Start the CLI from a
second PowerShell terminal in `backend/` with the same virtual environment activated. The API
has examples at [local Swagger UI](http://127.0.0.1:8000/docs).

```powershell
python -m app.image_playground_cli providers
python -m app.image_playground_cli capabilities --provider fake
python -m app.image_playground_cli scenarios
$Job = (python -m app.image_playground_cli submit --scenario canonical-portrait --seed 42 --width 512 --height 512 | Out-String) | ConvertFrom-Json
python -m app.image_playground_cli status $Job.job_id
python -m app.image_playground_cli wait $Job.job_id
python -m app.image_playground_cli result $Job.job_id
$Run = (python -m app.image_playground_cli result $Job.job_id | Out-String) | ConvertFrom-Json
python -m app.image_playground_cli download $Run.outputs[0].asset_id
$ExportName = "mira-$($Job.job_id).json"
python -m app.image_playground_cli export $Job.job_id $ExportName
python -m app.image_playground_cli submit --prompt 'A fictional adult in daylight.' --wait
python -m app.image_playground_cli cancel $Job.job_id
```

`--port` goes before the command if Uvicorn uses a different port. CLI output is JSON.
`wait` and `submit --wait` return the terminal record and exit nonzero on failed and cancelled jobs.
A CLI wait timeout leaves the job on the server. `export` writes a new file in the Git-ignored
`evaluation-results/` directory with prompts and all available generation metadata.
`download` saves a validated image to `outputs/` with the asset ID and its detected extension.
The locally bundled `scenarios` command works without a server. Discovery and job commands
operate on the same server API.

To upload a local fictional reference, put a rights-cleared PNG in the ignored `outputs/`
directory and pass its path. The synthetic adapter accepts generation requests without
references. Upload, download and deletion can be exercised independently.

```powershell
$Reference = (python -m app.image_playground_cli upload .\outputs\fictional-reference.png | Out-String) | ConvertFrom-Json
$Reference.asset_id
```

## REST contract

All paths below are relative to `/api/v1/playground/images`.

| Method | Path | Response |
|---|---|---|
| GET | `/providers` | **200** Registered providers and capabilities |
| GET | `/providers/{provider}/models` | **200** Models, versions and target capabilities |
| POST | `/jobs` | **202** Queued status, unique job ID and status URL in `Location` |
| GET | `/jobs/{job_id}` | **200** Current state, timestamps, latest progress and any terminal error |
| GET | `/jobs/{job_id}/result` | **200** Terminal record and metadata, including on failure/cancellation, or **409** while pending |
| POST | `/jobs/{job_id}/cancel` | **200** Current status after requesting cancellation |
| POST | `/references` | **201** Stored reference metadata and asset URL in `Location` |
| GET | `/assets/{asset_id}` | **200** Validated raster bytes and detected content type |
| DELETE | `/assets/{asset_id}` | **204** Asset removed |

Jobs transition from `queued` to `running`, then to `succeeded`, `failed`, or `cancelled`.
Queued jobs can go directly to `cancelled`. Poll status for the latest optional progress event.
The `X-Request-ID` response header uses the caller's canonical UUIDv4 if provided, or a new
server UUIDv4. The job retains the original submission's `request_id`. Playground responses
carry `Cache-Control: no-store`. Assets additionally carry `X-Content-Type-Options: nosniff`
and `X-Chatterbox-Synthetic` indicating generation provenance.

HTTP errors use the standard `{"error":{"code":"…","message":"…","details":null}}` envelope.
Terminal job errors use that envelope in `job.error`. Typical failures include **404** for
missing targets/IDs, **413** for oversized uploads, **415** for incompatible request content
types, **422** for invalid raster or unsupported settings, **429** for a full queue,
**503** when shutting down, and **507** if storage quota prevents an upload. Storage failures
during generation appear on the terminal job record. **404** after deleting or expiring an
asset does not change the job's historical output list.

### Example requests

```powershell
$Base = 'http://127.0.0.1:8000/api/v1/playground/images'
$Body = @{
    provider = 'fake'
    model = 'fake-pattern'
    prompt = 'A portrait of a fictional 32-year-old botanist in soft window light.'
    character_label = 'mira-solis'
    settings = @{width = 512; height = 512; seed = 42; image_count = 1}
} | ConvertTo-Json -Depth 5
$Job = Invoke-RestMethod -Method Post -Uri "$Base/jobs" -ContentType 'application/json' -Body $Body
Invoke-RestMethod -Uri "$Base/jobs/$($Job.job_id)"
$Run = (python -m app.image_playground_cli wait $Job.job_id | Out-String) | ConvertFrom-Json
$Asset = $Run.outputs[0].asset_id
New-Item -ItemType Directory -Force .\outputs | Out-Null
Invoke-WebRequest -UseBasicParsing -Uri "$Base/assets/$Asset" -OutFile .\outputs\synthetic-image.png
$Ref = Invoke-RestMethod -Method Post -Uri "$Base/references" -ContentType 'image/png' -InFile .\outputs\synthetic-image.png
Invoke-RestMethod -Method Delete -Uri "$Base/assets/$($Ref.asset_id)"
Invoke-RestMethod -Method Delete -Uri "$Base/assets/$Asset"
```

Send reference uploads as raw bytes using `image/png`, `image/jpeg`, `image/webp` or
`application/octet-stream`. The image decoder determines the actual format.

### Generation inputs

- `prompt` is required. Prompts are trimmed and limited to 4,000 characters each. Optional
  fields include `provider`, `model`, `negative_prompt`, `mode`, `character_label`,
  `evaluation_scenario` and up to four unique `reference_asset_ids`.
- `settings` accepts `width` and `height` from 128 to 4096 pixels, `image_count` from 1 to 8,
  `seed` from 0 to 4,294,967,295, `inference_steps` from 1 to 150, and `guidance_scale`
  from 0 to 30. The application cap defaults to 2048 pixels per axis and four images per job.
  The fake default is 512 × 512, clamped by the dimension cap, with one image and seed zero
  when omitted. Provider and model discovery report adapter limits.
- `fake-pattern` accepts text input, dimensions, seed and image count. Use `fake-error` to
  verify the failure path.
- `openai` accepts `quality`, `output_format` and `size: "auto"` in settings. To specify a fixed
  size, omit `size` and provide `width` and `height`. Provider and model discovery describe
  the implemented constraints and return `access_verified` for each configured model.
  `input_fidelity`, seeds, separate negative prompts, inference steps and guidance scale are
  unsupported on the Phase 3B models. OpenAI job progress is `null`.
- References route to the edit endpoint in supplied order. Each OpenAI edit requires
  `reference_authorization: "fictional"` or explicit developer authorization for personal
  photographs. The CLI takes repeated `--reference` values and `--reference-authorization`.
  The prompt and reference bytes are transmitted externally on submission. Review [reference
  privacy and job behavior](OPENAI_IMAGE_PROVIDER.md#reference-privacy-and-job-behavior).

See the [configuration defaults](../backend/.env.example) for uploads, storage quotas, queue
limits, job timeout and retention. In-memory jobs are scoped to the running process. Asset bytes
on disk can outlive the process and follow the [storage cleanup policy](IMAGE_ENGINE.md#local-storage-and-privacy).
