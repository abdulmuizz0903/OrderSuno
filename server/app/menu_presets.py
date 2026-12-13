"""Ready-made menus a new shop can start from (the welcome flow, or Setup).

Starting prices are typical for a city counter in 2026; the owner edits them
in Setup → Menu. Each item carries the words customers actually use,
including local scripts, so orders match from the first day.
"""

from __future__ import annotations

from .menu import DEFAULT_MENU
from .models import Menu, MenuItem


def _i(id: str, name: str, price: float, unit: str, aliases: list[str],
       modifiers: list[str] | None = None, prices: dict[str, float] | None = None) -> MenuItem:
    return MenuItem(id=id, name=name, price=price, unit=unit, aliases=aliases,
                    modifiers=modifiers or [], modifier_prices=prices or {})


DHABA = Menu(items=[
    _i("dal-tadka", "Dal tadka", 120, "plate", ["dal tadka", "dal fry", "daal", "dal", "दाल तड़का", "दाल", "ਦਾਲ"],
       ["extra tadka", "kam tel", "spicy", "kam spicy"]),
    _i("dal-makhani", "Dal makhani", 160, "plate", ["dal makhani", "daal makhni", "makhani dal", "दाल मखनी", "ਦਾਲ ਮੱਖਣੀ"],
       ["extra butter"], {"extra butter": 20}),
    _i("paneer-butter-masala", "Paneer butter masala", 200, "plate",
       ["paneer butter masala", "butter paneer", "paneer makhani", "पनीर बटर मसाला", "ਪਨੀਰ"],
       ["spicy", "kam spicy", "extra butter"], {"extra butter": 20}),
    _i("chole", "Chole", 110, "plate", ["chole", "chhole", "chana masala", "chana", "छोले", "ਛੋਲੇ"], ["spicy", "kam spicy"]),
    # No "butter" extra here: it would grab the "butter" of "butter naan".
    _i("tandoori-roti", "Tandoori roti", 15, "piece", ["tandoori roti", "roti", "rotiyan", "तंदूरी रोटी", "रोटी", "ਰੋਟੀ"],
       ["makhan wali"], {"makhan wali": 5}),
    _i("butter-naan", "Butter naan", 45, "piece", ["butter naan", "naan", "nan", "बटर नान", "नान", "ਨਾਨ"],
       ["garlic"], {"garlic": 10}),
    _i("aloo-paratha", "Aloo paratha", 60, "piece", ["aloo paratha", "aloo parantha", "paratha", "आलू पराठा", "ਆਲੂ ਪਰਾਂਠਾ"],
       ["extra butter", "dahi", "achaar"], {"extra butter": 10, "dahi": 20}),
    _i("jeera-rice", "Jeera rice", 100, "plate", ["jeera rice", "rice", "chawal", "जीरा राइस", "चावल", "ਚੌਲ"]),
    _i("veg-thali", "Veg thali", 160, "plate", ["veg thali", "thali", "khana", "वेज थाली", "थाली", "ਥਾਲੀ"]),
    _i("lassi", "Lassi", 60, "piece", ["lassi", "meethi lassi", "namkeen lassi", "लस्सी", "ਲੱਸੀ"], ["meethi", "namkeen", "malai"]),
    _i("chai", "Chai", 20, "cup", ["chai", "chay", "tea", "चाय", "ਚਾਹ"], ["kadak", "cheeni kam", "bina cheeni", "adrak"]),
    _i("water", "Paani bottle", 20, "piece", ["paani", "pani", "water", "bottle", "पानी", "ਪਾਣੀ"], ["thanda"]),
])

SOUTH_INDIAN = Menu(items=[
    _i("idli", "Idli", 40, "plate", ["idli", "idly", "iddli", "इडली", "இட்லி", "ಇಡ್ಲಿ", "ఇడ్లీ", "ഇഡ്ഡലി"],
       ["extra chutney", "extra sambar", "ghee"], {"ghee": 10}),
    _i("masala-dosa", "Masala dosa", 70, "piece",
       ["masala dosa", "masala dose", "मसाला डोसा", "மசாலா தோசை", "ಮಸಾಲೆ ದೋಸೆ", "మసాలా దోస", "മസാല ദോശ"],
       ["ghee", "butter", "crispy", "extra chutney"], {"ghee": 15, "butter": 15}),
    _i("plain-dosa", "Plain dosa", 50, "piece", ["plain dosa", "sada dosa", "dosa", "dose", "डोसा", "தோசை", "ದೋಸೆ", "దోస", "ദോശ"],
       ["ghee", "butter", "crispy"], {"ghee": 15, "butter": 15}),
    _i("medu-vada", "Medu vada", 40, "plate", ["medu vada", "vada", "vadai", "uddina vade", "मेदु वड़ा", "வடை", "ವಡೆ", "వడ", "വട"],
       ["extra chutney", "extra sambar"]),
    _i("uttapam", "Uttapam", 70, "piece", ["uttapam", "uthappam", "oothappam", "उत्तपम", "ஊத்தப்பம்", "ಉತ್ತಪ್ಪ", "ఊతప్పం"],
       ["onion", "tomato"]),
    _i("upma", "Upma", 40, "plate", ["upma", "uppittu", "उपमा", "உப்புமா", "ಉಪ್ಪಿಟ್ಟು", "ఉప్మా"]),
    _i("pongal", "Pongal", 50, "plate", ["pongal", "ven pongal", "पोंगल", "பொங்கல்", "ಪೊಂಗಲ್"], ["ghee"], {"ghee": 10}),
    _i("filter-coffee", "Filter coffee", 25, "cup",
       ["filter coffee", "coffee", "kaapi", "kapi", "कॉफी", "காபி", "ಕಾಫಿ", "కాఫీ", "കാപ്പി"], ["strong", "kam cheeni", "bina cheeni"]),
    _i("tea", "Tea", 15, "cup", ["tea", "chai", "chaya", "चाय", "டீ", "ಟೀ", "టీ", "ചായ"], ["strong", "kam cheeni"]),
    _i("water", "Water bottle", 20, "piece", ["water", "paani", "thanni", "neeru", "தண்ணீர்", "ನೀರು", "నీళ్ళు", "വെള്ളം"]),
])

CHAAT = Menu(items=[
    _i("pani-puri", "Pani puri", 30, "plate",
       ["pani puri", "golgappe", "gol gappa", "puchka", "phuchka", "पानी पूरी", "गोलगप्पे", "ফুচকা", "પાણીપુરી"],
       ["teekha", "meetha", "extra pani"]),
    _i("bhel-puri", "Bhel puri", 40, "plate", ["bhel puri", "bhel", "jhalmuri", "भेल पूरी", "भेल", "ঝালমুড়ি", "ભેળ"],
       ["teekha", "kam teekha", "bina pyaaz"]),
    _i("sev-puri", "Sev puri", 45, "plate", ["sev puri", "sev poori", "सेव पूरी", "સેવ પુરી"]),
    _i("dahi-puri", "Dahi puri", 50, "plate", ["dahi puri", "dahi batata puri", "दही पूरी", "દહીં પુરી"]),
    _i("aloo-tikki", "Aloo tikki", 40, "plate", ["aloo tikki", "tikki", "आलू टिक्की", "টিক্কি"], ["chhole", "dahi"], {"chhole": 15}),
    _i("pav-bhaji", "Pav bhaji", 90, "plate", ["pav bhaji", "paav bhaji", "पाव भाजी", "पावभाजी", "પાઉં ભાજી"],
       ["extra butter", "extra pav", "kam teekha"], {"extra butter": 15, "extra pav": 15}),
    _i("vada-pav", "Vada pav", 20, "piece", ["vada pav", "wada pav", "vadapav", "वडा पाव", "वडापाव"], ["extra chutney", "teekha"]),
    _i("samosa", "Samosa", 15, "piece", ["samosa", "samose", "singara", "shingara", "समोसा", "समोसे", "সিঙ্গারা"], ["chutney", "garam"]),
    _i("kachori", "Kachori", 20, "piece", ["kachori", "kachauri", "kochuri", "कचौरी", "কচুরি"], ["chutney", "aloo sabzi"]),
    _i("chaas", "Masala chaas", 25, "piece", ["chaas", "chhach", "buttermilk", "mattha", "छाछ", "ઘોળ", "છાશ"]),
    _i("chai", "Chai", 15, "cup", ["chai", "chay", "tea", "चाय", "চা"], ["kadak", "cheeni kam"]),
])

# id → (menu, the dishes shown on the preset card)
PRESETS: dict[str, Menu] = {
    "chai-stall": DEFAULT_MENU,
    "dhaba": DHABA,
    "south-indian": SOUTH_INDIAN,
    "chaat": CHAAT,
}


def preset_list() -> list[dict]:
    """What the welcome flow shows: each preset's id, item count and a few dish names."""
    return [{"id": pid, "count": len(m.items), "sample": [i.name for i in m.items[:5]]}
            for pid, m in PRESETS.items()]


def preset_menu(preset_id: str) -> Menu | None:
    menu = PRESETS.get(preset_id)
    return menu.model_copy(deep=True) if menu else None
