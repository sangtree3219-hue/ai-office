# job-tracker — R&D 채용공고 수집·분류·누적 도구

**목표**: 채용 포털과 회사 채용 사이트에서 R&D 공고를 모으고, 사용자 프로필과 비교해 S/A/B/C로 분류한 뒤 누적 표로 보여 준다.
처음 설치할 때는 `SETUP_PROMPT.md`의 절차를 따른다.

## 반드시 지킬 것

1. 분류·연관성의 근거는 **`profile/profile.md`만**. 거기 없는 경험을 지어내지 않는다.
2. 분류 규칙은 **`config/criteria.md`**를 따른다. tier·area·job_family 값은 거기 적힌 것만 쓴다.
3. 직무군·분야·금지어는 `config/sources.yaml`의 `taxonomy`와 `criteria.md`가 같아야 한다. 한쪽을 바꾸면 다른 쪽도 바꾼다.
4. 키워드·회사·소스 설정은 `config/*.yaml`에서만 바꾼다. 코드에 박아 넣지 않는다.
5. 보안문자·로그인 요구·차단이 나오면 **우회하지 않는다**. 그 소스를 멈추고 `runs.json`의 `not_reached`에 적는다.
6. robots.txt에서 막은 경로는 수집하지 않는다. 새 소스를 붙이기 전에 robots.txt를 확인하고, 애매하면 사용자에게 묻는다.
7. 요청 간격(`defaults.request_interval_sec`, 기본 3초)과 하루 상한을 줄이거나 없애지 않는다.
8. `not_reached`는 숨기지 않고 쓴다.
9. 자동 실행(스케줄러)은 사용자가 요청할 때만 만든다. 기본은 앱의 '공고 갱신' 버튼으로만 돈다.
10. 사용자와는 한국어로, 쉬운 말로 이야기한다.

## 폴더 구조

```
profile/profile.md        분류의 유일한 근거
config/criteria.md        등급 기준, 열 작성 규칙, 연관성 문장 규칙
config/keywords.yaml      검색 키워드(core/adjacent/common/negative)
config/companies.yaml     회사명으로도 찾아볼 회사
config/sources.yaml       경로, Claude 호출, 직무군·분야, 소스별 설정, 점수 컷, 필터
scripts/
  collect_saramin.py        ① 사람인 목록
  collect_work24.py         ① 고용24 목록(사람인 제공 공고는 사람인 번호로 합침)
  collect_biospectator.py   ① 바이오스펙테이터 채용 게시판
  collect_company_sites.py  ① SK·삼성·LG 그룹 채용 사이트(고른 계열사만)
  score.py                  ②③ 이미 본 공고 제외, 키워드 점수로 후보 추리기
  fetch_detail.py           ④ 원문 수집(이미지 공고는 이미지 저장)
  classify.py               ⑤⑥ Claude로 자격 필터·분류·연관성 작성
  merge.py                  ⑦⑧ 병합, 다른 소스의 같은 공고 합침, 기존 행 재확인
  render.py                 ⑩ web/data.js 생성
  check.py                  자동 점검
  run_pipeline.py           위를 순서대로 실행 (--test, --from <단계>)
  retier.py                 기준이 바뀌었을 때 표의 등급만 다시 판정 (--tiers SABC)
  dedupe_now.py             표에 이미 있는 겹친 행 합치기
  app_server.py             앱(http://127.0.0.1:8125): 표 보기 + '공고 갱신' 버튼
web/index.html, runner.js   결과 화면, 갱신 버튼
data/postings.json          진행 중 공고(누적 표)
data/runs.json              실행 기록
data/seen.json              이미 검토한 공고 ID(다시 읽지 않기 위해)
data/archive/               내려간 공고 보관
data/work/                  실행 중간 산출물
logs/YYYY-MM-DD.log         실행 로그
```

## 파이프라인

```
① 목록 수집 → ② 새 공고만 남기기(seen.json·postings.json 제외)
→ ③ 키워드 점수로 후보 추리기 → ④ 후보 원문 수집
→ ⑤ 자격 필터 → ⑥ S/A/B/C 분류·연관성 작성(Claude)
→ ⑦ 기존 표와 병합 → ⑧ 기존 행 재확인(마감·조기 마감·마감일 변경)
→ ⑨ 저장 → ⑩ 화면 데이터 생성 → 자동 점검
```

마지막 실행 후 2일 이상 지났으면 사람인·고용24 목록을 그만큼 더 깊이 읽는다.

## Claude 호출 방식

- `claude -p --output-format json --permission-mode bypassPermissions --no-session-persistence --model <sources.yaml의 model> --allowedTools Read --add-dir <원문 보관함>`
- 프롬프트는 표준 입력으로 넣는다. `--json-schema`는 쓰지 않는다(출력이 비는 문제). 답에서 바깥 `{}`만 잘라 읽는다.
- 로그인이 만료되면 분류 단계가 실패한다. 실패는 로그와 `runs.json`에 남는다.

## 저장 형식

`postings.json`은 배열이고 한 행의 필드는:
`id, as_of, tier, company, role, url, area, job_family, deadline, edu, phd_pref, experience, docs, relevance, note, source`

- `id`: 소스 접두어 + 공고번호 (`sr` 사람인, `w24` 고용24, `bs` 바이오스펙테이터, `skc`·`ssc`·`lgc` 그룹 채용 사이트)
- `tier`: `"S 핵심" | "A 우선" | "B 검토" | "C 참고"`
- `deadline`: `YYYY-MM-DD` 또는 `"상시"` / `"채용시"`
- `edu`: `학사 이상…` / `석사 이상…` / `박사 이상…`으로 시작

## 수집 소스 메모 (2026-11 확인)

- 사람인, 고용24, 바이오스펙테이터: robots.txt 허용.
- 잡코리아, 인크루트, BRIC: robots.txt가 AI 수집기를 전체 차단 → 직접 수집하지 않는다. 고용24에 함께 나오는 공고로 받는다.
- recruiter.co.kr·ninehire 계열 회사 채용 사이트: 공고 데이터 주소가 robots.txt로 막힘 → 직접 읽지 않는다. `companies.yaml`의 `site_type`으로 표시해 회사명 조회로 대신한다.
- 사이트 구조는 바뀔 수 있다. 수집 건수가 갑자기 0이 되면 해당 `collect_*.py`의 선택자부터 확인한다.

## 매 실행 끝에 점검하는 것 (check.py)

- 모든 행이 형식을 지킨다(필수 필드, tier·직무군·분야 값, 날짜 형식).
- 마감 지난 행이 남아 있지 않다.
- 같은 공고가 두 행으로 들어가 있지 않다.
- 모든 `url`이 `https://`로 시작한다.
- `banned_words`가 결과에 없다.
