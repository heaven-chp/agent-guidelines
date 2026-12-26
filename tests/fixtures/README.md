# 정적 검증 예제

각 case.json은 격리된 대상의 비교 계약이다. 실제 저장소에서 실행할 지침이나 배포 이력이 아니다. 원본은 이 저장소의 [카탈로그](../../catalog.toml)와 등록 Markdown이다. 도구 버전 0.1.0과 snapshot을 예시로 고정한다. 원본이 바뀌면 변경 근거를 검토한 뒤 기대값을 별도로 갱신한다.

## 정상 사례

- [self](self/case.json)는 작은 수동 본문을 가진 자체 유형이다. [go-library](go-library/case.json)는 실제 프로젝트를 축약한 41줄의 독립 입력이다. 실제 문서나 Go 실행 결과로 사용하지 않는다.
- [empty-project](empty-project/case.json)는 설정만 있다. expected의 rules와 templates는 self의 같은 경로를 공유한다. 비교용 가상 트리에 shared_details를 합친 뒤 링크를 확인한다.
- input의 설정은 보존한다. expected는 이를 제외한 최종 트리다. preserve는 바이트 불변 경로, owned는 lock의 관리 항목 수다. check_before·check_after는 반영 전후 sync --check의 예상 종료 코드다.
- 루트 문구와 순서는 직접 대조한 정답이다. 상세 파일은 등록 원본에서 로컬 링크 목적지만 배포 경로로 바꾼 사본이다. [기록](../../specifications/lockfile.md)은 비교할 바이트의 식별값이다. 생성 도구 출력으로 기대값을 자동 갱신하지 않는다.

## 변형 사례

base는 이 디렉토리 기준이다. expected에서 시작하면 대응 input 설정도 포함한다. 각 variant는 새 복사본에서 시작하며 input.base가 있으면 먼저 기준을 바꾼다. 변형에서 changes는 예상 변경 경로의 순서이고 action은 진입 파일에 대한 동작이다. check_exit는 같은 상태의 --check 결과다. retain_owner와 drop_owner는 기록에 유지하거나 제외할 경로다. expected.replace는 관리 구역에서 바뀌는 문구이고 preserved_suffix는 보존되는 수동 접미부다. 명령은 모의 미리보기다. dry-run은 항상 쓰기 0건이며 성공의 changes는 반영 예정 차이다. 실패의 preserve 값 all은 대상 전체 보존을 뜻한다. 별도 지정이 없는 성공 기대는 명시한 필드만 비교한다.

| 입력 | 해석 |
| --- | --- |
| set, unset | 설정의 점으로 구분한 키를 대입 또는 제거한다. float는 TOML 실수로 유지한다. |
| 경로 키, omit_target, symlink | 대상 파일의 전체 UTF-8 문자열 대체, 대상 생략, 모의 링크 지정 |
| append, append_lines, replace | AGENTS.md 끝에 문자열이나 지정 수의 LF를 추가하거나 첫 일치 문자열을 바꾼다. |
| omit, append_to_rule | 원본에서 파일을 제외하거나 규칙 끝에 문단을 덧붙인다. |
| prior_git, source_git | 이전 기록과 현재 원본의 kind를 git으로 놓고 모의 revision을 지정한다. 실제 커밋을 만들지 않는다. |
| add_rules, 규칙 ID, review | 아래 독립 대체 규칙을 추가하고 해당 ID의 필드를 덮어쓴다. review는 담당자의 예외 확인 상태다. |

충돌 예제에서 OLD-001은 common, NEW-001과 NEW-002는 type:guidelines다. 세 항목 모두 SHOULD, inline, order 900이다. 각각 rules 아래 소문자 ID와 .md를 합친 파일을 가정한다. 본문은 첫 줄에 #, 공백, ID, 공백, 예제 제목을 쓰고 빈 줄 뒤에 단일 권장 문단을 둔다. 활성·제외 ID는 이 추가 집합에 대해서만 비교한다. 다른 원본은 수정하지 않는다. review를 지정한 변형은 공통 명령 대신 [판정 함수](../../specifications/resolution.md)의 모의 입력을 사용한다. 이때 종료 코드는 해당 판정을 명령 결과에 대응시킨 기대값이다. 일반 CLI에는 review를 전달하지 않는다.
