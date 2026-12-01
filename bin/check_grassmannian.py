#!/usr/bin/env python3
"""Run the Grassmannian regression checks and optionally execute all three notebooks."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path


NOTEBOOKS = (
    "GrassmannianIntro.ipynb",
    "GrassmannianGeodesicsOptimization.ipynb",
    "GrassmannianApplications.ipynb",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="execute each notebook in a fresh Python kernel")
    parser.add_argument("--report-dir", type=Path, default=Path("artifacts/grassmannian"))
    parser.add_argument("--timeout", type=int, default=180, help="timeout per executed cell, in seconds")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    notebooks = [root / "notebooks" / name for name in NOTEBOOKS]
    subprocess.run([sys.executable, str(root / "bin/check_notebook_api.py"),
                    *map(str, notebooks)], check=True)
    for script, notebook in zip(("intro", "optimization", "applications"), notebooks):
        subprocess.run([sys.executable, str(root / f"bin/check_grassmannian_{script}.py"),
                        "--notebook", str(notebook)], check=True)
    if args.execute:
        import nbformat
        from nbclient import NotebookClient

        report_dir = args.report_dir.resolve()
        report_dir.mkdir(parents=True, exist_ok=True)
        results = []
        for path in notebooks:
            started = time.monotonic()
            notebook = nbformat.read(path, as_version=4)
            for cell in notebook.cells:
                if cell.cell_type == "code":
                    cell.outputs = []
                    cell.execution_count = None
            NotebookClient(notebook, timeout=args.timeout, startup_timeout=180,
                           kernel_name="python3", resources={"metadata": {"path": str(path.parent)}}).execute()
            nbformat.write(notebook, report_dir / path.name)
            results.append({"notebook": path.name, "seconds": round(time.monotonic() - started, 2),
                            "status": "passed"})
            (report_dir / "execution.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
            print(f"PASS: fresh-kernel execution of {path.name}", flush=True)
    print("Grassmannian checks passed.", flush=True)


if __name__ == "__main__":
    main()
