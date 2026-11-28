"""
handlers/compatibility.py
Повний сценарій аналізу сумісності за Арканами долі.
Підтримує постійне нижнє меню, вибір 5 сфер аналізу (романтика, секс, дружба, бізнес, колишні),
миттєвий state.clear(), мультиязичність (UK / RU) та візуалізацію із картою союзу.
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
    calculate_compatibility_arcana,
    get_arcana_info
)
from services.llm import llm_service, LLMServiceError
from services.image_renderer import render_compatibility
from middlewares.throttling import UserLockManager
from keyboards.menu import get_cancel_keyboard, get_main_reply_keyboard, get_compat_spheres_keyboard
from keyboards.tarot_kb import get_compat_paywall_keyboard
from locales import t, COMPAT_SPHERES, MAJOR_ARCANA_NAMES
from config import settings

logger = logging.getLogger("handlers.compatibility")
router = Router(name="compatibility_router")


class CompatStates(StatesGroup):
    waiting_user_data = State()
    waiting_partner_data = State()
    waiting_sphere = State()


def extract_dates(text: str) -> list[tuple[str, int, int, int]]:
    """
    Знаходить всі дати формату ДД.ММ.РРРР (допускаючи розділювачі ., /, -) у тексті.
    Перевіряє валідність дня, місяця та діапазону року (1920–2025).
    Повертає список кортежів: [(date_str, day, month, year), ...].
    """
    raw_matches = re.finditer(r"\b(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})\b", text)
    results = []
    for m in raw_matches:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1920 <= y <= 2025):
            raise ValueError(f"Рік має бути в межах 1920–2025 (вказано: {y})")
        try:
            datetime(year=y, month=mo, day=d)
        except ValueError:
            raise ValueError(f"Некоректний день або місяць: {d:02d}.{mo:02d}.{y:04d}")
        normalized_str = f"{d:02d}.{mo:02d}.{y:04d}"
        results.append((normalized_str, d, mo, y))
    return results


def parse_name_and_date(text: str, default_name: str = "Ти") -> tuple[str, str, int, int, int]:
    """
    Витягує ім'я та дату ДД.ММ.РРРР із введеного тексту.
    Повертає (name, date_str, day, month, year) або викликає ValueError.
    """
    clean = text.strip()
    dates = extract_dates(clean)
    if not dates:
        raise ValueError("Дату не знайдено. Вкажи дату у форматі ДД.ММ.РРРР (наприклад: 15.08.1998)")

    date_str, day, month, year = dates[0]
    name_cand = re.sub(r"\b\d{1,2}[./\-]\d{1,2}[./\-]\d{4}\b", "", clean)
    name_cand = re.sub(r"\b(і|та|и|and)\b", " ", name_cand, flags=re.IGNORECASE)
    name_cand = re.sub(r"[,/–\-.]+", " ", name_cand).strip()
    name = name_cand if len(name_cand) >= 2 else default_name
    return name[:30], date_str, day, month, year


# --- Вхід у сценарій сумісності (Reply button або Callback) ---
@router.message(F.text.startswith("✨ Сумісність") | F.text.startswith("✨ Совместимость"))
@router.callback_query(F.data == "btn_compatibility")
async def start_compatibility(event: Message or CallbackQuery, state: FSMContext, bot: Bot):
    await state.clear()
    user_id = event.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    db_user = await UserRepository.get_user(user_id)

    # 1. Перевірка балансу
    if not db_user or db_user.total_compat_credits <= 0:
        await UserRepository.record_event(user_id, "paywall_compat_shown")
        u_gender = db_user.gender if db_user else None
        paywall_text = t("paywall_compat", lang, gender=u_gender, price=settings.compat_price)
        kb = get_compat_paywall_keyboard(lang, gender=u_gender)
        if isinstance(event, CallbackQuery):
            if event.message:
                await event.message.edit_text(text=paywall_text, reply_markup=kb, parse_mode="HTML")
            await event.answer()
        else:
            await event.answer(text=paywall_text, reply_markup=kb, parse_mode="HTML")
        return

    # Формуємо бейдж вітального або придбаного кредиту
    trial_badge = ""
    if db_user and db_user.free_compat_credits > 0:
        trial_badge = (
            "🎁 <i>Доступна 1 безкоштовна спроба на вибір (Сумісність або Таро)</i>\n\n"
            if lang == "uk" else
            "🎁 <i>Доступна 1 бесплатная попытка на выбор (Совместимость или Таро)</i>\n\n"
        )
    elif db_user and db_user.paid_compat_credits > 0:
        trial_badge = (
            f"⭐ <i>Доступно перевірок на балансі: {db_user.paid_compat_credits}</i>\n\n"
            if lang == "uk" else
            f"⭐ <i>Доступно проверок на балансе: {db_user.paid_compat_credits}</i>\n\n"
        )

    # 2. Якщо дата збережена в базі
    if db_user and db_user.birth_date:
        saved_date = db_user.birth_date
        btn_saved = t("btn_use_saved", lang, date=saved_date)
        btn_new = t("btn_enter_new", lang)
        menu_btn = t("btn_back", lang)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=btn_saved, callback_data=f"compat_use_saved:{saved_date}")],
                [InlineKeyboardButton(text=btn_new, callback_data="compat_enter_new")],
                [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
            ]
        )
        saved_text = f"{trial_badge}{t('compat_saved_date', lang, date=saved_date)}"
        if isinstance(event, CallbackQuery):
            if event.message:
                await event.message.edit_text(text=saved_text, reply_markup=kb, parse_mode="HTML")
            await event.answer()
        else:
            await event.answer(text=saved_text, reply_markup=kb, parse_mode="HTML")
        return

    # 3. Якщо дати немає — запитуємо
    await state.set_state(CompatStates.waiting_user_data)
    prompt_text = f"{trial_badge}{t('compat_intro', lang)}"
    kb = get_cancel_keyboard(lang)

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.edit_text(text=prompt_text, reply_markup=kb, parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text=prompt_text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("compat_use_saved:"))
async def handle_use_saved_date(callback: CallbackQuery, state: FSMContext):
    date_str = callback.data.split(":", 1)[1]
    parsed = datetime.strptime(date_str, "%d.%m.%Y")
    u_name = callback.from_user.first_name or "Ти"
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)

    await state.update_data(
        user_name=u_name,
        user_birth=date_str,
        user_day=parsed.day,
        user_month=parsed.month,
        user_year=parsed.year,
        lang=lang
    )
    await state.set_state(CompatStates.waiting_partner_data)

    partner_prompt = t("compat_partner_prompt", lang)
    if callback.message:
        await callback.message.edit_text(
            text=f"✓ <b>{u_name} ({date_str})</b>\n\n{partner_prompt}",
            reply_markup=get_cancel_keyboard(lang),
            parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data == "compat_enter_new")
async def handle_enter_new_date(callback: CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    await state.set_state(CompatStates.waiting_user_data)
    prompt_text = t("compat_intro", lang)
    if callback.message:
        await callback.message.edit_text(
            text=prompt_text,
            reply_markup=get_cancel_keyboard(lang),
            parse_mode="HTML"
        )
    await callback.answer()


@router.message(CompatStates.waiting_user_data, F.text)
async def process_user_data(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    text = (message.text or "").strip()
    def_name = message.from_user.first_name or "Ти"

    try:
        dates = extract_dates(text)
    except ValueError as ve:
        err_hint = (
            f"⚠️ <b>{ve}</b>\nПеревір день, місяць та рік (наприклад: <code>15.08.1998</code>)."
            if lang == "uk" else
            f"⚠️ <b>{ve}</b>\nПроверь день, месяц и год (например: <code>15.08.1998</code>)."
        )
        await message.answer(err_hint, parse_mode="HTML")
        return

    if not dates:
        hint = (
            "Будь ласка, вкажи дату у форматі ДД.ММ.РРРР (наприклад: <code>15.08.1998</code> або обидві дати: <code>15.08.1998 03.11.1996</code>)."
            if lang == "uk" else
            "Пожалуйста, укажи дату в формате ДД.ММ.ГГГГ (например: <code>15.08.1998</code> или обе даты: <code>15.08.1998 03.11.1996</code>)."
        )
        await message.answer(hint, parse_mode="HTML")
        return

    # Якщо користувач ввів відразу 2 дати (наприклад: 12.05.1998 03.11.1996, або через кому, тире, "та", "и")
    if len(dates) >= 2:
        (u_date_str, u_d, u_m, u_y) = dates[0]
        (p_date_str, p_d, p_m, p_y) = dates[1]

        # Очищаємо текст від дат і шукаємо імена
        clean_text = text
        for d_str, _, _, _ in dates[:2]:
            clean_text = re.sub(r"\b" + re.escape(d_str) + r"\b", " ", clean_text)
        clean_text = re.sub(r"\b\d{1,2}[./\-]\d{1,2}[./\-]\d{4}\b", " ", clean_text)

        parts = re.split(r"\s+(?:і|та|и|and)\s+|[,;/\n–\-]+", clean_text)
        parts = [p.strip() for p in parts if len(p.strip()) >= 2]

        u_name = parts[0][:30] if len(parts) >= 1 else def_name
        p_name = parts[1][:30] if len(parts) >= 2 else ("Партнер" if lang == "uk" else "Партнёр")

        await UserRepository.update_birth_date(user_id, u_date_str)
        await state.update_data(
            user_name=u_name,
            user_birth=u_date_str,
            user_day=u_d,
            user_month=u_m,
            user_year=u_y,
            partner_name=p_name,
            partner_birth=p_date_str,
            partner_day=p_d,
            partner_month=p_m,
            partner_year=p_y,
            lang=lang
        )
        await state.set_state(CompatStates.waiting_sphere)

        choose_sphere_text = (
            f"✓ <b>{u_name} ({u_date_str})</b> + <b>{p_name} ({p_date_str})</b>\n\n"
            + t("compat_choose_focus", lang)
        )
        await message.answer(
            text=choose_sphere_text,
            reply_markup=get_compat_spheres_keyboard(lang),
            parse_mode="HTML"
        )
        return

    # Якщо користувач ввів 1 дату
    (date_str, day, month, year) = dates[0]
    name_cand = re.sub(r"\b\d{1,2}[./\-]\d{1,2}[./\-]\d{4}\b", "", text)
    name_cand = re.sub(r"[,/–\-.]+", " ", name_cand).strip()
    name = name_cand if len(name_cand) >= 2 else def_name

    await UserRepository.update_birth_date(user_id, date_str)
    await state.update_data(
        user_name=name,
        user_birth=date_str,
        user_day=day,
        user_month=month,
        user_year=year,
        lang=lang
    )
    await state.set_state(CompatStates.waiting_partner_data)

    partner_prompt = t("compat_partner_prompt", lang)
    await message.answer(
        text=f"✓ <b>{name} ({date_str})</b>\n\n{partner_prompt}",
        reply_markup=get_cancel_keyboard(lang),
        parse_mode="HTML"
    )


@router.message(CompatStates.waiting_partner_data, F.text)
async def process_partner_data(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    text = (message.text or "").strip()
    def_p_name = "Партнер" if lang == "uk" else "Партнёр"

    try:
        dates = extract_dates(text)
    except ValueError as ve:
        err_hint = (
            f"⚠️ <b>{ve}</b>\nПеревір день, місяць та рік (наприклад: <code>05.11.1996</code>)."
            if lang == "uk" else
            f"⚠️ <b>{ve}</b>\nПроверь день, месяц и год (например: <code>05.11.1996</code>)."
        )
        await message.answer(err_hint, parse_mode="HTML")
        return

    if not dates:
        hint = (
            "Вкажи дату партнера у форматі ДД.ММ.РРРР (наприклад: <code>Максим 05.11.1996</code> або <code>05/11/1996</code>)."
            if lang == "uk" else
            "Укажи дату партнера в формате ДД.ММ.ГГГГ (например: <code>Максим 05.11.1996</code> или <code>05/11/1996</code>)."
        )
        await message.answer(hint, parse_mode="HTML")
        return

    p_date_str, p_day, p_month, p_year = dates[0]
    p_name_cand = re.sub(r"\b\d{1,2}[./\-]\d{1,2}[./\-]\d{4}\b", "", text)
    p_name_cand = re.sub(r"[,/–\-.]+", " ", p_name_cand).strip()
    p_name = p_name_cand if len(p_name_cand) >= 2 else def_p_name

    # Зберігаємо дані партнера та переводимо користувача до вибору сфери
    await state.update_data(
        partner_name=p_name,
        partner_birth=p_date_str,
        partner_day=p_day,
        partner_month=p_month,
        partner_year=p_year
    )
    await state.set_state(CompatStates.waiting_sphere)

    # Вибір сфери сумісності inline-кнопками (1 клік)
    choose_sphere_text = t("compat_choose_focus", lang)
    await message.answer(
        text=choose_sphere_text,
        reply_markup=get_compat_spheres_keyboard(lang),
        parse_mode="HTML"
    )


# --- Обробка вибору сфери сумісності та запуск розрахунку ---
@router.callback_query(F.data.startswith("compat_sphere:"))
async def handle_sphere_choice(callback: CallbackQuery, state: FSMContext, bot: Bot):
    user_id = callback.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    sphere = callback.data.split(":")[1]

    # Перевірка кредитів
    db_user = await UserRepository.get_user(user_id)
    if not db_user or db_user.total_compat_credits <= 0:
        await UserRepository.record_event(user_id, "paywall_compat_shown")
        u_gender = db_user.gender if db_user else None
        paywall_text = t("paywall_compat", lang, gender=u_gender, price=settings.compat_price)
        if callback.message:
            await callback.message.edit_text(text=paywall_text, reply_markup=get_compat_paywall_keyboard(lang, gender=u_gender), parse_mode="HTML")
        await callback.answer()
        await state.clear()
        return

    if not UserLockManager.acquire(user_id):
        wait_text = "Зачекай секунду, розрахунок уже триває..." if lang == "uk" else "Подожди секунду, расчет уже выполняется..."
        await callback.answer(wait_text, show_alert=True)
        return

    data = await state.get_data()
    u_name = data.get("user_name", "Ти")
    u_date_str = data.get("user_birth", "")
    u_day = data.get("user_day", 1)

    p_name = data.get("partner_name", "Партнер")
    p_date_str = data.get("partner_birth", "")
    p_day = data.get("partner_day", 1)

    # Видаляємо повідомлення вибору сфери
    if callback.message:
        try:
            await callback.message.delete()
        except Exception:
            pass

    status_msg = None
    try:
        # 1. Надсилаємо TYPING і коротке тимчасове статус-повідомлення
        await bot.send_chat_action(chat_id=user_id, action=ChatAction.TYPING)
        status_msg = await bot.send_message(
            chat_id=user_id,
            text=t("status_calculating", lang),
            parse_mode="HTML"
        )

        # 2. Детермінована математика Арканів
        u_base_num = calculate_base_arcana(u_day)
        p_base_num = calculate_base_arcana(p_day)
        pair_num = calculate_compatibility_arcana(u_base_num, p_base_num)

        u_arc_name = MAJOR_ARCANA_NAMES.get(u_base_num, {}).get(lang, f"Аркан {u_base_num}")
        p_arc_name = MAJOR_ARCANA_NAMES.get(p_base_num, {}).get(lang, f"Аркан {p_base_num}")
        pair_arc_name = MAJOR_ARCANA_NAMES.get(pair_num, {}).get(lang, f"Аркан {pair_num}")

        # 3. Виклик LLM із передачею сфери, мови та статі користувача
        db_u = await UserRepository.get_user(user_id)
        u_gender = db_u.gender if db_u else None
        analysis = await llm_service.generate_compatibility(
            user_name=u_name,
            user_birth=u_date_str,
            user_arcana_name=f"{u_base_num}. {u_arc_name}",
            partner_name=p_name,
            partner_birth=p_date_str,
            partner_arcana_name=f"{p_base_num}. {p_arc_name}",
            pair_arcana_name=f"{pair_num}. {pair_arc_name}",
            user_id=user_id,
            sphere=sphere,
            lang=lang,
            gender=u_gender
        )

        # 4. Списуємо 1 кредит після успішної генерації
        await UserRepository.deduct_compat_credit(user_id)
        await UserRepository.record_event(user_id, "compat_completed", f"{u_base_num}+{p_base_num}={pair_num}:{sphere}")

        s_meta = COMPAT_SPHERES.get(sphere, COMPAT_SPHERES["romance"])
        sphere_header = s_meta["card_header"].get(lang, s_meta["card_header"]["uk"])

        title_line = f"✨ <b>{sphere_header}</b>\n\n"
        pair_info = (
            f"✦ {u_name} ({u_date_str}) — <b>{u_base_num}. {u_arc_name}</b>\n"
            f"✦ {p_name} ({p_date_str}) — <b>{p_base_num}. {p_arc_name}</b>\n"
            f"✦ Аркан союзу: <b>{pair_num}. {pair_arc_name}</b>\n\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
        )
        full_response = f"{title_line}{pair_info}{analysis}\n\n━━━━━━━━━━━━━━━━━━━"

        # Зберігаємо в історію
        await UserRepository.add_reading_history(
            user_id=user_id,
            reading_type="compat",
            title=f"Сумісність: {u_name} & {p_name} ({sphere})",
            content=full_response
        )

        # 5. Видаляємо статус-повідомлення
        if status_msg:
            try:
                await status_msg.delete()
                status_msg = None
            except Exception:
                pass

        # 6. Відправляємо зображення із картою союзу (Pillow в окремому потоці)
        if not settings.DISABLE_IMAGES:
            try:
                photo_bytes = await asyncio.to_thread(
                    render_compatibility,
                    name1=u_name,
                    name2=p_name,
                    date1=u_date_str,
                    date2=p_date_str,
                    result_num=pair_num,
                    result_name=pair_arc_name,
                    sphere=sphere,
                    lang=lang,
                    arc1_num=u_base_num,
                    arc2_num=p_base_num
                )
                photo_file = BufferedInputFile(photo_bytes, filename="compatibility.jpg")
                caption_txt = f"✦ {u_name} & {p_name} • Аркан союзу: {pair_num}. {pair_arc_name}"
                await bot.send_photo(chat_id=user_id, photo=photo_file, caption=caption_txt)
            except Exception as ie:
                logger.error(f"Помилка рендеру зображення сумісності: {ie}", exc_info=True)

        # 7. Текст аналізу з кнопкою перевірки іншої пари
        another_btn = "✨ Перевірити іншу пару" if lang == "uk" else "✨ Проверить другую пару"
        menu_btn = t("btn_back", lang)
        result_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=another_btn, callback_data="btn_compatibility")],
                [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
            ]
        )

        try:
            await bot.send_message(
                chat_id=user_id,
                text=full_response,
                reply_markup=result_kb,
                parse_mode="HTML"
            )
        except TelegramBadRequest as te:
            logger.warning(f"HTML error in compat: {te}. Sending plain text.")
            plain_text = re.sub(r"<[^>]+>", "", full_response)
            await bot.send_message(
                chat_id=user_id,
                text=plain_text,
                reply_markup=result_kb,
                parse_mode=None
            )

        await state.clear()

    except Exception as e:
        logger.error(f"Помилка аналізу сумісності: {e}", exc_info=True)
        if status_msg:
            try:
                await status_msg.delete()
            except Exception:
                pass
        fail_msg = t("llm_overload", lang)
        await bot.send_message(chat_id=user_id, text=fail_msg, reply_markup=get_main_reply_keyboard(lang), parse_mode="HTML")
        await state.clear()
    finally:
        UserLockManager.release(user_id)
