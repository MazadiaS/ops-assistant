"""Russian. What happened is said without the person ("Создана задача …"), because their name stands next to it."""

WORDS: dict[str, str] = {
    # --- Signing in, people and teams ---
    "Please sign in.": "Войдите, пожалуйста.",
    "Your session has ended. Please sign in again.": "Сеанс завершён. Войдите ещё раз.",
    "This account is no longer active.": "Эта учётная запись больше не активна.",
    "Only managers and administrators can do this.": "Это могут делать только менеджеры и администраторы.",
    "Only administrators can do this.": "Это могут делать только администраторы.",
    "administrator": "администратор",
    "manager": "менеджер",
    "support": "поддержка",
    "Wrong email or password.": "Неверная почта или пароль.",
    "Too many sign-in attempts. Please wait a few minutes and try again.": (
        "Слишком много попыток входа. Подождите несколько минут и попробуйте ещё раз."
    ),
    "Too many sign-in attempts for this account. Try again in an hour, or in a browser you used before.": (
        "Слишком много попыток входа в эту учётную запись. Попробуйте через час или в браузере, "
        "в котором вы уже входили."
    ),
    "Too many attempts. Please wait a few minutes and try again.": (
        "Слишком много попыток. Подождите несколько минут и попробуйте ещё раз."
    ),
    "This account is deactivated. Please contact your administrator.": (
        "Эта учётная запись отключена. Обратитесь к администратору."
    ),
    "This account is deactivated. Reactivate it first.": "Эта учётная запись отключена. Сначала включите её.",
    "Signed in": "Вход в систему",
    "Signed out": "Выход из системы",
    "Failed to sign in: wrong password": "Неудачный вход: неверный пароль",
    "A used session token was presented again; the session was ended": (
        "Повторно предъявлен использованный ключ сеанса; сеанс завершён"
    ),
    "Changed their password": "Пароль изменён",
    "Chose a new password with a link": "Новый пароль выбран по ссылке",
    "Your current password is not correct.": "Текущий пароль указан неверно.",
    "The new password must be different from the current one.": "Новый пароль должен отличаться от текущего.",
    "Change your own password in the settings.": "Свой пароль меняйте в настройках.",
    "This password is easy to guess. Take a few words that have nothing to do with each other.": (
        "Этот пароль легко угадать. Возьмите несколько слов, никак не связанных друг с другом."
    ),
    "This link is no longer valid. Ask your administrator for a new one.": (
        "Эта ссылка больше не действует. Попросите у администратора новую."
    ),
    "Created a link for {name} to choose a new password": "Создана ссылка для нового пароля: {name}",
    "Someone with this email already has an account.": "Учётная запись с такой почтой уже есть.",
    "Choose at least one team, or access to all teams.": "Выберите хотя бы одну команду или доступ ко всем командам.",
    "One of these teams does not exist anymore.": "Одной из этих команд больше нет.",
    "Invited {email} ({role})": "Создано приглашение: {email} ({role})",
    "Withdrew the invitation for {email}": "Отозвано приглашение: {email}",
    "{name} accepted the invitation": "Приглашение принято: {name}",
    "This invitation does not exist.": "Такого приглашения нет.",
    "This invitation was accepted already.": "Это приглашение уже принято.",
    "This invitation is no longer valid. Ask your administrator for a new one.": (
        "Это приглашение больше не действует. Попросите у администратора новое."
    ),
    "This person does not exist.": "Такого человека нет.",
    "This person does not exist or is no longer active.": "Такого человека нет, или его доступ закрыт.",
    "There is already somebody called {name}. Add something that tells you apart, such as a middle initial.": (
        "{name}: такое имя уже есть. Добавьте что-нибудь, что вас отличает, например отчество."
    ),
    "There is no colleague called “{reference}”.": "Коллеги с именем «{reference}» нет.",
    "“{reference}” could be: {names}. Which one?": "«{reference}» может означать: {names}. Уточните, кто именно.",
    "Changed their name from {former} to {name}": "Имя изменено: {former} → {name}",
    "Changed {name}: {fields:;}": "{name}, изменено: {fields:;}",
    "Signed {name} out everywhere": "Завершены все сеансы: {name}",
    "You cannot take away your own access. Another administrator can.": (
        "Закрыть доступ самому себе нельзя. Это может сделать другой администратор."
    ),
    "There has to be at least one active administrator.": "Нужен хотя бы один действующий администратор.",
    "role: {role}": "роль: {role}",
    "job title: {title}": "должность: {title}",
    "name: {name}": "имя: {name}",
    "teams: {names}": "команды: {names}",
    "no team": "без команды",
    "reactivated": "доступ возвращён",
    "deactivated": "доступ закрыт",
    "sees all teams": "видит все команды",
    "sees only their own teams": "видит только свои команды",
    "Created the team {name}": "Создана команда {name}",
    "Changed the team {name}": "Изменена команда {name}",
    "Deleted the team {name}": "Удалена команда {name}",
    "This team does not exist.": "Такой команды нет.",
    "There is already a team with this name.": "Команда с таким названием уже есть.",
    "This team still has {what}. Choose another team there first.": (
        "За этой командой ещё числится: {what}. Сначала выберите там другую команду."
    ),
    "There is no team called “{name}”. The teams are: {names}.": "Команды «{name}» нет. Есть такие: {names}.",
    "You can only choose a team that you belong to.": "Можно выбрать только команду, в которой вы состоите.",
    # --- Input that cannot be used ---
    "Some fields need attention.": "Проверьте отмеченные поля.",
    "This is missing.": "Это нужно заполнить.",
    "This cannot be empty.": "Это поле не может быть пустым.",
    "Please use at least {length} characters.": "Минимальная длина в символах: {length}.",
    "Please use at most {length:,} characters.": "Максимальная длина в символах: {length:,}.",
    "At most {length} are possible.": "Можно не больше {length}.",
    "This has to be at least {limit:,}.": "Нужно число не меньше {limit:,}.",
    "This can be at most {limit:,}.": "Нужно число не больше {limit:,}.",
    "This field is not known.": "Такое поле неизвестно.",
    "This is not a date like 2026-01-31.": "Это не дата вида 2026-01-31.",
    "This does not look like an email address.": "Это не похоже на адрес почты.",
    "This does not look like the address of a website.": "Это не похоже на адрес сайта.",
    "This is not possible here.": "Здесь так нельзя.",
    "This does not exist.": "Не найдено.",
    "Unknown time zone. Use a name like America/New_York.": (
        "Неизвестный часовой пояс. Нужно название вида America/New_York."
    ),
    "The database does not know the time zone {name}. Choose another one nearby.": (
        "База данных не знает часовой пояс {name}. Выберите соседний."
    ),
    "The text contains a character that cannot be stored (NUL).": (
        "В тексте есть символ, который нельзя сохранить (NUL)."
    ),
    "The address contains a character that is not allowed.": "В адресе есть недопустимый символ.",
    "This request is too large.": "Этот запрос слишком большой.",
    "Give both entity_type and entity_id, or neither.": "Укажите entity_type и entity_id вместе или не указывайте вовсе.",
    "The time needs a time zone, for example 2026-01-31T09:00:00Z.": (
        "Время нужно указать с часовым поясом, например 2026-01-31T09:00:00Z."
    ),
    "The {field} cannot be empty.": "Поле «{field}» не может быть пустым.",
    "Somebody else has saved something else since you began.": "Пока вы это меняли, кто-то сохранил другие изменения.",
    # --- When something does not work ---
    "Something went wrong on our side. Please try again.": "Что-то пошло не так на нашей стороне. Попробуйте ещё раз.",
    "Something went wrong on our side. Please try again. Reference: {id}": (
        "Что-то пошло не так на нашей стороне. Попробуйте ещё раз. Код ошибки: {id}"
    ),
    "Too many connections. Please wait a minute.": "Слишком много подключений. Подождите минуту.",
    "System": "Система",
    "Assistant, for {name}": "Ассистент ({name})",
    "Workflow, started by {name}": "Процесс (запуск: {name})",
    # --- The assistant ---
    "You are sending messages very quickly. Please wait a moment.": (
        "Вы отправляете сообщения слишком быстро. Подождите немного."
    ),
    "I can’t help with this request. If you think that is a mistake, please phrase it differently.": (
        "С этой просьбой я помочь не могу. Если это ошибка, сформулируйте её иначе."
    ),
    "The assistant is still working in this conversation. Wait for it to finish, or stop it first.": (
        "Ассистент ещё работает в этом разговоре. Дождитесь ответа или сначала остановите его."
    ),
    "Several actions are waiting for your OK. Please answer on each card.": (
        "Вашего согласия ждут несколько действий. Ответьте на каждой карточке."
    ),
    "What you may do here has changed, so the assistant stopped. Please ask again.": (
        "Ваши права изменились, поэтому ассистент остановился. Спросите ещё раз."
    ),
    "This took too long, so the assistant stopped.": "Это заняло слишком много времени, и ассистент остановился.",
    "This took too long, so the assistant stopped. You can ask it to go on.": (
        "Это заняло слишком много времени, и ассистент остановился. Можно попросить его продолжить."
    ),
    "This conversation has become very long. Please start a new one.": "Разговор стал очень длинным. Начните новый.",
    "This conversation has been deleted.": "Этот разговор удалён.",
    "There is nothing to try again.": "Повторять нечего.",
    "This was decided already.": "Решение уже принято.",
    "There is no tool called {name}.": "Действия {name} нет.",
    "There is no tool called {names}.": "Таких действий нет: {names}.",
    "Not allowed": "Не разрешено",
    "Changed since you were asked": "Изменилось после вопроса",
    "Test run, nothing changed": "Проба, ничего не изменено",
    "Invalid input. {problems:;}": "Неверные данные. {problems:;}",
    "This did not work because of a technical problem in the application.": (
        "Не получилось из-за технической ошибки в приложении."
    ),
    "The assistant is not set up yet. An administrator needs to add an API key.": (
        "Ассистент ещё не настроен. Администратор должен добавить ключ API."
    ),
    "The AI service is busy right now. Please try again in a moment.": (
        "Служба ИИ сейчас перегружена. Попробуйте чуть позже."
    ),
    "The AI service could not be reached. Please try again in a moment.": (
        "Служба ИИ не отвечает. Попробуйте чуть позже."
    ),
    "The AI service rejected our access. An administrator needs to check the API key.": (
        "Служба ИИ отказала в доступе. Администратор должен проверить ключ API."
    ),
    "The AI account has no credit left. An administrator needs to add some.": (
        "На счёте службы ИИ закончились деньги. Администратор должен его пополнить."
    ),
    "The AI service could not process this request.": "Служба ИИ не смогла обработать этот запрос.",
    "The company's budget for the assistant is used up for this month. An administrator can raise it.": (
        "Бюджет компании на ассистента в этом месяце исчерпан. Администратор может его увеличить."
    ),
    "You have used up your budget for the assistant. It counts the last 24 hours, so try again a little later.": (
        "Ваш бюджет на ассистента исчерпан. Считаются последние 24 часа, поэтому попробуйте позже."
    ),
    "This conversation does not exist.": "Такого разговора нет.",
    "This message does not exist.": "Такого сообщения нет.",
    "This action does not exist.": "Такого действия нет.",
    "Only answers of the assistant can be rated.": "Оценить можно только ответ ассистента.",
    "Deleted a conversation with the assistant": "Удалён разговор с ассистентом",
    "Searched all conversations for “{search}”": "Поиск по всем разговорам: «{search}»",
    "Read a conversation of {name}": "Прочитан чужой разговор: {name}",
    # --- Speaking ---
    "You are already speaking with the assistant in another tab.": "Вы уже говорите с ассистентом в другой вкладке.",
    "I could not hear you, because the speech service does not answer. Please try again, or type.": (
        "Не удалось вас услышать: служба распознавания речи не отвечает. Попробуйте ещё раз или напишите."
    ),
    "The browser sent something unexpected.": "Браузер прислал что-то непонятное.",
    "You are faster than I am. Please wait a moment.": "Слишком быстро. Подождите немного.",
    "You are speaking to me very often. Please wait a moment.": "Слишком много реплик подряд. Подождите немного.",
    # --- How the assistant is set up ---
    "What is overdue in my team?": "Что просрочено в моей команде?",
    "Catch me up on …": "Расскажите, что нового у …",
    "How do we unlock an account?": "Как разблокировать учётную запись?",
    "Create a task for …": "Создайте задачу для …",
    "Built in": "Встроенная",
    "Edited the draft of version {version}": "Изменён черновик версии {version}",
    "Discarded the draft of version {version}": "Удалён черновик версии {version}",
    "Published version {version} of the assistant": "Опубликована версия {version} ассистента",
    "Published version {version} of the assistant: {note}": "Опубликована версия {version} ассистента: {note}",
    "Back to version {version}": "Возврат к версии {version}",
    "Back to the built-in version": "Возврат к встроенной версии",
    "This version does not exist.": "Такой версии нет.",
    "There is a draft already. Publish or discard it first.": (
        "Черновик уже есть. Сначала опубликуйте или удалите его."
    ),
    "There is no draft.": "Черновика нет.",
    "Somebody else has just started a draft.": "Кто-то только что начал черновик.",
    "off": "выключено",
    "asks first": "сначала спрашивает",
    "on its own": "делает сам",
    "“{tool}” for {who}: {permission}": "«{tool}», роль «{who}»: {permission}",
    "“{tool}” only for {who}: {permission}": "«{tool}», только {who}: {permission}",
    "“{tool}” only for {who}: {permission} ({reason})": "«{tool}», только {who}: {permission} ({reason})",
    "“{tool}” for {who}: the exception was removed": "«{tool}», {who}: исключение удалено",
    "This tool does not exist.": "Такого действия нет.",
    "This exception does not exist anymore.": "Этого исключения больше нет.",
    "company name": "название компании",
    "company description": "описание компании",
    "monthly budget": "бюджет на месяц",
    "daily budget per person": "бюджет на человека в день",
    "days that conversations are kept": "сколько дней хранятся разговоры",
    "{setting} {value}": "{setting}: {value}",
    "removed": "убрано",
    "Changed the settings: {changes}": "Изменены настройки: {changes}",
    "The company needs a name.": "У компании должно быть название.",
    # --- Clients ---
    "onboarding": "подключается",
    "active": "активен",
    "paused": "на паузе",
    "ended": "бывший",
    "name": "название",
    "team": "команда",
    "other names": "другие названия",
    "status": "статус",
    "industry": "отрасль",
    "location": "место",
    "website": "сайт",
    "plan": "тариф",
    "response time": "время ответа",
    "description": "описание",
    "account manager": "менеджер клиента",
    "contract": "договор",
    "Added the client {name}": "Добавлен клиент {name}",
    "Changed {name}: {fields}": "Изменён клиент {name}: {fields}",
    "Added the contact {name} at {client}": "Добавлен контакт {name} ({client})",
    "Changed the contact {name} at {client}": "Изменён контакт {name} ({client})",
    "Removed the contact {name} from {client}": "Удалён контакт {name} ({client})",
    "This client does not exist, or belongs to another team.": "Такого клиента нет, или он закреплён за другой командой.",
    "There is no client called “{name}” in your teams.": "В ваших командах нет клиента «{name}».",
    "“{name}” could be: {names}. Which one?": "«{name}» может означать: {names}. Уточните, кто именно.",
    "This contact does not exist anymore.": "Этого контакта больше нет.",
    "This account manager does not exist or is no longer active.": (
        "Такого менеджера клиента нет, или его доступ закрыт."
    ),
    "This team already has a client with this name.": "У этой команды уже есть клиент с таким названием.",
    # --- Tasks ---
    "open": "открыта",
    "in progress": "в работе",
    "waiting": "ожидание",
    "done": "выполнена",
    "cancelled": "отменена",
    "urgent": "срочный",
    "high": "высокий",
    "normal": "обычный",
    "low": "низкий",
    "incident": "инцидент",
    "request": "запрос",
    "follow up": "повторный контакт",
    "internal": "внутренняя задача",
    "title": "название",
    "kind": "тип",
    "priority": "приоритет",
    "This task does not exist, or belongs to another team.": "Такой задачи нет, или она закреплена за другой командой.",
    "Which team is this for? {names}": "Для какой это команды? {names}",
    "There is no team yet, and every task belongs to one. Administrators create teams under Administration → People.": (
        "Команд пока нет, а у каждой задачи должна быть команда. "
        "Администраторы создают их в разделе «Администрирование → Люди»."
    ),
    "You do not belong to a team yet. Ask your administrator.": "Вы пока не состоите в команде. Обратитесь к администратору.",
    "Only the team that this task belongs to can move it.": "Передать задачу может только команда, за которой она закреплена.",
    "This comment does not exist anymore.": "Этого комментария больше нет.",
    "You can only change your own comments.": "Изменять можно только свои комментарии.",
    "Created task #{number}: {title}": "Создана задача #{number}: {title}",
    "Created task #{number} for {client}: {title}": "Создана задача #{number} для {client}: {title}",
    "Changed task #{number}: {changes}": "Изменена задача #{number}: {changes}",
    "Closed task #{number} as {status}: {title}": "Закрыта задача #{number} ({status}): {title}",
    "Gave task #{number} to {team}: {title}": "Задача #{number} передана другой команде ({team}): {title}",
    "Commented on task #{number}: {excerpt}": "Комментарий к задаче #{number}: {excerpt}",
    "Corrected a comment on task #{number}: {excerpt}": "Исправлен комментарий к задаче #{number}: {excerpt}",
    "{who} commented on #{number}": "{who}: комментарий к #{number}",
    "{who} gave you #{number}": "{who}: вам назначена задача #{number}",
    "#{number} is {status}": "#{number}: {status}",
    "status {status}": "статус: {status}",
    "priority {priority}": "приоритет: {priority}",
    "due {day}": "срок: {day}",
    "due {day:short}": "срок: {day:short}",
    "no due date": "без срока",
    "assigned to {name}": "исполнитель: {name}",
    "nobody assigned": "без исполнителя",
    "client {name}": "клиент: {name}",
    "no client": "без клиента",
    "team {name}": "команда {name}",
    "new {field}": "изменено: {field}",
    # --- Knowledge base ---
    "role": "роль",
    "who can read it": "кто может читать",
    "Added “{title}” to the knowledge base": "Добавлен документ «{title}»",
    "Changed “{title}”: {what}": "Изменён документ «{title}»: {what}",
    "Changed “{title}”: the text": "Изменён документ «{title}»: текст",
    "Deleted “{title}” from the knowledge base": "Удалён документ «{title}»",
    "“{title}” is ready": "Документ «{title}» готов",
    "The assistant can answer questions from it now.": "Теперь ассистент может отвечать по нему на вопросы.",
    "“{title}” could not be read": "Не удалось прочитать документ «{title}»",
    "“{title}” could not be read: {message}": "Не удалось прочитать документ «{title}»: {message}",
    "This document does not exist, or you do not have access to it.": "Такого документа нет, или у вас нет к нему доступа.",
    "You cannot hide a document from yourself.": "Скрыть документ от самого себя нельзя.",
    "This file is already in the knowledge base as “{title}”.": "Этот файл уже есть в базе знаний: «{title}».",
    "Only an administrator or the person who added the document can do this.": (
        "Это может сделать только администратор или тот, кто добавил документ."
    ),
    "This text is too long to be changed here. Download it, and upload the new one.": (
        "Этот текст слишком длинный, чтобы менять его здесь. Скачайте его и загрузите новый."
    ),
    "Only texts can be changed here. Upload the new version of this file instead.": (
        "Здесь можно менять только тексты. Загрузите новую версию этого файла."
    ),
    "This document is being read already.": "Этот документ уже обрабатывается.",
    "You are uploading very many files. Please wait a minute.": "Вы загружаете слишком много файлов. Подождите минуту.",
    "Files can be at most {megabytes} MB.": "Размер файла не может превышать {megabytes} МБ.",
    "This download link has expired. Please request the file again.": (
        "Срок действия ссылки истёк. Запросите файл ещё раз."
    ),
    "The file is missing from the storage.": "Файла нет в хранилище.",
    "The file is missing from the storage. Please upload it again.": "Файла нет в хранилище. Загрузите его ещё раз.",
    "Something went wrong while reading this file. Please try again.": (
        "При чтении этого файла что-то пошло не так. Попробуйте ещё раз."
    ),
    "Reading this file took too long.": "Чтение этого файла заняло слишком много времени.",
    "Reading this file took too long. Split it into smaller files.": (
        "Чтение этого файла заняло слишком много времени. Разделите его на файлы поменьше."
    ),
    "This file contains too much text. Split it into smaller files.": (
        "В этом файле слишком много текста. Разделите его на файлы поменьше."
    ),
    "This file type is not supported. Use PDF, Word (.docx), text, Markdown or CSV.": (
        "Файлы этого типа не поддерживаются. Подходят PDF, Word (.docx), текст, Markdown и CSV."
    ),
    "This file is empty.": "Этот файл пуст.",
    "The content of this file does not match its {kind} extension.": (
        "Содержимое этого файла не соответствует расширению {kind}."
    ),
    "This file is damaged or too complex to read.": "Этот файл повреждён или слишком сложен для чтения.",
    "No text was found in this file.": "В этом файле нет текста.",
    "No text was found in this file. It is probably a scan; text in images cannot be read.": (
        "В этом файле нет текста. Скорее всего, это скан, а текст на изображениях прочитать нельзя."
    ),
    "{count} page has no text that can be read. | {count} pages have no text that can be read.": (
        "На {count} странице нет текста, который можно прочитать. | "
        "На {count} страницах нет текста, который можно прочитать. | "
        "На {count} страницах нет текста, который можно прочитать."
    ),
    "{pages} If there is something on them, it is probably a scan; text in images cannot be read.": (
        "{pages} Если там что-то есть, то это, скорее всего, скан, а текст на изображениях прочитать нельзя."
    ),
    "This CSV file has more than {most:,} rows.": "Строк в этом файле CSV больше, чем {most:,}.",
    "This CSV file could not be read.": "Этот файл CSV не удалось прочитать.",
    "This text file is not saved as UTF-8. Save it as UTF-8 and upload it again.": (
        "Этот текстовый файл сохранён не в UTF-8. Сохраните его в UTF-8 и загрузите ещё раз."
    ),
    "This PDF is protected with a password. Remove the password and try again.": (
        "Этот PDF защищён паролем. Снимите пароль и попробуйте ещё раз."
    ),
    "This PDF has more than {most:,} pages. Split it into smaller files.": (
        "Страниц в этом PDF больше, чем {most:,}. Разделите его на файлы поменьше."
    ),
    "This PDF is damaged and could not be read.": "Этот PDF повреждён, прочитать его не удалось.",
    "This Word document is damaged and could not be read.": "Этот документ Word повреждён, прочитать его не удалось.",
    "This is not a Word document.": "Это не документ Word.",
    "This file unpacks to an unreasonable size.": "При распаковке этот файл становится неразумно большим.",
    # --- Workflows ---
    "This workflow does not exist, or you cannot start it.": "Такого процесса нет, или вам нельзя его запускать.",
    "This workflow does not exist.": "Такого процесса нет.",
    "There is no workflow called “{name}”.": "Процесса «{name}» нет.",
    "There is no workflow called “{name}”. Available: {names}.": "Процесса «{name}» нет. Доступны: {names}.",
    "There is already a workflow with this name.": "Процесс с таким названием уже есть.",
    "One of the chosen teams does not exist anymore.": "Одной из выбранных команд больше нет.",
    "Created the workflow “{name}”": "Создан процесс «{name}»",
    "Changed the workflow “{name}”": "Изменён процесс «{name}»",
    "Deleted the workflow “{name}” and its runs": "Удалён процесс «{name}» и все его запуски",
    "Replaced the signing secret of “{name}”": "Заменён ключ подписи процесса «{name}»",
    "This workflow is running right now. Wait for it, or cancel the run first.": (
        "Этот процесс сейчас выполняется. Дождитесь окончания или сначала отмените запуск."
    ),
    "“{name}” has no input {unknown}. It has no inputs.": "У процесса «{name}» нет поля {unknown}. Полей у него нет.",
    "“{name}” has no input {unknown}. It has: {listing}.": "У процесса «{name}» нет поля {unknown}. Есть такие: {listing}.",
    "The workflow “{name}” still needs: {questions}.": "Для процесса «{name}» ещё нужно указать: {questions}.",
    "{label}: choose one of {options}.": "{label}: выберите одно из: {options}.",
    "{label}: this can be at most {length:,} characters long.": "{label}: максимальная длина в символах: {length:,}.",
    "{label}: this number cannot be used.": "{label}: такое число не подходит.",
    "{label}: “{text}” is not a number.": "{label}: «{text}» — это не число.",
    "{label}: write the date like 2026-01-31.": "{label}: напишите дату в виде 2026-01-31.",
    "Started the workflow “{name}”": "Запущен процесс «{name}»",
    "Started the workflow “{name}” for {client}": "Запущен процесс «{name}» для {client}",
    "Cancelled the workflow “{name}”": "Отменён процесс «{name}»",
    "Tried the workflow “{name}” again": "Повторно запущен процесс «{name}»",
    "“{name}” is finished": "Процесс «{name}» завершён",
    "The workflow “{name}” is finished": "Процесс «{name}» завершён",
    "“{name}” stopped": "Процесс «{name}» остановился",
    "The workflow “{name}” stopped: {error}": "Процесс «{name}» остановился: {error}",
    "This run does not exist, or you do not have access to it.": "Такого запуска нет, или у вас нет к нему доступа.",
    "Only the person who started this run, or an administrator, can do that.": (
        "Это может сделать только тот, кто запустил процесс, или администратор."
    ),
    "This run has finished already.": "Этот запуск уже завершён.",
    "Only a run that failed can be tried again.": "Повторить можно только неудавшийся запуск.",
    "This workflow has been switched off, or you may no longer start it.": (
        "Этот процесс выключен, или вам больше нельзя его запускать."
    ),
    "The person who started this workflow no longer has an account.": (
        "У того, кто запустил этот процесс, больше нет учётной записи."
    ),
    "Notified {count} person | Notified {count} people": (
        "Уведомлён {count} человек | Уведомлены {count} человека | Уведомлено {count} человек"
    ),
    "Nobody to notify": "Уведомлять некого",
    "Added a note to {name}": "Добавлена заметка: {name}",
    "Nobody said which client this is for.": "Не указано, для какого это клиента.",
    "This kind of step is not known.": "Шаг такого типа неизвестен.",
    "Something unexpected went wrong.": "Произошла непредвиденная ошибка.",
    "{problem} Trying again soon.": "{problem} Скоро будет ещё одна попытка.",
    "{host} accepted it ({status})": "{host}: принято ({status})",
    "{host} answered with status {status}.": "{host}: ответ с кодом {status}.",
    "{host} did not answer in time.": "{host}: нет ответа за отведённое время.",
    "{host} could not be reached.": "{host}: не удалось подключиться.",
    "The host {host} could not be found.": "Адрес {host} не найден.",
    "The signing secret can no longer be read, because SECRET_KEY has changed. Create a new one.": (
        "Ключ подписи больше не читается, потому что изменился SECRET_KEY. Создайте новый."
    ),
    "Two inputs have the same name.": "У двух полей одинаковое имя.",
    "“{label}” needs at least two options to choose from.": "Для «{label}» нужно хотя бы два варианта на выбор.",
    "“{name}” needs a team to notify.": "Шаг «{name}»: выберите команду, которую нужно уведомить.",
    "“{name}” needs to know which client's account manager to notify.": (
        "Шаг «{name}»: выберите клиента, менеджера которого нужно уведомить."
    ),
    "“{name}” needs a client, and “{key}” is not one.": "Шагу «{name}» нужен клиент, а «{key}» — не клиент.",
    "“{name}” needs a person, and “{key}” is not one.": "Шагу «{name}» нужен человек, а «{key}» — не человек.",
    "“{name}” depends on “{input}”, which is not an input.": "Шаг «{name}» зависит от «{input}», а такого поля нет.",
    "“{name}” uses {{{{{reference}}}}}: {problem}": "Шаг «{name}» использует {{{{{reference}}}}}: {problem}",
    "“{key}” has no “{part}”.": "у «{key}» нет «{part}».",
    "there is no input “{key}”.": "поля «{key}» нет.",
    "step {number} has no result “{part}”.": "у шага {number} нет результата «{part}».",
    "this step has been removed. Take it out of the text, or choose another one.": (
        "этот шаг удалён. Уберите его из текста или выберите другой."
    ),
    "only the results of earlier steps can be used, for example {{{{steps.1.number}}}}.": (
        "можно использовать только результаты предыдущих шагов, например {{{{steps.1.number}}}}."
    ),
    "this is not known here.": "здесь это неизвестно.",
    "The address has to begin with https://": "Адрес должен начинаться с https://",
    "Use an address without a user name in it.": "Укажите адрес без имени пользователя.",
    "The address points into a private network.": "Адрес ведёт во внутреннюю сеть.",
    "This is not a valid address.": "Это неправильный адрес.",
    # --- What the assistant does ---
    "“{words}”": "«{words}»",
    "none": "нет",
    "nobody": "не назначен",
    "nobody yet": "пока не назначен",
    "everything": "всё",
    "the team": "команда",
    "own work": "своя работа",
    "{name} (you)": "{name} (вы)",
    "{name} (all teams)": "{name} (все команды)",
    "{count} day | {count} days": "{count} день | {count} дня | {count} дней",
    "{count} entry | {count} entries": "{count} запись | {count} записи | {count} записей",
    "{count} task | {count} tasks": "{count} задача | {count} задачи | {count} задач",
    "{count} unfinished task | {count} unfinished tasks": (
        "{count} незавершённая задача | {count} незавершённые задачи | {count} незавершённых задач"
    ),
    "{count} client | {count} clients": "{count} клиент | {count} клиента | {count} клиентов",
    "{count} client matches | {count} clients match": (
        "подходит {count} клиент | подходят {count} клиента | подходят {count} клиентов"
    ),
    "{count} colleague | {count} colleagues": "{count} коллега | {count} коллеги | {count} коллег",
    "{count} document | {count} documents": "{count} документ | {count} документа | {count} документов",
    "{count} workflow | {count} workflows": "{count} процесс | {count} процесса | {count} процессов",
    "Search tasks": "Найти задачи",
    "Search tasks: {filters}": "Найти задачи: {filters}",
    "Finds tasks by words, client, colleague, priority or date.": (
        "Находит задачи по словам, клиенту, коллеге, приоритету или дате."
    ),
    "overdue": "просроченные",
    "due today": "срок сегодня",
    "due within a week": "срок в течение недели",
    "for {client}": "клиент {client}",
    "of {name}": "исполнитель {name}",
    "of the person asking": "свои",
    "of the team {team}": "команда {team}",
    "{priorities:or} priority": "приоритет {priorities:or}",
    "Read a task": "Прочитать задачу",
    "Read task #{number}": "Прочитать задачу #{number}",
    "Reads one task with its description and its comments.": "Читает одну задачу с описанием и комментариями.",
    "Create a task": "Создать задачу",
    "Creates a new task, for example a request from a client.": "Создаёт новую задачу, например запрос клиента.",
    "Create the task “{title}”": "Создать задачу «{title}»",
    "Create the task “{title}” for {client}": "Создать задачу «{title}» для {client}",
    "Created": "Создано",
    "Created #{number}": "Создана задача #{number}",
    "Change a task": "Изменить задачу",
    "Changes or closes a task, or writes a comment on it. To cancel one, it always asks first.": (
        "Меняет или закрывает задачу либо пишет к ней комментарий. Прежде чем отменить задачу, всегда спрашивает."
    ),
    "Change #{number} “{title}”: {fields}": "Изменить #{number} «{title}»: {fields}",
    "Close #{number} “{title}”": "Закрыть #{number} «{title}»",
    "Cancel #{number} “{title}”": "Отменить #{number} «{title}»",
    "Comment on #{number} “{title}”": "Написать комментарий к #{number} «{title}»",
    "Changed #{number}": "Изменена задача #{number}",
    "Commented on #{number}": "Добавлен комментарий к #{number}",
    "Cancelling a task always needs your OK.": "Чтобы отменить задачу, всегда нужно ваше согласие.",
    "Nothing would change: task #{number} is like that already.": "Менять нечего: задача #{number} уже такая.",
    "Write the date like 2026-01-31.": "Напишите дату в виде 2026-01-31.",
    "assigned to": "исполнитель",
    "due": "срок",
    "comment": "комментарий",
    "Title": "Название",
    "Client": "Клиент",
    "Kind": "Тип",
    "Priority": "Приоритет",
    "Assigned to": "Исполнитель",
    "Due": "Срок",
    "Team": "Команда",
    "Description": "Описание",
    "Status": "Статус",
    "Comment": "Комментарий",
    "Tasks": "Задачи",
    "Look up a client": "Найти клиента",
    "Look up {client}": "Найти клиента {client}",
    "Shows the plan, the contacts, the tasks and the latest news of one client.": (
        "Показывает тариф, контакты, задачи и последние новости одного клиента."
    ),
    "No client called “{name}”": "Клиента «{name}» нет",
    "List clients": "Показать клиентов",
    "Search clients": "Найти клиентов",
    "Search clients: {filters}": "Найти клиентов: {filters}",
    "Finds clients by name, industry, place or status.": ("Находит клиентов по названию, отрасли, месту или статусу."),
    "Look up colleagues": "Найти коллег",
    "Look up colleagues: {filters}": "Найти коллег: {filters}",
    "Says who does what, how to reach them and how many unfinished tasks they have.": (
        "Говорит, кто чем занимается, как с ним связаться и сколько у него незавершённых задач."
    ),
    "Search the knowledge base": "Искать в базе знаний",
    "Search the knowledge base: {filters}": "Искать в базе знаний: {filters}",
    "Finds passages in your runbooks, policies, guides and client notes.": (
        "Находит нужные места в инструкциях, правилах, руководствах и заметках о клиентах."
    ),
    "Found passages in {count} document | Found passages in {count} documents": (
        "Найдено в {count} документе | Найдено в {count} документах | Найдено в {count} документах"
    ),
    "Nothing found": "Ничего не найдено",
    "Nothing that fits well": "Ничего подходящего",
    "Review recent activity": "Пересказать, что произошло",
    "Review the last {days}: {what}": "Пересказать, что произошло за {days}: {what}",
    "Sums up what happened lately with a client, a colleague or a team.": (
        "Кратко пересказывает, что произошло у клиента, коллеги или команды."
    ),
    "{entries} in {days}": "{entries} за {days}",
    "Write a note": "Записать заметку",
    "Writes a note about a call or a visit into the activity of a client. It cannot be changed later.": (
        "Записывает заметку о звонке или визите в историю клиента. Изменить её потом нельзя."
    ),
    "Write a note about {client}": "Записать заметку о клиенте {client}",
    "Write a note for the team": "Записать заметку для команды",
    "Noted for {name}": "Записана заметка: {name}",
    "Noted for the team": "Записана заметка для команды",
    "Say which client this is about.": "Скажите, о каком клиенте речь.",
    "About": "О ком",
    "Note": "Заметка",
    "List workflows": "Показать процессы",
    "List the internal workflows": "Показать внутренние процессы",
    "Says which workflows there are, and what they need.": "Говорит, какие есть процессы и что для них нужно.",
    "Start a workflow": "Запустить процесс",
    "Starts a workflow with all of its steps. If one of them sends data elsewhere, it always asks first.": (
        "Запускает процесс со всеми шагами. Если какой-то из них отправляет данные в другую систему, всегда спрашивает."
    ),
    "Start the workflow “{name}”": "Запустить процесс «{name}»",
    "Start the workflow “{name}” for {client}": "Запустить процесс «{name}» для {client}",
    "Started “{name}”": "Запущен процесс «{name}»",
    "What will happen": "Что произойдёт",
    "{number}. {name} (sends data to {host})": "{number}. {name} (отправит данные на {host})",
    "This workflow sends data to another system: {hosts}.": "Этот процесс отправляет данные в другую систему: {hosts}.",
}
