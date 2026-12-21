# Harness Map — 빌드 / 테스트 / 검증

> 선택 샘플. 실제로 쓰는 명령만 남기고 나머지 예시는 지운다.

## 환경 점검

- 새 환경에서 OS와 셸, 저장소에 필요한 SDK, Git과 문서 검사기의 실행 가능 여부를 확인한다. 필수 도구와 선택 도구를 구분한다.
- docs-canon 정본 폴더에서 Windows는 `.\install-global.ps1 -Doctor -Project <저장소>`, macOS/Linux는 `bash ./install-global.sh --doctor --project <저장소>`.
- 선택한 Python 명령과 Git 버전, 정상·오류 문서 판별, 실행·생략 시험 건수를 확인한다. 처음 설치하거나 도구가 바뀌면 다시 확인한다.
- 프로젝트 도구는 실제 빌드 지침과 버전 고정 파일을 우선한다. PATH 탐지 결과만으로 빌드 성공을 판정하지 않는다.
이 프로젝트에 필요한 도구·버전, 확인 명령, 누락 시 설치 방법과 필요한 권한만 남긴다.
Graphify 미설치 시 소스 검색, Unslop 미설치 시 직접 화면 검토로 대체한다.

## 빌드
```
.NET SDK:        dotnet build <솔루션>.sln -c Release
.NET Framework:  msbuild <솔루션>.sln /p:Configuration=Release
Rust:            cargo build --release
```

## 테스트
```
.NET:  dotnet test <테스트프로젝트>.csproj -c Release
Rust:  cargo test
```

## 린트 / 포맷
```
.NET:  dotnet format --verify-no-changes
Rust:  cargo clippy / cargo fmt --check
```

## 로컬 실행
```
.NET:  dotnet run --project <앱>.csproj  (WPF 는 bin/Release 의 exe 를 직접 실행해 확인)
Rust:  cargo run
```

## "완료"의 정의
- [ ] 빌드 성공
- [ ] 테스트 통과
- [ ] 린트 경고 없음
프로젝트에 맞게 조정

## UI 변경 및 독립 리뷰

적용 조건, 실행 절차, 통과 기준과 증거 위치를 적는다.
UI 변경 시 실제 조작·캡처 확인 → 읽기 전용 보조 진단 → 수정한 화면 재검증
코드 변경 시 관련 시험과 필요한 화면 확인 → 독립 리뷰 → 결과와 재검증 근거 연결

## CI와의 차이
로컬에서 재현되지 않는 CI 전용 단계가 있으면 명시
