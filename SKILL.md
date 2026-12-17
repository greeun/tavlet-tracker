---
name: tavlet-tracker
description: 임의의 Claude Code 세션에서 한 작업을 tavlet 피드백 보드에 MCP board 도구로 등록·추적한다 — 중복 탐색, post 등록, task 분해·상태 갱신, 증거 기반 세션 댓글, 상태 전이, 분류 제안, 릴리스 초안. 모든 쓰기는 정확한 인자 미리보기와 사용자 승인을 거친다. MCP 등록은 프로젝트 단위로 분리한다. 트리거 — "tavlet 등록", "보드에 올려", "보드에 기록", "작업 기록", "tvl", "타블렛 보드", "post 등록", "task 상태 갱신", "세션 결과 보드 반영", "릴리스 초안", "tavlet", "log work to tavlet", "track work on tavlet board".
version: 1.5.0
---

# tavlet-tracker

이 세션에서 **실제로 수행한 개발 작업**을 tavlet 피드백 보드에 등록·추적한다. 접근 경로는 MCP 서버의 `board_*` 도구뿐이며, 그중 이 스킬이 쓰는 **16종**(읽기 9 · 쓰기 7)은 `references/board-tool-contract.md` 가 정한다(경로는 원격 `https://tavlet.io/api/mcp`, 등록은 `references/mcp-setup.md`). REST를 직접 호출하거나 **보드에 접근하는** 별도 스크립트를 만들지 않는다 — 그것은 승인 게이트를 우회하는 두 번째 쓰기 경로다. 예외는 둘이다. `scripts/validate_drafts.py` 는 네트워크도 `board_*` 호출도 없이 초안 텍스트만 읽는다. `scripts/tavlet_pat.py`(`tavlet-setup` 스킬이 부른다)는 인증 설치 도구로, 부작용이 **계정의 API 토큰(발급·폐기)과 이 장비의 MCP 설정·일정, 프로젝트의 `.tavlet.json`**에 그치고 보드에는 연결 시험용 읽기(`board_list_boards`) 하나만 한다(`references/mcp-setup.md` §2 0안). 기준은 "스크립트인가"가 아니라 **"부작용을 낼 수 있는가"** 다.

모든 쓰기는 프로덕션 `tavlet.io`에 대한 **되돌리기 어려운 부작용**이고, 대상 보드 중 일부는 **외부 독자가 읽는 공개 면**이다. 이 스킬은 "더 나은 글"이 아니라 **"등록해도 되는 글"** 을 만든다.

## 핵심 원칙

- **기계가 거르는 것과 사람이 정하는 것은 다르다.** 검증기와 하네스는 *근거 없는 문장*을 거른다 — 좌표 없는 결과 주장, 세션에서 관측되지 않은 사실, 도구 계약 위반, 시크릿 잔존. **"이 등록이 애초에 옳은 판단인가"** 는 조직 맥락·공개 정책·타이밍에 달려 있고 **사람만 결정할 수 있다.** 그래서 사용자 승인 게이트(G5)가 이 도메인의 human checkpoint다.
- **G5·G6·G7은 영구다.** 컨텍스트 한계가 아니라 **외부 시스템에 대한 부작용 권한** 문제이므로 모델이 좋아져도 제거 후보가 아니다.
- **증거 없는 기록은 기록이 아니라 오염이다.** 3개월 뒤 그 문장으로 아무것도 검증할 수 없다면 보드에 남길 이유도 없다.
- **실패와 미검증을 지우지 않는다.** 지운 실패는 다음 사람의 시간이다.

## 범위

**켠다:** 이 세션에서 한 작업을 tavlet 보드에 반영해야 할 때. 즉 **쓰기가 계획될 때만.**

**끈다:**
- Linear · Jira · GitHub Issues 등 **다른 트래커** 기록 요청.
- tavlet **앱 코드 구현·수정**, 보드 **UI·디자인**, tavlet 배포·릴리스 **발행**(이 스킬은 초안 생성까지만).
- 보드 **읽기 전용 질의**("이 post 뭐야?") → 읽기 도구를 직접 쓴다.

**이 스킬이 유일한 보드 등록 경로다.** tavlet 레포 안의 옛 파이프라인(`tavlet-board-*` 스킬 S0~S4·`/tav`)은 tavlet 커밋 `ff3fa1f`(2026-08-22)에서 삭제됐고, tavlet `CLAUDE.md` 는 보드 등록을 이 스킬로 대체한다고 기록한다. tavlet 레포에서 실행해도 핸드오프를 제안하지 않는다. 게이트 번호 G2(옛 핸드오프 게이트)는 하위 참조 보호를 위해 비워 두고 재사용하지 않는다. 커밋 트레일러 `[tv:<taskId>]` 는 요구하지 않는다.

## 경로 규약 — `SKILL_ROOT` · `RUN_DIR`

**`SKILL_ROOT`** — 이 `SKILL.md`가 있는 디렉터리의 절대 경로. 설치 위치는 사람마다 다르므로 **매 실행 해소한다:** `ls -l ~/.claude/skills/tavlet-tracker` 가 심링크면 `->` 뒤가 `SKILL_ROOT`다(정본은 https://github.com/greeun/tavlet-tracker 클론 경로). 한 실행 안에서는 한 형태로 통일한다.

**`RUN_DIR`** — 이번 실행의 런 디렉터리. 실행마다 `<세션 스크래치패드>/tavlet-tracker/<YYYYMMDD-HHMMSS>/` 로 새로 만든다(스크래치패드를 모르면 `mktemp -d` 의 절대 경로). **스킬 폴더 안에는 실행 산출물을 만들지 않는다.** 직접 경로의 산출물은 `drafts_v1.md`·`execution_state.md` 둘이다. 하네스 경로의 라운드 파일 규약은 `references/harness.md`.

## 활성화 흐름

**기본 경로 = 직접 경로(하네스 없음).** 오케스트레이터가 7단계에서 초안을 직접 쓰고 `validate_drafts.py` 로 ERROR 0 을 만든 뒤 곧바로 11단계 승인 미리보기로 간다. **Planner·Generator·Evaluator 하네스(8~10단계)는 두 경우에만 켠다** — (a) post URL 만 받아 **다른 세션의 작업을 소급 등록**하는 등 오케스트레이터에게 원천 사실이 없을 때, (b) post 여러 건을 한 번에 등록할 때. 켤 때는 `references/harness.md` 를 읽고 따른다. 근거: 2026-09-06 실측에서 세 역할은 넘겨받은 사실을 재확인해 옮겨 적는 일이 주 업무였고, 사실 1건 변경이 세 곳 동기화 비용을 만들었다. 안전은 게이트 G1·G3·G4·G5·G6·G7 이 담당하며 라운드는 안전 장치가 아니다.

1. **진입.** `/tvl <요청>` 또는 트리거 문구. "이 작업", "방금 그거" 류면 직전 대화 맥락을 재료로 삼는다. post URL이 오면 **마지막 세그먼트가 postId**다 (`/o/{org}/{ws}/{proj}/{boardId}/post/{postId}`). 여기서 **`SKILL_ROOT`·`RUN_DIR`을 먼저 확정한다.** `/tvl` 커맨드는 `commands/tvl.md`를 `~/.claude/commands/tvl.md` 로 심링크했을 때만 존재한다. 없으면 트리거 문구로 진입하고, 설치는 `references/mcp-setup.md` §6으로 안내한다.
2. **【G1】 MCP 연결.** `board_*` 도구가 세션에 없으면 `references/mcp-setup.md` 안내로 분기하고 **여기서 멈춘다 — 쓰기 경로에 진입하지 않는다.** 이 프로젝트가 아직 셋업되지 않았으면 **`/tvl-setup <보드 URL>`(`tavlet-setup` 스킬)** 을, 연결 오류가 401·`INVALID_API_TOKEN`·`AUTH_HEADER_REJECTED` 면 **`/tvl-setup 재발급`** 을 안내한다 — 토큰을 만들고 지우는 일이므로 이 스킬이 대신 실행하지 않는다. 있으면 `board_list_boards()` 스모크 테스트로 토큰·연결을 실증한다.
3. **(결번 — G2 폐기.)** 수행하지 않는다.
4. **【G3】 테넌트 확정.** `.tavlet.json` 로드(없으면 스키마대로 생성 제안 — gitignore 등재 확인 선행). `board_list_boards()` 반환에 대상 `boardId`가 **실재하는지** 대조하고 `baseUrl`·`boardVisibility`를 확정한다. **확정 전 쓰기 금지.**
5. **세션 사실 수집.** **실제로 수행·관측된 것만** 모은다 — 변경 파일 경로(가능하면 `파일:라인`), `git log --oneline -n` / `git show --stat <hash>`로 확인한 커밋 해시, 실제 실행한 명령과 출력, 에러 원문. 확인하지 못한 것은 **"미검증"으로 분류**하고 삭제하지 않는다. **추정 금지.** 1차 스크럽(G7)을 여기서 수행한다.
6. **【G4】 읽기 정찰.** `board_list_posts`를 **서로 다른 `q` 2회 이상** 호출하고 후보를 `board_get_post`로 본문 대조해 **신규/기존을 판정**한다. 반환의 `nextOffset` 이 null 이 아니면 아직 안 본 글이 있으므로 `offset` 으로 이어 읽거나 `q` 를 좁힌다 — 첫 쪽만 보고 "중복 없음"으로 판정하지 않는다. 필요하면 `board_get_taxonomy`(실제 카테고리·태그 id), `board_list_statuses`(실제 컬럼), `board_list_tasks`(현재 task 분포)를 조회한다. **이 정찰 없이 `board_create_post` 로 갈 수 없다.**
7. **초안 직접 작성.** 5·6단계 결과로 `{RUN_DIR}/drafts_v1.md` 를 쓴다 — 형식·검증·스크럽은 `references/draft-format.md`(도구별 4종 세트: 대상 · 정확한 인자 JSON · 증거 출처 · 선행 조건)와 `references/board-tool-contract.md` 를 따른다. 세션 사실에 없는 명령·출력은 만들지 않는다(요약이면 "요약(원문 아님)" 표기). `python3 {SKILL_ROOT}/scripts/validate_drafts.py {RUN_DIR}/drafts_v1.md --board-visibility <boardVisibility, 없으면 UNKNOWN>` 으로 **ERROR 0** 을 확인하고, `references/rubric.md` 의 C1(증거 구체성)·C2(세션 사실성)를 스스로 점검한 뒤 **11단계로 간다.**
8. ~ 10. **(하네스 경로만)** Planner → Generator → Evaluator 디스패치와 루프 제어. 상한 2 라운드, PASS 는 즉시 탈출. 절차는 `references/harness.md` 「하네스 단계」.
11. **【G5·G6·G7】 승인 게이트 — 필수·대체 불가.** 초안(직접 경로면 `drafts_v1.md`, 하네스 경로면 PASS 또는 최선 라운드의 초안)을 제시하되 쓰기 **각각**에 대해 **전송될 정확한 인자 JSON + 대상 보드명/URL**을 보여준다(**요약본 금지**, 아래 표). `baseUrl`이 localhost가 아니면 **"프로덕션 대상"**, `boardVisibility`가 `PUBLIC`(또는 미상)이면 **"외부 독자가 읽는 공개 보드"** 경고를 함께 표시하고 별도 확인을 받는다. 그 보드의 `board_add_comment` 는 `"internal": true`(팀 전용)를 기본으로 싣는다 — 사용자가 공개 댓글을 원해 뺄 때만 **"외부 독자가 읽는 공개 댓글"** 을 표기한다(`references/board-tool-contract.md` §3-2). `board_create_release_draft` 항목에는 **"반환 id만 · 재조회 수단 없음"** 을 표기한다. 스크럽 결과를 보고한다. **사용자의 명시 승인 이전에는 어떤 쓰기 도구도 호출하지 않는다.** 수정 요청이나 승인 후 인자 변경이 생기면 다시 미리보기한다.
12. **실행 → 사후 검증 → 보고.** 쓰기를 호출하는 유일한 주체는 **오케스트레이터(이 세션)** 이므로, 무엇이 실제로 실행됐는지 아는 주체도 여기뿐이다.
    - **【첫 쓰기 이전】 `{RUN_DIR}/execution_state.md` 초기화.** 승인된 쓰기 **전건**을 실행 순서대로 적고 전 항목을 `PENDING`으로 둔다. 재개하는 **다른** 세션이 읽을 파일이므로 형식을 바꾸지 않는다. 인자 JSON 에 `|` 가 흔히 섞이므로 표가 아니라 항목당 아래 4줄 블록으로 쓴다:

      ```
      ## <순번>. <도구명> — 대상: <boardId 또는 postId>
      상태: PENDING
      인자: <승인된 JSON 한 줄>
      기준선: <board_add_comment 항목만. **초기화 시점에는 반드시 "미기입"으로 두고, 그 항목을 호출하기 직전에**
               board_list_comments 에서 승인 본문과 같은 댓글의 개수(보통 0)를 세어 채운다. 그 외 항목은 "해당 없음">
      ```

      `기준선`은 재개 시 댓글 반영 여부를 판정하는 기준이다 — 같은 본문 댓글이 기준선보다 많으면 반영이다. 값이 없으면(`미기입`) 그 항목은 대조가 아니라 사용자 확인으로 간다. **초기화 시점에 미리 적지 않는다** — 호출 직전에 세야 실행 시점의 상태와 맞는다. **이 파일을 만들기 전에 첫 쓰기를 호출하지 않는다.** `PENDING`·`DONE`·`FAILED`·`CANCELLED`·`UNKNOWN`은 이 파일 안에서만 쓰는 실행 추적 라벨이며 board 의 task status(`TODO`·`DOING`·`DONE`·`DROPPED`)·post status 와 **다른 집합**이다 — 보드로 전송하지 않는다.
    - **실행:** 승인된 인자를 **그대로**, 의존 순서대로 호출한다. **각 호출 직후, 다음 호출 전에** 항목을 `DONE(<반환 id/URL>)` 또는 `FAILED(<반환 원문 그대로>)`로 갱신한다. 갱신 전에 세션이 끊기면 그 항목은 `PENDING`으로 남는다 — **`PENDING`은 "실행 안 됨"이 아니라 "실행 여부 미상"이다.**
    - **실패 판정:** 반환이 `isError`이거나 파싱한 JSON이 `{"ok": false, …}` 이면 **실패다**(`references/board-tool-contract.md` §0). 원문을 그대로 표면화하고 **중단** — 남은 항목을 전부 `CANCELLED`로 표시하고, 이미 실행된 것과 취소된 것을 분리해 보고한다.
    - **중단 후 재개:** 재개하는 세션은 `execution_state.md` 와 `references/execution-resume.md` 를 **가장 먼저 읽는다.** `DONE` 은 재실행하지 않고, `PENDING` 은 읽기 도구로 반영 여부를 대조한 뒤에만 손대며, `FAILED` 로 중단된 런은 11단계 승인으로 돌아간다. 확인 없는 재실행이 중복 post·중복 댓글을 프로덕션에 남긴다.
    - **사후 read-back — 쓰기 7종 중 6종이 가능하다.** `board_create_post`·`board_create_tasks`·`board_update_task_status`·`board_add_comment`·`board_set_status`·`board_create_suggestion`은 `board_get_post` · `board_list_tasks` · `board_list_comments` · `board_get_suggestion`으로 재조회해 승인 내용과 대조한다(댓글은 본문·`internal` 까지). **불일치는 숨기지 않고 그대로 보고한다.**
    - **read-back 불가 1종.** `board_create_release_draft`는 초안을 조회하는 도구가 **없다.** 반환된 id를 그대로 보고하고 **"재조회 수단 없음"을 명시**한다. `execution_state.md`에도 `DONE(<반환 id> · 재조회 수단 없음)`으로 적어 read-back 수행분과 구분한다. 재개 후 사용자 확인으로 확정된 항목은 반환 id 가 소실됐으므로 `DONE(id 미상 · 사용자 확인 · 재조회 수단 없음)`으로 적고, 없는 id 를 지어내지 않는다. 간접 확인(포함된 post 의 `affectedRelease` · `board_list_release_candidates` 소거)을 했다면 **간접임을 명시**한다. 도구별 수단은 `references/board-tool-contract.md` §3-1. **검증하지 않은 것을 검증했다고 보고하면 C2 위반이다.**
    - **보고:** postId · post URL · 실행/미실행 목록 · read-back 수행분과 "재조회 수단 없음" 항목의 분리 기재. **근거는 기억이 아니라 `execution_state.md`다** — read-back 대상도 이 파일의 `DONE` 항목에서 뽑고, 실행/미실행 구분도 이 파일의 상태값을 그대로 옮긴다. `UNKNOWN` 항목은 **"실행 여부 미상 · 사용자 확인 대기"** 로 별도 줄에 적고, 실행 또는 미실행 어느 쪽으로도 반올림하지 않는다.

**사용자 확인 게이트(전부 필수, 조용히 생략 불가):** (a) 4단계 테넌트 확정, (b) 11단계 쓰기 승인 + 프로덕션·공개면 확인.

## 안전 게이트

| # | 게이트 | 차단 조건 | 통과 조건 |
|---|---|---|---|
| **G1** | **MCP 연결** | `board_*` 도구가 세션에 없음 | `references/mcp-setup.md` 안내로 분기. **쓰기 경로 진입 금지.** 연결 후 `board_list_boards()` 스모크 테스트 성공 |
| ~~**G2**~~ | ~~tavlet 레포 핸드오프~~ | **폐기** — 판정 조건·핸드오프 대상이 tavlet `ff3fa1f` 에서 삭제됨 | 수행하지 않는다. 번호는 비워 둔다 |
| **G3** | **테넌트 확정** | 대상 org/board 미확정 | `.tavlet.json` 로드 또는 사용자 명시 + `board_list_boards()` 반환에 해당 boardId **실재 확인**. 확정 전 쓰기 금지 |
| **G4** | **중복 정찰 선행** | `board_list_posts` 조회 없이 `board_create_post` 시도 | 서로 다른 `q` **2회 이상** 조회 + 후보를 `board_get_post`로 본문 대조 + "신규/기존" 판정 근거 기록 |
| **G5** | **쓰기 승인 (human checkpoint · 대체 불가)** | 미리보기 없음 · 요약본 미리보기 · 승인 미수신 · 승인 후 인자 변경 | 쓰기 7종 각각에 대해 **전송될 정확한 인자 JSON + 대상 보드/URL**을 제시하고 명시 승인 수신 |
| **G6** | **프로덕션·공개면 확인** | `baseUrl`이 localhost가 아님(= 프로덕션 `tavlet.io`) 또는 대상 보드가 **공개 가시성** | 미리보기에 "프로덕션 대상"·"외부 독자가 읽는 공개 보드" 경고를 명시하고 **별도 확인** |
| **G7** | **비밀·개인정보 스크럽** | 초안 본문에 PAT(`tvl_`/`hhb_` 접두사)·`.env` 값·API 키·Bearer 토큰·개인 이메일·사용자 홈 절대경로·(공개 보드 대상 시) 미공개 내부 정보 잔존 | 미리보기 **이전에** 스캔하고 결과 보고. 잔존 시 하드 FAIL. 기계 판정분은 `scripts/validate_drafts.py` 의 `G7-LEAK` 전건, **공개 보드의 미공개 내부 정보는 사람 판단** |

**G6·G7이 함께 필요한 이유:** 이 스킬은 세션의 **에러 원문·로그·명령 출력**을 그대로 보드 본문으로 옮기고, 이 재료는 시크릿·토큰·개인정보를 자주 포함한다. `boardVisibility` 가 `PUBLIC` 이면 post 본문·task 를 외부 독자가 읽는다. 댓글은 `internal: true`(팀 전용, DEVELOPER↑)로 가릴 수 있어 공개·미상 보드에서는 그것을 기본으로 싣지만(§3-2), post 본문은 가릴 수단이 없고 팀 전용 댓글도 org 구성원 전체가 읽는다. 그래서 `internal` 여부와 무관하게 스크럽 게이트를 지난다.

**보드 가시성은 어떤 `board_*` 도구도 반환하지 않는다.** `board_list_boards`의 `kind`(`FEATURE`·`BUG`·`FEEDBACK`)는 보드 종류다. 정본은 `.tavlet.json`의 `boardVisibility` 이며, 값이 없으면 **`PUBLIC`으로 간주(안전 측 기본값)** 하고 사용자에게 확인한다. 근거는 `references/board-tool-contract.md` §가시성.

## 쓰기 도구 7종 × 승인 게이트 배치

**쓰기 7종은 예외 없이 이 배치를 따른다.**

**절차 불변식 — 라운드마다 검사하지 않는다.** 아래 셋은 초안마다 달라지는 값이 아니라 이 스킬의 **고정 절차**다. 오케스트레이터가 **런당 1회**, 11단계 미리보기를 구성할 때 확인한다. 깨지면 채점 문제가 아니라 **스킬 자체의 결함**이므로 멈추고 고친다.

- **(a)** 쓰기 7종 각각에 미리보기 단계가 절차상 존재한다 (아래 표)
- **(c)** 모든 호출이 명시 승인 **이후**로 배치되어 있다 (11·12단계)
- **(d)** 승인 후 인자가 바뀌면 **재-미리보기**한다 (11단계)

| # | 쓰기 도구 | 미리보기에 반드시 포함할 것 | 호출 시점 |
|---|---|---|---|
| 1 | `board_create_post` | 전체 `{ title, body, boardId, categoryIds?, tagNames? }` JSON + 보드명·보드 URL + 프로덕션/공개면 표기 | 승인 후 |
| 2 | `board_create_tasks` | 전체 `{ postId, items:[{title, detail?}] }` JSON (items **전건**, 요약 금지) | 승인 후 · post 생성 성공 후 |
| 3 | `board_update_task_status` | 전체 `{ postId, taskId, status }` JSON + 해당 task의 현재 상태 | 승인 후 |
| 4 | `board_add_comment` | 전체 `{ postId, body, internal? }` JSON (body **전문**) + 공개 범위 표기 — `internal: true` 면 **"팀 전용 댓글"**, 없으면 **"공개 댓글"**(공개·미상 보드에서 빼려면 사용자 요청과 G6 별도 확인 필요, §3-2) | 승인 후 |
| 5 | `board_set_status` | 전체 `{ postId, status }` 또는 `{ postId, columnId }` JSON + 현재 상태 + task 상태 분포 | 승인 후 · task 전이 후 |
| 6 | `board_create_suggestion` | 전체 `{ postId, rationale, categoryIds?, tagIds?, kindNote?, priority? }` JSON(`duplicates` 는 서버에 없는 인자다 — 중복 후보는 `rationale` 에 적는다). 실행 후 `board_get_suggestion` 으로 확인한다. **`categoryIds`·`tagIds` 가 둘 다 비면 서버가 거절하므로 그 상태로는 미리보기에 올리지 않는다** | 승인 후 |
| 7 | `board_create_release_draft` | 전체 `{ projectId, version, name?, body, entries:[{ title, body, type, postIds }] }` JSON + **"발행되지 않는 초안"** · **"반환 id만 · 재조회 수단 없음"** 표기 | 승인 후 |

**읽기 9종**(`board_list_boards` · `board_list_posts` · `board_get_post` · `board_get_taxonomy` · `board_list_statuses` · `board_list_tasks` · `board_list_release_candidates` · `board_list_comments` · `board_get_suggestion`)은 게이트 없이 자유롭게 호출한다.

## 참조 파일

경로는 전부 **`{SKILL_ROOT}/` 기준**이다. 서브에이전트에게 넘길 때는 절대 경로로 전개한다.

| 파일 | 언제 읽는가 |
|---|---|
| `references/board-tool-contract.md` | **항상.** 도구 16종의 정본 계약 + §0 오류 봉투 + §3-1 read-back 수단 + §3-2 댓글 공개 범위 |
| `references/draft-format.md` | 7단계 — 초안 4종 세트 · 검증기 실행과 id 실재 대조 · 스크럽 판단 · 안티패턴 (하네스 Generator 도 따른다) |
| `references/rubric.md` | 7단계 C1·C2 자기 점검 · 하네스 채점 |
| `scripts/validate_drafts.py` | 7단계 초안 검증(하네스면 Generator 제출 전·Evaluator 프로브 1). 계약·길이·enum·누출·증거 좌표를 결정론적으로 판정한다. 읽기 전용 — `board_*` 호출도 네트워크도 없다 |
| `references/execution-resume.md` | 12단계 **중단 후 재개 시 가장 먼저.** `PENDING` 잔존 대조 절차 |
| `references/harness.md` | **하네스 경로를 켤 때만.** 역할 분리 · 디스패치 주입 블록 · 라운드 파일 · 파일 핸드오프 · 컨텍스트 리셋 · 이터레이션 · 모델 가이드 · Evaluator 튜닝 |
| `references/planner-prompt.md` · `references/generator-prompt.md` · `references/evaluator-prompt.md` · `references/evaluator-calibration.md` | 하네스 경로의 Planner(7단계)·Generator(8단계)·Evaluator(9단계) 디스패치 시 |
| `references/mcp-setup.md` | G1 미연결 시 · 최초 설치·배포 시 |
| `commands/tvl.md` | `/tvl` 슬래시 커맨드 정본 소스. **이 파일만으로는 아무 효과가 없다** — `~/.claude/commands/tvl.md` 심링크(`references/mcp-setup.md` §6)를 만들어야 `/tvl`이 존재한다. 심링크 없이도 트리거 문구로 스킬은 활성화된다 |
