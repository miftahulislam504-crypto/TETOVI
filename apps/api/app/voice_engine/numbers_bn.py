"""Bengali number words, for the text sent to a voice (Phase 12.1).

Bengali has no rule that builds 11 to 99 from the digits: every number has its own word, so
the table below is written out. The spellings follow how the numbers are said, which is
what a voice needs. Variant spellings exist (for example ঊনত্রিশ and উনত্রিশ); the sound is
the same. The table is plain data: if a number sounds wrong, change it here.
"""
import re
from typing import Optional

_BN_DIGITS = "০১২৩৪৫৬৭৮৯"
_TO_ASCII = {ord(b): str(i) for i, b in enumerate(_BN_DIGITS)}

UNDER_100 = [
    "শূন্য", "এক", "দুই", "তিন", "চার", "পাঁচ", "ছয়", "সাত", "আট", "নয়",
    "দশ", "এগারো", "বারো", "তেরো", "চৌদ্দ", "পনেরো", "ষোলো", "সতেরো", "আঠারো", "উনিশ",
    "বিশ", "একুশ", "বাইশ", "তেইশ", "চব্বিশ", "পঁচিশ", "ছাব্বিশ", "সাতাশ", "আঠাশ", "ঊনত্রিশ",
    "ত্রিশ", "একত্রিশ", "বত্রিশ", "তেত্রিশ", "চৌত্রিশ", "পঁয়ত্রিশ", "ছত্রিশ", "সাঁইত্রিশ", "আটত্রিশ", "ঊনচল্লিশ",
    "চল্লিশ", "একচল্লিশ", "বিয়াল্লিশ", "তেতাল্লিশ", "চুয়াল্লিশ", "পঁয়তাল্লিশ", "ছেচল্লিশ", "সাতচল্লিশ", "আটচল্লিশ", "ঊনপঞ্চাশ",
    "পঞ্চাশ", "একান্ন", "বাহান্ন", "তিপ্পান্ন", "চুয়ান্ন", "পঞ্চান্ন", "ছাপ্পান্ন", "সাতান্ন", "আটান্ন", "ঊনষাট",
    "ষাট", "একষট্টি", "বাষট্টি", "তেষট্টি", "চৌষট্টি", "পঁয়ষট্টি", "ছেষট্টি", "সাতষট্টি", "আটষট্টি", "ঊনসত্তর",
    "সত্তর", "একাত্তর", "বাহাত্তর", "তিয়াত্তর", "চুয়াত্তর", "পঁচাত্তর", "ছিয়াত্তর", "সাতাত্তর", "আটাত্তর", "ঊনআশি",
    "আশি", "একাশি", "বিরাশি", "তিরাশি", "চুরাশি", "পঁচাশি", "ছিয়াশি", "সাতাশি", "অষ্টাশি", "ঊননব্বই",
    "নব্বই", "একানব্বই", "বিরানব্বই", "তিরানব্বই", "চুরানব্বই", "পঁচানব্বই", "ছিয়ানব্বই", "সাতানব্বই", "আটানব্বই", "নিরানব্বই",
]
assert len(UNDER_100) == 100

# Bengali groups large numbers as 1,00,00,000: hundred, thousand, lakh, crore.
MAX_NUMBER = 999_999_999_999  # below one hundred thousand crore


def to_ascii_digits(text: str) -> str:
    return text.translate(_TO_ASCII)


def number_words(value: int) -> str:
    """The Bengali words for a whole number from 0 up to MAX_NUMBER."""
    if value < 0 or value > MAX_NUMBER:
        raise ValueError("number out of range")
    if value < 100:
        return UNDER_100[value]
    parts = []
    crore, rest = divmod(value, 10_000_000)
    lakh, rest = divmod(rest, 100_000)
    thousand, rest = divmod(rest, 1_000)
    hundred, rest = divmod(rest, 100)
    if crore:
        parts.append(f"{number_words(crore)} কোটি")
    if lakh:
        parts.append(f"{UNDER_100[lakh]} লাখ")
    if thousand:
        parts.append(f"{UNDER_100[thousand]} হাজার")
    if hundred:
        parts.append(f"{UNDER_100[hundred]}শো")
    if rest:
        parts.append(UNDER_100[rest])
    return " ".join(parts)


def digits_words(digits: str) -> str:
    """Digit by digit, as after a decimal point: '05' is 'শূন্য পাঁচ'."""
    return " ".join(UNDER_100[int(d)] for d in digits)


def decimal_words(whole: str, fraction: str) -> str:
    return f"{number_words(int(whole))} দশমিক {digits_words(fraction)}"


_INT = re.compile(r"^\d{1,3}(?:,\d{2,3})*$|^\d+$")


def parse_int(token: str) -> Optional[int]:
    """An integer written with digits (Bengali or ASCII), commas allowed: '১,০০০' is 1000."""
    token = to_ascii_digits(token)
    if not _INT.match(token):
        return None
    value = int(token.replace(",", ""))
    return value if value <= MAX_NUMBER else None
