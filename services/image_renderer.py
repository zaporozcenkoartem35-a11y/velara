"""
services/image_renderer.py
Модуль візуалізації карток на базі справжньої колоди Райдера–Уейта (1909, Public Domain).
Генерує 3 типи карток у темній естетичній гамі без збереження на диск:
1. Таро (1200x675) — 3 карти в ряд, обертання на 180° для перевернутих, ролі, бейджі
2. Сумісність (1200x675) — плашки партнерів, карта союзу по центру, обрана сфера
3. Мій Аркан (720x1080) — велика вертикальна карта в editorial-стилі

Усі декоративні елементи малюються геометрією (draw.polygon/line) — 0 битих символів (□).
"""

import io
import os
import math
import logging
from typing import List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from locales import t, get_card_name, COMPAT_SPHERES, MAJOR_ARCANA_NAMES
from services.tarot_deck import DrawnCard

logger = logging.getLogger("services.image_renderer")

# Палітра кольорів
BG_COLOR = (17, 17, 20)           # #111114 Глибокий темний фон
BOX_BG = (24, 24, 28)             # #18181C Фон інформаційних блоків
BORDER_GOLD = (200, 169, 106)     # #C8A96A Класичне золото
BORDER_MUTED = (90, 78, 55)       # #5A4E37 Приглушена рамка
TEXT_PRIMARY = (242, 236, 225)    # #F2ECE1 Основний текст
TEXT_SECONDARY = (184, 175, 162)  # #B8AFA2 Вторинний текст
TEXT_MUTED = (120, 114, 104)      # #787268 Підписи та вотермарк
SHADOW_COLOR = (8, 8, 10)         # Тінь карт

REVERSED_BG = (55, 25, 25)        # Фон бейджа перевернутої карти
REVERSED_BORDER = (180, 80, 70)   # Рамка бейджа
REVERSED_TEXT = (235, 140, 130)   # Текст бейджа

UPRIGHT_BG = (25, 35, 28)         # Фон бейджа прямої карти
UPRIGHT_BORDER = (70, 120, 80)    # Рамка прямої карти
UPRIGHT_TEXT = (140, 200, 150)    # Текст прямої карти

FONT_SERIF_PATH = "assets/fonts/PlayfairDisplay-Bold.ttf"
FONT_SANS_PATH = "assets/fonts/Montserrat.ttf"
CARDS_DIR = "assets/cards"


def _get_font(serif: bool, size: int) -> ImageFont.FreeTypeFont:
    """Завантажує шрифт із локальних асетів із надійним фолбеком."""
    target_path = FONT_SERIF_PATH if serif else FONT_SANS_PATH
    if os.path.isfile(target_path):
        try:
            return ImageFont.truetype(target_path, size)
        except Exception as e:
            logger.warning(f"Не вдалося завантажити {target_path}: {e}")

    # Системні фолбеки
    system_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if not serif else "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if not serif else "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
        "/Library/Fonts/Arial.ttf",
    ]
    for cand in system_candidates:
        if os.path.isfile(cand):
            try:
                return ImageFont.truetype(cand, size)
            except Exception:
                continue

    return ImageFont.load_default()


def _draw_diamond(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, fill: tuple):
    """Малює акуратний золотий 4-кінцевий ромбик замість Unicode ✦."""
    pts = [
        (cx, cy - size),
        (cx + size * 0.7, cy),
        (cx, cy + size),
        (cx - size * 0.7, cy)
    ]
    draw.polygon(pts, fill=fill)


def _draw_divider_line(draw: ImageDraw.ImageDraw, x1: float, x2: float, y: float, color: tuple = BORDER_MUTED, center_diamond: bool = True):
    """Малює тонку елегантну лінію з ромбиком по центру."""
    cx = (x1 + x2) / 2
    if center_diamond:
        draw.line([(x1, y), (cx - 15, y)], fill=color, width=1)
        _draw_diamond(draw, cx, y, 5, fill=BORDER_GOLD)
        draw.line([(cx + 15, y), (x2, y)], fill=color, width=1)
    else:
        draw.line([(x1, y), (x2, y)], fill=color, width=1)


def _load_card_image(card_id: str, width: int, height: int, is_reversed: bool = False) -> Image.Image:
    """Завантажує файл карти з assets/cards/, масштабує і повертає Image."""
    img_path = os.path.join(CARDS_DIR, f"{card_id}.jpg")
    if os.path.isfile(img_path):
        try:
            im = Image.open(img_path).convert("RGB")
            im = im.resize((width, height), Image.Resampling.LANCZOS)
            if is_reversed:
                im = im.rotate(180)
            return im
        except Exception as e:
            logger.error(f"Помилка завантаження карти {img_path}: {e}")

    # Аварійний заглушковий прямокутник якщо файл карти відсутній
    fallback = Image.new("RGB", (width, height), (30, 28, 34))
    d = ImageDraw.Draw(fallback)
    d.rectangle([0, 0, width - 1, height - 1], outline=BORDER_GOLD, width=1)
    _draw_diamond(d, width / 2, height / 2, 12, fill=BORDER_GOLD)
    return fallback


def _paste_card_with_frame(
    canvas: Image.Image,
    card_img: Image.Image,
    x: int,
    y: int,
    width: int,
    height: int,
    border_color: tuple = BORDER_GOLD
):
    """Вставляє карту на канвас із м'якою тінню та тонкою рамкою."""
    draw = ImageDraw.Draw(canvas)
    # 1. Тінь
    shadow_offset = 6
    draw.rectangle(
        [x + shadow_offset, y + shadow_offset, x + width + shadow_offset, y + height + shadow_offset],
        fill=SHADOW_COLOR
    )
    # 2. Сама карта
    canvas.paste(card_img, (x, y))
    # 3. Тонка рамка по периметру
    draw.rectangle([x, y, x + width - 1, y + height - 1], outline=border_color, width=1)


# =========================================================================
# 1. ТАРО (1200 x 675)
# =========================================================================
def render_tarot_spread(cards: List[DrawnCard], lang: str = "uk") -> bytes:
    """
    Генерує картку розкладу Таро (1200x675) з 3 реальними картами Райдера–Уейта в ряд.
    - Обертання перевернутих карт на 180°
    - Чіткі ролі: 1. Суть, 2. Приховане, 3. Що робити
    - Назви карт у правильній граматиці
    - Тонкі золоті рамки та контрастний темний фон
    """
    curr_lang = lang if lang in ("uk", "ru") else "uk"
    width, height = 1200, 675
    im = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(im)

    # Шрифти
    f_brand = _get_font(serif=False, size=15)
    f_title = _get_font(serif=True, size=24)
    f_role = _get_font(serif=False, size=13)
    f_card_name = _get_font(serif=True, size=16)
    f_badge = _get_font(serif=False, size=11)
    f_footer = _get_font(serif=False, size=12)

    # 1. Шапка (Header)
    header_title = "РОЗКЛАД ТАРО" if curr_lang == "uk" else "РАСКЛАД ТАРО"
    draw.text((width / 2, 38), "V E L A R A", fill=BORDER_GOLD, font=f_brand, anchor="mm")
    draw.text((width / 2, 68), header_title, fill=TEXT_PRIMARY, font=f_title, anchor="mm")
    _draw_divider_line(draw, 350, 850, 96, color=BORDER_MUTED, center_diamond=True)

    # 2. Розрахунок геометрії 3 карт
    card_w = 220
    card_h = 385
    gap = 70
    total_cards_w = 3 * card_w + 2 * gap
    start_x = (width - total_cards_w) // 2
    cards_y = 125

    # Ролі позицій
    roles = [
        t("role_1", curr_lang),
        t("role_2", curr_lang),
        t("role_3", curr_lang)
    ]

    for i, card in enumerate(cards[:3]):
        cx = start_x + i * (card_w + gap)
        center_card_x = cx + card_w // 2

        # Завантаження та поворот на 180° якщо перевернута
        c_img = _load_card_image(card.id, card_w, card_h, is_reversed=card.is_reversed)
        _paste_card_with_frame(im, c_img, cx, cards_y, card_w, card_h, border_color=BORDER_GOLD)

        # Підпис ролі над або під картою
        role_label = roles[i] if i < len(roles) else f"{i+1}."
        draw.text((center_card_x, cards_y + card_h + 20), role_label.upper(), fill=BORDER_GOLD, font=f_role, anchor="mm")

        # Назва карти
        c_name = card.get_name(curr_lang) if hasattr(card, "get_name") else getattr(card, "name_ua", "Карта")
        draw.text((center_card_x, cards_y + card_h + 44), c_name.upper(), fill=TEXT_PRIMARY, font=f_card_name, anchor="mm")

        # Бейдж положення (ПЕРЕВЕРНУТА / ПРЯМА)
        if card.is_reversed:
            badge_txt = t("tarot_reversed", curr_lang)
            b_bg, b_border, b_color = REVERSED_BG, REVERSED_BORDER, REVERSED_TEXT
        else:
            badge_txt = t("tarot_upright", curr_lang)
            b_bg, b_border, b_color = UPRIGHT_BG, UPRIGHT_BORDER, UPRIGHT_TEXT

        # Малюємо бейдж
        bw, bh = 110, 18
        bx1 = center_card_x - bw // 2
        by1 = cards_y + card_h + 60
        draw.rectangle([bx1, by1, bx1 + bw, by1 + bh], fill=b_bg, outline=b_border, width=1)
        draw.text((center_card_x, by1 + bh // 2), badge_txt, fill=b_color, font=f_badge, anchor="mm")

    # 3. Футер
    draw.text((width / 2, 642), "@Velara_bot", fill=TEXT_MUTED, font=f_footer, anchor="mm")

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


# =========================================================================
# 2. СУМІСНІСТЬ (1200 x 675)
# =========================================================================
def render_compatibility(
    name1: str,
    name2: str,
    date1: str,
    date2: str,
    result_num: int,
    result_name: str,
    sphere: str = "romance",
    lang: str = "uk",
    arc1_num: Optional[int] = None,
    arc2_num: Optional[int] = None
) -> bytes:
    """
    Генерує картку сумісності (1200x675):
    - Зліва та справа — акуратні блоки партнерів з іменами, датами та їхніми Арканами
    - По центру — велике зображення Старшого Аркана союзу
    - Зверху — обрана сфера (наприклад: СУМІСНІСТЬ · РОБОТА / БІЗНЕС)
    - Знизу — велика назва Аркана пари
    """
    curr_lang = lang if lang in ("uk", "ru") else "uk"
    width, height = 1200, 675
    im = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(im)

    # Шрифти
    f_sphere = _get_font(serif=False, size=15)
    f_partner_name = _get_font(serif=True, size=24)
    f_date = _get_font(serif=False, size=14)
    f_arc_label = _get_font(serif=False, size=12)
    f_arc_name = _get_font(serif=True, size=17)
    f_union_label = _get_font(serif=False, size=13)
    f_union_name = _get_font(serif=True, size=22)
    f_footer = _get_font(serif=False, size=12)

    # 1. Шапка зі сферою
    s_meta = COMPAT_SPHERES.get(sphere, COMPAT_SPHERES["romance"])
    header_text = s_meta["card_header"].get(curr_lang, s_meta["card_header"]["uk"])
    draw.text((width / 2, 45), header_text, fill=BORDER_GOLD, font=f_sphere, anchor="mm")
    _draw_divider_line(draw, 360, 840, 72, color=BORDER_MUTED, center_diamond=True)

    # 2. Центральна карта союзу
    card_w = 230
    card_h = 400
    card_x = (width - card_w) // 2
    card_y = 105

    major_idx = 0 if result_num in (0, 22) else result_num
    union_cid = f"major_{major_idx}"
    c_img = _load_card_image(union_cid, card_w, card_h, is_reversed=False)
    _paste_card_with_frame(im, c_img, card_x, card_y, card_w, card_h, border_color=BORDER_GOLD)

    # Підпис карти союзу під нею
    union_center_x = width // 2
    draw.text((union_center_x, card_y + card_h + 24), t("arcana_union", curr_lang).upper(), fill=BORDER_GOLD, font=f_union_label, anchor="mm")
    draw.text((union_center_x, card_y + card_h + 52), f"{result_num}. {result_name}".upper(), fill=TEXT_PRIMARY, font=f_union_name, anchor="mm")

    # 3. Лівий блок — Партнер 1
    box_w, box_h = 320, 260
    b1_x = 75
    b_y = 175
    draw.rectangle([b1_x, b_y, b1_x + box_w, b_y + box_h], fill=BOX_BG, outline=BORDER_MUTED, width=1)

    p1_cx = b1_x + box_w // 2
    draw.text((p1_cx, b_y + 40), name1.upper()[:16], fill=TEXT_PRIMARY, font=f_partner_name, anchor="mm")
    draw.text((p1_cx, b_y + 75), date1, fill=TEXT_SECONDARY, font=f_date, anchor="mm")
    _draw_divider_line(draw, b1_x + 40, b1_x + box_w - 40, b_y + 110, color=BORDER_MUTED, center_diamond=True)

    draw.text((p1_cx, b_y + 145), t("arcana_personality", curr_lang).upper(), fill=BORDER_GOLD, font=f_arc_label, anchor="mm")
    if arc1_num is not None:
        arc1_name = MAJOR_ARCANA_NAMES.get(arc1_num, {}).get(curr_lang, f"Аркан {arc1_num}")
        draw.text((p1_cx, b_y + 180), f"{arc1_num}. {arc1_name}".upper(), fill=TEXT_PRIMARY, font=f_arc_name, anchor="mm")

    # 4. Правий блок — Партнер 2
    b2_x = width - 75 - box_w
    draw.rectangle([b2_x, b_y, b2_x + box_w, b_y + box_h], fill=BOX_BG, outline=BORDER_MUTED, width=1)

    p2_cx = b2_x + box_w // 2
    draw.text((p2_cx, b_y + 40), name2.upper()[:16], fill=TEXT_PRIMARY, font=f_partner_name, anchor="mm")
    draw.text((p2_cx, b_y + 75), date2, fill=TEXT_SECONDARY, font=f_date, anchor="mm")
    _draw_divider_line(draw, b2_x + 40, b2_x + box_w - 40, b_y + 110, color=BORDER_MUTED, center_diamond=True)

    draw.text((p2_cx, b_y + 145), t("arcana_personality", curr_lang).upper(), fill=BORDER_GOLD, font=f_arc_label, anchor="mm")
    if arc2_num is not None:
        arc2_name = MAJOR_ARCANA_NAMES.get(arc2_num, {}).get(curr_lang, f"Аркан {arc2_num}")
        draw.text((p2_cx, b_y + 180), f"{arc2_num}. {arc2_name}".upper(), fill=TEXT_PRIMARY, font=f_arc_name, anchor="mm")

    # 5. Футер
    draw.text((width / 2, 642), "@Velara_bot", fill=TEXT_MUTED, font=f_footer, anchor="mm")

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


# =========================================================================
# 3. МІЙ АРКАН (720 x 1080)
# =========================================================================
def render_personal_arcana(
    name: str,
    birth_date: str,
    arc_num: int,
    arc_name: str,
    arc_type: str = "Аркан особистості",
    lang: str = "uk"
) -> bytes:
    """
    Генерує вертикальну картку персонального Аркана (720x1080) в editorial-стилі:
    - Зверху: ім'я та дата народження
    - По центру: велика справжня карта Старшого Аркана
    - Знизу: номер та назва Аркана, роль, @Velara_bot
    """
    curr_lang = lang if lang in ("uk", "ru") else "uk"
    width, height = 720, 1080
    im = Image.new("RGB", (width, height), BG_COLOR)
    draw = ImageDraw.Draw(im)

    # Шрифти
    f_brand = _get_font(serif=False, size=15)
    f_name = _get_font(serif=True, size=26)
    f_date = _get_font(serif=False, size=15)
    f_type = _get_font(serif=False, size=14)
    f_arc_title = _get_font(serif=True, size=28)
    f_footer = _get_font(serif=False, size=13)

    cx = width // 2

    # 1. Шапка
    draw.text((cx, 45), "V E L A R A", fill=BORDER_GOLD, font=f_brand, anchor="mm")
    display_name = name if name and name.lower() not in ("ти", "ты") else ("ТВІЙ АРКАН" if curr_lang == "uk" else "ТВОЙ АРКАН")
    draw.text((cx, 85), display_name.upper(), fill=TEXT_PRIMARY, font=f_name, anchor="mm")
    draw.text((cx, 120), birth_date, fill=TEXT_SECONDARY, font=f_date, anchor="mm")
    _draw_divider_line(draw, 180, 540, 145, color=BORDER_MUTED, center_diamond=True)

    # 2. Велика карта по центру
    card_w = 340
    card_h = 590
    card_x = (width - card_w) // 2
    card_y = 180

    major_idx = 0 if arc_num in (0, 22) else arc_num
    cid = f"major_{major_idx}"
    c_img = _load_card_image(cid, card_w, card_h, is_reversed=False)
    _paste_card_with_frame(im, c_img, card_x, card_y, card_w, card_h, border_color=BORDER_GOLD)

    # 3. Нижня секція
    draw.text((cx, card_y + card_h + 40), arc_type.upper(), fill=BORDER_GOLD, font=f_type, anchor="mm")
    full_arc_title = f"{arc_num}. {arc_name}".upper()
    draw.text((cx, card_y + card_h + 80), full_arc_title, fill=TEXT_PRIMARY, font=f_arc_title, anchor="mm")

    _draw_divider_line(draw, 220, 500, card_y + card_h + 120, color=BORDER_MUTED, center_diamond=True)
    draw.text((cx, 1030), "@Velara_bot", fill=TEXT_MUTED, font=f_footer, anchor="mm")

    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=92)
    return buf.getvalue()
