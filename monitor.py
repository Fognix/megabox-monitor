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
        time.sleep(1.0)
    return found, seen_titles


# ---------------------------------------------------------------- 상태 파일
REPEAT_MIN = float(os.getenv("MEGABOX_REPEAT_MIN", "5"))         # 확인 안 하면 몇 분마다 다시 보낼지
REPEAT_MAX = int(os.getenv("MEGABOX_REPEAT_MAX", "0"))            # 최대 반복 횟수 (0=확인할 때까지 무제한)
HEARTBEAT_HOURS = float(os.getenv("MEGABOX_HEARTBEAT_HOURS", "3"))  # 생존 신호 주기 (0=끔)
ERROR_ALERT_AFTER = int(os.getenv("MEGABOX_ERROR_ALERT_AFTER", "3"))  # 연속 실패 몇 번이면 오류 알림


def now_kst() -> dt.datetime:
    return dt.datetime.now(KST)


def load_state() -> dict:
    st = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {}
    st.setdefault("slots", {})
    st.setdefault("telegram_chats", [])
    st.setdefault("tg_offset", 0)
    st.setdefault("pending", {})      # chat -> 확인 안 한 알림
    if TELEGRAM_CHAT_ID:
        allowed = set(chats_of(st))
        st["pending"] = {chat: pending for chat, pending in st["pending"].items() if chat in allowed}
    st.setdefault("stats", {"checks": 0, "errors": 0, "last_hb": 0})
    return st


def save_state(st: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    tmp.replace(STATE_FILE)


# ---------------------------------------------------------------- 표시
def rest_of(slot) -> int:
    try:
        return int(slot.get("rest") or 0)
    except (TypeError, ValueError):
        return 0


def fmt(slot) -> str:
    d = dt.datetime.strptime(slot["date"], "%Y%m%d")
    wd = "월화수목금토일"[d.weekday()]
    return (f"[{slot['movie']}] {d:%m/%d}({wd}) {slot['start']}~{slot['end']} "
            f"{slot['screen']} {slot.get('kind') or ''} {slot['rest']}/{slot['total']}석").strip()


def render(slots: dict, new: set = frozenset(), grown: set = frozenset()) -> str:
    """영화별로 나눠 회차 목록을 텔레그램 HTML 로 만든다. 새 회차는 🆕, 잔여석 증가는 💺 + 굵게."""
    e = htmllib.escape
    out = []
    for name, _ in MOVIES:
        rows = sorted(((k, v) for k, v in slots.items() if v["movie"] == name),
                      key=lambda kv: (kv[1]["date"], kv[1]["start"] or ""))
        title = DISPLAY.get(name) or (rows[0][1].get("movieNm") if rows else name)
        out.append(f"🎬 <b>{e(title)}</b>  ({len(rows)}회)")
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


def book_link() -> str:
    return f'<a href="{BASE}/theater/time?brchNo={BRANCH_NO_RESOLVED}">예매하러 가기</a>'


# ---------------------------------------------------------------- 텔레그램
ACK_MARKUP = json.dumps({"inline_keyboard": [[
    {"text": "✅ 확인 (반복 알림 끄기)", "callback_data": "ack"}]]})


def tg(method: str, **params):
    if not TELEGRAM_TOKEN or DRY_RUN:
        return None
    try:
        txt = http(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/{method}",
                   data=urllib.parse.urlencode(params).encode(), method="POST", retries=2)
        return json.loads(txt).get("result")
    except Exception as e:  # noqa: BLE001  (토큰이 로그에 남지 않도록 예외 종류만 출력)
        log(f"telegram {method} 실패:", type(e).__name__)
        return None


def tg_send(chat: str, text: str, ack: bool = False, silent: bool = False):
    p = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
         "disable_web_page_preview": "true"}
    if ack:
        p["reply_markup"] = ACK_MARKUP
    if silent:
        p["disable_notification"] = "true"
    r = tg("sendMessage", **p)
    if r:
        log("telegram 전송 완료" + (" (무음)" if silent else ""))
    return r.get("message_id") if r else None


def chats_of(st: dict) -> list[str]:
    if TELEGRAM_CHAT_ID:
        return [c.strip() for c in TELEGRAM_CHAT_ID.split(",") if c.strip()]
    return st["telegram_chats"]


def ack(st: dict, chat: str) -> bool:
    """chat 의 확인 안 한 알림을 모두 확인 처리하고, 남은 버튼을 지운다."""
    p = st["pending"].pop(chat, None)
    if not p:
        return False
    for mid in p.get("msg_ids", []):
        tg("editMessageReplyMarkup", chat_id=chat, message_id=mid)
    log("telegram: 알림 확인됨")
    return True


def status_text(st: dict, eligible: dict) -> str:
    s = st["stats"]
    counts = " · ".join(f"{n} {sum(1 for v in eligible.values() if v['movie'] == n)}회"
                        for n, _ in MOVIES)
    pend = st["pending"]
    if st.get("down"):
        since = dt.datetime.fromisoformat(st["down"]["since"])
        return (f"🔴 <b>메가박스 접속 장애</b> · {since:%m/%d %H:%M}부터\n"
                "자동 재시도 중 (실패가 이어지면 최대 10분 간격)\n"
                f"확인 안 한 알림: {'있음 🔔' if pend else '없음'}")
    return (f"🟢 <b>감시 중</b> · {now_kst():%m/%d %H:%M} 기준\n"
            f"약 {INTERVAL_SEC}초마다 확인 · 최근 확인 {s.get('checks', 0)}회 · 오류 {s.get('errors', 0)}회\n"
            f"잔여 {MIN_REST}석 이상: {counts}\n"
            f"확인 안 한 알림: {'있음 🔔' if pend else '없음'}")


def welcome(chat: str, eligible: dict):
    tg_send(chat, "✅ <b>메가박스 돌비시네마 알림 구독 완료</b>\n"
                  f"{BRANCH_NAME} · 잔여 {MIN_REST}석 이상 회차만 표시\n"
                  f"새 회차 알림은 ✅ 확인을 누를 때까지 {REPEAT_MIN:g}분마다 다시 보내요.\n"
                  "명령어: /status 상태 · /list 현재 목록 · /ok 반복 알림 끄기\n\n"
                  + render(eligible))


def poll_telegram(st: dict, eligible: dict):
    """새 구독자 등록, 확인 버튼, 명령어 처리."""
    if not TELEGRAM_TOKEN:
        return
    params = {"timeout": 0, "allowed_updates": json.dumps(["message", "callback_query"])}
    if st["tg_offset"]:
        params["offset"] = st["tg_offset"] + 1
    # 이전 버전 상태에서 처음 넘어올 때는 쌓인 옛 메시지에 답하지 않는다
    catch_up = not st["tg_offset"] and bool(st["telegram_chats"])
    allowed = set(chats_of(st)) if TELEGRAM_CHAT_ID else None
    for u in tg("getUpdates", **params) or []:
        st["tg_offset"] = max(st["tg_offset"], u.get("update_id", 0))
        cq = u.get("callback_query")
        if cq:
            chat = str(((cq.get("message") or {}).get("chat") or {}).get("id", ""))
            if allowed is not None and chat not in allowed:
                continue
            done = ack(st, chat)
            tg("answerCallbackQuery", callback_query_id=cq["id"],
               text="확인했어요. 반복 알림을 멈춥니다." if done else "이미 확인된 알림이에요.")
            continue
        msg = u.get("message") or {}
        chat_obj = msg.get("chat") or {}
        chat = str(chat_obj.get("id", ""))
        if allowed is not None:
            if chat not in allowed:
                continue
        elif chat_obj.get("type") != "private":
            continue
        text = (msg.get("text") or "").strip().lower()
        if chat_obj.get("type") != "private" and not text.startswith(("/start", "/status", "/list", "/ok")):
            continue
        if not TELEGRAM_CHAT_ID and chat not in st["telegram_chats"]:
            st["telegram_chats"].append(chat)
            log("telegram: 새 구독 채팅 등록")
            welcome(chat, eligible)
            continue
        if catch_up:
            continue
        if text.startswith("/ok") or text in ("확인", "ㅇㅋ", "ok"):
            tg_send(chat, "✅ 반복 알림을 멈췄어요." if ack(st, chat) else "확인할 알림이 없어요.")
        elif text.startswith("/list") or text in ("목록", "리스트"):
            tg_send(chat, f"📋 <b>현재 돌비시네마 회차 (잔여 {MIN_REST}석 이상)</b>\n\n"
                          f"{render(eligible)}\n\n{book_link()}")
        elif text.startswith("/start"):
            welcome(chat, eligible)
        else:  # /status 나 그 밖의 메시지에는 상태로 답한다
            tg_send(chat, status_text(st, eligible))


def alert(st: dict, title: str, html_body: str):
    """새 알림: 텔레그램(확인 버튼 + 반복) 및 기타 채널."""
    text = f"<b>{htmllib.escape(title)}</b>\n\n{html_body}\n\n{book_link()}"
    log(f"\n=== 알림 ===\n{title}\n{plain(html_body)}\n")
    for chat in chats_of(st):
        mid = tg_send(chat, text, ack=True)
        p = st["pending"].setdefault(chat, {"titles": [], "count": 0, "msg_ids": []})
        p["titles"].append(f"{now_kst():%H:%M} {title}")
        p.update(text=text, count=1, last=time.time())
        if mid:
            p["msg_ids"].append(mid)
    notify_other(title, plain(html_body))


def repeat_pending(st: dict):
    """확인 안 한 알림을 REPEAT_MIN 분마다 다시 보낸다."""
    for chat, p in list(st["pending"].items()):
        if time.time() - p.get("last", 0) < REPEAT_MIN * 60:
            continue
        if REPEAT_MAX and p["count"] > REPEAT_MAX:
            ack(st, chat)
            tg_send(chat, f"🔕 확인이 없어 반복 알림을 멈췄어요 ({REPEAT_MAX}회). /list 로 현재 목록을 볼 수 있어요.")
            continue
        p["count"] += 1
        head = (f"🔔 <b>다시 알림 ({p['count']}번째)</b> · ✅ 확인을 누르면 멈춰요\n"
                + "\n".join(f"• {htmllib.escape(t)}" for t in p["titles"][-5:]) + "\n\n")
        mid = tg_send(chat, head + p["text"], ack=True)
        if mid:
            p["msg_ids"] = (p["msg_ids"] + [mid])[-50:]
        p["last"] = time.time()


def heartbeat(st: dict, eligible: dict):
    """주기적으로 무음 생존 신호를 보낸다."""
    s = st["stats"]
    if HEARTBEAT_HOURS <= 0 or time.time() - s.get("last_hb", 0) < HEARTBEAT_HOURS * 3600:
        return
    for chat in chats_of(st):
        tg_send(chat, status_text(st, eligible) + f"\n<i>{HEARTBEAT_HOURS:g}시간마다 보내는 생존 신호</i>",
                silent=True)
    st["stats"] = {"checks": 0, "errors": 0, "last_hb": time.time()}


def notify_other(title: str, body: str):
    """텔레그램 이외 채널 (ntfy, GitHub 이슈)."""
    if DRY_RUN:
        return
    link = f"{BASE}/theater/time?brchNo={BRANCH_NO_RESOLVED}"
    if NTFY_TOPIC:
        try:
            q = urllib.parse.urlencode({"title": title, "click": link,
                                        "priority": "high", "tags": "movie_camera"})
            http(f"{NTFY_SERVER}/{urllib.parse.quote(NTFY_TOPIC)}?{q}",
                 data=body.encode(), method="POST")
            log("ntfy 전송 완료")
        except Exception as e:  # noqa: BLE001
            log("ntfy 실패:", e)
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
    tg("setMyCommands", commands=json.dumps([
        {"command": "status", "description": "감시 상태 보기"},
        {"command": "list", "description": f"현재 회차 목록 (잔여 {MIN_REST}석 이상)"},
        {"command": "ok", "description": "반복 알림 끄기"},
    ]))
    if LOOP_MINUTES <= 0:
        return check_once()
    deadline = time.time() + LOOP_MINUTES * 60
    n = fails = 0
    while True:
        n += 1
        log(f"\n##### 확인 #{n} {now_kst():%H:%M:%S}")
        try:
            check_once()
            recovered()  # 이전 실행에서 이어진 장애도 여기서 해제
            fails = 0
        except Exception as e:  # noqa: BLE001  일시 오류는 다음 주기에 재시도
            fails += 1
            log("확인 실패:", e)
            on_failure(fails, e)
        # 실패가 이어지면 요청 간격을 늘린다 (최대 10분): 차단·과부하 시 부담을 줄이기 위해
        wait = INTERVAL_SEC if not fails else min(INTERVAL_SEC * 2 ** min(fails, 4), 600)
        if time.time() + wait > deadline:
            return 0
        time.sleep(wait)


DOWN_REMIND_HOURS = float(os.getenv("MEGABOX_DOWN_REMIND_HOURS", "6"))


def on_failure(fails: int, err: Exception):
    """조회 실패: 텔레그램 명령·반복 알림은 계속 처리하고, 오류 알림은 장애당 1회 (+N시간마다 리마인드)."""
    st = load_state()
    st["stats"]["errors"] = st["stats"].get("errors", 0) + 1
    down = st.setdefault("down", {})
    down.setdefault("since", now_kst().isoformat())
    down["err"] = str(err)[:200]
    eligible = {k: v for k, v in st["slots"].items() if rest_of(v) >= MIN_REST}
    poll_telegram(st, eligible)
    repeat_pending(st)
    first = fails >= ERROR_ALERT_AFTER and not down.get("alerted")
    remind = down.get("alerted") and time.time() - down.get("last_alert", 0) >= DOWN_REMIND_HOURS * 3600
    if first or remind:
        since = dt.datetime.fromisoformat(down["since"])
        for chat in chats_of(st):
            tg_send(chat, f"⚠️ <b>메가박스 접속 장애</b> ({since:%m/%d %H:%M}부터)\n"
                          "메가박스가 응답하지 않아 감시를 못 하고 있어요. 자동으로 계속 재시도하고, "
                          "복구되면 알려드릴게요.\n"
                          f"<code>{htmllib.escape(down['err'])}</code>",
                    silent=bool(remind))
        down["alerted"] = True
        down["last_alert"] = time.time()
    save_state(st)


def recovered():
    st = load_state()
    down = st.pop("down", None)
    if down and down.get("alerted"):
        since = dt.datetime.fromisoformat(down["since"])
        mins = int((now_kst() - since).total_seconds() // 60)
        for chat in chats_of(st):
            tg_send(chat, f"✅ 메가박스 접속이 복구됐어요. 감시를 다시 시작합니다. (장애 {mins // 60}시간 {mins % 60}분)")
    save_state(st)


def check_once() -> int:
    global VERBOSE, SEND_SUMMARY
    log(f"지점: {BRANCH_NAME} (brchNo={BRANCH_NO_RESOLVED}), 특별관 키워드: {SCREEN_KEYWORDS}, "
        f"영화: {[n for n, _ in MOVIES]}")
    found, seen_titles = collect(BRANCH_NO_RESOLVED)
    eligible = {k: v for k, v in found.items() if rest_of(v) >= MIN_REST}
    log(f"감시 대상 회차 {len(found)}개 (잔여 {MIN_REST}석 이상 {len(eligible)}개)")
    if VERBOSE:
        for v in sorted(found.values(), key=lambda v: (v['date'], v['start'] or '')):
            log("  ", fmt(v))
        if os.getenv("MEGABOX_DEBUG") == "1":
            log("이 지점의 전체 상영(영화, 상영관, 상영종류):")
            for t in sorted(seen_titles, key=str):
                log("  ", t)

    first_run = not STATE_FILE.exists()
    st = load_state()
    st["stats"]["checks"] = st["stats"].get("checks", 0) + 1
    st["last_check"] = now_kst().isoformat()
    prev_slots = st["slots"]

    poll_telegram(st, eligible)

    if SEND_SUMMARY:
        SEND_SUMMARY = False
        for chat in chats_of(st):
            tg_send(chat, f"📋 <b>현재 돌비시네마 회차 (잔여 {MIN_REST}석 이상)</b>\n\n"
                          f"{render(eligible)}\n\n{book_link()}")

    new = {k for k in eligible if k not in prev_slots}
    grown = set()  # 기존 회차인데 잔여석이 기준 미만 → 이상으로 늘어난 것
    if ALERT_ON_SEATS:
        grown = {k for k in eligible if k in prev_slots and rest_of(prev_slots[k]) < MIN_REST}

    if first_run and os.getenv("MEGABOX_ALERT_ON_FIRST_RUN", "0") != "1":
        log(f"첫 실행: 기존 회차 {len(found)}개를 기준선으로 저장 (알림 생략)")
    elif new or grown:
        movies = sorted({eligible[k]["movie"] for k in new | grown},
                        key=[n for n, _ in MOVIES].index)
        if new:
            title = f"🆕 {', '.join(movies)} 돌비시네마 새 회차 {len(new)}개 오픈!"
            if grown:
                title += f" (+잔여석 증가 {len(grown)}개)"
        else:
            title = f"💺 {', '.join(movies)} 잔여 {MIN_REST}석 이상 회차 {len(grown)}개 생김"
        alert(st, title, render(eligible, new, grown))
    else:
        log("변화 없음")

    repeat_pending(st)
    heartbeat(st, eligible)

    today = now_kst().strftime("%Y%m%d")
    # 아직 지나지 않은 이전 회차도 보존 → 일시적 누락 후 재등장 시 중복 알림 방지
    st["slots"] = {**{k: v for k, v in prev_slots.items() if v.get("date", "") >= today}, **found}
    st["brchNo"] = BRANCH_NO_RESOLVED
    save_state(st)
    VERBOSE = False  # 루프 중에는 첫 확인만 전체 목록 출력
    return 0


if __name__ == "__main__":
    sys.exit(main())
