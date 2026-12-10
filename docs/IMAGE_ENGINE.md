# Character image engine

The independent development image pipeline supports visibly labeled synthetic test patterns and
an opt-in cloud adapter for the OpenAI Image API. The pipeline and application start without
an image service, database, GPU or cloud credentials. OpenAI access and character consistency
remain pending live validation. [Playground API and CLI](IMAGE_PLAYGROUND.md) · [OpenAI provider](OPENAI_IMAGE_PROVIDER.md) · [Evaluation fixtures](IMAGE_EVALUATION.md)

## Responsibilities

| Component | Responsibility |
|---|---|
| `app/api/v1/endpoints/image_playground.py` | Development endpoints, HTTP responses and request IDs |
| `app/schemas/images.py` | Validated requests, capabilities, job status, media and evaluation records |
| `app/providers/image/` | Async adapter contract, registry, synthetic and OpenAI adapters, OpenAI pricing |
| `app/services/images/engine.py` | Provider/model selection, capabilities, reference snapshots and normalized requests |
| `app/services/images/jobs.py` | FIFO scheduling, timeouts, progress, cancellation and shutdown |
| `app/services/images/storage.py` | Verified raster bytes, per-asset metadata, quotas and cleanup |
| `app/services/images/benchmark.py` | Wall-clock timing from monotonic process timestamps |
| `app/services/images/evaluation.py` | Versioned fictional adult scenarios and manual review validation |

Provider and model discovery describe implemented options. The engine also enforces deployment
limits, model dimension increments, pixel bounds and aspect ratio where applicable.
Unknown targets and explicitly supplied unsupported
options produce errors. Adapter requests carry reference bytes and content hashes when
conditioning is supported. Server job IDs, asset storage and lifecycle stay in Chatterbox.
Adapters must return normalized metadata and use safe error messages. Selecting a provider
commits the job to that provider for its lifetime.

`fake-pattern` v1 derives each PNG from the normalized prompt, size, effective seed and batch
index. An omitted seed resolves to zero. Job and asset identifiers and timestamps have no effect
on pixels. Compare artifact hashes within the same adapter and codec version. The visible
synthetic label, model/workflow versions and provenance travel with the artifact. The
`fake-error` variant deliberately fails after its first progress update. The simulated delay
applies per job, with control returned to the event loop between updates.

## Job lifecycle and records

The opted-in process owns one FIFO queue. The default is one active job, eight waiting jobs
and 128 retained terminal records. Queued jobs free their waiting slot as soon as they are
cancelled. Running cancellation is cooperative. The caller can see a running job with
`cancellation_requested: true` while the adapter unwinds or storage completes. A cancellation
accepted before terminal success discards the outputs and rolls back a batch that reached
storage. A rollback I/O failure surfaces as a failed job. Requests to cancel a terminal job
return its existing status.

The job timeout starts at dispatch and covers reference loading and the provider call. Storage
can finish or roll back after that stage. On shutdown the service stops accepting submissions,
cancels pending work and waits for in-flight cleanup. Providers that lack upstream cancellation
may require waiting for their result or timeout. Each job is an independent submission and
failures are retained for inspection. There is no automatic retry.

OpenAI jobs report indeterminate progress. Cancelling such a job interrupts local HTTP work
and can leave inference running upstream. A submitted request may still incur charges after
cancellation or timeout. Cancelling a queued job prevents dispatch.

Job records live in memory and are lost on restart. Terminal records are evicted oldest-finished
first once the configured count is exceeded. Use a single development worker with exclusive
ownership of its media directory. Multi-worker deployments require shared job and asset
ownership, durable state and production access controls.

Generation records include the resolved target, input prompts/settings, requested and effective
seed, reference IDs and normalized hashes, timestamps, output IDs and errors. Model and workflow
versions and reported performance metrics are nullable. Measured generation covers reference
loading and the provider call. Total elapsed time includes the queue and output persistence or
rollback. An unstarted job has a null generation duration. This data supports replay when the
provider implements the required parameters and the referenced assets are still available.
OpenAI records also include resolved quality, output dimensions, provider request ID, HTTP
duration, available usage and any standard-rate cost estimate. These fields are nullable.

## Local storage and privacy

Set `CHATTERBOX_IMAGE_MEDIA_DIR` to a dedicated private directory outside tracked source
directories. From `backend/`, the default is the Git-ignored `backend/media/image-playground/`.
Each asset uses a server-generated UUID, exclusive creation, a raster file and a small JSON
manifest. The response contains the UUID and media metadata. Uploads are capped as the server
reads the body. The server restricts decoding to PNG, JPEG and WebP, checks dimensions, verifies
and loads a single frame, applies EXIF orientation, and re-encodes pixels with embedded metadata
and trailing content removed. JPEG is re-encoded as JPEG. Pillow provides the raster codecs.
The store checks the WebP canvas before opening it because the decoder allocates it on open.
[Pillow image handling](https://pillow.readthedocs.io/en/stable/reference/Image.html) ·
[WebP image format](https://www.rfc-editor.org/rfc/rfc9649.html)

The store serializes reads, writes and deletions. It validates IDs and checks file types, including
rejecting links and Windows reparse points. It verifies the image's stored length and SHA-256
before serving bytes. Byte and count quotas apply across references and outputs and include the
managed manifests. Quota exhaustion rejects new writes without evicting unexpired assets.
Use a single process and keep unrelated files and local writers out of the storage directory.

Media persists across app restarts until deletion or expiry. Expiry defaults to 24 hours and
runs at startup and on media operations, so an idle process can retain files longer. Set the
retention hours to zero to use manual deletion. Cleanup removes recognized asset directories
with expected files and leaves unfamiliar filesystem entries alone. Job eviction and restart
leave media to its separate policy. Manual deletion or expiry can leave an ID in a historical
job record. If a queued job loses a reference before it can load it, it fails. An in-flight
provider may already hold the reference in memory. CLI exports are under the caller's
`evaluation-results/` directory and follow the caller's own deletion policy.

Bind the opted-in server to loopback and use fictional adult imagery. Server logs and normalized
adapter errors exclude prompts and reference bytes. Production work still requires account-level
authorization and asset isolation, age assurance, consent and provenance for references,
moderation of inputs and outputs, an abuse response policy, and deletion/export of account data
and derived media. Cloud transfers also need provider retention and consent review.

## Cloud and local providers

OpenAI is the first cloud provider. ComfyUI is approved for a future local integration. The
owner's Lenovo Legion 7A GPU, VRAM, RAM and runtime support need verification before configuring
the local runtime. Other workflows below are research candidates. [ADR-012](DECISIONS.md#adr-012-hybrid-image-providers)

| Candidate | Integration to evaluate |
|---|---|
| ComfyUI | Use an HTTP adapter to submit an operator-owned versioned workflow, map its prompt ID to execution and polling, fetch output bytes, and validate per-job interruption semantics. [Server API routes](https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx) |
| Hugging Face Diffusers | Run the pipeline behind a separate service so the FastAPI backend can keep its lightweight HTTP adapter. Verify pipeline-specific settings, device support, model revisions and resource use. [Diffusers adapters](https://huggingface.co/docs/diffusers/main/using-diffusers/loading_adapters) |
| OpenAI Image API | Direct HTTPX integration for generation and reference edits. Live access, limits, retention and quality depend on the project and model. [Adapter guide](OPENAI_IMAGE_PROVIDER.md) |
| Reference conditioning and identity | Compare a canonical portrait reference, multiple references and an identity-conditioned workflow across the same fictional adult scenarios. Record model and workflow revisions, ordered reference hashes and effective settings. [IP-Adapter documentation](https://huggingface.co/docs/diffusers/using-diffusers/ip_adapter) |
| LoRA and ControlNet | Evaluate LoRA as a versioned adapter candidate and ControlNet as a structural control for pose or composition. Treat identity preservation as a separate outcome to measure. [LoRA and adapter loading](https://huggingface.co/docs/diffusers/main/using-diffusers/loading_adapters), [ControlNet](https://huggingface.co/docs/diffusers/api/pipelines/controlnet) |

Any real adapter needs provider-specific validation, truthful discovery, bounded HTTP requests,
normalized failures, cancellation tests or documented limitations, safe output retrieval and
fixture coverage. Admit capabilities after verifying them with the candidate target. Record
unavailable seed, latency, resource or workflow data as null. Compare real outputs manually
against the [evaluation rubric](IMAGE_EVALUATION.md) before selecting a provider or workflow.
