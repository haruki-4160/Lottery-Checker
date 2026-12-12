import io
import os
import re
from typing import Dict, List, Optional, Tuple
import requests
from bs4 import BeautifulSoup
try:
    from .models import DrawDetail, PrizeTier
    from .storage import get_all_draws, get_malayalam_name, save_or_update_draw
except ImportError:
    from models import DrawDetail, PrizeTier
    from storage import get_all_draws, get_malayalam_name, save_or_update_draw

OFFICIAL_PORTAL_URL = "https://statelottery.kerala.gov.in"
RESULTS_VIEW_URL = "https://statelottery.kerala.gov.in/index.php/lottery-result-view"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

_FOOTER_STOP_RE = re.compile(
    r"(?:The\s+prize\s+winners|Sd/-|Next\s+Draw|Directorate\s+of\s+Kerala)",
    re.IGNORECASE,
)
_PAGE_BANNER_RE = re.compile(
    r"Page\s+\d+\s*Modernization\s*&\s*IT\s*Software\s*Division[^\n]*",
    re.IGNORECASE,
)


def _is_insecure_ssl_allowed(override: Optional[bool] = None) -> bool:
    if override is not None:
        return override
    val = os.getenv("KERALA_LOTTERY_INSECURE_PDF_SSL", "").strip().lower()
    return val in {"1", "true", "yes"}


def fetch_official_draw_list(timeout: int = 15) -> List[Dict[str, str]]:
    """Scrapes the official draw list table from statelottery.kerala.gov.in."""
    res = requests.get(RESULTS_VIEW_URL, headers=DEFAULT_HEADERS, timeout=timeout)
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")
    table = soup.find("table")
    if not table:
        return []

    draw_items: List[Dict[str, str]] = []
    rows = table.find_all("tr")[1:]  # skip header
    for row in rows:
        cols = [c.get_text(strip=True) for c in row.find_all("td")]
        link = row.find("a", href=True)
        if len(cols) < 2 or not link:
            continue

        raw_name = cols[0]
        raw_date = cols[1]
        pdf_url = link["href"].strip()
        if pdf_url.startswith("/"):
            pdf_url = f"{OFFICIAL_PORTAL_URL}{pdf_url}"

        match = re.match(r"^(.*?)\s*\((.*?)\)\s*$", raw_name)
        if match:
            lottery_name = match.group(1).strip()
            draw_id = match.group(2).strip()
        else:
            lottery_name = raw_name.strip()
            draw_id = raw_name.strip()

        date_parts = raw_date.split("/")
        if len(date_parts) == 3:
            std_date = f"{date_parts[2]}-{date_parts[1]}-{date_parts[0]}"
        else:
            std_date = raw_date

        draw_items.append(
            {
                "lottery_name": lottery_name,
                "draw_id": draw_id,
                "draw_date": std_date,
                "raw_date": raw_date,
                "pdf_url": pdf_url,
                "source_url": OFFICIAL_PORTAL_URL,
            }
        )

    return draw_items


def _extract_section_block(full_text: str, start_pattern: str) -> Optional[re.Match]:
    """Captures a prize tier header, prize amount, and section body up to the next prize tier or footer."""
    pattern = re.compile(
        rf"{start_pattern}\s*[-:]?\s*Rs\s*:?\s*(\d+)/-(.*?)"
        rf"(?=(?:\bCons(?:\s*Prize|\.Prize)|\b\d+(?:st|nd|rd|th)\s*Prize)|"
        rf"The\s+prize\s+winners|Sd/-|Next\s+Draw|$)",
        re.IGNORECASE | re.DOTALL,
    )
    return pattern.search(full_text)


def parse_pdf_gazette_text(full_text: str) -> Optional[Dict]:
    """Parses extracted text from an official Kerala Lottery PDF gazette into prize tiers."""
    if not full_text or not full_text.strip():
        return None

    full_text = _PAGE_BANNER_RE.sub("\n", full_text)

    prizes: List[Dict] = []
    first_prize_winner: Optional[str] = None
    consolation_number: Optional[str] = None

    # 1st Prize (single or multiple full tickets)
    fp_match = _extract_section_block(full_text, r"1st\s*Prize")
    if fp_match:
        fp_amount = int(fp_match.group(1))
        fp_numbers = [
            re.sub(r"\s+", " ", f"{m.group(1).upper()} {m.group(2)}")
            for m in re.finditer(r"\b([A-Z]{2})\s*(\d{6})\b", fp_match.group(2))
        ]
        if fp_numbers:
            first_prize_winner = fp_numbers[0]
            consolation_number = fp_numbers[0].split()[1]
            prizes.append(
                {
                    "tier_id": 1,
                    "tier_name": "1st Prize",
                    "amount": fp_amount,
                    "match_type": "exact_full",
                    "numbers": fp_numbers,
                }
            )

    # Consolation Prize
    cp_match = re.search(
        r"Cons(?:\s*Prize|\.Prize)[-\s]*Rs\s*:?\s*(\d+)/-",
        full_text,
        re.IGNORECASE,
    )
    if cp_match:
        cp_amount = int(cp_match.group(1))
        prizes.append(
            {
                "tier_id": 2,
                "tier_name": "Consolation Prize",
                "amount": cp_amount,
                "match_type": "consolation",
                "numbers": [consolation_number] if consolation_number else [],
            }
        )

    # 2nd and 3rd Prizes (may have multiple winners)
    for tier_num, label in ((2, "2nd Prize"), (3, "3rd Prize")):
        ordinal = "2nd" if tier_num == 2 else "3rd"
        sec_match = _extract_section_block(full_text, rf"{ordinal}\s*Prize")
        if not sec_match:
            continue
        amount = int(sec_match.group(1))
        body = sec_match.group(2)

        full_tickets = [
            f"{m.group(1).upper()} {m.group(2)}"
            for m in re.finditer(r"\b([A-Z]{2})\s*(\d{6})\b", body)
        ]
        if full_tickets:
            prizes.append(
                {
                    "tier_id": tier_num + 1,
                    "tier_name": label,
                    "amount": amount,
                    "match_type": "exact_full",
                    "numbers": full_tickets,
                }
            )
            continue

        six_digit_nums = re.findall(r"\b\d{6}\b", body)
        if six_digit_nums:
            prizes.append(
                {
                    "tier_id": tier_num + 1,
                    "tier_name": label,
                    "amount": amount,
                    "match_type": "exact_number",
                    "numbers": six_digit_nums,
                }
            )

    # Remaining numbered tiers (4th, 5th, ..., 9th, etc.)
    tier_pattern = re.compile(
        r"(\d+)(?:th|st|nd|rd)\s*Prize[-:\s]*Rs\s*:?\s*(\d+)/-(.*?)"
        r"(?=(?:\b\d+(?:th|st|nd|rd)\s*Prize)|$)",
        re.DOTALL | re.IGNORECASE,
    )
    excluded_years = {str(y) for y in range(2020, 2031)}

    for m in tier_pattern.finditer(full_text):
        tier_num = int(m.group(1))
        if tier_num in (1, 2, 3):
            continue

        tier_amount = int(m.group(2))
        block_text = _FOOTER_STOP_RE.split(m.group(3), maxsplit=1)[0]

        # Bumper lotteries can have full-ticket winners in 4th/5th+ tiers
        full_tickets = [
            f"{tm.group(1).upper()} {tm.group(2)}"
            for tm in re.finditer(r"\b([A-Z]{2})\s*(\d{6})\b", block_text)
        ]
        if full_tickets:
            prizes.append(
                {
                    "tier_id": tier_num + 1,
                    "tier_name": f"{tier_num}th Prize",
                    "amount": tier_amount,
                    "match_type": "exact_full",
                    "numbers": full_tickets,
                }
            )
            continue

        six_digit_nums = re.findall(r"\b\d{6}\b", block_text)
        if six_digit_nums:
            prizes.append(
                {
                    "tier_id": tier_num + 1,
                    "tier_name": f"{tier_num}th Prize",
                    "amount": tier_amount,
                    "match_type": "exact_number",
                    "numbers": six_digit_nums,
                }
            )
            continue

        # Standard lower-tier suffix numbers (4 digits)
        numbers = [
            n for n in re.findall(r"\b\d{4}\b", block_text)
            if n not in excluded_years
        ]
        if not numbers and not re.search(r"\b\d+\)", block_text):
            numbers = re.findall(r"\b\d{2}\b", block_text)

        if numbers:
            prizes.append(
                {
                    "tier_id": tier_num + 1,
                    "tier_name": f"{tier_num}th Prize",
                    "amount": tier_amount,
                    "match_type": "suffix",
                    "numbers": numbers,
                }
            )

    if not prizes:
        return None

    return {
        "first_prize_winner": first_prize_winner,
        "consolation_number": consolation_number,
        "prizes": prizes,
    }


def download_and_parse_pdf(
    pdf_url: str,
    allow_insecure_ssl: Optional[bool] = None,
    timeout: int = 20,
) -> Tuple[Optional[Dict], Optional[str]]:
    """Downloads an official Kerala lottery PDF and extracts prize data."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return None, "Missing 'pypdf' dependency. Run: pip install -r requirements.txt"

    verify_ssl = not _is_insecure_ssl_allowed(allow_insecure_ssl)
    try:
        resp = requests.get(pdf_url, headers=DEFAULT_HEADERS, timeout=timeout, verify=verify_ssl)
        resp.raise_for_status()
    except requests.exceptions.SSLError as exc:
        return None, (
            f"TLS certificate verification failed for {pdf_url} ({exc}). "
            "If the government server's certificate is expired, set "
            "KERALA_LOTTERY_INSECURE_PDF_SSL=1 or verify on statelottery.kerala.gov.in."
        )
    except requests.RequestException as exc:
        return None, f"Failed to download PDF ({pdf_url}): {exc}"

    if len(resp.content) < 500:
        return None, f"Downloaded PDF from {pdf_url} was empty or invalid."

    try:
        reader = PdfReader(io.BytesIO(resp.content))
        full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except Exception as exc:
        return None, f"Failed to parse PDF from {pdf_url}: {exc}"

    parsed = parse_pdf_gazette_text(full_text)
    if not parsed:
        return None, f"Could not extract winning prize tiers from {pdf_url}."
    return parsed, None


def sync_official_draws(
    max_detailed: int = 7,
    force_refresh: bool = False,
    allow_insecure_ssl: Optional[bool] = None,
) -> Dict:
    """
    Fetches the latest official draw list from statelottery.kerala.gov.in and
    downloads/parses any new draws not yet stored locally.
    """
    errors: List[str] = []
    try:
        draw_list = fetch_official_draw_list()
    except Exception as exc:
        return {
            "status": "portal_unreachable",
            "new_draws_added": 0,
            "updated_draw_ids": [],
            "latest_portal_draw": None,
            "errors": [f"Could not reach official portal: {exc}"],
        }

    if not draw_list:
        return {
            "status": "no_draws_found",
            "new_draws_added": 0,
            "updated_draw_ids": [],
            "latest_portal_draw": None,
            "errors": ["No draws found in the official portal table."],
        }

    existing_by_id = {
        d.draw_id.strip().upper().replace(" ", ""): d for d in get_all_draws()
    }
    updated_draw_ids: List[str] = []

    for idx, item in enumerate(draw_list[:max_detailed]):
        norm_id = item["draw_id"].strip().upper().replace(" ", "")
        existing = existing_by_id.get(norm_id)
        if existing and existing.prizes and not force_refresh:
            continue

        parsed, err = download_and_parse_pdf(
            item["pdf_url"], allow_insecure_ssl=allow_insecure_ssl
        )
        if err:
            errors.append(f"{item['draw_id']}: {err}")
            continue

        dn_match = re.search(r"\d+", item["draw_id"])
        draw_number = int(dn_match.group(0)) if dn_match else idx + 1

        draw_obj = DrawDetail(
            draw_id=item["draw_id"],
            lottery_name=item["lottery_name"],
            malayalam_name=get_malayalam_name(item["lottery_name"], item["draw_id"]),
            draw_date=item["draw_date"],
            draw_number=draw_number,
            first_prize_winner=parsed["first_prize_winner"],
            consolation_number=parsed["consolation_number"],
            prizes=[PrizeTier(**p) for p in parsed["prizes"]],
            source_url=item["source_url"],
            pdf_url=item["pdf_url"],
        )
        save_or_update_draw(draw_obj)
        updated_draw_ids.append(draw_obj.draw_id)

    latest_portal = draw_list[0]
    status = "sync_completed"
    if errors and not updated_draw_ids:
        status = "sync_failed"
    elif errors:
        status = "partial_sync"

    return {
        "status": status,
        "new_draws_added": len(updated_draw_ids),
        "updated_draw_ids": updated_draw_ids,
        "latest_portal_draw": f"{latest_portal['lottery_name']} ({latest_portal['draw_id']}) - {latest_portal['draw_date']}",
        "errors": errors,
    }


def fetch_latest_official_draw() -> Optional[DrawDetail]:
    """Fetches and stores the newest official draw if not already present."""
    summary = sync_official_draws(max_detailed=1)
    if summary["updated_draw_ids"]:
        latest_id = summary["updated_draw_ids"][0]
        for d in get_all_draws():
            if d.draw_id == latest_id:
                return d
    return None
