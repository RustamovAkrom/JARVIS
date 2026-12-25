//! The windows beside the assistant: live panels and texts that JARVIS shows.

use std::collections::{BTreeMap, BTreeSet};

use gpui_kit::*;
use jarvis_protocol::{
    Command, Curve, Event, LessonAct, Meter, RecordPage, Row, State, WindowsAct,
};

use crate::book::{self, Book};
use crate::lesson::{self, Lesson};
use crate::link::{Link, Update};
use crate::settings::{self, Settings};
use crate::sheet::{self, Sheet};
use crate::style::{SharedPlaces, floating};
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
    book: Option<Office<Book>>,
    lesson: Option<Class>,
    /// Closed by the person; older steps may still arrive until the core agrees.
    lesson_closing: bool,
}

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
            book: None,
            lesson: None,
            lesson_closing: false,
        }
    }

    pub fn learn(&mut self, update: &Update, cx: &mut Context<Self>) {
        match update {
            Update::Event(event) => self.happen(event.clone(), cx),
            Update::Stopped(_) => {
                self.end_panels(cx);
                self.end_lesson(cx);
                self.close_settings(cx);
                self.close_book(cx);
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
            Event::Snapshot { language, .. } => {
                self.language = Language::from_code(&language);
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
            }
            Event::WindowsAsked { act } => match act {
                WindowsAct::Arrange => self.arrange(cx),
                WindowsAct::Close => self.close_windows(cx),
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
            Event::SettingsAsked {} => self.open_settings(cx),
            Event::SettingsShown { language, pages } => {
                self.language = Language::from_code(&language);
                let language = self.language;
                self.with_settings(cx, |view, cx| view.show(language, pages, cx));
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
        !self.shown.is_empty() || self.lesson.is_some()
    }

    /// All of them to the front, side by side. The largest one chooses first.
    pub fn arrange(&mut self, cx: &mut Context<Self>) {
        let lesson = self.lesson.as_ref().and_then(|class| class.view.clone());
        if let Some(lesson) = &lesson {
            lesson.read(cx).make_room();
        }
        for one in self.shown.values() {
            one.sheet.read(cx).make_room();
        }
        if let Some(lesson) = lesson {
            lesson.update(cx, |lesson, cx| lesson.settle(cx));
        }
        for one in self.shown.values() {
            one.sheet.update(cx, |sheet, cx| sheet.settle(cx));
        }
    }

    /// As if the person had closed each of them.
    fn close_windows(&mut self, cx: &mut Context<Self>) {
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
        self.close_settings(cx);
        self.close_book(cx);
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
