# 도구 회귀 테스트

Linux의 일반 사용자로 저장소 루트에서 실행한다. Python 3.11 또는 3.12의 표준 라이브러리, Git, /proc, 파일 잠금과 renameat2를 지원하는 로컬 파일시스템이 필요하다. root에서는 일부 권한 검사가 생략된다. 전역 Hook이나 인증정보, 실제 원격을 사용하지 않는다.

## 실행 전

- `git ls-files -- .working` 출력이 비어 있고 `git check-ignore .working/phase7/probe`가 성공하는지 확인한다. .working과 하위 임시 경로는 심볼릭 링크가 아닌 실제 디렉토리여야 한다.
- 외부 Git 환경 변수가 없는 셸과 빈 임시 HOME을 사용한다. 도구가 Git 하위 프로세스에서 GIT_*를 제거하므로 시스템 Git 설정도 사전에 확인한다.
- [고정 예제](fixtures/README.md)는 읽기 전용으로 취급한다. 기존 단위·통합 검사는 .working/phase6, 확장 실험은 .working/phase7 아래의 실행별 디렉토리를 사용한다. 테스트 대상 경로를 실제 프로젝트로 바꾸지 않는다.

## PR과 main 검사

[CI](../.github/workflows/ci.yml)는 PR과 main Push에서 Python 3.11과 3.12를 각각 검사한다. 저장소 루트에서 다음 명령으로 문서와 자체 적용 상태를 먼저 확인할 수 있다.

```sh
python3 -B -S scripts/check-docs.py
python3 -B -S scripts/guide.py validate --target . --json
python3 -B -S scripts/guide.py sync --source . --target . --snapshot --check --json
```

[문서 검사기](../scripts/check-docs.py)는 Git 인덱스에 등록된 Markdown의 상대 파일 링크를 확인한다. 고정 예제 내부의 링크는 예제별 테스트에서 다룬다. 외부 URL과 문서 안의 제목 연결은 별도로 확인한다. 자체 동기화 검사는 현재 작업본을 사용하며, 고정 Git 원본의 독립 적용은 별도 검증한다.

## 실행

```sh
python3.11 -B -S -m unittest discover -s tests -v
python3.12 -B -S -m unittest discover -s tests -v
```

실행 파일이 PATH 밖에 있으면 해당 경로로 바꾼다. 특정 조건만 재현할 때는 다음 명령을 사용한다.

```sh
python3 -B -S -m unittest discover -s tests/integration -t tests -v
python3 -B -S -m unittest discover -s tests/failure -v
python3 -B -S -m unittest discover -s tests/concurrency -v
```

선택형 [Claude 실행 도구](../scripts/claude-project)는 `python3 -B -S -m unittest tests.integration.test_claude_project -v`로 검사한다. sh와 cmp가 필요하다. 테스트 전용 가짜 실행 파일로 인자·작업 경로·종료 상태와 사전 거부를 확인한다. 실제 모델 호출이나 로그인은 필요하지 않다.

순서 의존성 검사는 아래 명령을 시드 7과 71로 각각 실행한다.

```sh
python3 -B -S - 7 <<'PY'
import random, sys, unittest

def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item

cases = list(flatten(unittest.defaultTestLoader.discover("tests")))
random.Random(int(sys.argv[1])).shuffle(cases)
result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(cases))
sys.exit(0 if cases and result.wasSuccessful() and not result.skipped else 1)
PY
```

## 관찰과 정리

- integration은 새 Git 원본과 대상에서 버전 전환·원본 고정·독립 체크아웃을 검사한다. 단독 대상에 검사기가 없다면 별도 CLI를 준비한 결과로만 해석한다.
- failure는 읽기부터 완료 기록과 복원까지 F01~18을 주입한다. K01~12는 자식이 지정 지점에 도착했다는 응답을 받은 후 해당 자식만 SIGKILL로 종료한다. 지점마다 세 번 반복한다.
- concurrency는 두 작성자, 읽기와 쓰기, 별도 worktree의 중단을 동기화한다. 프로세스 조합마다 열 번 반복한다. 외부 편집은 비교 전후에 직접 주입한다.
- 메서드 수와 하위 사례 수를 구분한다. 발견 목록과 필수 사례를 대조하고 [판정 기준](../rules/verification.md)을 적용한다. 복원 성공 오류 2와 미복구 3을 구분한다.
- Sandbox는 성공한 임시 저장소를 정리하고 실패 시 경로를 표준 오류에 남긴다. 예상한 미복구 오류까지 검증한 정상 사례는 정리 대상이다. 예상과 달라 실패한 실행은 조사할 때까지 보존한다. 조사 후 해당 실행이 만든 자료만 정리한다. 원문 로그와 백업은 공유하지 않고 [결과 보고](../validation/README.md)에 필요한 관찰만 남긴다.
