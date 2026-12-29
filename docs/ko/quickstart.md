# 가상 기기로 시작하기

Linux에서 Python 3.11 이상을 사용합니다. 저장소 최상위 폴더에서 아래 명령을 실행하세요. 설치할 때 필요한 패키지를 내려받습니다. 이후 검사는 허브나 계정, MQTT 브로커, Home Assistant 없이 진행할 수 있습니다.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ".[test]"
capbridge -c examples/demo.json check
python -m unittest discover -s tests -q
```

`devices 5 discovery 3`이 표시되면 예제 기기 다섯 대와 MQTT 엔티티 세 개를 정상적으로 읽은 것입니다. 전력계 한 대에서 세 항목을 가져옵니다. 나머지 네 대는 SmartThings에 가상 기기로 표시할 Home Assistant 기기입니다.

## 관리 화면 열기

기기를 선택해 항목별 마지막 수신 시각을 확인하세요. 데모에서 소비전력이 0 W인 콘센트, 습도 값이 제때 들어오지 않은 센서, 밝기 정보가 아직 없는 조명을 비교해 보세요. **연결 진단**에서는 각 서비스의 연결 상태와 브릿지에서 지원하는 항목을 볼 수 있습니다.

관리 화면이 포함된 패키지를 설치했다면 `capbridge dashboard --demo`를 실행하세요. 소스에서 직접 설치했다면 Node.js 24와 pnpm 11로 화면을 먼저 빌드합니다.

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

관리 화면과 허브 전용 경로(`/edge`)는 서로 다른 서버에서 실행됩니다. 로그인 없이 기기 이름을 볼 수 있으니 신뢰할 수 있는 컴퓨터에서만 실행하고 포트를 외부에 열지 마세요. 포트는 `--port`로 바꿀 수 있습니다. `--ui-dir`을 지정하면 기본 화면 대신 해당 폴더의 `index.html`을 사용하므로 출처를 확인한 파일만 지정하세요.

[상태 조회 API](http://127.0.0.1:8765/api/v1/status)에서 동작 모드와 각 기기를 등록한 플랫폼을 확인할 수 있습니다. 누적값이 줄어든 횟수, 상태 확인에 실패한 횟수, 거부한 요청 수도 표시됩니다. `writable`은 브릿지에 해당 기기를 제어할 권한이 있는지 알려줍니다. 관리 화면에서는 기기를 조작할 수 없습니다.

실제 수신기의 상태 파일에는 항목별 상태와 단위, 마지막 수신 시각이 들어 있습니다. 데모와 달리 측정값은 표시하지 않습니다. `value`가 `null`이어도 측정값이 0이라는 뜻은 아닙니다.

항목마다 값이 유효한 시간이 다릅니다. 수신기가 상태 파일을 30초 이상 갱신하지 않으면 사용 중인 모든 연결과 항목에 **수신 지연**이 표시됩니다. 사용하지 않는 연동은 구분해서 표시합니다. 파일이 없으면 수신 대기, 형식이 잘못됐으면 오류로 표시합니다. 두 경우 모두 API는 HTTP 200, 빈 기기 목록과 `stale: true`를 반환합니다.

## 기기 추가하기

데모를 종료하고 저장소 최상위 폴더에서 아래 명령을 실행하세요. `setup-lab` 폴더가 새로 만들어집니다. 관리 화면이 포함된 패키지를 설치했다면 마지막 명령에서 `--ui-dir frontend/dist`를 빼세요.

```sh
capbridge init setup-lab --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge sample-inventory setup-lab/inventory.json
capbridge dashboard --setup-config setup-lab/config.json --inventory setup-lab/inventory.json --ui-dir frontend/dist
```

1. [관리 화면](http://127.0.0.1:8765/)에서 **기기 설정**을 여세요. 설정 파일과 TLS 인증서를 확인합니다. 예제에는 플랫폼 연결 정보와 수신기 상태 파일이 없어 일부 항목에 경고가 표시됩니다.
2. **기기 선택**에서 `Study sensor`를 고르세요. 온도 선택을 해제해 습도만 남깁니다. 등록된 기기의 체크를 해제하면 연동 해제를 검토할 수 있습니다.
3. 변경 내용을 검토한 뒤 10분 안에 저장하세요. `setup-lab/config.json`의 `devices`에 센서가 추가됩니다. 새 기기에는 제어 권한이 없습니다.
4. **되돌리기**로 변경 전 설정을 복원해 보세요. 저장 후 파일을 수정하지 않은 경우에만 마지막 저장을 한 번 되돌릴 수 있습니다.

실제로 사용할 때는 설정 파일을 비공개 폴더에 복사하고 기기 목록을 JSON 파일로 준비하세요. Home Assistant 엔티티 목록(`data.entities`)이나 SmartThings 기기 목록(배열 또는 `items`)을 사용할 수 있습니다. 둘 다 필요하면 예제처럼 `ha`와 `st`에 각각 배열을 넣으세요. 한 기기에 같은 항목을 측정하는 엔티티가 여러 개라면 기기 목록의 복사본을 만들고 사용할 엔티티만 남기세요. `--inventory`를 생략해도 등록한 기기를 확인하거나 마지막 저장을 되돌릴 수 있습니다.

저장하면 로컬 설정 파일만 바뀝니다. [설치 안내](../../README.md#prepare-an-installation)에 따라 `doctor`로 설정을 확인하고 필요한 Edge 프로필과 규칙을 갱신한 뒤 수신기를 다시 시작하세요. [설정 파일과 백업](../../SECURITY.md#optional-local-setup)은 공개하지 마세요.

### 전력 측정 콘센트 공유하기

같은 HA 기기에 속한 항목을 하나의 가상 기기로 묶습니다. 기기 클래스가 `power`인 MQTT `binary_sensor`는 전원 상태만 알려 줍니다. 소비전력은 `power` 센서에서, 누적 전력량은 별도의 `energy` 센서에서 받습니다. 없는 항목은 표시하지 않습니다. 스위치와 전원 상태 센서가 각각 하나면 스위치를 우선합니다. 같은 종류의 항목이 여럿이면 연결할 대상을 직접 확인하세요. 자동으로 등록한 기기의 연결 대상이 달라지면 공유를 일시 중지합니다.

전원 상태만 읽는 가상 기기의 이름에는 `[status]`가 붙습니다. SmartThings에서 전원 버튼이 보이더라도 드라이버는 조작 요청을 전달하지 않으며 수신기도 읽기 전용 센서에 제어 권한을 허용하지 않습니다. 전원 상태가 만료되면 전력값이 들어와도 해당 콘센트는 오프라인으로 표시됩니다. 실제 HA `switch`를 제어하려면 `active` 모드와 해당 기기의 쓰기 권한이 필요합니다. 보호 대상은 읽기 전용으로 유지하세요. 변경된 동작을 적용하려면 개인용 드라이버 패키지를 다시 만든 뒤 독립 시험용 허브에서 먼저 확인하세요.

## 예제 Edge 패키지 만들기

저장소 최상위 폴더에 `local` 폴더가 없는지 확인한 뒤 실행하세요. 두 주소 모두 현재 컴퓨터를 가리킵니다.

```sh
capbridge init local --instance demo --listen 127.0.0.1 --hub 127.0.0.1
capbridge -c examples/demo.json package local/root.crt local/demo-edge
```

`local/demo-edge` 아래의 설정 파일과 프로필, Lua 코드를 확인합니다. 위 명령은 허브에 설치하거나 규칙을 적용하지 않습니다. `local`에는 개인 키가 있으므로 폴더 전체를 비공개로 보관하세요.

실제 설치는 [보안 안내](../../SECURITY.md)와 [설치 절차](../../README.md#prepare-an-installation)를 확인한 뒤 새로운 주소와 인증 정보로 준비합니다.

## 연결 설정과 연동 해제

관리 화면은 기본적으로 읽기 전용입니다. 비공개 폴더를 준비하고 `--setup-config`를 지정한 뒤 **기기 설정 → 새 MQTT 연결**을 엽니다. 이름, 주소, 포트와 계정을 입력하세요. 원격 브로커에는 PEM 형식의 CA 인증서가 필요합니다. 데모에서는 계정을 입력할 수 없습니다.

**연결 추가**를 누르면 서버에 연결 정보와 인증 파일이 즉시 만들어집니다. 이때 브로커에 접속하지 않습니다. 적용할 연결과 기기를 선택하고 예상 엔티티 수를 확인한 뒤 **설정 저장**을 누르세요. 서비스가 새 설정을 읽으려면 다시 시작해야 합니다. 연결 준비 화면은 편집을 시작하기 전까지 15초마다 기기 목록 파일을 다시 읽습니다. **다시 확인**을 누르면 즉시 불러옵니다. 연결 진단의 **최근 상태 변화**에는 현재 창에서 관찰한 상태를 최대 60건까지 표시합니다. 새로고침하면 기록이 사라집니다.

등록된 기기의 체크를 해제하면 다음 검토에 연동 해제가 표시됩니다. 실물 전원에는 영향이 없습니다. 정리 전에 기존 수집 서비스를 중지하고, 다음 저장으로 백업을 덮어쓰기 전에 정리 대상을 확인하세요. 브로커 변경과 기기 해제는 따로 저장하세요. **되돌리기**는 직전 설정 파일만 복원합니다. 연결 프로필, 외부 규칙, 이미 지운 HA 항목은 별도로 관리하세요.

SmartThings CLI에 로그인하고 설정에 `location`을 지정합니다. 시험 모드에서는 1883 이외 포트의 격리된 로컬 브로커만 선택하세요.

```sh
capbridge -c local/config.json watch local/st.json --interval 300
```

별도 터미널에서 관리 화면에 `--inventory local/st.json`을 지정합니다. 한 번만 조회하려면 `--interval`을 빼세요. 다른 용도로 쓰는 파일은 지정하지 마세요. 목록에서 사라진 기기는 자동으로 해제되지 않습니다.

Edge 드라이버와 입력 기기를 준비한 뒤 watch에 `--driver DRIVER_ID --journal local/rules.json`을 추가하면 규칙 변경을 비교합니다. 검토 후 `--apply`를 붙이면 누락된 수신 규칙만 만듭니다. 변경된 규칙은 직접 확인해야 합니다. 불필요한 규칙은 같은 기록 파일로 `rules DRIVER_ID local/rules.json`을 검토한 뒤 `--apply --prune`으로 정리합니다.

`capbridge -c local/config.json cleanup`은 이전 설정에만 있던 HA Discovery 항목 수를 표시합니다. 실제로 해당 항목을 지우려면 같은 명령에 `--apply`를 붙입니다.

## 처음 시작하거나 복원한 뒤 확인할 사항

서비스를 실행할 계정으로 `capbridge -c local/config.json doctor`를 실행하세요.
복원한 경우에는 `-c` 뒤에 복원한 설정 파일을 지정합니다. 이 검사는 로컬 파일만 읽습니다.
로그인과 실제 연결, 기기 데이터 수신은 별도로 확인하세요. 초기 설정 직후에는 기기 목록이 비어 있어도 정상입니다.

| 검사 결과 | 확인할 사항 |
|---|---|
| `missing-installation`, `invalid-tls-material` | 데이터 폴더, 시스템 시각, 수신 주소를 확인하세요. 루트 인증서와 서버 인증서, 키는 같은 백업에서 함께 복원하세요. |
| `invalid-ha-endpoint`, `invalid-ha-token-file` | 다른 컴퓨터의 HA에 연결할 때는 wss 주소를 사용하세요. 토큰 파일이 비어 있지 않은지, 서비스에 읽기 권한이 있는지 확인하세요. |
| `invalid-mqtt-endpoint`, `unsafe-shadow-mqtt` | 주소와 포트를 확인하세요. 시험 모드에서는 격리된 로컬 브로커와 1883 이외의 전용 포트가 필요합니다. |
| `invalid-mqtt-credentials`, `invalid-mqtt-ca` | 사용자 이름과 비밀번호 파일을 함께 지정하세요. 파일 내용과 읽기 권한을 확인하세요. 원격 브로커에는 유효한 CA 인증서 파일이 필요합니다. |

수신기 한 대만 실행한 뒤 `capbridge -c local/config.json status`로 확인하세요.
`missing-health-report`가 나오면 데이터 폴더를 확인하고 첫 상태 보고서가 생길 때까지 기다리세요.
`invalid-health-report`가 나오면 읽기 권한을 확인하고 수신기가 보고서를 갱신한 뒤 다시 확인하세요.
두 경우 모두 상태를 최신으로 표시하지 않으며 종료 코드는 0이 아닙니다.
