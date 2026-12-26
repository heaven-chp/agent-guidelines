# 환경별 최근 검증

[판정과 범위](README.md)에 따라 같은 후보라도 실행 환경과 검사 목적을 구분한다. 아래 결과는 배포 승인과 별도로 관리한다.

| 대상·규격 | 환경 | 범위 | 판정 | 근거 |
| --- | --- | --- | --- | --- |
| 로컬 격리 대상 · 0.1.0 | Linux x86_64 · Python 3.11.4 · Git 2.52.0 | 전체 회귀 | PASS | [phase7-001](reports/local/agent-guidelines/0.1.0/phase7-001.md) |
| 로컬 격리 대상 · 0.1.0 | Linux x86_64 · Python 3.12.16 · Git 2.52.0 | 전체 회귀와 순서 변경 | PASS | [phase7-001](reports/local/agent-guidelines/0.1.0/phase7-001.md) |
| 로컬 격리 대상 · 0.1.0 | Linux x86_64 · Python 3.11.4 · Git 2.52.0 | 실행 도구 포함 기본 순서 전체 회귀 93개 | PASS | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 로컬 격리 대상 · 0.1.0 | Linux x86_64 · Python 3.12.16 · Git 2.52.0 | 실행 도구 포함 기본 순서 전체 회귀 93개 | PASS | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 규격 저장소 자체 · 0.1.0 | 실제 작업 트리 | 초기화·동기화·기존 변경 보존 | PASS | [phase8-001](reports/local/agent-guidelines/0.1.0/phase8-001.md) |
| 규격 저장소 자체 · 0.1.0 | 임시 독립 후보 | 오프라인 검사·누락 대조 | PASS | [phase8-001](reports/local/agent-guidelines/0.1.0/phase8-001.md) |
| 규격 저장소 자체 · 0.1.0 | Codex 0.179.0 | 초기 요청 본문 · 루트와 하위 3곳 | PASS | [phase8-001](reports/local/agent-guidelines/0.1.0/phase8-001.md) |
| 규격 저장소 자체 · 0.1.0 | Claude Code 2.1.353 | 초기 요청 본문 · 루트 | PASS | [phase8-001](reports/local/agent-guidelines/0.1.0/phase8-001.md) |
| 규격 저장소 자체 · 0.1.0 | Claude Code 2.1.353 | 초기 요청 본문 · docs·rules·scripts | FAIL | [phase8-001](reports/local/agent-guidelines/0.1.0/phase8-001.md) |
| 규격 복사본 | Claude Code 2.1.353 · claude-project | 초기 요청 본문 1회 · 루트와 하위 3곳 | PASS | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 합성 예제 | Codex 0.179.0 · 기본 실행 | 실제 검토·위임·보류 · 루트와 scripts | PASS | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 합성 예제 | Claude Code 2.1.353 · 하위는 claude-project | 실제 검토·위임·보류 · 루트와 scripts | PASS | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 합성 예제 | Claude Code 2.1.353 · 기본 실행 | scripts에서 실제 검토 시 지침 반영 | FAIL | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 실제 작업 트리 | 두 CLI | 동일 권한의 구현·테스트·리뷰 전 과정 | NOT_RUN | [phase8-002](reports/local/agent-guidelines/0.1.0/phase8-002.md) |
| 최초 PR 후보 · 0.1.0 | Linux x86_64 · Python 3.11.4 · Git 2.52.0 | 로컬 전체 회귀 99건 | PASS | [phase95-001](reports/local/agent-guidelines/0.1.0/phase95-001.md) |
| 최초 PR 후보 · 0.1.0 | Linux x86_64 · Python 3.12.16 · Git 2.52.0 | 로컬 전체 회귀 99건 | PASS | [phase95-001](reports/local/agent-guidelines/0.1.0/phase95-001.md) |
