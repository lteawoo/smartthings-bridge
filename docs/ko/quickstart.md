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

## 관리 화면 열기

기기별로 마지막 수신 시각을 확인하고, 갱신이 늦어진 항목을 찾을 수 있습니다. 데모에서 소비전력이 0 W인 콘센트, 습도 갱신이 늦어진 센서, 아직 밝기 정보를 보내지 않은 조명을 비교해 보세요.

관리 화면이 포함된 패키지를 설치했다면 `capbridge dashboard --demo`를 실행하세요. 소스에서 직접 설치했다면 Node 24와 pnpm 11로 화면을 먼저 빌드합니다.

```sh
cd frontend
pnpm install --frozen-lockfile --ignore-scripts
pnpm build
cd ..
capbridge dashboard --demo --ui-dir frontend/dist
```

같은 컴퓨터에서 [SmartThings Bridge](http://127.0.0.1:8765/)를 엽니다. 종료하려면 터미널에서 Ctrl+C를 누르세요.
화면을 설치 패키지에 포함하려면 빌드 후 `python -m pip wheel --no-deps -w dist .`를 실행합니다. 화면 없이 설치해도 명령줄 도구와 [상태 조회 API](http://127.0.0.1:8765/api/v1/status)는 사용할 수 있습니다.

## 실행 중인 브릿지 확인하기

`--demo` 대신 `--report report/bridge.json`을 사용합니다. 파일 경로는 수신기의 `CAPBRIDGE_REPORT_DIR` 아래에 있는 `bridge.json`이나 로컬 `health.json`으로 지정하세요. 관리 화면에는 해당 파일을 읽을 권한만 있으면 됩니다. 허브 인증 정보는 필요하지 않습니다.

관리 화면은 허브 전용 경로인 `/edge`와 별개로 실행됩니다. 로그인 없이 기기 이름을 볼 수 있으니 신뢰할 수 있는 컴퓨터에서만 실행하고 포트를 외부에 열지 마세요. 포트는 `--port`로 바꿀 수 있습니다. `--ui-dir`을 지정하면 기본 화면 대신 해당 폴더의 `index.html`을 사용하므로 출처를 확인한 파일만 지정하세요.

[상태 조회 API](http://127.0.0.1:8765/api/v1/status)에서 동작 모드, 기기가 연결된 플랫폼, 누적량 감소 횟수, 상태 확인 실패 횟수, 요청 거절 횟수를 조회할 수 있습니다. `writable`은 브릿지에 해당 기기를 제어할 권한이 있는지 알려줍니다. 관리 화면에서는 기기를 조작할 수 없습니다.

실제 보고서는 각 항목의 상태와 단위, 마지막 관측 시각을 제공합니다. 측정값은 표시하지 않으므로 `value`가 null이어도 0으로 해석하지 마세요. 항목별 유효 시간은 서로 다릅니다. 수신기가 30초 이상 보고서를 갱신하지 않으면 사용 중인 연결과 항목 모두 갱신이 늦어진 것으로 표시합니다. 사용하지 않는 연동은 그대로 구분합니다. 파일이 없으면 대기, 형식이 맞지 않으면 오류로 표시합니다. 이때 API는 HTTP 200과 함께 빈 기기 목록과 `stale: true`를 반환합니다.

## 기기 추가하기

데모 서버를 종료하고 새 폴더에서 예제 설정을 만들어 보세요. 관리 화면이 포함된 패키지를 설치했다면 마지막 명령에서 `--ui-dir frontend/dist`를 빼세요.

```sh
capbridge init setup-lab --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge sample-inventory setup-lab/inventory.json
capbridge dashboard --setup-config setup-lab/config.json --inventory setup-lab/inventory.json --ui-dir frontend/dist
```

[관리 화면](http://127.0.0.1:8765)에서 ‘Study sensor’를 고르고 습도만 선택하세요. 변경 내용을 검토한 뒤 10분 안에 저장하면 `setup-lab/config.json`의 `devices`에 센서가 추가됩니다. 복원을 누르면 저장 전 파일로 돌아갑니다. 마지막 저장 이후 파일이 바뀌지 않았을 때 한 번만 복원할 수 있습니다. 기존 기기 설정은 잠겨 있고 새로 추가한 기기는 상태만 조회할 수 있습니다.

설정 검사에서는 로컬 설정과 TLS 파일을 확인합니다. 예제에는 플랫폼 연결 정보가 없어 경고가 표시됩니다. 실제 연결 상태를 보여 주는 수신기 보고서도 아직 없습니다.

실제로 사용할 때는 설정 파일을 비공개 폴더에 복사하고 기기 목록을 JSON 파일로 준비하세요. Home Assistant 엔티티 목록(`data.entities`)이나 SmartThings 기기 목록(배열 또는 `items`)을 사용할 수 있습니다. 둘 다 필요하면 예제처럼 `ha`와 `st`에 각각 배열을 넣으세요. 한 기기에 같은 항목을 측정하는 엔티티가 여러 개라면 복사본에 사용할 엔티티만 남기세요. `--inventory`를 생략해도 기존 기기 확인과 마지막 저장 복원은 가능합니다.

저장하면 로컬 설정 파일만 바뀝니다. [설치 안내](../../README.md#prepare-an-installation)에 따라 `doctor`로 설정을 확인하고 필요한 Edge 프로필과 규칙을 갱신한 뒤 수신기를 다시 시작하세요. [설정 파일과 백업](../../SECURITY.md#optional-local-setup)은 공개하지 마세요.

## 예제 Edge 패키지 만들기

기존 `local` 폴더가 없는 작업 경로에서 실행합니다. 두 주소 모두 현재 컴퓨터를 가리킵니다.

```sh
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

`local/demo-edge` 아래의 설정 파일과 프로필, Lua 코드를 확인합니다. 위 명령은 허브에 설치하거나 규칙을 적용하지 않습니다. `local`에는 개인 키가 있으므로 폴더 전체를 비공개로 보관하세요.

실제 설치는 [보안 안내](../../SECURITY.md)와 [설치 절차](../../README.md#prepare-an-installation)를 확인한 뒤 새로운 주소와 인증 정보로 준비합니다.
