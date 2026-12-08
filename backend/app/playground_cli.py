"""Developer CLI for model exploration without running a FastAPI server."""

import argparse
import asyncio
import json
import sys
from contextlib import aclosing
from pathlib import Path

from anyio import to_thread
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError
from app.schemas.llm import (
    ChatMessage,
    ChatRequest,
    CompareRequest,
    EvaluationScenario,
    ExecutionResult,
    GenerationOption,
    GenerationSettings,
)
from app.services.chat.benchmark import compare_models
from app.services.chat.engine import ChatEngine, ChatInputError, build_engine
from app.services.chat.evaluation import load_scenarios
from app.services.chat.streaming import ChatStream


def _target(value: str) -> dict[str, str | None]:
    provider, separator, model = value.partition("=")
    if separator:
        return {"provider": provider, "model": model}
    return {"provider": None, "model": value}


def _experiment_options(parser: argparse.ArgumentParser) -> None:
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--scenario", help="Versioned evaluation scenario ID")
    source.add_argument("--system-prompt", help="System prompt for a custom conversation")
    integer_options = {
        GenerationOption.TOP_K,
        GenerationOption.MAX_OUTPUT_TOKENS,
        GenerationOption.CONTEXT_WINDOW,
        GenerationOption.SEED,
    }
    for option in GenerationOption:
        parser.add_argument(
            "--" + option.replace("_", "-"),
            type=int if option in integer_options else float,
        )
    parser.add_argument("--export", type=_export_name, metavar="NAME.json", help="Save a JSON run")


def _export_name(value: str) -> str:
    if Path(value).name != value or "/" in value or "\\" in value or ":" in value:
        raise argparse.ArgumentTypeError("provide a filename without a path")
    if not Path(value).stem or Path(value).suffix.lower() != ".json":
        raise argparse.ArgumentTypeError("provide a filename with a .json extension")
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("providers", help="List providers and supported settings")
    models = commands.add_parser("models", help="List models")
    models.add_argument("--provider")
    commands.add_parser("scenarios", help="List manual evaluation scenarios")
    chat = commands.add_parser("chat", help="Start an interactive streamed conversation")
    chat.add_argument("--provider")
    chat.add_argument("--model")
    _experiment_options(chat)
    compare = commands.add_parser("compare", help="Compare at least two targets sequentially")
    compare.add_argument(
        "--target", action="append", type=_target, required=True, metavar="[PROVIDER=]MODEL"
    )
    compare.add_argument("--prompt", help="User message for a custom comparison")
    _experiment_options(compare)
    return parser


def _choose_scenario(scenario_id: str | None) -> EvaluationScenario | None:
    if scenario_id is None:
        return None
    for scenario in load_scenarios():
        if scenario.id == scenario_id:
            return scenario
    raise ChatInputError("Unknown scenario ID. Use the scenarios command to list IDs.")


def _show_metrics(result: ExecutionResult) -> None:
    measured = result.measured
    reported = result.reported
    print(f"  Finish reason: {result.finish_reason or 'n/a'}")
    print("  Measured")
    for label, value in (
        ("Total latency (ms)", measured.total_latency_ms),
        ("Time to first content token (ms)", measured.time_to_first_content_token_ms),
    ):
        print(f"    {label}: {value:.3f}" if value is not None else f"    {label}: n/a")
    print("  Provider metrics")
    for label, value in (
        ("Prompt tokens", reported.prompt_tokens),
        ("Generated tokens", reported.generated_tokens),
        ("Tokens/second", reported.tokens_per_second),
        ("Model loading (ms)", reported.model_loading_ms),
        ("Prompt evaluation (ms)", reported.prompt_evaluation_ms),
        ("Generation (ms)", reported.generation_ms),
        ("Total duration (ms)", reported.total_duration_ms),
    ):
        display = f"{value:.3f}" if isinstance(value, float) else value
        print(f"    {label}: {display if value is not None else 'n/a'}")


async def _interactive(
    engine: ChatEngine,
    args: argparse.Namespace,
    settings: GenerationSettings,
    scenario: EvaluationScenario | None,
) -> dict[str, object]:
    messages = [message.model_dump() for message in scenario.messages] if scenario else []
    system_prompt = scenario.system_prompt if scenario else args.system_prompt
    turns: list[ExecutionResult] = []
    use_existing_turn = scenario is not None
    print("Enter :quit to finish.")
    if scenario:
        print(f"{scenario.title} (v{scenario.version})")
        for criterion in scenario.criteria:
            print(f"  - {criterion}")
        for message in scenario.messages:
            print(f"{message.role}: {message.content}")

    while True:
        if not use_existing_turn:
            try:
                user_input = await to_thread.run_sync(input, "You: ", abandon_on_cancel=True)
            except EOFError:
                break
            if user_input.strip() == ":quit":
                break
            if not user_input.strip():
                continue
            messages.append({"role": "user", "content": user_input})
        use_existing_turn = False
        request = ChatRequest.model_validate(
            {
                "provider": args.provider,
                "model": args.model,
                "system_prompt": system_prompt,
                "messages": messages,
                "settings": settings,
            }
        )
        chat = engine.prepare(request, settings, request.provider, request.model)
        run = ChatStream(chat)
        print(f"{chat.provider.info.id}/{chat.request.model}: ", end="", flush=True)
        try:
            async with aclosing(run.deltas()) as deltas:
                async for content in deltas:
                    print(content, end="", flush=True)
        finally:
            print()
        result = run.result()
        _show_metrics(result)
        turns.append(result)
        if result.content and result.content.strip():
            messages.append({"role": "assistant", "content": result.content})

    return {
        "system_prompt": system_prompt,
        "messages": messages,
        "settings": settings.options(),
        "turns": [turn.model_dump(mode="json") for turn in turns],
    }


async def _compare(
    engine: ChatEngine,
    args: argparse.Namespace,
    settings: GenerationSettings,
    scenario: EvaluationScenario | None,
) -> dict[str, object]:
    if bool(scenario) == (args.prompt is not None):
        raise ChatInputError("Choose exactly one of --scenario or --prompt for comparison.")
    system_prompt = scenario.system_prompt if scenario else args.system_prompt
    messages = scenario.messages if scenario else [ChatMessage(role="user", content=args.prompt)]
    request = CompareRequest.model_validate(
        {
            "targets": args.target,
            "messages": messages,
            "system_prompt": system_prompt,
            "settings": settings,
        }
    )
    comparison = await compare_models(engine, request)
    for result in comparison.results:
        print(f"{result.provider}/{result.model}")
        if result.content is not None:
            print(result.content)
        if result.error:
            error = result.error.error
            print(f"  Error ({error.code}): {error.message}")
        _show_metrics(result)
    return {"request": request.model_dump(mode="json"), **comparison.model_dump(mode="json")}


async def _run(args: argparse.Namespace) -> None:
    engine = build_engine(Settings())
    if args.command == "providers":
        for provider in engine.list_providers():
            options = ", ".join(provider.generation_options)
            print(f"{provider.id}: {provider.description} Settings: {options}")
        return
    if args.command == "models":
        for model in await engine.list_models(args.provider or engine.default_provider):
            print(model.id)
        return
    if args.command == "scenarios":
        for scenario in load_scenarios():
            print(f"{scenario.id} (v{scenario.version}): {scenario.title}")
        return

    scenario = _choose_scenario(args.scenario)
    settings = GenerationSettings.model_validate(
        {
            option: value
            for option in GenerationOption
            if (value := getattr(args, option)) is not None
        }
    )
    run = _interactive if args.command == "chat" else _compare
    result = await run(engine, args, settings, scenario)
    if args.export:
        directory = Path("evaluation-results")
        path = directory / args.export
        data = json.dumps(
            {
                "command": args.command,
                "scenario": scenario.model_dump() if scenario else None,
                **result,
            },
            ensure_ascii=False,
            indent=2,
        )

        def save() -> None:
            directory.mkdir(exist_ok=True)
            with path.open("x", encoding="utf-8") as export:
                export.write(data + "\n")

        await to_thread.run_sync(save)
        print(f"Saved {path}")


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        asyncio.run(_run(args))
    except AppError as exc:
        print(f"{exc.code}: {exc.message}", file=sys.stderr)
        if exc.details:
            print(json.dumps(exc.details), file=sys.stderr)
        return 1
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_context=False, include_url=False):
            location = ".".join(str(part) for part in error["loc"])
            print(f"{location}: {error['msg']}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Could not access the export file: {exc.strerror}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
