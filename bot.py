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
TERMINAL_URL = os.getenv("TERMINAL_URL", "https://weex-terminal-grobotes.mia0" + ".amvera.tech").rstrip("/")
BOT_WEBHOOK_SECRET = os.getenv("BOT_WEBHOOK_SECRET", "85812913").strip()

logging.basicConfig(level=logging.INFO)
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

user_active_account: dict[int, str] = {}
linked_users_cache: set[int] = set()

ACC_ORDER = ["weex", "bingx", "mexc", "ourbit", "demo"]
ACC_LABELS = {
    "weex": "🟢 WEEX",
    "real": "🟢 WEEX",
    "bingx": "🔵 BingX",
    "mexc": "🟡 MEXC",
    "ourbit": "🟠 Ourbit",
    "demo": "🧪 ДЕМО",
}
ACC_FULL_TITLES = {
    "weex": "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX",
    "real": "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX",
    "bingx": "🔵 РЕАЛЬНЫЙ СЧЁТ BINGX",
    "mexc": "🟡 РЕАЛЬНЫЙ СЧЁТ MEXC",
    "ourbit": "🟠 РЕАЛЬНЫЙ СЧЁТ OURBIT",
    "demo": "🧪 ДЕМО-СЧЁТ",
}


def get_acc(chat_id: int) -> str:
    val = user_active_account.get(chat_id, "weex")
    return "weex" if val == "real" else val


def get_bottom_menu(chat_id: int, is_linked: bool = False) -> ReplyKeyboardMarkup:
    if is_linked:
        linked_users_cache.add(chat_id)
    linked = chat_id in linked_users_cache

    acc = get_acc(chat_id)
    mode_btn = f"Счёт: {ACC_LABELS.get(acc, '🟢 WEEX')}"

    kb_rows = [
        [KeyboardButton(text="💰 Баланс и позиции"), KeyboardButton(text="⏳ Лимитки")],
        [KeyboardButton(text="📈 Статистика PnL"), KeyboardButton(text=mode_btn)],
        [KeyboardButton(text="🤖 Автобот: вкл/выкл"), KeyboardButton(text="🚨 Закрыть все")],
    ]
    if linked:
        kb_rows.append([KeyboardButton(text="🌐 Открыть терминал")])
    else:
        kb_rows.append([KeyboardButton(text="🌐 Открыть терминал"), KeyboardButton(text="🔗 Привязка / Регистрация")])

    return ReplyKeyboardMarkup(
        keyboard=kb_rows,
        resize_keyboard=True,
        is_persistent=True,
    )


async def post_terminal(endpoint: str, payload: dict) -> dict:
    payload["secret"] = BOT_WEBHOOK_SECRET
    urls_to_try = [
        f"{TERMINAL_URL}{endpoint}",
        f"http://amvera-grobotes-run-weex-terminal:80{endpoint}",
        f"http://amvera-grobotes-run-weex-terminal:8000{endpoint}",
        f"http://weex-terminal:80{endpoint}",
    ]
    errs = []
    async with aiohttp.ClientSession() as session:
        for url in urls_to_try:
            try:
                async with session.post(url, json=payload, timeout=8) as resp:
                    data = await resp.json()
                    if resp.status >= 400 and isinstance(data, dict) and "detail" in data:
                        return {"ok": False, "text": f"⚠️ {data['detail']}"}
                    return data
            except Exception as e:
                errs.append(f"{url}: {e}")
                continue
    return {"ok": False, "text": f"⚠️ Ошибка связи с терминалом:\n" + "\n".join(errs[:2])}
async def check_user_linked(chat_id: int) -> bool:
    if chat_id in linked_users_cache:
        return True
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": get_acc(chat_id)})
    if res.get("ok"):
        linked_users_cache.add(chat_id)
        return True
    return False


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
    acc = data.get("account", "weex")
    if acc == "real":
        acc = "weex"
    acc_title = ACC_FULL_TITLES.get(acc, "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX")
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
        f"• Автобот: Демо {'🟢' if data.get('demoBot') else '🔴'} | WEEX {'🟢' if data.get('realBot') else '🔴'}",
        "",
    ]

    rows = [
        [
            InlineKeyboardButton(text=("• WEEX •" if acc == "weex" else "🟢 WEEX"), callback_data="tga:page:weex:0"),
            InlineKeyboardButton(text=("• BingX •" if acc == "bingx" else "🔵 BingX"), callback_data="tga:page:bingx:0"),
            InlineKeyboardButton(text=("• MEXC •" if acc == "mexc" else "🟡 MEXC"), callback_data="tga:page:mexc:0"),
        ],
        [
            InlineKeyboardButton(text=("• Ourbit •" if acc == "ourbit" else "🟠 Ourbit"), callback_data="tga:page:ourbit:0"),
            InlineKeyboardButton(text=("• ДЕМО •" if acc == "demo" else "🧪 ДЕМО"), callback_data="tga:page:demo:0"),
        ],
    ]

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


def build_orders_message_and_kb(data: dict) -> tuple[str, InlineKeyboardMarkup]:
    acc = data.get("account", "weex")
    if acc == "real":
        acc = "weex"
    acc_title = ACC_LABELS.get(acc, "🟢 WEEX")
    orders = data.get("orders") or []
    lines = [f"⏳ <b>Активные лимитные ордера [{acc_title}] ({len(orders)}):</b>", ""]
    rows = []
    if not orders:
        lines.append("<i>Ожидающих лимитных ордеров сейчас нет.</i>")
    else:
        for o in orders[:15]:
            sym = o["symbol"]
            sd = o["side"]
            pr = fmt_ep(float(o["price"]))
            qty = o["qty"]
            oid = o["orderId"]
            notional = float(o["price"]) * float(qty)
            lines.append(f"• <b>{sym}</b> ({sd}) | цена <code>{pr}</code> | объём <b>{qty}</b> (~{notional:.1f}$)")
            rows.append([
                InlineKeyboardButton(text=f"❌ Отменить {sym} @ {pr}", callback_data=f"tga:cord:{acc}:{sym}:{oid}")
            ])
    rows.append([
        InlineKeyboardButton(text="🔄 Обновить лимитки", callback_data=f"tga:orders:{acc}"),
        InlineKeyboardButton(text="🌐 Терминал", url=TERMINAL_URL),
    ])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


def build_stats_message_and_kb(data: dict) -> tuple[str, InlineKeyboardMarkup]:
    acc = data.get("account", "weex")
    if acc == "real":
        acc = "weex"
    per = data.get("period", "all")
    acc_title = ACC_LABELS.get(acc, "🟢 WEEX")
    per_names = {
        "today": "За 1 день (24 часа)",
        "7d": "За 7 дней",
        "30d": "За месяц (30 дней)",
        "all": "За всё время",
    }
    net_pct = float(data.get("netPnlPct") or 0)
    net_usdt = float(data.get("netPnl") or 0)

    lines = [
        f"📈 <b>Статистика PnL [{acc_title}]</b>",
        f"Период: <i>{per_names.get(per, 'За всё время')}</i>",
        "",
        f"• Закрыто сделок: <b>{data.get('total', 0)}</b> ({data.get('wins', 0)}W / {data.get('losses', 0)}L)",
        f"• Винрейт: <b>{data.get('winrate', 0):.1f}%</b>",
        f"• Чистый PnL: <b>{net_pct:+.2f}%</b> к депозиту",
    ]
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text=("• WEEX •" if acc == "weex" else "🟢 WEEX"), callback_data=f"tga:stats:weex:{per}"),
            InlineKeyboardButton(text=("• BingX •" if acc == "bingx" else "🔵 BingX"), callback_data=f"tga:stats:bingx:{per}"),
            InlineKeyboardButton(text=("• MEXC •" if acc == "mexc" else "🟡 MEXC"), callback_data=f"tga:stats:mexc:{per}"),
        ],
        [
            InlineKeyboardButton(text=("• Ourbit •" if acc == "ourbit" else "🟠 Ourbit"), callback_data=f"tga:stats:ourbit:{per}"),
            InlineKeyboardButton(text=("• ДЕМО •" if acc == "demo" else "🧪 ДЕМО"), callback_data=f"tga:stats:demo:{per}"),
        ],
        [
            InlineKeyboardButton(text=("• 1 день •" if per == "today" else "1 день"), callback_data=f"tga:stats:{acc}:today"),
            InlineKeyboardButton(text=("• 7 дней •" if per == "7d" else "7 дней"), callback_data=f"tga:stats:{acc}:7d"),
            InlineKeyboardButton(text=("• Месяц •" if per == "30d" else "Месяц"), callback_data=f"tga:stats:{acc}:30d"),
            InlineKeyboardButton(text=("• Всё время •" if per == "all" else "Всё время"), callback_data=f"tga:stats:{acc}:all"),
        ],
        [InlineKeyboardButton(text="🖥 Подробный график в терминале", url=TERMINAL_URL)],
    ])
    return "\n".join(lines), kb


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    chat_id = message.chat.id
    is_linked = await check_user_linked(chat_id)
    extra_note = "" if is_linked else "• Привязка аккаунта (<code>/link КОД</code>) и регистрация (<code>/reg</code>)\n"
    await message.answer(
        "🎛 <b>Пульт управления WeR Futures Terminal</b>\n\n"
        "Доступные функции:\n"
        "• Баланс, открытые позиции и перенос стопа в <b>+0.2%</b>\n"
        "• Просмотр и отмена <b>активных лимитных ордеров</b>\n"
        "• <b>Статистика PnL</b> и винрейт за 24ч / 7 дней / всё время\n"
        "• Быстрое включение и пауза <b>Автобота</b>\n"
        f"{extra_note}\n"
        "Выберите действие в меню внизу:",
        parse_mode="HTML",
        reply_markup=get_bottom_menu(chat_id, is_linked=is_linked),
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
            f"✅ Telegram успешно привязан к аккаунту <b>{res.get('username')}</b>!\n"
            f"Кнопка регистрации убрана из основного меню.",
            parse_mode="HTML",
            reply_markup=get_bottom_menu(message.chat.id, is_linked=True),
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


@dp.message(F.text == "🔗 Привязка / Регистрация")
async def btn_link_or_reg(message: types.Message):
    if await check_user_linked(message.chat.id):
        await message.answer(
            "✅ Ваш аккаунт уже привязан к терминалу!",
            reply_markup=get_bottom_menu(message.chat.id, is_linked=True),
        )
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🆕 Получить код регистрации (/reg)", callback_data="tga:get_reg")],
        [InlineKeyboardButton(text="🌐 Перейти в Личный кабинет", url=TERMINAL_URL)],
    ])
    await message.answer(
        "🔗 <b>Привязка аккаунта и регистрация</b>\n\n"
        "• Если у вас <b>уже есть аккаунт</b> — скопируйте команду <code>/link TG-XXXXXX</code> из Личного кабинета и отправьте сюда.\n"
        "• Если вы <b>регистрируете новый аккаунт</b> — нажмите кнопку ниже для получения кода:",
        parse_mode="HTML",
        reply_markup=kb,
    )


@dp.message(F.text == "🌐 Открыть терминал")
async def btn_open_terminal(message: types.Message):
    chat_id = message.chat.id
    was_linked = chat_id in linked_users_cache
    is_linked = await check_user_linked(chat_id)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Перейти в WeR Futures Terminal", url=TERMINAL_URL)]
    ])
    await message.answer(
        "🌐 <b>WeR Futures Terminal</b>\nНажмите кнопку ниже, чтобы открыть веб-терминал:",
        parse_mode="HTML",
        reply_markup=kb,
    )
    if is_linked and not was_linked:
        await message.answer("Меню обновлено.", reply_markup=get_bottom_menu(chat_id, is_linked=True))


@dp.message(F.text.startswith("Счёт:") | F.text.in_(["🟢 Счёт: РЕАЛ", "🧪 Счёт: ДЕМО"]))
async def switch_account_mode(message: types.Message):
    chat_id = message.chat.id
    cur_acc = get_acc(chat_id)
    idx = ACC_ORDER.index(cur_acc) if cur_acc in ACC_ORDER else 0
    new_acc = ACC_ORDER[(idx + 1) % len(ACC_ORDER)]
    user_active_account[chat_id] = new_acc
    lbl = ACC_FULL_TITLES.get(new_acc, "🟢 РЕАЛЬНЫЙ СЧЁТ WEEX")
    await message.answer(f"Активный счёт переключён на: <b>{lbl}</b>", parse_mode="HTML", reply_markup=get_bottom_menu(chat_id))


@dp.message(F.text == "💰 Баланс и позиции")
async def show_balance_and_positions(message: types.Message):
    chat_id = message.chat.id
    was_linked = chat_id in linked_users_cache
    acc = get_acc(chat_id)
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": acc})
    if not res.get("ok"):
        await message.answer(res.get("text", "Ошибка"), parse_mode="HTML", reply_markup=get_bottom_menu(chat_id))
        return
    if not was_linked:
        await message.answer("✅ Аккаунт подтверждён, меню обновлено.", reply_markup=get_bottom_menu(chat_id, is_linked=True))
    txt, kb = build_status_message_and_kb(res)
    await message.answer(txt, parse_mode="HTML", reply_markup=kb)


@dp.message(F.text == "⏳ Лимитки")
async def show_open_orders(message: types.Message):
    chat_id = message.chat.id
    acc = get_acc(chat_id)
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "orders", "account": acc})
    if not res.get("ok"):
        await message.answer(res.get("text", "Ошибка загрузки лимиток"), parse_mode="HTML")
        return
    txt, kb = build_orders_message_and_kb(res)
    await message.answer(txt, parse_mode="HTML", reply_markup=kb)


@dp.message(F.text == "📈 Статистика PnL")
async def show_pnl_stats(message: types.Message):
    chat_id = message.chat.id
    acc = get_acc(chat_id)
    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "stats", "account": acc, "period": "all"})
    if not res.get("ok"):
        await message.answer(res.get("text", "Ошибка загрузки статистики"), parse_mode="HTML")
        return
    txt, kb = build_stats_message_and_kb(res)
    await message.answer(txt, parse_mode="HTML", reply_markup=kb)


@dp.message(F.text.in_(["🤖 Автобот: вкл/выкл", "🤖 Автобот: статус / вкл-выкл"]))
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


@dp.message(F.text.in_(["🚨 Закрыть все", "🚨 Закрыть все позиции"]))
async def ask_close_all(message: types.Message):
    chat_id = message.chat.id
    acc = get_acc(chat_id)
    lbl = ACC_FULL_TITLES.get(acc, "🟢 РЕАЛЬНОМ СЧЁТЕ WEEX")


    res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "status", "account": acc})
    pos_list = res.get("positions") or [] if res.get("ok") else []
    if res.get("ok") and not pos_list:
        await message.answer(f"ℹ️ На <b>{lbl}</b> сейчас нет открытых позиций.", parse_mode="HTML")
        return

    cnt_txt = f" (<b>{len(pos_list)} шт.</b>, PnL: <b>{res.get('unrealizedPnl', 0):+.2f} USDT</b>)" if res.get("ok") else ""
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="❌ Отмена", callback_data="tga:cancel"),
            InlineKeyboardButton(text="⚠️ Да, закрыть (Шаг 1/2)", callback_data=f"tga:close_all_s1:{acc}"),
        ]
    ])
    await message.answer(
        f"⚠️ <b>ВНИМАНИЕ! Защита от случайного нажатия</b>\n\n"
        f"Вы собираетесь закрыть <b>ВСЕ открытые позиции</b>{cnt_txt} по рынку на <b>{lbl}</b>.\n"
        f"Нажмите кнопку подтверждения справа:",
        parse_mode="HTML",
        reply_markup=kb,
    )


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
        user_active_account[chat_id] = "weex" if acc == "real" else acc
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

    if act == "orders":
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "orders", "account": acc})
        if res.get("ok"):
            txt, kb = build_orders_message_and_kb(res)
            try:
                await callback.message.edit_text(txt, parse_mode="HTML", reply_markup=kb)
            except Exception:
                pass
        await callback.answer("Список лимиток обновлён")
        return

    if act == "cord" and len(parts) >= 5:
        acc, sym, oid = parts[2], parts[3], parts[4]
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "cancel_order", "account": acc, "symbol": sym, "orderId": oid})
        clean_alert = res.get("text", "Готово").replace("<b>", "").replace("</b>", "")
        await callback.answer(clean_alert, show_alert=True)
        if res.get("ok"):
            res_list = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "orders", "account": acc})
            if res_list.get("ok"):
                txt, kb = build_orders_message_and_kb(res_list)
                try:
                    await callback.message.edit_text(txt, parse_mode="HTML", reply_markup=kb)
                except Exception:
                    pass
        return

    if act == "stats":
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        user_active_account[chat_id] = "weex" if acc == "real" else acc
        per = parts[3] if len(parts) > 3 else "all"
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "stats", "account": acc, "period": per})
        if res.get("ok"):
            txt, kb = build_stats_message_and_kb(res)
            try:
                await callback.message.edit_text(txt, parse_mode="HTML", reply_markup=kb)
            except Exception:
                pass
        await callback.answer("Статистика обновлена")
        return

    if act in ("toggle_demo", "toggle_real"):
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": act})
        await callback.message.edit_text(res.get("text", "Готово"), parse_mode="HTML")
        await callback.answer()
        return

    if act == "close_all_s1":
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        lbl = ACC_FULL_TITLES.get(acc, "🟢 РЕАЛЬНОМ СЧЁТЕ WEEX")
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔥 ТОЧНО ЗАКРЫТЬ ВСЕ (Шаг 2/2)", callback_data=f"tga:close_all_exec:{acc}")],
            [InlineKeyboardButton(text="❌ Отменить и оставить сделки", callback_data="tga:cancel")],
        ])
        await callback.message.edit_text(
            f"🚨 <b>ПОСЛЕДНЕЕ ПОДТВЕРЖДЕНИЕ</b>\n\n"
            f"Все сделки на <b>{lbl}</b> будут немедленно закрыты по рыночной цене без возможности отмены!",
            parse_mode="HTML",
            reply_markup=kb,
        )
        await callback.answer("Требуется второе подтверждение")
        return

    if act == "close_all_exec":
        acc = parts[2] if len(parts) > 2 else get_acc(chat_id)
        res = await post_terminal("/api/webhook/tg-command", {"chatId": chat_id, "action": "close_all", "account": acc})
        await callback.message.edit_text(res.get("text", "Выполнено"), parse_mode="HTML")
        await callback.answer("Все позиции закрыты")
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
