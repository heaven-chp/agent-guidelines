# 최초 설정 프로필

[프로필 스키마](../schemas/profile.schema.json)는 초기값을 정의한다. profile 값과 파일 이름이 같아야 한다. v1에서는 아래 두 등록 파일만 지원한다.

| 프로필 | 적용 대상 | 기본 문서와 제한 |
| --- | --- | --- |
| [self](../profiles/self.toml) | 규격 저장소 자체, guidelines, 언어 없음 | 문서 목록 비움, 공통 줄 수 제한 없음 |
| [go-library](../profiles/go-library.toml) | Go 라이브러리 | docs/README.md 존재 확인, 전체 80줄 이하 |

## init과 sync

1. 대상과 프로필을 명시하고 실제 저장소 용도를 대조한다. 두 프로필 모두 codex와 claude, 빈 frameworks, .working을 사용한다. init의 `--name`은 대상의 논리 이름이다. 생략하면 self는 agent-guidelines, go-library는 example/go-library를 제시한다. 이름을 경로로 사용하지 않는다. 기존 프로젝트에서 init을 다시 실행할 때는 설정의 `project.name`과 같은 값을 `--name`으로 지정한다.
2. profile 키를 제거하고 project.name을 채운다. 나머지 값을 그대로 펼쳐 [프로젝트 설정](configuration.md)으로 검증한다. 초기 TOML은 [자체 예제](../tests/fixtures/self/input/.agent-guidelines.toml)와 [Go 예제](../tests/fixtures/go-library/input/.agent-guidelines.toml)의 키 순서·표기를 따른다. 이름은 JSON 호환 TOML 기본 문자열로 이스케이프하고 UTF-8 LF로 끝낸다.
3. init 기본 동작은 설정 미리보기다. 승인된 `init --apply --expect-plan <ID>`에서 같은 프로필·이름·대상으로 [계획](lockfile.md)을 재계산하고 일치할 때만 없는 설정을 만든다. 기존 설정은 정규화 결과가 같으면 원본 바이트를 유지한다. 다르면 충돌을 보고하고 중단한다.
4. sync는 대상 설정만 읽는다. 프로필은 다시 병합하지 않는다. 대상 유형별 제한은 설정 계약에서 검사한다. self도 명시적인 스냅샷 선택 없이 미커밋 원본을 사용하지 않는다.

브랜치 전략과 커밋 형식, 실제 검사 명령, CI·릴리스 환경은 해당 프로젝트의 지침과 설정에서 확인한다. 프로필로 자동 실행이나 위임 권한을 부여하지 않는다.
