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

## 주기
- **공개 저장소**: 실행 한 번에 50분 동안 **1분마다** 확인, 다음 실행이 바로 이어받아 사실상 상시 감시 (Actions 무료·무제한)
- **비공개 저장소**: 무료 한도 보호를 위해 **30분마다 1회** 확인

공개/비공개는 실행 시 자동 감지합니다.

## 옵션
| 이름 | 종류 | 기본 |
|---|---|---|
| `MEGABOX_BRANCH_NO` | Variable | `0028` (대전신세계아트앤사이언스) |
| `MEGABOX_INTERVAL_SEC` | Variable | `60` |
| `MEGABOX_MIN_REST` | Variable | `250` (잔여석이 이보다 적은 회차는 표시·알림 제외) |
| `MEGABOX_MOVIES` | env | `둠스데이=둠스데이\|doomsday;듄3=듄.*(3\|Ⅲ\|III\|three)\|dune.*(3\|three)` |
| `MEGABOX_SCREEN_KEYWORDS` | env | `dolby,돌비` |
| `NTFY_TOPIC` | Secret | (선택) ntfy 푸시 |
