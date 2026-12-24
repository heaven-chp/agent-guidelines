# 로컬 규격 도구 사용법

Linux에서 Python 3.11 이상과 Git을 사용합니다. 기존 파일 교체와 신규 파일 복원에는 Linux의 renameat2와 이를 지원하는 파일시스템이 필요합니다. Python 패키지는 따로 설치하지 않습니다. 도구를 실행할 때는 규격 저장소 루트에서 시작하세요. 예시의 `TARGET`은 대상 Git 작업 트리의 루트, `SOURCE`는 카탈로그와 등록 원본이 포함된 로컬 Git 저장소의 루트입니다.

## 시작 전 확인

- 대상에서 `/.working/`을 Git 추적에서 제외하고 이 경로에 이미 추적 중인 파일이 없는지 확인합니다. 도구는 대상의 .gitignore를 편집하지 않습니다. 쓰기 잠금과 복구 자료는 `.working/agent-guidelines/` 아래에 둡니다.
- 기본 원본은 SOURCE의 현재 HEAD 커밋입니다. 커밋에 없는 파일은 읽지 않습니다. 자체 개발이나 격리된 예제에서는 init과 sync 양쪽에 `--snapshot`을 추가해 등록된 로컬 파일을 사용합니다. 배포용으로 검증한 커밋과 구별하세요.
- [초기 프로필](../specifications/profiles.md)은 self와 go-library입니다. go-library는 대상의 docs/README.md를 확인합니다. 기존 설정이 있다면 [설정 계약](../specifications/configuration.md)을 확인하고 동기화 단계부터 시작하세요.
- 적용은 [사용자가 승인한 범위](../governance/approval-policy.md)에서만 합니다. 계획 ID는 검토한 후보와 같은지 확인하는 값입니다. 명령이나 ID만으로 승인 범위가 확대되지 않습니다.

## 1. 설정 준비

처음 도입할 때 설정 후보를 확인합니다. `--name`은 논리 이름입니다. 아래는 Go 라이브러리 예시입니다.

```sh
python3 -B scripts/guide.py init --target "$TARGET" --source "$SOURCE" \
  --profile go-library --name example/library
```

출력된 TOML을 검토하고 해당 plan_id를 `INIT_PLAN_ID`에 지정한 뒤 같은 조건으로 적용합니다. 이 단계에서는 `.agent-guidelines.toml`만 만듭니다.

```sh
python3 -B scripts/guide.py init --target "$TARGET" --source "$SOURCE" \
  --profile go-library --name example/library \
  --apply --expect-plan "$INIT_PLAN_ID"
```

기존 설정과 의미가 같으면 주석과 표기를 유지합니다. 다르면 중단합니다. 프로젝트 설정은 사람이 관리하며 sync 실행 시 프로필 기본값을 다시 병합하지 않습니다.

## 2. 지침 동기화

다음 명령으로 변경 경로와 작업 유형을 확인합니다. `--json`을 추가하면 파일별 전후 해시와 계획 ID가 포함된 [결과 객체](../specifications/diagnostics.md)를 받을 수 있습니다.

```sh
python3 -B scripts/guide.py sync --target "$TARGET" --source "$SOURCE" --dry-run
```

새로 확인한 sync 계획 ID를 `SYNC_PLAN_ID`에 지정합니다. init의 ID는 사용할 수 없습니다. 계획 이후 상태가 바뀌면 다시 미리보기를 확인합니다.

```sh
python3 -B scripts/guide.py sync --target "$TARGET" --source "$SOURCE" \
  --apply --expect-plan "$SYNC_PLAN_ID"
```

변경 대상은 [관리 구역과 소유 파일](../specifications/ownership.md)입니다. 기존 수동 본문과 한 줄짜리 Claude import를 유지합니다. 상세 지침과 양식, [생성 기록](../specifications/lockfile.md)은 대상 저장소에 함께 보관합니다. 커밋, Push, PR은 별도의 승인 범위를 따릅니다.

## 3. 로컬 검증과 CI

```sh
python3 -B scripts/guide.py validate --target "$TARGET" --json
python3 -B scripts/guide.py sync --target "$TARGET" --source "$SOURCE" --check --json
```

validate는 실행 도구와 대상 파일만 있으면 됩니다. 현재 설정과 생성 기록, 관리 내용, 참조 파일, 분량을 확인합니다. sync --check는 지정한 원본의 예상 결과와 비교합니다. CI에서 두 검사의 결과를 구분하고 설정·진입 문서·상세 규칙·양식·기록이 바뀌어도 검사가 실행되도록 합니다. 도구가 없는 단독 체크아웃에서는 프로젝트가 별도로 갖춘 검사기의 적용 범위를 확인하세요.

| 종료 코드 | 판단과 대응 |
| --- | --- |
| 0 | 검사 성공 또는 정상 처리입니다. 미리보기의 changes는 아직 적용되지 않은 계획입니다. |
| 1 | sync --check에서 차이가 있습니다. remove-pending은 수동으로 검토할 제거 후보입니다. 도구가 삭제하지 않습니다. |
| 2 | 인수·입력·충돌·동시 실행·적용 실패 등입니다. 진단을 확인하고 문제를 해결한 뒤 다시 계획합니다. |
| 3 | 복구 확인이 필요합니다. 새 쓰기를 멈추고 아래 절차를 따릅니다. |

검사 도중 다른 적용이 시작됐다가 복원된 경우에도 일시적인 내용을 읽었을 수 있습니다. `E_CHANGED`가 나오면 동시 작업이 끝났는지 확인하고 검사를 다시 실행하세요. 적용할 때는 새 미리보기의 변경 내역과 계획 ID를 확인하세요.

## 중단 또는 실패

적용하기 전에 편집기 자동 저장과 다른 작성 작업을 중지하세요. 잠금은 같은 도구의 작업을 조정합니다. 교체 전부터 열린 파일에 외부 프로그램이 최종 확인 뒤 쓰면 해당 변경이 사라질 수 있습니다. renameat2를 지원하지 않는 환경에서는 교체와 역순 복원이 모두 실패해 미복구 상태가 남을 수 있습니다.

적용은 작업 트리별로 잠금을 잡고 파일별로 교체합니다. 여러 파일을 한꺼번에 원자적으로 교체하지는 않습니다. 오류가 발생하면 이번 실행으로 바뀐 내용이 그대로 남은 파일만 역순으로 복원합니다. 복원에 성공해도 최초 실행은 실패입니다.

1. E_BUSY이면 현재 실행 상태를 확인합니다. 잠금 파일을 임의로 지우지 않습니다.
2. E_RECOVERY이면 해당 작업 트리의 실행별 status.json과 journal.json에서 반영 경로, 이전·예정 해시와 백업 위치를 대조합니다. 백업에 사용자 자료가 포함될 수 있으므로 원문을 공유하지 않습니다.
3. 중단 시 남은 .guide- 임시 파일도 확인합니다. 교체 직전에 수정된 사용자 내용이 있을 수 있으므로 임의로 지우지 않습니다. 현재 파일을 이전 상태, 교체된 상태, 외부 변경으로 분류합니다. 외부 변경을 유지하고 미확인 상태에서 재실행하거나 기록을 삭제하지 않습니다.
4. 복원 전에 대상 식별값과 계획 ID, 백업의 경로와 SHA-256을 대조합니다. 다른 대상의 기록이거나 필요한 사본이 없거나 해시가 다르면 복원을 보류합니다.
5. 중단 후 자동 복구 명령은 제공하지 않습니다. 승인된 수동 복구에서 파일별 원래 내용·권한·존재 여부와 기록을 대조하고 복구 결과를 확인합니다. 미완료 기록이 남아 있으면 새 쓰기가 차단됩니다.

## Claude Code 시작 위치

Claude Code 2.1.353과 [2.1.358의 Go 시범 검증](../validation/reports/common-library/go/0.1.0/phase9-001.md)에서 관찰한 비대화형 세션에서 하위 디렉토리로 바로 들어가면 루트 CLAUDE.md를 찾고도 `@AGENTS.md`의 본문이 첫 요청에서 빠질 수 있습니다. 기본 방법은 저장소 루트에서 시작해 요청에 대상의 상대 경로를 지정하는 것입니다.

```sh
(cd "$(git rev-parse --show-toplevel)" && claude)
```

하위 작업 위치를 유지해야 한다면 [claude-project](../scripts/claude-project)를 선택할 수 있습니다. **신뢰하는 저장소에서 루트 AGENTS.md의 내용을 검토한 뒤에만 사용하세요.** 하위 경로에서 이 파일을 `--append-system-prompt-file`로 시스템 프롬프트에 직접 추가합니다. 루트에서는 추가하지 않습니다. 일반 `claude` 명령과 편집기 확장의 동작은 바뀌지 않습니다.

```sh
# 이 규격 저장소의 루트 또는 하위 디렉토리에서 실행
"$(git rev-parse --show-toplevel)/scripts/claude-project"

# 다른 프로젝트에서는 규격 저장소에 있는 실행 도구의 경로를 지정
"$HOME/project/agent-guidelines/scripts/claude-project" -p "현재 경로의 작업 규칙을 설명해 주세요."
```

- Linux에서 sh, git, cmp와 `claude` 실행 파일이 필요합니다. `command -v claude`로 확인하세요. 확장에 포함된 CLI만 있는 경우 확인한 실행 파일의 디렉토리를 해당 명령의 PATH 앞에 추가하세요.
- 현재 Git 루트에 읽을 수 있는 일반 파일 AGENTS.md와 단일 `@AGENTS.md` import인 CLAUDE.md가 필요합니다. 두 파일의 심볼릭 링크, 하위 경로의 CLAUDE.md, 별도 시스템 프롬프트 옵션과 `--bare`는 거부합니다. 사전 검사 실패는 코드 2이며 CLI를 호출한 뒤에는 그 종료 코드를 전달합니다.
- 단일 작업 트리에서 사용하세요. 하위 전용 AGENTS.md, CLAUDE.local.md, .claude 설정·규칙, 다른 작업 트리로 전환하는 옵션 등 추가 지침과의 조합은 검증하지 않았습니다. 파일 내 상대 링크는 저장소 루트 기준으로 확인하세요. 연결된 상세 문서는 필요할 때 직접 읽습니다.
- 이 도구는 sync 생성 대상에 포함되지 않습니다. 다른 CLI 버전을 도입할 때는 [검증 결과](../validation/matrix.md)와 같은 경로에서 본문 누락과 중복 여부를 다시 확인하세요.

## 도구 자체 검사

규격 저장소 루트에서 다음 명령을 사용합니다. [고정 예제](../tests/fixtures/README.md)를 대조하고 파일 교체와 실패 검사는 임시 저장소에서만 수행합니다. 실제 프로젝트를 테스트 대상으로 지정하지 않습니다.

```sh
python3 -B -S -m unittest discover -s tests -v
```
