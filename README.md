# agent-guidelines

여러 프로젝트에서 AI 에이전트가 따를 개발 규칙과 작업 절차를 설계하는 저장소입니다.
같은 규칙을 여러 저장소에서 따로 수정하는 부담을 줄이고, 프로젝트마다 다른 빌드·테스트 방법은 각 저장소에서 관리하는 것이 목표입니다.

## 설계 원칙

- 승인 범위, 기존 변경 보호, 구현·테스트·리뷰의 공통 기준은 한 곳에서 관리합니다.
- 각 프로젝트는 사용하는 언어와 프로젝트 유형에 맞는 규칙을 선택합니다.
- 작업에 필요한 지침은 프로젝트 안에 두어 이 저장소를 함께 내려받지 않아도 읽을 수 있도록 합니다.

## 현재 사용 범위

이 저장소를 편집할 때는 [에이전트 작업 지침](AGENTS.md)을 따릅니다.
공통 규칙은 아래 문서에서 확인할 수 있습니다. [로컬 도구 사용법](docs/guide.md)에 따라 한 저장소의 설정을 준비하고 지침을 동기화할 수 있습니다.
도구는 Git에 커밋하거나 원격에 게시하지 않습니다.

Linux에서 Python 3.11 이상과 Git을 준비하고 이 저장소 루트에서 실행합니다.
아래 명령은 도움말과 격리된 예제의 변경 계획을 보여 줍니다. 예제에 직접 적용하지 마세요.

```sh
python3 -B scripts/guide.py --help
python3 -B scripts/guide.py sync --target tests/fixtures/go-library/input --source . --snapshot --dry-run
```

| 확인할 내용 | 규칙 원본 |
| --- | --- |
| 어떤 작업까지 진행할 수 있나요? | [사용자 승인 범위](governance/approval-policy.md) |
| 규칙이 충돌하거나 권장 방법을 쓸 수 없으면 어떻게 하나요? | [우선순위](governance/precedence.md) · [예외 적용](governance/exceptions.md) |
| 기존 변경과 작업 자료를 어떻게 보호하나요? | [변경 범위와 기존 작업 보호](rules/general.md) |
| 문서에 어떤 정보를 남기나요? | [문서와 주석](rules/documentation.md) |
| 무엇을 근거로 완료를 판단하나요? | [검증과 완료 보고](rules/verification.md) |

## 에이전트에게 작업을 맡길 때

[작업 배정과 결과 인수](agents/orchestration.md)에서 전체 흐름을 확인할 수 있습니다.
[역할과 독립성](agents/roles.md), [작업 권한](agents/permissions.md)을 확인한 뒤
[위임 기준](agents/delegation.md)에 따라 담당자와 완료 조건을 정합니다.

| 상황 | 참고 문서 |
| --- | --- |
| 여러 작업을 동시에 진행할 때 | [병렬 실행과 공유 자원](agents/parallelism.md) |
| 작업이 중단되거나 담당자가 바뀔 때 | [실패·중단과 재할당](agents/failure-handling.md) |
| 독립 리뷰에 필요한 자료를 고를 때 | [작업 자료와 독립 판단](agents/context-management.md) |

[작업 지시서](templates/agents/assignment.md), [결과서](templates/agents/result.md),
[인수인계서](templates/agents/handoff.md)는 대화에서도 사용할 수 있습니다.

## 개발과 릴리스

[개발 단계 선택](workflows/development.md)에서 요청에 필요한 단계와 종료 조건을 확인합니다.
양식은 프로젝트에 맞게 작성하는 예시입니다.

| 작업 | 절차 | 양식 |
| --- | --- | --- |
| 작업 준비 | [이슈](workflows/issue.md) · [브랜치](workflows/branch.md) | [이슈 본문](templates/workflows/issue.md) |
| 변경 게시 | [커밋](workflows/commit.md) · [Push](workflows/push.md) | [커밋 메시지](templates/workflows/commit.md) |
| 변경 통합 | [PR](workflows/pull-request.md) · [CI](workflows/ci.md) · [병합](workflows/merge.md) | [PR 본문](templates/workflows/pull-request.md) |
| 버전 관리 | [지원 정책](governance/support-policy.md) · [릴리스](workflows/release.md) · [복구](workflows/recovery.md) | [릴리스 안내](templates/workflows/release.md) · [복구 기록](templates/workflows/recovery.md) |

## 설정과 배포 명세

[프로젝트 설정](specifications/configuration.md)과 [초기 프로필](specifications/profiles.md)에서 지원하는 두 조합을 확인합니다.
[카탈로그](catalog.toml)에 등록한 규칙과 양식은 [등록 기준](specifications/catalog.md)과
[선택·충돌 판정](specifications/resolution.md)을 따릅니다.

[출력 형식](specifications/rendering.md), [기존 파일 보호](specifications/ownership.md),
[생성 기록](specifications/lockfile.md), [오류와 반환값](specifications/diagnostics.md)은 동기화 도구의 구현 기준입니다.
[정적 예제](tests/fixtures/README.md)에는 구현 결과와 비교할 입력과 기대 결과가 있습니다.

## 검증

[회귀 테스트](tests/README.md)와 [시나리오별 검증 절차](validation/README.md)를 확인하세요.
[환경별 결과](validation/matrix.md)에서 실행한 후보와 적용 범위를 구분합니다.

## 라이선스

[Apache License 2.0](LICENSE)
