"""Manage image jobs on a running local Chatterbox image playground."""

import argparse
import json
import sys
from pathlib import Path
from time import monotonic, sleep
from typing import get_args

import httpx
from pydantic import TypeAdapter, ValidationError

from app.core.exceptions import AppError
from app.schemas.images import (
    AssetId,
    ImageFormat,
    ImageQuality,
    InputFidelity,
    JobState,
    ReferenceAuthorization,
)
from app.services.images.evaluation import load_fixture

ASSET_ID = TypeAdapter(AssetId)
IMAGE_SUFFIXES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


class CommandError(Exception):
    pass


def _identifier(value: str) -> str:
    try:
        return ASSET_ID.validate_python(value)
    except ValidationError:
        raise argparse.ArgumentTypeError("provide a valid image job or asset ID") from None


def _port(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def _wait_seconds(value: str) -> float:
    seconds = float(value)
    if not 0 < seconds <= 3600:
        raise argparse.ArgumentTypeError("wait timeout must be between 0 and 3600 seconds")
    return seconds


def _export_name(value: str) -> str:
    path = Path(value)
    if (
        path.suffix.lower() != ".json"
        or path.is_reserved()
        or not all(
            character.isascii() and (character.isalnum() or character in "._-")
            for character in value
        )
    ):
        raise argparse.ArgumentTypeError("provide a JSON filename using letters, digits, ._-")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=_port, default=8000, help="Loopback API port")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("providers", help="List registered image providers")
    capabilities = commands.add_parser("capabilities", help="List provider or model capabilities")
    capabilities.add_argument("--provider")
    commands.add_parser("scenarios", help="List versioned fictional adult evaluation scenarios")
    submit = commands.add_parser("submit", help="Submit a generation job")
    source = submit.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt")
    source.add_argument("--scenario")
    submit.add_argument("--provider")
    submit.add_argument("--model")
    submit.add_argument("--mode", choices=["text_to_image", "image_to_image"])
    submit.add_argument("--negative-prompt")
    submit.add_argument("--character-label")
    submit.add_argument("--reference", action="append", default=[])
    submit.add_argument("--reference-authorization", choices=get_args(ReferenceAuthorization))
    for option in ("width", "height", "seed", "inference-steps", "image-count"):
        submit.add_argument("--" + option, type=int)
    submit.add_argument("--guidance-scale", type=float)
    submit.add_argument("--size", choices=["auto"])
    submit.add_argument("--quality", choices=get_args(ImageQuality))
    submit.add_argument("--output-format", choices=get_args(ImageFormat))
    submit.add_argument("--input-fidelity", choices=get_args(InputFidelity))
    submit.add_argument("--wait", action="store_true")
    submit.add_argument("--wait-timeout", type=_wait_seconds, default=120.0)
    for name in ("status", "wait", "result", "cancel", "export"):
        command = commands.add_parser(name)
        command.add_argument("job", type=_identifier)
        if name == "wait":
            command.add_argument("--wait-timeout", type=_wait_seconds, default=120.0)
        if name == "export":
            command.add_argument("filename", type=_export_name)
    upload = commands.add_parser("upload", help="Upload a local reference image")
    upload.add_argument("path", type=Path)
    download = commands.add_parser("download", help="Download an image to the outputs directory")
    download.add_argument("asset", type=_identifier)
    return parser


def _request(client: httpx.Client, method: str, path: str, **kwargs: object) -> httpx.Response:
    response = client.request(method, path, **kwargs)
    if not response.is_success:
        try:
            error = response.json()["error"]
            message = f"{error['code']}: {error['message']}"
        except (ValueError, KeyError, TypeError):
            message = f"Image playground returned HTTP {response.status_code}."
        request_id = response.headers.get("X-Request-ID")
        raise CommandError(f"{message} (request {request_id})" if request_id else message)
    return response


def _wait(client: httpx.Client, job: str, timeout: float) -> dict[str, object]:
    deadline = monotonic() + timeout
    while True:
        status = _request(client, "GET", f"jobs/{job}").json()
        if status["state"] in (JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED):
            return _request(client, "GET", f"jobs/{job}/result").json()
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise CommandError(f"Timed out waiting for image job {job}. The job can still run.")
        sleep(min(0.2, remaining))


def _submit_payload(args: argparse.Namespace) -> dict[str, object]:
    payload = (
        load_fixture().request_fields(args.scenario) if args.scenario else {"prompt": args.prompt}
    )
    for field in (
        "provider",
        "model",
        "mode",
        "negative_prompt",
        "character_label",
        "reference_authorization",
    ):
        if (value := getattr(args, field)) is not None:
            payload[field] = value
    payload["reference_asset_ids"] = args.reference
    payload["settings"] = {
        field: value
        for field in (
            "width",
            "height",
            "seed",
            "inference_steps",
            "guidance_scale",
            "image_count",
            "size",
            "quality",
            "output_format",
            "input_fidelity",
        )
        if (value := getattr(args, field)) is not None
    }
    return payload


def _run(client: httpx.Client, args: argparse.Namespace) -> object:
    match args.command:
        case "providers" | "capabilities":
            provider = getattr(args, "provider", None)
            if provider is not None and (
                not provider
                or not all(char.isascii() and (char.isalnum() or char in "-_") for char in provider)
            ):
                raise CommandError("Provide a valid image provider ID.")
            path = f"providers/{provider}/models" if provider else "providers"
            return _request(client, "GET", path).json()
        case "submit":
            queued = _request(client, "POST", "jobs", json=_submit_payload(args)).json()
            return _wait(client, queued["job_id"], args.wait_timeout) if args.wait else queued
        case "upload":
            with args.path.open("rb") as upload:
                return _request(
                    client,
                    "POST",
                    "references",
                    content=iter(lambda: upload.read(65536), b""),
                    headers={"Content-Type": "application/octet-stream"},
                ).json()
        case "wait":
            return _wait(client, args.job, args.wait_timeout)
        case "download":
            response = _request(client, "GET", f"assets/{args.asset}")
            suffix = IMAGE_SUFFIXES.get(response.headers.get("Content-Type", ""))
            if suffix is None:
                raise CommandError("The image playground returned an unsupported media type.")
            directory = Path("outputs")
            directory.mkdir(exist_ok=True)
            path = directory / f"{args.asset}.{suffix}"
            with path.open("xb") as output:
                output.write(response.content)
            return {"download": str(path)}
        case "status":
            return _request(client, "GET", f"jobs/{args.job}").json()
        case "cancel":
            return _request(client, "POST", f"jobs/{args.job}/cancel").json()
        case "result" | "export":
            result = _request(client, "GET", f"jobs/{args.job}/result").json()
            if args.command == "result":
                return result
            directory = Path("evaluation-results")
            directory.mkdir(exist_ok=True)
            path = directory / args.filename
            with path.open("x", encoding="utf-8") as output:
                json.dump(result, output, ensure_ascii=False, indent=2)
                output.write("\n")
            return {"export": str(path)}
        case _:
            raise CommandError("Unknown image CLI command.")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "scenarios":
            result = load_fixture().model_dump(mode="json")
        else:
            base_url = f"http://127.0.0.1:{args.port}/api/v1/playground/images/"
            with httpx.Client(base_url=base_url, timeout=10, trust_env=False) as client:
                result = _run(client, args)
        print(json.dumps(result, indent=2))
        if args.command == "wait" or (args.command == "submit" and args.wait):
            return int(result["job"]["state"] != JobState.SUCCEEDED)
    except (AppError, CommandError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except httpx.RequestError:
        print("Could not reach the local image playground.", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"Could not access a local file: {exc.strerror}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
