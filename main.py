import customtkinter as ctk
import socket
import threading
import time
import subprocess
import platform
import sqlite3
import json
import os
from datetime import datetime
from PIL import Image, ImageDraw
import pystray

# ==================== НАСТРОЙКИ ====================
BROADCAST_IP = "192.168.100.255"
PORT = 9
AGENT_PORT = 5000
DB_FILE = "alice_logs.db"
DEVICES_FILE = "devices.json"
SETTINGS_FILE = "settings.json"
# ===================================================

COLOR_BG          = "#0a0612"
COLOR_SIDEBAR     = "#120a1f"
COLOR_CARD        = "#1a1028"
COLOR_CARD_HOVER  = "#241736"
COLOR_ACCENT      = "#a855f7"
COLOR_ACCENT_2    = "#22d3ee"
COLOR_TEXT        = "#e9d5ff"
COLOR_TEXT_DIM    = "#8b7ba8"
COLOR_SUCCESS     = "#4ade80"
COLOR_ERROR       = "#f87171"
COLOR_WARNING     = "#fbbf24"
COLOR_DISABLED    = "#4a3d5c"

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ==================== SETTINGS MANAGER ====================
class SettingsManager:
    def __init__(self, filepath):
        self.filepath = filepath
        self.settings = {
            "ping_interval": 5,
            "theme": "SAO Purple",
            "minimize_to_tray": True,
            "notifications": True
        }
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    self.settings.update(json.load(f))
            except:
                pass

    def save(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, indent=4)

    def get(self, key, default=None):
        return self.settings.get(key, default)

    def set(self, key, value):
        self.settings[key] = value
        self.save()


# ==================== DEVICE MANAGER ====================
class DeviceManager:
    def __init__(self, filepath):
        self.filepath = filepath
        self.devices = []
        self.load()

    def load(self):
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, "r", encoding="utf-8") as f:
                    self.devices = json.load(f)
            except:
                self.devices = []
        else:
            self.devices = [{
                "name": "Gaming PC",
                "ip": "192.168.100.36",
                "mac": "4C:CF:7C:C0:AC:1A",
                "broadcast": BROADCAST_IP,
                "port": PORT,
            }]
            self.save()

    def save(self):
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(self.devices, f, indent=4, ensure_ascii=False)

    def add(self, d): self.devices.append(d); self.save()
    def update(self, i, d): self.devices[i] = d; self.save()
    def remove(self, i): self.devices.pop(i); self.save()
    def get_all(self): return self.devices


# ==================== DATABASE ====================
class DatabaseManager:
    def __init__(self, db_path):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT, device_ip TEXT,
                    operation TEXT, status TEXT, details TEXT
                )
            """)
            conn.commit()

    def add_log(self, ip, op, status, details=""):
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO logs (timestamp, device_ip, operation, status, details) VALUES (?, ?, ?, ?, ?)",
                (ts, ip, op, status, details)
            )
            conn.commit()

    def get_logs(self, search="", filter_op="All"):
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            q = "SELECT * FROM logs WHERE 1=1"
            p = []
            if search:
                q += " AND (device_ip LIKE ? OR details LIKE ? OR operation LIKE ?)"
                like = f"%{search}%"
                p.extend([like, like, like])
            if filter_op != "All":
                q += " AND operation = ?"
                p.append(filter_op)
            q += " ORDER BY id DESC"
            return [dict(r) for r in conn.execute(q, p).fetchall()]

    def clear_logs(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM logs")
            conn.commit()


# ==================== СЕТЬ ====================
def build_magic_packet(mac):
    m = mac.replace(":", "").replace("-", "").replace(".", "").upper()
    return b"\xff" * 6 + bytes.fromhex(m) * 16

def send_wol(mac, broadcast, port):
    try:
        payload = build_magic_packet(mac)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.sendto(payload, (broadcast, port))
        return True, None
    except Exception as e:
        return False, str(e)

def ping_host(ip, timeout_ms=1000):
    try:
        if platform.system().lower() == "windows":
            cmd = ["ping", "-n", "1", "-w", str(timeout_ms), ip]
        else:
            cmd = ["ping", "-c", "1", "-W", str(max(1, timeout_ms // 1000)), ip]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        return r.returncode == 0
    except:
        return False

def check_agent(ip, port=AGENT_PORT, timeout=1):
    """Проверяет, запущен ли агент на целевом ПК."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect((ip, port))
            return True
    except:
        return False

def send_agent_command(ip, action, port=AGENT_PORT, timeout=3):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect((ip, port))
            s.sendall(json.dumps({"action": action}).encode())
            resp = s.recv(1024).decode()
            return True, resp
    except socket.timeout:
        return False, "timeout"
    except ConnectionRefusedError:
        return False, "agent not running"
    except Exception as e:
        return False, str(e)


# ==================== UI ====================
class SidebarButton(ctk.CTkButton):
    def __init__(self, master, text, icon, command, **kwargs):
        super().__init__(
            master, text=f"  {icon}   {text}", anchor="w",
            font=("Segoe UI", 14), fg_color="transparent",
            hover_color=COLOR_CARD_HOVER, text_color=COLOR_TEXT_DIM,
            height=44, corner_radius=8, command=command, **kwargs,
        )
    def set_active(self, active):
        if active:
            self.configure(fg_color=COLOR_CARD, text_color=COLOR_ACCENT)
        else:
            self.configure(fg_color="transparent", text_color=COLOR_TEXT_DIM)


class DeviceCard(ctk.CTkFrame):
    def __init__(self, master, device, app):
        super().__init__(master, fg_color=COLOR_CARD, corner_radius=14,
                         border_width=1, border_color=COLOR_ACCENT)
        self.app = app
        self.device = device
        self.ip = device["ip"]
        self.agent_online = False

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(16, 4))
        ctk.CTkLabel(top, text=device["name"], font=("Segoe UI", 18, "bold"),
                     text_color=COLOR_TEXT).pack(side="left")
        self.status_label = ctk.CTkLabel(top, text="⬤  CHECKING...",
                                         font=("Segoe UI", 12, "bold"),
                                         text_color=COLOR_TEXT_DIM)
        self.status_label.pack(side="right")

        info = ctk.CTkFrame(self, fg_color="transparent")
        info.pack(fill="x", padx=18, pady=(0, 10))
        ctk.CTkLabel(info, text=f"IP:  {device['ip']}", font=("Consolas", 12),
                     text_color=COLOR_TEXT_DIM).pack(anchor="w")
        ctk.CTkLabel(info, text=f"MAC: {device['mac']}", font=("Consolas", 12),
                     text_color=COLOR_TEXT_DIM).pack(anchor="w")

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=18, pady=(0, 8))
        self.wake_btn = ctk.CTkButton(btns, text="⚡ WAKE", font=("Segoe UI", 13, "bold"),
                                      fg_color=COLOR_ACCENT, hover_color="#8b3fd6",
                                      text_color="white", height=36, corner_radius=8,
                                      command=self._on_wake)
        self.wake_btn.pack(side="left", expand=True, fill="x", padx=(0, 6))
        
        self.shutdown_btn = ctk.CTkButton(btns, text="⏻ SHUTDOWN", font=("Segoe UI", 13, "bold"),
                                          fg_color=COLOR_CARD_HOVER, hover_color="#3a1e50",
                                          text_color=COLOR_ERROR, height=36, corner_radius=8,
                                          command=lambda: self.app.action_power(self.device, self, "shutdown"))
        self.shutdown_btn.pack(side="left", expand=True, fill="x", padx=(6, 0))

        btns2 = ctk.CTkFrame(self, fg_color="transparent")
        btns2.pack(fill="x", padx=18, pady=(0, 8))
        self.restart_btn = ctk.CTkButton(btns2, text="🔄 RESTART", font=("Segoe UI", 12),
                                         fg_color=COLOR_CARD_HOVER, hover_color="#3a1e50",
                                         text_color=COLOR_WARNING, height=32, corner_radius=8,
                                         command=lambda: self.app.action_power(self.device, self, "restart"))
        self.restart_btn.pack(side="left", expand=True, fill="x", padx=(0, 6))
        
        self.sleep_btn = ctk.CTkButton(btns2, text="🌙 SLEEP", font=("Segoe UI", 12),
                                       fg_color=COLOR_CARD_HOVER, hover_color="#3a1e50",
                                       text_color=COLOR_ACCENT_2, height=32, corner_radius=8,
                                       command=lambda: self.app.action_power(self.device, self, "sleep"))
        self.sleep_btn.pack(side="left", expand=True, fill="x", padx=(6, 0))

        self.check_btn = ctk.CTkButton(self, text="🔄  Проверить сейчас", font=("Segoe UI", 12),
                      fg_color="transparent", hover_color=COLOR_CARD_HOVER,
                      text_color=COLOR_ACCENT_2, height=28, corner_radius=6,
                      command=self._on_check)
        self.check_btn.pack(fill="x", padx=18, pady=(0, 14))

        self.set_status(False, checking=True)

    def _on_wake(self): self.app.action_wake(self.device, self)
    def _on_check(self):
        self.set_status(False, checking=True)
        threading.Thread(target=self._check, daemon=True).start()
    def _check(self):
        online = ping_host(self.ip)
        agent = check_agent(self.ip) if online else False
        self.after(0, lambda: self.set_status(online, agent_online=agent))

    def set_status(self, online, checking=False, agent_online=False):
        if checking:
            self.status_label.configure(text="⬤  CHECKING...", text_color=COLOR_WARNING)
            self.configure(border_color=COLOR_ACCENT)
            for b in [self.wake_btn, self.shutdown_btn, self.restart_btn, self.sleep_btn]:
                b.configure(state="disabled", fg_color=COLOR_DISABLED)
            return
        
        self.agent_online = agent_online
        
        if online:
            self.status_label.configure(text="⬤  ONLINE", text_color=COLOR_SUCCESS)
            self.configure(border_color=COLOR_SUCCESS)
            self.wake_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
            
            # Кнопки управления питанием активны только если агент онлайн
            if agent_online:
                self.shutdown_btn.configure(state="normal", fg_color=COLOR_CARD_HOVER)
                self.restart_btn.configure(state="normal", fg_color=COLOR_CARD_HOVER)
                self.sleep_btn.configure(state="normal", fg_color=COLOR_CARD_HOVER)
            else:
                self.shutdown_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
                self.restart_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
                self.sleep_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
        else:
            self.status_label.configure(text="⬤  OFFLINE", text_color=COLOR_ERROR)
            self.configure(border_color=COLOR_ACCENT)
            self.wake_btn.configure(state="normal", fg_color=COLOR_ACCENT)
            self.shutdown_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
            self.restart_btn.configure(state="disabled", fg_color=COLOR_DISABLED)
            self.sleep_btn.configure(state="disabled", fg_color=COLOR_DISABLED)


class DashboardPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=30, pady=(20, 10))
        ctk.CTkLabel(header, text="Welcome back, Master.",
                     font=("Segoe UI", 26, "bold"), text_color=COLOR_TEXT).pack(anchor="w")
        ctk.CTkLabel(header, text="Alice is ready to serve.",
                     font=("Segoe UI", 13), text_color=COLOR_ACCENT_2).pack(anchor="w", pady=(2, 0))

        self.devices_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.devices_frame.pack(fill="both", expand=True, padx=30, pady=10)
        self.cards = []
        self.rebuild_cards()

    def rebuild_cards(self):
        for c in self.cards: c.destroy()
        self.cards = []
        devices = self.app.device_manager.get_all()
        if not devices:
            ctk.CTkLabel(self.devices_frame, text="Нет добавленных компьютеров.",
                         font=("Segoe UI", 14), text_color=COLOR_TEXT_DIM).pack(pady=40)
            return
        self.devices_frame.grid_columnconfigure(0, weight=1)
        self.devices_frame.grid_columnconfigure(1, weight=1)
        for i, dev in enumerate(devices):
            card = DeviceCard(self.devices_frame, dev, self.app)
            card.grid(row=i // 2, column=i % 2, padx=8, pady=8, sticky="nsew")
            self.cards.append(card)
            threading.Thread(target=lambda d=dev, c=card: self._check(c, d), daemon=True).start()

    def _check(self, card, dev):
        online = ping_host(dev["ip"])
        agent = check_agent(dev["ip"]) if online else False
        self.after(0, lambda: card.set_status(online, agent_online=agent))

    def refresh_statuses(self):
        for card, dev in zip(self.cards, self.app.device_manager.get_all()):
            threading.Thread(target=lambda c=card, d=dev: self._check(c, d), daemon=True).start()


class NetworkPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=30, pady=(20, 10))
        ctk.CTkLabel(header, text="Network Management", font=("Segoe UI", 26, "bold"),
                     text_color=COLOR_TEXT).pack(side="left")
        ctk.CTkButton(header, text="➕  Добавить ПК", font=("Segoe UI", 13, "bold"),
                      fg_color=COLOR_ACCENT, hover_color="#8b3fd6",
                      text_color="white", height=36, width=160,
                      command=self.open_add_dialog).pack(side="right")

        self.list_frame = ctk.CTkScrollableFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        self.list_frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))
        self.refresh()

    def refresh(self):
        for w in self.list_frame.winfo_children(): w.destroy()
        devices = self.app.device_manager.get_all()
        if not devices:
            ctk.CTkLabel(self.list_frame, text="Нет устройств.",
                         font=("Segoe UI", 13), text_color=COLOR_TEXT_DIM).pack(pady=30)
            return
        for i, dev in enumerate(devices):
            row = ctk.CTkFrame(self.list_frame, fg_color=COLOR_CARD_HOVER, corner_radius=10)
            row.pack(fill="x", pady=6, padx=6)
            ctk.CTkLabel(row, text=dev["name"], font=("Segoe UI", 14, "bold"),
                         text_color=COLOR_TEXT, width=180, anchor="w").pack(side="left", padx=12, pady=10)
            ctk.CTkLabel(row, text=f"{dev['ip']}  ·  {dev['mac']}",
                         font=("Consolas", 11), text_color=COLOR_TEXT_DIM).pack(side="left", padx=8)
            ctk.CTkButton(row, text="✏", font=("Segoe UI", 12), width=32, height=28,
                          fg_color="transparent", hover_color=COLOR_ACCENT,
                          text_color=COLOR_ACCENT_2,
                          command=lambda idx=i: self.open_edit_dialog(idx)).pack(side="right", padx=4)
            ctk.CTkButton(row, text="🗑", font=("Segoe UI", 12), width=32, height=28,
                          fg_color="transparent", hover_color=COLOR_ERROR,
                          text_color=COLOR_ERROR,
                          command=lambda idx=i: self.delete_device(idx)).pack(side="right", padx=4)

    def delete_device(self, idx):
        self.app.device_manager.remove(idx)
        self.app._log("Device removed", "NETWORK", "SUCCESS")
        self.refresh()
        self.app.pages["dashboard"].rebuild_cards()

    def open_add_dialog(self): self._open_dialog(None)
    def open_edit_dialog(self, idx): self._open_dialog(self.app.device_manager.get_all()[idx], idx)

    def _open_dialog(self, device=None, idx=None):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Edit Device" if device else "Add Device")
        dialog.geometry("440x460")
        dialog.configure(fg_color=COLOR_BG)
        dialog.grab_set()
        ctk.CTkLabel(dialog, text="Device Details", font=("Segoe UI", 18, "bold"),
                     text_color=COLOR_TEXT).pack(pady=(20, 15))
        fields = ["Name", "IP", "MAC", "Broadcast", "Port"]
        entries = {}
        defaults = device or {"name": "", "ip": "", "mac": "", "broadcast": BROADCAST_IP, "port": PORT}
        for f in fields:
            ctk.CTkLabel(dialog, text=f, font=("Segoe UI", 12),
                         text_color=COLOR_TEXT_DIM).pack(anchor="w", padx=30, pady=(6, 2))
            e = ctk.CTkEntry(dialog, fg_color=COLOR_CARD, border_color=COLOR_ACCENT,
                             text_color=COLOR_TEXT, height=34)
            e.insert(0, str(defaults.get(f.lower(), "")))
            e.pack(fill="x", padx=30)
            entries[f.lower()] = e
        def save():
            nd = {k: e.get().strip() for k, e in entries.items()}
            try: nd["port"] = int(nd["port"])
            except: return
            if device is None: self.app.device_manager.add(nd)
            else: self.app.device_manager.update(idx, nd)
            self.app._log(f"Device saved: {nd['name']}", "NETWORK", "SUCCESS")
            dialog.destroy()
            self.refresh()
            self.app.pages["dashboard"].rebuild_cards()
        ctk.CTkButton(dialog, text="💾  Сохранить", font=("Segoe UI", 13, "bold"),
                      fg_color=COLOR_ACCENT, hover_color="#8b3fd6",
                      text_color="white", height=42, command=save).pack(fill="x", padx=30, pady=20)


class LogsPage(ctk.CTkFrame):
    def __init__(self, master, app, db):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.db = db
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=30, pady=(20, 10))
        ctk.CTkLabel(header, text="Activity Logs", font=("Segoe UI", 26, "bold"),
                     text_color=COLOR_TEXT).pack(side="left")
        ctk.CTkButton(header, text="🗑  Очистить", font=("Segoe UI", 12),
                      fg_color=COLOR_CARD_HOVER, hover_color="#3a1e50",
                      text_color=COLOR_ERROR, width=100, height=32,
                      command=self._clear).pack(side="right")
        filters = ctk.CTkFrame(self, fg_color="transparent")
        filters.pack(fill="x", padx=30, pady=(0, 10))
        self.search_entry = ctk.CTkEntry(filters, placeholder_text="Поиск...",
                                         fg_color=COLOR_CARD, border_color=COLOR_ACCENT,
                                         text_color=COLOR_TEXT, height=36)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.search_entry.bind("<Return>", lambda e: self.refresh())
        self.filter_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(filters, values=["All", "WAKE", "SHUTDOWN", "RESTART", "SLEEP", "NETWORK", "SYSTEM"],
                          variable=self.filter_var, command=lambda _: self.refresh(),
                          fg_color=COLOR_CARD, button_color=COLOR_ACCENT,
                          button_hover_color="#8b3fd6", dropdown_fg_color=COLOR_CARD,
                          dropdown_text_color=COLOR_TEXT, text_color=COLOR_TEXT,
                          width=140, height=36).pack(side="right")
        self.table_frame = ctk.CTkScrollableFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        self.table_frame.pack(fill="both", expand=True, padx=30, pady=(0, 20))
        self.refresh()

    def _clear(self):
        self.db.clear_logs()
        self.refresh()

    def refresh(self):
        for w in self.table_frame.winfo_children(): w.destroy()
        headers = ["Время", "IP", "Операция", "Статус", "Детали"]
        for col, text in enumerate(headers):
            ctk.CTkLabel(self.table_frame, text=text, font=("Segoe UI", 11, "bold"),
                         text_color=COLOR_ACCENT_2, anchor="w").grid(row=0, column=col, padx=8, pady=6, sticky="w")
        logs = self.db.get_logs(search=self.search_entry.get().strip(), filter_op=self.filter_var.get())
        if not logs:
            ctk.CTkLabel(self.table_frame, text="Нет записей",
                         font=("Segoe UI", 12), text_color=COLOR_TEXT_DIM).grid(row=1, column=0, columnspan=5, pady=20)
            return
        for i, log in enumerate(logs, start=1):
            color = COLOR_TEXT
            if log["status"] == "SUCCESS": color = COLOR_SUCCESS
            elif log["status"] == "FAILED": color = COLOR_ERROR
            elif log["status"] == "INFO": color = COLOR_TEXT_DIM
            elif log["status"] == "WARNING": color = COLOR_WARNING
            vals = [log["timestamp"], log["device_ip"], log["operation"], log["status"], log["details"] or "-"]
            for col, val in enumerate(vals):
                ctk.CTkLabel(self.table_frame, text=val, font=("Segoe UI", 11),
                             text_color=color if col == 3 else COLOR_TEXT,
                             anchor="w").grid(row=i, column=col, padx=8, pady=3, sticky="w")


class SettingsPage(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=30, pady=(20, 10))
        ctk.CTkLabel(header, text="Settings", font=("Segoe UI", 26, "bold"),
                     text_color=COLOR_TEXT).pack(side="left")

        net_frame = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        net_frame.pack(fill="x", padx=30, pady=10)
        ctk.CTkLabel(net_frame, text="Network", font=("Segoe UI", 15, "bold"),
                     text_color=COLOR_ACCENT_2).pack(anchor="w", padx=15, pady=(10, 5))
        
        row = ctk.CTkFrame(net_frame, fg_color="transparent")
        row.pack(fill="x", padx=15, pady=5)
        ctk.CTkLabel(row, text="Ping Interval (sec):", font=("Segoe UI", 13),
                     text_color=COLOR_TEXT).pack(side="left")
        self.interval_entry = ctk.CTkEntry(row, width=80, fg_color=COLOR_CARD_HOVER,
                                           text_color=COLOR_TEXT, border_color=COLOR_ACCENT)
        self.interval_entry.insert(0, str(app.settings.get("ping_interval", 5)))
        self.interval_entry.pack(side="right")
        
        ui_frame = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        ui_frame.pack(fill="x", padx=30, pady=10)
        ctk.CTkLabel(ui_frame, text="Appearance", font=("Segoe UI", 15, "bold"),
                     text_color=COLOR_ACCENT_2).pack(anchor="w", padx=15, pady=(10, 5))
        
        self.tray_switch = ctk.CTkSwitch(ui_frame, text="Minimize to Tray",
                                         font=("Segoe UI", 13), text_color=COLOR_TEXT,
                                         progress_color=COLOR_ACCENT)
        self.tray_switch.pack(anchor="w", padx=15, pady=5)
        if app.settings.get("minimize_to_tray", True):
            self.tray_switch.select()

        ctk.CTkButton(self, text="💾  Save Settings", font=("Segoe UI", 14, "bold"),
                      fg_color=COLOR_ACCENT, hover_color="#8b3fd6",
                      text_color="white", height=40, corner_radius=10,
                      command=self.save_settings).pack(pady=20)

    def save_settings(self):
        try:
            interval = int(self.interval_entry.get())
            self.app.settings.set("ping_interval", interval)
        except:
            pass
        self.app.settings.set("minimize_to_tray", bool(self.tray_switch.get()))
        self.app._log("Settings saved", "SYSTEM", "SUCCESS")


class AboutPage(ctk.CTkFrame):
    def __init__(self, master):
        super().__init__(master, fg_color="transparent")
        ctk.CTkLabel(self, text="◈ PROJECT ALICE", font=("Segoe UI", 32, "bold"),
                     text_color=COLOR_ACCENT).pack(pady=(60, 10))
        ctk.CTkLabel(self, text="Remote PC Control", font=("Segoe UI", 16),
                     text_color=COLOR_TEXT_DIM).pack()
        
        info_frame = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=14)
        info_frame.pack(pady=30, padx=60, fill="x")
        
        infos = [
            ("Version:", "1.0.0"),
            ("Build:", "2026.12.10"),
            ("Developer:", "PROJECT ALICE Team"),
            ("License:", "MIT"),
            ("Framework:", "CustomTkinter + Python"),
        ]
        for k, v in infos:
            row = ctk.CTkFrame(info_frame, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=6)
            ctk.CTkLabel(row, text=k, font=("Segoe UI", 13),
                         text_color=COLOR_TEXT_DIM, width=120, anchor="w").pack(side="left")
            ctk.CTkLabel(row, text=v, font=("Segoe UI", 13),
                         text_color=COLOR_TEXT, anchor="w").pack(side="left")


# ==================== APP ====================
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("PROJECT ALICE — Remote PC Control")
        self.geometry("1100x720")
        self.minsize(1000, 640)
        self.configure(fg_color=COLOR_BG)

        self.db = DatabaseManager(DB_FILE)
        self.device_manager = DeviceManager(DEVICES_FILE)
        self.settings = SettingsManager(SETTINGS_FILE)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.sidebar = ctk.CTkFrame(self, fg_color=COLOR_SIDEBAR, corner_radius=0, width=220)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.sidebar.grid_propagate(False)
        ctk.CTkLabel(self.sidebar, text="◈  ALICE", font=("Segoe UI", 22, "bold"),
                     text_color=COLOR_ACCENT).pack(pady=(24, 4), padx=20, anchor="w")
        ctk.CTkLabel(self.sidebar, text="Remote PC Control", font=("Segoe UI", 10),
                     text_color=COLOR_TEXT_DIM).pack(padx=20, anchor="w", pady=(0, 24))
        self.nav_buttons = {}
        for key, label, icon in [("dashboard", "Dashboard", "🏠"), ("network", "Network", "🌐"),
                                  ("logs", "Activity", "📜"), ("settings", "Settings", "⚙"),
                                  ("about", "About", "ℹ")]:
            btn = SidebarButton(self.sidebar, label, icon, command=lambda k=key: self.show_page(k))
            btn.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = btn

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew")
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.pages = {
            "dashboard": DashboardPage(self.content, self),
            "network": NetworkPage(self.content, self),
            "logs": LogsPage(self.content, self, self.db),
            "settings": SettingsPage(self.content, self),
            "about": AboutPage(self.content),
        }
        for p in self.pages.values(): p.grid(row=0, column=0, sticky="nsew")

        self.show_page("dashboard")
        self.running = True
        threading.Thread(target=self.status_loop, daemon=True).start()
        self._log("Application started", "SYSTEM", "SUCCESS")

        self.tray_icon = None
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def show_page(self, key):
        self.pages[key].tkraise()
        if key == "logs": self.pages["logs"].refresh()
        elif key == "network": self.pages["network"].refresh()
        elif key == "dashboard": self.pages["dashboard"].refresh_statuses()
        for k, b in self.nav_buttons.items(): b.set_active(k == key)

    def action_wake(self, device, card):
        card.set_status(False, checking=True)
        self._log(f"Sending WoL to {device['name']}", "WAKE", "INFO", device["ip"])
        def worker():
            ok, err = send_wol(device["mac"], device["broadcast"], device["port"])
            if ok:
                self._log(f"Magic packet sent to {device['name']}", "WAKE", "SUCCESS", device["ip"])
                time.sleep(5)
                online = ping_host(device["ip"])
                agent = check_agent(device["ip"]) if online else False
                self.after(0, lambda: card.set_status(online, agent_online=agent))
            else:
                self._log(f"WoL failed: {err}", "WAKE", "FAILED", device["ip"])
                self.after(0, lambda: card.set_status(False))
        threading.Thread(target=worker, daemon=True).start()

    def action_power(self, device, card, action):
        self._log(f"{action.upper()} requested for {device['name']}", action.upper(), "INFO", device["ip"])
        def worker():
            ok, msg = send_agent_command(device["ip"], action)
            if ok:
                self._log(f"{action.upper()} accepted by {device['name']}", action.upper(), "SUCCESS", device["ip"])
                time.sleep(15)
                online = ping_host(device["ip"])
                agent = check_agent(device["ip"]) if online else False
                self.after(0, lambda: card.set_status(online, agent_online=agent))
            else:
                self._log(f"{action.upper()} failed: {msg}", action.upper(), "FAILED", device["ip"])
        threading.Thread(target=worker, daemon=True).start()

    def status_loop(self):
        while self.running:
            interval = self.settings.get("ping_interval", 5)
            for card, dev in zip(self.pages["dashboard"].cards, self.device_manager.get_all()):
                threading.Thread(target=lambda c=card, d=dev: self._check_async(c, d), daemon=True).start()
            time.sleep(interval)

    def _check_async(self, card, dev):
        online = ping_host(dev["ip"])
        agent = check_agent(dev["ip"]) if online else False
        self.after(0, lambda: card.set_status(online, agent_online=agent))

    def _log(self, msg, operation="SYSTEM", status="INFO", ip="local"):
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] [{operation}] {msg}")
        self.db.add_log(ip, operation, status, msg)

    def on_close(self):
        if self.settings.get("minimize_to_tray", True):
            self.withdraw()
            self.create_tray_icon()
        else:
            self.running = False
            self.destroy()

    def create_tray_icon(self):
        if self.tray_icon is not None:
            return
        image = Image.new('RGB', (64, 64), color=COLOR_BG)
        d = ImageDraw.Draw(image)
        d.ellipse((16, 16, 48, 48), fill=COLOR_ACCENT)

        menu = pystray.Menu(
            pystray.MenuItem("Open Alice", self.show_window, default=True),
            pystray.MenuItem("Exit", self.quit_app)
        )
        self.tray_icon = pystray.Icon("alice", image, "PROJECT ALICE", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def show_window(self, icon=None, item=None):
        self.tray_icon.stop()
        self.tray_icon = None
        self.after(0, self.deiconify)

    def quit_app(self, icon=None, item=None):
        self.tray_icon.stop()
        self.running = False
        self.after(0, self.destroy)


if __name__ == "__main__":
    app = App()
    app.mainloop()