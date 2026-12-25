"""Uzbek in Latin letters. Endings differ with the last sound of a word, so names stand where they need none."""

WORDS: dict[str, str] = {
    # --- Signing in, people and teams ---
    "Please sign in.": "Iltimos, tizimga kiring.",
    "Your session has ended. Please sign in again.": "Seans tugadi. Iltimos, qaytadan kiring.",
    "This account is no longer active.": "Bu hisob endi faol emas.",
    "Only managers and administrators can do this.": "Buni faqat menejerlar va administratorlar qila oladi.",
    "Only administrators can do this.": "Buni faqat administratorlar qila oladi.",
    "administrator": "administrator",
    "manager": "menejer",
    "support": "qo‘llab-quvvatlash",
    "Wrong email or password.": "Pochta yoki parol noto‘g‘ri.",
    "Too many sign-in attempts. Please wait a few minutes and try again.": (
        "Kirishga juda ko‘p urinildi. Bir necha daqiqa kutib, qaytadan urinib ko‘ring."
    ),
    "Too many sign-in attempts for this account. Try again in an hour, or in a browser you used before.": (
        "Bu hisobga kirishga juda ko‘p urinildi. Bir soatdan keyin yoki avval kirgan brauzeringizda urinib ko‘ring."
    ),
    "Too many attempts. Please wait a few minutes and try again.": (
        "Juda ko‘p urinish bo‘ldi. Bir necha daqiqa kutib, qaytadan urinib ko‘ring."
    ),
    "This account is deactivated. Please contact your administrator.": (
        "Bu hisob o‘chirib qo‘yilgan. Administratorga murojaat qiling."
    ),
    "This account is deactivated. Reactivate it first.": "Bu hisob o‘chirib qo‘yilgan. Avval uni yoqing.",
    "Signed in": "Tizimga kirildi",
    "Signed out": "Tizimdan chiqildi",
    "Failed to sign in: wrong password": "Kirib bo‘lmadi: parol noto‘g‘ri",
    "A used session token was presented again; the session was ended": (
        "Ishlatib bo‘lingan seans kaliti qayta ko‘rsatildi; seans tugatildi"
    ),
    "Changed their password": "Parol o‘zgartirildi",
    "Chose a new password with a link": "Havola orqali yangi parol tanlandi",
    "Your current password is not correct.": "Hozirgi parol noto‘g‘ri.",
    "The new password must be different from the current one.": "Yangi parol hozirgisidan farq qilishi kerak.",
    "Change your own password in the settings.": "O‘z parolingizni sozlamalarda o‘zgartiring.",
    "This password is easy to guess. Take a few words that have nothing to do with each other.": (
        "Bu parolni topish oson. Bir-biriga aloqasi yo‘q bir nechta so‘z oling."
    ),
    "This link is no longer valid. Ask your administrator for a new one.": (
        "Bu havola endi ishlamaydi. Administratordan yangisini so‘rang."
    ),
    "Created a link for {name} to choose a new password": "Yangi parol uchun havola yaratildi: {name}",
    "Someone with this email already has an account.": "Bu pochta bilan hisob allaqachon ochilgan.",
    "Choose at least one team, or access to all teams.": "Kamida bitta jamoani yoki barcha jamoalarga ruxsatni tanlang.",
    "One of these teams does not exist anymore.": "Bu jamoalardan biri endi yo‘q.",
    "Invited {email} ({role})": "Taklif qilindi: {email} ({role})",
    "Withdrew the invitation for {email}": "Taklif qaytarib olindi: {email}",
    "{name} accepted the invitation": "Taklif qabul qilindi: {name}",
    "This invitation does not exist.": "Bunday taklif yo‘q.",
    "This invitation was accepted already.": "Bu taklif allaqachon qabul qilingan.",
    "This invitation is no longer valid. Ask your administrator for a new one.": (
        "Bu taklif endi ishlamaydi. Administratordan yangisini so‘rang."
    ),
    "This person does not exist.": "Bunday odam yo‘q.",
    "This person does not exist or is no longer active.": "Bunday odam yo‘q yoki hisobi endi faol emas.",
    "There is already somebody called {name}. Add something that tells you apart, such as a middle initial.": (
        "{name}: bunday ism allaqachon bor. Sizni ajratib turadigan biror narsa, masalan, otangizning ismini qo‘shing."
    ),
    "There is no colleague called “{reference}”.": "“{reference}” degan hamkasb yo‘q.",
    "“{reference}” could be: {names}. Which one?": (
        "“{reference}” quyidagilardan biri bo‘lishi mumkin: {names}. Qaysi biri?"
    ),
    "Changed their name from {former} to {name}": "Ism o‘zgartirildi: {former} → {name}",
    "Changed {name}: {fields:;}": "{name}, o‘zgartirildi: {fields:;}",
    "Signed {name} out everywhere": "Barcha seanslar tugatildi: {name}",
    "You cannot take away your own access. Another administrator can.": (
        "O‘zingizning huquqingizni olib qo‘ya olmaysiz. Buni boshqa administrator qila oladi."
    ),
    "There has to be at least one active administrator.": "Kamida bitta faol administrator bo‘lishi kerak.",
    "role: {role}": "roli: {role}",
    "job title: {title}": "lavozimi: {title}",
    "name: {name}": "ismi: {name}",
    "teams: {names}": "jamoalari: {names}",
    "no team": "jamoasiz",
    "reactivated": "hisobi yoqildi",
    "deactivated": "hisobi o‘chirib qo‘yildi",
    "sees all teams": "barcha jamoalarni ko‘radi",
    "sees only their own teams": "faqat o‘z jamoalarini ko‘radi",
    "Created the team {name}": "Jamoa yaratildi: {name}",
    "Changed the team {name}": "Jamoa o‘zgartirildi: {name}",
    "Deleted the team {name}": "Jamoa o‘chirildi: {name}",
    "This team does not exist.": "Bunday jamoa yo‘q.",
    "There is already a team with this name.": "Bunday nomli jamoa allaqachon bor.",
    "This team still has {what}. Choose another team there first.": (
        "Bu jamoada hali quyidagilar bor: {what}. Avval ularga boshqa jamoani tanlang."
    ),
    "There is no team called “{name}”. The teams are: {names}.": "“{name}” degan jamoa yo‘q. Mavjud jamoalar: {names}.",
    "You can only choose a team that you belong to.": "Faqat o‘zingiz a’zo bo‘lgan jamoani tanlay olasiz.",
    # --- Input that cannot be used ---
    "Some fields need attention.": "Belgilangan maydonlarni tekshiring.",
    "This is missing.": "Buni to‘ldirish kerak.",
    "This cannot be empty.": "Bu maydon bo‘sh qolmasligi kerak.",
    "Please use at least {length} characters.": "Kamida {length} ta belgi yozing.",
    "Please use at most {length:,} characters.": "Ko‘pi bilan {length:,} ta belgi yozing.",
    "At most {length} are possible.": "Ko‘pi bilan {length} ta bo‘lishi mumkin.",
    "This has to be at least {limit:,}.": "Eng kam qiymat: {limit:,}.",
    "This can be at most {limit:,}.": "Eng katta qiymat: {limit:,}.",
    "This field is not known.": "Bunday maydon yo‘q.",
    "This is not a date like 2026-01-31.": "Bu 2026-01-31 ko‘rinishidagi sana emas.",
    "This does not look like an email address.": "Bu pochta manziliga o‘xshamaydi.",
    "This does not look like the address of a website.": "Bu sayt manziliga o‘xshamaydi.",
    "This is not possible here.": "Bu yerda buning iloji yo‘q.",
    "This does not exist.": "Topilmadi.",
    "Unknown time zone. Use a name like America/New_York.": (
        "Noma’lum vaqt mintaqasi. America/New_York kabi nom yozing."
    ),
    "The database does not know the time zone {name}. Choose another one nearby.": (
        "Ma’lumotlar bazasi {name} vaqt mintaqasini bilmaydi. Yaqinroq boshqasini tanlang."
    ),
    "The text contains a character that cannot be stored (NUL).": "Matnda saqlab bo‘lmaydigan belgi (NUL) bor.",
    "The address contains a character that is not allowed.": "Manzilda ruxsat etilmagan belgi bor.",
    "This request is too large.": "Bu so‘rov juda katta.",
    "Give both entity_type and entity_id, or neither.": (
        "entity_type va entity_id ikkalasini birga bering yoki hech birini bermang."
    ),
    "The time needs a time zone, for example 2026-01-31T09:00:00Z.": (
        "Vaqt mintaqasi bilan yozilishi kerak, masalan: 2026-01-31T09:00:00Z."
    ),
    "The {field} cannot be empty.": "“{field}” maydoni bo‘sh qolmasligi kerak.",
    "Somebody else has saved something else since you began.": (
        "Siz o‘zgartirayotgan paytda boshqa kimdir boshqa o‘zgarishlarni saqlab qo‘ydi."
    ),
    # --- When something does not work ---
    "Something went wrong on our side. Please try again.": "Bizning tomonda xatolik yuz berdi. Qaytadan urinib ko‘ring.",
    "Something went wrong on our side. Please try again. Reference: {id}": (
        "Bizning tomonda xatolik yuz berdi. Qaytadan urinib ko‘ring. Xato kodi: {id}"
    ),
    "Too many connections. Please wait a minute.": "Ulanishlar juda ko‘p. Bir daqiqa kuting.",
    "System": "Tizim",
    "Assistant, for {name}": "Yordamchi ({name})",
    "Workflow, started by {name}": "Jarayon (ishga tushirgan: {name})",
    # --- The assistant ---
    "You are sending messages very quickly. Please wait a moment.": "Xabarlarni juda tez yuboryapsiz. Biroz kuting.",
    "I can’t help with this request. If you think that is a mistake, please phrase it differently.": (
        "Bu iltimosda yordam bera olmayman. Bu xato deb o‘ylasangiz, boshqacha so‘z bilan yozib ko‘ring."
    ),
    "The assistant is still working in this conversation. Wait for it to finish, or stop it first.": (
        "Yordamchi bu suhbatda hali ishlayapti. Tugashini kuting yoki avval uni to‘xtating."
    ),
    "Several actions are waiting for your OK. Please answer on each card.": (
        "Bir nechta amal ruxsatingizni kutyapti. Har bir kartochkada javob bering."
    ),
    "What you may do here has changed, so the assistant stopped. Please ask again.": (
        "Huquqlaringiz o‘zgardi, shuning uchun yordamchi to‘xtadi. Qaytadan so‘rang."
    ),
    "This took too long, so the assistant stopped.": "Bu juda uzoq davom etdi, shuning uchun yordamchi to‘xtadi.",
    "This took too long, so the assistant stopped. You can ask it to go on.": (
        "Bu juda uzoq davom etdi, shuning uchun yordamchi to‘xtadi. Davom ettirishni so‘rashingiz mumkin."
    ),
    "This conversation has become very long. Please start a new one.": "Suhbat juda uzun bo‘lib ketdi. Yangisini boshlang.",
    "This conversation has been deleted.": "Bu suhbat o‘chirilgan.",
    "There is nothing to try again.": "Qayta uriniladigan narsa yo‘q.",
    "This was decided already.": "Bu haqda qaror allaqachon qabul qilingan.",
    "There is no tool called {name}.": "{name} degan amal yo‘q.",
    "There is no tool called {names}.": "Bunday amallar yo‘q: {names}.",
    "Not allowed": "Ruxsat yo‘q",
    "Changed since you were asked": "So‘ralganidan keyin o‘zgargan",
    "Test run, nothing changed": "Sinov, hech narsa o‘zgarmadi",
    "Invalid input. {problems:;}": "Ma’lumot noto‘g‘ri. {problems:;}",
    "This did not work because of a technical problem in the application.": (
        "Ilovadagi texnik nosozlik tufayli bu ish bajarilmadi."
    ),
    "The assistant is not set up yet. An administrator needs to add an API key.": (
        "Yordamchi hali sozlanmagan. Administrator API kalitini qo‘shishi kerak."
    ),
    "The AI service is busy right now. Please try again in a moment.": (
        "Sun’iy intellekt xizmati hozir band. Birozdan keyin urinib ko‘ring."
    ),
    "The AI service could not be reached. Please try again in a moment.": (
        "Sun’iy intellekt xizmati javob bermayapti. Birozdan keyin urinib ko‘ring."
    ),
    "The AI service rejected our access. An administrator needs to check the API key.": (
        "Sun’iy intellekt xizmati ruxsat bermadi. Administrator API kalitini tekshirishi kerak."
    ),
    "The AI account has no credit left. An administrator needs to add some.": (
        "Sun’iy intellekt xizmati hisobida mablag‘ tugadi. Administrator hisobni to‘ldirishi kerak."
    ),
    "The AI service could not process this request.": "Sun’iy intellekt xizmati bu so‘rovni bajara olmadi.",
    "The company's budget for the assistant is used up for this month. An administrator can raise it.": (
        "Kompaniyaning yordamchi uchun shu oylik budjeti tugadi. Administrator uni oshirishi mumkin."
    ),
    "You have used up your budget for the assistant. It counts the last 24 hours, so try again a little later.": (
        "Yordamchi uchun budjetingiz tugadi. Oxirgi 24 soat hisobga olinadi, shuning uchun keyinroq urinib ko‘ring."
    ),
    "This conversation does not exist.": "Bunday suhbat yo‘q.",
    "This message does not exist.": "Bunday xabar yo‘q.",
    "This action does not exist.": "Bunday amal yo‘q.",
    "Only answers of the assistant can be rated.": "Faqat yordamchining javobini baholash mumkin.",
    "Deleted a conversation with the assistant": "Yordamchi bilan suhbat o‘chirildi",
    "Searched all conversations for “{search}”": "Barcha suhbatlardan qidirildi: “{search}”",
    "Read a conversation of {name}": "Boshqaning suhbati o‘qildi: {name}",
    # --- Speaking ---
    "You are already speaking with the assistant in another tab.": (
        "Siz yordamchi bilan boshqa oynada allaqachon gaplashyapsiz."
    ),
    "I could not hear you, because the speech service does not answer. Please try again, or type.": (
        "Sizni eshitib bo‘lmadi: nutqni tanish xizmati javob bermayapti. Qaytadan urinib ko‘ring yoki yozing."
    ),
    "The browser sent something unexpected.": "Brauzer tushunarsiz narsa yubordi.",
    "You are faster than I am. Please wait a moment.": "Juda tez bo‘lib ketdi. Biroz kuting.",
    "You are speaking to me very often. Please wait a moment.": "Ketma-ket juda ko‘p gapirildi. Biroz kuting.",
    # --- How the assistant is set up ---
    "What is overdue in my team?": "Jamoamda nimalarning muddati o‘tgan?",
    "Catch me up on …": "Yangiliklarni ayting: …",
    "How do we unlock an account?": "Hisobni qanday blokdan chiqaramiz?",
    "Create a task for …": "Vazifa yarating: …",
    "Built in": "Dastlabki",
    "Edited the draft of version {version}": "{version}-versiya qoralamasi o‘zgartirildi",
    "Discarded the draft of version {version}": "{version}-versiya qoralamasi o‘chirildi",
    "Published version {version} of the assistant": "Yordamchining {version}-versiyasi e’lon qilindi",
    "Published version {version} of the assistant: {note}": "Yordamchining {version}-versiyasi e’lon qilindi: {note}",
    "Back to version {version}": "{version}-versiyaga qaytish",
    "Back to the built-in version": "Dastlabki versiyaga qaytish",
    "This version does not exist.": "Bunday versiya yo‘q.",
    "There is a draft already. Publish or discard it first.": (
        "Qoralama allaqachon bor. Avval uni e’lon qiling yoki o‘chiring."
    ),
    "There is no draft.": "Qoralama yo‘q.",
    "Somebody else has just started a draft.": "Hozirgina boshqa kimdir qoralama boshladi.",
    "off": "o‘chirilgan",
    "asks first": "avval so‘raydi",
    "on its own": "o‘zi bajaradi",
    "“{tool}” for {who}: {permission}": "“{tool}”, “{who}” roli uchun: {permission}",
    "“{tool}” only for {who}: {permission}": "“{tool}”, faqat {who} uchun: {permission}",
    "“{tool}” only for {who}: {permission} ({reason})": "“{tool}”, faqat {who} uchun: {permission} ({reason})",
    "“{tool}” for {who}: the exception was removed": "“{tool}”, {who} uchun: istisno olib tashlandi",
    "This tool does not exist.": "Bunday amal yo‘q.",
    "This exception does not exist anymore.": "Bu istisno endi yo‘q.",
    "company name": "kompaniya nomi",
    "company description": "kompaniya tavsifi",
    "monthly budget": "oylik budjet",
    "daily budget per person": "bir kishining kunlik budjeti",
    "days that conversations are kept": "suhbatlar necha kun saqlanishi",
    "{setting} {value}": "{setting}: {value}",
    "removed": "olib tashlandi",
    "Changed the settings: {changes}": "Sozlamalar o‘zgartirildi: {changes}",
    "The company needs a name.": "Kompaniyaning nomi bo‘lishi kerak.",
    # --- Clients ---
    "onboarding": "ulanmoqda",
    "active": "faol",
    "paused": "to‘xtatib turilgan",
    "ended": "sobiq",
    "name": "nomi",
    "team": "jamoa",
    "other names": "boshqa nomlari",
    "status": "holati",
    "industry": "soha",
    "location": "joyi",
    "website": "sayti",
    "plan": "tarif",
    "response time": "javob berish vaqti",
    "description": "tavsif",
    "account manager": "mijoz menejeri",
    "contract": "shartnoma",
    "Added the client {name}": "Mijoz qo‘shildi: {name}",
    "Changed {name}: {fields}": "{name} mijozi o‘zgartirildi: {fields}",
    "Added the contact {name} at {client}": "Kontakt qo‘shildi: {name} ({client})",
    "Changed the contact {name} at {client}": "Kontakt o‘zgartirildi: {name} ({client})",
    "Removed the contact {name} from {client}": "Kontakt o‘chirildi: {name} ({client})",
    "This client does not exist, or belongs to another team.": "Bunday mijoz yo‘q yoki u boshqa jamoaga tegishli.",
    "There is no client called “{name}” in your teams.": "Jamoalaringizda “{name}” degan mijoz yo‘q.",
    "“{name}” could be: {names}. Which one?": "“{name}” quyidagilardan biri bo‘lishi mumkin: {names}. Qaysi biri?",
    "This contact does not exist anymore.": "Bu kontakt endi yo‘q.",
    "This account manager does not exist or is no longer active.": "Bunday mijoz menejeri yo‘q yoki hisobi endi faol emas.",
    "This team already has a client with this name.": "Bu jamoada bunday nomli mijoz allaqachon bor.",
    # --- Tasks ---
    "open": "ochiq",
    "in progress": "bajarilmoqda",
    "waiting": "kutilmoqda",
    "done": "bajarilgan",
    "cancelled": "bekor qilingan",
    "urgent": "shoshilinch",
    "high": "yuqori",
    "normal": "oddiy",
    "low": "past",
    "incident": "nosozlik",
    "request": "so‘rov",
    "follow up": "qayta bog‘lanish",
    "internal": "ichki ish",
    "title": "nomi",
    "kind": "turi",
    "priority": "muhimligi",
    "This task does not exist, or belongs to another team.": "Bunday vazifa yo‘q yoki u boshqa jamoaga tegishli.",
    "Which team is this for? {names}": "Bu qaysi jamoa uchun? {names}",
    "There is no team yet, and every task belongs to one. Administrators create teams under Administration → People.": (
        "Hali jamoa yo‘q, har bir vazifa esa biror jamoaga tegishli bo‘ladi. "
        "Administratorlar jamoalarni “Boshqaruv → Odamlar” bo‘limida yaratadi."
    ),
    "You do not belong to a team yet. Ask your administrator.": "Siz hali hech bir jamoada emassiz. Administratorga ayting.",
    "Only the team that this task belongs to can move it.": (
        "Vazifani boshqa jamoaga faqat u tegishli bo‘lgan jamoa o‘tkaza oladi."
    ),
    "This comment does not exist anymore.": "Bu izoh endi yo‘q.",
    "You can only change your own comments.": "Faqat o‘z izohlaringizni o‘zgartira olasiz.",
    "Created task #{number}: {title}": "#{number} vazifasi yaratildi: {title}",
    "Created task #{number} for {client}: {title}": "{client} uchun #{number} vazifasi yaratildi: {title}",
    "Changed task #{number}: {changes}": "#{number} vazifasi o‘zgartirildi: {changes}",
    "Closed task #{number} as {status}: {title}": "#{number} vazifasi yopildi ({status}): {title}",
    "Gave task #{number} to {team}: {title}": "#{number} vazifasi boshqa jamoaga berildi ({team}): {title}",
    "Commented on task #{number}: {excerpt}": "#{number} vazifasiga izoh: {excerpt}",
    "Corrected a comment on task #{number}: {excerpt}": "#{number} vazifasidagi izoh tuzatildi: {excerpt}",
    "{who} commented on #{number}": "{who}: #{number} vazifasiga izoh",
    "{who} gave you #{number}": "{who} sizga #{number} vazifasini berdi",
    "#{number} is {status}": "#{number}: {status}",
    "status {status}": "holati: {status}",
    "priority {priority}": "muhimligi: {priority}",
    "due {day}": "muddati: {day}",
    "due {day:short}": "muddati: {day:short}",
    "no due date": "muddatsiz",
    "assigned to {name}": "mas’ul: {name}",
    "nobody assigned": "mas’ulsiz",
    "client {name}": "mijoz: {name}",
    "no client": "mijozsiz",
    "team {name}": "jamoa: {name}",
    "new {field}": "{field} o‘zgardi",
    # --- Knowledge base ---
    "role": "rol",
    "who can read it": "kim o‘qiy olishi",
    "Added “{title}” to the knowledge base": "“{title}” bilimlar bazasiga qo‘shildi",
    "Changed “{title}”: {what}": "“{title}” hujjati o‘zgartirildi: {what}",
    "Changed “{title}”: the text": "“{title}” hujjatining matni o‘zgartirildi",
    "Deleted “{title}” from the knowledge base": "“{title}” bilimlar bazasidan o‘chirildi",
    "“{title}” is ready": "“{title}” tayyor",
    "The assistant can answer questions from it now.": "Endi yordamchi savollarga shu hujjat asosida javob bera oladi.",
    "“{title}” could not be read": "“{title}” hujjatini o‘qib bo‘lmadi",
    "“{title}” could not be read: {message}": "“{title}” hujjatini o‘qib bo‘lmadi: {message}",
    "This document does not exist, or you do not have access to it.": "Bunday hujjat yo‘q yoki sizda unga ruxsat yo‘q.",
    "You cannot hide a document from yourself.": "Hujjatni o‘zingizdan yashira olmaysiz.",
    "This file is already in the knowledge base as “{title}”.": "Bu fayl bilimlar bazasida allaqachon bor: “{title}”.",
    "Only an administrator or the person who added the document can do this.": (
        "Buni faqat administrator yoki hujjatni qo‘shgan odam qila oladi."
    ),
    "This text is too long to be changed here. Download it, and upload the new one.": (
        "Bu matn shu yerda o‘zgartirish uchun juda uzun. Uni yuklab oling va yangisini yuklang."
    ),
    "Only texts can be changed here. Upload the new version of this file instead.": (
        "Bu yerda faqat matnlarni o‘zgartirish mumkin. Bu faylning yangi versiyasini yuklang."
    ),
    "This document is being read already.": "Bu hujjat hozir o‘qilyapti.",
    "You are uploading very many files. Please wait a minute.": "Juda ko‘p fayl yuklayapsiz. Bir daqiqa kuting.",
    "Files can be at most {megabytes} MB.": "Fayl hajmi {megabytes} MB dan oshmasligi kerak.",
    "This download link has expired. Please request the file again.": (
        "Bu havolaning muddati tugagan. Faylni qaytadan so‘rang."
    ),
    "The file is missing from the storage.": "Fayl omborda topilmadi.",
    "The file is missing from the storage. Please upload it again.": "Fayl omborda topilmadi. Uni qaytadan yuklang.",
    "Something went wrong while reading this file. Please try again.": (
        "Faylni o‘qishda xatolik yuz berdi. Qaytadan urinib ko‘ring."
    ),
    "Reading this file took too long.": "Bu faylni o‘qish juda uzoq davom etdi.",
    "Reading this file took too long. Split it into smaller files.": (
        "Bu faylni o‘qish juda uzoq davom etdi. Uni kichikroq fayllarga bo‘ling."
    ),
    "This file contains too much text. Split it into smaller files.": (
        "Bu faylda matn juda ko‘p. Uni kichikroq fayllarga bo‘ling."
    ),
    "This file type is not supported. Use PDF, Word (.docx), text, Markdown or CSV.": (
        "Bunday turdagi fayllar qabul qilinmaydi. PDF, Word (.docx), matn, Markdown yoki CSV yuklang."
    ),
    "This file is empty.": "Bu fayl bo‘sh.",
    "The content of this file does not match its {kind} extension.": "Fayl ichidagi ma’lumot {kind} kengaytmasiga mos emas.",
    "This file is damaged or too complex to read.": "Bu fayl buzilgan yoki o‘qish uchun juda murakkab.",
    "No text was found in this file.": "Bu faylda matn topilmadi.",
    "No text was found in this file. It is probably a scan; text in images cannot be read.": (
        "Bu faylda matn topilmadi. Ehtimol, bu skanerlangan hujjat, rasmdagi matnni esa o‘qib bo‘lmaydi."
    ),
    "{count} page has no text that can be read. | {count} pages have no text that can be read.": (
        "{count} ta sahifada o‘qib bo‘ladigan matn yo‘q."
    ),
    "{pages} If there is something on them, it is probably a scan; text in images cannot be read.": (
        "{pages} U yerda biror narsa bo‘lsa, ehtimol, skanerlangan rasmdir, rasmdagi matnni esa o‘qib bo‘lmaydi."
    ),
    "This CSV file has more than {most:,} rows.": "Bu CSV faylda {most:,} tadan ko‘p qator bor.",
    "This CSV file could not be read.": "Bu CSV faylni o‘qib bo‘lmadi.",
    "This text file is not saved as UTF-8. Save it as UTF-8 and upload it again.": (
        "Bu matnli fayl UTF-8 da saqlanmagan. Uni UTF-8 da saqlab, qaytadan yuklang."
    ),
    "This PDF is protected with a password. Remove the password and try again.": (
        "Bu PDF parol bilan himoyalangan. Parolni olib tashlab, qaytadan urinib ko‘ring."
    ),
    "This PDF has more than {most:,} pages. Split it into smaller files.": (
        "Bu PDF {most:,} sahifadan uzun. Uni kichikroq fayllarga bo‘ling."
    ),
    "This PDF is damaged and could not be read.": "Bu PDF buzilgan, uni o‘qib bo‘lmadi.",
    "This Word document is damaged and could not be read.": "Bu Word hujjati buzilgan, uni o‘qib bo‘lmadi.",
    "This is not a Word document.": "Bu Word hujjati emas.",
    "This file unpacks to an unreasonable size.": "Bu fayl ochilganda haddan tashqari katta bo‘lib ketadi.",
    # --- Workflows ---
    "This workflow does not exist, or you cannot start it.": "Bunday jarayon yo‘q yoki uni ishga tushira olmaysiz.",
    "This workflow does not exist.": "Bunday jarayon yo‘q.",
    "There is no workflow called “{name}”.": "“{name}” degan jarayon yo‘q.",
    "There is no workflow called “{name}”. Available: {names}.": "“{name}” degan jarayon yo‘q. Mavjudlari: {names}.",
    "There is already a workflow with this name.": "Bunday nomli jarayon allaqachon bor.",
    "One of the chosen teams does not exist anymore.": "Tanlangan jamoalardan biri endi yo‘q.",
    "Created the workflow “{name}”": "“{name}” jarayoni yaratildi",
    "Changed the workflow “{name}”": "“{name}” jarayoni o‘zgartirildi",
    "Deleted the workflow “{name}” and its runs": "“{name}” jarayoni va uning barcha ishga tushirilishlari o‘chirildi",
    "Replaced the signing secret of “{name}”": "“{name}” jarayonining imzo kaliti almashtirildi",
    "This workflow is running right now. Wait for it, or cancel the run first.": (
        "Bu jarayon hozir ishlayapti. Tugashini kuting yoki avval uni bekor qiling."
    ),
    "“{name}” has no input {unknown}. It has no inputs.": (
        "“{name}” jarayonida {unknown} maydoni yo‘q. Unda umuman maydon yo‘q."
    ),
    "“{name}” has no input {unknown}. It has: {listing}.": (
        "“{name}” jarayonida {unknown} maydoni yo‘q. Mavjudlari: {listing}."
    ),
    "The workflow “{name}” still needs: {questions}.": "“{name}” jarayoni uchun yana kerak: {questions}.",
    "{label}: choose one of {options}.": "{label}: bulardan birini tanlang: {options}.",
    "{label}: this can be at most {length:,} characters long.": "{label}: ko‘pi bilan {length:,} ta belgi bo‘lishi mumkin.",
    "{label}: this number cannot be used.": "{label}: bu son to‘g‘ri kelmaydi.",
    "{label}: “{text}” is not a number.": "{label}: “{text}” son emas.",
    "{label}: write the date like 2026-01-31.": "{label}: sanani 2026-01-31 ko‘rinishida yozing.",
    "Started the workflow “{name}”": "“{name}” jarayoni ishga tushirildi",
    "Started the workflow “{name}” for {client}": "{client} uchun “{name}” jarayoni ishga tushirildi",
    "Cancelled the workflow “{name}”": "“{name}” jarayoni bekor qilindi",
    "Tried the workflow “{name}” again": "“{name}” jarayoni qayta ishga tushirildi",
    "“{name}” is finished": "“{name}” tugadi",
    "The workflow “{name}” is finished": "“{name}” jarayoni tugadi",
    "“{name}” stopped": "“{name}” to‘xtab qoldi",
    "The workflow “{name}” stopped: {error}": "“{name}” jarayoni to‘xtab qoldi: {error}",
    "This run does not exist, or you do not have access to it.": (
        "Jarayon bunday ishga tushirilmagan yoki sizda uni ko‘rishga ruxsat yo‘q."
    ),
    "Only the person who started this run, or an administrator, can do that.": (
        "Buni faqat jarayonni ishga tushirgan odam yoki administrator qila oladi."
    ),
    "This run has finished already.": "Bu jarayon allaqachon tugagan.",
    "Only a run that failed can be tried again.": "Faqat xato bilan to‘xtagan jarayonni qayta ishga tushirish mumkin.",
    "This workflow has been switched off, or you may no longer start it.": (
        "Bu jarayon o‘chirib qo‘yilgan yoki endi uni ishga tushira olmaysiz."
    ),
    "The person who started this workflow no longer has an account.": (
        "Bu jarayonni ishga tushirgan odamning hisobi endi yo‘q."
    ),
    "Notified {count} person | Notified {count} people": "{count} kishiga xabar yuborildi",
    "Nobody to notify": "Xabar yuboriladigan odam yo‘q",
    "Added a note to {name}": "Eslatma qo‘shildi: {name}",
    "Nobody said which client this is for.": "Bu qaysi mijoz uchunligi ko‘rsatilmagan.",
    "This kind of step is not known.": "Bunday turdagi qadam yo‘q.",
    "Something unexpected went wrong.": "Kutilmagan xatolik yuz berdi.",
    "{problem} Trying again soon.": "{problem} Tez orada qayta uriniladi.",
    "{host} accepted it ({status})": "{host} qabul qildi ({status})",
    "{host} answered with status {status}.": "{host} {status} kodi bilan javob berdi.",
    "{host} did not answer in time.": "{host} vaqtida javob bermadi.",
    "{host} could not be reached.": "{host} bilan bog‘lanib bo‘lmadi.",
    "The host {host} could not be found.": "{host} manzili topilmadi.",
    "The signing secret can no longer be read, because SECRET_KEY has changed. Create a new one.": (
        "Imzo kalitini endi o‘qib bo‘lmaydi, chunki SECRET_KEY o‘zgargan. Yangisini yarating."
    ),
    "Two inputs have the same name.": "Ikki maydonning nomi bir xil.",
    "“{label}” needs at least two options to choose from.": "“{label}” uchun kamida ikkita variant kerak.",
    "“{name}” needs a team to notify.": "“{name}” qadami uchun xabar yuboriladigan jamoani tanlang.",
    "“{name}” needs to know which client's account manager to notify.": (
        "“{name}” qadami uchun menejeriga xabar yuboriladigan mijozni tanlang."
    ),
    "“{name}” needs a client, and “{key}” is not one.": "“{name}” qadamiga mijoz kerak, “{key}” esa mijoz emas.",
    "“{name}” needs a person, and “{key}” is not one.": "“{name}” qadamiga odam kerak, “{key}” esa odam emas.",
    "“{name}” depends on “{input}”, which is not an input.": (
        "“{name}” qadami “{input}” maydoniga bog‘liq, lekin bunday maydon yo‘q."
    ),
    "“{name}” uses {{{{{reference}}}}}: {problem}": "“{name}” qadamida {{{{{reference}}}}} ishlatilgan: {problem}",
    "“{key}” has no “{part}”.": "“{key}” maydonida “{part}” yo‘q.",
    "there is no input “{key}”.": "“{key}” degan maydon yo‘q.",
    "step {number} has no result “{part}”.": "{number}-qadamda “{part}” natijasi yo‘q.",
    "this step has been removed. Take it out of the text, or choose another one.": (
        "bu qadam o‘chirilgan. Uni matndan olib tashlang yoki boshqasini tanlang."
    ),
    "only the results of earlier steps can be used, for example {{{{steps.1.number}}}}.": (
        "faqat oldingi qadamlar natijasini ishlatish mumkin, masalan: {{{{steps.1.number}}}}."
    ),
    "this is not known here.": "bu yerda bu noma’lum.",
    "The address has to begin with https://": "Manzil https:// bilan boshlanishi kerak",
    "Use an address without a user name in it.": "Ichida foydalanuvchi nomi bo‘lmagan manzil yozing.",
    "The address points into a private network.": "Bu manzil ichki tarmoqqa olib boradi.",
    "This is not a valid address.": "Bu manzil noto‘g‘ri.",
    # --- What the assistant does ---
    "“{words}”": "“{words}”",
    "none": "yo‘q",
    "nobody": "hech kim",
    "nobody yet": "hali hech kim",
    "everything": "hammasi",
    "the team": "jamoa",
    "own work": "o‘z ishlari",
    "{name} (you)": "{name} (siz)",
    "{name} (all teams)": "{name} (barcha jamoalar)",
    "{count} day | {count} days": "{count} kun",
    "{count} entry | {count} entries": "{count} ta yozuv",
    "{count} task | {count} tasks": "{count} ta vazifa",
    "{count} unfinished task | {count} unfinished tasks": "{count} ta tugallanmagan vazifa",
    "{count} client | {count} clients": "{count} ta mijoz",
    "{count} client matches | {count} clients match": "{count} ta mijoz mos keldi",
    "{count} colleague | {count} colleagues": "{count} ta hamkasb",
    "{count} document | {count} documents": "{count} ta hujjat",
    "{count} workflow | {count} workflows": "{count} ta jarayon",
    "Search tasks": "Vazifalarni qidirish",
    "Search tasks: {filters}": "Vazifalarni qidirish: {filters}",
    "Finds tasks by words, client, colleague, priority or date.": (
        "Vazifalarni so‘z, mijoz, hamkasb, muhimlik yoki sana bo‘yicha topadi."
    ),
    "overdue": "muddati o‘tgan",
    "due today": "muddati bugun",
    "due within a week": "muddati bir hafta ichida",
    "for {client}": "mijoz {client}",
    "of {name}": "mas’ul {name}",
    "of the person asking": "o‘ziniki",
    "of the team {team}": "jamoa {team}",
    "{priorities:or} priority": "muhimligi {priorities:or}",
    "Read a task": "Vazifani o‘qish",
    "Read task #{number}": "#{number} vazifasini o‘qish",
    "Reads one task with its description and its comments.": "Bitta vazifani tavsifi va izohlari bilan o‘qiydi.",
    "Create a task": "Vazifa yaratish",
    "Creates a new task, for example a request from a client.": "Yangi vazifa yaratadi, masalan, mijozning so‘rovi bo‘yicha.",
    "Create the task “{title}”": "“{title}” vazifasini yaratish",
    "Create the task “{title}” for {client}": "{client} uchun “{title}” vazifasini yaratish",
    "Created": "Yaratildi",
    "Created #{number}": "#{number} yaratildi",
    "Change a task": "Vazifani o‘zgartirish",
    "Changes or closes a task, or writes a comment on it. To cancel one, it always asks first.": (
        "Vazifani o‘zgartiradi, yopadi yoki unga izoh yozadi. Vazifani bekor qilishdan oldin doim so‘raydi."
    ),
    "Change #{number} “{title}”: {fields}": "#{number} “{title}” vazifasini o‘zgartirish: {fields}",
    "Close #{number} “{title}”": "#{number} “{title}” vazifasini yopish",
    "Cancel #{number} “{title}”": "#{number} “{title}” vazifasini bekor qilish",
    "Comment on #{number} “{title}”": "#{number} “{title}” vazifasiga izoh yozish",
    "Changed #{number}": "#{number} o‘zgartirildi",
    "Commented on #{number}": "#{number} vazifasiga izoh yozildi",
    "Cancelling a task always needs your OK.": "Vazifani bekor qilish uchun doim ruxsatingiz kerak.",
    "Nothing would change: task #{number} is like that already.": (
        "Hech narsa o‘zgarmaydi: #{number} vazifasi allaqachon shunday."
    ),
    "Write the date like 2026-01-31.": "Sanani 2026-01-31 ko‘rinishida yozing.",
    "assigned to": "mas’ul",
    "due": "muddati",
    "comment": "izoh",
    "Title": "Nomi",
    "Client": "Mijoz",
    "Kind": "Turi",
    "Priority": "Muhimligi",
    "Assigned to": "Mas’ul",
    "Due": "Muddati",
    "Team": "Jamoa",
    "Description": "Tavsif",
    "Status": "Holati",
    "Comment": "Izoh",
    "Tasks": "Vazifalar",
    "Look up a client": "Mijozni topish",
    "Look up {client}": "Mijozni topish: {client}",
    "Shows the plan, the contacts, the tasks and the latest news of one client.": (
        "Bitta mijozning tarifi, kontaktlari, vazifalari va so‘nggi yangiliklarini ko‘rsatadi."
    ),
    "No client called “{name}”": "“{name}” degan mijoz yo‘q",
    "List clients": "Mijozlar ro‘yxati",
    "Search clients": "Mijozlarni qidirish",
    "Search clients: {filters}": "Mijozlarni qidirish: {filters}",
    "Finds clients by name, industry, place or status.": "Mijozlarni nomi, sohasi, joyi yoki holati bo‘yicha topadi.",
    "Look up colleagues": "Hamkasblarni qidirish",
    "Look up colleagues: {filters}": "Hamkasblarni qidirish: {filters}",
    "Says who does what, how to reach them and how many unfinished tasks they have.": (
        "Kim nima ish qilishini, u bilan qanday bog‘lanishni va nechta tugallanmagan vazifasi borligini aytadi."
    ),
    "Search the knowledge base": "Bilimlar bazasidan qidirish",
    "Search the knowledge base: {filters}": "Bilimlar bazasidan qidirish: {filters}",
    "Finds passages in your runbooks, policies, guides and client notes.": (
        "Yo‘riqnomalar, qoidalar, qo‘llanmalar va mijozlar haqidagi qaydlardan kerakli joylarni topadi."
    ),
    "Found passages in {count} document | Found passages in {count} documents": "{count} ta hujjatdan topildi",
    "Nothing found": "Hech narsa topilmadi",
    "Nothing that fits well": "Mos keladigani topilmadi",
    "Review recent activity": "So‘nggi voqealarni aytib berish",
    "Review the last {days}: {what}": "Oxirgi {days}da nima bo‘lganini aytib berish: {what}",
    "Sums up what happened lately with a client, a colleague or a team.": (
        "Mijoz, hamkasb yoki jamoada so‘nggi paytda nima bo‘lganini qisqacha aytib beradi."
    ),
    "{entries} in {days}": "{days}da {entries}",
    "Write a note": "Eslatma yozish",
    "Writes a note about a call or a visit into the activity of a client. It cannot be changed later.": (
        "Mijoz tarixiga qo‘ng‘iroq yoki tashrif haqida eslatma yozadi. Uni keyin o‘zgartirib bo‘lmaydi."
    ),
    "Write a note about {client}": "Mijoz haqida eslatma yozish: {client}",
    "Write a note for the team": "Jamoa uchun eslatma yozish",
    "Noted for {name}": "Eslatma yozildi: {name}",
    "Noted for the team": "Jamoa uchun eslatma yozildi",
    "Say which client this is about.": "Gap qaysi mijoz haqida ketayotganini ayting.",
    "About": "Kim haqida",
    "Note": "Eslatma",
    "List workflows": "Jarayonlar ro‘yxati",
    "List the internal workflows": "Ichki jarayonlar ro‘yxati",
    "Says which workflows there are, and what they need.": "Qanday jarayonlar borligini va ularga nima kerakligini aytadi.",
    "Start a workflow": "Jarayonni ishga tushirish",
    "Starts a workflow with all of its steps. If one of them sends data elsewhere, it always asks first.": (
        "Jarayonni barcha qadamlari bilan ishga tushiradi. Biror qadam boshqa tizimga ma’lumot yuborsa, doim avval so‘raydi."
    ),
    "Start the workflow “{name}”": "“{name}” jarayonini ishga tushirish",
    "Start the workflow “{name}” for {client}": "{client} uchun “{name}” jarayonini ishga tushirish",
    "Started “{name}”": "“{name}” ishga tushirildi",
    "What will happen": "Nima bo‘ladi",
    "{number}. {name} (sends data to {host})": "{number}. {name} ({host} manziliga ma’lumot yuboradi)",
    "This workflow sends data to another system: {hosts}.": "Bu jarayon boshqa tizimga ma’lumot yuboradi: {hosts}.",
}
