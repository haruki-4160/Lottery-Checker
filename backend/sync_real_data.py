import argparse
import json
from pathlib import Path
from .scraper import OFFICIAL_PORTAL_URL, sync_official_draws
from .storage import LOTTERY_TYPES, get_all_draws, save_all_draws

BASE_DIR = Path(__file__).parent
FRONTEND_DATA_FILE = BASE_DIR.parent / "frontend" / "src" / "data" / "defaultDraws.ts"


def export_frontend_default_draws(max_frontend_draws: int = 15):
    """Exports stored draws and lottery types to frontend/src/data/defaultDraws.ts."""
    draws = get_all_draws()[:max_frontend_draws]
    lottery_types_payload = [lt.model_dump() for lt in LOTTERY_TYPES]
    draws_payload = [d.model_dump() for d in draws]

    ts_code = (
        "import type { DrawDetail, LotteryTypeInfo } from '../types';\n\n"
        f'export const OFFICIAL_GOVT_PORTAL = "{OFFICIAL_PORTAL_URL}";\n\n'
        "export const DEFAULT_LOTTERY_TYPES: LotteryTypeInfo[] = "
        f"{json.dumps(lottery_types_payload, indent=2, ensure_ascii=False)};\n\n"
        "export const DEFAULT_DRAWS: DrawDetail[] = "
        f"{json.dumps(draws_payload, indent=2, ensure_ascii=False)};\n"
    )
    FRONTEND_DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(FRONTEND_DATA_FILE, "w", encoding="utf-8") as f:
        f.write(ts_code)


def sync_real_lottery_data(
    max_detailed: int = 15,
    force_refresh: bool = False,
    allow_insecure_ssl: bool | None = None,
    replace_existing: bool = False,
):
    if replace_existing:
        save_all_draws([])
    print("Syncing live draws from statelottery.kerala.gov.in...")
    summary = sync_official_draws(
        max_detailed=max_detailed,
        force_refresh=force_refresh,
        allow_insecure_ssl=allow_insecure_ssl,
    )
    print(f"Sync status: {summary['status']} | Latest on portal: {summary['latest_portal_draw']}")
    if summary["updated_draw_ids"]:
        print(f"Updated draws: {', '.join(summary['updated_draw_ids'])}")
    if summary["errors"]:
        print("Errors:")
        for err in summary["errors"]:
            print(f"  - {err}")

    export_frontend_default_draws(max_frontend_draws=max_detailed)
    print(f"Updated {FRONTEND_DATA_FILE}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync official Kerala lottery draws.")
    parser.add_argument("--max-draws", type=int, default=15, help="Number of recent draws to sync.")
    parser.add_argument("--force", action="store_true", help="Re-download already cached draws.")
    parser.add_argument("--replace", action="store_true", help="Clear cached draws before syncing.")
    parser.add_argument(
        "--insecure-pdf-ssl",
        action="store_true",
        help="Allow downloading official PDFs when the remote TLS cert is expired.",
    )
    args = parser.parse_args()
    sync_real_lottery_data(
        max_detailed=args.max_draws,
        force_refresh=args.force,
        allow_insecure_ssl=True if args.insecure_pdf_ssl else None,
        replace_existing=args.replace,
    )
