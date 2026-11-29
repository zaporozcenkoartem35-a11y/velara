"""
keyboards/tarot_kb.py
Інтерактивні клавіатури вибору карт та пейволів із підтримкою локалізації.
"""

from typing import List, Optional
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from config import settings
from locales import t


def get_interactive_card_grid(selected_indices: List[int], lang: str = "uk") -> InlineKeyboardMarkup:
    """
    Сітка з 6 закритих карт [ ✦ ].
    Обрані карти позначаються як ✓.
    """
    buttons = []
    for row in range(2):
        row_buttons = []
        for col in range(3):
            idx = row * 3 + col
            if idx in selected_indices:
                text = "✓"
                cb = f"card_pick:ignore:{idx}"
            else:
                text = "[ ✦ ]"
                cb = f"card_pick:{idx}"
            row_buttons.append(InlineKeyboardButton(text=text, callback_data=cb))
        buttons.append(row_buttons)

    cancel_btn = t("btn_cancel", lang)
    buttons.append([InlineKeyboardButton(text=cancel_btn, callback_data="back_to_menu")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_tarot_paywall_keyboard(lang: str = "uk", gender: Optional[str] = None) -> InlineKeyboardMarkup:
    unit_1 = "Star" if settings.tarot_price_1 == 1 else "Stars"
    unit_3 = "Star" if settings.tarot_price_3 == 1 else "Stars"
    stars_1 = f"⭐ 1 розклад — {settings.tarot_price_1} {unit_1}" if lang == "uk" else f"⭐ 1 расклад — {settings.tarot_price_1} {unit_1}"
    stars_3 = f"⭐ 3 розклади — {settings.tarot_price_3} {unit_3}" if lang == "uk" else f"⭐ 3 расклада — {settings.tarot_price_3} {unit_3}"
    if lang == "uk":
        invite_btn = "🎁 Отримати безкоштовно за друга" if gender == "male" else "🎁 Отримати безкоштовно за подругу"
    else:
        invite_btn = "🎁 Получить бесплатно за друга" if gender == "male" else "🎁 Получить бесплатно за подругу"
    menu_btn = t("btn_back", lang)

    keyboard = [
        [InlineKeyboardButton(text=stars_1, callback_data="buy_stars:tarot_1")],
        [InlineKeyboardButton(text=stars_3, callback_data="buy_stars:tarot_3")],
        [InlineKeyboardButton(text=invite_btn, callback_data="btn_profile")],
        [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_compat_paywall_keyboard(lang: str = "uk", gender: Optional[str] = None) -> InlineKeyboardMarkup:
    unit_c = "Star" if settings.compat_price == 1 else "Stars"
    stars_btn = f"⭐ Перевірка сумісності — {settings.compat_price} {unit_c}" if lang == "uk" else f"⭐ Проверка совместимости — {settings.compat_price} {unit_c}"
    if lang == "uk":
        invite_btn = "🎁 Запросити друга (+1 перевірка)" if gender == "male" else "🎁 Запросити подругу (+1 перевірка)"
    else:
        invite_btn = "🎁 Пригласить друга (+1 проверка)" if gender == "male" else "🎁 Пригласить подругу (+1 проверка)"
    menu_btn = t("btn_back", lang)

    keyboard = [
        [InlineKeyboardButton(text=stars_btn, callback_data="buy_stars:compat_1")],
        [InlineKeyboardButton(text=invite_btn, callback_data="btn_profile")],
        [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_after_tarot_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    more_btn = "🌙 Зробити ще один розклад" if lang == "uk" else "🌙 Сделать еще один расклад"
    menu_btn = t("btn_back", lang)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=more_btn, callback_data="btn_tarot")],
            [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
        ]
    )


def get_arcana_paywall_keyboard(lang: str = "uk", gender: Optional[str] = None) -> InlineKeyboardMarkup:
    unit_a = "Star" if settings.arcana_love_price == 1 else "Stars"
    stars_btn = f"⭐ Розрахувати Аркан — {settings.arcana_love_price} {unit_a}" if lang == "uk" else f"⭐ Рассчитать Аркан — {settings.arcana_love_price} {unit_a}"
    if lang == "uk":
        invite_btn = "🎁 Запросити друга (+1 бонус)" if gender == "male" else "🎁 Запросити подругу (+1 бонус)"
    else:
        invite_btn = "🎁 Пригласить друга (+1 бонус)" if gender == "male" else "🎁 Пригласить подругу (+1 бонус)"
    menu_btn = t("btn_back", lang)

    keyboard = [
        [InlineKeyboardButton(text=stars_btn, callback_data="buy_stars:arcana_love")],
        [InlineKeyboardButton(text=invite_btn, callback_data="btn_profile")],
        [InlineKeyboardButton(text=menu_btn, callback_data="back_to_menu")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
