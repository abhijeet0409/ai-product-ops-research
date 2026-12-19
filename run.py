import argparse
import os
import json

from pathlib import Path
from analyzer import build_analysis
from generate_report import build_report


DATA_DIR = "data"
RESULTS_FILE = os.path.join(DATA_DIR, "research_results.json")
APPS_FILE = "apps.json"


def load_json(path, default=None):
    """Safely load a JSON file."""

    if default is None:
        default = []

    if not os.path.exists(path):
        return default

    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Warning reading {path}: {e}")
        return default


def save_json(path, data):
    """Save JSON."""

    folder = os.path.dirname(path)

    if folder:
        os.makedirs(folder, exist_ok=True)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(
            data,
            f,
            indent=2,
            ensure_ascii=False
        )


def main():

    parser = argparse.ArgumentParser(
        description="AI Product Ops 100-App Research Pipeline"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=100
    )

    parser.add_argument(
        "--sample",
        type=int,
        default=10
    )

    parser.add_argument(
        "--skip-verify",
        action="store_true"
    )

    parser.add_argument(
        "--offline-report",
        action="store_true",
        help="Rebuild the HTML report from saved results without network requests.",
    )

    args = parser.parse_args()

    if args.offline_report:
        try:
            with Path(RESULTS_FILE).open(encoding="utf-8") as f:
                results = json.load(f)
            with Path(DATA_DIR, "verification.json").open(encoding="utf-8") as f:
                verification = json.load(f)
            if not isinstance(results, list) or not results:
                raise ValueError("Expected a nonempty list of saved research results.")
            if not isinstance(verification, dict):
                raise ValueError("Expected a saved verification object.")
            Path("public").mkdir(exist_ok=True)
            build_report(results, verification, build_analysis(results, verification))
        except (OSError, ValueError, TypeError, KeyError) as error:
            parser.exit(1, f"Cannot build offline report: {error}\n")
        print("Built public/index.html from saved data; no live checks were performed.")
        return

    from researcher import run_research
    from verifier import run_verification

    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs("public", exist_ok=True)

    print()
    print("=" * 70)
    print("AI PRODUCT OPS RESEARCH AGENT")
    print("=" * 70)

    # --------------------------------------------------
    # CHECK EXISTING RESULTS
    # --------------------------------------------------

    existing = load_json(RESULTS_FILE, [])

    print(
        f"Existing research results: {len(existing)}"
    )

    # --------------------------------------------------
    # LOAD APP LIST
    # --------------------------------------------------

    apps = load_json(APPS_FILE, [])

    target = min(
        args.limit,
        len(apps)
    )

    print(
        f"Target apps: {target}"
    )

    print("=" * 70)

    # --------------------------------------------------
    # RESEARCH
    # --------------------------------------------------

    print()
    print("Starting research...")
    print()

    try:

        results = run_research(
            limit=target
        )

    except KeyboardInterrupt:

        print()
        print("Research interrupted.")
        print(
            "Existing results were preserved."
        )
        return

    except Exception as e:

        print()
        print("Research error:")
        print(e)

        # Try to continue with existing results
        results = load_json(
            RESULTS_FILE,
            []
        )

    # --------------------------------------------------
    # LOAD FINAL RESULTS FROM DISK
    # --------------------------------------------------

    results = load_json(
        RESULTS_FILE,
        results if isinstance(results, list) else []
    )

    print()
    print("=" * 70)
    print("RESEARCH STATUS")
    print("=" * 70)

    print(
        f"Target apps : {target}"
    )

    print(
        f"Completed   : {len(results)}"
    )

    print(
        f"Remaining   : {max(0, target - len(results))}"
    )

    # --------------------------------------------------
    # IF NOT COMPLETE
    # --------------------------------------------------

    if len(results) < target:

        print()
        print(
            "Research is not yet complete."
        )

        print(
            f"{target - len(results)} apps still need research."
        )

        print()
        print(
            "You can run the same command again."
        )

        print(
            "python run.py --limit 100 --sample 10"
        )

        return

    # --------------------------------------------------
    # VERIFICATION
    # --------------------------------------------------

    print()
    print("=" * 70)
    print("RUNNING VERIFICATION")
    print("=" * 70)

    if args.skip_verify:

        verification = {
            "sample_size": 0,
            "checks": [],
            "auto_accuracy": None
        }

    else:

        try:

            verification = run_verification(
                results,
                sample_size=min(
                    args.sample,
                    len(results)
                )
            )

        except Exception as e:

            print()
            print(
                "Verification failed:"
            )

            print(e)

            verification = {
                "sample_size": 0,
                "checks": [],
                "auto_accuracy": None,
                "error": str(e)
            }

    save_json(
        os.path.join(
            DATA_DIR,
            "verification.json"
        ),
        verification
    )

    # --------------------------------------------------
    # ANALYSIS
    # --------------------------------------------------

    print()
    print("=" * 70)
    print("BUILDING ANALYSIS")
    print("=" * 70)

    try:

        analysis = build_analysis(
            results,
            verification
        )

    except Exception as e:

        print(
            "Analysis error:"
        )

        print(e)

        analysis = {
            "error": str(e)
        }

    save_json(
        os.path.join(
            DATA_DIR,
            "analysis.json"
        ),
        analysis
    )

    # --------------------------------------------------
    # HTML REPORT
    # --------------------------------------------------

    print()
    print("=" * 70)
    print("BUILDING HTML CASE STUDY")
    print("=" * 70)

    try:

        build_report(
            results,
            verification,
            analysis
        )

    except Exception as e:

        print(
            "Report generation error:"
        )

        print(e)

        return

    # --------------------------------------------------
    # COMPLETE
    # --------------------------------------------------

    print()
    print("=" * 70)
    print("RESEARCH COMPLETE")
    print("=" * 70)

    print(
        f"Total apps       : {len(results)}"
    )

    print(
        f"Verification     : "
        f"{verification.get('sample_size', 0)}"
    )

    print()
    print(
        "Generated:"
    )

    print(
        "  data/research_results.json"
    )

    print(
        "  data/verification.json"
    )

    print(
        "  data/analysis.json"
    )

    print(
        "  public/index.html"
    )

    print()
    print(
        "Start local server with:"
    )

    print(
        "python -m http.server 8000 --directory public"
    )

    print()
    print(
        "Open:"
    )

    print(
        "http://localhost:8000"
    )


if __name__ == "__main__":
    main()