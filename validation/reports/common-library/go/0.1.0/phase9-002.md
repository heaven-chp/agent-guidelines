# phase9-002 · Go 시범 적용 후속 검증

2026-12-25 KST · 규격 0.1.0 · [이전 결과와 입력](phase9-001.md) · [환경별 판정](../../../../matrix.md)

Go 작업본에서 수정한 경로는 .github/workflows/ci.yml과 docs/workflows/development.md 두 곳이다. 실제 규격 도입, Go 커밋, 원격 실행과 게시는 제외했다. 규격 원본은 이 보고서를 처음 포함한 로컬 커밋으로 식별한다. 이후 HEAD가 바뀌어도 같은 버전의 다른 커밋은 자동으로 대체할 수 없다.

## 경로 필터와 Claude 실행

| 검사 | 관찰 | 판정 |
| --- | --- | --- |
| P9-31 · push와 pull_request | 각각 경로 패턴 13개에서 15개로 확대했다. 기존 7개 경로와 중첩 양식 1개가 모두 일치하고 유사 이름·임시 경로 3개는 제외됐다. | PASS · 정적 검사 |
| P9-39 · V04 | 실제 Go 루트와 database, database/redis, utility에서 [실행 도구](../../../../../scripts/claude-project)를 모의 CLI로 검사했다. 4건 모두 위치·인자·종료 코드가 유지됐고 하위에서만 루트 지침을 전달했다. | PASS · 인자 전달 |
| P9-39 · 실행 환경 | database/sql에서 확장에 포함된 CLI의 디렉터리를 해당 호출의 PATH에 추가해 실행 도구로 버전 2.1.358을 확인했다. Go 문서 검사 22개가 통과했다. | PASS · 실행 경로 |

PyYAML BaseLoader로 이벤트별 paths를 읽어 기존 진입 파일 두 곳, 문서, 검사기, 설정, 규칙, lock, 양식 경로를 각각 대입했다. 제외 대조군은 .agent-guidelines.toml.bak, .agent-guidelines-extra/lock.json, .working/tmp.md다. 실제 GitHub Actions 실행과 공통 CLI의 CI 통합은 미실시다. 경로 필터는 검사 시작 조건만 다룬다.

기본 Claude 하위 실행의 본문 누락은 여전히 지원 제한이다. [실행 조건](../../../../../docs/guide.md)을 따르고 신뢰한 루트 지침에서만 사용한다. 새 모델 호출은 하지 않았다. 본문 전달 근거는 이전의 격리 세션 결과다.

## Beego · P9-35~36

같은 A0·A1의 examples/beego를 Go 작업본과 대조했다. Go 1.27.5에서 별도 사본으로 모듈 프록시를 통해 의존성을 준비했다. 컴파일에 필요한 파일만 내려받은 첫 검사에서는 purego 모듈 정보가 없어 전체 무결성 확인이 중단됐다. 같은 모듈에서 `go mod download`를 마친 뒤 A0·A1 각각에서 다음을 실행했다.

```sh
export GOWORK=off GOTOOLCHAIN=local GOPROXY=off GOFLAGS=-mod=readonly
go mod verify
go test -tags=integration -count=1 -run '^$' -exec=true ./...
```

양쪽 모두 무결성 확인과 컴파일 종료 0, 모듈 파일 변경 0건이다. 무결성은 PASS, 컴파일은 COMPILE_ONLY로 판정했다. 테스트 본문 실행은 0건이고 Docker·MySQL·PostgreSQL 통합 동작은 NOT_RUN이다.

## 규격 원본 · P9-09~12

규격 저장소의 자체 설정은 개발용 snapshot으로 유지한다. 배포에 사용할 때는 아래 명령으로 식별한 커밋을 별도 경로에 체크아웃한 뒤 [도구 사용법](../../../../../docs/guide.md)에 따라 Git 원본으로 지정한다.

```sh
git log -1 --diff-filter=A --format=%H -- validation/reports/common-library/go/0.1.0/phase9-002.md
```

기존 임시 원본으로 만든 대상은 같은 버전의 revision 변경을 거부한다. 새 도입 검증은 적용 전 사본에서 시작한다. 이전 후보의 lock을 삭제하거나 덮어쓰지 않는다.
