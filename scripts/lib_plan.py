"""Read-only task selection, run counts and optional offline trial scoring."""

import json
from pathlib import Path
from typing import Any

from integrate_benchmark_tw_manifest import NEW_IDS
from lib_passk import aggregate_passk


def select_tasks(tasks, suite, categories=None, core_ids=None):
    """Resolve the same ordered selection for offline plans and the runner."""
    tasks_by_id = {t.task_id: t for t in tasks}
    if len(tasks) != len(tasks_by_id):
        raise ValueError("Duplicate task IDs in manifest")
    suite = suite.strip()
    if core_ids is not None:
        if suite != "all":
            raise ValueError("Use --core or --suite separately")
        if not core_ids:
            raise ValueError("No core tasks in this manifest. Select a suite explicitly.")
        ids = list(core_ids)
    elif suite == "all":
        ids = list(tasks_by_id)
    elif suite == "automated-only":
        ids = [t.task_id for t in tasks if t.grading_type == "automated"]
    elif suite in ("shared", "tw-only"):
        integrated = set(NEW_IDS)
        ids = [tid for tid in tasks_by_id if (tid in integrated) == (suite == "tw-only")]
    else:
        categories = categories or {t.task_id: t.category for t in tasks}
        groups = {x.strip() for x in suite.split("+")}
        if groups <= set(categories.values()):
            ids = [tid for tid in tasks_by_id if categories.get(tid) in groups]
        else:
            ids = [tid.strip() for tid in suite.split(",")]
    if not ids or not all(ids):
        raise ValueError(f"No tasks selected for {suite!r}")
    unknown = [tid for tid in ids if tid not in tasks_by_id]
    if unknown:
        raise ValueError("Unknown task or suite: " + ", ".join(unknown))
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate task ID. Use --trials to repeat each task.")
    return [tasks_by_id[tid] for tid in ids]


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def score_file(path: Path, tasks: list[dict], runs: int, threshold: float) -> dict:
    """Require a complete trial matrix before labeling a result pass^k."""
    data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique)
    ids = {task["task_id"] for task in tasks}
    if not isinstance(data, dict):
        raise ValueError("Trial file must map task IDs to lists of trials")
    if ids != set(data):
        raise ValueError(f"Trial file does not match selection. Missing {sorted(ids - set(data))}, "
                         f"extra {sorted(set(data) - ids)}")
    prepared = {}
    for task in tasks:
        tid = task["task_id"]
        trials = data[tid]
        if not isinstance(trials, list) or len(trials) != runs:
            raise ValueError(f"{tid}: expected exactly {runs} trials")
        for i, trial in enumerate(trials, 1):
            prefix = f"{tid} trial {i}"
            if not isinstance(trial, dict):
                raise ValueError(f"{prefix}: expected an object")
            score = trial.get("score")
            if type(score) not in (int, float) or not 0 <= score <= 1:
                raise ValueError(f"{prefix}: expected score in [0,1]")
            if not isinstance(trial.get("status"), str) or not trial["status"].strip():
                raise ValueError(f"{prefix}: expected a nonempty status")
            if not isinstance(trial.get("timed_out"), bool):
                raise ValueError(f"{prefix}: expected boolean timed_out")
        prepared[tid] = {"category": task["category"], "trials": trials}
    return aggregate_passk(prepared, threshold)


def make_plan(language, tasks_dir, available, selected, categories, runs, threshold, trial_file=None):
    entries = [
        {"task_id": task.task_id, "name": task.name,
         "category": categories.get(task.task_id, task.category),
         "grading_type": task.grading_type,
         "region": task.frontmatter.get("region")}
        for task in selected
    ]
    plan: dict[str, Any] = {
        "mode": "offline", "language": language, "tasks_dir": tasks_dir.name,
        "available_tasks": len(available), "task_count": len(entries),
        "runs_per_task": runs, "total_runs": len(entries) * runs,
        "pass_threshold": threshold, "tasks": entries,
    }
    if trial_file is not None:
        plan["passk"] = score_file(trial_file, entries, runs, threshold)
    return plan


def render_plan(plan: dict) -> str:
    k = plan["runs_per_task"]
    lines = [
        f"離線規劃  {plan['tasks_dir']}（共 {plan['available_tasks']} 題）",
        f"選取 {plan['task_count']} 題 × {k} 次 = {plan['total_runs']} 次執行",
        f"單次通過需分數 ≥ {plan['pass_threshold']}、status=success 且未逾時。",
        f"pass@{k} 表示至少通過一次，pass^{k} 表示 {k} 次全數通過。",
    ]
    for task in plan["tasks"]:
        lines.append(f"  {task['task_id']}  {task['name']}  [{task['category']}]")
    if "passk" in plan:
        scores = plan["passk"]
        lines.append("依指定檔案試算，每題權重相同")
        for tid, row in scores["per_task"].items():
            flags = " ".join("✓" if flag else "×" for flag in row["pass_flags"])
            lines.append(f"  {tid}  {flags}  ({row['num_passed']}/{k})")
        lines.append(f"pass@{k} = {scores['pass_at_k_rate']:.2%}    pass^{k} = {scores['pass_k_rate']:.2%}")
    lines.append("未執行任務、呼叫模型或上傳結果。")
    return "\n".join(lines)
