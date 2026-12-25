//! The window with the chats, tasks, reminders and what JARVIS did. It draws
//! the list that the core sends and sends back which button was pressed.

use gpui_kit::base::input::InputEvent;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::component::tooltip::Tooltip;
use gpui_kit::component::{Disableable, Selectable};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Command, Record, RecordButton, RecordMark, RecordPage, RecordPart};

use crate::assistant::Escape;
use crate::desk::Desk;
use crate::link::Link;
use crate::look::{self, Colors, dp};
use crate::platform;
use crate::prose::prose;
use crate::settings::{NARROW, SIDE, SINGLE, line, pressed, small};
use crate::style::{dress_frame, follow_theme, tool};
use crate::words::{Language, Word};

const PAGES: [RecordPage; 4] = [
    RecordPage::Chats,
    RecordPage::Tasks,
    RecordPage::Reminders,
    RecordPage::Activity,
];

/// One list as the core sent it.
#[derive(Debug, Clone, PartialEq)]
pub struct Shown {
    pub page: RecordPage,
    pub records: Vec<Record>,
    pub buttons: Vec<RecordButton>,
    pub opened: Option<Record>,
    pub parts: Vec<RecordPart>,
}

pub struct Book {
    is_glass: Option<bool>,
    link: Link,
    language: Language,
    translated: Option<Language>,
    /// Whether the title bar was made dark.
    framed: Option<bool>,
    desk: WeakEntity<Desk>,
    page: RecordPage,
    /// Nothing until the first answer for this page.
    shown: Option<Shown>,
    /// The record that is read, by its id.
    opened: Option<String>,
    /// A button that first needs a yes or some words, with its record or "".
    asking: Option<(String, RecordButton)>,
    waiting: bool,
    told: Option<(bool, String)>,
    pub only_problems: bool,
    query: Entity<InputState>,
    text: Entity<InputState>,
    when: Entity<InputState>,
    scroll: ScrollHandle,
    focus: FocusHandle,
    pub window: AnyWindowHandle,
    _subscriptions: Vec<Subscription>,
}

impl Book {
    pub fn new(
        page: RecordPage,
        link: Link,
        language: Language,
        desk: WeakEntity<Desk>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Book {
        follow_theme(window, cx);
        let mut input = || cx.new(|cx| InputState::new(window, cx));
        let (query, text, when) = (input(), input(), input());
        let entered = |this: &mut Self, _, event: &InputEvent, cx: &mut Context<Self>| {
            if matches!(event, InputEvent::PressEnter { .. }) {
                this.confirm(cx);
            }
        };
        let subscriptions = vec![
            cx.subscribe(&query, |this, _, event: &InputEvent, cx| {
                if matches!(event, InputEvent::Change) {
                    this.to_top();
                    cx.notify();
                }
            }),
            cx.subscribe(&text, entered),
            cx.subscribe(&when, entered),
            cx.observe_window_appearance(window, |_, window, cx| {
                follow_theme(window, cx);
                cx.notify();
            }),
        ];
        let this = cx.weak_entity();
        window.on_window_should_close(cx, move |_, cx| {
            let _ = this.update(cx, |this, cx| this.leave(cx));
            true
        });
        let focus = cx.focus_handle();
        focus.focus(window, cx);
        let book = Book {
            is_glass: None,
            link,
            language,
            translated: None,
            framed: None,
            desk,
            page,
            shown: None,
            opened: None,
            asking: None,
            waiting: false,
            told: None,
            only_problems: false,
            query,
            text,
            when,
            scroll: ScrollHandle::new(),
            focus,
            window: window.window_handle(),
            _subscriptions: subscriptions,
        };
        book.ask();
        book
    }

    fn ask(&self) {
        let (page, id) = (self.page, self.opened.clone().unwrap_or_default());
        self.link.send(Command::OpenRecords { page, id });
    }

    fn to_top(&self) {
        self.scroll.set_offset(point(px(0.0), px(0.0)));
    }

    pub fn show(&mut self, language: Language, shown: Shown, cx: &mut Context<Self>) {
        self.language = language;
        // One of the page before may still have been on its way.
        if shown.page != self.page {
            return;
        }
        let seen = self.shown.as_ref().and_then(|one| one.opened.as_ref());
        if let Some(id) = &self.opened
            && shown.opened.is_none()
            && seen.is_some_and(|one| one.id == *id)
        {
            self.opened = None;
            self.asking = None;
            self.to_top();
        }
        self.shown = Some(shown);
        cx.notify();
    }

    pub fn told(&mut self, ok: bool, text: String, cx: &mut Context<Self>) {
        self.waiting = false;
        // What was typed stays until it is taken.
        if ok {
            self.asking = None;
        }
        self.told = (!text.is_empty()).then_some((ok, text));
        cx.notify();
    }

    /// The core that was asked is gone, so nothing will answer any more.
    pub fn connected_again(&mut self) {
        self.waiting = false;
        self.asking = None;
        self.ask();
    }

    pub fn turn_to(&mut self, page: RecordPage, cx: &mut Context<Self>) {
        if page != self.page {
            self.page = page;
            self.shown = None;
        }
        self.only_problems = false;
        self.told = None;
        self.read(None, cx);
    }

    /// Opens one record, or goes back to the list.
    pub fn read(&mut self, id: Option<String>, cx: &mut Context<Self>) {
        self.opened = id;
        self.asking = None;
        self.to_top();
        self.ask();
        cx.notify();
    }

    /// Asks first when the button wants that.
    pub fn press(
        &mut self,
        id: &str,
        button: &RecordButton,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if self.waiting {
            return;
        }
        self.told = None;
        if button.takes.is_empty() && button.confirm.is_empty() {
            self.send(id.to_owned(), button.act.clone(), cx);
            return;
        }
        for (state, hint) in [(&self.text, &button.takes), (&self.when, &button.when)] {
            let hint = hint.clone();
            state.update(cx, |state, cx| {
                state.set_value("", window, cx);
                state.set_placeholder(hint, window, cx);
            });
        }
        if !button.takes.is_empty() {
            self.text.update(cx, |state, cx| state.focus(window, cx));
        }
        self.asking = Some((id.to_owned(), button.clone()));
        cx.notify();
    }

    pub fn confirm(&mut self, cx: &mut Context<Self>) {
        if let Some((id, button)) = self.asking.clone() {
            self.send(id, button.act, cx);
        }
    }

    fn send(&mut self, id: String, act: String, cx: &mut Context<Self>) {
        if self.waiting {
            return;
        }
        let written = |state: &Entity<InputState>| match self.asking {
            Some(_) => state.read(cx).value().to_string(),
            None => String::new(),
        };
        let (text, when) = (written(&self.text), written(&self.when));
        self.waiting = true;
        let page = self.page;
        self.link.send(Command::ActOnRecord {
            page,
            id,
            act,
            text,
            when,
        });
        cx.notify();
    }

    fn give_up(&mut self, cx: &mut Context<Self>) {
        self.asking = None;
        cx.notify();
    }

    fn leave(&mut self, cx: &mut Context<Self>) {
        self.link.send(Command::CloseRecords {});
        let _ = self.desk.update(cx, |desk, _| desk.book_closed());
    }

    fn escape(&mut self, _: &Escape, window: &mut Window, cx: &mut Context<Self>) {
        if self.asking.is_some() {
            self.give_up(cx);
        } else if self.opened.is_some() {
            self.read(None, cx);
        } else if !self.query.read(cx).value().is_empty() {
            self.query
                .update(cx, |query, cx| query.set_value("", window, cx));
        } else {
            self.leave(cx);
            window.remove_window();
        }
    }

    /// Those that fit what is searched for.
    pub fn found(&self, query: &str) -> Vec<Record> {
        let has = |text: &str| text.to_lowercase().contains(query);
        let problem = |mark| matches!(mark, RecordMark::Failed | RecordMark::Warning);
        let records = self.shown.iter().flat_map(|shown| &shown.records);
        records
            .filter(|one| query.is_empty() || has(&one.title) || has(&one.note))
            .filter(|one| !self.only_problems || problem(one.mark))
            .cloned()
            .collect()
    }

    #[cfg(test)]
    pub fn is_reading(&self) -> bool {
        self.opened.is_some()
    }

    #[cfg(test)]
    pub fn write(&self, text: &str, when: &str, window: &mut Window, cx: &mut Context<Self>) {
        for (state, value) in [(&self.text, text), (&self.when, when)] {
            let value = value.to_owned();
            state.update(cx, |state, cx| state.set_value(value, window, cx));
        }
    }
}

// ── looks ────────────────────────────────────────────────────────────────────

fn page_word(page: RecordPage) -> (Word, Word, &'static str) {
    match page {
        RecordPage::Chats => (Word::Chats, Word::NoChats, "icons/messages-square.svg"),
        RecordPage::Tasks => (Word::Tasks, Word::NoTasks, "icons/list-checks.svg"),
        RecordPage::Reminders => (Word::Reminders, Word::NoReminders, "icons/bell.svg"),
        RecordPage::Activity => (Word::Activity, Word::NoActivity, "icons/activity.svg"),
    }
}

/// The note beside it says the same in words.
fn mark_color(mark: RecordMark, colors: &Colors) -> Hsla {
    match mark {
        RecordMark::None => colors.rule,
        RecordMark::Done => colors.soft,
        RecordMark::Running | RecordMark::Waiting => colors.live,
        RecordMark::Warning => colors.warn,
        RecordMark::Failed => colors.bad,
    }
}

fn name(kind: &str, id: &str, act: &str) -> SharedString {
    format!("{kind} {id} {act}").into()
}

impl Book {
    fn side(
        &self,
        colors: &Colors,
        narrow: bool,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        div()
            .id("pages")
            .when(!narrow, |side| side.w(dp(SIDE)))
            .flex_shrink_0()
            .h_full()
            .overflow_y_scroll()
            .p(dp(12.0))
            .flex()
            .flex_col()
            .gap_1()
            .border_r_1()
            .border_color(colors.rule)
            .children(PAGES.into_iter().map(|page| {
                let (word, _, icon) = page_word(page);
                let title = word.say(self.language);
                let id = format!("page {title}");
                let chosen = page == self.page;
                let entry = if narrow {
                    pressed(id, title.to_owned(), Some(icon), colors)
                        .tooltip(move |window, cx| Tooltip::new(title).build(window, cx))
                } else {
                    line(id, title.to_owned(), Some(icon), colors)
                };
                entry
                    .text_color(if chosen { colors.live } else { colors.ink })
                    .when(chosen, |line| line.bg(colors.live.opacity(0.12)))
                    .on_click(cx.listener(move |this, _, _, cx| this.turn_to(page, cx)))
            }))
    }

    fn buttons(
        &self,
        id: &str,
        buttons: &[RecordButton],
        cx: &mut Context<Self>,
    ) -> Vec<AnyElement> {
        let each = buttons.iter().map(|button| {
            let (record, pressed) = (id.to_owned(), button.clone());
            Button::new(name("act", id, &button.act))
                .label(button.label.clone())
                .disabled(self.waiting)
                // What deletes something stands back.
                .when(!button.confirm.is_empty(), |button| button.ghost())
                .on_click(cx.listener(move |this, _, window, cx| {
                    this.press(&record, &pressed, window, cx);
                }))
                .into_any_element()
        });
        each.collect()
    }

    /// What is asked before the button does anything, or what it needs to know.
    fn asked(&self, id: &str, colors: &Colors, cx: &mut Context<Self>) -> Option<AnyElement> {
        let (_, button) = self.asking.as_ref().filter(|(one, _)| one == id)?;
        let danger = !button.confirm.is_empty();
        let field = |state: &Entity<InputState>, label: &str| {
            Input::new(state)
                .aria_label(label.to_owned())
                .disabled(self.waiting)
        };
        let go = Button::new("yes")
            .label(button.label.clone())
            .disabled(self.waiting)
            .on_click(cx.listener(|this, _, _, cx| this.confirm(cx)));
        let row = div()
            .flex()
            .gap_2()
            .child(
                Button::new("no")
                    .label(Word::Cancel.say(self.language))
                    .on_click(cx.listener(|this, _, _, cx| this.give_up(cx))),
            )
            .child(if danger { go.danger() } else { go.primary() });
        let label = if danger {
            button.confirm.clone()
        } else {
            button.label.clone()
        };
        Some(
            div()
                .id("asking")
                .role(if danger { Role::Alert } else { Role::Group })
                .aria_label(label)
                .p_3()
                .rounded(dp(10.0))
                .border_1()
                .border_color(if danger { colors.bad } else { colors.rule })
                .flex()
                .flex_col()
                .gap_2()
                .when(danger, |all| all.child(button.confirm.clone()))
                .when(!button.takes.is_empty(), |all| {
                    all.child(field(&self.text, &button.takes))
                })
                .when(!button.when.is_empty(), |all| {
                    all.child(field(&self.when, &button.when))
                })
                .child(row)
                .into_any_element(),
        )
    }

    fn answer(&self, colors: &Colors) -> Option<impl IntoElement + use<>> {
        let (ok, text) = self.told.clone()?;
        Some(
            div()
                .id("told")
                .role(Role::Status)
                .aria_label(text.clone())
                .text_size(dp(13.0))
                .text_color(if ok { colors.live } else { colors.bad })
                .child(text),
        )
    }

    fn row(&self, record: &Record, colors: &Colors, cx: &mut Context<Self>) -> AnyElement {
        let words = div()
            .flex_1()
            .min_w_0()
            .child(div().line_clamp(2).child(record.title.clone()))
            .when(!record.note.is_empty(), |words| {
                words.child(small(colors, &record.note).line_clamp(2))
            });
        let dot = div()
            .mt(dp(7.0))
            .size(dp(7.0))
            .flex_shrink_0()
            .rounded_full()
            .bg(mark_color(record.mark, colors));
        let row = div()
            .id(name("record", &record.id, ""))
            .px(dp(10.0))
            .py(dp(9.0))
            .flex()
            .items_start()
            .gap(dp(10.0))
            .child(dot)
            .child(words);
        let row = if record.opens {
            let (id, live, rule) = (record.id.clone(), colors.live, colors.rule);
            row.role(Role::Button)
                .aria_label(format!("{}. {}", record.title, record.note))
                .tab_index(0)
                .cursor_pointer()
                .rounded(dp(8.0))
                .border_1()
                .border_color(transparent_black())
                .focus_visible(move |style| style.border_color(live))
                .hover(move |style| style.bg(rule))
                .on_click(cx.listener(move |this, _, _, cx| this.read(Some(id.clone()), cx)))
        } else {
            row.children(self.buttons(&record.id, &record.buttons, cx))
        };
        div()
            .border_b_1()
            .border_color(colors.rule)
            .py(dp(1.0))
            .child(row)
            .children(
                self.asked(&record.id, colors, cx)
                    .map(|asked| div().pb_2().child(asked)),
            )
            .into_any_element()
    }

    fn list(&self, colors: &Colors, cx: &mut Context<Self>) -> Div {
        let language = self.language;
        let query = self.query.read(cx).value().trim().to_lowercase();
        let (word, nothing, _) = page_word(self.page);
        let found = self.found(&query);
        let above = self.shown.as_ref().map(|shown| shown.buttons.clone());
        let empty = match &self.shown {
            None => Some(Word::Wait),
            Some(shown) if shown.records.is_empty() => Some(nothing),
            Some(_) if found.is_empty() => Some(Word::NothingFound),
            Some(_) => None,
        };
        let only = (self.page == RecordPage::Activity).then(|| {
            Button::new("only")
                .label(Word::OnlyProblems.say(language))
                .selected(self.only_problems)
                .on_click(cx.listener(|this, _, _, cx| {
                    this.only_problems = !this.only_problems;
                    this.to_top();
                    cx.notify();
                }))
        });
        div()
            .flex()
            .flex_col()
            .gap(dp(12.0))
            .child(heading(word.say(language).to_owned()))
            .child(
                Input::new(&self.query)
                    .aria_label(Word::Search.say(language))
                    .cleanable(true),
            )
            .child(
                div()
                    .flex()
                    .flex_wrap()
                    .gap_2()
                    .children(self.buttons("", &above.unwrap_or_default(), cx))
                    .children(only),
            )
            .children(self.asked("", colors, cx))
            .children(self.answer(colors))
            .children(empty.map(|word| small(colors, word.say(language))))
            .child(
                div()
                    .flex()
                    .flex_col()
                    .children(found.iter().map(|one| self.row(one, colors, cx))),
            )
    }

    fn reading(&self, record: &Record, colors: &Colors, cx: &mut Context<Self>) -> Div {
        let language = self.language;
        let parts = self.shown.iter().flat_map(|shown| &shown.parts);
        let all = parts
            .clone()
            .map(|part| format!("{}\n{}", part.label, part.text));
        let all = all.collect::<Vec<_>>().join("\n\n");
        div()
            .flex()
            .flex_col()
            .gap(dp(12.0))
            .child(
                div()
                    .flex()
                    .justify_between()
                    .child(
                        tool(
                            "back",
                            "icons/arrow-left.svg",
                            Word::BackToList.say(language),
                        )
                        .on_click(cx.listener(|this, _, _, cx| this.read(None, cx))),
                    )
                    .child(
                        tool("copy", "icons/copy.svg", Word::Copy.say(language)).on_click(
                            move |_, _, cx| {
                                cx.write_to_clipboard(ClipboardItem::new_string(all.clone()));
                            },
                        ),
                    ),
            )
            .child(heading(record.title.clone()))
            .child(small(colors, &record.note))
            .child(div().flex().flex_wrap().gap_2().children(self.buttons(
                &record.id,
                &record.buttons,
                cx,
            )))
            .children(self.asked(&record.id, colors, cx))
            .children(self.answer(colors))
            .children(parts.enumerate().map(|(i, part)| {
                div()
                    .pt(dp(12.0))
                    .border_t_1()
                    .border_color(colors.rule)
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(small(colors, &part.label))
                    .child(prose(("part", i), &part.text))
            }))
    }
}

fn heading(text: String) -> Div {
    div()
        .text_size(dp(22.0))
        .font_weight(FontWeight::SEMIBOLD)
        .child(text)
}

impl Render for Book {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        dress_frame(&mut self.is_glass, window);
        let colors = Colors::of(window);
        let language = self.language;
        if self.translated.replace(language) != Some(language) {
            window.set_window_title(Word::Book.say(language));
            self.query.update(cx, |query, cx| {
                query.set_placeholder(Word::Search.say(language), window, cx);
            });
        }
        let dark = look::is_dark(window);
        if self.framed.replace(dark) != Some(dark) {
            platform::dark_frame(window, dark);
        }
        let width = window.viewport_size().width;
        let single = width < dp(SINGLE);
        let shown = self.shown.as_ref().and_then(|shown| shown.opened.clone());
        let opened = shown.filter(|one| self.opened.as_ref() == Some(&one.id));
        let content = match opened {
            Some(record) => self.reading(&record, &colors, cx),
            None => self.list(&colors, cx),
        };
        div()
            .key_context("Book")
            .track_focus(&self.focus)
            .on_action(cx.listener(Self::escape))
            .size_full()
            .flex()
            .bg(colors.card)
            .text_color(colors.ink)
            .text_size(dp(15.0))
            .child(self.side(&colors, width < dp(NARROW), cx))
            .child(
                div()
                    .id("records")
                    .flex_1()
                    .min_w_0()
                    .h_full()
                    .overflow_y_scroll()
                    .track_scroll(&self.scroll)
                    .p(dp(if single { 16.0 } else { 24.0 }))
                    .child(content.max_w(dp(720.0))),
            )
    }
}
