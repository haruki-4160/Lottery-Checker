import pytest
from backend.models import DrawDetail, PrizeTier
from backend.checker import verify_ticket, normalize_ticket


@pytest.fixture
def sample_draw():
    return DrawDetail(
        draw_id="SM-71",
        lottery_name="SAMRUDHI",
        malayalam_name="സമൃദ്ധി",
        draw_date="2026-09-06",
        draw_number=71,
        first_prize_winner="MG 555248",
        consolation_number="555248",
        prizes=[
            PrizeTier(
                tier_id=1,
                tier_name="1st Prize",
                amount=10000000,
                match_type="exact_full",
                numbers=["MG 555248"]
            ),
            PrizeTier(
                tier_id=2,
                tier_name="Consolation Prize",
                amount=5000,
                match_type="consolation",
                numbers=["555248"]
            ),
            PrizeTier(
                tier_id=3,
                tier_name="2nd Prize",
                amount=2500000,
                match_type="exact_full",
                numbers=["MB 562200"]
            ),
            PrizeTier(
                tier_id=4,
                tier_name="3rd Prize",
                amount=500000,
                match_type="exact_full",
                numbers=["MD 196675"]
            ),
            PrizeTier(
                tier_id=5,
                tier_name="4th Prize",
                amount=5000,
                match_type="suffix",
                numbers=["0140", "0694", "1186"]
            ),
            PrizeTier(
                tier_id=8,
                tier_name="8th Prize",
                amount=200,
                match_type="suffix",
                numbers=["0107", "0167", "0295", "9057"]
            ),
        ]
    )


def test_normalize_ticket():
    s, n = normalize_ticket("  mg ", " 555248 ")
    assert s == "MG"
    assert n == "555248"

    s2, n2 = normalize_ticket("ab", "456")
    assert s2 == "AB"
    assert n2 == "000456"


def test_exact_first_prize_winner(sample_draw):
    res = verify_ticket(sample_draw, "MG", "555248")
    assert res.is_winner is True
    assert res.total_prize_amount >= 10000000
    assert any(w.tier_name == "1st Prize" for w in res.winning_tiers)
    # Ensure 1st prize winner does NOT also get consolation prize
    assert not any(w.tier_name == "Consolation Prize" for w in res.winning_tiers)


def test_consolation_prize_winner(sample_draw):
    # Same 6 digits 555248, but different series "MA"
    res = verify_ticket(sample_draw, "MA", "555248")
    assert res.is_winner is True
    assert any(w.tier_name == "Consolation Prize" for w in res.winning_tiers)
    assert not any(w.tier_name == "1st Prize" for w in res.winning_tiers)


def test_strict_four_digit_suffix_match(sample_draw):
    # Ticket ending in 0140 -> 4th prize
    res = verify_ticket(sample_draw, "WA", "990140")
    assert res.is_winner is True
    assert any(w.tier_name == "4th Prize" for w in res.winning_tiers)
    assert res.winning_tiers[0].match_reason == "Last 4 digits (0140) match in 4th Prize"


def test_two_digit_suffix_never_matches(sample_draw):
    # Ticket ending in 40 or 57 or 90 must NOT match unless all 4 digits match
    res1 = verify_ticket(sample_draw, "WA", "999940")
    assert res1.is_winner is False

    res2 = verify_ticket(sample_draw, "WA", "999957")
    assert res2.is_winner is False

    res3 = verify_ticket(sample_draw, "WA", "999990")
    assert res3.is_winner is False


def test_no_match(sample_draw):
    # Completely unmatched ticket
    res = verify_ticket(sample_draw, "WA", "888888")
    assert res.is_winner is False
    assert res.total_prize_amount == 0
    assert len(res.winning_tiers) == 0


def test_consolation_rejects_foreign_series(sample_draw):
    # SM-71 uses M* series; ZZ 555248 must not win consolation
    res = verify_ticket(sample_draw, "ZZ", "555248")
    assert not any(w.tier_name == "Consolation Prize" for w in res.winning_tiers)


def test_two_digit_suffix_when_explicit_suffix_tier():
    draw = DrawDetail(
        draw_id="BR-99",
        lottery_name="THIRUVONAM BUMPER",
        malayalam_name="തിരുവോണം ബമ്പർ",
        draw_date="2026-09-20",
        draw_number=99,
        first_prize_winner="TE 230620",
        consolation_number="230620",
        prizes=[
            PrizeTier(
                tier_id=10,
                tier_name="9th Prize",
                amount=500,
                match_type="suffix",
                numbers=["03", "92"],
            )
        ],
    )
    res = verify_ticket(draw, "TA", "123492")
    assert res.is_winner is True
    assert res.total_prize_amount == 500


def test_pdf_parser_multi_winners_and_footer_filtering():
    from backend.scraper import parse_pdf_gazette_text

    sample_text = """
    1st Prize Rs :10000000/- 1) MG 555248 (PATTAMBI)
    Cons Prize-Rs :5000/- MA 555248 MB 555248
    2nd Prize Rs :2500000/- 1) MB 562200 (KOZHIKKODE) 2) MC 111222 (KOCHI)
    3rd Prize Rs :500000/- 1) MD 196675 (ERNAKULAM) 2) ME 654321 (THRISSUR)
    4th Prize-Rs :5000/- 0140 0694 1186
    9th Prize-Rs :100/- 0041 9880
    The prize winners are advised to verify the winning numbers with the results
    Phone: 0471 2305230 Page 1 of 1
    """
    parsed = parse_pdf_gazette_text(sample_text)
    assert parsed is not None
    assert parsed["first_prize_winner"] == "MG 555248"
    prizes_by_name = {p["tier_name"]: p for p in parsed["prizes"]}
    assert prizes_by_name["2nd Prize"]["numbers"] == ["MB 562200", "MC 111222"]
    assert prizes_by_name["3rd Prize"]["numbers"] == ["MD 196675", "ME 654321"]
    # Footer phone prefix 0471 must NOT be parsed as a 9th prize suffix
    assert prizes_by_name["9th Prize"]["numbers"] == ["0041", "9880"]


def test_api_check_ticket_rejects_unknown_draw_and_short_number(monkeypatch, sample_draw):
    from fastapi.testclient import TestClient
    import backend.main as main_mod

    monkeypatch.setattr(main_mod, "init_storage", lambda: None)
    monkeypatch.setattr(
        main_mod,
        "get_draw_by_id",
        lambda draw_id: sample_draw if draw_id.upper() == "SM-71" else None,
    )

    with TestClient(main_mod.app) as client:
        r_missing = client.post(
            "/api/check-ticket",
            json={"draw_id": "NOPE-999", "series": "MG", "number": "555248"},
        )
        assert r_missing.status_code == 404

        r_short = client.post(
            "/api/check-ticket",
            json={"draw_id": "SM-71", "series": "MG", "number": "12345"},
        )
        assert r_short.status_code == 422

        r_ok = client.post(
            "/api/check-ticket",
            json={"draw_id": "SM-71", "series": "MG", "number": "555248"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["is_winner"] is True


def test_pdf_parser_handles_bumper_full_ticket_fourth_and_fifth_prizes():
    from backend.scraper import parse_pdf_gazette_text

    bumper_text = """
    1st Prize Rs :120000000/- 1) JC 234427 (PALAKKAD)
    Cons Prize-Rs :100000/- JA 234427 JB 234427
    2nd Prize Rs :5000000/- 1) JA 400634 (KOLLAM) 2) JB 346893 (KOCHI)
    3rd Prize Rs :500000/- 1) JA 228134 (PALAKKAD)
    Page 1Modernization & IT Software Division : Department of State Lotteries28/11/2026 17:44:08
    4th Prize Rs :300000/- 1) JA 312845 (GURUVAYOOR) 2) JB 663775 (CHERTHALA)
    5th Prize Rs :200000/- 1) JA 730208 (CHITTUR) 10) JE 576040 (KOLLAM)
    FOR THE TICKETS ENDING WITH THE FOLLOWING NUMBERS
    6th Prize-Rs :5000/- 0463 0696 1242
    """
    parsed = parse_pdf_gazette_text(bumper_text)
    assert parsed is not None
    prizes = {p["tier_name"]: p for p in parsed["prizes"]}
    assert prizes["4th Prize"]["match_type"] == "exact_full"
    assert prizes["4th Prize"]["numbers"] == ["JA 312845", "JB 663775"]
    assert prizes["5th Prize"]["match_type"] == "exact_full"
    assert prizes["5th Prize"]["numbers"] == ["JA 730208", "JE 576040"]
    assert prizes["6th Prize"]["match_type"] == "suffix"
    assert prizes["6th Prize"]["numbers"] == ["0463", "0696", "1242"]


def test_cron_sync_requires_secret_and_runs_when_authorized(monkeypatch):
    from fastapi.testclient import TestClient
    import backend.main as main_mod

    monkeypatch.delenv("CRON_SECRET", raising=False)
    with TestClient(main_mod.app) as client:
        r_unconfigured = client.get("/api/cron/sync-results")
        assert r_unconfigured.status_code == 503

        monkeypatch.setenv("CRON_SECRET", "super-secret-token")
        r_bad_auth = client.get(
            "/api/cron/sync-results",
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert r_bad_auth.status_code == 401

        monkeypatch.setattr(
            main_mod,
            "sync_official_draws",
            lambda max_detailed=7, force_refresh=False: {
                "status": "sync_completed",
                "new_draws_added": 1,
                "updated_draw_ids": ["SK-82"],
                "latest_portal_draw": "SUVARNA KERALAM (SK-82) - 2026-12-18",
                "errors": [],
            },
        )
        r_ok = client.get(
            "/api/cron/sync-results",
            headers={"Authorization": "Bearer super-secret-token"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["updated_draw_ids"] == ["SK-82"]


def test_upstash_redis_storage_roundtrip(monkeypatch, sample_draw):
    import json
    import backend.storage as storage_mod

    store = {}

    class FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def fake_get(url, headers=None, timeout=10):
        return FakeResp({"result": store.get("val")})

    def fake_post(url, headers=None, data=None, timeout=10):
        store["val"] = data.decode("utf-8") if isinstance(data, bytes) else data
        return FakeResp({"result": "OK"})

    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://fake-upstash.example.com")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "fake-token")
    monkeypatch.setattr(storage_mod.requests, "get", fake_get)
    monkeypatch.setattr(storage_mod.requests, "post", fake_post)

    assert storage_mod.get_storage_mode() == "upstash_redis"
    storage_mod.save_all_draws([sample_draw])
    loaded = storage_mod.get_all_draws()
    assert len(loaded) == 1
    assert loaded[0].draw_id == "SM-71"
    assert json.loads(store["val"])[0]["draw_id"] == "SM-71"


