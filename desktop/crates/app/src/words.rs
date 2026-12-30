//! Every text of the window in English, Russian and Uzbek.

use jarvis_protocol::State;

use crate::link::Reason;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Language {
    English,
    Russian,
    Uzbek,
}

impl Language {
    pub fn from_code(code: &str) -> Language {
        match code.get(..2) {
            Some("ru") => Language::Russian,
            Some("uz") => Language::Uzbek,
            _ => Language::English,
        }
    }
}

macro_rules! words {
    ($($name:ident: $en:literal, $ru:literal, $uz:literal;)*) => {
        #[derive(Debug, Clone, Copy, PartialEq, Eq)]
        pub enum Word { $($name),* }

        impl Word {
            #[cfg(test)]
            const ALL: &[Word] = &[$(Word::$name),*];

            pub fn say(self, language: Language) -> &'static str {
                match (self, language) {
                    $((Word::$name, Language::English) => $en,
                      (Word::$name, Language::Russian) => $ru,
                      (Word::$name, Language::Uzbek) => $uz,)*
                }
            }
        }
    };
}

words! {
    Starting: "Starting", "Запускаюсь", "Ishga tushyapman";
    Sleeping: "Asleep", "Сплю", "Uxlayapman";
    Listening: "Listening", "Слушаю", "Tinglayapman";
    Thinking: "Thinking", "Думаю", "Oʻylayapman";
    Searching: "Searching", "Ищу", "Qidiryapman";
    Reading: "Reading", "Читаю", "Oʻqiyapman";
    Writing: "Writing", "Пишу", "Yozyapman";
    Remembering: "Looking it up in memory", "Вспоминаю", "Eslayapman";
    Watching: "Working with the screen", "Работаю с экраном", "Ekran bilan ishlayapman";
    Working: "Working on it", "Выполняю", "Bajaryapman";
    Speaking: "Speaking", "Говорю", "Gapiryapman";
    Locked: "Locked", "Заблокирован", "Qulflangan";
    Muted: "Microphone off", "Микрофон выключен", "Mikrofon oʻchiq";
    Stopped: "Not running", "Не работает", "Ishlamayapti";
    SendIt: "Send", "Отправить", "Yuborish";
    Placeholder: "Say it or type it", "Скажите или напишите", "Ayting yoki yozing";
    VersionLooking: "Looking for a newer version…", "Ищу новую версию…", "Yangi versiya qidirilmoqda…";
    VersionLatest: "You have the newest version.", "У вас самая новая версия.", "Sizda eng yangi versiya.";
    VersionFailed: "The update did not work. Nothing has changed; check the connection and try again.", "Обновить не получилось. Ничего не изменилось; проверьте интернет и попробуйте ещё раз.", "Yangilab boʻlmadi. Hech narsa oʻzgarmadi; internetni tekshirib, qayta urinib koʻring.";
    VersionFound: "A new version is out: JARVIS {}", "Вышла новая версия: JARVIS {}", "Yangi versiya chiqdi: JARVIS {}";
    VersionComing: "Downloading JARVIS {}", "Скачиваю JARVIS {}", "JARVIS {} yuklanmoqda";
    VersionReady: "JARVIS {} is ready. It takes over after a restart, now or next time.", "JARVIS {} готов. Он заработает после перезапуска, сейчас или в следующий раз.", "JARVIS {} tayyor. U hozir yoki keyingi safar qayta ishga tushgach ishlaydi.";
    VersionDone: "JARVIS was updated to {}.", "JARVIS обновлён до версии {}.", "JARVIS {} versiyasiga yangilandi.";
    VersionInstall: "Update now", "Обновить сейчас", "Hozir yangilash";
    VersionRestart: "Restart now", "Перезапустить сейчас", "Hozir qayta ishga tushirish";
    VersionNews: "What is new", "Что нового", "Nima yangi";
    VersionLater: "Later", "Позже", "Keyinroq";
    VersionGood: "OK", "Хорошо", "Yaxshi";
    WakeUp: "Wake JARVIS", "Разбудить JARVIS", "JARVISni uygʻotish";
    Interrupt: "Stop speaking", "Прервать ответ", "Javobni toʻxtatish";
    StopAll: "Stop everything (Ctrl+Alt+F9)", "Остановить всё (Ctrl+Alt+F9)", "Hammasini toʻxtatish (Ctrl+Alt+F9)";
    Mute: "Turn the microphone off", "Выключить микрофон", "Mikrofonni oʻchirish";
    Unmute: "Turn the microphone on", "Включить микрофон", "Mikrofonni yoqish";
    Fold: "Fold to the orb", "Свернуть в шар", "Sharga yigʻish";
    BallClicks: "One click turns the microphone off or on, two open the window", "Один клик выключает или включает микрофон, два открывают окно", "Bir marta bosish mikrofonni oʻchiradi yoki yoqadi, ikki marta oynani ochadi";
    Back: "Back", "Назад", "Orqaga";
    Add: "Add", "Добавить", "Qoʻshish";
    All: "All", "Все", "Hammasi";
    IsOn: "On", "Включено", "Yoqilgan";
    IsOff: "Off", "Выключено", "Oʻchirilgan";
    OnlyOn: "Working", "Работают", "Ishlayotgan";
    OnlyOff: "Not in use", "Не используются", "Ishlatilmayotgan";
    GiveFile: "Give JARVIS a file", "Дать JARVIS файл", "JARVISga fayl berish";
    ToChat: "Chat: show the conversation", "Чат: показать разговор", "Chat: suhbatni koʻrsatish";
    ToChatNew: "Chat: there is a new written answer", "Чат: есть новый письменный ответ", "Chat: yangi yozma javob bor";
    ToAgent: "Agent: only the orb and the buttons", "Агент: только сфера и кнопки", "Agent: faqat sfera va tugmalar";
    ChatEmpty: "The conversation will be here.", "Разговор появится здесь.", "Suhbat shu yerda koʻrinadi.";
    More: "More", "Ещё", "Yana";
    Plugins: "Plugins", "Плагины", "Plaginlar";
    ArrangeShort: "Arrange", "Разложить", "Joylash";
    AwayShort: "Hide", "Убрать", "Yashirish";
    Quit: "Quit JARVIS", "Закрыть JARVIS", "JARVISni yopish";
    Pin: "Keep above other windows", "Держать поверх других окон", "Boshqa oynalar ustida ushlash";
    Unpin: "Let other windows cover it", "Не держать поверх других окон", "Boshqa oynalar ustida ushlamaslik";
    Arrange: "Arrange the windows", "Разложить окна по местам", "Oynalarni joy-joyiga qoʻyish";
    Close: "Close this window", "Закрыть это окно", "Bu oynani yopish";
    Settings: "Settings", "Настройки", "Sozlamalar";
    Book: "Chats and tasks", "Чаты и задачи", "Suhbatlar va vazifalar";
    Chats: "Chats", "Чаты", "Suhbatlar";
    Tasks: "Tasks", "Задачи", "Vazifalar";
    Reminders: "Reminders", "Напоминания", "Eslatmalar";
    Activity: "Activity", "Журнал", "Jurnal";
    NoChats: "No chats yet.", "Чатов пока нет.", "Hozircha suhbatlar yoʻq.";
    NoTasks: "No tasks yet. Give JARVIS something longer to do and carry on with your work.",
        "Задач пока нет. Поручите JARVIS что-нибудь долгое и занимайтесь своим делом.",
        "Hozircha vazifalar yoʻq. JARVISga uzoqroq ish topshiring va oʻz ishingizni davom ettiring.";
    NoReminders: "Nothing to remind you about.", "Напоминать пока не о чем.", "Hozircha eslatadigan narsa yoʻq.";
    NoActivity: "Nothing has happened since JARVIS started.",
        "С запуска JARVIS пока ничего не произошло.",
        "JARVIS ishga tushganidan beri hech narsa boʻlmadi.";
    OnlyProblems: "Only problems", "Только сбои", "Faqat xatolar";
    BackToList: "Back to the list", "Назад к списку", "Roʻyxatga qaytish";
    Search: "Search", "Поиск", "Qidirish";
    Found: "Found", "Найдено", "Topildi";
    NothingFound: "Nothing found.", "Ничего не найдено.", "Hech narsa topilmadi.";
    Wait: "One moment…", "Минуту…", "Bir daqiqa…";
    Save: "Save", "Сохранить", "Saqlash";
    Remove: "Remove", "Удалить", "Olib tashlash";
    PickFolder: "Choose…", "Выбрать…", "Tanlash…";
    Stored: "Stored", "Сохранено", "Saqlangan";
    NotStored: "Not set", "Не задано", "Kiritilmagan";
    RemoveStored: "Remove what is stored? It cannot be brought back.",
        "Удалить сохранённое? Вернуть его будет нельзя.",
        "Saqlangani olib tashlansinmi? Uni qaytarib boʻlmaydi.";
    Cancel: "Cancel", "Отмена", "Bekor qilish";
    Continue: "Continue", "Продолжить", "Davom etish";
    Fix: "Fix", "Исправить", "Tuzatish";
    Shorten: "Shorten", "Коротко", "Qisqacha";
    Translate: "Translate", "Перевести", "Tarjima";
    Explain: "Explain", "Объяснить", "Tushuntirish";
    Reply: "Reply", "Ответить", "Javob";
    NeverOffer: "Don't show again", "Больше не показывать", "Boshqa koʻrsatilmasin";
    OfferedNoMore: "Quick actions are off", "Быстрые действия выключены", "Tezkor amallar oʻchirildi";
    OfferAgain: "To have them back, tell JARVIS “turn on quick actions”, or use Settings.",
        "Чтобы вернуть, скажите JARVIS «включи быстрые действия» или откройте настройки.",
        "Qaytarish uchun JARVISga “tezkor amallarni yoq” deng yoki sozlamalarni oching.";
    Copy: "Copy the text", "Скопировать текст", "Matnni nusxalash";
    LessonComing: "Preparing the lesson…", "Готовлю урок…", "Darsni tayyorlayapman…";
    LessonPaused: "Paused", "Пауза", "Toʻxtatib turildi";
    LessonOver: "The lesson is over", "Урок окончен", "Dars tugadi";
    StepBack: "Previous step", "Предыдущий шаг", "Oldingi qadam";
    StepOn: "Next step", "Следующий шаг", "Keyingi qadam";
    Pause: "Pause", "Приостановить", "Toʻxtatib turish";
    Repeat: "Explain this step again", "Объяснить этот шаг ещё раз", "Bu qadamni qayta tushuntirish";
    FromStart: "From the beginning", "С самого начала", "Boshidan";
    ZoomIn: "Larger", "Крупнее", "Kattaroq";
    ZoomOut: "Smaller", "Мельче", "Kichikroq";
    OwnDrawing: "Drawn by JARVIS, simplified", "Схема JARVIS, упрощённая", "JARVIS chizgan soddalashtirilgan sxema";
    FoundPicture: "Picture from Wikimedia Commons", "Картинка с Викисклада", "Wikimedia Commons rasmi";
    PicturePage: "Open the page of this picture", "Открыть страницу картинки", "Rasm sahifasini ochish";
    OtherPicture: "Show this picture", "Показать эту картинку", "Shu rasmni koʻrsatish";
    LookingForPicture: "Looking for a picture…", "Ищу картинку…", "Rasm qidiryapman…";
    ThinkingAgain: "Thinking how to put it", "Подбираю слова", "Qanday tushuntirishni oʻylayapman";
    Simpler: "Simpler", "Проще", "Soddaroq";
    Deeper: "More", "Подробнее", "Batafsil";
    GoToStep: "Go to step", "Перейти к шагу", "Qadamga oʻtish";
    CheckYourself: "Check yourself", "Проверьте себя", "Oʻzingizni sinang";
    RightAnswer: "Right", "Верно", "Toʻgʻri";
    NotThis: "Not quite", "Не совсем", "Unchalik emas";
    NextQuestion: "Next question", "Следующий вопрос", "Keyingi savol";
    Score: "Right answers", "Верных ответов", "Toʻgʻri javoblar";
    AskAboutIt: "Ask about this step", "Спросите об этом шаге", "Shu qadam haqida soʻrang";
    Attention: "attention", "внимание", "diqqat";
    Critical: "critical", "критично", "jiddiy";
    Away: "Hide; JARVIS keeps working beside the clock", "Убрать; JARVIS продолжит работать возле часов", "Yashirish; JARVIS soat yonida ishlashda davom etadi";
    AwayTold: "I am still here and go on working. My icon shows whether I am listening. Press it to bring me back; its menu closes me.",
        "Я остаюсь здесь и продолжаю работать. По значку видно, слушаю ли я. Нажмите на него, чтобы вернуть меня; закрыть меня можно в его меню.",
        "Men shu yerdaman va ishlashda davom etaman. Belgim tinglayotganimni koʻrsatadi. Qaytarish uchun uni bosing; yopish uning menyusida.";
    ShowMe: "Show JARVIS", "Показать JARVIS", "JARVISni koʻrsatish";
    Hide: "Hide", "Скрыть", "Yashirish";
    TryAgain: "Try again", "Попробовать снова", "Qayta urinish";
    Asking: "Needs your answer", "Нужен ваш ответ", "Javobingiz kerak";
    Allow: "Allow", "Разрешить", "Ruxsat berish";
    AllowLonger: "Allow until I lock or quit", "Разрешить до блокировки или выхода", "Qulflaguncha yoki chiqquncha ruxsat";
    WouldCover: "For one hour at most, without asking:", "Не дольше часа, без вопросов:", "Koʻpi bilan bir soat, soʻramasdan:";
    AskAgain: "Allowed without asking until you lock or quit. Press to be asked again:",
        "Разрешено без вопросов до блокировки или выхода. Нажмите, чтобы JARVIS снова спрашивал:",
        "Qulflaguncha yoki chiqquncha soʻramasdan ruxsat etilgan. Yana soʻrashi uchun bosing:";
    Deny: "Don't allow", "Не разрешать", "Ruxsat bermaslik";
    CannotBeUndone: "This may not be possible to undo.",
        "Возможно, это нельзя будет отменить.",
        "Buni ortga qaytarib boʻlmasligi mumkin.";
    ChangesSystem: "This changes the system or who may control it.",
        "Это меняет систему или то, кто может ею управлять.",
        "Bu tizimni yoki uni kim boshqara olishini oʻzgartiradi.";
    NoLongerAsks: "This question is no longer waiting for an answer:",
        "Этот вопрос больше не ждёт ответа:",
        "Bu savol endi javob kutmayapti:";
    NeedsApproval: "Not done. This needed your approval while the window was not connected:",
        "Не сделано. Нужно было ваше подтверждение, а окно не было подключено:",
        "Bajarilmadi. Ruxsatingiz kerak edi, lekin oyna ulanmagan edi:";
    NotFound: "The JARVIS core was not found next to this program.",
        "Рядом с программой не найдено ядро JARVIS.",
        "Dastur yonida JARVIS yadrosi topilmadi.";
    NotSetUp: "JARVIS is not set up yet. A few steps, and I can answer.",
        "JARVIS ещё не настроен. Несколько шагов, и я смогу отвечать.",
        "JARVIS hali sozlanmagan. Bir necha qadam, va javob bera olaman.";
    AlreadyRunning: "JARVIS is already open in another window. Close it there first.",
        "JARVIS уже открыт в другом окне. Сначала закройте его там.",
        "JARVIS boshqa oynada ochiq. Avval uni oʻsha yerda yoping.";
    Failed: "The JARVIS core stopped and could not be started again.",
        "Ядро JARVIS остановилось, и запустить его снова не удалось.",
        "JARVIS yadrosi toʻxtadi va uni qayta ishga tushirib boʻlmadi.";
    KeyNeeded: "The model does not accept the key. Enter a new one in Settings, under Assistant.",
        "Модель не принимает ключ. Введите новый в настройках, раздел «Ассистент».",
        "Model kalitni qabul qilmayapti. Yangisini sozlamalarda, “Yordamchi” boʻlimida kiriting.";
    Hello: "Hello, I am JARVIS", "Здравствуйте, я JARVIS", "Salom, men JARVISman";
    HelloNext: "Let me show you what I can do", "Сейчас покажу, что я умею", "Hozir nimalar qila olishimni koʻrsataman";
    SkipIntro: "Press anywhere to skip", "Нажмите в любом месте, чтобы пропустить", "Oʻtkazib yuborish uchun istalgan joyni bosing";
    IntroAgain: "Greeting again", "Приветствие ещё раз", "Salomlashuv yana";
    Tour: "What I can do", "Что я умею", "Nimalar qila olaman";
    TourTry: "Press an example to try it:", "Нажмите на пример, чтобы попробовать:", "Sinab koʻrish uchun misolni bosing:";
    TourNotReady: "The examples will work as soon as JARVIS is running:",
        "Примеры заработают, как только JARVIS запустится:",
        "Misollar JARVIS ishga tushishi bilan ishlaydi:";
    TourBack: "Back", "Назад", "Orqaga";
    TourOn: "Next", "Дальше", "Keyingi";
    TourLater: "Later", "Позже", "Keyinroq";
    TourWelcome: "Everything is set up. Look around for two minutes: each page has examples that really work.",
        "Всё настроено. Осмотритесь пару минут: на каждой странице есть примеры, и они работают по-настоящему.",
        "Hammasi sozlandi. Ikki daqiqa koʻrib chiqing: har sahifada haqiqatan ishlaydigan misollar bor.";
    TourDone: "Done", "Готово", "Tayyor";
    StepsTitle: "First steps", "Первые шаги", "Birinchi qadamlar";
    StepsText: "Try one thing in each part: press an example, or say something like it.",
        "Попробуйте по одному в каждой части: нажмите пример или скажите что-то похожее.",
        "Har bir qismdan bittasini sinab koʻring: misolni bosing yoki shunga oʻxshash narsa ayting.";
    StepsTip: "There is more on the next pages.", "На следующих страницах есть ещё.", "Keyingi sahifalarda yana bor.";
    StepsDone: "Done", "Готово", "Bajarildi";
    StepsComputerText: "Apps, windows, sound and files: you say it, I do it.",
        "Программы, окна, звук и файлы: вы говорите, я делаю.",
        "Dasturlar, oynalar, ovoz va fayllar: siz aytasiz, men bajaraman.";
    StepsWindow: "Put the browser on the left half of the screen", "Поставь браузер на левую половину экрана", "Brauzerni ekranning chap yarmiga qoʻy";
    StepsDay: "I look after your day", "Я забочусь о вашем дне", "Kuningizga gʻamxoʻrlik qilaman";
    StepsDayText: "Reminders, habits and several actions with one phrase.",
        "Напоминания, привычки и несколько действий одной фразой.",
        "Eslatmalar, odatlar va bitta ibora bilan bir nechta amal.";
    StepsHome: "When I say “I'm home”, open YouTube and turn the sound up", "Когда я скажу «Я дома», открой YouTube и сделай звук громче", "Men «Uydaman» desam, YouTube’ni och va ovozni balandlat";
    StepsSees: "I see and explain", "Я вижу и объясняю", "Koʻraman va tushuntiraman";
    StepsSeesText: "Your screen, documents, videos and the web, also as a table.",
        "Экран, документы, видео и интернет, в том числе таблицей.",
        "Ekran, hujjatlar, videolar va internet, jadval koʻrinishida ham.";
    StepsTable: "Compare the three largest cities of Uzbekistan in a table", "Сравни три крупнейших города Узбекистана в таблице", "Oʻzbekistonning uchta eng katta shahrini jadvalda taqqosla";
    StepsReach: "I am in your phone too", "Я есть и в телефоне", "Telefoningizda ham bor man";
    StepsReachText: "Talk to me from the phone and get the answers there.",
        "Говорите со мной с телефона и получайте ответы там.",
        "Telefondan men bilan gaplashing va javoblarni oʻsha yerda oling.";
    StepsPhone: "Connect the phone: open the page with the code", "Подключить телефон: открыть страницу с кодом", "Telefonni ulash: kodli sahifani ochish";
    StepsTelegram: "Connect Telegram", "Подключить Telegram", "Telegramni ulash";
    TourTalk: "Just talk to me", "Просто говорите со мной", "Men bilan shunchaki gaplashing";
    TourTalkText: "Say what you need in your own words, or type it into the line. My face shows what I am doing now:",
        "Скажите своими словами, что нужно, или напишите в строке. По моему лицу видно, чем я сейчас занят:",
        "Kerakli narsani oʻz soʻzingiz bilan ayting yoki qatorga yozing. Nima qilayotganim yuzimdan koʻrinadi:";
    TourTalkTip: "Press me to wake me, to interrupt me, or to turn the microphone off and on. Pull me to any place on the screen.",
        "Нажмите на меня, чтобы разбудить, перебить или выключить и включить микрофон. Перетащите меня в любое место экрана.",
        "Uygʻotish, gapimni boʻlish yoki mikrofonni oʻchirib-yoqish uchun meni bosing. Meni ekranning istalgan joyiga suring.";
    TourTalkTry: "Hi! Tell me something interesting", "Привет! Расскажи что-нибудь интересное", "Salom! Qiziqarli biror narsa aytib ber";
    TourComputer: "I work on the computer for you", "Работаю за вас на компьютере", "Kompyuterda siz uchun ishlayman";
    TourComputerText: "I open programs and files, change the sound and the brightness, look at the screen and explain what is on it. If you ask, I press and type in other programs myself.",
        "Открываю программы и файлы, меняю звук и яркость, смотрю на экран и объясняю, что на нём. Если попросите, сам нажимаю и печатаю в других программах.",
        "Dastur va fayllarni ochaman, ovoz va yorugʻlikni oʻzgartiraman, ekranga qarab undagini tushuntiraman. Soʻrasangiz, boshqa dasturlarda oʻzim bosaman va yozaman.";
    TourOpenApp: "Open the calculator", "Открой калькулятор", "Kalkulyatorni och";
    TourQuieter: "Turn the sound down a little", "Сделай звук немного тише", "Ovozni biroz pasaytir";
    TourOnScreen: "What is on my screen now?", "Что сейчас у меня на экране?", "Hozir ekranimda nima bor?";
    TourDarkTheme: "Open the Windows settings yourself and turn on the dark theme",
        "Сам открой параметры Windows и включи тёмную тему",
        "Windows sozlamalarini oʻzing ochib, qorongʻi mavzuni yoq";
    TourPanels: "I show it in windows", "Показываю в окнах", "Oynalarda koʻrsataman";
    TourPanelsText: "Ask to see something, and a window with live figures, a map or a text comes out of me. You can move it, stretch it and pin it above the others.",
        "Попросите что-нибудь показать, и из меня выйдет окно с живыми показателями, картой или текстом. Его можно двигать, растягивать и закреплять поверх других.",
        "Biror narsani koʻrsatishni soʻrang, mendan jonli koʻrsatkichlar, xarita yoki matnli oyna chiqadi. Uni surish, choʻzish va boshqalar ustiga mahkamlash mumkin.";
    TourPanelsTip: "Too many windows? Say “arrange the windows” or “close all windows”.",
        "Окон стало много? Скажите «разложи окна» или «закрой все окна».",
        "Oynalar koʻpaydimi? “Oynalarni joylashtir” yoki “hamma oynalarni yop” deng.";
    TourSystem: "Show how the computer is doing", "Покажи состояние компьютера", "Kompyuter holatini koʻrsat";
    TourWeather: "Show the weather in Tashkent", "Покажи погоду в Ташкенте", "Toshkentdagi ob-havoni koʻrsat";
    TourDisk: "Show what takes up space on the disk", "Покажи, что занимает место на диске", "Diskda nima joy egallaganini koʻrsat";
    TourPlanet: "Show today's earthquakes on the globe", "Покажи сегодняшние землетрясения на глобусе", "Bugungi zilzilalarni globusda koʻrsat";
    TourLessons: "I explain with pictures", "Объясняю наглядно", "Koʻrgazmali tushuntiraman";
    TourLessonsText: "Ask how something works, and I draw it step by step and tell about it. You can stop me, go back, ask for it simpler or in more detail.",
        "Спросите, как что-нибудь устроено, и я нарисую это по шагам и расскажу. Можно остановить, вернуться назад, попросить проще или подробнее.",
        "Biror narsa qanday ishlashini soʻrang, men uni qadam-baqadam chizib, aytib beraman. Toʻxtatish, orqaga qaytish, soddaroq yoki batafsilroq soʻrash mumkin.";
    TourLessonsTip: "The drawings are my own and simplified; under a picture that I found stands where it is from.",
        "Схемы рисую я сам, они упрощённые; под найденной картинкой указано, откуда она.",
        "Sxemalarni oʻzim chizaman, ular soddalashtirilgan; topilgan rasm ostida manbasi yoziladi.";
    TourEngine: "Explain with drawings how a car engine works", "Объясни наглядно, как работает двигатель машины", "Avtomobil dvigateli qanday ishlashini koʻrgazmali tushuntir";
    TourQuiz: "Give me a quiz about space", "Проведи мне викторину о космосе", "Menga koinot haqida viktorina oʻtkaz";
    TourTasks: "I remember and do things meanwhile", "Помню о делах и работаю в фоне", "Ishlarni eslab yuraman va fonda ishlayman";
    TourTasksText: "I remind you in time, repeat something every day, and do longer work while you are busy with your own.",
        "Напомню вовремя, буду повторять что-нибудь каждый день и сделаю долгую работу, пока вы заняты своим.",
        "Oʻz vaqtida eslataman, biror ishni har kuni takrorlayman va siz band boʻlganda uzoq ishni bajaraman.";
    TourTasksTip: "All tasks, reminders and chats are in the list behind the button with ticks.",
        "Все задачи, напоминания и чаты лежат в списке, он открывается кнопкой с галочками.",
        "Barcha vazifa, eslatma va suhbatlar belgili tugma ochadigan roʻyxatda turadi.";
    TourRemind: "Remind me in 10 minutes to take a break", "Напомни через 10 минут сделать перерыв", "10 daqiqadan keyin tanaffus qilishni eslat";
    TourMorning: "Tell me the weather every morning at 9", "Каждое утро в 9 рассказывай мне погоду", "Har kuni ertalab soat 9 da ob-havoni aytib ber";
    TourResearch: "Find out in the background which laptops are praised now", "Узнай в фоне, какие ноутбуки сейчас хвалят", "Fonda hozir qaysi noutbuklar maqtalayotganini bilib ber";
    TourPeople: "Messages and files", "Сообщения и файлы", "Xabarlar va fayllar";
    TourPeopleText: "I write to people in the messengers that are open on your computer, attach a file, and work with files that you give me. Put the right name into the example.",
        "Пишу людям в мессенджерах, которые есть на вашем компьютере, прикладываю файлы и работаю с файлами, которые вы дадите. В примере впишите нужное имя.",
        "Kompyuteringizdagi messenjerlarda odamlarga yozaman, fayl biriktiraman va siz bergan fayllar bilan ishlayman. Misolga oʻzingizga kerakli ismni yozing.";
    TourPeopleTip: "These examples are only written into the line. Nothing goes out until you send it, and then I ask once more, unless you allowed it.",
        "Эти примеры только впишутся в строку. Ничего не уйдёт, пока вы не отправите, и тогда я ещё раз спрошу, если вы не разрешили отправлять без вопросов.",
        "Bu misollar faqat qatorga yoziladi. Siz yubormaguningizcha hech narsa ketmaydi; soʻramasdan yuborishga ruxsat bermagan boʻlsangiz, yana bir bor soʻrayman.";
    TourMessage: "Write to Anna on Telegram: I will be there at six", "Напиши Анне в Телеграм: буду в шесть", "Telegramda Annaga yoz: soat oltida boraman";
    TourSendFile: "Send Anna the last downloaded file on Telegram", "Отправь Анне в Телеграм последний скачанный файл", "Telegramda Annaga oxirgi yuklangan faylni yubor";
    TourCopied: "Help with copied text", "Помощь с текстом", "Nusxalangan matnga yordam";
    TourCopiedText: "Copy a text in any program, and small buttons appear beside the pointer: fix, shorten, translate, explain, reply.",
        "Скопируйте текст в любой программе, и рядом с курсором появятся кнопки: исправить, сократить, перевести, объяснить, ответить.",
        "Istalgan dasturda matnni nusxalang, kursor yonida tugmalar chiqadi: tuzatish, qisqartirish, tarjima, tushuntirish, javob.";
    TourCopiedTip: "Until you press a button, the text goes nowhere. To switch it off, say “turn off quick actions”.",
        "Пока вы не нажмёте кнопку, текст никуда не уходит. Чтобы отключить, скажите «выключи быстрые действия».",
        "Tugmani bosmaguningizcha matn hech qayerga ketmaydi. Oʻchirish uchun “tezkor amallarni oʻchir” deng.";
    TourSafe: "You are in charge", "Вы главный", "Boshqaruv sizda";
    TourSafeText: "Before something risky, such as deleting, I ask and wait for your button. Ctrl+Alt+F9 stops everything at once, in any program.",
        "Перед рискованным, например удалением, я спрашиваю и жду вашей кнопки. Ctrl+Alt+F9 сразу останавливает всё, в любой программе.",
        "Xavfli ishdan, masalan oʻchirishdan oldin, soʻrayman va tugmangizni kutaman. Ctrl+Alt+F9 istalgan dasturda hammasini darhol toʻxtatadi.";
    TourSafeTip: "What I may do, my look and the plugins are in the settings. To see these pages again, ask “what can you do?”.",
        "Что мне можно, как я выгляжу и какие есть плагины, видно в настройках. Чтобы открыть эти страницы снова, спросите: «Что ты умеешь?»",
        "Menga nima mumkinligi, koʻrinishim va plaginlar sozlamalarda. Bu sahifalarni yana ochish uchun “Nimalar qila olasan?” deb soʻrang.";
    TourSettings: "Open the settings", "Открыть настройки", "Sozlamalarni ochish";
    SetupHello: "Let us get acquainted", "Давайте знакомиться", "Keling, tanishamiz";
    SetupOther: "Another model", "Другая модель", "Boshqa model";
    SetupHelloText: "Which model shall I think with? It can be changed at any time.",
        "Какой моделью мне думать? Поменять её можно в любой момент.",
        "Qaysi model bilan oʻylay? Uni istalgan vaqtda oʻzgartirish mumkin.";
    SetupOnline: "On the internet", "В интернете", "Internetda";
    SetupHere: "On this computer, free and private", "На этом компьютере, бесплатно и приватно", "Shu kompyuterda, bepul va maxfiy";
    SetupMore: "More choices", "Ещё варианты", "Yana variantlar";
    SetupAdvised: "Recommended", "Советую", "Tavsiya";
    SetupFound: "Running", "Уже запущена", "Ishlab turibdi";
    SetupKeyText: "A few steps, and I can answer.", "Несколько шагов, и я смогу отвечать.", "Bir necha qadam, va javob bera olaman.";
    SetupKey: "Key", "Ключ", "Kalit";
    SetupKeyMaybe: "Key, if one is needed", "Ключ, если нужен", "Kalit, kerak boʻlsa";
    SetupKeyHint: "It is kept on this computer, protected by the system, and is sent only to this service.",
        "Он хранится на этом компьютере под защитой системы и отправляется только этому сервису.",
        "U shu kompyuterda tizim himoyasida saqlanadi va faqat shu xizmatga yuboriladi.";
    SetupAddress: "Address", "Адрес", "Manzil";
    SetupModel: "Model", "Модель", "Model nomi";
    SetupModelHint: "Empty: I choose one myself", "Пусто: выберу сам", "Boʻsh: oʻzim tanlayman";
    SetupShow: "Show the key", "Показать ключ", "Kalitni koʻrsatish";
    SetupPaste: "Paste", "Вставить", "Qoʻyish";
    SetupCopy: "Copy the command", "Скопировать команду", "Buyruqni nusxalash";
    SetupCopied: "Copied", "Скопировано", "Nusxalandi";
    SetupCheck: "Check", "Проверить", "Tekshirish";
    SetupChecking: "Checking", "Проверяю", "Tekshiryapman";
    SetupCheckingLocal: "The model is being loaded. The first time this may take a minute or two.",
        "Модель загружается. В первый раз это может занять минуту или две.",
        "Model yuklanmoqda. Birinchi marta bir-ikki daqiqa ketishi mumkin.";
    SetupSystem: "Your computer", "Ваш компьютер", "Kompyuteringiz";
    SetupSystemText: "I have looked by myself. It only has to be changed if I am mistaken.",
        "Я посмотрел сам. Менять нужно, только если я ошибся.",
        "Oʻzim qarab chiqdim. Faqat adashgan boʻlsam oʻzgartiring.";
    SetupDetected: "Detected", "Определено", "Aniqlandi";
    SetupTerms: "What we agree on", "О чём договоримся", "Nimaga kelishamiz";
    SetupTermsText: "Short and without small print.", "Коротко и без мелкого шрифта.", "Qisqa va mayda harflarsiz.";
    SetupLanguage: "Which language shall we use?", "На каком языке говорим?", "Qaysi tilda gaplashamiz?";
    SetupLanguageText: "For the windows. By voice I understand other languages too.",
        "Это для окон. Голосом я понимаю и другие языки.",
        "Bu oynalar uchun. Ovozda boshqa tillarni ham tushunaman.";
    SetupCountry: "Country, two letters", "Страна, две буквы", "Mamlakat, ikki harf";
    SetupCountryHint: "For shops, prices and the weather.", "Для магазинов, цен и погоды.", "Doʻkonlar, narxlar va ob-havo uchun.";
    SetupRights: "What may I do?", "Что мне можно?", "Menga nima mumkin?";
    SetupRightsText: "Whatever you choose, I always ask before something risky. Ctrl+Alt+F9 stops everything.",
        "Что бы вы ни выбрали, перед рискованным я всегда спрошу. Ctrl+Alt+F9 останавливает всё.",
        "Nimani tanlasangiz ham, xavfli ishdan oldin doim soʻrayman. Ctrl+Alt+F9 hammasini toʻxtatadi.";
    SetupEars: "Can I hear you?", "Слышно ли вас?", "Sizni eshitamanmi?";
    SetupEarsText: "Choose the microphone, press the button and say a few words.",
        "Выберите микрофон, нажмите кнопку и скажите пару слов.",
        "Mikrofonni tanlang, tugmani bosing va bir-ikki soʻz ayting.";
    SetupEarsHint: "The sound stays on this computer. You can go on without a test.",
        "Звук остаётся на этом компьютере. Можно идти дальше и без проверки.",
        "Ovoz shu kompyuterda qoladi. Sinovsiz ham davom etish mumkin.";
    SetupTryMicrophone: "Test", "Проверить", "Tekshirish";
    SetupSpeakNow: "Say something…", "Говорите…", "Gapiring…";
    SetupVoice: "How shall I sound?", "Каким голосом говорить?", "Qanday ovozda gapiray?";
    SetupVoiceText: "Press ▶ to hear a voice. You can change it later.",
        "Нажмите ▶, чтобы послушать. Потом можно сменить.",
        "Eshitish uchun ▶ ni bosing. Keyin oʻzgartirish mumkin.";
    SetupVoiceHint: "I answer in the language you speak to me. Hearing a voice for the first time is one small request to Google.",
        "Отвечаю на том языке, на котором вы говорите. Первое прослушивание голоса — один небольшой запрос к Google.",
        "Siz gapirgan tilda javob beraman. Ovozni birinchi marta eshitish — Googlega bitta kichik soʻrov.";
    SetupHear: "Listen", "Послушать", "Eshitish";
    SetupSkills: "What shall I do for you?", "Чем мне заниматься?", "Nimalar bilan shugʻullanay?";
    SetupSkillsText: "What you leave out stays off.", "Что не отмечено, будет выключено.", "Belgilanmagani oʻchiq qoladi.";
    SetupSkillsHint: "Mail, calendar, Telegram and other accounts are connected later under Plugins. All of this can be changed there too.",
        "Почта, календарь, Telegram и другие аккаунты подключаются потом в «Плагинах». Там же всё это можно изменить.",
        "Pochta, taqvim, Telegram va boshqa hisoblar keyin «Plaginlar»da ulanadi. Bularning barini oʻsha yerda oʻzgartirish mumkin.";
    RightYes: "Allowed", "Можно", "Mumkin";
    RightAsks: "I will ask", "Спрошу", "Soʻrayman";
    RightNo: "Not allowed", "Нельзя", "Mumkin emas";
    SetupStart: "Start", "Начать", "Boshlash";
    SetupUse: "Use this model", "Взять эту модель", "Shu modelni olish";
    SetupSaving: "Saving", "Сохраняю", "Saqlayapman";
    SetupDone: "We are ready", "Мы готовы", "Tayyormiz";
    SetupDoneText: "I am starting up. In a moment I will show you what I can do.",
        "Я запускаюсь. Сейчас покажу, что умею.",
        "Ishga tushyapman. Hozir nimalar qila olishimni koʻrsataman.";
    SetupDoneModel: "From the next words on I think with it.", "Со следующих слов думаю ею.", "Keyingi soʻzlardan boshlab shu model bilan oʻylayman.";
    SetupContinue: "Continue the setup", "Продолжить настройку", "Sozlashni davom ettirish";
}

pub fn of_state(state: State) -> Word {
    match state {
        State::Sleeping => Word::Sleeping,
        State::Listening => Word::Listening,
        State::Thinking => Word::Thinking,
        State::Speaking => Word::Speaking,
        State::Locked => Word::Locked,
    }
}

pub fn of_reason(reason: Reason) -> Word {
    match reason {
        Reason::NotFound => Word::NotFound,
        Reason::NotSetUp => Word::NotSetUp,
        Reason::AlreadyRunning => Word::AlreadyRunning,
        Reason::Failed => Word::Failed,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_text_is_translated() {
        let cyrillic = |text: &str| text.chars().any(|c| ('а'..='я').contains(&c));
        for word in Word::ALL {
            assert!(cyrillic(word.say(Language::Russian)), "{word:?}");
            for language in [Language::English, Language::Uzbek] {
                let text = word.say(language);
                assert!(!text.is_empty() && !cyrillic(text), "{word:?}");
            }
            assert_ne!(word.say(Language::English), word.say(Language::Uzbek));
        }
    }

    #[test]
    fn an_unknown_language_is_english() {
        assert_eq!(Language::from_code("ru-RU"), Language::Russian);
        assert_eq!(Language::from_code("uz"), Language::Uzbek);
        for code in ["", "d", "de", "ё"] {
            assert_eq!(Language::from_code(code), Language::English);
        }
    }
}
