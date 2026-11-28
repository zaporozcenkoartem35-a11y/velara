import asyncio
import logging
from aiogram import Bot
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramForbiddenError, TelegramBadRequest
from database.repository import UserRepository
from config import settings

logger = logging.getLogger("services.retention")


async def run_retention_cycle(bot: Bot) -> None:
    """
    Один цикл пошуку та м'якого дожиму користувачів:
    - зареєструвалися 2-24 години тому;
    - мають free_tarot_credits >= 1;
    - жодного завершеного розкладу Таро;
    - nudge_sent = 0.
    """
    users = await UserRepository.get_users_for_nudge()
    if not users:
        return

    logger.info(f"Знайдено {len(users)} користувачів для м'якого дожиму.")
    for u in users:
        uid = u["user_id"]
        u_lang = u.get("lang", "uk") if isinstance(u, dict) else "uk"
        tarot_btn_txt = "🌙 Зробити розклад Таро" if u_lang == "uk" else "🌙 Сделать расклад Таро"
        menu_btn_txt = "« До меню" if u_lang == "uk" else "« В меню"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=tarot_btn_txt, callback_data="btn_tarot")],
                [InlineKeyboardButton(text=menu_btn_txt, callback_data="back_to_menu")]
            ]
        )
        nudge_text = (
            "🌙 <b>Твій перший безкоштовний розклад усе ще чекає</b>\n\n"
            "Якщо є ситуація, яка не дає спокою чи потребує ясності — "
            "можемо розібрати її прямо зараз без зайвої метушні."
            if u_lang == "uk" else
            "🌙 <b>Твой первый бесплатный расклад все еще ждет</b>\n\n"
            "Если есть ситуация, которая не дает покоя или требует ясности — "
            "можем разобрать её прямо сейчас без лишней суеты."
        )

        try:
            await bot.send_message(
                chat_id=uid,
                text=nudge_text,
                reply_markup=kb,
                parse_mode="HTML"
            )
            await UserRepository.mark_nudge_sent(uid)
            await asyncio.sleep(0.05)  # Захист від перевищення лімітів Telegram API
        except TelegramForbiddenError:
            logger.info(f"Користувач {uid} заблокував бота. Позначаємо як is_blocked=1.")
            await UserRepository.mark_user_blocked(uid)
        except Exception as e:
            logger.warning(f"Не вдалося надіслати дожим користувачеві {uid}: {e}")
            await UserRepository.mark_nudge_sent(uid)


async def run_paywall_recovery_cycle(bot: Bot) -> None:
    """
    Дожим користувачів, які бачили пейволл 45-90 хвилин тому та не оплатили.
    Відправляє персональну акційну пропозицію (зі знижкою) суворо 1 раз.
    """
    users = await UserRepository.get_users_for_paywall_recovery()
    if not users:
        return

    logger.info(f"Знайдено {len(users)} користувачів для дожиму з кинутих пейволів.")
    price = settings.tarot_price_discount

    for u in users:
        uid = u["user_id"]
        u_lang = u.get("lang", "uk") if isinstance(u, dict) else "uk"
        u_gender = u.get("gender") if isinstance(u, dict) else None

        offer_btn_txt = f"⭐ Отримати розклад за {price} Stars" if u_lang == "uk" else f"⭐ Получить расклад за {price} Stars"
        menu_btn_txt = "« До меню" if u_lang == "uk" else "« В меню"
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=offer_btn_txt, callback_data="buy_stars:tarot_discount")],
                [InlineKeyboardButton(text=menu_btn_txt, callback_data="back_to_menu")]
            ]
        )

        if u_lang == "uk":
            stopped_word = "зупинився" if u_gender == "male" else "зупинилася"
            nudge_text = (
                f"✨ <b>Ти {stopped_word} за крок до ясності</b>\n\n"
                "Бачу, що твій розклад або аналіз ситуації залишився незавершеним. "
                f"Дарую тобі разову знижку: <b>1 повний розклад за {price} ⭐</b> "
                f"(замість {settings.tarot_price_1} ⭐).\n\n"
                "Отримай відповідь на свою ситуацію просто зараз без зайвих сумнівів."
            )
        else:
            stopped_word = "остановился" if u_gender == "male" else "остановилась"
            nudge_text = (
                f"✨ <b>Ты {stopped_word} в шаге от ясности</b>\n\n"
                "Вижу, что твой расклад или анализ ситуации остался незавершённым. "
                f"Дарю тебе разовую скидку: <b>1 полный расклад за {price} ⭐</b> "
                f"(вместо {settings.tarot_price_1} ⭐).\n\n"
                "Получи ответ на свою ситуацию прямо сейчас без лишних сомнений."
            )

        try:
            await bot.send_message(
                chat_id=uid,
                text=nudge_text,
                reply_markup=kb,
                parse_mode="HTML"
            )
            await UserRepository.record_event(uid, "paywall_nudge_sent")
            await asyncio.sleep(0.05)
        except TelegramForbiddenError:
            logger.info(f"Користувач {uid} заблокував бота. Позначаємо як is_blocked=1.")
            await UserRepository.mark_user_blocked(uid)
            await UserRepository.record_event(uid, "paywall_nudge_sent")
        except Exception as e:
            logger.warning(f"Не вдалося надіслати дожим пейволу користувачеві {uid}: {e}")
            await UserRepository.record_event(uid, "paywall_nudge_sent")


async def start_retention_worker(bot: Bot) -> None:
    """
    Фоновий процес ретеншну (перевірка раз на 10 хвилин).
    """
    logger.info("Фоновий воркер ретеншну (дожиму) успішно активовано.")
    while True:
        try:
            await run_retention_cycle(bot)
            await run_paywall_recovery_cycle(bot)
        except Exception as e:
            logger.error(f"Помилка під час циклу ретеншну: {e}", exc_info=True)
        await asyncio.sleep(600)  # 10 хвилин
