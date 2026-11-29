import os
import sys
import asyncio

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from database.db import db, init_db
from database.repository import UserRepository
from keyboards.menu import get_main_reply_keyboard
from keyboards.tarot_kb import get_arcana_paywall_keyboard
from locales import t
from config import settings

async def run_tests():
    print("=" * 60)
    print("🧪 ПЕРЕВІРКА 3-СТОРОННЬОГО БЕЗКОШТОВНОГО ВИБОРУ")
    print("=" * 60)

    await init_db()

    # Очищуємо тестових юзерів перед початком
    u1, u2, u3 = 88881001, 88881002, 88881003
    await db.execute("DELETE FROM events WHERE user_id IN (?, ?, ?)", u1, u2, u3)
    await db.execute("DELETE FROM users WHERE user_id IN (?, ?, ?)", u1, u2, u3)

    # ---------------------------------------------------------
    # Тест 1: Користувач 1 обирає ТАРО першим
    # ---------------------------------------------------------
    u1 = 88881001
    await UserRepository.get_or_create_user(user_id=u1, username="test_u1", first_name="User1", last_name="Test", utm_source="test_utm")
    user1 = await UserRepository.get_user(u1)
    assert user1.has_free_trial is True, "Новий користувач повинен мати has_free_trial == True"
    assert user1.free_tarot_credits == 1 and user1.free_compat_credits == 1

    kb1_before = get_main_reply_keyboard("uk", has_free_trial=user1.has_free_trial)
    btn_texts_before = [btn.text for row in kb1_before.keyboard for btn in row]
    assert any("🌙 Таро 🎁" in txt for txt in btn_texts_before), "Таро має містити 🎁"
    assert any("✨ Сумісність 🎁" in txt for txt in btn_texts_before), "Сумісність має містити 🎁"
    assert any("✦ Мій Аркан 🎁" in txt for txt in btn_texts_before), "Аркан має містити 🎁"
    print("✓ Клавіатура нового юзера: всі 3 кнопки мають 🎁")

    # Списуємо спробу через Таро
    deducted_t = await UserRepository.deduct_tarot_credit(u1)
    assert deducted_t is True
    await UserRepository.record_event(u1, "tarot_completed", "1,2,3")

    user1_after = await UserRepository.get_user(u1)
    assert user1_after.has_free_trial is False, "has_free_trial має стати False"
    assert user1_after.free_tarot_credits == 0 and user1_after.free_compat_credits == 0

    kb1_after = get_main_reply_keyboard("uk", has_free_trial=user1_after.has_free_trial)
    btn_texts_after = [btn.text for row in kb1_after.keyboard for btn in row]
    assert not any("🎁" in txt for txt in btn_texts_after), "Жодна кнопка не повинна містити 🎁 після використання"
    print("✓ Після Таро: has_free_trial == False, 🎁 зникло з усіх кнопок")

    # Перевіряємо що сумісність і аркан заблоковані
    assert user1_after.total_compat_credits == 0, "Кредити сумісності мають бути 0"
    is_arc_unlocked = await UserRepository.is_arcana_unlocked(u1)
    assert is_arc_unlocked is False, "Аркан не повинен бути розблокований"
    print("✓ Користувач 1: Сумісність та Аркан тепер на пейволі")

    # ---------------------------------------------------------
    # Тест 2: Користувач 2 обирає СУМІСНІСТЬ першою
    # ---------------------------------------------------------
    u2 = 88881002
    await UserRepository.get_or_create_user(user_id=u2, username="test_u2", first_name="User2", last_name="Test", utm_source="test_utm")
    user2 = await UserRepository.get_user(u2)
    assert user2.has_free_trial is True

    # Списуємо спробу через Сумісність
    deducted_c = await UserRepository.deduct_compat_credit(u2)
    assert deducted_c is True
    await UserRepository.record_event(u2, "compat_completed", "12:15")

    user2_after = await UserRepository.get_user(u2)
    assert user2_after.has_free_trial is False
    assert user2_after.free_tarot_credits == 0 and user2_after.free_compat_credits == 0
    assert user2_after.total_tarot_credits == 0
    print("✓ Після Сумісності: has_free_trial == False, Таро і Аркан тепер на пейволі")

    # ---------------------------------------------------------
    # Тест 3: Користувач 3 обирає АРКАН першим
    # ---------------------------------------------------------
    u3 = 88881003
    await UserRepository.get_or_create_user(user_id=u3, username="test_u3", first_name="User3", last_name="Test", utm_source="test_utm")
    user3 = await UserRepository.get_user(u3)
    assert user3.has_free_trial is True

    # Списуємо спробу через Аркан
    deducted_a = await UserRepository.deduct_arcana_credit(u3)
    assert deducted_a is True
    await UserRepository.record_event(u3, "arcana_completed", "7:14")

    user3_after = await UserRepository.get_user(u3)
    assert user3_after.has_free_trial is False
    assert user3_after.free_tarot_credits == 0 and user3_after.free_compat_credits == 0
    assert user3_after.total_tarot_credits == 0
    assert user3_after.total_compat_credits == 0
    print("✓ Після Аркана: has_free_trial == False, Таро і Сумісність тепер на пейволі")

    # ---------------------------------------------------------
    # Тест 4: Метрики адмінки та воронка
    # ---------------------------------------------------------
    metrics = await UserRepository.get_admin_metrics()
    assert metrics["first_action_users"] >= 3, f"first_action_users має бути >= 3, отримано {metrics['first_action_users']}"
    assert metrics["tarot_done_users"] >= 1
    assert metrics["compat_done_users"] >= 1
    assert metrics["arcana_done_users"] >= 1
    print(f"✓ Метрики адмінки: 1-ша дія={metrics['first_action_users']}, Таро={metrics['tarot_done_users']}, Сумісність={metrics['compat_done_users']}, Аркан={metrics['arcana_done_users']}")

    utm_funnel = await UserRepository.get_utm_funnel()
    target_utm = next((item for item in utm_funnel if item["utm_source"] == "test_utm"), None)
    assert target_utm is not None, "test_utm повинен бути у воронці"
    assert target_utm["first_action_done"] >= 3
    assert target_utm["tarot_completed"] >= 1
    assert target_utm["compat_completed"] >= 1
    assert target_utm["arcana_completed"] >= 1
    print(f"✓ Воронка UTM (test_utm): Всього={target_utm['first_action_done']}, Таро={target_utm['tarot_completed']}, Сумісність={target_utm['compat_completed']}, Аркан={target_utm['arcana_completed']}")

    # ---------------------------------------------------------
    # Тест 5: Тексти locales (welcome та paywall_arcana)
    # ---------------------------------------------------------
    w_uk_free = t("welcome", "uk", has_free=True)
    assert "1 безкоштовна спроба на вибір:</b> розклад Таро, перевірка сумісності або Аркан долі" in w_uk_free
    assert w_uk_free.count("Аркан") == 1, "Аркан не повинен дублюватися в welcome (UK)"

    w_uk_paid = t("welcome", "uk", has_free=False)
    assert "Розклади Таро, перевірка сумісності та Аркан долі за Stars ⭐" in w_uk_paid
    assert w_uk_paid.count("Аркан") == 1, "Аркан не повинен дублюватися в welcome (UK) коли платно"

    pw_arc = t("paywall_arcana", "uk", price=settings.arcana_love_price)
    assert f"{settings.arcana_love_price} ⭐" in pw_arc
    print("✓ Тексти локалізації welcome та paywall_arcana перевірені, дублікатів немає")

    # ---------------------------------------------------------
    # Тест 6: Клавіатура пейволу Аркана
    # ---------------------------------------------------------
    arc_kb = get_arcana_paywall_keyboard("uk", "female")
    arc_cb_data = [btn.callback_data for row in arc_kb.inline_keyboard for btn in row]
    assert "buy_stars:arcana_love" in arc_cb_data
    assert "btn_profile" in arc_cb_data
    assert "back_to_menu" in arc_cb_data
    print("✓ Клавіатура пейволу Аркана містить правильні колбеки (buy_stars:arcana_love, btn_profile, back_to_menu)")

    # Очищуємо тестових юзерів
    await db.execute("DELETE FROM events WHERE user_id IN (?, ?, ?)", u1, u2, u3)
    await db.execute("DELETE FROM users WHERE user_id IN (?, ?, ?)", u1, u2, u3)
    print("✓ Тестові дані очищено.")
    print("\n🎉 ВСІ ТЕСТИ ПРОЙШЛИ УСПІШНО!")

if __name__ == "__main__":
    asyncio.run(run_tests())
