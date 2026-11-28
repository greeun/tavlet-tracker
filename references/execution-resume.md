# 중단 후 재개

`SKILL.md` 「활성화 흐름」 12단계의 보조 문서다. **실행 도중 세션이 끊겼거나 컨텍스트를 리셋해 런을 이어받는 세션은 이 파일과 `{RUN_DIR}/execution_state.md` 를 가장 먼저 읽는다.** 정상 실행에서는 읽지 않는다. `execution_state.md` 의 형식과 `기준선` 규칙은 `SKILL.md` 12단계가 정본이다.

**재개 순서.** 실행 도중 세션이 끊기거나 컨텍스트를 리셋해야 하면, 재개하는 세션은 **`execution_state.md`를 가장 먼저 읽는다.** `DONE` 항목은 **절대 재실행하지 않는다.** `FAILED`로 중단된 실행이면 `CANCELLED` 항목을 그냥 이어가지 않는다 — 실패 원문을 사용자에게 표면화하고 **11단계 승인 게이트로 돌아간다.** 중단은 의도된 정지이지 일시 중지가 아니다.

## `PENDING` 잔존 대조 (필수)

`PENDING` 항목이 하나라도 남아 있으면 — 그리고 `execution_state.md` 자체가 없는데 쓰기가 이미 나갔을 가능성이 있으면 — **그대로 실행하지 않는다.** 먼저 읽기 도구(`board_list_posts` · `board_get_post` · `board_list_tasks` · `board_list_comments` · `board_get_suggestion` · `board_list_release_candidates`)로 그 쓰기가 보드에 반영됐는지 확인한다. **어떤 도구로 무엇을 대조할 수 있는지는 `references/board-tool-contract.md` §3-1 이 정본이다** — 여기서 다시 나누지 않는다. 결과는 셋 중 하나다:

- **반영 확인** → 항목을 `DONE(<확인한 id/URL> · 사후 대조로 확정)`으로 고치고 건너뛴다.
- **미반영 확인** → 그 항목만 실행한다.
- **판정 불가** → 재실행하지 않는다. 항목을 `UNKNOWN(<판정 불가 사유> · 사용자 확인 필요)`로 적고 사용자에게 실행 여부를 묻는다. 답을 받으면 `DONE(<사용자 확인>)` 또는 실행으로 확정한다. 판정 불가가 나오는 자리는 **기준선이 없는 `board_add_comment`** 다 — 같은 본문 댓글이 원래 있었는지 모르면, 찾은 댓글이 이번 실행의 것인지 단정할 수 없고 그것을 반영으로 판정하면 거짓 완료 보고(C2 위반)가 된다. `board_create_suggestion` 은 `board_get_suggestion` 의 최신 제안이 승인한 `rationale` 과 같은지로 판정한다. `board_create_release_draft` 는 **판정 불가가 아니다** — 포함된 post 의 `affectedRelease` 와 `board_list_release_candidates` 소거로 확인한다. 참고로 초안이 이미 등록된 뒤의 재실행은 **409 가 아니라 400** 으로 막힌다 — 연결된 post 가 `affectedReleaseId` 를 이미 가지므로 `유효하지 않은 post 입니다(프로젝트 밖·미완료·기할당·병합됨)` 이 먼저 나온다(`services/releases.ts:426-434`). `version` 중복 409 는 그 검사를 통과한 **다른** post 묶음으로 같은 version 을 다시 낼 때의 얘기다. 어느 쪽이든 재실행 판단의 근거는 대조이지 서버 거절이 아니다.

확인 없는 재실행이 중복 post·중복 댓글을 프로덕션에 남긴다. 묻는 쪽이 언제나 옳다.
