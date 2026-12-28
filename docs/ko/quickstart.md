# 가상 기기로 시작하기

Linux에서 Python 3.11 이상을 사용합니다. 저장소 최상위 폴더에서 아래 명령을 실행하세요. 설치 시 의존성을 내려받습니다. 이후 검사는 허브나 계정, MQTT 브로커, Home Assistant 없이 진행할 수 있습니다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
```

`devices 5 discovery 3`이 표시되면 가상 기기 다섯 대와 MQTT 엔티티 세 개의 구성을 읽은 것입니다. 전력계 한 대가 세 엔티티를 제공하고, 나머지 네 대는 허브에 복제할 Home Assistant 기기입니다.

## 예제 Edge 패키지 만들기

기존 `local` 폴더가 없는 작업 경로에서 실행합니다. 두 주소 모두 현재 컴퓨터를 가리킵니다.

```sh
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

`local/demo-edge` 아래의 설정 파일과 프로필, Lua 코드를 확인합니다. 위 명령은 허브에 설치하거나 규칙을 적용하지 않습니다. `local`에는 개인 키가 있으므로 폴더 전체를 비공개로 보관하세요.

실제 설치는 [보안 안내](../../SECURITY.md)와 [설치 절차](../../README.md#prepare-an-installation)를 확인한 뒤 새로운 주소와 인증 정보로 준비합니다.
