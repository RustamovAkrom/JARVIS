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
    Speaking: "Speaking", "Говорю", "Gapiryapman";
    Locked: "Locked", "Заблокирован", "Qulflangan";
    Muted: "Microphone off", "Микрофон выключен", "Mikrofon oʻchiq";
    Stopped: "Not running", "Не работает", "Ishlamayapti";
    Placeholder: "Say it or type it", "Скажите или напишите", "Ayting yoki yozing";
    WakeUp: "Wake JARVIS", "Разбудить JARVIS", "JARVISni uygʻotish";
    Interrupt: "Stop speaking", "Прервать ответ", "Javobni toʻxtatish";
    StopAll: "Stop everything (Ctrl+Alt+F9)", "Остановить всё (Ctrl+Alt+F9)", "Hammasini toʻxtatish (Ctrl+Alt+F9)";
    Mute: "Turn the microphone off", "Выключить микрофон", "Mikrofonni oʻchirish";
    Unmute: "Turn the microphone on", "Включить микрофон", "Mikrofonni yoqish";
    Fold: "Fold to the orb", "Свернуть в шар", "Sharga yigʻish";
    Open: "Open JARVIS", "Развернуть JARVIS", "JARVISni ochish";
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
    NotSetUp: "JARVIS is not set up yet. Open the previous JARVIS window once and choose a model or enter a key.",
        "JARVIS ещё не настроен. Один раз откройте прежнее окно JARVIS и выберите модель или введите ключ.",
        "JARVIS hali sozlanmagan. JARVISning oldingi oynasini bir marta ochib, model tanlang yoki kalit kiriting.";
    AlreadyRunning: "JARVIS is already open in another window. Close it there first.",
        "JARVIS уже открыт в другом окне. Сначала закройте его там.",
        "JARVIS boshqa oynada ochiq. Avval uni oʻsha yerda yoping.";
    Failed: "The JARVIS core stopped and could not be started again.",
        "Ядро JARVIS остановилось, и запустить его снова не удалось.",
        "JARVIS yadrosi toʻxtadi va uni qayta ishga tushirib boʻlmadi.";
    KeyNeeded: "The model does not accept the key. Enter a new one in Settings, under Assistant.",
        "Модель не принимает ключ. Введите новый в настройках, раздел «Ассистент».",
        "Model kalitni qabul qilmayapti. Yangisini sozlamalarda, “Yordamchi” boʻlimida kiriting.";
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
