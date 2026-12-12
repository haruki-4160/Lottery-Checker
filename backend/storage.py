import json
import os
from pathlib import Path
from typing import List, Optional, Tuple
import requests

try:
    from .models import LotteryTypeInfo, DrawDetail
except ImportError:
    from models import LotteryTypeInfo, DrawDetail

STORAGE_DIR = Path(__file__).parent / "data"
DRAWS_FILE = STORAGE_DIR / "draws.json"
REDIS_DRAWS_KEY = "kerala_lottery_draws_v1"

_IN_MEMORY_DRAWS: Optional[List[DrawDetail]] = None


def _get_redis_credentials() -> Optional[Tuple[str, str]]:
    url = (os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL") or "").strip().rstrip("/")
    token = (os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.getenv("KV_REST_API_TOKEN") or "").strip()
    if url and token:
        return url, token
    return None


def get_storage_mode() -> str:
    return "upstash_redis" if _get_redis_credentials() else "local_json"


LOTTERY_TYPES: List[LotteryTypeInfo] = [
    LotteryTypeInfo(
        code="BT",
        name="Bhagyathara",
        malayalam_name="ഭാഗ്യതാര",
        draw_day="Monday",
        series_prefix="B",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="SS",
        name="Sthree Sakthi",
        malayalam_name="സ്ത്രീ ശക്തി",
        draw_day="Tuesday",
        series_prefix="S",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="DL",
        name="Dhanalekshmi",
        malayalam_name="ധനലക്ഷ്മി",
        draw_day="Wednesday",
        series_prefix="D",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="KN",
        name="Karunya Plus",
        malayalam_name="കാരുണ്യ പ്ലസ്",
        draw_day="Thursday",
        series_prefix="K",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="SK",
        name="Suvarna Keralam",
        malayalam_name="സുവർണ്ണ കേരളം",
        draw_day="Friday",
        series_prefix="S",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="KR",
        name="Karunya",
        malayalam_name="കാരുണ്യ",
        draw_day="Saturday",
        series_prefix="K",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="SM",
        name="Samrudhi",
        malayalam_name="സമൃദ്ധി",
        draw_day="Sunday",
        series_prefix="M",
        first_prize_amount=10000000,
        ticket_price=50,
    ),
    LotteryTypeInfo(
        code="BR",
        name="Kerala Bumper Lotteries",
        malayalam_name="കേരള ബമ്പർ ലോട്ടറി",
        draw_day="Seasonal Bumper",
        series_prefix="J",
        first_prize_amount=120000000,
        ticket_price=300,
    ),
]

_BUMPER_MALAYALAM_NAMES = {
    "pooja bumper": "പൂജ ബമ്പർ",
    "thiruvonam bumper": "തിരുവോണം ബമ്പർ",
    "christmas new year bumper": "ക്രിസ്മസ് ന്യൂ ഇയർ ബമ്പർ",
    "summer bumper": "സമ്മർ ബമ്പർ",
    "vishu bumper": "വിഷു ബമ്പർ",
    "monsoon bumper": "മൺസൂൺ ബമ്പർ",
}


def get_malayalam_name(lottery_name: str, draw_id: str = "") -> str:
    """Resolves the Malayalam title for a lottery using its English name or code prefix."""
    norm_name = lottery_name.strip().lower().replace("-", " ")
    if norm_name in _BUMPER_MALAYALAM_NAMES:
        return _BUMPER_MALAYALAM_NAMES[norm_name]

    prefix = draw_id.split("-")[0].strip().upper() if "-" in draw_id else ""
    for lt in LOTTERY_TYPES:
        if lt.name.lower().replace("-", " ") == norm_name:
            return lt.malayalam_name
        if prefix and lt.code.upper() == prefix:
            return lt.malayalam_name
    return ""


def init_storage():
    if _get_redis_credentials():
        return
    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        if not DRAWS_FILE.exists():
            save_all_draws([])
    except OSError:
        pass


def _read_local_draws() -> List[DrawDetail]:
    try:
        if DRAWS_FILE.exists():
            with open(DRAWS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                draws = [DrawDetail(**d) for d in data]
                return sorted(draws, key=lambda d: d.draw_date, reverse=True)
    except Exception as e:
        print(f"Error reading local draws: {e}")
    return []


def _read_redis_draws() -> Optional[List[DrawDetail]]:
    creds = _get_redis_credentials()
    if not creds:
        return None
    url, token = creds
    try:
        res = requests.get(
            f"{url}/get/{REDIS_DRAWS_KEY}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        res.raise_for_status()
        payload = res.json().get("result")
        if not payload:
            return None
        raw_list = json.loads(payload) if isinstance(payload, str) else payload
        draws = [DrawDetail(**d) for d in raw_list]
        return sorted(draws, key=lambda d: d.draw_date, reverse=True)
    except Exception as e:
        print(f"Error reading draws from Upstash Redis: {e}")
        return None


def _write_redis_draws(ordered: List[DrawDetail]) -> bool:
    creds = _get_redis_credentials()
    if not creds:
        return False
    url, token = creds
    try:
        serialized = json.dumps([d.model_dump() for d in ordered], ensure_ascii=False)
        res = requests.post(
            f"{url}/set/{REDIS_DRAWS_KEY}",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "text/plain; charset=utf-8",
            },
            data=serialized.encode("utf-8"),
            timeout=10,
        )
        res.raise_for_status()
        return True
    except Exception as e:
        print(f"Error writing draws to Upstash Redis: {e}")
        return False


def get_all_draws() -> List[DrawDetail]:
    global _IN_MEMORY_DRAWS
    if _get_redis_credentials():
        redis_draws = _read_redis_draws()
        if redis_draws:
            return redis_draws
        local_draws = _read_local_draws()
        if local_draws:
            _write_redis_draws(local_draws)
            return local_draws

    init_storage()
    local_draws = _read_local_draws()
    if local_draws:
        return local_draws
    if _IN_MEMORY_DRAWS is not None:
        return _IN_MEMORY_DRAWS
    return []


def save_all_draws(draws: List[DrawDetail]):
    global _IN_MEMORY_DRAWS
    ordered = sorted(draws, key=lambda d: d.draw_date, reverse=True)
    _IN_MEMORY_DRAWS = ordered

    if _get_redis_credentials():
        _write_redis_draws(ordered)
        return

    try:
        STORAGE_DIR.mkdir(parents=True, exist_ok=True)
        with open(DRAWS_FILE, "w", encoding="utf-8") as f:
            json.dump([d.model_dump() for d in ordered], f, indent=2, ensure_ascii=False)
    except OSError as e:
        print(f"Read-only filesystem, kept draws in memory only: {e}")


def get_draw_by_id(draw_id: str) -> Optional[DrawDetail]:
    draws = get_all_draws()
    clean_id = draw_id.strip().upper().replace(" ", "")
    for d in draws:
        if d.draw_id.upper().replace(" ", "") == clean_id:
            return d
    return None


def get_latest_draw() -> Optional[DrawDetail]:
    draws = get_all_draws()
    if not draws:
        return None
    return draws[0]


def save_or_update_draw(new_draw: DrawDetail):
    draws = get_all_draws()
    clean_id = new_draw.draw_id.strip().upper().replace(" ", "")
    found = False
    for i, d in enumerate(draws):
        if d.draw_id.strip().upper().replace(" ", "") == clean_id:
            draws[i] = new_draw
            found = True
            break
    if not found:
        draws.insert(0, new_draw)
    save_all_draws(draws)
