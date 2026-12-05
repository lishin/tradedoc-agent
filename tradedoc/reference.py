"""Small reference tables. Replace or extend with your broker's master data."""
from __future__ import annotations

INCOTERMS_2020 = {"EXW", "FCA", "CPT", "CIP", "DAP", "DPU", "DDP", "FAS", "FOB", "CFR", "CIF"}
SEA_ONLY_INCOTERMS = {"FAS", "FOB", "CFR", "CIF"}

CURRENCIES = {
    "USD", "EUR", "JPY", "CNY", "TWD", "HKD", "GBP", "KRW", "SGD", "AUD", "CAD", "CHF",
    "THB", "VND", "MYR", "IDR", "INR", "PHP", "MXN", "BRL", "AED", "SEK", "NOK", "DKK", "NZD",
}

COUNTRIES = {
    "TW", "CN", "JP", "KR", "US", "DE", "VN", "TH", "MY", "SG", "ID", "IN", "PH", "HK", "GB",
    "FR", "IT", "NL", "ES", "MX", "CA", "AU", "BR", "TR", "PL", "CZ", "BE", "CH", "SE", "AE",
}

# HS chapters that do not exist or are reserved.
INVALID_HS_CHAPTERS = {"00", "77", "98", "99"}

# keyword in goods description -> HS chapters where such goods normally classify
HS_CHAPTER_HINTS: dict[str, set[str]] = {
    "t-shirt": {"61"}, "shirt": {"61", "62"}, "trousers": {"61", "62"}, "garment": {"61", "62"},
    "shoe": {"64"}, "footwear": {"64"},
    "laptop": {"84"}, "computer": {"84"}, "pump": {"84"}, "bearing": {"84"}, "machine": {"84"},
    "valve": {"84"},
    "battery": {"85"}, "integrated circuit": {"85"}, "semiconductor": {"85"}, "capacitor": {"85"},
    "led": {"85", "94"}, "cable": {"85"}, "pcb": {"85"}, "printed circuit": {"85"},
    "smartphone": {"85"}, "motor": {"85"}, "transformer": {"85"},
    "screw": {"73"}, "bolt": {"73"}, "steel pipe": {"73"}, "steel": {"72", "73"},
    "aluminium": {"76"}, "aluminum": {"76"},
    "plastic": {"39"}, "resin": {"39"}, "polyethylene": {"39"},
    "tyre": {"40"}, "tire": {"40"}, "rubber": {"40"},
    "tea": {"09"}, "coffee": {"09"}, "rice": {"10"},
    "furniture": {"94"}, "chair": {"94"}, "toy": {"95"},
    "bicycle": {"87"}, "car part": {"87"}, "brake": {"87"},
    "lens": {"90"}, "sensor": {"90", "85"},
}
