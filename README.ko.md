# SmartThings Bridge

[English](README.md) · [빠른 시작](docs/ko/quickstart.md) · [구조](docs/architecture/README.md) · [보안](SECURITY.md)

SmartThings와 Home Assistant에서 원하는 기기와 기능만 선택해 공유합니다. 기기별로 원본 플랫폼을 하나 정한 다음, 상태를 받을 쪽에 복제 기기를 만듭니다. 이름과 방 동기화, 누적 계량값 처리, 기기 제어는 따로 설정합니다.

독립적으로 개발 중인 시험판입니다. Samsung, SmartThings, Home Assistant의 공식 제품이 아닙니다.

| 원본 | 상태 전달 경로 | 준비물 |
|---|---|---|
| SmartThings | 규칙 → Edge 드라이버 → 로컬 HTTPS 수신기 → MQTT Discovery → Home Assistant | 호환 허브, SmartThings CLI, 규칙을 지원하는 기기, 전용 MQTT 브로커 |
| Home Assistant | WebSocket → 수신기 → 허브의 Edge 복제 기기 | HA 토큰, 허브 등록, 기기에 맞춘 Edge 프로필 |

전원, 전력, 누적 전력량, 온도, 습도, 배터리, 밝기, 색온도, 색상, 채도, 차광 상태와 위치, 버튼, 접촉, 움직임까지 15개 항목을 다룹니다. 지원 여부와 갱신 주기는 기기마다 다릅니다. 일부 규칙은 클라우드 연결이 필요합니다.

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
2. [설치 절차](README.md#prepare-an-installation)에 따라 허브의 주소와 수신기 주소를 구분합니다. 허브만 수신기에 접근하도록 제한합니다. 처음 등록할 수 있는 시간은 초기 설정을 생성한 뒤 15분입니다.
3. 먼저 `shadow` 모드에서 원본 상태와 수신 시각을 비교합니다. 테스트용 MQTT는 분리합니다. 실제 기기 제어는 꺼져 있어도 규칙 적용이나 기기 등록은 허브 구성을 바꿀 수 있습니다.
4. `doctor`로 구성 오류를, `status`로 연결과 항목별 갱신 여부를 확인합니다. 수신기가 실행 중이어도 특정 센서의 값은 오래될 수 있습니다.
5. 실물 제어가 필요할 때만 별도 시험 후 `active` 모드와 기기별 쓰기 권한을 설정합니다. 안전 장치가 필요한 기기는 별도 보호 정책을 유지합니다.

개인 설정, 발급받은 인증 정보, 생성한 드라이버, 이력과 백업은 공개하지 마세요. [복구](README.md#docker-and-recovery) 시 동일한 기기를 두 수신기에서 동시에 발행하지 마세요.

## 라이선스

[Apache License 2.0](LICENSE)을 적용합니다. SmartThings CLI와 허브 런타임, Home Assistant는 각 연동 경로에서 별도로 준비합니다.
