import telebot
from telebot import types
import socket
import subprocess
import platform
import json
import os
import time
from datetime import datetime

# ==================== НАСТРОЙКИ ====================
BOT_TOKEN = "9273639682:AAGTABOGeN70KQRaMrA019WCj2x8dIAqXIw"   # <-- ЗАМЕНИ на свой токен
AUTHORIZED_USERS = [7617284585]                        # <-- ЗАМЕНИ на свой Telegram ID
DEVICES_FILE = "devices.json"
AGENT_PORT = 5000
LOG_FILE = "bot_log.txt"
# ===================================================

bot = telebot.TeleBot(BOT_TOKEN)


# ==================== ЛОГИ ====================
def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except:
        pass


# ==================== УСТРОЙСТВА ====================
def load_devices():
    if os.path.exists(DEVICES_FILE):
        try:
            with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []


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


# ==================== АВТОРИЗАЦИЯ ====================
def is_authorized(message):
    return message.from_user.id in AUTHORIZED_USERS


# ==================== КОМАНДЫ ====================
@bot.message_handler(commands=["start"])
def cmd_start(message):
    if not is_authorized(message):
        bot.reply_to(message, "⛔ Нет доступа.")
        return
    log(f"Start from {message.from_user.id}")
    bot.reply_to(
        message,
        "👋 Привет! Я бот *WOL PC*.\n\n"
        "Мои команды:\n"
        "/devices — список ПК\n"
        "/wake 1 — разбудить\n"
        "/status 1 — статус\n"
        "/all — все ПК\n"
        "/menu — кнопки управления\n"
        "/power — выключение/перезагрузка/сон\n"
        "/help — помощь",
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["help"])
def cmd_help(message):
    if not is_authorized(message):
        return
    bot.reply_to(
        message,
        "📖 *Команды:*\n\n"
        "`/devices` — все ПК\n"
        "`/wake 1` — разбудить ПК №1\n"
        "`/status 1` — статус\n"
        "`/all` — статус всех\n"
        "`/menu` — inline-кнопки\n"
        "`/power` — управление питанием",
        parse_mode="Markdown",
    )


@bot.message_handler(commands=["devices"])
def cmd_devices(message):
    if not is_authorized(message):
        return
    devices = load_devices()
    if not devices:
        bot.reply_to(message, "❌ Нет ПК.")
        return
    text = "💻 *Список ПК:*\n\n"
    for i, d in enumerate(devices, start=1):
        text += f"*{i}.* {d['name']}\n    IP: `{d['ip']}`\n    MAC: `{d['mac']}`\n\n"
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=["wake"])
def cmd_wake(message):
    if not is_authorized(message):
        return
    try:
        idx = int(message.text.split()[1]) - 1
        d = load_devices()[idx]
    except (IndexError, ValueError):
        bot.reply_to(message, "⚠️ `/wake 1`", parse_mode="Markdown")
        return
    except IndexError:
        bot.reply_to(message, "❌ ПК не найден.")
        return

    log(f"Wake: {d['name']}")
    bot.reply_to(message, f"⚡ Пробуждаю *{d['name']}*...", parse_mode="Markdown")
    ok, err = send_wol(d["mac"], d["broadcast"], d["port"])
    if ok:
        bot.send_message(message.chat.id, "✅ Magic packet отправлен")
        time.sleep(8)
        online = ping_host(d["ip"])
        if online:
            bot.send_message(message.chat.id, f"🟢 *{d['name']}* уже в сети!", parse_mode="Markdown")
        else:
            bot.send_message(message.chat.id, f"🟡 ПК ещё грузится. Проверь через 15 сек: `/status {idx+1}`", parse_mode="Markdown")
    else:
        bot.send_message(message.chat.id, f"❌ Ошибка: {err}")


@bot.message_handler(commands=["status"])
def cmd_status(message):
    if not is_authorized(message):
        return
    try:
        idx = int(message.text.split()[1]) - 1
        d = load_devices()[idx]
    except (IndexError, ValueError):
        bot.reply_to(message, "⚠️ `/status 1`", parse_mode="Markdown")
        return
    online = ping_host(d["ip"])
    icon = "🟢" if online else "🔴"
    bot.reply_to(message, f"{icon} *{d['name']}* — {'ONLINE' if online else 'OFFLINE'}", parse_mode="Markdown")


@bot.message_handler(commands=["all"])
def cmd_all(message):
    if not is_authorized(message):
        return
    devices = load_devices()
    if not devices:
        bot.reply_to(message, "❌ Нет ПК.")
        return
    text = "📊 *Статус всех ПК:*\n\n"
    for d in devices:
        online = ping_host(d["ip"])
        icon = "🟢" if online else "🔴"
        text += f"{icon} *{d['name']}* — `{d['ip']}`\n"
    bot.reply_to(message, text, parse_mode="Markdown")


@bot.message_handler(commands=["menu"])
def cmd_menu(message):
    if not is_authorized(message):
        return
    devices = load_devices()
    if not devices:
        bot.reply_to(message, "❌ Нет ПК.")
        return

    markup = types.InlineKeyboardMarkup(row_width=2)
    buttons = []
    for i, d in enumerate(devices, start=1):
        buttons.append(types.InlineKeyboardButton(f"⚡ {d['name']}", callback_data=f"wake_{i}"))
    markup.add(*buttons)
    bot.send_message(message.chat.id, "💻 Выбери ПК для пробуждения:", reply_markup=markup)


@bot.message_handler(commands=["power"])
def cmd_power(message):
    if not is_authorized(message):
        return
    devices = load_devices()
    if not devices:
        bot.reply_to(message, "❌ Нет ПК.")
        return

    markup = types.InlineKeyboardMarkup(row_width=1)
    for i, d in enumerate(devices, start=1):
        markup.add(types.InlineKeyboardButton(
            f"💻 {d['name']}",
            callback_data=f"pwr_select_{i}"
        ))
    bot.send_message(message.chat.id, "Выбери ПК для управления питанием:", reply_markup=markup)


# ==================== INLINE-ОБРАБОТЧИКИ ====================
@bot.callback_query_handler(func=lambda call: call.data.startswith("wake_"))
def cb_wake(call):
    try:
        if call.from_user.id not in AUTHORIZED_USERS:
            bot.answer_callback_query(call.id, "⛔ Нет доступа")
            return
        idx = int(call.data.split("_")[1]) - 1
        d = load_devices()[idx]
        ok, err = send_wol(d["mac"], d["broadcast"], d["port"])
        if ok:
            bot.answer_callback_query(call.id, "⚡ Пакет отправлен")
            bot.send_message(call.message.chat.id, f"✅ *{d['name']}* просыпается...", parse_mode="Markdown")
        else:
            bot.answer_callback_query(call.id, f"❌ Ошибка: {err}")
    except Exception as e:
        log(f"cb_wake error: {e}")
        try:
            bot.answer_callback_query(call.id, "❌ Внутренняя ошибка")
        except:
            pass


@bot.callback_query_handler(func=lambda call: call.data.startswith("pwr_select_"))
def cb_pwr_select(call):
    try:
        if call.from_user.id not in AUTHORIZED_USERS:
            bot.answer_callback_query(call.id, "⛔")
            return
        parts = call.data.split("_")
        # pwr_select_{idx} → parts = ['pwr', 'select', idx]
        idx = int(parts[2])
        d = load_devices()[idx - 1]

        markup = types.InlineKeyboardMarkup(row_width=1)
        markup.add(
            types.InlineKeyboardButton("⏻ SHUTDOWN", callback_data=f"pwr_action_shutdown_{idx}"),
            types.InlineKeyboardButton("🔄 RESTART", callback_data=f"pwr_action_restart_{idx}"),
            types.InlineKeyboardButton("🌙 SLEEP", callback_data=f"pwr_action_sleep_{idx}"),
            types.InlineKeyboardButton("❌ Отмена", callback_data=f"pwr_cancel"),
        )
        bot.edit_message_text(
            f"Управление питанием *{d['name']}*:",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
            reply_markup=markup,
        )
    except Exception as e:
        log(f"cb_pwr_select error: {e}")
        try:
            bot.answer_callback_query(call.id, "❌ Ошибка")
        except:
            pass


@bot.callback_query_handler(func=lambda call: call.data.startswith("pwr_cancel"))
def cb_pwr_cancel(call):
    try:
        bot.edit_message_text(
            "Отменено.",
            call.message.chat.id,
            call.message.message_id,
        )
    except Exception as e:
        log(f"cb_pwr_cancel error: {e}")


@bot.callback_query_handler(func=lambda call: call.data.startswith("pwr_action_"))
def cb_pwr_action(call):
    try:
        if call.from_user.id not in AUTHORIZED_USERS:
            bot.answer_callback_query(call.id, "⛔")
            return
        parts = call.data.split("_")
        # pwr_action_{action}_{idx} → parts = ['pwr', 'action', action, idx]
        action = parts[2]
        idx = int(parts[3])
        d = load_devices()[idx - 1]

        if action not in ("shutdown", "restart", "sleep"):
            bot.answer_callback_query(call.id, "❌ Неизвестное действие")
            return

        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("✅ Да", callback_data=f"pwr_confirm_{action}_{idx}"),
            types.InlineKeyboardButton("❌ Нет", callback_data=f"pwr_cancel"),
        )
        emoji = {"shutdown": "⏻", "restart": "🔄", "sleep": "🌙"}[action]
        bot.edit_message_text(
            f"{emoji} *{action.upper()}* для *{d['name']}*?\n\nПодтверди:",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
            reply_markup=markup,
        )
    except Exception as e:
        log(f"cb_pwr_action error: {e}")
        try:
            bot.answer_callback_query(call.id, "❌ Ошибка")
        except:
            pass


@bot.callback_query_handler(func=lambda call: call.data.startswith("pwr_confirm_"))
def cb_pwr_confirm(call):
    try:
        if call.from_user.id not in AUTHORIZED_USERS:
            bot.answer_callback_query(call.id, "⛔")
            return
        parts = call.data.split("_")
        # pwr_confirm_{action}_{idx} → parts = ['pwr', 'confirm', action, idx]
        action = parts[2]
        idx = int(parts[3])

        devices = load_devices()
        if idx < 1 or idx > len(devices):
            bot.answer_callback_query(call.id, "❌ ПК не найден")
            return
        d = devices[idx - 1]

        log(f"{action} for {d['name']}")
        bot.edit_message_text(
            f"⏳ Отправляю {action} на *{d['name']}*...",
            call.message.chat.id,
            call.message.message_id,
            parse_mode="Markdown",
        )

        ok, msg = send_agent_command(d["ip"], action)
        if ok:
            bot.send_message(
                call.message.chat.id,
                f"✅ *{action.upper()}* принят агентом *{d['name']}*",
                parse_mode="Markdown",
            )
            time.sleep(15)
            online = ping_host(d["ip"])
            if online and action == "restart":
                bot.send_message(call.message.chat.id, f"🟢 *{d['name']}* перезагружается...", parse_mode="Markdown")
            elif not online:
                bot.send_message(call.message.chat.id, f"🔴 *{d['name']}* выключен", parse_mode="Markdown")
        else:
            bot.send_message(
                call.message.chat.id,
                f"❌ Ошибка: `{msg}`\n\nПроверь, что `agent.py` запущен на `{d['ip']}`.",
                parse_mode="Markdown",
            )
    except Exception as e:
        log(f"cb_pwr_confirm error: {e}")
        try:
            bot.answer_callback_query(call.id, f"❌ Ошибка: {e}")
        except:
            pass


# ==================== ЗАПУСК ====================
if __name__ == "__main__":
    log("Bot started")
    print("🚀 WOL PC Bot started. Press Ctrl+C to stop.")
    while True:
        try:
            bot.infinity_polling(timeout=30, long_polling_timeout=30)
        except Exception as e:
            log(f"Polling error: {e}")
            time.sleep(5)