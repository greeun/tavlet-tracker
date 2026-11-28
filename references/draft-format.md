# 초안 규약 — `drafts_v<n>.md`

쓰기 초안의 형식·검증·스크럽 규약이다. **직접 경로(오케스트레이터, 7단계)와 하네스 경로(Generator, 8단계)가 같이 따른다.** 아래에서 "정찰 결과"는 직접 경로면 6단계에서 실제로 조회한 반환, 하네스 경로면 `spec.md` §6 이다. 도구 인자·enum·길이 상한의 정본은 `references/board-tool-contract.md` 다.

## (c) 쓰기 단위별 4종 세트

각 초안은 반드시 이 형식이다:

```
## 쓰기 <n>: <도구명>
- 대상: <보드명/URL 또는 postId>   (공개 보드면 [공개면] 표기.
         board_create_release_draft 이면 [반환 id만 · 재조회 수단 없음] 도 함께 표기
         — 이 표기가 그대로 미리보기로 간다)
- 인자: <전송될 정확한 JSON — 생략·요약 없이 전문>
- 증거 출처: <각 사실을 어디서 얻었는지 — 파일 경로 / 명령 / 커밋 해시>
- 선행 조건: <이 쓰기 전에 성공해야 하는 쓰기 번호. 없으면 "없음">
```

**본문 품질 요건:** post 본문 · 각 task 의 detail · comment 본문 각각에 **검증 좌표 최소 1개**(파일 경로·가능하면 `파일:라인` / 커밋 해시 / 실행 명령과 출력 / 에러 원문).

**증거는 세션 사실에서만 가져온다.** 부족하면 세션 아티팩트에서 직접 재확인한다 — 파일 Read, `git log --oneline -n <N>`, `git show --stat <hash>`, `git cat-file -e <hash>^{commit}`. **없는 증거를 만들지 않는다.** 없으면 "미검증"으로 명시하고 그 결과 주장을 그만큼 약화시킨다.

**품질 기준:** 좌표 없는 결과 주장은 완성된 문장이 아니라 미완성 산출물이다. 모든 주장에는 3개월 뒤의 독자가 그 주장을 검증할 수 있는 좌표를 함께 둔다. 과장하지 말고, 실패와 미검증을 지우지 않는다.

## (d) 계약 검증 — 스크립트로 돌린다. 눈으로 대조하지 않는다

```
python3 {SKILL_ROOT}/scripts/validate_drafts.py {RUN_DIR}/drafts_v<n>.md \
    --board-visibility <정찰 결과의 boardVisibility, 없으면 UNKNOWN>
```

이 검증기가 `board-tool-contract.md` 의 계약을 결정론적으로 판정한다 — 필수 필드, enum 철자, task status(TODO/DOING/DONE/DROPPED) vs post status(OPEN/UNDER_REVIEW/PLANNED/IN_PROGRESS/DONE/DECLINED) 집합 혼동, `board_set_status` 의 status·columnId **배타**, `board_create_post` 의 tagNames(**이름**) vs `board_create_suggestion` 의 tagIds(**id**) 비대칭, projectId 자리의 project slug, §4 길이 상한 전건, 4종 세트 형식, read-back 불가 1종(`board_create_release_draft`)의 표기, `board_create_suggestion` 의 서버에 없는 `duplicates` 인자, `internal` 의 타입. `--board-visibility` 를 넘기면 공개·미상 보드 댓글의 `internal` 누락도 WARN 으로 잡는다.

**ERROR 가 0 이 될 때까지 고친 뒤에야 다음으로 간다.** WARN 은 자동 실격이 아니지만 **각 항목에 대해 고칠지 남길지 판단하고 그 판단을 기록한다.** 검증기가 `VALIDATOR_ERROR` 로 끝나면 그 원문을 기록한다 — 검증기가 죽은 것을 "통과"로 읽지 않는다.

**스크립트가 보지 못하는 것은 직접 대조한다.** 검증기는 값의 *형식*만 안다:
- `categoryIds`·`tagIds` 값이 `board_get_taxonomy` 반환에 **실제로 존재**하는가
- `columnId` 값이 `board_list_statuses` 반환에 **실제로 존재**하는가
- 대상 `boardId` 가 `board_list_boards` 반환에 **실재**하는가
- `projectId` 가 `board_list_boards` 반환의 **그 프로젝트의 DB id** 인가

전부 정찰 결과의 실제 조회 반환과 1:1로 맞춘다. 정찰 결과에 없는 값은 쓰지 않는다.

## (e) 스크럽

(d) 의 검증기가 `G7-LEAK` 로 잡는 기계 판정분 — PAT 접두사 `tvl_`·`hhb_`, `.env` 값 대입, API 키, Bearer 토큰, 커넥션 문자열, 개인 이메일, 사용자 홈 절대경로 — 은 **ERROR 0 이면 이미 처리된 것이다.** 홈 절대경로는 지우지 말고 **레포 상대경로로 치환**한다.

**그 위에 사람이 판단할 것이 남는다 — 정규식으로 잡히지 않는 항목이다.** 대상이 공개 보드면(`boardVisibility` 가 `PUBLIC`, 또는 값이 없어 안전 측 기본값으로 `PUBLIC`) 초안 본문 **전체**를 다시 읽고 미공개 내부 정보를 찾는다 — 내부 부채 상세 · 미공개 로드맵 · 고객명 · 내부 인력 배치. **`board_add_comment` 는 기본이 공개 댓글이다. 공개·미상 보드에서는 `"internal": true`(팀 전용)를 싣는다(계약 §3-2) — 그래도 팀 전용 댓글은 org 구성원 전체가 읽으므로 이 판단은 댓글에도 적용한다.**

스캔 대상과 발견·치환 내역을 기록한다. "스캔함"만 쓰지 말고 무엇을 찾았는지 쓴다.

## 안티패턴 — 하지 말 것

- 얕은 완료 선언 — post 는 있는데 본문이 "작업 완료" 한 줄, task 는 있는데 detail 이 전부 비어 있음, 다이제스트에 좌표가 하나도 없음.
- 세션에서 다루지 않은 task 를 상태 전이 대상에 포함.
- 전 task 가 닫히지 않았는데 post 를 DONE 으로 전이.
- 미리보기용 인자를 "요약"으로 대체 (= 승인 게이트 하드 FAIL).
- 계획(하네스면 spec.md)에 없는 쓰기 단위를 추가.
- 자축 요약. 사실만 보고한다.
