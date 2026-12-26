# 프로젝트 설정 v1

대상 Git 루트의 `.agent-guidelines.toml`은 사람이 관리한다. [설정 스키마](../schemas/project.schema.json)와 [초기값](profiles.md)을 사용한다. 설정을 읽거나 예제를 선택해도 [사용자 승인](../governance/approval-policy.md)이 바뀌지 않는다.

## 형식 검사

UTF-8 TOML을 읽어 중복 키와 문법 오류를 거부한다. 최상위와 하위 테이블 모두 미등록 필드를 거부한다. 아래에서 선택 사항은 validation뿐이다. JSON Schema 2020-12로 구조를 대조하고 TOML 고유 타입과 파일 관계를 별도로 확인한다. 실행 도구는 Python 3.11 이상 표준 라이브러리로 이 계약을 검사하며 별도 스키마 라이브러리 설치를 요구하지 않는다.

| 키 | 계약 |
| --- | --- |
| schema_version | 정수 1. 모든 정수 필드에서 불리언과 1.0 같은 실수는 거부한다. |
| guidelines_version | 0 또는 0으로 시작하지 않는 십진 정수 세 개를 점으로 구분한다. 공백·개행·범위식 없이 전체 문자열을 대조한다. [원본 버전](lockfile.md)과 일치해야 한다. |
| project | name은 공백만으로 만들 수 없는 논리 이름이다. 경로로 쓰지 않는다. type은 guidelines 또는 library다. |
| languages, frameworks | 문자열 배열이다. v1 조합은 guidelines와 빈 언어 목록, library와 go 한 종류다. 등록된 프레임워크가 없어 빈 배열만 허용한다. |
| agents | codex, claude 중 하나 이상이다. 공통 진입점은 항상 AGENTS.md다. |
| working_directory | 문자열 `.working`만 허용한다. |
| project_instructions | 저장소에 있는 수동 Markdown 문서의 상대경로 배열이다. 빈 배열도 가능하다. 파일 존재와 링크를 확인하며 내용을 자동 병합하지 않는다. |
| validation.agents_max_lines | 선택 양의 정수다. 생략 시 자체 적용은 상한이 없고 Go 라이브러리는 80이다. Go에서 80 초과는 설정 오류다. |

## 정규화와 경로

1. 등록 이름은 대소문자까지 일치해야 한다. 문자열은 임의로 자르거나 변환하지 않는다. 배열은 원소 검사 후 같은 문자열을 한 번만 남기고 유니코드 코드 포인트 순으로 정렬한다. 빈 validation은 제거하고 Go에서 생략한 제한은 80으로 채운다.
2. 입력 문서와 카탈로그 경로는 해당 루트 기준 POSIX 경로다. 절대경로·드라이브 접두어·역슬래시·공백·제어문자·쿼리·조각·빈 요소·점과 상위 요소·Git 내부 경로를 거부한다. 수동 문서에는 임시·생성 경로와 진입 파일을 허용하지 않는다. Markdown 링크의 상대 이동은 [별도 규칙](rendering.md)을 따른다.
3. 실제 경로와 기존 부모를 확인한다. 루트 이탈, 심볼릭 링크 경유 쓰기, 입력과 출력의 파일 별칭, 하드링크로 다른 파일을 함께 변경할 가능성을 차단한다. 생성 영역을 읽는 대상 자체는 별칭으로 보지 않는다. 경로를 셸 명령으로 실행하지 않는다.
4. [진단](diagnostics.md)에는 실패 필드와 안전한 상대경로만 남긴다. auto_commit·auto_push·auto_merge·auto_release 같은 권한 필드도 미등록으로 거부한다.
