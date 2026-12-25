"""In which language somebody has written, where that is plain to see.

A language model can tell as well, and for all other languages it has to. But most of what it gets from us is in
English, or in the language of somebody's screen, and in one to three of a hundred answers a small model followed that
instead of the question. So where a few words settle it, the model is told.

Nothing here has to be complete. Without an answer, the model decides.
"""

import re
import unicodedata

from app.core.language import Language

# Names of tasks and documents are often in another language than the message about them.
_QUOTED = re.compile(r"“[^”]*”|„[^“”]*[“”]|«[^»]*»|\"[^\"]*\"|`[^`]*`|\S+(?:@|://)\S+")
_APOSTROPHES = re.compile("[’ʻʼ'`´]")
_WORD = re.compile(r"[^\W\d_]+(?:‘[^\W\d_]+)*")
# Most of a longer text is often something that they have copied.
_MOST_WORDS = 60


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


# What is as common in another language ("a", "in", "me", "no"), or an abbreviation ("IT"), is missing.
_ENGLISH = _words("""
    the and of for with from about is are were been does did have could should would can not any every some
    what which who whose when where why how whats whos dont doesnt isnt lets
    my our your their this that these those there please
    today tomorrow yesterday week overdue due done new next last
    task tasks show find create give tell close open add make change assign write explain summarize translate need
""")
_OTHER_LATIN = _words("""
    el la los las un una del que por para está están cómo quién cuál le les des du sont pour avec dans
    der die das den und ist sind für mit von nicht wer não são uma het een niet voor için
""")

_RUSSIAN = _words("""
    в на и не что чего чем как какой какая какое какие каких кто кому кого кем где когда куда почему зачем сколько
    для по из за под от до при или к ко с со об мне меня мой моя моё мое мои моей моих нам нас наш наша наше наши нашей
    вам ваш это эта этот эти этой этого все всё всех есть нет ли же уже ещё еще только сегодня завтра вчера сейчас
    нужно надо можно нельзя пожалуйста спасибо
    покажи покажите создай создайте найди найдите закрой закройте открой откройте добавь добавьте напиши напишите
    расскажи расскажите назначь назначьте измени измените поставь поставьте сделай сделайте отмени отмените
    перенеси перенесите напомни напомните объясни объясните
""")
# With any ending. "ы" and "щ" do not exist in Uzbek.
_RUSSIAN_PARTS = re.compile(r"[ыщ]|^(?:задач|просроч|сотрудник|срочн|заметк|коллег)")
_OTHER_CYRILLIC = re.compile("[әңөұүһіїєґӣӯҷјљњћђџ]")

# Uzbek is written in two alphabets, and often without the apostrophes. So this is in Latin letters without them.
_UZBEK = _words("""
    uchun qaysi nima nimalar nimani nimaga nega qanday qanaqa qancha nechta kimga kimda kimni kimning kimlar
    menga meni mening menda bizga bizni bizning bizda uning ularga ularning
    yoki bilan yoq bormi yoqmi kerak kerakmi qachon qayerda qayerga qani haqida boyicha
    keyin oldin avval bugun bugungi ertaga ertangi kecha kechagi hozir hozirgi yangi yangilik yangiliklar
    hamma hammasi barcha barchasi faqat iltimos rahmat ayting yozing yozib qoshing yoping
""")
_UZBEK_PARTS = re.compile(
    r"^(?:vazifa|mijoz|jamoa|muddat|hujjat|xodim|izoh|topshiri|shoshilinch|tugalla|bajar|hamkasb|qollanma"
    r"|yarat|korsat|qidir|ozgartir|ochir|tugat|tuzat|belgila|yubor|eslat|biriktir|tayinla|ishlama|ishlay|kechik)"
)
# As in the words for "yes, right", but neither "photo's" and "o'clock" nor "O'Brien" and the island of Oahu.
_UZBEK_LETTERS = re.compile(r"[OoGg]‘(?!(?:s|d|ll|re|ve|m|clock|ahu)\b)[a-z]|[ўқғҳЎҚҒҲ]")
_LATIN = str.maketrans(
    {
        **dict(zip("абвгдезийклмнопрстуфхэғқҳў", "abvgdeziyklmnoprstufxegqho", strict=True)),
        **dict.fromkeys("ъь‘", ""),
        "ё": "yo",
        "ж": "j",
        "ц": "ts",
        "ч": "ch",
        "ш": "sh",
        "ю": "yu",
        "я": "ya",
    }
)


def written_in(text: str) -> Language | None:
    text = _APOSTROPHES.sub("‘", _QUOTED.sub(" ", unicodedata.normalize("NFC", text)))
    written = _WORD.findall(text)
    words = {word.casefold() for word in written}
    if len(written) > _MOST_WORDS or words & _OTHER_LATIN or any(map(_OTHER_CYRILLIC.search, words)):
        return None

    russian = {word for word in words if word in _RUSSIAN or _RUSSIAN_PARTS.search(word)}
    uzbek = {word.casefold() for word in written if _UZBEK_LETTERS.search(word) or _is_uzbek(word)} - russian
    signs: dict[Language, int] = {
        "en": sum(word.replace("‘", "") in _ENGLISH for word in words),
        "ru": len(russian),
        "uz": len(uzbek),
    }
    language, second, _ = sorted(signs, key=lambda each: -signs[each])
    if signs[second] > 1 or signs[second] == signs[language]:
        # Two languages, such as a question about a letter.
        return None
    if language == "en" and signs[language] == 1:
        # That can be a part of a name, such as "Law Office of Lindqvist".
        return None
    return language


def _is_uzbek(word: str) -> bool:
    plain = word.casefold().translate(_LATIN)
    return plain in _UZBEK or bool(_UZBEK_PARTS.search(plain))
