"""
handlers/tarot.py
Повний сценарій 3-карткового розкладу Таро.
Підтримує постійне нижнє меню, миттєвий state.clear(), мультиязичність (UK / RU),
швидкий статус-повідомлення (видаляється після відповіді) та реальні карти Райдера–Уейта.
"""

import re
import asyncio
import logging
from aiogram import Router, Bot, F
from aiogram.types import Message, CallbackQuery, BufferedInputFile
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest

from database.repository import UserRepository
from services.tarot_deck import deck
from services.llm import llm_service, LLMServiceError
from services.image_renderer import render_tarot_spread
from middlewares.throttling import UserLockManager
from keyboards.menu import get_cancel_keyboard, get_main_reply_keyboard
from keyboards.tarot_kb import (
    get_interactive_card_grid,
    get_tarot_paywall_keyboard,
    get_after_tarot_keyboard
)
from locales import t
from config import settings

logger = logging.getLogger("handlers.tarot")
router = Router(name="tarot_router")


class TarotStates(StatesGroup):
    waiting_situation = State()
    selecting_cards = State()


# --- Вхід у сценарій Таро (Reply button або Callback) ---
@router.message(F.text.startswith("🌙 Таро") | F.text.in_(["🌙 Розклад Таро", "🌙 Расклад Таро"]))
@router.callback_query(F.data == "btn_tarot")
async def start_tarot_flow(event: Message or CallbackQuery, state: FSMContext, bot: Bot):
    await state.clear()
    user_id = event.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    db_user = await UserRepository.get_user(user_id)

    if not db_user or db_user.total_tarot_credits <= 0:
        await UserRepository.record_event(user_id, "paywall_tarot_shown")
        user_gender = db_user.gender if db_user else None
        paywall_text = t("paywall_tarot", lang, gender=user_gender)
        kb = get_tarot_paywall_keyboard(lang, gender=user_gender)
        if isinstance(event, CallbackQuery):
            if event.message:
                await event.message.edit_text(text=paywall_text, reply_markup=kb, parse_mode="HTML")
            await event.answer()
        else:
            await event.answer(text=paywall_text, reply_markup=kb, parse_mode="HTML")
        return

    await state.set_state(TarotStates.waiting_situation)
    prompt_text = t("tarot_prompt", lang)
    if db_user and db_user.free_tarot_credits > 0:
        badge = (
            "🎁 <i>Доступна 1 безкоштовна спроба на вибір (Таро або Сумісність)</i>\n\n"
            if lang == "uk" else
            "🎁 <i>Доступна 1 бесплатная попытка на выбор (Таро или Совместимость)</i>\n\n"
        )
        prompt_text = f"{badge}{prompt_text}"
    elif db_user and db_user.paid_tarot_credits > 0:
        badge = (
            f"⭐ <i>Доступно розкладів на балансі: {db_user.paid_tarot_credits}</i>\n\n"
            if lang == "uk" else
            f"⭐ <i>Доступно раскладов на балансе: {db_user.paid_tarot_credits}</i>\n\n"
        )
        prompt_text = f"{badge}{prompt_text}"

    kb = get_cancel_keyboard(lang)

    if isinstance(event, CallbackQuery):
        if event.message:
            await event.message.edit_text(text=prompt_text, reply_markup=kb, parse_mode="HTML")
        await event.answer()
    else:
        await event.answer(text=prompt_text, reply_markup=kb, parse_mode="HTML")


@router.message(TarotStates.waiting_situation, ~F.text)
async def process_situation_non_text(message: Message):
    lang = await UserRepository.get_user_language(message.from_user.id)
    hint = "Напиши, будь ласка, текстом — так я зможу точно розібрати твій запит 🌙" if lang == "uk" else "Напиши, пожалуйста, текстом — так я смогу точно разобрать твой запрос 🌙"
    await message.answer(hint)


@router.message(TarotStates.waiting_situation, F.text)
async def process_situation(message: Message, state: FSMContext):
    user_id = message.from_user.id
    lang = await UserRepository.get_user_language(user_id)
    text = (message.text or "").strip()

    if text.startswith("/"):
        hint = "Будь ласка, напиши своє питання звичайним текстом або натисни «Скасувати»." if lang == "uk" else "Пожалуйста, напиши свой вопрос обычным текстом или нажми «Отмена»."
        await message.answer(hint)
        return

    if len(text) < 5:
        await message.answer(t("tarot_too_short", lang))
        return

    if len(text) > 500:
        await message.answer(t("tarot_too_long", lang))
        return

    await state.update_data(situation=text, selected_cards=[], lang=lang)
    await state.set_state(TarotStates.selecting_cards)

    grid_text = t("tarot_choose_cards", lang)
    await message.answer(
        text=grid_text,
        reply_markup=get_interactive_card_grid([], lang=lang),
        parse_mode="HTML"
    )


@router.callback_query(F.data.startswith("card_pick:"))
async def process_card_pick(callback: CallbackQuery, state: FSMContext, bot: Bot):
    parts = callback.data.split(":")
    if len(parts) >= 3 and parts[1] == "ignore":
        await callback.answer("Ця карта вже обрана. Вибери іншу.", show_alert=False)
        return

    idx = int(parts[1])
    data = await state.get_data()
    selected = list(data.get("selected_cards", []))
    lang = data.get("lang") or await UserRepository.get_user_language(callback.from_user.id)

    if idx in selected:
        await callback.answer()
        return

    selected.append(idx)
    await state.update_data(selected_cards=selected)

    if len(selected) < 3:
        if callback.message:
            await callback.message.edit_reply_markup(
                reply_markup=get_interactive_card_grid(selected, lang=lang)
            )
        await callback.answer(f"✓ Обрано {len(selected)} з 3" if lang == "uk" else f"✓ Выбрано {len(selected)} из 3")
        return

    # Обрано всі 3 карти — запускаємо розклад
    user_id = callback.from_user.id
    situation = data.get("situation", "Аналіз ситуації")

    if not UserLockManager.acquire(user_id):
        wait_text = "Зачекай секунду, розклад уже створюється..." if lang == "uk" else "Подожди секунду, расклад уже создается..."
        await callback.answer(wait_text, show_alert=True)
        return

    await callback.answer("✓ Всі 3 карти обрано!" if lang == "uk" else "✓ Все 3 карты выбраны!")

    status_msg = None
    try:
        # Видаляємо повідомлення із сіткою закритих карт щоб не засмічувати чат
        if callback.message:
            try:
                await callback.message.delete()
            except Exception:
                pass

        # 1. Надсилаємо TYPING і коротке тимчасове статус-повідомлення
        await bot.send_chat_action(chat_id=user_id, action=ChatAction.TYPING)
        status_msg = await bot.send_message(
            chat_id=user_id,
            text=t("status_shuffling", lang),
            parse_mode="HTML"
        )

        # 2. Тягнемо 3 карти із колоди Райдера–Уейта
        drawn_cards = deck.draw_spread(count=3, allow_reversed=True)
        c1, c2, c3 = drawn_cards[0], drawn_cards[1], drawn_cards[2]

        # 3. Викликаємо LLM без води та слопу з урахуванням статі користувача
        db_u = await UserRepository.get_user(user_id)
        u_gender = db_u.gender if db_u else None
        reading = await llm_service.generate_tarot_reading(situation, drawn_cards, user_id=user_id, lang=lang, gender=u_gender)

        # 4. Списуємо кредит після успішної генерації
        await UserRepository.deduct_tarot_credit(user_id)
        await UserRepository.record_event(user_id, "tarot_completed", f"{c1.id},{c2.id},{c3.id}")

        c1_name = c1.get_name(lang)
        c2_name = c2.get_name(lang)
        c3_name = c3.get_name(lang)

        card_title = "🌙 <b>Твій розклад Таро</b>\n\n" if lang == "uk" else "🌙 <b>Твой расклад Таро</b>\n\n"
        cards_header = "✦ <b>Випали карти:</b>\n" if lang == "uk" else "✦ <b>Выпали карты:</b>\n"
        c1_pos = " (перевернута)" if c1.is_reversed and lang == "uk" else (" (перевёрнутая)" if c1.is_reversed else "")
        c2_pos = " (перевернута)" if c2.is_reversed and lang == "uk" else (" (перевёрнутая)" if c2.is_reversed else "")
        c3_pos = " (перевернута)" if c3.is_reversed and lang == "uk" else (" (перевёрнутая)" if c3.is_reversed else "")

        result_header = (
            f"{card_title}{cards_header}"
            f"1. <b>{c1_name}{c1_pos}</b> — <i>{c1.position_title}</i>\n"
            f"2. <b>{c2_name}{c2_pos}</b> — <i>{c2.position_title}</i>\n"
            f"3. <b>{c3_name}{c3_pos}</b> — <i>{c3.position_title}</i>\n\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
        )
        final_text = f"{result_header}{reading}\n\n━━━━━━━━━━━━━━━━━━━"

        # Зберігаємо в історію розкладів
        await UserRepository.add_reading_history(
            user_id=user_id,
            reading_type="tarot",
            title=f"Розклад: {c1_name}, {c2_name}, {c3_name}",
            content=final_text
        )

        # 5. Видаляємо статус-повідомлення одразу перед відправкою результату
        if status_msg:
            try:
                await status_msg.delete()
                status_msg = None
            except Exception:
                pass

        # 6. Відправляємо фото справжніх карт (Pillow в окремому потоці)
        if not settings.DISABLE_IMAGES:
            try:
                photo_bytes = await asyncio.to_thread(render_tarot_spread, drawn_cards, lang=lang)
                photo_file = BufferedInputFile(photo_bytes, filename="spread.jpg")
                caption_text = f"✦ {c1_name} • {c2_name} • {c3_name}"
                await bot.send_photo(chat_id=user_id, photo=photo_file, caption=caption_text)
            except Exception as ie:
                logger.error(f"Помилка рендеру зображення Таро: {ie}", exc_info=True)

        # 7. Текст тлумачення з інлайн-кнопками після розкладу
        try:
            await bot.send_message(
                chat_id=user_id,
                text=final_text,
                reply_markup=get_after_tarot_keyboard(lang),
                parse_mode="HTML"
            )
        except TelegramBadRequest as te:
            logger.warning(f"TelegramBadRequest у таро: {te}. Відправка звичайного тексту.")
            plain_text = re.sub(r"<[^>]+>", "", final_text)
            await bot.send_message(
                chat_id=user_id,
                text=plain_text,
                reply_markup=get_after_tarot_keyboard(lang),
                parse_mode=None
            )

        await state.clear()

    except Exception as e:
        logger.error(f"Помилка створення розкладу Таро: {e}", exc_info=True)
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
