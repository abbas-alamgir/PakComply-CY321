"""
Mode B of the policy analyzer (BUILD_SPEC 8.5): weighted keyword and regex
patterns per item, in English and Urdu. An item is ``present`` at weight 2 or
more, ``unclear`` at 1, and ``missing`` at 0.
"""
import re

# The 9 items of s.7(1), in order (a) to (i).
NOTICE_ITEMS = [
    'data_collected', 'legal_basis_and_retention', 'data_source', 'cross_border_transfers',
    'rights_and_contact', 'third_parties', 'restriction_choices', 'obligatory_or_voluntary',
    'refusal_consequences',
]
EXTRA_ITEMS = ['withdrawal_of_consent', 'grievance_channel', 'children', 'sensitive_data',
               'retention_period_stated']

PRESENT_AT = 2
UNCLEAR_AT = 1

_I = re.IGNORECASE
RULES: dict[str, list[tuple[re.Pattern, int]]] = {k: [(re.compile(p, _I), w) for p, w in v] for k, v in {
    'data_collected': [
        (r'\b(we|the company) (collect|gather|obtain)s? (the following|your|personal)', 2),
        (r'\b(information|data) we collect\b', 2),
        (r'ذاتی معلومات.{0,40}جمع', 2),
        (r'\b(name|email address|phone number|cnic)\b', 1),
    ],
    'legal_basis_and_retention': [
        (r'\b(legal|lawful) basis\b', 2),
        (r'\b(retain|keep|store)s? (your )?(personal )?(data|information) (for|until)\b', 2),
        (r'قانونی بنیاد', 2),
        (r'\bretention\b', 1),
    ],
    'data_source': [
        (r'\b(directly from you|from the sources?|we (receive|obtain) (data|information) from)\b', 2),
        (r'\bsource of (the |your )?(data|information)\b', 2),
        (r'معلومات کا ذریعہ', 2),
    ],
    'cross_border_transfers': [
        (r'\boutside (of )?pakistan\b', 2),
        (r'\b(transfer|send)s? .{0,40}(abroad|other countr|another countr|internationally)', 2),
        (r'\bcross[- ]border\b', 2),
        (r'بیرون ملک', 2),
    ],
    'rights_and_contact': [
        (r'\bright to (access|correct|erase|object|request)', 2),
        (r'\b(contact (us|our data protection officer)|data protection officer)\b', 1),
        (r'آپ کے حقوق', 2),
        (r'\byour rights\b', 1),
    ],
    'third_parties': [
        (r'\b(share|disclose)s? (your )?(personal )?(data|information) with\b', 2),
        (r'\bthird parties\b', 2),
        (r'تیسرے فریق', 2),
        (r'\bservice providers?\b', 1),
    ],
    'restriction_choices': [
        (r'\b(restrict|limit) (the )?(processing|use)\b', 2),
        (r'\bopt[- ]out\b', 2),
        (r'پروسیسنگ کو محدود', 2),
        (r'\byour choices\b', 1),
    ],
    'obligatory_or_voluntary': [
        (r'\b(obligatory|mandatory|voluntary)\b', 2),
        (r'\b(required|optional) to provide\b', 2),
        (r'(لازمی|رضاکارانہ)', 2),
    ],
    'refusal_consequences': [
        (r"\bif you (do not|don't|refuse|decline|choose not)( to)? provide\b", 2),
        (r'\b(failure to provide|consequences? of (not providing|refusing))\b', 2),
        (r'انکار.{0,40}(نتیجہ|نتیجے)', 2),
    ],
    'withdrawal_of_consent': [(r'\bwithdraw (your )?consent\b', 2), (r'رضامندی واپس', 2)],
    'grievance_channel': [(r'\b(complaint|grievance)s?\b', 2), (r'شکایت', 2)],
    'children': [(r'\b(child|children|minors?|under the age of)\b', 2), (r'بچوں', 2)],
    'sensitive_data': [(r'\bsensitive (personal )?(data|information)\b', 2),
                       (r'\b(health|biometric|religious|financial) (data|information)\b', 2), (r'حساس', 2)],
    'retention_period_stated': [(r'\b\d+\s*(days?|months?|years?)\b', 2), (r'\d+\s*(دن|ماہ|سال)', 2)],
}.items()}


def status_for(weight: int) -> str:
    if weight >= PRESENT_AT:
        return 'present'
    return 'unclear' if weight >= UNCLEAR_AT else 'missing'
