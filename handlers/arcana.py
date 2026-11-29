"""
handlers/arcana.py
Повний сценарій персонального Аркана долі та платного любовного сценарію.
Підтримує постійне нижнє меню, миттєвий state.clear(), мультиязичність (UK / RU),
швидкий статус-повідомлення (видаляється після відповіді) та велику вертикальну картку Co-Star.
"""

import re
import asyncio
import logging
from datetime import datetime
from aiogram import Router, Bot, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest

from database.repository import UserRepository
from services.arcana_math import (
    calculate_base_arcana,
    calculate_soul_arcana,
    get_arcana_info
)
from services.llm import llm_service, LLMServiceError
from services.image_renderer import render_personal_arcana
from middlewares.throttling import UserLockManager
from keyboards.menu import get_cancel_keyboard, get_main_reply_keyboard
from keyboards.payment_kb import get_arcana_upsell_keyboard
from keyboards.tarot_kb import get_arcana_paywall_keyboard
from locales import t, MAJOR_ARCANA_NAMES
from config import settings

logger = logging.getLogger("handlers.arcana")
router = Router(name="arcana_router")


class ArcanaStates(StatesGroup):
    waiting_birth_date = State()


# --- Вхід у сценарій Аркана (Reply button або Callback) ---
@router.message(F.text.startswith("✦ Мій Аркан") | F.text.startswith("✦ Мой Аркан") | F.text.in_(["✦ Аркан долі"]))
@router.callback_query(F.data == "btn_my_arcana")
async def start_my_arcana(event: Message or CallbackQuery, state: FSMContext, bot: Bot):
    await state.clear()
    user_id = event.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    db_user = await UserRepository.get_user(user_id)
    is_unlocked = await UserRepository.is_arcana_unlocked(user_id)
    has_free = db_user.has_free_trial if db_user else False

    # Перевіримо, чи є вже розрахований і збережений портрет
    cached = None
    if db_user and db_user.birth_date:
        cached = await UserRepository.get_arcana_cache(user_id, db_user.birth_date)
    has_cached = bool(cached and cached.get("base_portrait"))

    # Якщо немає безкоштовної спроби, не куплено доступ і немає збереженого розрахунку — пейвол
    if not has_free and not is_unlocked and not has_cached:
        await UserRepository.record_event(user_id, "paywall_arcana_shown")
        text = t("paywall_arcana", lang, price=settings.arcana_love_price)
        u_gender = db_user.gender if db_user else None
        kb = get_arcana_paywall_keyboard(lang, u_gender)
        if isinstance(event, CallbackQuery):
            if event.message:
                await event.message.edit_text(text=text, reply_markup=kb, parse_mode="HTML")
            await event.answer()
        else:
            await event.answer(text=text, reply_markup=kb, parse_mode="HTML")
        return

    # Якщо дата вже є в базі — одразу розраховуємо / показуємо
    if db_user and db_user.birth_date:
        msg_obj = event.message if isinstance(event, CallbackQuery) else event
        await generate_and_show_arcana(msg_obj, user_id, db_user.birth_date, bot, lang)
        if isinstance(event, CallbackQuery):
            await event.answer()
        return

    # Якщо дати немає — просимо ввести
    await state.set_state(ArcanaStates.waiting_birth_date)
    text = t("arcana_prompt", lang)
    kb = get_cancel_keyboard(lang)

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.edit_text(text=text, reply_markup=kb, parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text=text, reply_markup=kb, parse_mode="HTML")


@router.message(ArcanaStates.waiting_birth_date, ~F.text)
async def process_birth_date_non_text(message: Message):
    lang = await UserRepository.get_user_language(message.from_user.id)
    hint = "Напиши, будь ласка, текстом — так я зможу точно розібрати твій запит ✦" if lang == "uk" else "Напиши, пожалуйста, текстом — так я смогу точно разобрать твой запрос ✦"
    await message.answer(hint)


@router.message(ArcanaStates.waiting_birth_date, F.text)
async def process_birth_date(message: Message, state: FSMContext, bot: Bot):
    user_id = message.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    text = (message.text or "").strip()
    match = re.search(r"\b(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})\b", text)
    if not match:
        hint = "Будь ласка, введи дату у форматі ДД.ММ.РРРР (наприклад: <code>14.08.1998</code>)." if lang == "uk" else "Пожалуйста, введи дату в формате ДД.ММ.ГГГГ (например: <code>14.08.1998</code>)."
        await message.answer(hint, parse_mode="HTML")
        return

    d, mo, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
    try:
        if not (1920 <= y <= 2025):
            raise ValueError()
        datetime(year=y, month=mo, day=d)
    except Exception:
        hint = "Вкажи реальну дату народження (наприклад: <code>14.08.1998</code>)." if lang == "uk" else "Укажи реальную дату рождения (например: <code>14.08.1998</code>)."
        await message.answer(hint, parse_mode="HTML")
        return

    date_str = f"{d:02d}.{mo:02d}.{y:04d}"

    # Перевірка прав перед генерацією
    is_unlocked = await UserRepository.is_arcana_unlocked(user_id)
    db_user = await UserRepository.get_user(user_id)
    has_free = db_user.has_free_trial if db_user else False
    cached = await UserRepository.get_arcana_cache(user_id, date_str)
    has_cached = bool(cached and cached.get("base_portrait"))

    if not has_free and not is_unlocked and not has_cached:
        await state.clear()
        await UserRepository.record_event(user_id, "paywall_arcana_shown")
        paywall_text = t("paywall_arcana", lang, price=settings.arcana_love_price)
        u_gender = db_user.gender if db_user else None
        kb = get_arcana_paywall_keyboard(lang, u_gender)
        await message.answer(text=paywall_text, reply_markup=kb, parse_mode="HTML")
        return

    await UserRepository.update_birth_date(user_id, date_str)
    await state.clear()

    await generate_and_show_arcana(message, user_id, date_str, bot, lang)


async def generate_and_show_arcana(message_obj: Message, user_id: int, birth_date: str, bot: Bot, lang: str = "uk"):
    parsed = datetime.strptime(birth_date, "%d.%m.%Y")
    day, month, year = parsed.day, parsed.month, parsed.year

    base_num = calculate_base_arcana(day)
    soul_num = calculate_soul_arcana(day, month, year)

    base_name = MAJOR_ARCANA_NAMES.get(base_num, {}).get(lang, f"Аркан {base_num}")
    soul_name = MAJOR_ARCANA_NAMES.get(soul_num, {}).get(lang, f"Аркан {soul_num}")

    if not UserLockManager.acquire(user_id):
        wait_text = "Зачекай секунду, розрахунок уже триває..." if lang == "uk" else "Подожди секунду, расчет уже выполняется..."
        await message_obj.answer(wait_text)
        return

    cached = await UserRepository.get_arcana_cache(user_id, birth_date)
    if cached and cached.get("base_portrait"):
        portrait = cached["base_portrait"]
        is_cached = True
    else:
        is_cached = False

    status_msg = None
    if not is_cached:
        await bot.send_chat_action(chat_id=user_id, action=ChatAction.TYPING)
        status_msg = await message_obj.answer(t("arcana_status", lang), parse_mode="HTML")

    try:
        if not is_cached:
            db_u = await UserRepository.get_user(user_id)
            u_gender = db_u.gender if db_u else None
            portrait = await llm_service.generate_arcana_portrait(
                birth_date=birth_date,
                base_arcana_name=f"{base_num}. {base_name}",
                soul_arcana_name=f"{soul_num}. {soul_name}",
                user_id=user_id,
                lang=lang,
                gender=u_gender
            )
            await UserRepository.save_arcana_portrait(user_id, birth_date, portrait)
            await UserRepository.record_event(user_id, "arcana_completed", f"{base_num}:{soul_num}")

        is_unlocked = await UserRepository.is_arcana_unlocked(user_id)
        if not is_cached and not is_unlocked and db_u and db_u.has_free_trial:
            await UserRepository.deduct_arcana_credit(user_id)

        title_text = "✦ <b>Твій психологічний портрет за Арканами</b>\n\n" if lang == "uk" else "✦ <b>Твой психологический портрет по Арканам</b>\n\n"
        date_lbl = "📅 Дата:" if lang == "uk" else "📅 Дата:"
        base_lbl = "✦ Аркан особистості:" if lang == "uk" else "✦ Аркан личности:"
        soul_lbl = "✦ Аркан душі (почуття):" if lang == "uk" else "✦ Аркан души (чувства):"

        header = (
            f"{title_text}"
            f"{date_lbl} <b>{birth_date}</b>\n"
            f"{base_lbl} <b>{base_num}. {base_name}</b>\n"
            f"{soul_lbl} <b>{soul_num}. {soul_name}</b>\n\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
        )
        final_text = f"{header}{portrait}\n\n━━━━━━━━━━━━━━━━━━━"

        if is_unlocked:
            read_btn = "📖 Читати мій любовний сценарій" if lang == "uk" else "📖 Читать мой любовный сценарий"
            menu_btn = t("btn_back", lang)
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text=read_btn, callback_data="show_unlocked_love_scenario")],
                    [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
                ]
            )
        else:
            kb = get_arcana_upsell_keyboard(lang)

        # Видаляємо статус-повідомлення
        if status_msg:
            try:
                await status_msg.delete()
                status_msg = None
            except Exception:
                pass

        # Динамічна візуалізація через Pillow в окремому потоці
        if not settings.DISABLE_IMAGES:
            try:
                db_u = await UserRepository.get_user(user_id)
                user_name = (db_u.first_name if db_u and db_u.first_name else None) or (message_obj.from_user.first_name if message_obj.from_user else "Ти")
                photo_bytes = await asyncio.to_thread(
                    render_personal_arcana,
                    name=user_name,
                    birth_date=birth_date,
                    arc_num=base_num,
                    arc_name=base_name,
                    arc_type=t("arcana_personality", lang),
                    lang=lang
                )
                photo_file = BufferedInputFile(photo_bytes, filename="personal_arcana.jpg")
                caption_txt = f"✦ {base_num}. {base_name} • {birth_date}"
                await bot.send_photo(chat_id=user_id, photo=photo_file, caption=caption_txt)
            except Exception as ie:
                logger.error(f"Помилка рендеру зображення Аркана: {ie}", exc_info=True)

        try:
            await message_obj.answer(text=final_text, reply_markup=kb, parse_mode="HTML")
        except TelegramBadRequest as te:
            logger.warning(f"TelegramBadRequest у показі Аркана: {te}. Відправка простим текстом.")
            plain_text = re.sub(r"<[^>]+>", "", final_text)
            await message_obj.answer(text=plain_text, reply_markup=kb, parse_mode=None)

    except Exception as e:
        logger.error(f"Помилка генерації Аркана: {e}", exc_info=True)
        if status_msg:
            try:
                await status_msg.delete()
            except Exception:
                pass
        fail_text = t("llm_overload", lang)
        await message_obj.answer(fail_text, reply_markup=get_main_reply_keyboard(lang), parse_mode="HTML")
    finally:
        UserLockManager.release(user_id)


@router.callback_query(F.data == "show_unlocked_love_scenario")
async def show_unlocked_love_scenario(callback: CallbackQuery, bot: Bot):
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    db_user = await UserRepository.get_user(user_id)
    if not db_user or not db_user.birth_date:
        hint = "Спочатку вкажи дату народження у розділі «✦ Мій Аркан»." if lang == "uk" else "Сначала укажи дату рождения в разделе «✦ Мой Аркан»."
        await callback.answer(hint, show_alert=True)
        return

    parsed = datetime.strptime(db_user.birth_date, "%d.%m.%Y")
    base_num = calculate_base_arcana(parsed.day)
    soul_num = calculate_soul_arcana(parsed.day, parsed.month, parsed.year)
    base_name = MAJOR_ARCANA_NAMES.get(base_num, {}).get(lang, f"Аркан {base_num}")
    soul_name = MAJOR_ARCANA_NAMES.get(soul_num, {}).get(lang, f"Аркан {soul_num}")

    cached = await UserRepository.get_arcana_cache(user_id, db_user.birth_date)
    if cached and cached.get("love_scenario"):
        deep_text = cached["love_scenario"]
        is_cached = True
    else:
        is_cached = False

    status_msg = None
    if not is_cached:
        await bot.send_chat_action(chat_id=user_id, action=ChatAction.TYPING)
        status_txt = "<i>Відкриваю твій розбір любовного сценарію…</i>" if lang == "uk" else "<i>Открываю твой разбор любовного сценария…</i>"
        status_msg = await callback.message.answer(status_txt, parse_mode="HTML")

    try:
        if not is_cached:
            u_gender = db_user.gender if db_user else None
            deep_text = await llm_service.generate_arcana_deep_love(
                birth_date=db_user.birth_date,
                base_arcana_name=f"{base_num}. {base_name}",
                soul_arcana_name=f"{soul_num}. {soul_name}",
                user_id=user_id,
                lang=lang,
                gender=u_gender
            )
            await UserRepository.save_arcana_love(user_id, db_user.birth_date, deep_text)

        header_title = "🔒 <b>Твій ексклюзивний любовний сценарій</b>\n" if lang == "uk" else "🔒 <b>Твой эксклюзивный любовный сценарий</b>\n"
        header = (
            f"{header_title}"
            f"<i>Аркани: {base_name} & {soul_name}</i>\n\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
        )
        back_kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t("btn_back", lang), callback_data="back_to_menu")]])
        full_text = f"{header}{deep_text}\n\n━━━━━━━━━━━━━━━━━━━"

        if status_msg:
            try:
                await status_msg.delete()
                status_msg = None
            except Exception:
                pass

        try:
            await callback.message.answer(text=full_text, reply_markup=back_kb, parse_mode="HTML")
        except TelegramBadRequest as te:
            logger.warning(f"TelegramBadRequest у любовному сценарії: {te}. Відправка простим текстом.")
            plain_text = re.sub(r"<[^>]+>", "", full_text)
            await callback.message.answer(text=plain_text, reply_markup=back_kb, parse_mode=None)

    except Exception as e:
        logger.error(f"Помилка відкриття любовного сценарію: {e}", exc_info=True)
        if status_msg:
            try:
                await status_msg.delete()
            except Exception:
                pass
        fail_text = t("llm_overload", lang)
        await callback.message.answer(fail_text, reply_markup=get_main_reply_keyboard(lang), parse_mode="HTML")

    await callback.answer()
