#!/usr/bin/env python3
"""메가박스 상영 슬롯 모니터.

지정 지점(기본: 대전신세계아트앤사이언스)의 특정 특별관(기본: Dolby Cinema)에
감시 대상 영화(기본: 둠스데이, 듄 파트3)의 상영회차가 새로 열리거나
매진 회차에 잔여석이 생기면 알림을 보낸다.

표준 라이브러리만 사용한다.
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://www.megabox.co.kr"
KST = dt.timezone(dt.timedelta(hours=9))
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

# ---------------------------------------------------------------- 설정
BRANCH_NAME = os.getenv("MEGABOX_BRANCH_NAME", "대전신세계아트앤사이언스")
BRANCH_NO = os.getenv("MEGABOX_BRANCH_NO", "").strip()  # 비우면 이름으로 자동 탐색
SCREEN_KEYWORDS = [s.strip().lower() for s in os.getenv(
    "MEGABOX_SCREEN_KEYWORDS", "dolby,돌비").split(",") if s.strip()]
# 영화명 매칭용 정규식 (이름=정규식;이름=정규식)
MOVIES_SPEC = os.getenv(
    "MEGABOX_MOVIES",
    r"둠스데이=둠스데이|doomsday;듄3=듄.*(3|Ⅲ|III|three)|dune.*(3|three)",
)
DAYS_AHEAD = int(os.getenv("MEGABOX_DAYS_AHEAD", "35"))
STATE_FILE = Path(os.getenv("MEGABOX_STATE_FILE", "state/megabox_state.json"))
ALERT_ON_SEATS = os.getenv("MEGABOX_ALERT_ON_SEATS", "1") == "1"  # 잔여석이 기준 이상으로 늘면 알림
MIN_REST = int(os.getenv("MEGABOX_MIN_REST", "250"))  # 잔여석이 이보다 적은 회차는 표시·알림 제외
DRY_RUN = os.getenv("MEGABOX_DRY_RUN", "0") == "1"

NTFY_TOPIC = os.getenv("NTFY_TOPIC", "").strip()
NTFY_SERVER = os.getenv("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.getenv("GITHUB_REPOSITORY", "").strip()
GITHUB_ISSUE_ALERT = os.getenv("MEGABOX_GITHUB_ISSUE", "0" if TELEGRAM_TOKEN else "1") == "1"
LOOP_MINUTES = float(os.getenv("MEGABOX_LOOP_MINUTES", "0"))  # 0 이면 1회만 확인
INTERVAL_SEC = int(os.getenv("MEGABOX_INTERVAL_SEC", "60"))


def log(*a):
    print(*a, flush=True)


def parse_movies(spec: str):
    out = []
    for part in spec.split(";"):
        if "=" in part:
            name, pat = part.split("=", 1)
            out.append((name.strip(), re.compile(pat.strip(), re.I)))
    return out


MOVIES = parse_movies(MOVIES_SPEC)
DISPLAY = {"둠스데이": "어벤져스: 둠스데이", "듄3": "듄: 파트 3"}


# ---------------------------------------------------------------- HTTP
def http(url, data=None, headers=None, method=None, retries=3):
    hdrs = {"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"}
    hdrs.update(headers or {})
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"HTTP 실패 {url}: {last}")


def find_branch_no(name: str) -> str:
    html = http(f"{BASE}/theater/list")
    norm = lambda s: re.sub(r"\s+", "", s)
    target = norm(name)
    for m in re.finditer(r'brchNo=(\d+)"[^>]*title="([^"]+)"', html):
        if target in norm(m.group(2)):
            return m.group(1)
    for m in re.finditer(r'brchNo=(\d+)[^>]*>\s*([^<]+)<', html):
        if target in norm(m.group(2)):
            return m.group(1)
    raise RuntimeError(f"지점 '{name}' 의 brchNo 를 찾지 못했습니다. MEGABOX_BRANCH_NO 를 직접 지정하세요.")


def fetch_day(brch_no: str, day: str) -> dict:
    body = {
        "masterType": "brch", "detailType": "area",
        "brchNo": brch_no, "brchNo1": brch_no,
        "firstAt": "N", "crtDe": day, "playDe": day,
    }
    txt = http(
        f"{BASE}/on/oh/ohc/Brch/schedulePage.do",
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{BASE}/theater/time?brchNo={brch_no}",
        },
        method="POST",
    )
    return json.loads(txt).get("megaMap", {}) or {}


def is_target_screen(s: dict) -> bool:
    hay = " ".join(str(s.get(k, "")) for k in (
        "theabExpoNm", "theabEngNm")).lower()  # 상영관명 기준 (예: "DOLBY CINEMA [Laser]")
    return any(k in hay for k in SCREEN_KEYWORDS)


def match_movie(s: dict):
    title = f"{s.get('movieNm', '')} {s.get('rpstMovieNm', '')} {s.get('movieEngNm', '')}"
    for name, pat in MOVIES:
        if pat.search(title):
            return name
    return None


def collect(brch_no: str):
    today = dt.datetime.now(KST).date()
    found = {}
    seen_titles = set()
    available_days = None
    for i in range(DAYS_AHEAD):
        d = today + dt.timedelta(days=i)
        day = d.strftime("%Y%m%d")
        if available_days is not None and day not in available_days:
            continue
        mm = fetch_day(brch_no, day)
        if available_days is None:
            # 예매 가능한 날짜 목록이 있으면 그것만 조회 (요청 수 절약)
            de = mm.get("movieFormDeList") or []
            days = {str(x.get("playDe")) for x in de if x.get("playDe")}
            if days:
                available_days = days
                if VERBOSE:
                    log(f"예매 오픈된 날짜: {sorted(days)}")
        for s in mm.get("movieFormList") or []:
            if str(s.get("playDe", day)) != day:
                continue
            seen_titles.add(tuple(htmllib.unescape(str(s.get(k))) for k in ("movieNm", "theabExpoNm", "playKindNm")))
            movie = match_movie(s)
            if not movie or not is_target_screen(s):
                continue
            key = str(s.get("playSchdlNo") or f"{day}-{s.get('theabNo')}-{s.get('playStartTime')}")
            s = {k: htmllib.unescape(v) if isinstance(v, str) else v for k, v in s.items()}
            found[key] = {
                "movie": movie,
                "movieNm": s.get("movieNm"),
                "date": day,
                "start": s.get("playStartTime"),
                "end": s.get("playEndTime"),
                "screen": s.get("theabExpoNm"),
                "kind": s.get("playKindNm"),
                "rest": s.get("restSeatCnt"),
                "total": s.get("totSeatCnt"),
            }
        time.sleep(0.4)
    return found, seen_titles


# ---------------------------------------------------------------- 알림
_TG_CACHE: list[str] | None = None


def send_telegram(chat: str, text: str):
    try:
        http(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
             data=urllib.parse.urlencode({
                 "chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                 "disable_web_page_preview": "true"}).encode(),
             method="POST", retries=2)
        log("telegram 전송 완료")
    except Exception as e:  # noqa: BLE001
        log("telegram 실패 (토큰/채팅 확인):", type(e).__name__)


def telegram_chats() -> list[str]:
    """TELEGRAM_CHAT_ID 가 없으면 봇에게 메시지를 보낸 개인 채팅을 자동으로 찾는다.

    찾은 chat id 는 상태 파일에 저장해, 텔레그램이 오래된 업데이트를 지운 뒤에도 유지한다.
    (공개 저장소 로그에 남지 않도록 chat id 는 출력하지 않는다.)
    """
    global _TG_CACHE
    if TELEGRAM_CHAT_ID:
        return [c.strip() for c in TELEGRAM_CHAT_ID.split(",") if c.strip()]
    if _TG_CACHE is None:
        saved = []
        if STATE_FILE.exists():
            saved = json.loads(STATE_FILE.read_text()).get("telegram_chats", [])
        _TG_CACHE = list(saved)
    try:
        txt = http(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getUpdates", retries=1)
        for u in json.loads(txt).get("result", []):
            chat = (u.get("message") or u.get("my_chat_member") or {}).get("chat") or {}
            cid = str(chat.get("id", ""))
            if cid and chat.get("type") == "private" and cid not in _TG_CACHE:
                _TG_CACHE.append(cid)
                log("telegram: 새 구독 채팅 등록")
    except Exception as e:  # noqa: BLE001
        log("telegram getUpdates 실패:", type(e).__name__)
    return _TG_CACHE


def fmt(slot) -> str:
    d = dt.datetime.strptime(slot["date"], "%Y%m%d")
    wd = "월화수목금토일"[d.weekday()]
    seats = f"{slot['rest']}/{slot['total']}석" if slot.get("total") else ""
    return (f"[{slot['movie']}] {d:%m/%d}({wd}) {slot['start']}~{slot['end']} "
            f"{slot['screen']} {slot.get('kind') or ''} {seats}").strip()


def rest_of(slot) -> int:
    try:
        return int(slot.get("rest") or 0)
    except (TypeError, ValueError):
        return 0


def render(slots: dict, new: set, grown: set = frozenset()) -> str:
    """영화별로 나눠 회차 목록을 텔레그램 HTML 로 만든다. 새 회차는 🆕, 잔여석 증가는 💺 + 굵게."""
    e = htmllib.escape
    out = []
    for name, _ in MOVIES:
        rows = sorted(((k, v) for k, v in slots.items() if v["movie"] == name),
                      key=lambda kv: (kv[1]["date"], kv[1]["start"] or ""))
        title = DISPLAY.get(name) or (rows[0][1].get("movieNm") if rows else name)
        out.append(f"🎬 <b>{e(title or name)}</b>  ({len(rows)}회)")
        if not rows:
            out.append(f"  잔여 {MIN_REST}석 이상 회차 없음")
        for k, v in rows:
            d = dt.datetime.strptime(v["date"], "%Y%m%d")
            line = (f"{d:%m/%d}({'월화수목금토일'[d.weekday()]}) {v['start']}~{v['end']} "
                    f"· {v['rest']}/{v['total']}석")
            if k in new:
                out.append(f"🆕 <b><u>{e(line)}</u></b>  ← 새 회차")
            elif k in grown:
                out.append(f"💺 <b>{e(line)}</b>  ← 잔여석 증가")
            else:
                out.append(f"▫️ {e(line)}")
        out.append("")
    return "\n".join(out).strip()


def plain(html_text: str) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", "", html_text))


def notify(title: str, body: str):
    """body 는 텔레그램 HTML. 다른 채널에는 태그를 지운 평문을 보낸다."""
    link = f"{BASE}/theater/time?brchNo={BRANCH_NO_RESOLVED}"
    html_body = body
    body = plain(body)
    log(f"\n=== 알림 ===\n{title}\n{body}\n")
    if DRY_RUN:
        return
    if NTFY_TOPIC:
        try:
            q = urllib.parse.urlencode({"title": title, "click": link,
                                        "priority": "high", "tags": "movie_camera"})
            http(f"{NTFY_SERVER}/{urllib.parse.quote(NTFY_TOPIC)}?{q}",
                 data=body.encode(), method="POST")
            log("ntfy 전송 완료")
        except Exception as e:  # noqa: BLE001
            log("ntfy 실패:", e)
    if TELEGRAM_TOKEN:
        chats = telegram_chats()
        if not chats:
            log("telegram: 보낼 채팅이 없습니다. 봇에게 /start 를 먼저 보내세요.")
        for chat in chats:
            send_telegram(chat, f"<b>{htmllib.escape(title)}</b>\n\n{html_body}\n\n"
                                f'<a href="{link}">예매하러 가기</a>')
    if GITHUB_ISSUE_ALERT and GITHUB_TOKEN and GITHUB_REPO:
        try:
            http(f"https://api.github.com/repos/{GITHUB_REPO}/issues",
                 data=json.dumps({"title": title, "body": f"{body}\n\n예매: {link}"}).encode(),
                 headers={"Authorization": f"Bearer {GITHUB_TOKEN}",
                          "Accept": "application/vnd.github+json",
                          "Content-Type": "application/json"},
                 method="POST")
            log("GitHub 이슈 생성 완료")
        except Exception as e:  # noqa: BLE001
            log("GitHub 이슈 실패:", e)


# ---------------------------------------------------------------- main
BRANCH_NO_RESOLVED = BRANCH_NO
VERBOSE = True
SEND_SUMMARY = os.getenv("MEGABOX_SEND_SUMMARY", "0") == "1"  # 실행 시 현재 목록 1회 전송


def main() -> int:
    global BRANCH_NO_RESOLVED
    BRANCH_NO_RESOLVED = BRANCH_NO or find_branch_no(BRANCH_NAME)
    if LOOP_MINUTES <= 0:
        return check_once()
    deadline = time.time() + LOOP_MINUTES * 60
    n = fails = 0
    while True:
        n += 1
        log(f"\n##### 확인 #{n} {dt.datetime.now(KST):%H:%M:%S}")
        try:
            check_once()
            fails = 0
        except Exception as e:  # noqa: BLE001  일시 오류는 다음 주기에 재시도
            fails += 1
            log("확인 실패:", e)
            if fails >= 10:
                raise
        if time.time() + INTERVAL_SEC > deadline:
            return 0
        time.sleep(INTERVAL_SEC)


def check_once() -> int:
    global VERBOSE, SEND_SUMMARY
    log(f"지점: {BRANCH_NAME} (brchNo={BRANCH_NO_RESOLVED}), 특별관 키워드: {SCREEN_KEYWORDS}, "
        f"영화: {[n for n, _ in MOVIES]}")

    found, seen_titles = collect(BRANCH_NO_RESOLVED)
    log(f"감시 대상 회차 {len(found)}개 발견")
    if VERBOSE:
        for k, v in sorted(found.items(), key=lambda kv: (kv[1]['date'], kv[1]['start'] or '')):
            log("  ", fmt(v))
    if os.getenv("MEGABOX_DEBUG") == "1" and VERBOSE:
        log("이 지점의 전체 상영(영화, 상영관, 상영종류):")
        for t in sorted(seen_titles, key=str):
            log("  ", t)

    eligible = {k: v for k, v in found.items() if rest_of(v) >= MIN_REST}
    first_run = not STATE_FILE.exists()
    prev = json.loads(STATE_FILE.read_text()) if not first_run else {"slots": {}}
    prev_slots = prev.get("slots", {})

    # 새로 /start 한 텔레그램 채팅에는 구독 확인 + 현재 회차 목록 전송
    if TELEGRAM_TOKEN and not TELEGRAM_CHAT_ID and not DRY_RUN:
        known = set(prev.get("telegram_chats", []))
        for chat in telegram_chats():
            if chat not in known:
                send_telegram(chat, "✅ <b>메가박스 돌비시네마 알림 구독 완료</b>\n"
                              f"{BRANCH_NAME} · 잔여 {MIN_REST}석 이상 회차만 표시\n\n"
                              + render(eligible, set()))

    new = {k for k in eligible if k not in prev_slots}
    grown = set()  # 기존 회차인데 잔여석이 기준 미만 → 이상으로 늘어난 것
    if ALERT_ON_SEATS:
        grown = {k for k in eligible
                 if k in prev_slots and rest_of(prev_slots[k]) < MIN_REST}

    if SEND_SUMMARY:
        SEND_SUMMARY = False
        notify(f"📋 현재 돌비시네마 회차 (잔여 {MIN_REST}석 이상)", render(eligible, set()))
    if first_run and os.getenv("MEGABOX_ALERT_ON_FIRST_RUN", "0") != "1":
        log(f"첫 실행: 기존 회차 {len(found)}개를 기준선으로 저장 (알림 생략)")
    elif new or grown:
        movies = sorted({eligible[k]["movie"] for k in new | grown},
                        key=[n for n, _ in MOVIES].index)
        if new:
            title = f"🆕 {', '.join(movies)} 돌비시네마 새 회차 {len(new)}개 오픈!"
        else:
            title = f"💺 {', '.join(movies)} 잔여 {MIN_REST}석 이상 회차 {len(grown)}개 생김"
        if new and grown:
            title += f" (+잔여석 증가 {len(grown)}개)"
        notify(title, render(eligible, new, grown))
    else:
        log("변화 없음")

    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({
        "updated": dt.datetime.now(KST).isoformat(),
        "brchNo": BRANCH_NO_RESOLVED,
        "telegram_chats": _TG_CACHE or prev.get("telegram_chats", []),
        # 아직 지나지 않은 이전 회차도 보존 → 일시적 누락 후 재등장 시 중복 알림 방지
        "slots": {**{k: v for k, v in prev_slots.items()
                     if v.get("date", "") >= dt.datetime.now(KST).strftime("%Y%m%d")},
                  **found},
    }, ensure_ascii=False, indent=1))
    VERBOSE = False  # 루프 중에는 첫 확인만 전체 목록 출력
    return 0


if __name__ == "__main__":
    sys.exit(main())
