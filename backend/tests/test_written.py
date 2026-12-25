"""In which language a message is, where it is plain to see, and no guesses where it is not."""

import pytest

from app.core.language import Language
from app.core.written import written_in


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("What is overdue in my team?", "en"),
        ("Who has time for the scanner today?", "en"),
        ("close the printer task", "en"),
        ("What's new at Bluepeak?", "en"),
        ("Create a task: Принтер не печатает", "en"),
        ("When does O’Brien Dental open, at eight o'clock?", "en"),
        ("Что просрочено в моей команде?", "ru"),
        ("ЗАКРОЙТЕ ЗАДАЧУ ПРО ПРИНТЕР", "ru"),
        ("Создайте срочную задачу для Harbor Dental: не работает сканер", "ru"),
        ("Просроченные задачи", "ru"),
        ("Закройте задачу «Move the scan folder to the new server»", "ru"),
        ("Назначьте Priya задачу Order toner", "ru"),
        ("Jamoamda qaysi vazifalarning muddati o‘tgan?", "uz"),
        ("jamoamda qaysi vazifalarning muddati otgan", "uz"),
        ("Harbor Dental uchun shoshilinch vazifa yarating: skaner ishlamayapti", "uz"),
        ("Printer ishlamayapti", "uz"),
        ("Yo'q", "uz"),
        ("Bo`limda nechta odam bor?", "uz"),
        ("“Move the scan folder to the new server” vazifasini yoping", "uz"),
        ("Жамоамда қайси вазифаларнинг муддати ўтган?", "uz"),
        ("Принтер ишламаяпти", "uz"),
        ("Янги вазифа", "uz"),
    ],
)
def test_plain_to_see(text: str, language: Language) -> None:
    assert written_in(text) == language


@pytest.mark.parametrize(
    "text",
    [
        "",
        "1022",
        "#1022",
        "Harbor Dental",
        "Law Office of Lindqvist",
        "O’Connor & O'Neill",
        "The photo's gone, Go'd",
        "Oʻahu",
        "ok",
        "Принтер",
        "dana@harbor.example https://harbor.example/what/is/the/task",
        # Other languages. The model speaks them, and we would only be in its way.
        "¿Qué tareas están atrasadas en mi equipo?",
        "Cierra la tarea Move the scan folder to the new server",
        "Welche Aufgaben sind in meinem Team überfällig?",
        "Quelles tâches sont en retard dans mon équipe ?",
        "Які завдання прострочені в моїй команді?",
        # Two languages in one message.
        "What does this say? Добрый день, у нас не работает принтер на ресепшене.",
        "Закрой задачу Move the scan folder to the new server",
        "Summarize this. " + "Мы не можем войти в почту. " * 12,
    ],
)
def test_the_model_decides(text: str) -> None:
    assert written_in(text) is None
