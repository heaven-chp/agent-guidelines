# 카탈로그 v1

[등록 목록](../catalog.toml)과 [스키마](../schemas/catalog.schema.json)를 함께 관리한다. schema_version은 정수 1, version은 [명시 버전](configuration.md)이다. 등록 전에 UTF-8 TOML의 구조와 실제 원본을 확인한다. 설명용 예제나 임시 자료는 등록하지 않는다.

## 등록 단위

| 필드 | 의미 |
| --- | --- |
| rules[].id | 영문 대문자 세 자, 하이픈, 숫자 세 자리다. 첫 줄의 제목은 `# ID 제목` 형식이다. ID와 원본 경로는 각각 고유하다. |
| level | [강제 수준](../governance/precedence.md)을 문서 적용에 사용한다. MUST 문서의 개별 권장 조항은 권장으로 유지한다. MAY도 실행 권한을 부여하지 않는다. |
| selector | common 또는 language, framework, type과 등록된 이름을 콜론으로 연결한다. 현재 유효한 이름은 [프로젝트 설정](configuration.md)에서 결정한다. |
| order | 0 이상 정수다. 출력 순서에만 사용한다. |
| mode, when | inline·link·reference 중 하나다. link만 적용 조건 when을 한 줄로 지정한다. [출력 규칙](rendering.md)을 따른다. |
| source | 원본 루트 내 규칙 Markdown 파일이다. 절대경로·별칭·미등록 파일은 거부한다. |
| requires, conflicts, overrides | 생략 시 각각 빈 ID 배열이다. 중복 원소를 제거하고 [관계 판정](resolution.md)을 적용한다. |
| templates | 최상위의 고유 양식 경로 목록이다. 규칙 ID 대신 원본 상대경로로 식별한다. |

등록한 각 규칙 원본은 한 줄 제목 뒤에 빈 줄 하나와 첫 실행 문단을 둔다. 구분이 없거나 문단이 공백으로 시작해 첫 줄이 비어 있으면 E_SOURCE의 invalid_catalog로 적용 전에 거부한다. 등록 경로와 제목·조건에 개행 삽입, 생성 마커, 원본 밖을 가리키는 참조가 없는지 검사한다. 등록 경로는 원본의 실제 대소문자를 따른다.

## 변경 관리

공통 정책 6개, 역할 7개, 절차 10개에 Go 검사와 라이브러리 호환성을 추가한다. 에이전트 양식 3개와 워크플로 양식 5개는 참조에 따라 수집한다. 루트 진입 문서, 생성물, 테스트 예제는 원본에서 제외한다.

파일을 옮겨도 같은 계약은 ID를 유지한다. 폐기 전 대체 규칙과 전환 방법을 안내하고 이전 배포의 ID를 다른 계약에 재사용하지 않는다. 이전 등록 목록과의 비교 및 [잔여 파일 확인](ownership.md)을 별도로 수행한다.
