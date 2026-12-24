//! The windows beside the assistant: live panels and texts that JARVIS shows.

use std::collections::{BTreeMap, BTreeSet};

use gpui_kit::*;
use jarvis_protocol::{Command, Curve, Event, Meter, Row};

use crate::link::{Link, Update};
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

/// A panel and a text with the same key are different windows.
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord)]
pub enum Name {
    Panel(String),
    Text(String),
}

struct Shown {
    sheet: Entity<Sheet>,
    /// Dropping it while the window is still being opened gives that up.
    _opening: Task<()>,
}

pub struct Desk {
    link: Link,
    places: SharedPlaces,
    language: Language,
    shown: BTreeMap<Name, Shown>,
    /// Closed by the person. Older pictures of it may still arrive until the
    /// core confirms, and must not open it again.
    closing: BTreeSet<String>,
}

impl Desk {
    pub fn new(link: Link, places: SharedPlaces) -> Desk {
        Desk {
            link,
            places,
            language: Language::English,
            shown: BTreeMap::new(),
            closing: BTreeSet::new(),
        }
    }

    pub fn learn(&mut self, update: &Update, cx: &mut Context<Self>) {
        match update {
            Update::Event(event) => self.happen(event.clone(), cx),
            Update::Stopped(_) => self.end_panels(cx),
            Update::Starting | Update::Refused(..) => {}
        }
    }

    fn happen(&mut self, event: Event, cx: &mut Context<Self>) {
        match event {
            Event::Snapshot { language, .. } => {
                self.language = Language::from_code(&language);
                // The core ended them together with the earlier connection.
                self.end_panels(cx);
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
            Event::Content { key, title, text } => {
                self.show(Name::Text(key), Content::Text { title, text }, cx);
            }
            _ => {}
        }
    }

    fn show(&mut self, name: Name, content: Content, cx: &mut Context<Self>) {
        let language = self.language;
        if let Some(shown) = self.shown.get(&name) {
            shown
                .sheet
                .update(cx, |sheet, cx| sheet.show(content, language, cx));
            return;
        }
        let desk = cx.weak_entity();
        let places = self.places.clone();
        let sheet = cx.new(|cx| Sheet::new(name.clone(), content, language, desk, places, cx));
        let root = sheet.clone();
        let options = floating(free_place(self.shown.len(), sheet::first_size(), cx));
        let opened = cx.open_window(options, move |window, cx| {
            root.update(cx, |sheet, cx| sheet.enter(window, cx));
            cx.new(|cx| base::Root::new(root, window, cx).bg(transparent_black()))
        });
        let opening = cx.spawn(async move |_, _| {
            if let Err(error) = opened.await {
                eprintln!("a panel could not be opened: {error}");
            }
        });
        let shown = Shown {
            sheet,
            _opening: opening,
        };
        self.shown.insert(name, shown);
    }

    /// The person closed it; the window goes by itself.
    pub fn closed(&mut self, name: &Name) {
        if self.shown.remove(name).is_none() {
            return;
        }
        if let Name::Panel(key) = name {
            self.closing.insert(key.clone());
            self.link.send(Command::ClosePanel { key: key.clone() });
        }
    }

    fn close(&mut self, name: &Name, cx: &mut Context<Self>) {
        if let Some(shown) = self.shown.remove(name) {
            let window = shown.sheet.read(cx).window;
            // Not now: the window that brought the news may be this one.
            cx.defer(move |cx| {
                if let Some(window) = window {
                    let _ = window.update(cx, |_, window, _| window.remove_window());
                }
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

/// Side by side from the upper right corner of the screen.
fn free_place(number: usize, size: Size<Pixels>, cx: &App) -> Option<Bounds<Pixels>> {
    let screen = cx.primary_display()?.visible_bounds();
    let columns = ((screen.size.width / size.width) as usize).max(1);
    let column = (number % columns) as f32;
    let down = (number / columns) as f32 * 40.0;
    let corner = point(
        screen.right() - size.width * (column + 1.0),
        screen.top() + px(down),
    );
    Some(Bounds::new(corner, size))
}
