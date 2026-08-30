#!/usr/bin/env python3
"""
Product-style desktop UI for fan_controller.py
"""

from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional, Tuple

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk


APP_NAME = "M2 Max Fan Controller"
CURVE_DEFAULT = "55:1800,75:3400,90:6200"
SCRIPT_PATH = Path(__file__).with_name("fan_controller.py")
CONFIG_PATH = Path(__file__).with_name("fan_controller_config.json")
PLIST_TEMPLATE = Path(__file__).with_name("com.m2max.fancontroller.plist")
PLIST_TARGET = Path.home() / "Library" / "LaunchAgents" / "com.m2max.fancontroller.plist"
SERVICE_LABEL = "com.m2max.fancontroller"
LOG_STDOUT = "/tmp/fan_controller.out.log"
LOG_STDERR = "/tmp/fan_controller.err.log"


def parse_line_for_status(line: str):
    temperature = None
    rpm = None
    mode = None

    m_temp = re.search(r"([0-9]+(?:\\.[0-9]+)?)C", line)
    if m_temp:
        temperature = float(m_temp.group(1))

    m_rpm = re.search(r"([0-9]+)RPM", line)
    if m_rpm:
        rpm = int(m_rpm.group(1))

    m_mode = re.search(r"mode=([a-z]+)", line)
    if m_mode:
        raw_mode = m_mode.group(1).lower()
        if raw_mode == "auto":
            mode = "시스템자동"
        elif raw_mode == "curve":
            mode = "커브"
        elif raw_mode == "manual":
            mode = "수동"

    return temperature, rpm, mode


class FanControllerUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_NAME)
        self.root.geometry("920x680")

        self.proc: Optional[subprocess.Popen[str]] = None
        self.log_queue: queue.Queue[Tuple[str, str]] = queue.Queue()

        self.var_auto_temp = tk.StringVar(value="55")
        self.var_max_temp = tk.StringVar(value="90")
        self.var_emergency_temp = tk.StringVar(value="100")
        self.var_min_rpm = tk.StringVar(value="1800")
        self.var_max_rpm = tk.StringVar(value="6200")
        self.var_mode = tk.StringVar(value="auto")
        self.var_manual_rpm = tk.StringVar(value="3200")
        self.var_curve_points = tk.StringVar(value=CURVE_DEFAULT)
        self.var_interval = tk.StringVar(value="5")
        self.var_hysteresis = tk.StringVar(value="2.0")
        self.var_smoothing = tk.StringVar(value="0.35")
        self.var_fans = tk.StringVar(value="")
        self.var_dry_run = tk.BooleanVar(value=False)

        self.var_status = tk.StringVar(value="대기")
        self.var_temp = tk.StringVar(value="-")
        self.var_rpm = tk.StringVar(value="-")
        self.var_current_mode = tk.StringVar(value="-")
        self.var_root = tk.StringVar(value="")
        self.var_service = tk.StringVar(value="점검 필요")
        self.var_service_state = tk.StringVar(value="")

        self._setup_styles()
        self._build_header()
        self._build_form()
        self._build_status_box()
        self._build_controls()
        self._load_config()
        self._refresh_service_status()
        self._drain_queue()

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _setup_styles(self):
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("Card.TLabelframe", padding=12, relief="solid")
        style.configure("Title.TLabel", font=("SF Pro", 17, "bold"))
        style.configure("Header.TLabel", font=("SF Pro", 10))

    def _build_header(self):
        frame = ttk.Frame(self.root, padding=(16, 10, 16, 4))
        frame.pack(fill=tk.X)

        ttk.Label(frame, text=APP_NAME, style="Title.TLabel").pack(anchor=tk.W)

        if os.geteuid() != 0:
            self.var_root.set("현재 프로세스는 root가 아닙니다. 팬 제어는 sudo가 필요합니다.")
        else:
            self.var_root.set("루트 권한으로 실행 중입니다.")

        ttk.Label(frame, textvariable=self.var_root, style="Header.TLabel", foreground="#b00020").pack(
            anchor=tk.W, pady=(4, 0)
        )
        ttk.Label(frame, text="온도 기반 팬 속도 자동 제어", style="Header.TLabel").pack(
            anchor=tk.W, pady=(2, 0)
        )

    def _add_field(self, parent: ttk.Frame, label: str, variable: tk.StringVar, row: int, width: int = 12):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky=tk.W, padx=6, pady=5)
        entry = ttk.Entry(parent, textvariable=variable, width=width)
        entry.grid(row=row, column=1, sticky=tk.W, padx=6, pady=5)

    def _build_form(self):
        form = ttk.LabelFrame(self.root, text="제어 파라미터", style="Card.TLabelframe", padding=(12, 10))
        form.pack(fill=tk.X, padx=16, pady=8)

        left = ttk.Frame(form)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 18))
        for idx, (name, var) in enumerate(
            [
                ("auto_temp (°C)", self.var_auto_temp),
                ("max_temp (°C)", self.var_max_temp),
                ("emergency_temp (°C)", self.var_emergency_temp),
                ("min_rpm", self.var_min_rpm),
            ]
        ):
            self._add_field(left, name, var, idx)

        middle = ttk.Frame(form)
        middle.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 18))
        for idx, (name, var) in enumerate(
            [
                ("max_rpm", self.var_max_rpm),
                ("interval (초)", self.var_interval),
                ("hysteresis", self.var_hysteresis),
                ("smoothing (0~1)", self.var_smoothing),
            ]
        ):
            self._add_field(middle, name, var, idx)

        option = ttk.Frame(form)
        option.pack(side=tk.LEFT, fill=tk.Y)
        ttk.Label(option, text="fans (예: F0 F1, 비워두면 자동 탐지)").grid(
            row=0, column=0, sticky=tk.W, padx=6, pady=5
        )
        ttk.Entry(option, textvariable=self.var_fans, width=16).grid(
            row=1, column=0, sticky=tk.W, padx=6, pady=5
        )
        ttk.Checkbutton(option, text="Dry-run", variable=self.var_dry_run).grid(
            row=2, column=0, sticky=tk.W, padx=6, pady=10
        )

        mode_frame = ttk.LabelFrame(self.root, text="제어 모드", style="Card.TLabelframe", padding=(12, 10))
        mode_frame.pack(fill=tk.X, padx=16, pady=(0, 8))
        mode_select = ttk.Frame(mode_frame)
        mode_select.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(mode_select, text="모드:").pack(side=tk.LEFT, padx=(0, 8))
        ttk.Radiobutton(mode_select, text="시스템 자동", value="auto", variable=self.var_mode).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Radiobutton(mode_select, text="커브", value="curve", variable=self.var_mode).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Radiobutton(mode_select, text="수동", value="manual", variable=self.var_mode).pack(side=tk.LEFT)

        manual_row = ttk.Frame(mode_frame)
        manual_row.pack(fill=tk.X)
        self._add_field(manual_row, "수동 RPM", self.var_manual_rpm, 0)
        self._add_field(manual_row, "커브 점(온도:RPM)", self.var_curve_points, 1, width=38)
        self.var_curve_points.set(CURVE_DEFAULT)

        preset_row = ttk.Frame(self.root)
        preset_row.pack(fill=tk.X, padx=16)
        ttk.Button(preset_row, text="기본값 적용", command=self.apply_default).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(preset_row, text="설정 저장", command=self._save_config).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(preset_row, text="설정 불러오기", command=self._load_config).pack(side=tk.LEFT)

    def _build_status_box(self):
        status_box = ttk.LabelFrame(self.root, text="실시간 상태", style="Card.TLabelframe", padding=(12, 10))
        status_box.pack(fill=tk.X, padx=16, pady=(4, 8))

        row = ttk.Frame(status_box)
        row.pack(fill=tk.X)
        ttk.Label(row, text="진행 상태:", width=14).grid(row=0, column=0, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, textvariable=self.var_status, width=18).grid(row=0, column=1, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, text="온도:", width=14).grid(row=0, column=2, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, textvariable=self.var_temp).grid(row=0, column=3, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, text="목표 RPM:", width=14).grid(row=1, column=0, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, textvariable=self.var_rpm).grid(row=1, column=1, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, text="제어 모드:", width=14).grid(row=1, column=2, sticky=tk.W, padx=6, pady=4)
        ttk.Label(row, textvariable=self.var_current_mode).grid(row=1, column=3, sticky=tk.W, padx=6, pady=4)

        service_row = ttk.Frame(status_box)
        service_row.pack(fill=tk.X, pady=(8, 4))
        ttk.Label(service_row, text="서비스 상태:", width=14).pack(side=tk.LEFT, padx=6)
        ttk.Label(service_row, textvariable=self.var_service_state).pack(side=tk.LEFT, padx=6)

        log_label = ttk.Label(status_box, text="실행 로그", font=("SF Pro", 11, "bold"))
        log_label.pack(anchor=tk.W, pady=(6, 4))
        self.log_box = scrolledtext.ScrolledText(status_box, height=16, wrap=tk.WORD)
        self.log_box.pack(fill=tk.BOTH, expand=True)
        self.log_box.configure(state="disabled")

    def _build_controls(self):
        control = ttk.Frame(self.root, padding=(16, 4, 16, 12))
        control.pack(fill=tk.X)

        self.btn_start = ttk.Button(control, text="시작", command=self.start_controller)
        self.btn_stop = ttk.Button(control, text="중지", command=self.stop_controller, state=tk.DISABLED)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_stop.pack(side=tk.LEFT, padx=(0, 18))

        self.btn_install = ttk.Button(control, text="서비스 설치(로그인 시 자동 시작)", command=self.install_service)
        self.btn_remove = ttk.Button(control, text="서비스 제거", command=self.remove_service)
        self.btn_health = ttk.Button(control, text="시스템 점검", command=self.run_health_check)
        self.btn_log_open = ttk.Button(control, text="로그 폴더 열기", command=self.open_log_folder)
        self.btn_install.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_remove.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_health.pack(side=tk.LEFT, padx=(0, 8))
        self.btn_log_open.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_exit = ttk.Button(control, text="종료", command=self.on_close)
        self.btn_exit.pack(side=tk.RIGHT)

    def apply_default(self):
        self.var_auto_temp.set("55")
        self.var_max_temp.set("90")
        self.var_emergency_temp.set("100")
        self.var_min_rpm.set("1800")
        self.var_max_rpm.set("6200")
        self.var_interval.set("5")
        self.var_hysteresis.set("2.0")
        self.var_smoothing.set("0.35")
        self.var_mode.set("auto")
        self.var_manual_rpm.set("3200")
        self.var_curve_points.set(CURVE_DEFAULT)
        self.var_fans.set("")
        self.var_dry_run.set(False)
        self._append_log("기본값이 적용되었습니다.\n")

    def _append_log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert(tk.END, text)
        self.log_box.see(tk.END)
        self.log_box.configure(state="disabled")

        temp, rpm, mode = parse_line_for_status(text)
        if temp is not None:
            self.var_temp.set(f"{temp:.1f}°C")
        if rpm is not None:
            self.var_rpm.set(f"{rpm} RPM")
        if mode is not None:
            self.var_current_mode.set(mode)

    def _drain_queue(self):
        while not self.log_queue.empty():
            stream, line = self.log_queue.get_nowait()
            if stream == "err":
                line = f"[err] {line}"
            self._append_log(line)
        self.root.after(120, self._drain_queue)

    def _reader_thread(self, stream: str, pipe):
        for line in iter(pipe.readline, ""):
            self.log_queue.put((stream, line))
        pipe.close()

    def _watch_process(self):
        if not self.proc:
            return
        code = self.proc.wait()
        self.log_queue.put(("sys", f"프로세스 종료 코드: {code}\n"))
        self.root.after(0, lambda: self._on_process_exit(code))

    def _collect_params(self):
        try:
            auto_temp = float(self.var_auto_temp.get())
            max_temp = float(self.var_max_temp.get())
            emergency_temp = float(self.var_emergency_temp.get())
            min_rpm = int(self.var_min_rpm.get())
            max_rpm = int(self.var_max_rpm.get())
            interval = float(self.var_interval.get())
            hysteresis = float(self.var_hysteresis.get())
            smoothing = float(self.var_smoothing.get())
            manual_rpm = int(self.var_manual_rpm.get())
        except ValueError:
            raise ValueError("숫자 형식으로 입력되지 않은 값이 있습니다.")

        mode = self.var_mode.get()

        if mode not in {"auto", "curve", "manual"}:
            raise ValueError("제어 모드를 선택하세요.")
        if min_rpm <= 0 or max_rpm <= min_rpm:
            raise ValueError("max-rpm는 min-rpm보다 크고 0보다 커야 합니다.")
        if interval <= 0:
            raise ValueError("interval은 0보다 커야 합니다.")
        if hysteresis < 0:
            raise ValueError("hysteresis는 0 이상이어야 합니다.")
        if not (0 <= smoothing <= 1):
            raise ValueError("smoothing은 0~1 범위여야 합니다.")

        curve_points = []
        if mode == "curve":
            curve_points = self._parse_curve_points(self.var_curve_points.get())
        if mode == "auto":
            if max_temp <= auto_temp:
                raise ValueError("max-temp는 auto-temp보다 커야 합니다.")
            if emergency_temp <= max_temp:
                raise ValueError("emergency-temp는 max-temp보다 커야 합니다.")
        elif mode == "curve":
            if len(curve_points) < 2:
                raise ValueError("커브 모드에서는 최소 2개 이상의 온도:RPM 점이 필요합니다.")
            if curve_points[-1][1] > max_rpm:
                raise ValueError("커브 마지막 점 RPM은 max-rpm를 넘을 수 없습니다.")
            if curve_points[0][1] < 0:
                raise ValueError("커브 첫 번째 점 RPM은 0 이상이어야 합니다.")
            if curve_points[-1][1] < curve_points[0][1]:
                raise ValueError("커브 점 RPM은 온도와 같이 증가해야 합니다.")
        elif mode == "manual":
            if manual_rpm <= 0:
                raise ValueError("수동 모드 RPM은 0보다 커야 합니다.")
            if manual_rpm > max_rpm:
                raise ValueError("수동 모드 RPM은 max-rpm를 넘을 수 없습니다.")

        return {
            "auto_temp": auto_temp,
            "max_temp": max_temp,
            "emergency_temp": emergency_temp,
            "min_rpm": min_rpm,
            "max_rpm": max_rpm,
            "mode": mode,
            "manual_rpm": manual_rpm,
            "curve_points": curve_points,
            "interval": interval,
            "hysteresis": hysteresis,
            "smoothing": smoothing,
        }

    @staticmethod
    def _parse_curve_points(text: str):
        if not text:
            return []
        points: list[tuple[float, int]] = []
        for raw in re.split(r"[,\n;]+", text):
            token = raw.strip()
            if not token:
                continue
            if ":" in token:
                temp_s, rpm_s = token.split(":", 1)
            elif "," in token:
                temp_s, rpm_s = token.split(",", 1)
            else:
                raise ValueError(
                    "커브 점 형식이 잘못됐습니다. `온도:RPM` 또는 쉼표로 구분된 형식으로 입력하세요."
                )
            try:
                temp = float(temp_s.strip())
                rpm = int(rpm_s.strip())
            except ValueError as exc:
                raise ValueError(f"커브 점 오류: {token} ({exc})")
            points.append((temp, rpm))

        if len(points) < 2:
            return []

        points = sorted(points, key=lambda it: it[0])
        for (prev_t, prev_rpm), (next_t, next_rpm) in zip(points, points[1:]):
            if next_t == prev_t:
                raise ValueError("커브 온도는 중복될 수 없습니다.")
            if next_rpm < prev_rpm:
                raise ValueError("커브 RPM은 온도 증가에 따라 감소하면 안 됩니다.")
        return points

    @staticmethod
    def _escape_plist_value(value: str) -> str:
        return (
            value.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\"", "&quot;")
        )

    def _build_service_plist(self, args: list[str]) -> str:
        encoded_args = "\n".join(f"      <string>{self._escape_plist_value(arg)}</string>" for arg in args)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            "<plist version=\"1.0\">\n"
            "  <dict>\n"
            f"    <key>Label</key>\n"
            f"    <string>{self._escape_plist_value(SERVICE_LABEL)}</string>\n"
            "    <key>ProgramArguments</key>\n"
            "    <array>\n"
            f"      <string>{self._escape_plist_value(sys.executable)}</string>\n"
            f"      <string>{self._escape_plist_value(str(SCRIPT_PATH))}</string>\n"
            f"{encoded_args}\n"
            "    </array>\n"
            "    <key>RunAtLoad</key>\n"
            "    <true/>\n"
            "    <key>KeepAlive</key>\n"
            "    <true/>\n"
            f"    <key>StandardOutPath</key>\n"
            f"    <string>{self._escape_plist_value(LOG_STDOUT)}</string>\n"
            f"    <key>StandardErrorPath</key>\n"
            f"    <string>{self._escape_plist_value(LOG_STDERR)}</string>\n"
            "  </dict>\n"
            "</plist>\n"
        )

    def _build_args(self):
        p = self._collect_params()
        args = [
            sys.executable,
            str(SCRIPT_PATH),
            "--auto-temp",
            str(p["auto_temp"]),
            "--max-temp",
            str(p["max_temp"]),
            "--emergency-temp",
            str(p["emergency_temp"]),
            "--min-rpm",
            str(p["min_rpm"]),
            "--max-rpm",
            str(p["max_rpm"]),
            "--interval",
            str(p["interval"]),
            "--hysteresis",
            str(p["hysteresis"]),
            "--smoothing",
            str(p["smoothing"]),
            "--mode",
            str(p["mode"]),
        ]
        if p["mode"] == "manual":
            args.extend(["--manual-rpm", str(p["manual_rpm"])])
        elif p["mode"] == "curve":
            for temp, rpm in p["curve_points"]:
                args.extend(["--curve", f"{temp}:{rpm}"])
        fans = self.var_fans.get().strip()
        if fans:
            args.extend(["--fans", *fans.split()])
        if self.var_dry_run.get():
            args.append("--dry-run")
        return args

    def run_health_check(self):
        self.var_status.set("점검 중")
        smc = shutil.which("smc")
        if not smc:
            messagebox.showerror("점검 실패", "smc 바이너리를 찾을 수 없습니다. PATH 또는 설치 상태를 확인하세요.")
            self.var_status.set("점검 실패")
            return
        if not Path("/usr/bin/powermetrics").exists():
            messagebox.showerror("점검 실패", "powermetrics 바이너리를 찾을 수 없습니다.")
            self.var_status.set("점검 실패")
            return

        try:
            _ = self._collect_params()
        except ValueError as exc:
            messagebox.showerror("점검 실패", str(exc))
            self.var_status.set("점검 실패")
            return

        args = self._build_args()
        args.extend(["--check-only"])

        result = subprocess.run(
            args,
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            messagebox.showerror("점검 실패", f"{result.stderr or result.stdout}")
            self.var_status.set("점검 실패")
            self._append_log(result.stderr or result.stdout)
            return

        self._append_log("시스템 점검 통과\\n")
        try:
            payload = json.loads(result.stdout or "{}")
            fan_ids = payload.get("fan_ids")
            fan_ids_text = ", ".join(fan_ids) if isinstance(fan_ids, list) and fan_ids else "-"
            if fan_ids is not None and not fan_ids_text:
                fan_ids_text = str(fan_ids)

            settings = payload.get("settings", {})
            self._append_log(f"smc_path={payload.get('smc_path')}\\n")
            self._append_log(f"powermetrics={payload.get('powermetrics')}\\n")
            self._append_log(f"fans={fan_ids_text}\\n")
            self._append_log(
                "settings="
                f"auto={settings.get('auto_temp')} "
                f"max={settings.get('max_temp')} "
                f"emergency={settings.get('emergency_temp')} "
                f"min_rpm={settings.get('min_rpm')} max_rpm={settings.get('max_rpm')}\\n"
            )
            self._append_log(
                f"mode={settings.get('mode')} manual_rpm={settings.get('manual_rpm')}\\n"
            )
            self._append_log(
                f"curve_points={settings.get('curve_points')}\\n"
            )
            self._append_log(
                f"interval={settings.get('interval')} "
                f"hysteresis={settings.get('hysteresis')} "
                f"smoothing={settings.get('smoothing')}\\n"
            )
            self._append_log(f"current_temp={payload.get('current_temp')} readable={payload.get('temp_readable')}\\n")
            self._append_log(f"dry_run={payload.get('dry_run')}\\n")
        except Exception:
            self._append_log(f"{result.stdout}\\n")
        messagebox.showinfo("점검 완료", "시스템 점검을 통과했습니다.")
        self.var_status.set("점검 완료")

    def _set_control_state(self, running: bool):
        if running:
            self.btn_start.config(state=tk.DISABLED)
            self.btn_stop.config(state=tk.NORMAL)
            self.btn_health.config(state=tk.DISABLED)
            self.btn_install.config(state=tk.DISABLED)
            self.btn_remove.config(state=tk.DISABLED)
            self.btn_log_open.config(state=tk.DISABLED)
        else:
            self.btn_start.config(state=tk.NORMAL)
            self.btn_stop.config(state=tk.DISABLED)
            self.btn_health.config(state=tk.NORMAL)
            self.btn_install.config(state=tk.NORMAL)
            self.btn_remove.config(state=tk.NORMAL)
            self.btn_log_open.config(state=tk.NORMAL)

    def start_controller(self):
        if self.proc is not None:
            return

        if os.geteuid() != 0 and not self.var_dry_run.get():
            messagebox.showwarning(
                "권한 필요",
                "팬 제어는 root 권한이 필요합니다.\n\n"
                "현재는 dry-run 모드만 동작합니다.\n"
                "실제 적용은 sudo로 실행해 주세요.",
            )
            return

        try:
            args = self._build_args()
        except ValueError as exc:
            messagebox.showerror("입력 오류", str(exc))
            return

        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", tk.END)
        self.log_box.configure(state="disabled")
        self.var_status.set("실행 중")
        self.var_service.set("수동 실행")

        self._append_log(f"실행: {Path(args[0]).name} {' '.join(args[1:])}\n")

        self.proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
        )

        self._set_control_state(True)
        threading.Thread(target=self._reader_thread, args=("out", self.proc.stdout), daemon=True).start()
        threading.Thread(target=self._reader_thread, args=("err", self.proc.stderr), daemon=True).start()
        threading.Thread(target=self._watch_process, daemon=True).start()

    def stop_controller(self):
        if self.proc is None:
            return
        self.var_status.set("중지 요청 중")
        self.proc.terminate()

    def _on_process_exit(self, _code: int | None = None):
        self.proc = None
        self.var_status.set("중지됨")
        self.var_service.set("")
        self._set_control_state(False)

    def _run_launchctl(self, args, check=False):
        return subprocess.run(
            ["launchctl", *args],
            text=True,
            capture_output=True,
            check=check,
        )

    def _refresh_service_status(self):
        try:
            if PLIST_TARGET.exists():
                loaded = self._run_launchctl(["list", SERVICE_LABEL]).returncode == 0
                self.var_service_state.set("설치됨(실행중)" if loaded else "설치됨(중지됨)")
            else:
                self.var_service_state.set("미설치")
        except Exception:
            self.var_service_state.set("확인 실패")

        self.root.after(3000, self._refresh_service_status)

    def install_service(self):
        try:
            if os.geteuid() != 0 and not self.var_dry_run.get():
                messagebox.showerror(
                    "서비스 설치 실패",
                    "서비스는 시스템 제어 권한이 필요해 루트 실행이 보장되지 않습니다.\n"
                    "지금은 dry-run 모드에서만 설치 가능합니다."
                )
                return

            args = self._build_args()
            if len(args) == 0:
                messagebox.showerror("서비스 설치 실패", "실행 인자가 비어 있습니다.")
                return
            service_args = args[2:]

            PLIST_TARGET.parent.mkdir(parents=True, exist_ok=True)
            PLIST_TARGET.write_text(self._build_service_plist(service_args), encoding="utf-8")
            self._run_launchctl(["bootout", f"gui/{os.getuid()}", str(PLIST_TARGET)], check=False)
            result = self._run_launchctl(["bootstrap", f"gui/{os.getuid()}", str(PLIST_TARGET)], check=True)
            if result.returncode == 0:
                self._append_log("서비스가 설치/등록되었습니다.\n")
                messagebox.showinfo("완료", "서비스 설치가 완료되었습니다.")
            self._refresh_service_status()
        except subprocess.CalledProcessError as exc:
            messagebox.showerror("서비스 설치 실패", f"launchctl bootstrap 실패: {exc}\n{exc.stderr}")
        except Exception as exc:
            messagebox.showerror("서비스 설치 실패", str(exc))

    def remove_service(self):
        try:
            self._run_launchctl(["bootout", f"gui/{os.getuid()}", str(PLIST_TARGET)], check=False)
            if PLIST_TARGET.exists():
                PLIST_TARGET.unlink()
            self._append_log("서비스가 제거되었습니다.\n")
            messagebox.showinfo("완료", "서비스 제거가 완료되었습니다.")
            self._refresh_service_status()
        except Exception as exc:
            messagebox.showerror("서비스 제거 실패", str(exc))

    def open_log_folder(self):
        try:
            subprocess.Popen(["open", "/tmp"])
            self._append_log(f"로그 위치: {LOG_STDOUT}, {LOG_STDERR}\n")
        except Exception as exc:
            self._append_log(f"로그 폴더 열기 실패: {exc}\n")

    def _save_config(self):
        payload = {
            "auto_temp": self.var_auto_temp.get(),
            "max_temp": self.var_max_temp.get(),
            "emergency_temp": self.var_emergency_temp.get(),
            "min_rpm": self.var_min_rpm.get(),
            "max_rpm": self.var_max_rpm.get(),
            "interval": self.var_interval.get(),
            "hysteresis": self.var_hysteresis.get(),
            "smoothing": self.var_smoothing.get(),
            "mode": self.var_mode.get(),
            "manual_rpm": self.var_manual_rpm.get(),
            "curve_points": self.var_curve_points.get(),
            "fans": self.var_fans.get(),
            "dry_run": self.var_dry_run.get(),
        }
        with CONFIG_PATH.open("w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
        self._append_log(f"설정 저장: {CONFIG_PATH}\n")

    def _load_config(self):
        if not CONFIG_PATH.exists():
            return

        try:
            with CONFIG_PATH.open("r", encoding="utf-8") as fp:
                p = json.load(fp)
            self.var_auto_temp.set(p.get("auto_temp", self.var_auto_temp.get()))
            self.var_max_temp.set(p.get("max_temp", self.var_max_temp.get()))
            self.var_emergency_temp.set(p.get("emergency_temp", self.var_emergency_temp.get()))
            self.var_min_rpm.set(p.get("min_rpm", self.var_min_rpm.get()))
            self.var_max_rpm.set(p.get("max_rpm", self.var_max_rpm.get()))
            self.var_interval.set(p.get("interval", self.var_interval.get()))
            self.var_hysteresis.set(p.get("hysteresis", self.var_hysteresis.get()))
            self.var_smoothing.set(p.get("smoothing", self.var_smoothing.get()))
            self.var_mode.set(p.get("mode", self.var_mode.get()))
            self.var_manual_rpm.set(p.get("manual_rpm", self.var_manual_rpm.get()))
            self.var_curve_points.set(p.get("curve_points", self.var_curve_points.get()))
            self.var_fans.set(p.get("fans", self.var_fans.get()))
            self.var_dry_run.set(bool(p.get("dry_run", self.var_dry_run.get())))
            self._append_log(f"설정 불러오기 완료: {CONFIG_PATH}\n")
        except Exception:
            self._append_log("설정 로드 실패\n")

    def on_close(self):
        if self.proc is not None:
            if not messagebox.askokcancel("종료", "현재 제어를 종료하고 앱을 닫을까요?"):
                return
            try:
                self.stop_controller()
            except Exception:
                pass
        self.root.destroy()


def main():
    root = tk.Tk()
    FanControllerUI(root)
    root.mainloop()


if __name__ == "__main__":
    main()
