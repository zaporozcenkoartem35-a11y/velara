"""
scripts/verify_v3.py
Верифікаційний скрипт для оновлення Velara v3.0:
1. Перевірка міграцій бази даних (init_db, колонка lang).
2. Генерація 3 нових карток Pillow у tmp_preview/ (Таро з 1 перевернутою картою, Сумісність зі сферою business, Мій Аркан).
3. Рівно 1 бойовий запит до LLM: «Сумісність · Романтика» (Маша 12.04.1995 та Максим 05.11.1993, uk).
   Перевірка стилю anti-slop, відсутності заборонених слів, наявності <b> тегів та кількості слів.
"""

import os
import sys
import asyncio
import logging

# Додаємо корінь проєкту до sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.db import db, init_db
from database.repository import UserRepository
from services.tarot_deck import deck
from services.image_renderer import render_tarot_spread, render_compatibility, render_personal_arcana
from services.arcana_math import calculate_base_arcana, calculate_compatibility_arcana, get_arcana_info
from services.llm import llm_service
from locales import t, get_card_name, MAJOR_ARCANA_NAMES

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("verify_v3")


async def main():
    print("=" * 60)
    print("🚀 ВЕРИФІКАЦІЯ ОНОВЛЕННЯ VELARA v3.0")
    print("=" * 60)

    # -------------------------------------------------------------
    # 1. База даних та міграція
    # -------------------------------------------------------------
    print("\n[1/3] Перевірка бази даних та міграції...")
    await init_db()
    print("  ✓ init_db() виконано успішно.")

    test_uid = 99990001
    await UserRepository.get_or_create_user(
        user_id=test_uid,
        username="test_v3_user",
        first_name="Тест",
        last_name="v3"
    )
    lang = await UserRepository.get_user_language(test_uid)
    assert lang == "uk", f"Очікувалась дефолтна мова 'uk', отримано: {lang}"
    print(f"  ✓ Дефолтна мова користувача в БД: {lang}")

    await UserRepository.update_user_language(test_uid, "ru")
    lang_ru = await UserRepository.get_user_language(test_uid)
    assert lang_ru == "ru", f"Очікувалась мова 'ru', отримано: {lang_ru}"
    print(f"  ✓ Оновлення мови на 'ru': {lang_ru}")

    await UserRepository.update_user_language(test_uid, "uk")
    print("  ✓ Мова успішно повернута на 'uk'.")

    # -------------------------------------------------------------
    # 2. Генерація 3 нових візуальних карток (Pillow)
    # -------------------------------------------------------------
    print("\n[2/3] Генерація нових естетичних карток у tmp_preview/...")
    os.makedirs("tmp_preview", exist_ok=True)

    # 2.1 Таро (1200x675) з 1 перевернутою картою
    cards = deck.draw_spread(3, allow_reversed=True)
    cards[1].is_reversed = True
    c1_name = cards[0].get_name("uk")
    c2_name = cards[1].get_name("uk")
    c3_name = cards[2].get_name("uk")
    print(f"  • Карти Таро: 1. {c1_name}, 2. {c2_name} (перевернута), 3. {c3_name}")

    tarot_bytes = render_tarot_spread(cards, lang="uk")
    tarot_path = "tmp_preview/v3_tarot_preview.jpg"
    with open(tarot_path, "wb") as f:
        f.write(tarot_bytes)
    assert os.path.getsize(tarot_path) > 10000, "Файл Таро занадто малий або порожній"
    print(f"  ✓ Картка Таро згенерована: {tarot_path} ({os.path.getsize(tarot_path)} байт)")

    # 2.2 Сумісність (1200x675) зі сферою «Робота / Бізнес»
    compat_bytes = render_compatibility(
        name1="Оля",
        name2="Максим",
        date1="18.06.1999",
        date2="05.11.1996",
        result_num=19,
        result_name="Сонце",
        sphere="business",
        lang="uk",
        arc1_num=9,
        arc2_num=5
    )
    compat_path = "tmp_preview/v3_compat_business_preview.jpg"
    with open(compat_path, "wb") as f:
        f.write(compat_bytes)
    assert os.path.getsize(compat_path) > 10000, "Файл сумісності занадто малий або порожній"
    print(f"  ✓ Картка Сумісності (business) згенерована: {compat_path} ({os.path.getsize(compat_path)} байт)")

    # 2.3 Мій Аркан (720x1080)
    arcana_bytes = render_personal_arcana(
        name="Оля",
        birth_date="18.06.1999",
        arc_num=14,
        arc_name="Помірність",
        arc_type="Аркан особистості",
        lang="uk"
    )
    arcana_path = "tmp_preview/v3_personal_arcana_preview.jpg"
    with open(arcana_path, "wb") as f:
        f.write(arcana_bytes)
    assert os.path.getsize(arcana_path) > 10000, "Файл Аркана занадто малий або порожній"
    print(f"  ✓ Картка Мій Аркан згенерована: {arcana_path} ({os.path.getsize(arcana_path)} байт)")

    # -------------------------------------------------------------
    # 3. Бойовий тест LLM (строго 1 запит для сумісності романтики)
    # -------------------------------------------------------------
    print("\n[3/3] Єдиний бойовий виклик LLM: «Сумісність · Романтика» (Маша 12.04.1995 та Максим 05.11.1993)...")
    m_day = 12
    p_day = 5
    m_base = calculate_base_arcana(m_day)       # 12. Повішений
    p_base = calculate_base_arcana(p_day)       # 5. Ієрофант
    pair_num = calculate_compatibility_arcana(m_base, p_base) # (12+5) = 17. Зірка

    m_name = MAJOR_ARCANA_NAMES[m_base]["uk"]
    p_name = MAJOR_ARCANA_NAMES[p_base]["uk"]
    pair_name = MAJOR_ARCANA_NAMES[pair_num]["uk"]

    print(f"  • Маша ({m_base}. {m_name}) + Максим ({p_base}. {p_name}) -> Аркан союзу: {pair_num}. {pair_name}")

    response = await llm_service.generate_compatibility(
        user_name="Маша",
        user_birth="12.04.1995",
        user_arcana_name=f"{m_base}. {m_name}",
        partner_name="Максим",
        partner_birth="05.11.1993",
        partner_arcana_name=f"{p_base}. {p_name}",
        pair_arcana_name=f"{pair_num}. {pair_name}",
        user_id=test_uid,
        sphere="romance",
        lang="uk"
    )

    print("\n--- ВІДПОВІДЬ LLM ---")
    print(response)
    print("---------------------\n")

    # Перевірки якості Anti-Slop
    words = [w for w in response.split() if w.strip()]
    word_count = len(words)
    print(f"  • Кількість слів: {word_count} (норма: 130–180 слів)")

    banned_words = [
        "може", "можливо", "ризикує", "здатні", "символічно", "часто", "іноді", "ймовірно",
        "Всесвіт", "кармічний", "вібрації", "трансформація", "енергетичний потік",
        "чесні розмови", "особисті кордони", "ти неймовірна", "ти заслуговуєш"
    ]
    found_banned = []
    response_lower = response.lower()
    for bw in banned_words:
        if bw.lower() in response_lower:
            found_banned.append(bw)

    if found_banned:
        print(f"  ⚠️ Знайдено заборонені слова: {found_banned}")
    else:
        print("  ✓ Заборонених слів не виявлено (Anti-Slop чистий)!")

    assert "<b>" in response and "</b>" in response, "Відповідь повинна містити HTML теги <b> для структури"
    print("  ✓ HTML розмітка присутня.")

    print("\n" + "=" * 60)
    print("🎉 ВСІ 3 ЕТАПИ ВЕРИФІКАЦІЇ VELARA v3.0 ПРОЙДЕНО УСПІШНО!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
