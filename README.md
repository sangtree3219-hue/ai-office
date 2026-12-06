# AI 사무실 (ai-office)

도트 그림 사무실에서 **AI 직원(Claude Code 에이전트)에게 말로 일을 시키고**, 결과를 **결재함 보고**로 받는 내 컴퓨터 전용 웹 앱입니다. 실험 노트 정리, 데일리 노트, 자소서 재료, 과제 채점, 채용공고처럼 대학원 생활에 흩어진 일을 한 화면에 모았습니다.

- 직원 한 명 = 직원 카드(`agents/*.md`) 한 장. 카드에 적은 역할·순서·규칙대로 일합니다.
- 파일 이동·삭제·코드 수정 같은 위험한 일은 직원이 직접 하지 않고 **결재함에 올려 사람이 승인**한 뒤에만 처리됩니다.
- 직원: 실험노트 담당, 자소서 봇, 채점 조교장(+채점 조교), 보안팀, 수리 담당, MD 감시 담당(준비 중), 채용공고 담당, 사장실 일일 업무

## 실행 방법

먼저 아래 **필요한 것**의 파이썬과 Claude Code(로그인까지)를 준비합니다. 명령은 모두 터미널(Windows는 PowerShell)에서 실행합니다.

**1. 내려받기**
```bash
git clone https://github.com/sangtree3219-hue/ai-office.git
cd ai-office
```

**2. 패키지 설치** (저장소 안에 가상환경 `.venv`를 만듭니다. 켜기 파일이 이 위치를 찾습니다)
```bash
# macOS
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
```powershell
# Windows
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

**3. 설치 스크립트** (한 번만)
```bash
.venv/bin/python install.py          # Windows: .venv\Scripts\python install.py
```
- 예시 볼트를 `my-vault/`로 복사하고, 직원 명부(`app/employees.json`)를 만들고, 직원 카드 7장을 `~/.claude/agents/`에 복사합니다.
- 같은 이름의 카드가 이미 있으면 건너뜁니다. 덮어쓰려면 `install.py --force` (원래 카드는 `.bak`으로 남음).
- 내 옵시디언 볼트를 쓰려면 `install.py --vault "<볼트 경로>"`.

**4. 점검**
```bash
.venv/bin/python tools/check.py      # Windows: .venv\Scripts\python tools\check.py
```
마지막 줄에 `모두 준비됨`이 나오면 됩니다.

**5. 켜기 · 끄기**
- macOS: `start-office.command` 더블클릭 → 브라우저에 `http://127.0.0.1:8126`이 열립니다. 끄기는 `stop-office.command`.
- Windows: `start-office.bat` 더블클릭. 끄기는 작업 관리자에서 `pythonw` 종료.

## 필요한 것

- **파이썬 3.10 이상**. 패키지는 `requirements.txt` (Pillow, pymupdf, openpyxl, PyYAML, requests, beautifulsoup4, lxml).
- **Claude Code** (Pro·Max 등 구독 계정). 설치 후 터미널에서 `claude`를 한 번 실행해 로그인합니다. AI 직원은 `claude -p --agent <직원 카드>`로 일하므로 로그인이 안 되어 있으면 AI 직원 일이 모두 '실패'로 끝납니다.
  - macOS: `curl -fsSL https://claude.ai/install.sh | bash`
  - Windows (PowerShell): `irm https://claude.ai/install.ps1 | iex`
- **API 키: 필요 없음** (Claude Code 로그인만 씀). 저장소에 키·비밀번호는 없습니다.
- 옵시디언: 없어도 됩니다. 앱이 볼트 폴더의 마크다운 파일을 직접 읽고 씁니다.
- 운영체제: macOS, Windows. 인터넷 연결(Claude Code, 자소서 봇의 웹 검색).

## 시험해 보기

입력 파일은 `examples/`에 있고, 붙여 넣을 문장과 자세한 순서는 [`examples/try-these.md`](examples/try-these.md)에 있습니다. AI 직원의 결과는 몇십 초~몇 분 뒤 **결재함**(사장실 서류함)에 보고로 옵니다.

| 입력 (`examples/`) | 기대 결과 |
|---|---|
| 사장실 **📅 일일 업무** (`demo-vault/데일리 노트/2026-12-04.md`) | 오늘 노트가 만들어지고, 체크 안 한 일 3개만 넘어옴 (AI 안 씀) |
| **실험노트 담당 → 실험 노트 열기** → `2026-12-03 반응 온도에 따른 수율 비교` → ✨ 정리 | 메모가 Purpose·Experiment·Result·Conclusion 양식의 개조식 보고서로 바뀜. 수치(62·81·74 %)는 그대로, 메모에 없는 수치는 만들지 않음 |
| **자소서 봇**에게 `try-these.md`의 경험 조각 | `my-vault/취업준비/자소서/1 소재/`에 STAR 소재 카드 1장 + 결재함 보고 |
| 사무행정팀 **채점 조교장** 책상에 `grading/HW0_문제지.pdf` + `grading/HW0_제출물.zip` 끌어다 놓기 | 학생 3명 채점 → `~/Downloads/HW0_채점결과.xlsx` (김예시 20점, 이예시 단면적 식 감점, 박예시 2번 0점). opus로 몇 분 걸림 |
| **채용공고 담당 → 채용공고 앱 열기** | `http://127.0.0.1:8125`에 [예시] 공고 7건이 S/A/B/C 등급으로 보임 |
| **보안팀**에게 `AI 사무실 오류 확인해줘` | 결재함에 결론·주요 내용·조치 필요 모양의 점검 보고 |

- 예시 공고·학생·학번은 모두 지어낸 것입니다. 채용공고 앱의 실제 수집(**공고 갱신**)은 `job-tracker/SETUP_PROMPT.md`대로 내 프로필을 설정한 뒤 합니다.

### 문제가 생기면

- **AI 직원 일이 '실패'** → 터미널에서 `claude`를 실행해 로그인 상태를 확인합니다 (로그인이 만료되면 다시 로그인).
- **화면이 안 열림** → 8126 포트를 다른 프로그램이 쓰는지 확인하고, `tools/check.py`를 다시 돌립니다.
- **macOS에서 `.command`가 안 열림** (zip으로 받은 경우) → 파일을 우클릭 → 열기, 또는 터미널에서 `bash start-office.command`.
- **처음 상태로 되돌리기** → `my-vault/` 폴더를 지우고 `install.py`를 다시 실행합니다.

## 수업 키워드

- **Dispersion**: 실험 노트·데일리 노트·자소서 재료·채점·채용공고처럼 여러 앱과 폴더에 흩어진 대학원 일을 사무실 화면 하나와 결재함 하나로 모읍니다.
- **Democratization**: 코딩 없이 직원 카드(마크다운) 한 장으로 AI 직원을 '채용'하고, 말로 일을 시키며, 내 연구·글쓰기 습관에 맞게 카드를 고쳐 개인화합니다.
- **Automation**: 일을 맡기면 Claude Code가 뒤에서(헤드리스) 처리하고 보고까지 올립니다. 위험한 일(이동·삭제·코드 수정)은 결재로 사람이 승인한 뒤에만 자동 처리됩니다.

## 폴더

```
app/          사무실 앱 (server.py 서버, static/ 화면, teams/grading/tools 채점 도구)
agents/       직원 카드 7장 (install.py가 ~/.claude/agents/ 로 복사)
job-tracker/  채용공고 앱 (빈 설정 + 예시 공고)
examples/     예시 볼트, 채점 예시, try-these.md
install.py    설치 · tools/check.py 점검 · start-office.* 켜기
```

---

작성자: 2026020474 박상현
