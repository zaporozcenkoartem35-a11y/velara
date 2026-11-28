"""
keyboards/menu.py
Головне постійне нижнє меню (ReplyKeyboardMarkup) та контекстні клавіатури.
Підтримує мови: 'uk' (українська) та 'ru' (російська).
"""

from aiogram.types import (
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton
)
from locales import t, COMPAT_SPHERES


def get_main_reply_keyboard(lang: str = "uk") -> ReplyKeyboardMarkup:
    """
    Постійне нижнє меню (is_persistent=True, resize_keyboard=True):
    Ряд 1: 🌙 Таро | ✨ Сумісність (✨ Совместимость)
    Ряд 2: ✦ Мій Аркан (✦ Мой Аркан) | 👤 Профіль (👤 Профиль)
    Ряд 3: 🌐 UA / RU
    """
    keyboard = [
        [
            KeyboardButton(text=t("menu_tarot", lang)),
            KeyboardButton(text=t("menu_compat", lang))
        ],
        [
            KeyboardButton(text=t("menu_arcana", lang)),
            KeyboardButton(text=t("menu_profile", lang))
        ],
        [
            KeyboardButton(text=t("menu_lang", lang))
        ]
    ]
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        is_persistent=True
    )


def get_compat_spheres_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    """
    Вибір 5 сфер аналізу сумісності (в 1 клік):
    - ❤️ Стосунки / Романтика
    - 🔥 Секс і хімія
    - 🤝 Дружба
    - 💼 Робота / Бізнес
    - 💔 Колишні / Повернення
    """
    buttons = []
    for sphere_key in ["romance", "sex", "friendship", "business", "ex"]:
        sphere_data = COMPAT_SPHERES[sphere_key]
        btn_label = sphere_data["btn"].get(lang, sphere_data["btn"]["uk"])
        buttons.append([
            InlineKeyboardButton(text=btn_label, callback_data=f"compat_sphere:{sphere_key}")
        ])

    buttons.append([
        InlineKeyboardButton(text=t("btn_cancel", lang), callback_data="back_to_menu")
    ])

    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_cancel_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("btn_cancel", lang), callback_data="back_to_menu")]
        ]
    )


def get_profile_keyboard(referral_link: str, lang: str = "uk") -> InlineKeyboardMarkup:
    share_promo = t("share_text", lang)
    share_url = f"https://t.me/share/url?url={referral_link}&text={share_promo}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=t("btn_share", lang), url=share_url)
            ],
            [
                InlineKeyboardButton(text=t("btn_history", lang), callback_data="btn_history")
            ],
            [
                InlineKeyboardButton(text=t("btn_back", lang), callback_data="back_to_menu")
            ]
        ]
    )


def get_main_menu_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    """Сумісність зі старими інлайн-кнопками навігації."""
    keyboard = [
        [
            InlineKeyboardButton(text=t("menu_tarot", lang), callback_data="btn_tarot")
        ],
        [
            InlineKeyboardButton(text=t("menu_compat", lang), callback_data="btn_compatibility"),
            InlineKeyboardButton(text=t("menu_arcana", lang), callback_data="btn_my_arcana")
        ],
        [
            InlineKeyboardButton(text=t("menu_profile", lang), callback_data="btn_profile")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)
