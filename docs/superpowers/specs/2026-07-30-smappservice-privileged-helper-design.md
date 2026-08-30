# PenguinFan SMAppService Privileged Helper Design

## Status

Experimental. This design uses ad-hoc code signing and is intended for local
validation before any stable public release.

## Goal

Replace the visible `osascript` authorization launcher with a macOS 13+
`SMAppService` LaunchDaemon and privileged XPC connection while preserving
PenguinFan's existing safety behavior.

## User Experience

1. Read-only temperature and RPM monitoring starts without elevated access.
2. The first Curve or Manual request presents a PenguinFan explanation sheet.
3. After the user continues, PenguinFan calls `SMAppService.register()`.
4. If macOS reports that approval is required, PenguinFan opens the Login Items
   system settings pane and shows concise enablement instructions.
5. Once approved, PenguinFan connects to the daemon through privileged XPC and
   applies the requested mode.
6. Later fan-control sessions reuse the registered daemon without displaying an
   `osascript` password dialog.
7. Settings shows the daemon status and provides an explicit removal action.

The application never stores an administrator password.

## Bundle Layout

The built application contains:

```text
PenguinFan.app/
  Contents/
    MacOS/FanControllerApp
    Helpers/FanControllerAgent
    Library/LaunchDaemons/com.local.M2MaxFanController.agent.plist
```

The LaunchDaemon property list uses:

- `Label`: `com.local.M2MaxFanController.agent`
- `BundleProgram`: `Contents/Helpers/FanControllerAgent`
- `MachServices`: exposes `com.local.M2MaxFanController.agent`
- `ProcessType`: `Interactive`

The helper is launched on demand by its Mach service rather than kept busy by
polling.

## Service Management

`PrivilegedServiceManager` owns:

- `SMAppService.daemon(plistName:)`
- registration and unregistration
- conversion of `SMAppService.Status` into UI-facing states
- opening the Login Items settings pane when approval is required
- creation of the privileged XPC client after approval

Registration begins only after a Curve or Manual request. System mode and
read-only monitoring never register the daemon.

## XPC Interface

The app connects with:

```swift
NSXPCConnection(
    machServiceName: "com.local.M2MaxFanController.agent",
    options: .privileged
)
```

The XPC protocol sends encoded `Data`:

```swift
@objc protocol FanControllerXPCProtocol {
    func handle(
        _ requestData: Data,
        withReply reply: @escaping (Data) -> Void
    )
}
```

Existing `ControlRequest`, `ControlResponse`, `ControlCommand`, and
`AgentServer` behavior remain the source of truth. JSON encoding keeps the XPC
surface small and avoids duplicating control semantics.

## Client Validation

The daemon rejects connections that do not satisfy all experimental checks:

- the XPC audit token identifies the current console user
- the executable resolves inside `/Applications/PenguinFan.app`
- the client has the expected bundle identifier
- static code validation succeeds

Because ad-hoc signing has no trusted Developer ID team anchor, this validation
is weaker than a production requirement tied to a Team ID. The settings and
diagnostics UI must label the helper `실험적 권한 서비스`.

## Safety

The following behavior is unchanged:

- heartbeat every two seconds while custom control is active
- watchdog restores System mode when heartbeat is lost
- response verification restores System mode when fans do not respond
- app termination requests System mode before disconnecting
- sleep requests System mode and wake starts read-only monitoring
- only one privileged daemon instance owns the SMC writer

Unregistering first requests System mode and daemon shutdown, then unregisters
the service.

## Migration and Fallback

- The first experimental build retains `AuthorizationLauncher` as a fallback.
- Fallback is disabled by default and must be enabled explicitly in diagnostics.
- If service registration is denied, PenguinFan remains read-only and explains
  how to approve the daemon.
- If XPC connection or client validation fails, PenguinFan restores System mode
  and reports the failure; it does not silently invoke `osascript`.
- Stable GitHub releases remain on the existing architecture until local
  registration, fan writes, watchdog recovery, sleep/wake, app update, and
  unregister flows are verified.

## Packaging and Signing

- Minimum macOS version remains 13.
- The app, helper, and complete bundle are ad-hoc signed in inside-out order.
- The build validates the LaunchDaemon plist and bundle paths.
- The installer remains ad-hoc signed and not Apple-notarized.
- The experimental package uses a prerelease version and must not replace the
  latest stable GitHub release automatically.

## Validation Matrix

1. Fresh install and first Curve authorization.
2. Denied approval remains read-only.
3. Approved helper starts without `osascript`.
4. Repeated Curve and Manual requests do not prompt again.
5. System mode restores fan ownership.
6. App termination and crash trigger watchdog recovery.
7. Sleep and wake restore safely.
8. App update preserves or correctly re-registers the daemon.
9. Explicit helper removal unregisters the daemon.
10. Unrelated local clients cannot invoke fan commands.

## References

- https://developer.apple.com/documentation/servicemanagement/smappservice
- https://developer.apple.com/documentation/servicemanagement/updating-helper-executables-from-earlier-versions-of-macos
- https://developer.apple.com/documentation/servicemanagement/smappservice/register()
