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

## 읽기 전용 관리 API

별도 터미널에서 아래 두 명령 중 하나를 실행합니다.

```sh
capbridge dashboard --demo
capbridge dashboard --report report/bridge.json
```

[로컬 상태 조회](http://127.0.0.1:8765/api/v1/status)를 엽니다. `--port`로 포트를 바꿀 수 있습니다. 두 명령 모두 현재 PC의 IPv4 루프백 주소에서만 연결을 받습니다. `--ui-dir PATH`에 신뢰할 수 있는 단일 파일 빌드 폴더를 지정하면 `/`에서 `index.html`만 제공합니다. 별도 로그인이 없으므로 신뢰하는 PC에서만 실행하고 포트 전달은 사용하지 마세요. 화면에 표시되는 기기 이름에 인증 정보 등을 넣지 마세요.

데모는 0 W를 포함한 가상 값을 보여줍니다. 보고서 방식은 현재 버전의 수신기가 `CAPBRIDGE_REPORT_DIR`에 생성한 `bridge.json` 또는 로컬 `health.json`을 읽습니다. 보고서 파일의 읽기 권한만 부여하세요. 허브 인증 정보가 필요 없으며 허브 전용 `/edge`와 분리되어 있습니다.

스키마 1의 제품명은 `bridge`입니다. 설치 이름과 기기 별칭으로 만든 식별자는 표시 이름을 바꿔도 유지됩니다. 실제 보고서에서는 각 속성의 상태와 단위, 관측 시각을 유닉스 초로 제공합니다. 측정값은 제외되어 `value`가 null입니다. 사용하지 않는 연동과 연결 끊김을 구분하고 속성마다 만료 시간을 적용합니다. 보고서 갱신이 30초간 없으면 활성 연동과 속성을 만료로 표시합니다. 파일이 없으면 대기, 형식이 맞지 않으면 오류를 반환합니다. 두 경우 모두 HTTP 200이며 `stale`은 true, 기기 목록은 비어 있습니다.

## 예제 Edge 패키지 만들기

기존 `local` 폴더가 없는 작업 경로에서 실행합니다. 두 주소 모두 현재 컴퓨터를 가리킵니다.

```sh
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

`local/demo-edge` 아래의 설정 파일과 프로필, Lua 코드를 확인합니다. 위 명령은 허브에 설치하거나 규칙을 적용하지 않습니다. `local`에는 개인 키가 있으므로 폴더 전체를 비공개로 보관하세요.

실제 설치는 [보안 안내](../../SECURITY.md)와 [설치 절차](../../README.md#prepare-an-installation)를 확인한 뒤 새로운 주소와 인증 정보로 준비합니다.

## 관리 화면 시안

Node 24와 pnpm 11 환경에서 `frontend`로 이동해 `pnpm install --frozen-lockfile --ignore-scripts`와 `pnpm build`를 실행합니다. `frontend/dist/index.html`을 직접 열면 가상 데이터로 흐름형, 목록형, 카드형을 비교할 수 있습니다. 저장소 최상위에서 다음 명령으로 로컬 데모 API에 연결할 수 있습니다. 관리 서버를 외부에 공개하지 마세요.

```sh
capbridge dashboard --demo --ui-dir frontend/dist
```
