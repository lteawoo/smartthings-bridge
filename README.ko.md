# SmartThings Bridge

[English](README.md) · [빠른 시작](docs/ko/quickstart.md) · [시험판 검증과 복구](docs/ko/preview.md) · [구조](docs/architecture/README.md) · [보안](SECURITY.md)

SmartThings에 연결한 콘센트의 소비전력을 Home Assistant에서 확인하거나, Home Assistant에 등록한 온도 센서를 SmartThings에서 볼 수 있습니다. 기기마다 어느 쪽에서 상태를 읽어 올지 정하고 필요한 항목만 공유하세요.

허브나 계정이 없어도 [관리 화면 데모](docs/ko/quickstart.md#관리-화면-열기)를 사용할 수 있습니다. 브릿지를 이미 사용 중이라면 [수신기의 상태 파일](docs/ko/quickstart.md#실행-중인-브릿지-확인하기)을 지정해 기기별 마지막 수신 시각과 연결 상태를 확인하세요.

기본 설정에서는 상태만 볼 수 있습니다. [기기 설정](docs/ko/quickstart.md#기기-추가하기)을 사용하려면 관리 화면을 시작할 때 설정 파일을 지정하세요. 공유할 기기와 항목을 선택해 파일에 저장할 수 있습니다. 관리 화면을 닫아도 수신기는 계속 동작합니다.

이 프로젝트는 커뮤니티에서 개발 중인 시험판입니다. Samsung, SmartThings, Home Assistant의 공식 제품이 아닙니다.

| 기기를 등록한 곳 | 상태 전달 경로 | 준비물 |
|---|---|---|
| SmartThings | 규칙 → Edge 드라이버 → 로컬 HTTPS 수신기 → MQTT Discovery → Home Assistant | 호환 허브, SmartThings CLI, 규칙을 지원하는 기기, 전용 MQTT 브로커 |
| Home Assistant | WebSocket → 수신기 → 허브의 Edge 가상 기기 | Home Assistant 토큰, 등록된 허브, 기기별 Edge 프로필 |

총 15개 항목을 공유할 수 있습니다.

- 전원 상태, 소비전력, 누적 전력량
- 온도, 습도, 배터리, 문 열림, 움직임
- 조명 밝기, 색온도, 색상, 채도
- 블라인드 상태와 열림 정도, 버튼 누름

지원 여부와 갱신 주기는 기기마다 다릅니다. 일부 규칙은 클라우드 연결이 필요합니다.

![예시 기기로 보는 관리 화면](docs/ko/dashboard.png)

## 실물 기기 없이 확인하기

Python 3.11 이상을 준비하고 저장소 최상위 폴더에서 가상 환경을 활성화합니다.

```sh
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
```

검사 결과가 `devices 5 discovery 3`이면 예제 기기 다섯 대와 MQTT 엔티티 세 개를 정상적으로 읽은 것입니다. SmartThings 전력계 한 대에서 전원 상태, 소비전력, 누적 전력량을 읽습니다. 나머지 네 대는 Home Assistant에 등록된 기기를 SmartThings에서 보는 예제입니다.

## 실제 연동 전 확인

1. [빠른 시작](docs/ko/quickstart.md)에서 예제 패키지를 확인합니다. 실제 운영용 수신기는 Linux에서 별도로 준비합니다.
2. [설치 절차](README.md#prepare-an-installation)에 따라 허브와 수신기의 주소를 각각 지정합니다. 허브만 수신기에 접근하도록 제한합니다. 초기 설정을 만든 뒤 15분 안에 허브를 등록하세요.
3. 먼저 `shadow` 모드에서 브릿지가 받은 상태와 수신 시각을 원래 플랫폼의 기록과 비교합니다. 시험용 MQTT 브로커는 따로 준비하세요. 실제 기기 제어는 꺼져 있어도 규칙 적용이나 기기 등록은 허브 구성을 바꿀 수 있습니다.
4. `doctor`로 설정 오류를 찾고, `status`로 연결 상태와 항목별 마지막 수신 시각을 확인합니다. 수신기가 실행 중이어도 특정 센서의 값은 오래될 수 있습니다.
5. 기기 제어가 필요하다면 별도의 시험 환경에서 먼저 확인하세요. 실제로 제어하려면 `active` 모드와 기기별 쓰기 권한이 모두 필요합니다. 보호 대상으로 지정한 기기에는 쓰기 권한을 부여하지 마세요.

개인 설정, 발급받은 인증 정보, 생성한 드라이버, 이력과 백업은 공개하지 마세요. [백업에서 복구](README.md#docker-and-recovery)할 때는 두 수신기가 같은 기기의 데이터를 동시에 보내지 않도록 주의하세요.

## Docker에서 관리 화면 열기

Docker 이미지에는 관리 화면이 포함됩니다. Compose는 기본적으로 수신기만 실행합니다.
Linux에서 이미지를 빌드한 뒤 `docker compose run --rm --no-deps bridge dashboard --demo`를 실행하고 같은 컴퓨터에서 [관리 화면](http://127.0.0.1:8765/)을 여세요.

## 라이선스

[Apache License 2.0](LICENSE)을 적용합니다. 관리 화면 일부에는 [shadcn/ui](frontend/SHADCN-LICENSE.md) 컴포넌트를 사용합니다. 연동 방향에 따라 SmartThings CLI, 허브 실행 환경, Home Assistant를 별도로 준비하세요.
