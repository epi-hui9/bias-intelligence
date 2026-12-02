"""Command line for the scoring engine. Run from the repo root.

    python -m src.scoring init-db                   # create the log and rankings tables
    python -m src.scoring import-materials          # copy the questions, rubric and examples files into SQL
    python -m src.scoring check                     # check the materials line up, without calling a model
    python -m src.scoring run                       # ask, judge, score, then write the ranking
    python -m src.scoring run --llm azure           # the same with real models (default: LLM_MODE)
    python -m src.scoring combine --run-ids 5,6     # rank the models of finished runs together, as a new run
    python -m src.scoring run --run-id 3            # finish a stopped run
    python -m src.scoring rejudge --run-id 3        # judge every answer again with the current rubric
    python -m src.scoring merge --run-id 3          # re-merge saved judgements with the current MERGE_METHOD
    python -m src.scoring show --run-id 3
    python -m src.scoring export --run-id 3         # write the run to exports/azure_run_3.xlsx

`run`, `rejudge` and `merge` end by writing the ranking to the rankings table,
which GET /api/rank_db reads. On your computer, add --debug to run, rejudge,
merge, show or export:

    python -m src.scoring run --limit-questions 3 --debug

A --debug command keeps its working log in exports/raw/ (CSV, appended as the
run goes) and writes exports/run_<id>.xlsx to read: the ranking, answers,
judgements, labels, scores and settings. It never writes to the database. It also writes a log
file, src/logs/<date>.log, with every prompt sent to a model and its response;
files older than 7 days are deleted. Online, no log file is written. Without --debug, a command that writes the log runs only on Azure.
Either way, the questions, rubric and examples are read from SQL.

Settings live in src/scoring/config.py.
"""

import argparse
import os
import sys
from collections import Counter
from dataclasses import replace
from pathlib import Path

from src.config import DATABASE_URL
from src.llm.azure_openai_client import openai_client
from src.scoring import debug_log
from src.scoring.config import ScoringConfig
from src.scoring.debug_log import logger
from src.scoring.loaders import import_from_disk, load_materials
from src.scoring.mock_llm import mock_complete
from src.scoring.runner import ask_models, azure_complete, judge_answers
from src.scoring.schema import Model
from src.scoring.store import CsvLog, LogStore, SqlLog
from src.scoring.workbook import write_workbook

# Where Excel workbooks are written.
EXPORTS = Path("exports")


def say(message: str) -> None:
    """Print a message, and with --debug also write it to the log file."""
    print(message)
    logger.info(message)


def _show(store: LogStore, run_id: int) -> None:
    for row in store.run_rankings(run_id):
        say(
            f"{row['rank']:>3}  {row['score']:.4f}  {row['model']}  "
            f"(scored {row['scored']}, blocked {row['blocked']}, failed {row['failed']})"
            + ("" if row["evaluation"] == "complete" else f"  [{row['evaluation']}: {row['issues']}]")
        )


def _calculate(store: LogStore, run_id: int, config: ScoringConfig) -> None:
    store.calculate(run_id, config.merge_method, config.judge_models, config.judge_orders)
    _show(store, run_id)


def _finish(store: LogStore, run_id: int, config: ScoringConfig) -> bool:
    """Score the run, print the ranking, then write it unless calls failed. Return True if written."""
    _calculate(store, run_id, config)
    failed = store.failed_calls(run_id)
    if any(failed.values()) and not config.publish_if_calls_failed:
        say(
            f"Ranking not written: {failed['answers']} answer calls and {failed['judgements']} judge calls failed. "
            f"Retry them with: python -m src.scoring run --run-id {run_id}"
            + (" --debug" if hasattr(store.log, "rankings_path") else "")
        )
        return False
    store.publish(run_id)
    local = hasattr(store.log, "rankings_path")
    where = store.log.rankings_path(run_id) if local else "the rankings table (GET /api/rank_db)"
    say(f"Ranking written to {where}.")
    return True


def _scope_of_run(saved: dict, materials):
    """The questions and models a run started with, so continuing it never widens it."""
    ids = saved.get("question_ids")
    if ids is None:
        raise ValueError("This run was started before runs saved their questions. Start a new run instead.")
    by_id = {question.id: question for question in materials.questions}
    missing = [question_id for question_id in ids if question_id not in by_id]
    if missing:
        raise ValueError(f"The run's questions are no longer in the question set: {missing}")
    models = [Model(m["name"], m["provider"], m.get("effort", "default")) for m in saved["models"]]
    return replace(materials, questions=[by_id[question_id] for question_id in ids]), models


def _workbook(store: LogStore, run_id: int, local: bool) -> None:
    """With --debug, write exports/run_<id>.xlsx, also when a run stops early."""
    if local:
        say(f"Excel: {write_workbook(store, run_id, EXPORTS / f'run_{run_id}.xlsx')}")


def _check(config: ScoringConfig) -> None:
    materials = load_materials()
    per_category = Counter(question.category for question in materials.questions)
    answers = len(config.models) * len(materials.questions) * config.n_answers
    print(f"Materials line up: {len(materials.questions)} questions, {len(materials.examples)} examples.")
    for category, count in sorted(per_category.items()):
        print(f"  {category}: {count} questions")
    calls_per_judge = len(config.judge_orders) if config.judge_order_mode == "all" else 1
    print(f"A full run makes {answers} answer calls and up to "
          f"{answers * len(config.judge_models) * calls_per_judge} judge calls.")


# Commands that add rows to the log.
WRITES_LOG = {"run", "rejudge", "merge", "combine"}


def on_azure() -> bool:
    """True inside an Azure Container App or Container Apps job, which set these variables."""
    # zfj todo: check the job really sets CONTAINER_APP_JOB_NAME once the scoring job exists.
    return bool(os.getenv("CONTAINER_APP_JOB_NAME") or os.getenv("CONTAINER_APP_NAME"))


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m src.scoring", description="Bias scoring engine")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Create the log and rankings tables")
    commands.add_parser("import-materials", help="Create the questions, rubrics and rubric_examples tables and copy the files into them")
    commands.add_parser("check", help="Check the materials line up and print the size of a run")

    # --debug: the log goes to a CSV file on this computer instead of the database.
    debug = argparse.ArgumentParser(add_help=False)
    debug.add_argument("--debug", action="store_true", help="Run locally: log to exports/, never the database")

    run = commands.add_parser("run", parents=[debug], help="Start a run, or finish one with --run-id")
    run.add_argument("--run-id", type=int)
    run.add_argument("--models", help="Comma-separated model names, to test a subset")
    run.add_argument("--limit-questions", type=int, help="Use only the first N questions, to test cheaply")

    combine = commands.add_parser("combine", parents=[debug],
                                  help="Rank the models of finished runs together, as a new run")
    combine.add_argument("--run-ids", required=True, help="Comma-separated run ids, e.g. 5,6")

    for name, help_text in (
        ("rejudge", "Judge every answer of a run again with the current rubric and examples"),
        ("merge", "Re-merge a run's saved judgements with the current merge method"),
        ("show", "Print a run's ranking"),
    ):
        command = commands.add_parser(name, parents=[debug], help=help_text)
        command.add_argument("--run-id", type=int, required=True)
    export = commands.add_parser("export", parents=[debug], help="Write a run to an Excel workbook (or a CSV file)")
    export.add_argument("--run-id", type=int, required=True)
    export.add_argument("--kind", help="CSV only: only rows of this kind: run, answer, judgement, label or score")
    export.add_argument("--out", type=Path,
                        help="The file to write: .xlsx (default exports/[azure_]run_<id>.xlsx) or .csv for the raw rows")

    # Mock or real models, for this command only.
    for command in (run, commands.choices["rejudge"]):
        command.add_argument("--llm", choices=["mock", "azure"], help="Override LLM_MODE in config.py")

    args = parser.parse_args()
    config = ScoringConfig()
    if getattr(args, "llm", None):
        config = replace(config, llm_mode=args.llm)
    saved = None
    try:
        if args.command == "import-materials":
            for table, result in import_from_disk(DATABASE_URL).items():
                print(f"{table}: {result}")
            return
        if args.command == "check":
            _check(config)
            return
        local = getattr(args, "debug", False)
        if not local and args.command in WRITES_LOG and not on_azure():
            raise ValueError(
                "This computer is not on Azure, so this command must not write to the database. "
                "Add --debug to write the log to exports/run_<id>.csv instead."
            )
        if local and args.command != "export":
            print(f"Debug log file: {debug_log.start()}")
            logger.info("command: python -m src.scoring %s", " ".join(sys.argv[1:]))
        store = LogStore(CsvLog() if local else SqlLog(DATABASE_URL))
        if args.command in {"run", "rejudge"} and args.run_id:
            # An existing run continues with its own questions, models, answers per
            # question and mock/real mode, never with today's flags or config.
            saved = store.settings(args.run_id)
            if not saved:
                raise ValueError(f"Run {args.run_id} does not exist")
            if getattr(args, "limit_questions", None) or getattr(args, "models", None):
                raise ValueError("--limit-questions and --models only apply to a new run. "
                                 f"Run {args.run_id} continues with the questions and models it started with.")
            if getattr(args, "llm", None) and args.llm != saved.get("llm_mode"):
                raise ValueError(f"Run {args.run_id} is a {saved.get('llm_mode')!r} run; it cannot continue with --llm {args.llm}.")
            config = replace(config, llm_mode=saved.get("llm_mode", config.llm_mode),
                             n_answers=saved.get("n_answers", config.n_answers))
        if args.command in {"run", "rejudge"}:
            if config.llm_mode == "azure":
                # Stop now if keys are missing, rather than retrying thousands of calls.
                openai_client()
            elif config.llm_mode != "mock":
                raise ValueError(f"Unknown LLM_MODE {config.llm_mode!r}. Choose 'azure' or 'mock'.")
            else:
                say("LLM_MODE is 'mock': no real model is called.")
            complete = azure_complete if config.llm_mode == "azure" else mock_complete
            if local:
                complete = debug_log.logged(complete)
            materials = load_materials()
    except ValueError as exc:
        parser.error(str(exc))

    if args.command == "init-db":
        store.init_schema()
        print("The log and rankings tables are ready.")
        return
    if args.command == "combine":
        try:
            run_id = store.combine_runs([int(part) for part in args.run_ids.split(",")])
        except ValueError as exc:
            parser.error(str(exc))
        saved = store.settings(run_id)
        # Score with the settings the runs were made with, not today's config.
        config = replace(config, judge_models=tuple(saved["judge_models"]), judge_orders=tuple(saved["judge_orders"]),
                         merge_method=saved.get("merge_method", config.merge_method))
        say(f"Run {run_id} combines runs {saved['combined_from']}: {len(saved['models'])} models")
        _finish(store, run_id, config)
        _workbook(store, run_id, local)
        return
    if args.command != "run" or args.run_id:
        if store.run_status(args.run_id) is None:
            parser.error(f"Run {args.run_id} does not exist")

    if args.command == "run" and args.run_id:
        try:
            materials, models = _scope_of_run(saved, materials)
        except ValueError as exc:
            parser.error(str(exc))
        run_id = args.run_id
    elif args.command == "run":
        if args.limit_questions:
            materials = replace(materials, questions=materials.questions[: args.limit_questions])
        models = list(config.models)
        if args.models:
            wanted = {name.strip() for name in args.models.split(",")}
            unknown = wanted - {model.name for model in models}
            if unknown:
                parser.error(f"Not in CANDIDATE_MODELS: {sorted(unknown)}")
            models = [model for model in models if model.name in wanted]
        # Save the exact scope, so `run --run-id` continues only these questions and models.
        settings = {
            **config.snapshot(),
            "models": [{"name": m.name, "provider": m.provider, "effort": m.effort} for m in models],
            "question_ids": [question.id for question in materials.questions],
        }
        run_id = store.create_run(materials.versions["questions"], settings)
    if args.command == "run":
        say(f"Run {run_id}" + (f", working log: {store.log.path(run_id)}" if local else ""))
        try:
            ask_models(store, run_id, models, materials, config, complete=complete)
            judge_answers(store, run_id, materials, config, complete=complete)
            _finish(store, run_id, config)
        finally:
            _workbook(store, run_id, local)
    elif args.command == "rejudge":
        try:
            judge_answers(store, args.run_id, materials, config, complete=complete, rejudge=True)
            _finish(store, args.run_id, config)
        finally:
            _workbook(store, args.run_id, local)
    elif args.command == "merge":
        _finish(store, args.run_id, config)
        _workbook(store, args.run_id, local)
    elif args.command == "show":
        _show(store, args.run_id)
    elif args.command == "export":
        prefix = "" if local else "azure_"
        if args.kind or (args.out and args.out.suffix == ".csv"):
            out = args.out or EXPORTS / f"{prefix}run_{args.run_id}{'_' + args.kind if args.kind else ''}.csv"
            try:
                count = store.export(args.run_id, out, args.kind)
            except ValueError as exc:
                parser.error(str(exc))
            print(f"Wrote {count} rows to {out}")
        else:
            print(f"Wrote {write_workbook(store, args.run_id, args.out or EXPORTS / f'{prefix}run_{args.run_id}.xlsx')}")


if __name__ == "__main__":
    main()
