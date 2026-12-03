import os
import asyncio
import logging
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    BotCommand,
)

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
TERMINAL_URL = os.getenv("TERMINAL_URL", "https://weex-terminal-grobotes.amvera.io").rstrip("/")
BOT_WEBHOOK_SECRET = os.getenv("BOT_WEBHOOK_SECRET", "12345").strip()

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# Выбранный пользователем счёт для управления: chat_id -> "real" | "demo"
user_active_account: dict[int, str] = {}


def get_acc(chat_id: int) -> str:
    return user_active_account.get(chat_id, "real")


def get_bottom_menu(chat_id: int) -> ReplyKeyboardMarkup:
    acc = get_acc(chat_id)
    mode_btn = "🟢 Счёт: РЕАЛ (сменить)" if acc == "real" else "🧪 Счёт: ДЕМО (сменить)"
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="💰 Баланс и позиции"), KeyboardButton(text=mode_btn)],
            [KeyboardButton(text="🤖 Автобот: вкл/выкл"), KeyboardButton(text="🚨 Закрыть все позиции")],
            [KeyboardButton(text="🔗 Привязка / Код регистрации")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


async def post_terminal(endpoint: str, payload: dict) -> dict:
    url = f"{TERMINAL_URL}{endpoint}"
    payload["secret"] = BOT_WEBHOOK_SECRET
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, timeout=12) as resp:
                data = await resp.json()
                if resp.status >= 400 and isinstance(data, dict) and "detail" in data:
                    return {"ok": False, "text": f"⚠️ {data['detail']}"}
                return data
    except Exception as e:
        return {"ok": False, "text": f"⚠️ Ошибка связи с терминалом: {e}"}


def fmt_ep(val: float) -> str:
    if val <= 0:
        return "0"
    if val >= 100:
        return f"{val:.2f}"
    if val >= 1:
        return f"{val:.4f}"
    if val >= 0.01:
        return f"{val:.5f}"
    return f"{val:.6f}"


def build_status_message_and_kb(data: dict, page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    acc = data.get("account", "demo")
    acc_title = "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX" if acc == "real" else "🧪 ДЕМО-СЧЁТ"
    pnl = float(data.get("unrealizedPnl") or 0)
    pnl_sign = "+" if pnl >= 0 else ""

    positions = data.get("positions") or []
    per_page = 10
    total = len(positions)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    start = page * per_page
    end = min(start + per_page, total)

    lines = [
        f"<b>{acc_title}</b>",
        f"• Баланс (Equity): <b>{data.get('equity', 0):.2f} USDT</b>",
        f"• Доступно: <b>{data.get('available', 0):.2f} USDT</b>",
        f"• Текущий PnL: <b>{pnl_sign}{pnl:.2f} USDT</b>",
        f"• Автобот: Демо {'🟢 ВКЛ' if data.get('demoBot') else '🔴 ВЫКЛ'} | Реал {'🟢 ВКЛ' if data.get('realBot') else '🔴 ВЫКЛ'}",
        "",
    ]

    rows = []
    if not positions:
        lines.append("<i>Открытых позиций сейчас нет.</i>")
    else:
        page_info = f" (стр. {page + 1}/{total_pages}, показаны {start + 1}–{end})" if total > per_page else ""
        lines.append(f"<b>Открытые позиции ({total}){page_info}:</b>")
        for p in positions[start:end]:
            sym = p["symbol"]
            sd = p["side"]
            p_pnl = float(p["pnl"])
            p_s = "+" if p_pnl >= 0 else ""
            ep_str = fmt_ep(float(p["entry"]))
            lines.append(f"• <b>{sym}</b> ({sd}) | вход <code>{ep_str}</code> | PnL: <b>{p_s}{p_pnl:.2f}$</b>")
            rows.append([
                InlineKeyboardButton(text=f"🔒 {sym} +0.2%", callback_data=f"tga:be:{acc}:{sym}:{sd}"),
                InlineKeyboardButton(text="✂️ 50%", callback_data=f"tga:c50:{acc}:{sym}:{sd}"),
                InlineKeyboardButton(text="❌ 100%", callback_data=f"tga:c100:{acc}:{sym}:{sd}"),
            ])

    if total_pages > 1:
        nav_row = []
        if page > 0:
            nav_row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"tga:page:{acc}:{page - 1}"))
        nav_row.append(InlineKeyboardButton(text=f"📄 {page + 1} / {total_pages}", callback_data=f"tga:page:{acc}:{page}"))
        if page < total_pages - 1:
            nav_row.append(InlineKeyboardButton(text="Вперёд ➡️", callback_data=f"tga:page:{acc}:{page + 1}"))
        rows.append(nav_row)

    rows.append([
        InlineKeyboardButton(text="🔄 Обновить", callback_data=f"tga:page:{acc}:{page}"),
        InlineKeyboardButton(text="🌐 Открыть терминал", url=TERMINAL_URL),
    ])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    chat_id = message.chat.id
    await message.answer(
        "🎛 <b>Пульт управления WeR Futures Terminal</b>\n\n"
        "Доступные функции:\n"
        "• Просмотр баланса и открытых позиций (<b>Реал</b> и <b>Демо</b>)\n"
        "• Перенос стоп-лосса в <b>+0.2% выше входа</b> в один тап\n"
        "• Частичное (<b>50%</b>) или полное (<b>100%</b>) закрытие сделок\n"
        "• Быстрое включение и пауза <b>Автобота</b>\n"
        "• Привязка аккаунта (<code>/link КОД</code>) и регистрация (<code>/reg</code>)\n\n"
        "Используйте компактное меню внизу экрана:",
        parse_mode="HTML",
        reply_markup=get_bottom_menu(chat_id),
    )


@dp.message(Command("link"))
async def cmd_link(message: types.Message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer(
            "Укажите код привязки из Личного кабинета терминала.\n"
            "Пример: <code>/link TG-A1B2C3</code>",
            parse_mode="HTML",
        )
        return
    code = parts[1].strip()
    res = await post_terminal("/api/webhook/telegram-link", {"linkCode": code, "chatId": message.chat.id})
    if res.get("ok"):
        await message.answer(
            f"✅ Telegram успешно привязан к аккаунту <b>{res.get('username')}</b>!",
            parse_mode="HTML",
            reply_markup=get_bottom_menu(message.chat.id),
        )
    else:
        await message.answer(res.get("text", "❌ Не удалось привязать аккаунт."), parse_mode="HTML")


@dp.message(Command("reg"))
async def cmd_reg(message: types.Message):
    uname = message.from_user.username or message.from_user.full_name or ""
    res = await post_terminal("/api/webhook/reg-code", {"chatId": message.chat.id, "username": uname})
    if res.get("ok"):
        await message.answer(
            f"🔐 Ваш код для регистрации в <b>WeR Futures Terminal</b>:\n\n"
            f"<code>{res.get('code')}</code>\n\n"
            f"<i>Код действителен 10 минут. Введите его на странице регистрации терминала.</i>",
            parse_mode="HTML",
        )
    else:
        detail = res.get("detail") or res.get("text") or "Ошибка получения кода"
        await message.answer(f"⚠️ {detail}", parse_mode="HTML")


@dp.message(F.text == "🔗 Привязка / Код регистрации")
async def btn_link_or_reg(message: types.Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🆕 Получить код регистрации (/reg)", callback_data="tga:get_reg")],
        [InlineKeyboardButton(text="🌐 Перейти в Личный кабинет", url=TERMINAL_URL)],
    ])
    await message.answer(
        "🔗 <b>Привязка аккаунта и регистрация</b>\n\n"
        "• Если у вас <b>уже есть аккаунт</b> в терминале — скопируйте команду <code>/link TG-XXXXXX</code> из Личного кабинета и отправьте её сюда.\n"
        "• Если вы <b>регистрируете новый аккаунт</b> — нажмите кнопку ниже, чтобы получить 6-значный код:",
        parse_mode="HTML",
        reply_markup=kb,
    )


@dp.message(F.text.in_(["🟢 Счёт: РЕАЛ (сменить)", "🧪 Счёт: ДЕМО (сменить)"]))
async def switch_account_mode(message: types.Message):
    chat_id = message.chat.id
    new_acc = "demo" if get_acc(chat_id) == "real" else "real"
    user_active_account[chat_id] = new_acc
    lbl = "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX" if new_acc == "real" else "🧪 ДЕМО-СЧЁТ"
    await message.answer(f"Активный счёт переключён на: <b>{lbl}</b>", parse_mode="HTML", reply_markup=get_bottom_menu(chat_id))


@dp.message(F.text == "💰 Баланс и позиции")
async def show_balance_and_positions(message: types.Message):
    chat_id = message.chat.id
    acc = get_acc(chat_id)
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": acc})
    if not res.get("ok"):
        await message.answer(res.get("text", "Ошибка"), parse_mode="HTML", reply_markup=get_bottom_menu(chat_id))
        return
    txt, kb = build_status_message_and_kb(res)
    await message.answer(txt, parse_mode="HTML", reply_markup=kb)


@dp.message(F.text == "🤖 Автобот: вкл/выкл")
async def show_autobot_controls(message: types.Message):
    chat_id = message.chat.id
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": get_acc(chat_id)})
    if not res.get("ok"):
        await message.answer(res.get("text", "Ошибка"), parse_mode="HTML")
        return
    d_on = res.get("demoBot")
    r_on = res.get("realBot")
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"🧪 Демо автобот: {'🟢 ВКЛ (выключить)' if d_on else '🔴 ВЫКЛ (включить)'}", callback_data="tga:toggle_demo")],
        [InlineKeyboardButton(text=f"🟢 Реал автобот: {'🟢 ВКЛ (выключить)' if r_on else '🔴 ВЫКЛ (включить)'}", callback_data="tga:toggle_real")],
    ])
    await message.answer(
        "🤖 <b>Управление автоторговлей по сигналам</b>\n\n"
        f"• 🧪 Демо-автобот: <b>{'🟢 ВКЛЮЧЕН' if d_on else '🔴 ВЫКЛЮЧЕН'}</b>\n"
        f"• 🟢 Реал-автобот (WEEX): <b>{'🟢 ВКЛЮЧЕН' if r_on else '🔴 ВЫКЛЮЧЕН'}</b>",
        parse_mode="HTML",
        reply_markup=kb,
    )


@dp.message(F.text == "🚨 Закрыть все позиции")
async def ask_close_all(message: types.Message):
    chat_id = message.chat.id
    acc = get_acc(chat_id)
    lbl = "🟢 РЕАЛЬНОМ СЧЁТЕ WEEX" if acc == "real" else "🧪 ДЕМО-СЧЁТЕ"
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="✅ Да, закрыть ВСЕ", callback_data=f"tga:close_all:{acc}"),
            InlineKeyboardButton(text="Отмена", callback_data="tga:cancel"),
        ]
    ])
    await message.answer(f"⚠️ Вы уверены, что хотите закрыть <b>все открытые позиции</b> на <b>{lbl}</b>?", parse_mode="HTML", reply_markup=kb)


@dp.callback_query(F.data.startswith("tga:"))
async def handle_terminal_callback(callback: types.CallbackQuery):
    parts = callback.data.split(":")
    act = parts[1]
    chat_id = callback.from_user.id

    if act == "cancel":
        await callback.message.edit_text("Действие отменено.")
        await callback.answer()
        return

    if act == "get_reg":
        uname = callback.from_user.username or callback.from_user.full_name or ""
        res = await post_terminal("/api/webhook/reg-code", {"chatId": chat_id, "username": uname})
        if res.get("ok"):
            await callback.message.edit_text(
                f"🔐 Ваш код для регистрации в <b>WeR Futures Terminal</b>:\n\n"
                f"<code>{res.get('code')}</code>\n\n"
                f"<i>Код действителен 10 минут.</i>",
                parse_mode="HTML",
            )
        else:
            detail = res.get("detail") or res.get("text") or "Ошибка получения кода"
            await callback.message.edit_text(f"⚠️ {detail}", parse_mode="HTML")
        await callback.answer()
        return

    if act in ("refresh", "page"):
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        pg = int(parts[3]) if (act == "page" and len(parts) > 3 and parts[3].isdigit()) else 0
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": acc})
        if res.get("ok"):
            txt, kb = build_status_message_and_kb(res, page=pg)
            try:
                await callback.message.edit_text(txt, parse_mode="HTML", reply_markup=kb)
            except Exception:
                pass
        await callback.answer("Обновлено" if act == "refresh" else f"Страница {pg + 1}")
        return

    if act in ("toggle_demo", "toggle_real"):
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": act})
        await callback.message.edit_text(res.get("text", "Готово"), parse_mode="HTML")
        await callback.answer()
        return

    if act == "close_all":
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "close_all", "account": acc})
        await callback.message.edit_text(res.get("text", "Выполнено"), parse_mode="HTML")
        await callback.answer()
        return

    if act in ("be", "c50", "c100") and len(parts) >= 5:
        acc, sym, sd = parts[2], parts[3], parts[4]
        map_act = {"be": "be", "c50": "close_50", "c100": "close_100"}[act]
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": map_act, "account": acc, "symbol": sym, "side": sd})
        clean_alert = res.get("text", "Готово").replace("<b>", "").replace("</b>", "").replace("<code>", "").replace("</code>", "")
        await callback.answer(clean_alert, show_alert=True)
        if res.get("ok"):
            await callback.message.reply(res.get("text", "Выполнено"), parse_mode="HTML")


async def handle_tcp(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    try:
        await reader.read(1024)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
        await writer.drain()
    except Exception:
        pass
    finally:
        writer.close()


async def start_dummy_server():
    port = int(os.getenv("PORT", 8080))
    for p in [port, 8081, 8082, 0]:
        try:
            server = await asyncio.start_server(handle_tcp, "0.0.0.0", p)
            asyncio.create_task(server.serve_forever())
            break
        except OSError:
            continue


async def main():
    try:
        await bot.delete_my_commands()
        await bot.set_my_commands([
            BotCommand(command="start", description="Пульт управления терминалом"),
            BotCommand(command="reg", description="Код для регистрации в терминале"),
            BotCommand(command="link", description="Привязать аккаунт (/link КОД)"),
        ])
    except Exception:
        pass
    await start_dummy_server()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())

