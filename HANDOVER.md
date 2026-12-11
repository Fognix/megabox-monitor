# 인수인계: 메가박스 돌비시네마 회차 알림

> 작성일 2026-12-11 · 저장소 `Fognix/megabox-monitor` (public) · 브랜치 `main`

## 1. 한 줄 요약
메가박스 **대전신세계아트앤사이언스(brchNo `0028`) DOLBY CINEMA** 관에 **어벤져스: 둠스데이 / 듄: 파트 3** 회차 중
**잔여 250석 이상**인 회차가 새로 열리면 **텔레그램**으로 알려주는 감시기. GitHub Actions에서 약 1분 간격으로 돈다.

## 2. Windows 운영 인수인계 (2026-12-11 KST)

메가박스 예매 API가 GitHub 호스팅 러너에서 타임아웃되는 동안, API에 접속되는 Windows PC에서 모니터를 가동했다. Windows 작업 스케줄러의 `Megabox Monitor` 작업이 로그인 시 시작하며, 실패하면 1분 뒤 다시 시작한다. PC가 켜져 있고 Windows에 로그인된 동안 감시하며, 절전·종료 시에는 조회가 중단된다.

- 대전신세계아트앤사이언스(`0028`) DOLBY CINEMA의 **어벤져스: 둠스데이 / 듄: 파트 3**를 조회한다. 조회가 끝나면 기본 60초 뒤 다시 확인한다. 새 회차가 열리거나 기존 회차가 잔여 250석 이상으로 늘어나면 지정한 텔레그램 채팅에 알린다.
- Windows에서 실제 예매 조회와 상태 저장을 확인했다. 확인 당시 대상 회차 35개 중 잔여 250석 이상 회차는 0개였다. Telegram Bot API가 테스트 메시지 발송을 확인했고, 연결 후 스케줄러 작업과 Python 프로세스 1개가 실행 중인 것을 확인했다.
- 설정·상태·로그는 `%LOCALAPPDATA%\MegaboxMonitor\`에 있다. `config.json`에는 지정 채팅과 Windows 사용자 계정으로 암호화한 토큰이 있다. 운영 확인에는 `monitor.log`, 마지막 성공 시각에는 `megabox_state.json`의 `last_check`, 설치 진단에는 `telegram-setup-status.txt`를 사용한다. 이 디렉터리는 커밋하지 않는다.
- 텔레그램 설정 창은 인증 전에 Windows PowerShell의 `Microsoft.PowerShell.Security` 모듈 자동 로드가 실패해 중단됐다. 동일 토큰으로 Telegram 인증과 테스트 발송에 성공했다. 실행 스크립트에 모듈 경로를 지정하고, 토큰을 암호화해 저장한 뒤 작업을 재시작했다.

### Windows에서 다시 설치하거나 토큰 교체하기

저장소 루트에서 아래 명령을 실행한다. Codex 번들 Python이 없는 PC에서는 `-PythonPath`로 Python 3.9 이상 실행 파일의 절대 경로를 지정한다.

```powershell
powershell.exe -NoProfile -Sta -ExecutionPolicy Bypass -File .\windows\install-monitor.ps1
```

1. 설정 창에 BotFather에서 발급받은 토큰을 입력한다. 채팅 ID가 있으면 숫자로 입력한다. 비워두면 새로 표시되는 확인 코드를 지정한 봇의 1:1 채팅에 보내고 **Verify**를 누른다.
2. 테스트 메시지 `Megabox monitor: Telegram delivery test`가 도착하면 `Get-ScheduledTask -TaskName 'Megabox Monitor'`로 작업의 `Running` 상태를 확인한다.
3. 대화에 공유된 기존 토큰을 무효화하려면 BotFather에서 폐기·재발급하고, 새 토큰은 로컬 설정 창에만 입력한다. GitHub에 토큰이나 채팅 ID를 게시하지 않는다.

기존 GitHub Actions 워크플로는 아래에 기록된 방식으로 동작한다. 같은 봇을 Windows와 Actions 양쪽에서 사용하면 텔레그램 업데이트 수신이 서로 간섭할 수 있으므로 봇 하나는 한 실행 환경에서만 사용한다.

## 3. GitHub Actions 장애 기록 (2026-12-11 KST)
| 항목 | 상태 |
|---|---|
| 12/04 ~ 12/11 15:10 KST | 정상 동작 (실제로 새 회차·잔여석 변화 감지 확인) |
| **12/11 15:30 KST ~** | **메가박스가 GitHub 러너 IP 접속을 받지 않음 → 감시 불가** |
| 진단 (`probe.yml`) | 러너에서 메가박스 홈페이지조차 20초 타임아웃, 같은 러너에서 google.com 은 0.1초 정상 |
| 추정 원인 | 메가박스의 해외/클라우드 IP 차단, 또는 1주일간 1분 폴링으로 인한 차단 (미확정) |
| 현재 동작 | 자동 재시도 중 (실패 시 최대 10분 간격). 복구되면 텔레그램으로 ✅ 알림 |

### 다음 할 일 (택1)
1. **대기** — 일시 차단이면 자동 복구. 텔레그램 `/status` 로 🟢/🔴 확인.
2. **Oracle Cloud Free Tier (서울/춘천 리전) VM으로 이전** — 권장. 0원.
   - VM에 GitHub **self-hosted runner** 설치 → `monitor.yml` 의 `runs-on: ubuntu-latest` 를 `runs-on: self-hosted` 로 변경.
   - 또는 VM에서 `systemd`/`cron` 으로 `python3 monitor.py` 직접 실행 (`MEGABOX_LOOP_MINUTES` 크게, 상태 파일은 로컬 디스크).
   - 한국 클라우드 IP도 막혀 있을 수 있으니 먼저 VM에서 `curl -m 20 https://www.megabox.co.kr/` 로 확인.
3. **맥북에서 실행** — 가정용 IP라 차단 가능성 가장 낮음. 단 맥북이 켜져 있어야 함 (`launchd` 또는 self-hosted runner).

## 4. 구조
```
megabox-monitor/
├── monitor.py                      # 감시 로직 전체 (Python 표준 라이브러리만 사용)
├── .github/workflows/monitor.yml   # 주기 실행 (상시 감시)
├── .github/workflows/probe.yml     # 접속 진단용 (수동 실행)
├── windows/install-monitor.ps1    # Windows 작업 등록과 텔레그램 설정
├── windows/run-monitor.ps1        # Windows 상시 감시 실행
├── README.md                       # 사용자용 설명
└── HANDOVER.md                     # 이 문서
```

### 동작 흐름 (`monitor.py`)
1. `schedulePage.do` (POST JSON) 로 예매 오픈 날짜별 상영 목록 조회 (날짜 사이 1초 쉼)
2. 필터: 상영관명에 `dolby`/`돌비` + 영화명 정규식(둠스데이 / 듄…3) + 잔여석 ≥ `MEGABOX_MIN_REST`
3. 상태 파일의 이전 목록과 비교
   - 처음 보는 회차 → 🆕 알림
   - 기존 회차가 기준 미만 → 이상으로 증가 → 💺 알림
4. 텔레그램 처리: 새 구독자 등록, `✅ 확인` 버튼, 명령어, 반복 알림, 생존 신호
5. 상태 저장 → 다음 확인까지 대기 (기본 60초, 실패 시 지수 백오프 최대 600초)

### 실행 방식 (`monitor.yml`)
- 공개 저장소면 1회 실행 = **50분 루프**(1분 간격). 비공개면 1회만 확인.
- 실행 끝에 **다음 실행을 `workflow_dispatch`로 직접 띄움**(체인). 보조로 `cron: */30`.
  - GitHub cron은 신규 저장소에서 한동안 안 돌았음 → 체인이 주 동력.
- `concurrency: megabox-monitor` 로 동시에 1개만 실행.
- 상태는 **Actions 캐시**(`state/megabox_state.json`, key `megabox-state-<run_id>`)에 저장/복원.
- **멈추는 법**: Actions → megabox-monitor → `···` → *Disable workflow*.

## 5. 설정
### Secrets (Settings → Secrets and variables → Actions)
| 이름 | 용도 |
|---|---|
| `TELEGRAM_BOT_TOKEN` | 텔레그램 봇 토큰 (등록됨) |
| `TELEGRAM_CHAT_ID` | (선택) 고정 채팅. 없으면 봇에 `/start` 한 개인 채팅 자동 등록 |
| `NTFY_TOPIC` | (선택) ntfy 푸시 |

### Variables (모두 선택, 기본값)
| 이름 | 기본 | 설명 |
|---|---|---|
| `MEGABOX_BRANCH_NO` | `0028` | 지점 코드 |
| `MEGABOX_MIN_REST` | `250` | 이 잔여석 미만 회차는 표시·알림 제외 |
| `MEGABOX_INTERVAL_SEC` | `60` | 확인 간격(초) |
| `MEGABOX_REPEAT_MIN` | `5` | 미확인 알림 재전송 간격(분) |
| `MEGABOX_REPEAT_MAX` | `0` | 최대 재전송 횟수 (0 = 확인할 때까지) |
| `MEGABOX_HEARTBEAT_HOURS` | `3` | 무음 생존 신호 간격 (0 = 끔) |

코드 내 환경변수(필요 시 workflow `env`에 추가): `MEGABOX_MOVIES`(이름=정규식;…), `MEGABOX_SCREEN_KEYWORDS`,
`MEGABOX_DAYS_AHEAD`(35), `MEGABOX_ERROR_ALERT_AFTER`(3), `MEGABOX_DOWN_REMIND_HOURS`(6), `MEGABOX_DEBUG`, `MEGABOX_DRY_RUN`.

## 6. 텔레그램 사용법
| 메시지 | 의미 |
|---|---|
| 🆕 … 새 회차 N개 오픈! | 새 회차. 영화별 전체 목록 중 새 회차가 **굵게+밑줄** |
| 💺 … 잔여석 증가 | 기존 회차가 250석 이상으로 늘어남 |
| 🔔 다시 알림 (N번째) | `✅ 확인` 누를 때까지 5분마다 |
| 🟢 감시 중 (무음) | 3시간마다 생존 신호. **3시간 넘게 안 오면 감시가 멈춘 것** |
| ⚠️ 메가박스 접속 장애 / ✅ 복구 | 장애당 1회 + 6시간마다 무음 리마인드 |

명령어: `/status` 상태 · `/list` 현재 목록 · `/ok` 반복 알림 끄기 (최대 1분 내 응답)

## 7. 운영 팁 / 알려진 이슈
- **메가박스 API는 비공식**. 응답 필드: `megaMap.movieFormList[]` (`movieNm`, `theabExpoNm`, `playDe`, `playStartTime`, `restSeatCnt`, `totSeatCnt`, `playSchdlNo`), `megaMap.movieFormDeList[]`(오픈 날짜). 사이트 개편 시 깨질 수 있음.
- 시간 표기 `25:30` 은 메가박스식 심야(다음날 01:30).
- 회차 ID는 `playSchdlNo`. 지난 날짜 회차는 상태에서 자동 삭제.
- 첫 실행(상태 없음)은 기준선만 저장하고 알림 안 보냄. 캐시를 지우면 다시 기준선부터.
- 실행 중인 job은 시작 시점의 secret만 읽음 → secret 변경 후엔 실행 취소 후 *Run workflow*.
- 수동 *Run workflow* 시 `summary` 체크 → 현재 목록을 텔레그램으로 1회 전송.
- 무료 조건: 공개 저장소 Actions 무제한. 단 60일간 커밋이 없으면 GitHub가 cron을 끔(체인 방식엔 영향 적음). Actions를 24시간 폴링에 쓰는 건 GitHub 약관 취지와 맞지 않음 → 장기 운영은 VM 이전 권장.
- 자동 예매는 미구현 (결제 인증 필요 + 메가박스 약관상 매크로 금지).

## 8. 이력
| 날짜 | 내용 |
|---|---|
| 12/03 | `Fognix/Claude` 작업 브랜치에서 최초 개발 → 개인 파일이 있는 저장소라 전용 저장소로 분리 |
| 12/04 | 텔레그램 연동, 250석 필터, 영화별 표시, 반복 알림·생존 신호·명령어, 체인 실행 |
| 12/11 | 메가박스 접속 차단 발생 → 장애 처리(1회 알림·백오프·복구 알림), 진단 워크플로 추가 |

> 참고: `Fognix/Claude` 의 `claude/inspiring-bell-poy03h` 브랜치에 초기 버전이 남아 있음 (예약 실행 안 됨, 삭제해도 무방).
