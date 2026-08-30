# m2 max fan controller

M2 Max 맥북용으로, CPU/GPU 온도에 따라 팬 속도를 자동으로 조절하는 Python 기반 도구입니다.

⚠️ 주의: 팬 제어는 시스템 하드웨어 안정성에 직접 영향이 있습니다. 과도한 설정은 과열/진동/소음 문제를 만들 수 있으니, 먼저 조용한 값으로 테스트하세요.

## 1) 사전 준비

필요 구성품:
- `powermetrics` (macOS 기본 제공)
- `smc` CLI (SMC 키를 쓰기 위해 필요, 사용자 환경에 맞는 패키지로 설치)

기본으로 사용되는 경로:
- `smc`: PATH에서 탐색
- `powermetrics`: `/usr/bin/powermetrics`

## 2) 실행 (수동)

```bash
cd "/Users/mac/Documents/Man fan controler"
sudo python3 fan_controller.py --auto-temp 55 --max-temp 90 --interval 5
```

주요 옵션:
- `--auto-temp`: 이 온도 이하에서 자동 모드로 복귀
- `--max-temp`: 이 온도에 도달 시 최대 RPM
- `--emergency-temp`: 이 온도는 강제 최대 RPM
- `--min-rpm`: 수동 제어 최저 속도
- `--max-rpm`: 수동 제어 최고 속도
- `--interval`: 샘플링 간격(초)
- `--hysteresis`: 자동↔수동 전환 시 흔들림 방지 간격
- `--smoothing`: 0~1 사이, 급격한 변경을 완화(클수록 빠르게 반응)
- `--fans`: 강제 팬 ID 지정(예: `--fans F0 F1`)
- `--dry-run`: 실제 쓰기 없이 동작 로그만 확인
- `--check-only`: 설정/환경 점검 후 JSON으로 진단 출력하고 종료

## 2-1) UI 실행 (제품형)

```bash
cd "/Users/mac/Documents/Man fan controler"
python3 fan_controller_ui.py
```

또는 Finder에서 더블클릭 실행:
```bash
./launch_fan_controller_ui.command
```

`fan_controller_ui.py`는 다음을 제공합니다.
- 제어 파라미터 입력 화면 (auto/max/emergency 온도, rpm 범위, interval, hysteresis, smoothing)
- 시작/중지 버튼
- 실시간 로그 뷰
- 현재 온도/목표 RPM/제어 모드 표시
- 설정 저장/불러오기 (`fan_controller_config.json`)
- 서비스 버튼: LaunchAgent 설치/해제(로그인 시 자동 시작)
- 실시간 서비스 상태 표시 (정기 갱신)
- 시스템 점검 버튼(설치/권한/설정 검증)
- 실행 중에는 조작 충돌을 막기 위해 주요 버튼이 잠깁니다.
- 서비스 설정은 현재 UI 입력값으로 동적으로 생성됩니다.

## 2-2) 설치 가능한 패키지 생성 (권장)

저장소에는 macOS 설치 패키지를 만드는 스크립트가 있습니다.

```bash
cd "/Users/mac/Documents/Man fan controler"
./installer_scripts/build-installer-macos.sh 1.0.0
```

생성 산출물:
- `installer/FanController-1.0.0.pkg`
- `installer/FanController-1.0.0.dmg`

설치:
```bash
sudo installer -pkg "installer/FanController-1.0.0.pkg" -target /
```

제거:
```bash
./installer_scripts/uninstall-macos.sh
```

사전 조건:
- `pyinstaller`가 설치되어 있어야 합니다.
  - 없으면 `python3 -m pip install --user pyinstaller`
- `pkgbuild`와 `hdiutil`은 macOS 기본 CLI 도구입니다.

## 3) LaunchAgent로 백그라운드 등록 (수동)

```bash
# 1) plist 파일 복사
cp "com.m2max.fancontroller.plist" ~/Library/LaunchAgents/

# 2) 로드
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.m2max.fancontroller.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.m2max.fancontroller.plist
```

로그는 `/tmp/fan_controller.out.log` 와 `/tmp/fan_controller.err.log` 에 출력됩니다.

중지:
```bash
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.m2max.fancontroller.plist
```

## 4) 권장값 시작점

- `auto-temp`: 55~58
- `max-temp`: 90
- `emergency-temp`: 100
- `interval`: 5초
- `hysteresis`: 2.0
- `smoothing`: 0.35
- `min-rpm`/`max-rpm`: 기기별 SMC 값에 맞게 조정

## 5) 비고

- 특정 모델에서는 팬 키 이름이 다를 수 있어 `--dry-run`으로 먼저 로그 확인 후, 원인 없으면 `sudo`로 실행하세요.
- 문제가 생기면 즉시 종료(CTRL+C)하면 종료 시 자동으로 auto 모드로 복구를 시도합니다.
- 앱 실행 중 루트 권한 미설정일 때는 제어가 제한될 수 있습니다.
