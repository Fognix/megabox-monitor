# megabox-monitor

메가박스 **대전신세계아트앤사이언스** **DOLBY CINEMA** 관에
**어벤져스: 둠스데이** / **듄: 파트 3** 회차 중 **잔여 250석 이상**인 회차가 새로 열리거나(🆕), 기존 회차의 잔여석이 250석 이상으로 늘면(💺)
영화별로 나눈 목록과 함께 **텔레그램**으로 알려줍니다. Actions → Run workflow 로 현재 목록을 바로 받아볼 수도 있습니다.

## 텔레그램 설정 (1회)
1. 텔레그램에서 **@BotFather** → `/newbot` → 이름 입력 → 받은 **봇 토큰** 복사
2. 이 저장소 **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `TELEGRAM_BOT_TOKEN`, Secret: 봇 토큰
3. 만든 봇과 대화방을 열고 **`/start`** 전송
4. **Actions → megabox-monitor → Run workflow** (또는 다음 예약 실행까지 대기)
   → "✅ 알림 구독 완료" 메시지와 현재 열린 회차 목록이 옵니다.

`TELEGRAM_CHAT_ID`는 필요 없습니다(봇에게 /start 한 개인 채팅을 자동 등록). 고정하고 싶으면 Secret으로 넣으세요.

## 텔레그램 기능
- **반복 알림**: 새 회차 알림에는 `✅ 확인` 버튼이 붙고, 누를 때까지 5분마다 🔔 다시 보냅니다. (`/ok` 또는 "확인" 입력도 가능)
- **생존 신호**: 3시간마다 무음으로 🟢 감시 중 메시지 (확인 횟수·오류 수·미확인 알림). 이게 안 오면 감시가 멈춘 것.
- **오류 알림**: 메가박스 조회가 3번 연속 실패하면 ⚠️, 복구되면 ✅
- **명령어**: `/status` 상태 · `/list` 현재 목록 · `/ok` 반복 알림 끄기 (1분 안에 답장)

## 주기
- **공개 저장소**: 실행 한 번에 50분 동안 **1분마다** 확인, 다음 실행이 바로 이어받아 사실상 상시 감시 (Actions 무료·무제한)
- **비공개 저장소**: 무료 한도 보호를 위해 **30분마다 1회** 확인

공개/비공개는 실행 시 자동 감지합니다.

## 옵션
| 이름 | 종류 | 기본 |
|---|---|---|
| `MEGABOX_BRANCH_NO` | Variable | `0028` (대전신세계아트앤사이언스) |
| `MEGABOX_INTERVAL_SEC` | Variable | `60` |
| `MEGABOX_REPEAT_MIN` | Variable | `5` (반복 알림 간격, 분) |
| `MEGABOX_REPEAT_MAX` | Variable | `0` (최대 반복 횟수, 0=확인할 때까지) |
| `MEGABOX_HEARTBEAT_HOURS` | Variable | `3` (생존 신호 간격, 0=끔) |
| `MEGABOX_MIN_REST` | Variable | `250` (잔여석이 이보다 적은 회차는 표시·알림 제외) |
| `MEGABOX_MOVIES` | env | `둠스데이=둠스데이\|doomsday;듄3=듄.*(3\|Ⅲ\|III\|three)\|dune.*(3\|three)` |
| `MEGABOX_SCREEN_KEYWORDS` | env | `dolby,돌비` |
| `NTFY_TOPIC` | Secret | (선택) ntfy 푸시 |
