"""
handlers/start.py
Обробник /start, /menu, /lang, постійного нижнього меню та особистого кабінету (Профіль).
Підтримує повну мультиязичність (UK / RU).
"""

import re
import html
import logging
from aiogram import Router, Bot, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart, Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.exceptions import TelegramBadRequest

from database.repository import UserRepository
from keyboards.menu import (
    get_main_reply_keyboard,
    get_profile_keyboard,
    get_main_menu_keyboard,
    get_onboarding_lang_keyboard,
    get_onboarding_gender_keyboard,
    get_change_gender_keyboard
)
from locales import t

logger = logging.getLogger("handlers.start")
router = Router(name="start_router")


@router.message(CommandStart())
@router.message(Command("menu"))
async def handle_start(message: Message, bot: Bot, state: FSMContext, command: CommandObject = None):
    # Глобальний скид будь-якого стану FSM
    await state.clear()
    user = message.from_user

    # Розбираємо deep-link payload якщо є
    payload = ""
    if command and command.args:
        payload = command.args.strip()
    elif message.text:
        parts = message.text.strip().split(maxsplit=1)
        if len(parts) > 1 and parts[0].startswith("/start"):
            payload = parts[1].strip()

    referrer_id = None
    utm_source = "direct"

    if payload.startswith("ref_"):
        raw_ref = payload.replace("ref_", "")
        if raw_ref.isdigit():
            referrer_id = int(raw_ref)
            utm_source = "referral"
    elif payload:
        # Будь-який deep-link параметр без префіксу ref_ (наприклад, ukrogoroskop)
        utm_source = payload.strip()

    db_user, is_new = await UserRepository.get_or_create_user(
        user_id=user.id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        utm_source=utm_source,
        referrer_id=referrer_id
    )

    lang = db_user.lang if db_user and hasattr(db_user, "lang") else "uk"

    # Якщо користувач новий і прийшов за рефералкою — сповіщаємо запросившого
    if is_new and db_user.referrer_id:
        try:
            ref_lang = await UserRepository.get_user_language(db_user.referrer_id)
            ref_notify = (
                "✨ <b>Твоя подруга приєдналася до Velara!</b>\n\n"
                "Тобі автоматично нараховано <b>+1 безкоштовний розклад Таро</b> 🌙 "
                "та <b>+1 перевірку сумісності</b> ✨"
                if ref_lang == "uk" else
                "✨ <b>Твоя подруга присоединилась к Velara!</b>\n\n"
                "Тебе автоматически начислен <b>+1 бесплатный расклад Таро</b> 🌙 "
                "и <b>+1 проверка совместимости</b> ✨"
            )
            await bot.send_message(
                chat_id=db_user.referrer_id,
                text=ref_notify,
                parse_mode="HTML"
            )
        except Exception:
            pass

    # 1. Онбординг: для нових користувачів спочатку показуємо вибір мови
    if is_new:
        lang_prompt = (
            "🕯 <b>Вітаю у Velara.</b>\n\n"
            "Обери зручну мову спілкування:\n"
            "Выберите удобный язык общения:"
        )
        await message.answer(
            text=lang_prompt,
            reply_markup=get_onboarding_lang_keyboard(),
            parse_mode="HTML"
        )
        return

    # 2. Якщо користувач уже в базі, але стать ще не обрана — показуємо вибір статі
    if db_user.gender is None:
        gender_prompt = (
            "🕯 <b>Вітаю у Velara.</b>\n\n"
            "Обери свою стать, щоб відповіді звучали точно для тебе 👇"
            if lang == "uk" else
            "🕯 <b>Добро пожаловать в Velara.</b>\n\n"
            "Выбери свой пол, чтобы ответы звучали точно для тебя 👇"
        )
        await message.answer(
            text=gender_prompt,
            reply_markup=get_onboarding_gender_keyboard(lang),
            parse_mode="HTML"
        )
        return

    # 3. Повторний запуск (мова і стать вже заповнені) — відкриваємо головне меню
    has_free = db_user.has_free_trial if db_user else False
    welcome_text = t("welcome", lang, gender=db_user.gender, has_free=has_free)

    await message.answer(
        text=welcome_text,
        reply_markup=get_main_reply_keyboard(lang, has_free_trial=has_free),
        parse_mode="HTML"
    )


# --- Обробка кроків онбордингу ---
@router.callback_query(F.data.startswith("onboarding_lang:"))
async def handle_onboarding_lang(callback: CallbackQuery):
    chosen_lang = callback.data.split(":")[1]
    user_id = callback.from_user.id
    await UserRepository.update_user_language(user_id, chosen_lang)

    gender_prompt = (
        "🕯 <b>Вітаю у Velara.</b>\n\n"
        "Обери свою стать, щоб відповіді звучали точно для тебе 👇"
        if chosen_lang == "uk" else
        "🕯 <b>Добро пожаловать в Velara.</b>\n\n"
        "Выбери свой пол, чтобы ответы звучали точно для тебя 👇"
    )
    if callback.message:
        await callback.message.edit_text(
            text=gender_prompt,
            reply_markup=get_onboarding_gender_keyboard(chosen_lang),
            parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("onboarding_gender:"))
async def handle_onboarding_gender(callback: CallbackQuery):
    chosen_gender = callback.data.split(":")[1]
    user_id = callback.from_user.id
    await UserRepository.set_user_gender(user_id, chosen_gender)

    lang = await UserRepository.get_user_language(user_id)
    db_u = await UserRepository.get_user(user_id)
    has_free = db_u.has_free_trial if db_u else True
    welcome_text = t("welcome", lang, gender=chosen_gender, has_free=has_free)

    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass

    await callback.message.answer(
        text=welcome_text,
        reply_markup=get_main_reply_keyboard(lang, has_free_trial=has_free),
        parse_mode="HTML"
    )
    await callback.answer()


# --- Зміна статі: /gender або кнопка в профілі ---
@router.message(Command("gender"))
async def handle_gender_command(message: Message):
    """Швидка зміна звернення через команду /gender."""
    user_id = message.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    prompt = "🕯 <b>Обери свою стать для точних відповідей:</b>" if lang == "uk" else "🕯 <b>Выбери свой пол для точных ответов:</b>"
    await message.answer(
        text=prompt,
        reply_markup=get_change_gender_keyboard(lang),
        parse_mode="HTML"
    )


@router.callback_query(F.data == "settings_change_gender")
async def handle_settings_change_gender(callback: CallbackQuery):
    """Перехід до зміни звернення з особистого кабінету."""
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    prompt = "🕯 <b>Обери свою стать для точних відповідей:</b>" if lang == "uk" else "🕯 <b>Выбери свой пол для точных ответов:</b>"
    if callback.message:
        await callback.message.edit_text(
            text=prompt,
            reply_markup=get_change_gender_keyboard(lang),
            parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("change_gender:"))
async def handle_change_gender(callback: CallbackQuery, bot: Bot, state: FSMContext):
    """Збереження обраної статі з налаштувань профілю."""
    chosen_gender = callback.data.split(":")[1]
    user_id = callback.from_user.id
    await UserRepository.set_user_gender(user_id, chosen_gender)
    lang = await UserRepository.get_user_language(user_id)

    confirm_txt = "✓ Звернення оновлено: Жінка 👩" if chosen_gender == "female" else "✓ Звернення оновлено: Чоловік 👨"
    if lang == "ru":
        confirm_txt = "✓ Обращение обновлено: Женщина 👩" if chosen_gender == "female" else "✓ Обращение обновлено: Мужчина 👨"

    await callback.answer(confirm_txt, show_alert=False)
    await handle_profile(callback, bot, state)


# --- Перемикання мови: /lang або кнопка 🌐 UA / RU ---
@router.message(Command("lang"))
@router.message(F.text.startswith("🌐 UA / RU"))
async def handle_language_toggle(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    current_lang = await UserRepository.get_user_language(user_id)
    new_lang = "ru" if current_lang == "uk" else "uk"
    await UserRepository.update_user_language(user_id, new_lang)

    db_u = await UserRepository.get_user(user_id)
    has_free = db_u.has_free_trial if db_u else False
    switch_text = t("lang_switched", new_lang)
    await message.answer(
        text=switch_text,
        reply_markup=get_main_reply_keyboard(new_lang, has_free_trial=has_free),
        parse_mode="HTML"
    )


# --- Профіль: Reply button або Inline ---
@router.message(F.text.startswith("👤 Профіль") | F.text.startswith("👤 Профиль"))
@router.callback_query(F.data == "btn_profile")
async def handle_profile(event: Message or CallbackQuery, bot: Bot, state: FSMContext):
    await state.clear()
    user = event.from_user
    user_id = user.id
    db_user = await UserRepository.get_user(user_id)
    if not db_user:
        if isinstance(event, CallbackQuery):
            await event.answer("Помилка профілю, надішли /start", show_alert=True)
        else:
            await event.answer("Помилка профілю, надішли /start")
        return

    lang = db_user.lang if hasattr(db_user, "lang") else "uk"
    ref_info = await UserRepository.get_referral_info(user_id)
    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start=ref_{user_id}"

    gender = db_user.gender
    if lang == "uk":
        lang_display = "Українська 🇺🇦"
        friends_label = "подруг" if gender != "male" else "друзів"
        gender_display = "Жінка 👩" if gender == "female" else ("Чоловік 👨" if gender == "male" else "Не вказано ✦")
        trial_status = "🎁 <b>Вітальний бонус:</b> Доступна 1 спроба на вибір (Таро, Сумісність або Аркан)" if db_user.has_free_trial else "🎁 <b>Вітальний бонус:</b> Використано"
        balance_status = f"⭐ <b>Придбаний баланс:</b> {db_user.paid_tarot_credits} Таро | {db_user.paid_compat_credits} Сумісність"
    else:
        lang_display = "Русский 🇷🇺"
        friends_label = "подруг" if gender != "male" else "друзей"
        gender_display = "Женщина 👩" if gender == "female" else ("Мужчина 👨" if gender == "male" else "Не указано ✦")
        trial_status = "🎁 <b>Приветственный бонус:</b> Доступна 1 попытка на выбор (Таро, Совместимость или Аркан)" if db_user.has_free_trial else "🎁 <b>Приветственный бонус:</b> Использован"
        balance_status = f"⭐ <b>Купленный баланс:</b> {db_user.paid_tarot_credits} Таро | {db_user.paid_compat_credits} Совместимость"

    text = t(
        "profile_text",
        lang,
        gender=gender,
        trial_status=trial_status,
        balance_status=balance_status,
        invited_count=ref_info["invited_count"],
        friends_label=friends_label,
        lang_display=lang_display,
        gender_display=gender_display,
        ref_link=ref_link
    )

    kb = get_profile_keyboard(ref_link, lang)

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.edit_text(text=text, reply_markup=kb, parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text=text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "back_to_menu")
async def handle_back_to_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    db_u = await UserRepository.get_user(user_id)
    has_free = db_u.has_free_trial if db_u else False
    menu_text = "🕯 <b>Простір Velara</b>\n\nОбери потрібний напрямок у меню нижче 👇" if lang == "uk" else "🕯 <b>Пространство Velara</b>\n\nВыбери нужный раздел в меню ниже 👇"

    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass
        await callback.message.answer(
            text=menu_text,
            reply_markup=get_main_reply_keyboard(lang, has_free_trial=has_free),
            parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data == "btn_history")
async def handle_history_list(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    readings = await UserRepository.get_readings_history(user_id, limit=5)

    if not readings:
        empty_text = (
            "📜 <b>Твоя історія розкладів</b>\n\n"
            "Тут зберігатимуться твої розклади Таро та перевірки сумісності, "
            "щоб ти завжди могла повернутися до них та перечитати інсайти.\n\n"
            "<i>У тебе поки немає збережених розкладів.</i>"
            if lang == "uk" else
            "📜 <b>Твоя история раскладов</b>\n\n"
            "Здесь будут сохраняться твои расклады Таро и проверки совместимости, "
            "чтобы ты всегда могла вернуться к ним и перечитать инсайты.\n\n"
            "<i>У тебя пока нет сохраненных раскладов.</i>"
        )
        back_btn = "« До профілю" if lang == "uk" else "« В профиль"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=back_btn, callback_data="btn_profile")]
            ]
        )
        if callback.message:
            await callback.message.edit_text(empty_text, reply_markup=kb, parse_mode="HTML")
        await callback.answer()
        return

    hist_text = "📜 <b>Твої останні розклади:</b>" if lang == "uk" else "📜 <b>Твои последние расклады:</b>"
    kb_rows = []
    for r in readings:
        icon = "🌙" if r["reading_type"] == "tarot" else "✨"
        dt = r["created_at"][:10]  # РРРР-ММ-ДД
        clean_title = r["title"].replace("Розклад: ", "").replace("Сумісність: ", "")[:20]
        label = f"{icon} {clean_title}... ({dt})"
        kb_rows.append([
            InlineKeyboardButton(text=label, callback_data=f"read_hist:{r['id']}")
        ])
    back_btn = "« До профілю" if lang == "uk" else "« В профиль"
    kb_rows.append([InlineKeyboardButton(text=back_btn, callback_data="btn_profile")])

    kb = InlineKeyboardMarkup(inline_keyboard=kb_rows)
    if callback.message:
        await callback.message.edit_text(hist_text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("read_hist:"))
async def handle_show_history_item(callback: CallbackQuery):
    try:
        reading_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Помилка", show_alert=True)
        return

    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    item = await UserRepository.get_reading_by_id(reading_id, user_id)
    if not item:
        await callback.answer("Запис не знайдено" if lang == "uk" else "Запись не найдена", show_alert=True)
        return

    content = item["content"]
    list_btn = "« До списку розкладів" if lang == "uk" else "« К списку раскладов"
    menu_btn = t("btn_back", lang)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=list_btn, callback_data="btn_history")],
            [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
        ]
    )

    if callback.message:
        try:
            await callback.message.edit_text(content, reply_markup=kb, parse_mode="HTML")
        except TelegramBadRequest as te:
            logger.warning(f"HTML parse error in history: {te}. Sending plain text.")
            plain_text = re.sub(r"<[^>]+>", "", content)
            await callback.message.edit_text(plain_text, reply_markup=kb, parse_mode=None)

    await callback.answer()
