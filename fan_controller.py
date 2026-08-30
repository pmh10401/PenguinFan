#!/usr/bin/env python3
"""
Dynamic fan controller for Apple Silicon Macs using powermetrics + smc.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime


@dataclass
class Config:
    auto_temp: float
    max_temp: float
    emergency_temp: float
    min_rpm: int
    max_rpm: int
    mode: str
    interval: float
    hysteresis: float
    smoothing: float
    manual_rpm: int
    curve_points: list[tuple[float, int]]
    dry_run: bool
    smc_path: str
    powermetrics_binary: str = "/usr/bin/powermetrics"


def parse_curve_points(raw: list[str] | None) -> list[tuple[float, int]]:
    if not raw:
        return [(55.0, 1800), (75.0, 3400), (90.0, 6200)]

    points: list[tuple[float, int]] = []
    for token in raw:
        token = token.strip()
        if not token:
            continue

        if ":" in token:
            parts = token.split(":", 1)
        elif "," in token:
            parts = token.split(",", 1)
        else:
            raise ValueError(
                "curve point format is invalid. use `온도:RPM` or `온도,RPM`, e.g. --curve 55:1800"
            )

        try:
            temperature = float(parts[0].strip())
            rpm = int(parts[1].strip())
        except ValueError as exc:
            raise ValueError(f"invalid curve point '{token}': {exc}")

        if rpm < 0:
            raise ValueError("curve rpm must be 0 or greater")
        if temperature < 0:
            raise ValueError("curve temperature must be 0 or greater")

        points.append((temperature, rpm))

    if len(points) < 2:
        raise ValueError("curve mode requires at least two points")

    points = sorted(points, key=lambda x: x[0])
    for (prev_t, prev_rpm), (next_t, next_rpm) in zip(points, points[1:]):
        if prev_t == next_t:
            raise ValueError("curve temperatures must be strictly increasing")
        if next_t < prev_t:
            raise ValueError("curve temperatures must be in ascending order")
        if next_rpm < prev_rpm:
            raise ValueError("curve rpm must be non-decreasing with temperature")

    return points


def validate_curve_points(points: list[tuple[float, int]], max_rpm: int) -> None:
    for temp, rpm in points:
        if rpm > max_rpm:
            raise ValueError(f"curve rpm {rpm} exceeds max-rpm {max_rpm} at {temp}C")


def calculate_target_rpm(temp: float, cfg: Config) -> int:
    if temp >= cfg.max_temp:
        return cfg.max_rpm
    if temp <= cfg.auto_temp:
        return cfg.min_rpm

    ratio = (temp - cfg.auto_temp) / max(cfg.max_temp - cfg.auto_temp, 0.001)
    return int(cfg.min_rpm + ratio * (cfg.max_rpm - cfg.min_rpm))


def calculate_curve_target_rpm(temp: float, points: list[tuple[float, int]]) -> int:
    if not points:
        raise ValueError("curve mode requires curve points")

    if temp <= points[0][0]:
        return points[0][1]
    if temp >= points[-1][0]:
        return points[-1][1]

    for idx in range(len(points) - 1):
        low_t, low_rpm = points[idx]
        high_t, high_rpm = points[idx + 1]
        if low_t <= temp <= high_t:
            if temp == high_t:
                return high_rpm
            ratio = (temp - low_t) / (high_t - low_t)
            return int(low_rpm + (high_rpm - low_rpm) * ratio)

    raise RuntimeError("curve interpolation failed")


class SMCController:
    def __init__(self, smc_path: str):
        self.smc = smc_path

    def run(self, args, check: bool = True) -> str:
        cmd = [self.smc, *args]
        result = subprocess.run(
            cmd,
            text=True,
            capture_output=True,
            check=check,
        )
        return result.stdout + result.stderr

    def list_keys(self) -> str:
        return self.run(["-l"])

    def discover_fans(self):
        text = self.list_keys()
        fans = set(re.findall(r"^(F\d+)Md", text, flags=re.MULTILINE))
        if fans:
            return sorted(fans, key=lambda fan: int(fan[1:]))
        return ["F0", "F1"]

    def write_key(self, key: str, value: int) -> None:
        self.run(["-k", key, "-w", str(value)])

    def set_auto(self, fan_ids):
        for fan_id in fan_ids:
            self.write_key(f"{fan_id}Md", 0)

    def set_manual(self, fan_ids):
        for fan_id in fan_ids:
            self.write_key(f"{fan_id}Md", 1)

    def set_target(self, fan_ids, rpm: int):
        for fan_id in fan_ids:
            self.write_key(f"{fan_id}Tg", rpm)


def parse_temperature(output: str) -> float | None:
    patterns = [
        r"CPU die temperature:\s*([0-9]+(?:\.[0-9]+)?)",
        r"GPU die temperature:\s*([0-9]+(?:\.[0-9]+)?)",
        r"CPU package temperature:\s*([0-9]+(?:\.[0-9]+)?)",
        r"CPU Proximity.*temperature:\s*([0-9]+(?:\.[0-9]+)?)",
    ]
    values: list[float] = []
    for pattern in patterns:
        values.extend(float(v) for v in re.findall(pattern, output))
    if values:
        return max(values)
    return None


def get_max_temperature(powermetrics_binary: str):
    try:
        proc = subprocess.run(
            [powermetrics_binary, "-n", "1", "-s", "smc"],
            text=True,
            capture_output=True,
            check=True,
        )
    except FileNotFoundError:
        print("powermetrics command not found.", file=sys.stderr)
        return None
    except subprocess.CalledProcessError as exc:
        print(f"powermetrics failed: {exc}", file=sys.stderr)
        return None

    return parse_temperature(proc.stdout)


def clamp(v: int, low: int, high: int) -> int:
    return max(low, min(high, v))


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def validate_config(cfg: Config) -> None:
    if not (0 <= cfg.smoothing <= 1):
        raise ValueError("smoothing should be between 0 and 1")

    if cfg.mode == "auto":
        if cfg.max_temp <= cfg.auto_temp:
            raise ValueError("max-temp must be greater than auto-temp")
        if cfg.emergency_temp <= cfg.max_temp:
            raise ValueError("emergency-temp should be greater than max-temp")

    if cfg.min_rpm <= 0 or cfg.max_rpm <= cfg.min_rpm:
        raise ValueError("max-rpm should be greater than min-rpm and both must be positive")

    if cfg.interval <= 0:
        raise ValueError("interval must be greater than 0")

    if cfg.mode == "manual":
        if cfg.manual_rpm <= 0:
            raise ValueError("manual-rpm must be greater than 0")
        if cfg.manual_rpm > cfg.max_rpm:
            raise ValueError("manual-rpm must not exceed max-rpm")

    if cfg.mode == "curve":
        validate_curve_points(cfg.curve_points, cfg.max_rpm)

    if cfg.mode not in {"auto", "curve", "manual"}:
        raise ValueError("mode must be one of auto, curve, or manual")

    if not os.path.exists(cfg.powermetrics_binary):
        raise FileNotFoundError(f"powermetrics binary not found: {cfg.powermetrics_binary}")


def parse_args():
    p = argparse.ArgumentParser(description="M2 Max dynamic fan control helper")
    p.add_argument("--auto-temp", type=float, default=55.0, help="Below this temp => auto mode")
    p.add_argument("--max-temp", type=float, default=90.0, help="Upper temp used for max fan mapping")
    p.add_argument(
        "--emergency-temp",
        type=float,
        default=100.0,
        help="Force max RPM when exceeded",
    )
    p.add_argument("--min-rpm", type=int, default=1800)
    p.add_argument("--max-rpm", type=int, default=6200)
    p.add_argument(
        "--mode",
        choices=("auto", "curve", "manual"),
        default="auto",
        help="Control mode",
    )
    p.add_argument("--manual-rpm", type=int, default=3200, help="RPM for manual mode")
    p.add_argument(
        "--curve",
        action="append",
        default=None,
        help="Curve point format: temp:rpm. Can be repeated multiple times.",
    )
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--hysteresis", type=float, default=2.0, help="Auto/manual switch deadband")
    p.add_argument("--smoothing", type=float, default=0.35, help="0..1, target smoothing factor")
    p.add_argument("--powermetrics-path", default="/usr/bin/powermetrics", help="Path to powermetrics binary")
    p.add_argument("--smc-path", default=None, help="Path to smc binary, default auto")
    p.add_argument("--dry-run", action="store_true", help="Print intended actions only")
    p.add_argument("--fans", nargs="*", default=None, help="Optional fan IDs, e.g. F0 F1")
    p.add_argument(
        "--check-only",
        action="store_true",
        help="Validate config and print runtime diagnostics without entering loop",
    )
    return p.parse_args()


def main():
    args = parse_args()

    smc_path = args.smc_path or shutil.which("smc")
    if not smc_path:
        print("smc command not found. Install smc CLI and retry.")
        return 1

    cfg = Config(
        auto_temp=args.auto_temp,
        max_temp=args.max_temp,
        emergency_temp=args.emergency_temp,
        min_rpm=args.min_rpm,
        max_rpm=args.max_rpm,
        mode=args.mode,
        interval=args.interval,
        hysteresis=args.hysteresis,
        smoothing=clamp(int(args.smoothing * 100), 0, 100) / 100.0,
        manual_rpm=args.manual_rpm,
        curve_points=parse_curve_points(args.curve),
        dry_run=args.dry_run,
        smc_path=smc_path,
        powermetrics_binary=args.powermetrics_path,
    )

    try:
        validate_config(cfg)
    except (ValueError, FileNotFoundError) as exc:
        print(exc)
        return 1

    if not cfg.dry_run and os.geteuid() != 0:
        print("This program must run as root for fan write operations.")
        return 1

    controller = SMCController(cfg.smc_path)
    fan_ids = args.fans or controller.discover_fans()
    fan_ids = list(dict.fromkeys(fan_ids))
    log(f"Detected fan IDs: {', '.join(fan_ids)}")
    log(f"Running mode: {cfg.mode}")

    state = {
        "manual": False,
        "target_rpm": (
            cfg.curve_points[0][1]
            if cfg.mode == "curve"
            else cfg.manual_rpm if cfg.mode == "manual" else cfg.min_rpm
        ),
    }

    def cleanup(*_):
        if cfg.dry_run:
            log("Dry-run exit requested. Nothing written.")
            raise SystemExit(0)

        try:
            controller.set_auto(fan_ids)
            log("Restored auto fan mode on exit.")
        except Exception as exc:
            log(f"Failed to restore auto mode: {exc}")
        raise SystemExit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    if args.check_only:
        temp = get_max_temperature(cfg.powermetrics_binary)
        payload = {
            "check": "ok",
            "smc_path": cfg.smc_path,
            "powermetrics": cfg.powermetrics_binary,
            "fan_ids": fan_ids,
            "temp_readable": temp is not None,
            "current_temp": temp,
            "dry_run": cfg.dry_run,
            "settings": {
                "mode": cfg.mode,
                "auto_temp": cfg.auto_temp,
                "max_temp": cfg.max_temp,
                "emergency_temp": cfg.emergency_temp,
                "min_rpm": cfg.min_rpm,
                "max_rpm": cfg.max_rpm,
                "manual_rpm": cfg.manual_rpm,
                "curve_points": cfg.curve_points,
                "interval": cfg.interval,
                "hysteresis": cfg.hysteresis,
                "smoothing": cfg.smoothing,
            },
        }
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    log("Starting dynamic fan loop...")
    while True:
        try:
            temp = get_max_temperature(cfg.powermetrics_binary)
            if temp is None:
                log("No temperature reading available; skip this cycle.")
                time.sleep(cfg.interval)
                continue

            if cfg.mode == "auto":
                if temp <= cfg.auto_temp - cfg.hysteresis:
                    if state["manual"]:
                        state["manual"] = False
                        if not cfg.dry_run:
                            controller.set_auto(fan_ids)
                        log(f"{temp:.1f}C <= auto band => AUTO mode")
                    else:
                        log(f"{temp:.1f}C in AUTO band")
                    time.sleep(cfg.interval)
                    continue

                if not state["manual"] and temp > cfg.auto_temp + cfg.hysteresis:
                    state["manual"] = True
                    log(f"{temp:.1f}C > {cfg.auto_temp + cfg.hysteresis}C => manual mode")
                    if not cfg.dry_run:
                        controller.set_manual(fan_ids)

                target = calculate_target_rpm(temp, cfg)
                min_target = cfg.min_rpm
                max_target = cfg.max_rpm
            elif cfg.mode == "manual":
                if not state["manual"]:
                    state["manual"] = True
                    if not cfg.dry_run:
                        controller.set_manual(fan_ids)
                target = cfg.manual_rpm
                min_target = 0
                max_target = cfg.max_rpm
            elif cfg.mode == "curve":
                if not state["manual"]:
                    state["manual"] = True
                    if not cfg.dry_run:
                        controller.set_manual(fan_ids)
                target = calculate_curve_target_rpm(temp, cfg.curve_points)
                min_target = 0
                max_target = cfg.max_rpm
            else:
                raise RuntimeError(f"unsupported mode: {cfg.mode}")

            if temp >= cfg.emergency_temp and cfg.mode in {"auto", "curve"}:
                target = cfg.max_rpm

            target = clamp(int(target), min_target, max_target)
            smoothed = int(
                state["target_rpm"] * (1 - cfg.smoothing) + target * cfg.smoothing
            )
            state["target_rpm"] = clamp(smoothed, min_target, max_target)

            if not cfg.dry_run:
                if not state["manual"] and cfg.mode != "auto":
                    controller.set_manual(fan_ids)
                controller.set_target(fan_ids, state["target_rpm"])

            log(
                f"{temp:.1f}C -> {'DRY' if cfg.dry_run else 'WRITE'} "
                f"{state['target_rpm']}RPM (mode={cfg.mode}, manual={state['manual']})"
            )
            time.sleep(cfg.interval)
        except KeyboardInterrupt:
            cleanup()
        except Exception as exc:
            log(f"Loop error: {exc}")
            time.sleep(cfg.interval)


if __name__ == "__main__":
    raise SystemExit(main())
