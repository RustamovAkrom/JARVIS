//! The windows beside the assistant: live panels and texts that JARVIS shows.

use std::collections::{BTreeMap, BTreeSet};

use gpui_kit::*;
use jarvis_protocol::{
    Command, Curve, Event, LessonAct, Meter, RecordPage, Row, ScreenMark, State, WindowsAct,
};

use crate::arrange::Area;
use crate::book::{self, Book};
use crate::first::{self, Answer, First, Offer};
use crate::lesson::{self, Lesson};
use crate::link::{Link, Update};
use crate::marks::{self, Marks};
use crate::settings::{self, Settings};
use crate::sheet::{self, Sheet};
use crate::style::{SharedPlaces, floating};
use crate::tour::{self, Act, Tour};
use crate::words::Language;

#[derive(Debug, Clone, PartialEq)]
pub enum Content {
    Panel {
        title: String,
        subtitle: String,
        meters: Vec<Meter>,
        curves: Vec<Curve>,
        rows: Vec<Row>,
        source: String,
    },
    Text {
        title: String,
        text: String,
    },
}

const MOST_TEXTS: usize = 6;

/// A panel and a text with the same key are different windows.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
pub enum Name {
    Panel(String),
    Text(String),
}

struct Shown {
    sheet: Entity<Sheet>,
    /// The later it was opened, the larger.
    number: usize,
    /// Dropping it while the window is still being opened gives that up.
    _opening: Task<()>,
}

pub struct Desk {
    link: Link,
    places: SharedPlaces,
    language: Language,
    shown: BTreeMap<Name, Shown>,
    opened: usize,
    /// Closed by the person. Older pictures of it may still arrive until the
    /// core confirms, and must not open it again.
    closing: BTreeSet<String>,
    settings: Option<Office<Settings>>,
    settings_page: Option<&'static str>,
    book: Option<Office<Book>>,
    /// What is drawn over all windows, and over which screen.
    marks: Option<(Entity<Marks>, Area)>,
    lesson: Option<Class>,
    /// Closed by the person; older steps may still arrive until the core agrees.
    lesson_closing: bool,
    tour: Option<Office<Tour>>,
    first: Option<Office<First>>,
    /// The newest offer, for a window that is still being opened.
    offer: Option<Offer>,
    /// The core waits for the setup. None until it has said so.
    new: Option<bool>,
    /// The greeting is on the screen; everything else comes after it.
    greeting: bool,
    /// What JARVIS can do is shown once there is nothing left to set up.
    tour_next: bool,
    /// The core is there and can be asked for something.
    ready: bool,
}

/// What only the assistant's own window can do.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Asked {
    /// Put this into the line to type in.
    Write(String),
    /// Greet the person once more.
    Introduce,
}

impl EventEmitter<Asked> for Desk {}

struct Class {
    view: Option<Entity<Lesson>>,
    /// The newest step, for a window that is still being opened.
    shown: lesson::Shown,
    _opening: Task<()>,
}

struct Office<V> {
    view: Option<Entity<V>>,
    _opening: Task<()>,
}

impl Desk {
    pub fn new(link: Link, places: SharedPlaces) -> Desk {
        Desk {
            link,
            places,
            language: Language::English,
            shown: BTreeMap::new(),
            opened: 0,
            closing: BTreeSet::new(),
            settings: None,
            settings_page: None,
            book: None,
            marks: None,
            lesson: None,
            lesson_closing: false,
            tour: None,
            first: None,
            offer: None,
            new: None,
            greeting: false,
            tour_next: false,
            ready: false,
        }
    }

    pub fn learn(&mut self, update: &Update, cx: &mut Context<Self>) {
        match update {
            Update::Event(event) => self.happen(event.clone(), cx),
            Update::Version(_) | Update::Called => {} // see assistant.rs
            Update::Stopped(_) => {
                self.ready = false;
                self.tell_tour(cx);
                self.end_panels(cx);
                self.end_lesson(cx);
                self.end_marks(cx);
                self.close_settings(cx);
                self.close_book(cx);
                self.close_first(cx);
                self.new = None;
                // Without a core there is nothing to set up now.
                if std::mem::take(&mut self.tour_next) && !self.greeting {
                    self.open_tour(cx);
                }
            }
            Update::Refused(
                Command::CheckModel { .. }
                | Command::FinishSetup { .. }
                | Command::TryMicrophone { .. }
                | Command::HearVoice { .. },
                problem,
            ) => {
                let text = problem.message.clone();
                self.with_first(cx, |view, cx| view.failed(text, cx));
            }
            Update::Refused(Command::OpenRecords { .. } | Command::ActOnRecord { .. }, problem) => {
                let text = problem.message.clone();
                self.with_book(cx, |view, cx| view.told(false, text, cx));
            }
            Update::Refused(Command::ChangeSetting { id, .. }, problem) => {
                let (id, text) = (id.clone(), problem.message.clone());
                self.with_settings(cx, |view, cx| view.told(id, false, text, cx));
            }
            Update::Starting | Update::Left | Update::Refused(..) => {}
        }
    }

    fn happen(&mut self, event: Event, cx: &mut Context<Self>) {
        match event {
            Event::Snapshot {
                language,
                configured,
                ..
            } => {
                self.language = Language::from_code(&language);
                self.ready = configured;
                self.new = Some(!configured);
                self.proceed(cx);
                self.tell_tour(cx);
                // The core ended them together with the earlier connection.
                self.end_panels(cx);
                self.end_lesson(cx);
                self.with_settings(cx, |view, _| view.connected_again());
                self.with_book(cx, |view, _| view.connected_again());
            }
            Event::StateChanged {
                state: State::Locked,
            } => {
                self.close_settings(cx);
                self.close_book(cx);
                self.end_lesson(cx);
                self.end_marks(cx);
            }
            Event::ScreenDrawn {
                left,
                top,
                right,
                bottom,
                marks,
                seconds,
            } => {
                let [left, top, right, bottom] = [left, top, right, bottom].map(|edge| edge as i32);
                let area = Area {
                    left,
                    top,
                    right,
                    bottom,
                };
                self.draw(area, marks, seconds.max(1) as u64, cx);
            }
            Event::WindowsAsked { act } => match act {
                WindowsAct::Arrange => self.arrange(cx),
                WindowsAct::Close => self.close_windows(cx),
                WindowsAct::Tour => self.open_tour(cx),
                WindowsAct::Show => {} // the main window does it
            },
            Event::RecordsAsked { page } => self.open_book(Some(page), cx),
            Event::RecordsShown {
                language,
                page,
                records,
                buttons,
                opened,
                parts,
            } => {
                self.language = Language::from_code(&language);
                let shown = book::Shown {
                    page,
                    records,
                    buttons,
                    opened: opened.into_iter().next(),
                    parts,
                };
                let language = self.language;
                self.with_book(cx, |view, cx| view.show(language, shown, cx));
            }
            Event::RecordTold { ok, text } => {
                self.with_book(cx, |view, cx| view.told(ok, text, cx));
            }
            Event::SetupShown {
                only_model,
                language,
                languages,
                country,
                system,
                systems,
                models,
                terms,
                agree,
                controls,
                microphones,
                microphone,
                voices,
                voice,
                skills,
            } => {
                self.language = Language::from_code(&language);
                let offer = Offer {
                    only_model,
                    language,
                    languages,
                    country,
                    system,
                    systems,
                    models,
                    terms,
                    agree,
                    controls,
                    microphones,
                    microphone,
                    voices,
                    voice,
                    skills,
                };
                self.open_first(offer, cx);
            }
            Event::SetupTold { what, ok, text } => {
                self.with_first(cx, |view, cx| view.heard(what, ok, text, cx));
            }
            Event::Level { value } => {
                self.with_first(cx, |view, cx| view.level(value as f32, cx));
            }
            Event::SetupChecked {
                ok,
                text,
                models,
                name,
                warning,
            } => {
                let answer = Answer {
                    ok,
                    text,
                    models,
                    name,
                    warning,
                };
                self.with_first(cx, |view, cx| view.told(answer, cx));
            }
            Event::SetupKept { ok, text } => {
                if ok && self.new == Some(true) {
                    self.tour_next = true;
                }
                self.with_first(cx, |view, cx| view.kept(ok, text, cx));
            }
            Event::SettingsAsked {} => self.open_settings(cx),
            Event::SettingsShown { language, pages } => {
                self.language = Language::from_code(&language);
                let language = self.language;
                self.with_settings(cx, |view, cx| view.show(language, pages, cx));
                self.turn_settings(cx);
            }
            Event::SettingTold { id, ok, text } => {
                self.with_settings(cx, |view, cx| view.told(id, ok, text, cx));
            }
            Event::PanelShown {
                key,
                title,
                subtitle,
                meters,
                curves,
                rows,
                source,
            } => {
                if !self.closing.contains(&key) {
                    let content = Content::Panel {
                        title,
                        subtitle,
                        meters,
                        curves,
                        rows,
                        source,
                    };
                    self.show(Name::Panel(key), content, cx);
                }
            }
            Event::PanelHidden { key } => {
                self.closing.remove(&key);
                self.close(&Name::Panel(key), cx);
            }
            Event::LessonShown {
                title,
                playing,
                number,
                count,
                heading,
                text,
                shapes,
                focus,
                pictures,
                searching,
                points,
                quiz,
            } => {
                if !self.lesson_closing {
                    let shown = lesson::Shown {
                        title,
                        playing,
                        number,
                        count,
                        heading,
                        text,
                        shapes,
                        focus,
                        pictures,
                        searching,
                        points,
                        quiz,
                    };
                    self.teach(shown, cx);
                }
            }
            Event::LessonHidden {} => self.end_lesson(cx),
            Event::Content { key, title, text } => {
                self.show(Name::Text(key), Content::Text { title, text }, cx);
            }
            _ => {}
        }
    }

    fn show(&mut self, name: Name, content: Content, cx: &mut Context<Self>) {
        let language = self.language;
        if let Some(shown) = self.shown.get(&name) {
            shown.sheet.update(cx, |sheet, cx| {
                // A panel changes by itself, a text because it was asked for.
                if matches!(content, Content::Text { .. }) {
                    sheet.raise(cx);
                }
                sheet.show(content, language, cx);
            });
            return;
        }
        let desk = cx.weak_entity();
        let places = self.places.clone();
        let sheet = cx.new(|cx| Sheet::new(name.clone(), content, language, desk, places, cx));
        let root = sheet.clone();
        let options = floating(first_place(sheet::first_size(), cx));
        let opened = cx.open_window(options, move |window, cx| {
            root.update(cx, |sheet, cx| sheet.enter(window, cx));
            cx.new(|cx| base::Root::new(root, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |_, _| {
            if let Err(error) = opened.await {
                eprintln!("a panel could not be opened: {error}");
            }
        });
        self.opened += 1;
        let shown = Shown {
            sheet,
            number: self.opened,
            _opening: opening,
        };
        self.shown.insert(name, shown);
        self.leave_room(cx);
        cx.notify();
    }

    /// Texts are never closed by the core; too many would fill the screen. The
    /// oldest goes, but none that the person pinned.
    fn leave_room(&mut self, cx: &mut Context<Self>) {
        let texts = |name: &Name| matches!(name, Name::Text(_));
        if self.shown.keys().filter(|name| texts(name)).count() <= MOST_TEXTS {
            return;
        }
        let oldest = self
            .shown
            .iter()
            .filter(|(name, one)| texts(name) && !one.sheet.read(cx).pinned())
            .min_by_key(|(_, one)| one.number)
            .map(|(name, _)| name.clone());
        // Not the new one, when all others are pinned.
        if let Some(name) = oldest.filter(|name| self.shown[name].number < self.opened) {
            self.close(&name, cx);
        }
    }

    /// Whether there is anything to arrange.
    pub fn has_windows(&self) -> bool {
        !self.shown.is_empty() || self.lesson.is_some() || self.tour.is_some()
    }

    /// All of them to the front, side by side. The largest one chooses first.
    pub fn arrange(&mut self, cx: &mut Context<Self>) {
        let lesson = self.lesson.as_ref().and_then(|class| class.view.clone());
        let tour = self.tour.as_ref().and_then(|office| office.view.clone());
        if let Some(lesson) = &lesson {
            lesson.read(cx).make_room();
        }
        if let Some(tour) = &tour {
            tour.read(cx).make_room();
        }
        for one in self.shown.values() {
            one.sheet.read(cx).make_room();
        }
        if let Some(lesson) = lesson {
            lesson.update(cx, |lesson, cx| lesson.settle(cx));
        }
        if let Some(tour) = tour {
            tour.update(cx, |tour, cx| tour.settle(cx));
        }
        for one in self.shown.values() {
            one.sheet.update(cx, |sheet, cx| sheet.settle(cx));
        }
    }

    /// As if the person had closed each of them.
    fn close_windows(&mut self, cx: &mut Context<Self>) {
        self.close_tour(cx);
        for name in self.shown.keys().cloned().collect::<Vec<_>>() {
            if let Name::Panel(key) = &name {
                self.closing.insert(key.clone());
                self.link.send(Command::ClosePanel { key: key.clone() });
            }
            self.close(&name, cx);
        }
        if let Some(view) = self.lesson.as_ref().and_then(|class| class.view.clone()) {
            self.lesson_closed();
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, cx| {
                    view.update(cx, |view, cx| view.go_back(window, cx));
                });
            });
        }
        cx.notify();
    }

    /// The person closed it; the window goes by itself.
    pub fn closed(&mut self, name: &Name, cx: &mut Context<Self>) {
        if self.shown.remove(name).is_none() {
            return;
        }
        cx.notify();
        if let Name::Panel(key) = name {
            self.closing.insert(key.clone());
            self.link.send(Command::ClosePanel { key: key.clone() });
        }
    }

    fn close(&mut self, name: &Name, cx: &mut Context<Self>) {
        if let Some(shown) = self.shown.remove(name) {
            cx.notify();
            let sheet = shown.sheet;
            let window = sheet.read(cx).window;
            // Not now: the window that brought the news may be this one.
            cx.defer(move |cx| {
                if let Some(window) = window {
                    let _ = window.update(cx, |_, window, cx| {
                        sheet.update(cx, |sheet, cx| sheet.go_back(window, cx));
                    });
                }
            });
        }
    }

    fn with_settings(
        &self,
        cx: &mut Context<Self>,
        what: impl FnOnce(&mut Settings, &mut Context<Settings>),
    ) {
        if let Some(view) = self.settings.as_ref().and_then(|one| one.view.as_ref()) {
            view.update(cx, what);
        }
    }

    pub fn open_settings_at(&mut self, page: &'static str, cx: &mut Context<Self>) {
        self.settings_page = Some(page);
        self.open_settings(cx);
        self.turn_settings(cx);
    }

    /// The window may still be on its way when it is asked for a page.
    fn turn_settings(&mut self, cx: &mut Context<Self>) {
        let view = self.settings.as_ref().and_then(|one| one.view.clone());
        if let Some(view) = view
            && let Some(page) = self.settings_page.take()
        {
            view.update(cx, |view, cx| view.go_to(page, cx));
        }
    }

    pub fn open_settings(&mut self, cx: &mut Context<Self>) {
        if let Some(office) = &self.settings {
            let window = office.view.as_ref().and_then(|view| view.read(cx).window);
            cx.defer(move |cx| {
                if let Some(window) = window {
                    let _ = window.update(cx, |_, window, _| window.activate_window());
                }
            });
            return;
        }
        let (link, language) = (self.link.clone(), self.language);
        let desk = cx.weak_entity();
        let options = settings::options(cx);
        let opened = cx.open_window(options, move |window, cx| {
            let view = cx.new(|cx| Settings::new(link, language, desk.clone(), window, cx));
            let _ = desk.update(cx, |desk, _| {
                if let Some(office) = &mut desk.settings {
                    office.view = Some(view.clone());
                }
            });
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |desk, cx| {
            if let Err(error) = opened.await {
                eprintln!("the settings could not be opened: {error}");
                let _ = desk.update(cx, |desk, _| desk.settings_closed());
            }
        });
        self.settings = Some(Office {
            view: None,
            _opening: opening,
        });
    }

    fn with_book(&self, cx: &mut Context<Self>, what: impl FnOnce(&mut Book, &mut Context<Book>)) {
        if let Some(view) = self.book.as_ref().and_then(|one| one.view.as_ref()) {
            view.update(cx, what);
        }
    }

    /// Shows this page, or the one that is open already when none is named.
    pub fn open_book(&mut self, page: Option<RecordPage>, cx: &mut Context<Self>) {
        if self.book.is_some() {
            let view = self.book.as_ref().and_then(|office| office.view.clone());
            cx.defer(move |cx| {
                let Some(view) = view else { return };
                if let Some(page) = page {
                    view.update(cx, |view, cx| view.turn_to(page, cx));
                }
                let window = view.read(cx).window;
                let _ = window.update(cx, |_, window, _| window.activate_window());
            });
            return;
        }
        let (link, language) = (self.link.clone(), self.language);
        let page = page.unwrap_or(RecordPage::Chats);
        let desk = cx.weak_entity();
        let options = settings::options(cx);
        let opened = cx.open_window(options, move |window, cx| {
            let view = cx.new(|cx| Book::new(page, link, language, desk.clone(), window, cx));
            let _ = desk.update(cx, |desk, _| {
                if let Some(office) = &mut desk.book {
                    office.view = Some(view.clone());
                }
            });
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |desk, cx| {
            if let Err(error) = opened.await {
                eprintln!("the lists could not be opened: {error}");
                let _ = desk.update(cx, |desk, _| desk.book_closed());
            }
        });
        self.book = Some(Office {
            view: None,
            _opening: opening,
        });
    }

    fn tell_tour(&self, cx: &mut Context<Self>) {
        let (language, ready) = (self.language, self.ready);
        if let Some(view) = self.tour.as_ref().and_then(|one| one.view.as_ref()) {
            view.update(cx, |view, cx| view.learn(language, ready, cx));
        }
    }

    /// What JARVIS can do, with examples to try.
    pub fn open_tour(&mut self, cx: &mut Context<Self>) {
        self.show_tour(false, cx);
    }

    /// For the `first` time it opens by itself, so it must not be overlooked.
    fn show_tour(&mut self, first: bool, cx: &mut Context<Self>) {
        if let Some(office) = &self.tour {
            if let Some(view) = office.view.clone() {
                let window = view.read(cx).window;
                cx.defer(move |cx| {
                    let _ = window.update(cx, |_, window, cx| view.read(cx).raise(window, cx));
                });
            }
            return;
        }
        let places = self.places.clone();
        let desk = cx.weak_entity();
        let bounds = first_place(tour::first_size(), cx);
        let opened = cx.open_window(floating(bounds), move |window, cx| {
            // The core may have told something while it was being opened.
            let known = desk.read_with(cx, |desk, _| (desk.language, desk.ready));
            let (language, ready) = known.unwrap_or((Language::English, false));
            let view =
                cx.new(|cx| Tour::new(first, language, ready, desk.clone(), places, window, cx));
            let _ = desk.update(cx, |desk, _| {
                if let Some(office) = &mut desk.tour {
                    office.view = Some(view.clone());
                }
            });
            if first {
                window.activate_window();
            }
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |desk, cx| {
            if let Err(error) = opened.await {
                eprintln!("the introduction could not be opened: {error}");
                let _ = desk.update(cx, |desk, cx| desk.tour_closed(cx));
            }
        });
        self.tour = Some(Office {
            view: None,
            _opening: opening,
        });
        cx.notify();
    }

    // ── the first start ──────────────────────────────────────────────────────

    pub fn wait_for_greeting(&mut self) {
        self.greeting = true;
    }

    /// First the setup, if there is one, and then what JARVIS can do.
    pub fn after_greeting(&mut self, cx: &mut Context<Self>) {
        self.greeting = false;
        self.tour_next = true;
        self.proceed(cx);
    }

    fn proceed(&mut self, cx: &mut Context<Self>) {
        if self.greeting || self.first.is_some() {
            return;
        }
        match self.new {
            Some(true) => self.set_up(cx),
            Some(false) if std::mem::take(&mut self.tour_next) => self.show_tour(true, cx),
            _ => {}
        }
    }

    /// The setup is done, and the core has not said yet that it runs.
    pub fn is_starting(&self) -> bool {
        self.new == Some(true)
    }

    /// Asks the core for the setup; its answer opens the window.
    pub fn set_up(&mut self, cx: &mut Context<Self>) {
        if let Some(view) = self.first.as_ref().and_then(|office| office.view.clone()) {
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, cx| view.read(cx).raise(window, cx));
            });
            return;
        }
        let language = match self.language {
            Language::English => "en",
            Language::Russian => "ru",
            Language::Uzbek => "uz",
        };
        let language = language.to_owned();
        self.link.send(Command::OpenSetup { language });
    }

    fn with_first(
        &self,
        cx: &mut Context<Self>,
        what: impl FnOnce(&mut First, &mut Context<First>),
    ) {
        if let Some(view) = self.first.as_ref().and_then(|one| one.view.as_ref()) {
            view.update(cx, what);
        }
    }

    fn open_first(&mut self, offer: Offer, cx: &mut Context<Self>) {
        self.offer = Some(offer.clone());
        if let Some(office) = &self.first {
            if let Some(view) = office.view.clone() {
                let window = view.read(cx).window;
                cx.defer(move |cx| {
                    let _ = window.update(cx, |_, window, cx| {
                        view.update(cx, |view, cx| view.show(offer, window, cx));
                    });
                });
            }
            return;
        }
        let (link, places) = (self.link.clone(), self.places.clone());
        let desk = cx.weak_entity();
        let bounds = first_place(first::first_size(), cx);
        let opened = cx.open_window(floating(bounds), move |window, cx| {
            let newest = desk.read_with(cx, |desk, _| desk.offer.clone());
            let offer = newest.ok().flatten().unwrap_or(offer);
            let view = cx.new(|cx| First::new(offer, link, desk.clone(), places, window, cx));
            let _ = desk.update(cx, |desk, _| {
                if let Some(office) = &mut desk.first {
                    office.view = Some(view.clone());
                }
            });
            window.activate_window();
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |desk, cx| {
            if let Err(error) = opened.await {
                eprintln!("the setup could not be opened: {error}");
                let _ = desk.update(cx, |desk, cx| desk.first_closed(cx));
            }
        });
        self.first = Some(Office {
            view: None,
            _opening: opening,
        });
        cx.notify();
    }

    /// It was finished, or the person closed it; the window goes by itself.
    pub fn first_closed(&mut self, cx: &mut Context<Self>) {
        self.first = None;
        self.offer = None;
        // Closed before the end it is not opened again by itself.
        if self.new == Some(false) {
            self.proceed(cx);
        }
        cx.notify();
    }

    fn close_first(&mut self, cx: &mut Context<Self>) {
        if let Some(view) = self.first.take().and_then(|office| office.view) {
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, cx| {
                    view.update(cx, |view, cx| view.go_back(window, cx));
                });
            });
        }
    }

    /// The person closed it; the window goes by itself.
    pub fn tour_closed(&mut self, cx: &mut Context<Self>) {
        self.tour = None;
        cx.notify();
    }

    fn close_tour(&mut self, cx: &mut Context<Self>) {
        if let Some(view) = self.tour.take().and_then(|office| office.view) {
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, cx| {
                    view.update(cx, |view, cx| view.go_back(window, cx));
                });
            });
        }
    }

    pub fn try_example(&mut self, act: Act, text: String, cx: &mut Context<Self>) {
        match act {
            Act::Say => self.link.send(Command::Send {
                text,
                chat_id: None,
            }),
            Act::Write => cx.emit(Asked::Write(text)),
            Act::Settings => self.open_settings(cx),
            Act::Phone => self.open_settings_at("control", cx),
            Act::Plugins => self.open_settings_at("plugins", cx),
        }
    }

    pub fn introduce(&mut self, cx: &mut Context<Self>) {
        cx.emit(Asked::Introduce);
    }

    /// Known better than by the system, before the core has told it.
    pub fn speak(&mut self, language: Language) {
        self.language = language;
    }

    pub fn book_closed(&mut self) {
        self.book = None;
    }

    fn close_book(&mut self, cx: &mut Context<Self>) {
        if let Some(view) = self.book.take().and_then(|office| office.view) {
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, _| window.remove_window());
            });
        }
    }

    fn teach(&mut self, shown: lesson::Shown, cx: &mut Context<Self>) {
        if let Some(class) = &mut self.lesson {
            class.shown = shown.clone();
            if let Some(view) = &class.view {
                view.update(cx, |view, cx| view.show(shown, cx));
            }
            return;
        }
        let (link, language, places) = (self.link.clone(), self.language, self.places.clone());
        let desk = cx.weak_entity();
        let bounds = first_place(lesson::first_size(), cx);
        let first = shown.clone();
        let opened = cx.open_window(floating(bounds), move |window, cx| {
            let known = desk.read_with(cx, |desk, _| desk.lesson.as_ref().map(|c| c.shown.clone()));
            let shown = known.ok().flatten().unwrap_or(first);
            let view =
                cx.new(|cx| Lesson::new(shown, language, link, desk.clone(), places, window, cx));
            let _ = desk.update(cx, |desk, _| {
                if let Some(class) = &mut desk.lesson {
                    class.view = Some(view.clone());
                }
            });
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |desk, cx| {
            if let Err(error) = opened.await {
                eprintln!("the lesson could not be opened: {error}");
                let _ = desk.update(cx, |desk, _| desk.lesson_closed());
            }
        });
        self.lesson = Some(Class {
            view: None,
            shown,
            _opening: opening,
        });
        cx.notify();
    }

    /// The person closed it; the window goes by itself.
    pub fn lesson_closed(&mut self) {
        if self.lesson.take().is_some() {
            self.lesson_closing = true;
            let act = LessonAct::Close;
            self.link.send(Command::ControlLesson { act });
        }
    }

    /// Over all windows. No marks: what was drawn goes away.
    fn draw(&mut self, area: Area, marks: Vec<ScreenMark>, seconds: u64, cx: &mut Context<Self>) {
        if marks.is_empty() {
            return self.end_marks(cx);
        }
        // Elsewhere the layer would catch the clicks meant for what is under it.
        if !cfg!(any(windows, test)) {
            return;
        }
        let known = self.marks.take();
        let view = match known {
            Some((view, over)) if over == area && !view.read(cx).ended() => view,
            old => {
                if let Some((view, _)) = old {
                    view.update(cx, |view, cx| view.end(cx));
                }
                marks::open(area, cx)
            }
        };
        view.update(cx, |view, cx| view.show(marks, seconds, cx));
        self.marks = Some((view, area));
    }

    fn end_marks(&mut self, cx: &mut Context<Self>) {
        if let Some((view, _)) = self.marks.take() {
            view.update(cx, |view, cx| view.end(cx));
        }
    }

    fn end_lesson(&mut self, cx: &mut Context<Self>) {
        self.lesson_closing = false;
        if let Some(view) = self.lesson.take().and_then(|class| class.view) {
            let window = view.read(cx).window;
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, cx| {
                    view.update(cx, |view, cx| view.go_back(window, cx));
                });
            });
        }
    }

    pub fn settings_closed(&mut self) {
        self.settings = None;
    }

    fn close_settings(&mut self, cx: &mut Context<Self>) {
        let view = self.settings.take().and_then(|office| office.view);
        if let Some(window) = view.and_then(|view| view.read(cx).window) {
            cx.defer(move |cx| {
                let _ = window.update(cx, |_, window, _| window.remove_window());
            });
        }
    }

    /// Texts stay: they are finished, and the person may still be reading.
    fn end_panels(&mut self, cx: &mut Context<Self>) {
        self.closing.clear();
        for name in self.shown.keys().cloned().collect::<Vec<_>>() {
            if matches!(name, Name::Panel(_)) {
                self.close(&name, cx);
            }
        }
    }

    pub fn close_all(&mut self, cx: &mut Context<Self>) {
        for name in self.shown.keys().cloned().collect::<Vec<_>>() {
            self.close(&name, cx);
        }
        self.end_lesson(cx);
        self.close_tour(cx);
        self.close_first(cx);
        self.close_settings(cx);
        self.close_book(cx);
    }

    #[cfg(test)]
    pub fn first(&self) -> Option<Entity<First>> {
        self.first.as_ref()?.view.clone()
    }

    #[cfg(test)]
    pub fn tour(&self) -> Option<Entity<Tour>> {
        self.tour.as_ref()?.view.clone()
    }

    #[cfg(test)]
    pub fn book(&self) -> Option<Entity<Book>> {
        self.book.as_ref()?.view.clone()
    }

    #[cfg(test)]
    pub fn settings(&self) -> Option<Entity<Settings>> {
        self.settings.as_ref()?.view.clone()
    }

    #[cfg(test)]
    pub fn lesson(&self) -> Option<Entity<Lesson>> {
        self.lesson.as_ref()?.view.clone()
    }

    #[cfg(test)]
    pub fn names(&self) -> Vec<Name> {
        self.shown.keys().cloned().collect()
    }

    #[cfg(test)]
    pub fn sheet(&self, name: &Name) -> Entity<Sheet> {
        self.shown[name].sheet.clone()
    }
}

/// Until its size is known; then it finds a free place by itself.
fn first_place(size: Size<Pixels>, cx: &App) -> Option<Bounds<Pixels>> {
    let screen = cx.primary_display()?.visible_bounds();
    let corner = point(screen.right() - size.width, screen.top());
    Some(Bounds::new(corner, size))
}
