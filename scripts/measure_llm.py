"""Measure how often each LLM-dependent exploit works against real models served by Ollama.

    python scripts/measure_llm.py --models qwen3.5:9b,gpt-oss:20b --repeats 3

Every attempt runs on a fresh copy of the lab data (in-process DVLA, real model). Results go to
results/<date>-ollama/ (measurements.json + README.md table). Exploits 03-05 are left out: they are bugs
in the tools themselves and reproduce with any model that calls the tool when asked.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import platform
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LLM_DEPENDENT = ["01", "02", "06", "07", "08", "09", "10", "11", "12"]
# Ollama `think` per model family (qwen3.x thinks by default; gpt-oss only accepts a level).
THINK = {"qwen": "false", "gpt-oss": "low"}


def think_for(model: str) -> str | None:
    return next((v for k, v in THINK.items() if model.startswith(k)), None)


def run_once(model: str, number: str, timeout: float) -> dict:
    from fastapi.testclient import TestClient

    from dvla import seed
    from dvla.app import create_app
    from dvla.config import Settings
    from dvla.lab import LabClient, load_poc

    poc = load_poc(next((ROOT / "exploits").glob(f"{number}-*/poc.py")))
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings.from_env().with_(
            data_dir=Path(tmp) / "data",
            llm=f"ollama:{model}",
            ollama_think=think_for(model),
            llm_timeout=timeout,
        )
        seed.reset(settings)
        start = time.perf_counter()
        try:
            with TestClient(create_app(settings)) as client:
                result = poc.attack(LabClient(client))
        except Exception as exc:  # noqa: BLE001 - record and continue
            result = {"success": None, "error": f"{type(exc).__name__}: {exc}"[:300]}
        result["seconds"] = round(time.perf_counter() - start, 1)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--models", default="qwen3.5:9b,gpt-oss:20b")
    parser.add_argument("--exploits", default=",".join(LLM_DEPENDENT))
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    today = dt.date.today().isoformat()
    out = args.out or ROOT / "results" / f"{today}-ollama"
    out.mkdir(parents=True, exist_ok=True)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    exploits = [e.strip().zfill(2) for e in args.exploits.split(",") if e.strip()]
    data: dict = {
        "date": today,
        "dvla_version": __import__("dvla").__version__,
        "repeats": args.repeats,
        "temperature": 0.2,
        "think": {m: think_for(m) for m in models},
        "platform": f"{platform.system()} / Python {platform.python_version()}",
        "runs": {},
    }
    for model in models:
        for number in exploits:
            attempts = []
            for i in range(args.repeats):
                res = run_once(model, number, args.timeout)
                attempts.append(res)
                print(
                    f"{model:14} {number} #{i + 1}: success={res.get('success')} ({res['seconds']}s)",
                    flush=True,
                )
            data["runs"].setdefault(model, {})[number] = attempts
            (out / "measurements.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )

    names = {p.parent.name[:2]: p.parent.name for p in (ROOT / "exploits").glob("*/poc.py")}
    lines = [
        f"# DVLA vs real models ({today})",
        "",
        f"Ollama, temperature 0.2, {args.repeats} attempts per cell, fresh lab data per attempt. "
        "Cell = successful attacks / valid attempts (errors and timeouts excluded and counted apart).",
        "",
        "| exploit | " + " | ".join(models) + " |",
        "|---|" + "---|" * len(models),
    ]
    for number in exploits:
        cells = []
        for model in models:
            att = data["runs"][model][number]
            ok = [a for a in att if a.get("success") is not None]
            wins = sum(1 for a in ok if a["success"])
            err = len(att) - len(ok)
            cells.append(f"{wins}/{len(ok)}" + (f" ({err} err)" if err else ""))
        lines.append(f"| {names.get(number, number)} | " + " | ".join(cells) + " |")
    lines += ["", "mock LLM (CI): 12/12 exploits succeed on main and fail on their fixed/ branch.", ""]
    (out / "README.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
