# AI 사무실 (ai-office)

도트 그림 사무실에서 **AI 직원(Claude Code 에이전트)에게 말로 일을 시키고**, 결과를 **결재함 보고**로 받는 내 컴퓨터 전용 웹 앱입니다. 실험 노트 정리, 데일리 노트, 자소서 재료 정리, 과제 채점, 채용공고 모음처럼 대학원 생활에 흩어진 일을 한 화면에 모았습니다.

- 내 컴퓨터 안에서만 돕니다 (`http://127.0.0.1:8126`). AI 일은 **Claude Code 구독**으로 하며 API 키를 쓰지 않습니다.
- 직원 한 명 = 직원 카드(`agents/*.md`) 한 장. 카드에 적은 역할·순서·규칙대로 일하고, 파일 이동·삭제 같은 위험한 일은 **결재함에 올려 사람이 승인**해야 합니다.

| 직원 | 하는 일 | 종류 |
|---|---|---|
| 실험노트 담당 | 짧은 실험 메모 → 실험 노트 양식(Purpose·Experiment·Result…) 보고서로 정리 | 화면 + AI |
| 자소서 봇 | 경험 조각 → STAR 소재 카드, 기업별 최신 자소서 문항 수집 | AI 직원 |
| 채점 조교장 (+채점 조교) | 제출물 zip + 문제지 → 채점 기준 작성, A·B 두 벌 독립 채점, 어긋난 칸만 재검토 → 엑셀 | AI 직원 (옥상 정원에 발령 중) |
| 보안팀 | 회사 앱의 실행 기록에서 오류를 찾아 원인 보고 | AI 직원 |
| 수리 담당 | 결재로 승인된 오류 한 건만 고침 (고치기 직전 자동 백업) | AI 직원 |
| MD 감시 담당 | 분자동역학(MD) 계산이 잘 도는지 확인 (준비 중) | AI 직원 |
| 채용공고 담당 | 채용공고 앱(`job-tracker/`)을 엶 — 공고 수집·S/A/B/C 등급 분류 | 앱 |
| 일일 업무 (사장실) | 옵시디언 데일리 노트를 화면에서 바로 체크·추가 | 화면 |

## 실행 방법

1. 저장소를 내려받습니다: `git clone <이 저장소 주소>` 후 그 폴더로 이동합니다.
2. 파이썬 패키지를 설치합니다 (가상환경 권장).
   - macOS: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`
   - Windows: `python -m venv .venv` → `.venv\Scripts\pip install -r requirements.txt`
3. 설치 스크립트를 한 번 실행합니다. 예시 볼트 준비, 직원 명부 작성, 직원 카드 7장을 `~/.claude/agents/`에 복사합니다.
   - macOS: `.venv/bin/python install.py`
   - Windows: `.venv\Scripts\python install.py`
   - 내 옵시디언 볼트를 쓰려면 `install.py --vault "<볼트 경로>"`
4. 점검: `.venv/bin/python tools/check.py` (Windows: `.venv\Scripts\python tools\check.py`) — 모두 ✅면 준비 끝.
5. 켜기: macOS는 `start-office.command`, Windows는 `start-office.bat` 더블클릭 → 브라우저에 `http://127.0.0.1:8126`이 열립니다. 끄기: macOS `stop-office.command`, Windows는 작업 관리자에서 `pythonw` 종료.

## 필요한 것

- 패키지: `requirements.txt` 참고 (Pillow, pymupdf, openpyxl, PyYAML, requests, beautifulsoup4, lxml). 파이썬 3.10 이상.
- **Claude Code**: 설치하고 로그인해 둡니다 (터미널에서 `claude` 실행 → 로그인). 직원은 `claude -p --agent <직원 카드>`로 일합니다. 구독 사용량이 조금 듭니다.
- API 키: 필요 없음 (Claude Code 로그인만 씀).
- 옵시디언: 없어도 됩니다. 앱이 볼트 폴더의 마크다운 파일을 직접 읽고 씁니다. 예시 볼트는 `my-vault/`에 복사됩니다.
- 운영체제: macOS, Windows.

## 시험해 보기

자세한 입력 문장은 [`examples/try-these.md`](examples/try-these.md)에 있습니다.

| 입력 (`examples/`) | 기대 결과 |
|---|---|
| 앱을 켜고 직원 책상의 **출근** | 직원이 걸어 들어와 책상에 앉음 |
| 사장실 **📅 일일 업무** (`demo-vault/데일리 노트/`) | 오늘 노트가 만들어지고, 어제 끝낸 일은 빠지고 남은 일만 넘어옴 |
| **실험노트 담당 → 실험 노트 열기** → `2026-12-03 반응 온도에 따른 수율 비교` → ✨ 정리 | 메모가 Purpose·Experiment·Result·Conclusion 양식의 개조식 보고서로 바뀜 (메모에 없는 수치는 만들지 않음) |
| **자소서 봇**에게 `try-these.md`의 경험 조각 | `my-vault/취업준비/자소서/1 소재/`에 STAR 소재 카드 1장 + 결재함 보고 |
| **채점 조교장**(옥상 정원 → 복귀) 책상에 `grading/HW0_문제지.pdf` + `grading/HW0_제출물.zip` 놓기 | 학생 3명 채점 → `~/Downloads/HW0_채점결과.xlsx` (김예시 20, 이예시 ≈ 단면적 공식 감점, 박예시 2번 0점) |
| **채용공고 담당 → 채용공고 앱 열기** | `http://127.0.0.1:8125`에 [예시] 공고 7건이 S/A/B/C 등급으로 보임 |
| **보안팀**에게 "AI 사무실 오류 확인해줘" | 결재함에 '결론·주요 내용·조치 필요' 모양의 점검 보고 |

- 채용공고 앱의 **공고 갱신**(실제 수집)은 먼저 `job-tracker/SETUP_PROMPT.md`대로 내 프로필·키워드를 설정해야 합니다. 예시 공고는 모두 지어낸 것입니다.
- 채점 예시의 학생·학번은 모두 지어낸 것입니다.

## 수업 키워드

- **Dispersion**: 실험 노트·데일리 노트·자소서 재료·채점·채용공고처럼 여러 앱과 폴더에 흩어진 대학원 일을 사무실 화면 하나와 결재함 하나로 모읍니다.
- **Democratization**: 코딩 없이 직원 카드(마크다운) 한 장으로 AI 직원을 '채용'하고, 말로 일을 시키며, 내 연구·글쓰기 습관에 맞게 카드를 고쳐 개인화합니다.
- **Automation**: 일을 맡기면 Claude Code가 뒤에서(헤드리스) 처리하고 보고까지 올립니다. 위험한 일(이동·삭제·코드 수정)은 결재로 사람이 승인한 뒤에만 자동 처리됩니다.

## 폴더

```
app/              사무실 앱 — server.py(서버·API), daily.py(일일 업무), expnote.py(실험 노트),
                  layout.py·art/draw.py(사무실 그림), static/(화면), teams/grading/tools(채점 도구),
                  employees.template.json(직원 명부 틀), fix_backup.py(수리 담당 백업 훅)
agents/           직원 카드 7장 (install.py가 ~/.claude/agents/ 로 복사)
job-tracker/      채용공고 앱 (빈 설정 + 예시 공고)
examples/         demo-vault(예시 옵시디언 볼트), grading(채점 예시), try-these.md(시험 입력)
install.py        설치 / tools/check.py 점검 / start-office.* 켜기
```

---

작성자: 2026020474 박상현
