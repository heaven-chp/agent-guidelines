# 진단과 반환값

init은 [설정 후보](profiles.md)를 다룬다. sync는 --dry-run, --check, --apply 중 하나를 선택한다. 두 명령의 --apply는 각각 --expect-plan과 재계산한 [계획 ID](lockfile.md)가 일치해야 한다. 누락·형식 오류는 E_CONFIG의 invalid_arguments, 유효한 형식의 다른 ID는 E_CHANGED의 plan_mismatch다. validate는 원본 없이 대상의 설정·관리 범위·참조·분량을 확인한다. 원본과의 차이는 sync --check로 판단한다.

## 결과 객체

--json이면 표준 출력에 command, mode, status, plan_id, exit_code, changes, diagnostics가 있는 객체 하나를 쓴다. 계획이 없으면 plan_id는 null이다. 실제 변경만 path, scope, action, before, after, reason으로 표시한다. 작업은 create·insert·update·remove-pending으로 구분하고 경로순으로 정렬하되 기록은 마지막에 둔다. 오류가 있으면 적용하지 않는다.

진단은 code와 세부 reason, 해당하는 상대 path, field, rule_ids와 출처를 사용한다. 원문 값, 인증정보, 절대경로, 복구 자료는 노출하지 않는다. 같은 원인의 반복은 경로·필드·ID순으로 정리한다.

| 코드 | 대표 reason과 판정 |
| --- | --- |
| E_CONFIG | missing_field, invalid_type, unknown_field, unknown_value, unsupported_schema, invalid_version, invalid_path, missing_instruction, invalid_limit. 대상 설정과 프로젝트 참조 오류 |
| E_SOURCE | missing_source, missing_reference, invalid_catalog, version_mismatch, revision_mismatch. 원본 파일·등록·버전 오류 |
| E_RULE_CONFLICT | mandatory_conflict, dependency_missing, dependency_scope, dependency_cycle, invalid_override. 의존성·충돌·대체 오류 |
| E_OWNERSHIP | marker, lock, modified, collision, custom_import, encoding. 수동 영역·소유권 불명 |
| E_LIMIT | line_count. 생성 후보의 전체 줄 수 초과 |
| E_BUSY | active_writer. 활성 쓰기 잠금 |
| E_CHANGED | plan_mismatch. 계획이 일치하지 않거나 읽기 전후에 적용 실행 기록의 집합이 달라짐 |
| E_IO | read, write. 읽기 실패 또는 복원이 완료된 쓰기 실패 |
| E_RECOVERY | incomplete. 중단 흔적 또는 미복구 변경 |

## 계획 항목과 진단 위치

- before와 after는 범위가 block이어도 파일 전체의 SHA-256이다. 없는 파일은 null이다. 직전 구역의 소유 여부는 [생성 기록](lockfile.md)에서 별도 판정한다.
- 없는 파일은 create, 기존 AGENTS.md에 최초 구역을 넣으면 insert, 기존 관리 내용의 변경은 update다. AGENTS.md의 scope는 항상 block이며 나머지는 file이다. remove-pending은 같은 해시를 양쪽에 표시한다. [제거 보류](ownership.md)가 남아 있으면 --check는 drift다.
- 설정 오류는 누락 위치까지 점으로 연결한 field를 표시한다. 실행 의존성의 미등록 ID는 dependency_missing, 적용 대상 불일치는 dependency_scope, 순환은 dependency_cycle이다. 원인과 관련 ID를 함께 제시한다.
- import나 파일의 기존 소유권을 먼저 확인한다. 유효한 생성 기록에서 표시만 손상된 경우 marker, 표시가 남았으나 기록이 없거나 손상된 경우 lock, 정상 표시 안의 수동 수정은 modified다.

## 판정 우선순위

1. 복구 필요는 recovery-required와 종료 코드 3이다. 새 쓰기를 막는다.
2. 설정·충돌·입출력 등 일반 오류는 error와 2다. 비교 가능한 차이보다 우선한다.
3. sync --check의 비교 가능한 차이만 drift와 1이다.
4. 정상 검사·변경 없는 적용은 ok, 차이가 있는 미리보기는 changes, 적용 성공은 applied이며 모두 0이다.
