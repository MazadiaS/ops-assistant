import type { Texts } from "./en";

export const uz: Texts = {
  meta: {
    title: "Ops Assistant: ishni u bajaradi, ruxsatni siz berasiz",
    description:
      "Boshqa kompaniyalarning IT ishlarini yuritadiganlar uchun yordamchi. Mijozlar, vazifalar va yo‘riqnomalarni chatda yoki ovoz orqali topadi, biror narsani o‘zgartirishdan oldin so‘raydi.",
  },
  header: { language: "Til", signIn: "Kirish", open: "Yordamchini ochish" },
  hero: {
    title: ["Ishni u bajaradi.", "Ruxsatni siz berasiz."],
    text: "Ops Assistant — boshqa kompaniyalarning IT ishlarini yuritadiganlar uchun yordamchi. Unga yozing yoki gapiring: mijozlar, vazifalar va yo‘riqnomalarni o‘zi topadi, biror narsani o‘zgartirishdan oldin esa sizdan so‘raydi.",
  },
  replay: {
    label: "Yozib olingan suhbat",
    you: "Siz",
    assistant: "Yordamchi",
    states: {
      idle: "Tayyor",
      listening: "Tinglayapti",
      hearing: "Sizni eshityapti",
      transcribing: "Gapingizni yozib olyapti…",
      thinking: "O‘ylayapti…",
      working: "Qidiryapti…",
      speaking: "Gapiryapti",
      awaiting_approval: "Sizni kutyapti",
    },
    question:
      "Harbor Dental’da karta o‘qigich ishdan chiqibdi, iltimos, Marcus nomiga shoshilinch murojaat oching.",
    hear: "Tinglash",
    stop: "To‘xtatish",
    steps: "Yordamchi nima qildi",
    lookups: [
      {
        label: "Mijozni topish: Harbor Dental",
        summary: "Harbor Dental Group: 3 ta tugallanmagan vazifa",
      },
      { label: "Vazifalarni qidirish: “karta o‘qigich”, mijoz Harbor Dental", summary: "0 ta vazifa" },
      { label: "Hamkasblarni qidirish: “Marcus”", summary: "1 ta hamkasb" },
    ],
    card: {
      needsOk: "Ruxsatingiz kerak",
      title: "Harbor Dental Group uchun “Harbor Dental’dagi karta o‘qigich ishlamayapti” vazifasini yaratish",
      facts: [
        { label: "Nomi", value: "Harbor Dental’dagi karta o‘qigich ishlamayapti" },
        { label: "Mijoz", value: "Harbor Dental Group" },
        { label: "Turi", value: "nosozlik" },
        { label: "Muhimligi", value: "shoshilinch" },
        { label: "Mas’ul", value: "Marcus Oyelaran (Service Desk)" },
        { label: "Jamoa", value: "Service Desk" },
        {
          label: "Tavsif",
          value:
            "Dana Whitfield xabar berdi: Harbor Dental Group’dagi karta o‘qigich ishlamayapti. Boshqa tafsilotlar aytilmagan.",
        },
      ],
      approve: "Ruxsat berish",
      decline: "Rad etish",
      approved: "#1036 yaratildi",
      declined: "Rad etildi. Hech narsa yaratilmadi.",
      startOver: "Boshidan boshlash",
    },
    said: {
      asking: [
        "Harbor Dental Group uchun “Harbor Dental’dagi karta o‘qigich ishlamayapti” vazifasini yarataymi?",
        "Turi: nosozlik. Muhimligi: shoshilinch. Mas’ul: Marcus Oyelaran (Service Desk). Qolgani ekraningizda.",
      ],
      approved: [
        "Harbor Dental Group uchun 1036-raqamli shoshilinch murojaatni ochdim,",
        "mas’ul — Marcus Oyelaran.",
      ],
      declined: [
        "Murojaatni yaratmadim:",
        "siz uni rad etdingiz.",
        "Biror narsani, masalan, mas’ul xodimni yoki muhimligini o‘zgartirish kerak bo‘lsa, ayting.",
      ],
    },
    note: "2026-yil 25-dekabrda haqiqiy ilovada yozib olingan: bir marta ruxsat berilgan, bir marta rad etilgan. Til modeli — DeepSeek Flash, ikkala tomon uchun ham kompyuter gapiradi. Ovoz ingliz tilida, bu yerdagi matn — tarjima. Bu sahifadagi tugmalar hech narsani o‘zgartirmaydi.",
  },
  chat: {
    title: "Hamkasbingizdan so‘ragandek so‘rang",
    text: "U mijozlaringiz, vazifalaringiz va hujjatlaringiz orasidan qidiradi va har bir qadamini ko‘rsatadi. Javob yo‘riqnomadan olingan bo‘lsa, uning nomini aytadi va kerakli joyidan ochib beradi.",
    picture:
      "Chat. Yordamchi VPN haqidagi savolga “VPN connection problems” yo‘riqnomasi asosida javob beryapti.",
    facts: [
      {
        title: "Huquqlari siznikidek",
        text: "U faqat siz ko‘ra oladigan narsalarni ko‘radi, boshqa hech narsani emas. Ma’lumotlar bazasi buni yana bir bor tekshiradi.",
      },
      {
        title: "Sizning tilingizda",
        text: "Butun ilova o‘zbek, rus va ingliz tillarida ishlaydi. Qaysi tilda so‘rasangiz, o‘sha tilda javob beradi, yo‘riqnomalar inglizcha bo‘lsa ham.",
      },
      {
        title: "Sizni kutadi",
        text: "Brauzerni yopsangiz ham, javob oxirigacha yoziladi. Ruxsatingiz kerak bo‘lgan savol esa bir necha kun bo‘lsa ham kutib turadi.",
      },
    ],
  },
  voice: {
    title: "Qo‘lingiz bandmi? Gapiring",
    text: "Tugmani bosib turib gapiring yoki mikrofonni ochiq qoldirib, telefondagidek suhbatlashing. Gapingiz tugaganini o‘zi sezadi, gapini bo‘lsangiz to‘xtaydi, “yes” yoki “no” deganingizni qaroringiz deb qabul qiladi.",
    history: "Aytilgan gaplar tarixda matn bo‘lib qoladi. Ovoz saqlanmaydi.",
    language:
      "Ovozli suhbat hozircha faqat ingliz tilida: ilova bilan keladigan nutqni tanish dasturi va ovoz boshqa tillarni bilmaydi.",
    picture:
      "Telefondagi ovozli suhbat sahifasi. Yordamchi ingliz tilida uchta vazifaning muddati o‘tganini aytyapti.",
  },
  permissions: {
    title: "Qarorni prompt emas, server qabul qiladi",
    text: "Til modelini gapga ko‘ndirish mumkin. Shuning uchun bu yerda u faqat taklif qila oladi. Server sizga nima mumkinligini tekshiradi, ruxsat so‘raydi va aynan ko‘rsatgan ishini bajaradi. Shu orada biror narsa o‘zgargan bo‘lsa, hech narsa qilmaydi va qaytadan so‘raydi.",
    onItsOwn: {
      title: "O‘zi bajaradi",
      items: [
        "Mijoz yoki kontaktni topish",
        "Vazifalarni topish",
        "Hujjatlardan javob topish",
        "Nima bo‘lganini qisqacha aytish",
        "Kim bo‘shligini ko‘rish",
      ],
    },
    asksFirst: {
      title: "Avval so‘raydi",
      items: ["Vazifa yaratish yoki o‘zgartirish", "Eslatma yozish", "Jarayonni ishga tushirish"],
    },
    more: "Boshida shunday sozlangan. Administrator buni har bir rol va ayrim xodimlar uchun o‘zgartira oladi, har bir qadam esa hech kim tuzata olmaydigan jurnalga yoziladi.",
    picture:
      "Administrator bo‘limidagi ruxsatlar: har bir rol uchun yordamchi avval so‘rashi ko‘rinib turibdi.",
  },
  building: {
    title: "Pauzada nimalar bo‘ladi",
    text: "Yozuvda savolning oxirgi so‘zi bilan javobning birinchi so‘zi orasida {seconds} soniya o‘tadi. Bu vaqt mana bunga ketadi:",
    pause: {
      listens: "Gapingiz tugaganiga ishonch hosil qiladi",
      writes: "Whisper aytganingizni yozib oladi",
      thinks: "Model nimani qidirishni hal qiladi",
      looksUp: "Bazaga bir vaqtda uchta so‘rov",
      prepares: "Model murojaatni tayyorlaydi",
      speaks: "Pocket TTS gapira boshlaydi",
    },
    seconds: "s",
    here: "Bitta noutbukda",
    model: "Til modelida",
    note: "Til modelidan boshqa hammasi bitta noutbukda, Apple M1 Pro’da, grafik protsessorsiz ishladi. Faqat javob kerak bo‘lgan savollarga 2,5 dan 4,4 soniyagacha vaqt ketdi.",
    parts: {
      title: "Nimalardan tuzilgan",
      items: [
        { label: "Sahifalar", value: "Next.js 15, React 19, TypeScript, Tailwind CSS 4" },
        { label: "Server", value: "Python 3.12, FastAPI, SQLAlchemy" },
        { label: "Ma’lumotlar", value: "PostgreSQL 17, pgvector va qatorlar darajasidagi himoya, Redis" },
        {
          label: "Til modeli",
          value: "DeepSeek bilan sinalgan. Claude, OpenAI yoki o‘zingizning modelingizni ham ulash mumkin.",
        },
        { label: "Nutq", value: "Silero VAD, Whisper va Pocket TTS, o‘z serveringizda" },
        { label: "Fon ishlari", value: "ARQ" },
        { label: "Ishga tushirish", value: "Docker Compose, Nginx" },
        {
          label: "Testlar",
          value: "1100 tadan ortiq avtomatik test, ba’zilari u bilan haqiqiy brauzerda gaplashadi",
        },
      ],
    },
  },
  closing: {
    title: "Navbat sizga",
    text: "Faqat taklif bilan kiriladi. Havolani kompaniyangiz administratori yuboradi.",
  },
  footer: {
    invented: "Fernhollow IT Services, uning mijozlari va suratlardagi barcha odamlar o‘ylab topilgan.",
    voices:
      "Yozuvdagi ovozlar: Kyutai’ning [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) dasturi ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), Edinburg universitetining VCTK korpusidagi [“anna” va “paul”](https://huggingface.co/kyutai/tts-voices) ovozlari (CC BY 4.0).",
  },
};
