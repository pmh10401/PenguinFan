# PenguinFan SMAppService Privileged Helper Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an isolated PenguinFan Experimental 1.1.0 app that replaces the visible `osascript` launcher with an `SMAppService` LaunchDaemon and privileged XPC transport.

**Architecture:** The existing Codable control protocol and `AgentServer` remain unchanged. New XPC adapters carry encoded requests between an unprivileged app and an on-demand root LaunchDaemon; a service manager owns registration, approval state, removal, and the explicit legacy fallback.

**Tech Stack:** Swift 6, SwiftUI, AppKit, Foundation XPC, ServiceManagement, Security.framework, SwiftPM, pkgbuild

## Global Constraints

- Minimum macOS version is 13.
- The stable `/Applications/PenguinFan.app` and GitHub latest release must not be replaced.
- Experimental app path is `/Applications/PenguinFan Experimental.app`.
- Experimental bundle identifier is `com.local.PenguinFan.experimental`.
- LaunchDaemon and Mach service label is `com.local.PenguinFan.experimental.agent`.
- Experimental app version is `1.1.0`, build `14`.
- System mode and read-only monitoring must never register the daemon.
- Denied or failed approval must remain read-only.
- Never store or transmit an administrator password.
- Preserve heartbeat, watchdog, response verification, sleep recovery, and System mode restoration.
- Keep the legacy launcher only behind an explicit diagnostics opt-in.
- Publish only as a GitHub prerelease after local validation.
- Git operations occur only when the user explicitly requests publication.

---

### Task 1: XPC Wire Adapter

**Files:**
- Create: `Sources/FanControlIPC/FanControllerXPCProtocol.swift`
- Create: `Sources/FanControlIPC/XPCMessageAdapter.swift`
- Create: `Tests/FanControlIPCTests/XPCMessageAdapterTests.swift`

**Interfaces:**
- Produces: `@objc public protocol FanControllerXPCProtocol`
- Produces: `XPCMessageAdapter.encodeRequest(_:) -> Data`
- Produces: `XPCMessageAdapter.decodeRequest(_:) -> ControlRequest`
- Produces: matching response functions
- Consumes: existing `ControlProtocolCodec`

- [ ] Add tests proving request and response round trips preserve IDs and commands.
- [ ] Add tests rejecting malformed, missing-newline, and oversized messages.
- [ ] Implement a single-method Objective-C XPC protocol:

```swift
@objc public protocol FanControllerXPCProtocol {
    func handle(
        _ requestData: Data,
        withReply reply: @escaping (Data) -> Void
    )
}
```

- [ ] Implement adapter methods by delegating to `ControlProtocolCodec`; do not create a second JSON format.
- [ ] Run:

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  /usr/bin/xcrun swift test --filter XPCMessageAdapterTests
```

Expected: all adapter tests pass.

---

### Task 2: LaunchDaemon XPC Service

**Files:**
- Create: `Sources/FanControllerAgent/AgentXPCService.swift`
- Create: `Sources/FanControllerAgent/XPCClientValidator.swift`
- Modify: `Sources/FanControllerAgent/FanControllerAgentMain.swift`
- Test: `Tests/FanControlIPCTests/AgentServerTests.swift`

**Interfaces:**
- Produces: `AgentXPCService`, implementing `FanControllerXPCProtocol`
- Produces: `XPCClientValidator.accepts(_:) -> Bool`
- Consumes: `AgentServer.handle(_:)`

- [ ] Add adapter tests showing a status request reaches `AgentServer` and produces a decodable response.
- [ ] Implement `AgentXPCService.handle` to decode, call the existing server, encode the response, and return a deterministic rejected response for malformed input.
- [ ] Implement an `NSXPCListenerDelegate` that:
  - validates the new connection before acceptance
  - configures `remoteObjectInterface`
  - configures `exportedInterface`
  - exports the shared `AgentXPCService`
  - resumes accepted connections
- [ ] Implement experimental validation using the XPC audit token:
  - derive effective UID and PID
  - require the current console-user UID
  - resolve the client executable path
  - require `/Applications/PenguinFan Experimental.app/Contents/MacOS/FanControllerApp`
  - inspect the static code object with Security.framework
  - require identifier `com.local.PenguinFan.experimental`
- [ ] Reject every connection on validation error and log only non-sensitive failure reasons.
- [ ] Change agent startup:
  - no arguments: run the Mach-service XPC listener
  - existing `--socket ... --owner-uid ...`: retain legacy fallback behavior
- [ ] Keep one `AgentServer`, one SMC connection, signal handling, process lock, and watchdog for both entry paths.
- [ ] Run focused agent tests and release compilation.

---

### Task 3: Service Registration State

**Files:**
- Create: `Sources/FanControllerApp/PrivilegedServiceManager.swift`
- Create: `Tests/FanControllerAppTests/PrivilegedServiceManagerTests.swift`

**Interfaces:**
- Produces: `PrivilegedServiceState`
- Produces: `register()`, `unregister()`, `refreshStatus()`
- Produces: `makeControlClient() -> any ControlClient`
- Consumes: `SMAppService.daemon(plistName:)`

- [ ] Define states:

```swift
enum PrivilegedServiceState: Equatable {
    case notRegistered
    case registering
    case requiresApproval
    case enabled
    case notFound
    case failed(String)
}
```

- [ ] Map every `SMAppService.Status` case into the UI state.
- [ ] Inject a small service-registration protocol so state mapping and error behavior can be tested without changing the real machine.
- [ ] Implement `register()` with these rules:
  - already enabled: return immediately
  - not registered: call `register()`
  - requires approval: return `.requiresApproval`
  - denied or failed: return read-only failure
- [ ] Implement `unregister()` only after the runtime has restored System mode and disconnected.
- [ ] Implement `openApprovalSettings()` with `SMAppService.openSystemSettingsLoginItems()`.
- [ ] Implement `XPCControlClient` using:

```swift
NSXPCConnection(
    machServiceName: "com.local.PenguinFan.experimental.agent",
    options: .privileged
)
```

- [ ] Configure interruption and invalidation handlers to fail pending requests and force runtime recovery.
- [ ] Add a request timeout so a missing daemon cannot hang the UI.

---

### Task 4: First-Control Approval Flow

**Files:**
- Modify: `Sources/FanControllerApp/AppModel.swift`
- Modify: `Sources/FanControllerApp/RuntimeController.swift`
- Modify: `Sources/FanControllerApp/MenuBarView.swift`
- Test: `Tests/FanControllerAppTests/PrivilegedServiceManagerTests.swift`

**Interfaces:**
- Produces: `pendingPrivilegedMode: ControlMode?`
- Produces: approval and cancellation handlers
- Consumes: `PrivilegedServiceManager`

- [ ] When Curve or Manual is selected without an enabled service, store the requested mode and present a PenguinFan explanation alert.
- [ ] Alert copy:

```text
팬 제어 권한이 필요합니다
PenguinFan은 실제 팬 속도를 변경할 때만 macOS의 실험적 권한 서비스를 사용합니다.
```

- [ ] Provide `계속`, `취소`, and, when required, `시스템 설정 열기`.
- [ ] `취소` must restore the model to System mode without registration.
- [ ] `계속` must register, connect, verify `.status`, then apply the pending mode.
- [ ] A denied or invalid XPC connection must:
  - cancel heartbeat
  - restore System mode if a connection exists
  - set `.failed`
  - display an actionable Korean diagnostic
  - never silently invoke `osascript`
- [ ] Replace `AuthorizationLauncher.startAgent()` in the default path with `PrivilegedServiceManager.makeControlClient()`.
- [ ] Keep the legacy launcher callable only when an explicit experimental fallback setting is enabled.
- [ ] Preserve termination-box, sleep, wake, and stale-sensor behavior.

---

### Task 5: Settings and Diagnostics Controls

**Files:**
- Modify: `Sources/FanControllerApp/AppModel.swift`
- Modify: `Sources/FanControllerApp/SettingsView.swift`
- Modify: `Sources/FanControllerApp/DiagnosticsView.swift`

**Interfaces:**
- Consumes: published `PrivilegedServiceState`
- Produces: user-triggered approval settings and removal actions

- [ ] Add a `실험적 권한 서비스` settings section.
- [ ] Display one of: 미등록, 승인 대기, 활성, 찾을 수 없음, 오류.
- [ ] Add `시스템 설정에서 승인` only for `.requiresApproval`.
- [ ] Add `권한 서비스 제거` only when registered.
- [ ] Removal must first request System mode and wait for runtime disconnect.
- [ ] Add a diagnostics-only toggle titled `레거시 osascript fallback 허용`, default off.
- [ ] Explain that fallback causes the authorization dialog to display `osascript`.
- [ ] Never expose socket paths, credentials, or raw authorization records in UI.

---

### Task 6: LaunchDaemon Bundle Packaging

**Files:**
- Create: `Resources/LaunchDaemons/com.local.PenguinFan.experimental.agent.plist`
- Modify: `script/build_and_run.sh`
- Modify: `script/build_installer.sh`

**Interfaces:**
- Produces: `PenguinFan Experimental.app`
- Produces: `PenguinFan-Experimental-1.1.0.pkg`

- [ ] Create a plist containing:

```xml
<key>Label</key>
<string>com.local.PenguinFan.experimental.agent</string>
<key>BundleProgram</key>
<string>Contents/Helpers/FanControllerAgent</string>
<key>MachServices</key>
<dict>
  <key>com.local.PenguinFan.experimental.agent</key>
  <true/>
</dict>
<key>ProcessType</key>
<string>Interactive</string>
```

- [ ] Add an explicit `--experimental-helper` build flag.
- [ ] Experimental flag must set:
  - display name `PenguinFan Experimental`
  - bundle ID `com.local.PenguinFan.experimental`
  - version `1.1.0`
  - build `14`
  - output `dist-1.1.0/PenguinFan Experimental.app`
- [ ] Copy the helper plist into `Contents/Library/LaunchDaemons`.
- [ ] Sign the helper first, then the main executable, then the complete app bundle.
- [ ] Validate plist syntax, `BundleProgram`, Mach service label, bundle ID, helper executable, and ad-hoc signatures.
- [ ] Build a separate package that installs only `/Applications/PenguinFan Experimental.app`.
- [ ] Do not remove or replace `/Applications/PenguinFan.app`.

---

### Task 7: Safety and Local Validation

**Files:**
- Modify tests only if a discovered defect needs a regression case.

**Interfaces:**
- Produces: an evidence log for every validation-matrix item.

- [ ] Run all tests with the Xcode toolchain.
- [ ] Build the experimental package.
- [ ] Install through macOS Installer.
- [ ] Confirm stable 1.0.12 remains installed and runnable.
- [ ] Confirm System mode launches with no daemon registration.
- [ ] Select Curve and verify the PenguinFan explanation appears first.
- [ ] Approve the LaunchDaemon and verify no `osascript` process appears.
- [ ] Verify only UI plus `FanControllerAgent` run during control.
- [ ] Verify Curve and Manual fan writes and actual RPM response.
- [ ] Return to System mode and verify fan ownership restoration.
- [ ] Terminate the UI and verify watchdog restoration.
- [ ] Test sleep and wake.
- [ ] Remove the helper in Settings and verify `SMAppService` becomes unregistered.
- [ ] Attempt an unrelated local XPC client and verify rejection.
- [ ] Record ad-hoc signing or macOS-version limitations without weakening validation.

---

### Task 8: Experimental GitHub Prerelease

**Files:**
- Modify: `README.md`
- Create: `docs/experimental-smappservice.md`

**Interfaces:**
- Produces: a clearly labeled prerelease and rollback instructions.

- [ ] Document supported macOS versions, ad-hoc limitation, approval flow, removal, and fallback.
- [ ] Include rollback:
  - restore System mode
  - unregister helper
  - remove only `PenguinFan Experimental.app`
  - continue using stable PenguinFan
- [ ] Commit only experimental-helper files.
- [ ] Push without replacing the stable release tag.
- [ ] Create `v1.1.0-experimental.1` with `--prerelease`.
- [ ] Attach `PenguinFan-Experimental-1.1.0.pkg`.
- [ ] State that the build is free, MIT-licensed, experimental, ad-hoc signed, and not notarized.
