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


def get_main_reply_keyboard(lang: str = "uk", has_free_trial: bool = False) -> ReplyKeyboardMarkup:
    """
    Постійне нижнє меню (is_persistent=True, resize_keyboard=True):
    Ряд 1: 🌙 Таро | ✨ Сумісність (з пометкою 🎁 якщо доступна безкоштовна спроба)
    Ряд 2: ✦ Мій Аркан (✦ Мой Аркан) | 👤 Профіль (👤 Профиль)
    Ряд 3: 🌐 UA / RU
    """
    tarot_txt = f"{t('menu_tarot', lang)} 🎁" if has_free_trial else t("menu_tarot", lang)
    compat_txt = f"{t('menu_compat', lang)} 🎁" if has_free_trial else t("menu_compat", lang)
    arcana_txt = f"{t('menu_arcana', lang)} 🎁" if has_free_trial else t("menu_arcana", lang)

    keyboard = [
        [
            KeyboardButton(text=tarot_txt),
            KeyboardButton(text=compat_txt)
        ],
        [
            KeyboardButton(text=arcana_txt),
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
    gender_btn_text = "👤 Змінити стать" if lang == "uk" else "👤 Изменить пол"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=t("btn_share", lang), url=share_url)
            ],
            [
                InlineKeyboardButton(text=t("btn_history", lang), callback_data="btn_history"),
                InlineKeyboardButton(text=gender_btn_text, callback_data="settings_change_gender")
            ],
            [
                InlineKeyboardButton(text=t("btn_back", lang), callback_data="back_to_menu")
            ]
        ]
    )


def get_onboarding_lang_keyboard() -> InlineKeyboardMarkup:
    """Вибір мови для нового користувача."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇺🇦 Українська", callback_data="onboarding_lang:uk"),
                InlineKeyboardButton(text="🇷🇺 Русский", callback_data="onboarding_lang:ru")
            ]
        ]
    )


def get_onboarding_gender_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    """Вибір статі під час онбордингу."""
    f_txt = "👩 Я жінка" if lang == "uk" else "👩 Я женщина"
    m_txt = "👨 Я чоловік" if lang == "uk" else "👨 Я мужчина"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f_txt, callback_data="onboarding_gender:female"),
                InlineKeyboardButton(text=m_txt, callback_data="onboarding_gender:male")
            ]
        ]
    )


def get_change_gender_keyboard(lang: str = "uk") -> InlineKeyboardMarkup:
    """Зміна статі з налаштувань профілю."""
    f_txt = "👩 Я жінка" if lang == "uk" else "👩 Я женщина"
    m_txt = "👨 Я чоловік" if lang == "uk" else "👨 Я мужчина"
    back_txt = "« Назад" if lang == "uk" else "« Назад"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f_txt, callback_data="change_gender:female"),
                InlineKeyboardButton(text=m_txt, callback_data="change_gender:male")
            ],
            [
                InlineKeyboardButton(text=back_txt, callback_data="btn_profile")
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
