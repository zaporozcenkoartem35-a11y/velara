from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from config import settings
from locales import t


def get_arcana_upsell_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    """
    Клавіатура апселу для любовного сценарію Арканів.
    Ціна динамічно підтягується з settings.arcana_love_price.
    """
    unlock_btn = (
        f"🔒 Розкрити любовний сценарій ({settings.arcana_love_price} ⭐)"
        if lang == "uk"
        else f"🔒 Раскрыть любовный сценарий ({settings.arcana_love_price} ⭐)"
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=unlock_btn,
                    callback_data="buy_stars:arcana_love"
                )
            ],
            [
                InlineKeyboardButton(text=t("btn_back", lang), callback_data="back_to_menu")
            ]
        ]
    )
