# SmartThings Bridge

[English](README.md) · [빠른 시작](docs/ko/quickstart.md) · [구조](docs/architecture/README.md) · [보안](SECURITY.md)

SmartThings에 연결한 콘센트의 소비전력을 Home Assistant에서 확인하거나, Home Assistant에 등록한 온도 센서를 SmartThings에서 볼 수 있습니다. 기기마다 어느 플랫폼에서 상태를 받아올지 정하고 필요한 항목만 공유하세요.

허브나 계정 없이 [관리 화면 데모](docs/ko/quickstart.md#관리-화면-열기)를 둘러보세요. 이미 브릿지를 사용 중이라면 [수신기 보고서](docs/ko/quickstart.md#실행-중인-브릿지-확인하기)를 연결해 기기별 수신 시각과 연결 상태를 확인할 수 있습니다. 기본 화면은 조회 전용입니다. [기기 추가](docs/ko/quickstart.md#기기-추가하기)를 켜면 공유할 항목을 골라 로컬 설정 파일에 저장할 수 있습니다. 화면을 닫아도 수신기는 계속 동작합니다.

이 프로젝트는 커뮤니티에서 개발 중인 시험판입니다. Samsung, SmartThings, Home Assistant의 공식 제품이 아닙니다.

| 원본 | 상태 전달 경로 | 준비물 |
|---|---|---|
| SmartThings | 규칙 → Edge 드라이버 → 로컬 HTTPS 수신기 → MQTT Discovery → Home Assistant | 호환 허브, SmartThings CLI, 규칙을 지원하는 기기, 전용 MQTT 브로커 |
| Home Assistant | WebSocket → 수신기 → 허브의 Edge 가상 기기 | HA 토큰, 허브 등록, 기기에 맞춘 Edge 프로필 |

전원, 전력, 누적 전력량, 온도, 습도, 배터리, 밝기, 색온도, 색상, 채도, 블라인드 상태와 열림 정도, 버튼, 문 열림, 움직임까지 15개 항목을 다룹니다. 지원 여부와 갱신 주기는 기기마다 다릅니다. 일부 규칙은 클라우드 연결이 필요합니다.

## 실물 기기 없이 확인하기

Python 3.11 이상을 준비하고 저장소 최상위 폴더에서 가상 환경을 활성화합니다.

```sh
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
```

예제에는 가상 기기 다섯 대가 있습니다. 설정 검사 결과는 `devices 5 discovery 3`입니다. MQTT에 등록할 세 항목은 SmartThings 계량기의 전원, 소비전력, 누적 전력량입니다. 나머지 네 대는 Home Assistant에서 허브로 보내는 예제입니다.

## 실제 연동 전 확인

1. [빠른 시작](docs/ko/quickstart.md)에서 예제 패키지를 확인합니다. 실제 운영용 수신기는 Linux에서 별도로 준비합니다.
2. [설치 절차](README.md#prepare-an-installation)에 따라 허브의 주소와 수신기 주소를 구분합니다. 허브만 수신기에 접근하도록 제한합니다. 초기 설정을 만든 뒤 15분 안에 허브를 등록하세요.
3. 먼저 `shadow` 모드에서 원본 상태와 수신 시각을 비교합니다. 테스트용 MQTT는 분리합니다. 실제 기기 제어는 꺼져 있어도 규칙 적용이나 기기 등록은 허브 구성을 바꿀 수 있습니다.
4. `doctor`로 구성 오류를, `status`로 연결과 항목별 갱신 여부를 확인합니다. 수신기가 실행 중이어도 특정 센서의 값은 오래될 수 있습니다.
5. 기기 제어가 필요하다면 별도의 시험 환경에서 먼저 확인하세요. 실제로 제어하려면 `active` 모드와 기기별 쓰기 권한이 모두 필요합니다. 보호 대상으로 지정한 기기에는 쓰기 권한을 부여하지 마세요.

개인 설정, 발급받은 인증 정보, 생성한 드라이버, 이력과 백업은 공개하지 마세요. [복구](README.md#docker-and-recovery) 시 동일한 기기를 두 수신기에서 동시에 발행하지 마세요.

## Docker에서 관리 화면 열기

Docker 이미지에는 관리 화면이 포함됩니다. Compose는 기본적으로 수신기만 실행합니다.
Linux에서 이미지를 빌드한 뒤 `docker compose run --rm --no-deps bridge dashboard --demo`를 실행하고 같은 컴퓨터에서 [관리 화면](http://127.0.0.1:8765/)을 여세요.

## 라이선스

[Apache License 2.0](LICENSE)을 적용합니다. 관리 화면 일부에는 [shadcn/ui](frontend/SHADCN-LICENSE.md) 컴포넌트를 사용합니다. SmartThings CLI와 허브 런타임, Home Assistant는 각 연동 경로에서 별도로 준비합니다.
