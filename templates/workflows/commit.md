# 커밋 메시지 양식

[커밋 절차](../../workflows/commit.md)에 따라 저장소 형식에 맞는 한 가지 예시를 선택한다.

## 필수

변경 목적이 드러나는 제목을 쓴다. 예를 들어 빈 입력의 처리 방식을 고친 경우 다음처럼 작성한다.

```text
Return an empty result for empty input
```

## 해당 시

이슈 연결과 유형·범위를 요구하면 자동화 파서가 읽을 수 있는 위치에 쓴다.

- 이슈 우선 예시  `[#183] Return an empty result for empty input`
- 유형 우선 예시  `fix(collection): return an empty result for empty input (#183)`

본문에는 제목만으로 알기 어려운 이유와 제약을 적는다. 호환성이 바뀌면 프로젝트가 요구하는 표기와 소비자 전환 방법을 덧붙인다.
