"""
services/tarot_deck.py
Повна база карт Таро (78 карт) з правильною граматикою (UK / RU),
підтримкою прямого та перевернутого положення й перевіркою наявності ілюстрацій.
"""
import os
import random
from dataclasses import dataclass
from typing import List, Optional
from locales import get_card_name


@dataclass
class DrawnCard:
    id: str
    name_ua: str
    suit: str
    is_reversed: bool
    position_title: str
    keywords: str
    image_path: Optional[str] = None

    def get_name(self, lang: str = "uk") -> str:
        return get_card_name(self.id, lang)

    @property
    def name_ukr(self) -> str:
        return self.get_name("uk")

    @property
    def name_ru(self) -> str:
        return self.get_name("ru")

    @property
    def meaning_upright(self) -> str:
        return self.keywords

    @property
    def meaning_reversed(self) -> str:
        return self.keywords

    def display_name(self, lang: str = "uk") -> str:
        name = self.get_name(lang)
        if self.is_reversed:
            rev_label = " (перевернута)" if lang == "uk" else " (перевёрнутая)"
            return f"{name}{rev_label}"
        return name


# 22 Старших Аркани
MAJOR_CARDS = [
    ("major_0", "Шут (Дурень)", "Свобода, новий початок, відкритість", "Легковажність, хаос, страх ризику"),
    ("major_1", "Маг", "Дія, воля, впевненість, ресурс", "Маніпуляція, нерішучість, сумніви"),
    ("major_2", "Верховна Жриця", "Інтуїція, таємниця, спостереження", "Закритість, плітки, приховані мотиви"),
    ("major_3", "Імператриця", "Краса, родючість, магнетизм, тепло", "Тиск, задушлива опіка, ревнощі"),
    ("major_4", "Імператор", "Стабільність, захист, порядок, авторитет", "Тиранія, холодність, впертість"),
    ("major_5", "Ієрофант", "Вірність, духовний зв'язок, принципи", "Святенництво, страх змін, повчання"),
    ("major_6", "Закохані", "Вибір серця, пристрасть, щирість", "Сумніви, розкол, невірність"),
    ("major_7", "Колісниця", "Прорив, впевнений рух, перемога", "Втрата контролю, конфлікт, тиск"),
    ("major_8", "Сила", "Внутрішня міць, м'який вплив, терпіння", "Невпевненість, агресія, слабкість"),
    ("major_9", "Відлюдник", "Самодостатність, глибина, роздуми", "Самотність, відчуження, байдужість"),
    ("major_10", "Колесо Фортуни", "Доленосний поворот, везіння, шанс", "Застій, опір змінам, повтор помилок"),
    ("major_11", "Справедливість", "Чесність, баланс, ясні факти", "Упередженість, образа, жорстокість"),
    ("major_12", "Повішений", "Пауза, переоцінка, погляд під кутом", "Жертва без сенсу, глухий кут, егоїзм"),
    ("major_13", "Смерть", "Завершення етапу, очищення, новий цикл", "Чіпляння за минуле, страх змін"),
    ("major_14", "Помірність", "Гармонія, терпіння, зцілення", "Дисбаланс, крайнощі, нетерплячість"),
    ("major_15", "Диявол", "Пристрасть, магнетизм, спокуса", "Токсичність, залежність, брехня"),
    ("major_16", "Вежа", "Руйнування ілюзій, прозріння, струс", "Затяжний біль, страх правди, катастрофа"),
    ("major_17", "Зірка", "Надія, світло, щира мрія, натхнення", "Розчарування, зневіра, холод"),
    ("major_18", "Місяць", "Підсвідомість, інтуїція, таємниця", "Страх, обман, самонакручування"),
    ("major_19", "Сонце", "Ясність, радість, щире кохання", "Егоцентризм, тимчасові хмари"),
    ("major_20", "Суд", "Пробудження, важливе рішення, прощення", "Сумніви, докори сумління, застій"),
    ("major_21", "Світ", "Цілісність, тріумф, гармонія у парі", "Незавершеність, очікування кращого"),
]

# 56 Молодших Арканів
SUITS = [
    ("Кубки", "cups", "почуття, емоції, близькість"),
    ("Жезли", "wands", "ініціатива, пристрасть, дії"),
    ("Мечі", "swords", "думки, логіка, розмови, кризи"),
    ("Пентаклі", "pentacles", "матеріальне, надійність, вчинки")
]

MINOR_RANKS = [
    ("Туз", "ace", "імпульс, новий шанс", "згасання, втрачений шанс"),
    ("Двійка", "2", "вибір, взаємність", "розбіжності, вагання"),
    ("Трійка", "3", "розвиток, перші плоди", "втручання третього, затримка"),
    ("Четвірка", "4", "стабільність, пауза", "застій, апатія, образи"),
    ("П'ятірка", "5", "виклик, боротьба", "криза, програш, марні суперечки"),
    ("Шістка", "6", "гармонія, допомога, спогади", "застрягання в минулому, нерівність"),
    ("Сімка", "7", "стратегія, терпіння, мрії", "самообман, нетерпіння, ризик"),
    ("Вісімка", "8", "динаміка, рух, майстерність", "затримка, втрата сил, пасивність"),
    ("Дев'ятка", "9", "достаток, особистий успіх", "тривога, втома, страх втрати"),
    ("Десятка", "10", "кульмінація, повна чаша", "перевантаження, криза фіналу"),
    ("Паж", "page", "звістка, юнацька щирість", "незрілість, легковажність"),
    ("Лицар", "knight", "рух назустріч, рішучість", "поспіх, агресія, непередбачуваність"),
    ("Королева", "queen", "глибоке розуміння, зрілість", "маніпуляції, холод, образа"),
    ("Король", "king", "впевненість, захист, статус", "тиск, самовпевненість, глухота")
]


class TarotDeck:
    def __init__(self, assets_dir: str = "assets/cards"):
        self.assets_dir = assets_dir
        self.all_cards = []
        self._build_deck()

    def _build_deck(self):
        # Старші
        for cid, name, up, rev in MAJOR_CARDS:
            self.all_cards.append({
                "id": cid,
                "name_ua": get_card_name(cid, "uk"),
                "suit": "Старший Аркан",
                "upright": up,
                "reversed": rev
            })

        # Молодші
        for s_ua, s_code, _ in SUITS:
            for r_ua, r_code, up, rev in MINOR_RANKS:
                cid = f"{s_code}_{r_code}"
                self.all_cards.append({
                    "id": cid,
                    "name_ua": get_card_name(cid, "uk"),
                    "suit": s_ua,
                    "upright": up,
                    "reversed": rev
                })

    def draw_spread(self, count: int = 3, allow_reversed: bool = True) -> List[DrawnCard]:
        chosen_raw = random.sample(self.all_cards, count)
        positions = [
            "1. Суть ситуації",
            "2. Приховане та мотиви",
            "3. Що робити далі"
        ]

        result = []
        for i, raw in enumerate(chosen_raw):
            is_reversed = random.random() < 0.28 if allow_reversed else False
            keywords = raw["reversed"] if is_reversed else raw["upright"]

            img_candidate = os.path.join(self.assets_dir, f"{raw['id']}.jpg")
            img_path = img_candidate if os.path.isfile(img_candidate) else None

            result.append(DrawnCard(
                id=raw["id"],
                name_ua=raw["name_ua"],
                suit=raw["suit"],
                is_reversed=is_reversed,
                position_title=positions[i] if i < len(positions) else f"Позиція {i+1}",
                keywords=keywords,
                image_path=img_path
            ))

        return result


deck = TarotDeck()
