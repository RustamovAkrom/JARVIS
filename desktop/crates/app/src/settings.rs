//! The settings window. It draws whatever list the core sends and sends back
//! the id of a setting with its new value; it knows no setting by name.

use std::collections::{BTreeMap, BTreeSet};

use gpui_kit::base::input::InputEvent;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::input::{Input, InputState, Textarea, TextareaState};
use gpui_kit::component::searchable_list::SearchableListItem;
use gpui_kit::component::select::{Select, SelectEvent, SelectState};
use gpui_kit::component::switch::Switch;
use gpui_kit::component::tooltip::Tooltip;
use gpui_kit::component::{Disableable, Icon, IndexPath};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Choice, Command, Setting, SettingGroup, SettingKind, SettingPage};

use crate::assistant::Escape;
use crate::desk::Desk;
use crate::link::Link;
use crate::look::{self, Colors, dp};
use crate::platform;
use crate::shelves::View;
use crate::style::{dress_frame, follow_theme};
use crate::words::{Language, Word};

pub const SIDE: f32 = 236.0;
const CONTROL: f32 = 270.0;
/// Narrower than this the list of pages is only pictures.
pub const NARROW: f32 = 820.0;
/// Narrower than this a control stands under its words.
pub const SINGLE: f32 = 620.0;
/// So many letters fit when the choices of a setting stand side by side.
const SIDE_BY_SIDE: usize = 34;
const ON: &str = "on";
const OFF: &str = "off";

/// An ordinary window: it is worked in, so it takes the focus and has a frame.
pub fn options(cx: &App) -> WindowOptions {
    let screen = cx.primary_display().map(|one| one.visible_bounds().size);
    let part = |all: Pixels, wanted: f32| dp(wanted).min(all * 0.92);
    let wanted = screen.map_or(size(dp(960.0), dp(700.0)), |screen| {
        size(part(screen.width, 960.0), part(screen.height, 700.0))
    });
    let bounds = Bounds::centered(None, wanted, cx);
    WindowOptions {
        window_bounds: Some(WindowBounds::Windowed(bounds)),
        titlebar: Some(TitlebarOptions {
            title: Some("JARVIS".into()),
            ..Default::default()
        }),
        window_min_size: Some(size(px(460.0), px(360.0))),
        app_id: Some("jarvis-desktop".to_owned()),
        ..Default::default()
    }
}

#[derive(Clone)]
struct Entry(Choice);

impl SearchableListItem for Entry {
    type Value = String;

    fn title(&self) -> SharedString {
        self.0.label.clone().into()
    }

    fn value(&self) -> &String {
        &self.0.value
    }
}

enum Editor {
    Line(Entity<InputState>),
    Long(Entity<TextareaState>),
    List(Entity<SelectState<Vec<Entry>>>),
}

/// What is being typed or chosen, kept apart from what the core has stored.
struct Field {
    editor: Editor,
    /// From the core. When it changes there, the editor follows.
    known: String,
    options: Vec<Choice>,
    /// Leaving a field must not send the same refused text again.
    sent: Option<String>,
    _subscription: Subscription,
}

impl Field {
    fn text(&self, cx: &App) -> String {
        match &self.editor {
            Editor::Line(state) => state.read(cx).value().to_string(),
            Editor::Long(state) => state.read(cx).value().to_string(),
            Editor::List(state) => state.read(cx).selected_value().cloned().unwrap_or_default(),
        }
    }

    fn put(&self, value: &str, window: &mut Window, cx: &mut App) {
        let value = value.to_owned();
        match &self.editor {
            Editor::Line(state) => {
                state.update(cx, |state, cx| state.set_value(value, window, cx));
            }
            Editor::Long(state) => {
                state.update(cx, |state, cx| state.set_value(value, window, cx));
            }
            Editor::List(state) => {
                state.update(cx, |state, cx| {
                    state.set_selected_value(&value, window, cx);
                });
            }
        }
    }
}

pub struct Settings {
    is_glass: Option<bool>,
    link: Link,
    language: Language,
    /// What the title and the search field are in.
    translated: Option<Language>,
    /// Whether the title bar was made dark.
    framed: Option<bool>,
    desk: WeakEntity<Desk>,
    pages: Vec<SettingPage>,
    page: usize,
    /// The page to turn to as soon as the core has sent it.
    wanted: Option<&'static str>,
    pub shelves: View,
    /// What was pressed is gone from the page, and the keyboard with it.
    pub regain: bool,
    on_shelves: Entity<InputState>,
    query: Entity<InputState>,
    fields: BTreeMap<String, Field>,
    unfolded: BTreeSet<String>,
    /// Sent, and not answered yet.
    waiting: BTreeMap<String, String>,
    told: BTreeMap<String, (bool, String)>,
    /// A change that needs a second press.
    asking: Option<(String, String)>,
    scroll: ScrollHandle,
    focus: FocusHandle,
    pub window: Option<AnyWindowHandle>,
    _subscriptions: Vec<Subscription>,
}

impl Settings {
    pub fn new(
        link: Link,
        language: Language,
        desk: WeakEntity<Desk>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Settings {
        follow_theme(window, cx);
        let query = cx.new(|cx| InputState::new(window, cx));
        let on_shelves = cx.new(|cx| InputState::new(window, cx));
        let subscriptions = vec![
            cx.subscribe(&on_shelves, |_, _, event: &InputEvent, cx| {
                if matches!(event, InputEvent::Change) {
                    cx.notify();
                }
            }),
            cx.subscribe(&query, |this, _, event: &InputEvent, cx| {
                if matches!(event, InputEvent::Change) {
                    this.scroll.set_offset(point(px(0.0), px(0.0)));
                    cx.notify();
                }
            }),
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
        link.send(Command::OpenSettings {});
        let focus = cx.focus_handle();
        focus.focus(window, cx);
        Settings {
            is_glass: None,
            link,
            language,
            translated: None,
            framed: None,
            desk,
            pages: vec![],
            page: 0,
            wanted: None,
            shelves: View::default(),
            regain: false,
            on_shelves,
            query,
            fields: BTreeMap::new(),
            unfolded: BTreeSet::new(),
            waiting: BTreeMap::new(),
            told: BTreeMap::new(),
            asking: None,
            scroll: ScrollHandle::new(),
            focus,
            window: Some(window.window_handle()),
            _subscriptions: subscriptions,
        }
    }

    pub fn show(&mut self, language: Language, pages: Vec<SettingPage>, cx: &mut Context<Self>) {
        (self.language, self.pages) = (language, pages);
        self.page = self.page.min(self.pages.len().saturating_sub(1));
        if let Some(wanted) = self.wanted
            && let Some(page) = self.pages.iter().position(|one| one.id == wanted)
        {
            (self.page, self.wanted) = (page, None);
        }
        cx.notify();
    }

    pub fn go_to(&mut self, page: &'static str, cx: &mut Context<Self>) {
        self.wanted = Some(page);
        let pages = std::mem::take(&mut self.pages);
        self.show(self.language, pages, cx);
    }

    pub fn language(&self) -> Language {
        self.language
    }

    pub fn shelf_search(&self) -> &Entity<InputState> {
        &self.on_shelves
    }

    pub fn query_text(&self, cx: &App) -> String {
        self.on_shelves.read(cx).value().trim().to_lowercase()
    }

    pub fn scroll_up(&mut self) {
        self.asking = None;
        self.scroll.set_offset(point(px(0.0), px(0.0)));
    }

    pub fn told(&mut self, id: String, ok: bool, text: String, cx: &mut Context<Self>) {
        let asked = self.waiting.remove(&id);
        let secret = self
            .find(&id)
            .is_some_and(|one| one.kind == SettingKind::Secret);
        match self.fields.get_mut(&id) {
            // Built anew it is empty, or shows the stored choice again.
            Some(field) if (secret && ok) || matches!(field.editor, Editor::List(_)) => {
                self.fields.remove(&id);
            }
            Some(field) if ok => field.sent = None,
            _ => {}
        }
        // "Saved" beside every switch would only be noise.
        if asked.is_some() && !(ok && text.is_empty()) {
            self.told.insert(id, (ok, text));
        }
        cx.notify();
    }

    /// The core that was asked is gone, so nothing will answer any more.
    pub fn connected_again(&mut self) {
        self.waiting.clear();
        self.asking = None;
        self.link.send(Command::OpenSettings {});
    }

    fn find(&self, id: &str) -> Option<&Setting> {
        let groups = self.pages.iter().flat_map(|page| &page.groups);
        groups
            .flat_map(|group| &group.settings)
            .find(|one| one.id == id)
    }

    /// Asks first when the setting wants that.
    pub fn change(&mut self, id: &str, value: String, cx: &mut Context<Self>) {
        let Some(setting) = self.find(id) else { return };
        let asks = !setting.confirm.is_empty()
            && (setting.confirm_value.is_empty() || setting.confirm_value == value);
        let removes = setting.kind == SettingKind::Secret && value.is_empty();
        if asks || removes {
            self.asking = Some((id.to_owned(), value));
            cx.notify();
        } else {
            self.send(id, value, cx);
        }
    }

    fn send(&mut self, id: &str, value: String, cx: &mut Context<Self>) {
        if self.waiting.contains_key(id) {
            return;
        }
        self.told.remove(id);
        self.waiting.insert(id.to_owned(), value.clone());
        let id = id.to_owned();
        self.link.send(Command::ChangeSetting { id, value });
        cx.notify();
    }

    pub fn confirm(&mut self, cx: &mut Context<Self>) {
        if let Some((id, value)) = self.asking.take() {
            self.send(&id, value, cx);
        }
    }

    pub fn give_up(&mut self, cx: &mut Context<Self>) {
        if let Some((id, _)) = self.asking.take() {
            let list = |field: &Field| matches!(field.editor, Editor::List(_));
            // It shows what was chosen, not what is so.
            if self.fields.get(&id).is_some_and(list) {
                self.fields.remove(&id);
            }
        }
        cx.notify();
    }

    /// Stores a text that was changed. `again` also when it was refused before.
    pub fn store(&mut self, id: &str, again: bool, cx: &mut Context<Self>) {
        let Some(field) = self.fields.get_mut(id) else {
            return;
        };
        let text = field.text(cx);
        let same = text == field.known || (!again && field.sent.as_ref() == Some(&text));
        if !same && !self.waiting.contains_key(id) {
            field.sent = Some(text.clone());
            self.change(id, text, cx);
        }
    }

    pub fn save_secret(&mut self, id: &str, cx: &mut Context<Self>) {
        let text = self.fields.get(id).map(|field| field.text(cx));
        if let Some(text) = text.filter(|text| !text.trim().is_empty()) {
            self.change(id, text, cx);
        }
    }

    fn pick_folder(&mut self, id: String, cx: &mut Context<Self>) {
        let answer = cx.prompt_for_paths(PathPromptOptions {
            files: false,
            directories: true,
            multiple: false,
            prompt: None,
        });
        cx.spawn(async move |this, cx| {
            // Nothing when the person closes the dialog without choosing.
            let Ok(Ok(Some(paths))) = answer.await else {
                return;
            };
            if let Some(path) = paths.first().and_then(|path| path.to_str()) {
                let path = path.to_owned();
                let _ = this.update(cx, |this, cx| this.change(&id, path, cx));
            }
        })
        .detach();
    }

    /// Nothing that was typed is lost by closing, except a key: half of one is
    /// worse than none.
    pub fn leave(&mut self, cx: &mut Context<Self>) {
        for id in self.fields.keys().cloned().collect::<Vec<_>>() {
            let texts = [SettingKind::Text, SettingKind::Long, SettingKind::Folder];
            if self.find(&id).is_some_and(|one| texts.contains(&one.kind)) {
                self.store(&id, false, cx);
            }
        }
        let _ = self.desk.update(cx, |desk, _| desk.settings_closed());
    }

    fn escape(&mut self, _: &Escape, window: &mut Window, cx: &mut Context<Self>) {
        if self.asking.is_some() {
            self.give_up(cx);
        } else if !self.query.read(cx).value().is_empty() {
            let clear = |query: &mut InputState, cx: &mut Context<InputState>| {
                query.set_value("", window, cx);
            };
            self.query.update(cx, clear);
        } else if !self.step_back(cx) {
            self.leave(cx);
            window.remove_window();
        }
    }

    fn turn_to(&mut self, page: usize, window: &mut Window, cx: &mut Context<Self>) {
        self.page = page;
        self.shelves = View::default();
        self.on_shelves
            .update(cx, |query, cx| query.set_value("", window, cx));
        self.asking = None;
        self.query
            .update(cx, |query, cx| query.set_value("", window, cx));
        self.scroll.set_offset(point(px(0.0), px(0.0)));
        cx.notify();
    }

    // ── fields ───────────────────────────────────────────────────────────────

    fn field(&mut self, setting: &Setting, window: &mut Window, cx: &mut Context<Self>) -> &Field {
        let id = &setting.id;
        let other = |field: &Field| field.options != setting.options;
        if self.fields.get(id).is_some_and(other) {
            self.fields.remove(id);
        }
        if let Some(field) = self.fields.get_mut(id) {
            if field.known != setting.value {
                let text = field.text(cx);
                let typing = text != field.known && field.sent.as_ref() != Some(&text);
                field.known.clone_from(&setting.value);
                field.sent = None;
                if !typing {
                    field.put(&setting.value, window, cx);
                }
            }
        } else {
            let field = Self::build(setting, window, cx);
            self.fields.insert(id.clone(), field);
        }
        &self.fields[id]
    }

    fn build(setting: &Setting, window: &mut Window, cx: &mut Context<Self>) -> Field {
        let id = setting.id.clone();
        let secret = setting.kind == SettingKind::Secret;
        let value = setting.value.clone();
        let (editor, subscription) = match setting.kind {
            SettingKind::Choice => {
                let entries: Vec<_> = setting.options.iter().cloned().map(Entry).collect();
                let now = entries.iter().position(|one| one.0.value == value);
                let state =
                    cx.new(|cx| SelectState::new(entries, now.map(IndexPath::new), window, cx));
                let chosen = cx.subscribe(
                    &state,
                    move |this, _, event: &SelectEvent<Vec<Entry>>, cx| {
                        let SelectEvent::Confirm(Some(value)) = event else {
                            return;
                        };
                        if this.fields.get(&id).is_some_and(|one| one.known != *value) {
                            this.change(&id, value.clone(), cx);
                        }
                    },
                );
                (Editor::List(state), chosen)
            }
            SettingKind::Long => {
                let state = cx.new(|cx| {
                    TextareaState::new(window, cx)
                        .auto_grow(3, 8)
                        .default_value(value)
                });
                let left = cx.subscribe(&state, move |this, _, event: &InputEvent, cx| {
                    if matches!(event, InputEvent::Blur) {
                        this.store(&id, false, cx);
                    }
                });
                (Editor::Long(state), left)
            }
            _ => {
                let state = cx.new(|cx| {
                    InputState::new(window, cx)
                        .masked(secret)
                        .default_value(value)
                });
                let typed =
                    cx.subscribe(&state, move |this, _, event: &InputEvent, cx| match event {
                        InputEvent::PressEnter { .. } if secret => this.save_secret(&id, cx),
                        InputEvent::PressEnter { .. } => this.store(&id, true, cx),
                        InputEvent::Blur if !secret => this.store(&id, false, cx),
                        _ => {}
                    });
                (Editor::Line(state), typed)
            }
        };
        Field {
            editor,
            known: setting.value.clone(),
            options: setting.options.clone(),
            sent: None,
            _subscription: subscription,
        }
    }

    #[cfg(test)]
    pub fn write(&self, id: &str, text: &str, window: &mut Window, cx: &mut Context<Self>) {
        self.fields[id].put(text, window, cx);
    }

    #[cfg(test)]
    pub fn written(&self, id: &str, cx: &App) -> String {
        self.fields[id].text(cx)
    }

    // ── looks ────────────────────────────────────────────────────────────────

    /// The groups to draw, each with its page when they come from several.
    pub fn shown(&self, query: &str) -> Vec<(String, SettingGroup)> {
        if query.is_empty() {
            let page = self.pages.get(self.page);
            let groups = page.map(|page| page.groups.clone()).unwrap_or_default();
            return groups.into_iter().map(|one| (String::new(), one)).collect();
        }
        let has = |text: &str| text.to_lowercase().contains(query);
        let mut found = Vec::new();
        for page in &self.pages {
            for group in &page.groups {
                let mut group = group.clone();
                if !has(&group.title) {
                    group
                        .settings
                        .retain(|one| has(&one.label) || has(&one.help));
                    if group.settings.is_empty() {
                        continue;
                    }
                }
                group.folded = false;
                found.push((page.title.clone(), group));
            }
        }
        found
    }

    fn search(&self) -> impl IntoElement + use<> {
        Input::new(&self.query)
            .aria_label(Word::Search.say(self.language))
            .cleanable(true)
    }

    fn side(
        &self,
        colors: &Colors,
        searching: bool,
        narrow: bool,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        div()
            .id("pages")
            .when(!narrow, |side| side.w(dp(SIDE)))
            .flex_shrink_0()
            .overflow_y_scroll()
            .h_full()
            .p(dp(12.0))
            .flex()
            .flex_col()
            .gap_1()
            .border_r_1()
            .border_color(colors.rule)
            .when(!narrow, |side| {
                side.child(div().pb_2().child(self.search()))
            })
            .children(self.pages.iter().enumerate().map(|(i, page)| {
                let chosen = i == self.page && !searching;
                let (id, title) = (format!("page {}", page.id), page.title.clone());
                let icon = Some(page_icon(&page.id));
                let entry = if narrow {
                    let told = SharedString::from(title.clone());
                    pressed(id, title, icon, colors)
                        .tooltip(move |window, cx| Tooltip::new(told.clone()).build(window, cx))
                } else {
                    line(id, title, icon, colors)
                };
                entry
                    .text_color(if chosen { colors.live } else { colors.ink })
                    .when(chosen, |line| line.bg(colors.live.opacity(0.12)))
                    .on_click(cx.listener(move |this, _, window, cx| this.turn_to(i, window, cx)))
            }))
    }

    pub fn group(
        &mut self,
        page: &str,
        group: &SettingGroup,
        single: bool,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Div {
        let open = !group.folded || self.unfolded.contains(&group.title);
        let title = if page.is_empty() {
            group.title.clone()
        } else {
            format!("{page} · {}", group.title)
        };
        // A plugin is switched on without unfolding it.
        let (switch, rest) = match group.settings.split_first() {
            Some((first, rest)) if group.folded && group.headed => (Some(first), rest),
            _ => (None, group.settings.as_slice()),
        };
        let head = if group.folded {
            let key = group.title.clone();
            let icon = if open {
                "icons/chevron-down.svg"
            } else {
                "icons/chevron-right.svg"
            };
            let switch = switch.map(|one| {
                let mut one = one.clone();
                one.label = format!("{}: {}", group.title, one.label);
                self.control(&one, window, cx)
            });
            let name = line(format!("group {key}"), title, Some(icon), colors)
                .flex_1()
                .on_click(cx.listener(move |this, _, _, cx| {
                    if !this.unfolded.remove(&key) {
                        this.unfolded.insert(key.clone());
                    }
                    cx.notify();
                }));
            let row = div().flex().items_center().gap_2();
            Some(row.child(name).children(switch).into_any_element())
        } else {
            (!title.is_empty()).then(|| {
                div()
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(title)
                    .into_any_element()
            })
        };
        let answer = switch
            .filter(|one| self.speaks(&one.id))
            .map(|one| self.answer(one, colors, cx));
        let note = (open && !group.note.is_empty()).then(|| small(colors, &group.note));
        let settings: Vec<_> = if open {
            let each = rest.iter();
            each.enumerate()
                .map(|(i, one)| {
                    let row = self.setting(one, single, colors, window, cx);
                    row.when(i > 0, |row| {
                        row.border_t_1().border_color(colors.rule).pt(dp(14.0))
                    })
                })
                .collect()
        } else {
            vec![]
        };
        div()
            .flex()
            .flex_col()
            .gap(dp(14.0))
            .children(head)
            .children(answer)
            .children(note)
            .children(settings)
    }

    fn setting(
        &mut self,
        setting: &Setting,
        single: bool,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Div {
        // These are small enough to stand beside their words anywhere.
        let small_one = matches!(setting.kind, SettingKind::Toggle | SettingKind::Action);
        let under = setting.kind == SettingKind::Long || (single && !small_one);
        let control = self.control(setting, window, cx);
        // The label of a button is on the button.
        let named = setting.kind != SettingKind::Action;
        let words = div()
            .flex_1()
            .min_w_0()
            .when(named, |words| words.child(setting.label.clone()))
            .when(!setting.help.is_empty(), |words| {
                words.child(small(colors, &setting.help))
            });
        let row = if under {
            div().flex().flex_col().gap_2().child(words).child(control)
        } else {
            let control = div()
                .when(!(single && small_one), |control| control.w(dp(CONTROL)))
                .flex_shrink_0()
                .child(control);
            div()
                .flex()
                .items_start()
                .gap_4()
                .child(words)
                .child(control)
        };
        div()
            .flex()
            .flex_col()
            .gap(dp(6.0))
            .child(row)
            .when(self.speaks(&setting.id), |all| {
                all.child(self.answer(setting, colors, cx))
            })
    }

    fn speaks(&self, id: &str) -> bool {
        self.told.contains_key(id) || self.asking.as_ref().is_some_and(|(one, _)| one == id)
    }

    /// How the last change went, and what is asked before the next one.
    fn answer(&self, setting: &Setting, colors: &Colors, cx: &mut Context<Self>) -> Div {
        let told = self.told.get(&setting.id).map(|(ok, text)| {
            let color = if *ok { colors.live } else { colors.bad };
            div()
                .id(SharedString::from(format!("told {}", setting.id)))
                .role(Role::Status)
                .aria_label(text.clone())
                .text_size(dp(13.0))
                .text_color(color)
                .child(text.clone())
        });
        div()
            .flex()
            .flex_col()
            .gap(dp(6.0))
            .children(told)
            .children(self.question(setting, colors, cx))
    }

    fn question(
        &self,
        setting: &Setting,
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> Option<impl IntoElement + use<>> {
        let asking = self.asking.as_ref();
        asking.filter(|(id, _)| *id == setting.id)?;
        let text = if setting.confirm.is_empty() {
            Word::RemoveStored.say(self.language).to_owned()
        } else {
            setting.confirm.clone()
        };
        let buttons = div()
            .flex()
            .gap_2()
            .child(
                Button::new("no")
                    .label(Word::Cancel.say(self.language))
                    .on_click(cx.listener(|this, _, _, cx| this.give_up(cx))),
            )
            .child(
                Button::new("yes")
                    .danger()
                    .label(Word::Continue.say(self.language))
                    .on_click(cx.listener(|this, _, _, cx| this.confirm(cx))),
            );
        Some(
            div()
                .id("asking")
                .role(Role::Alert)
                .aria_label(text.clone())
                .p_3()
                .rounded(dp(10.0))
                .border_1()
                .border_color(colors.bad)
                .flex()
                .flex_col()
                .gap_2()
                .child(text)
                .child(buttons),
        )
    }

    fn control(
        &mut self,
        setting: &Setting,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let language = self.language;
        let label = setting.label.clone();
        let name = SharedString::from(setting.id.clone());
        let waiting = self.waiting.get(&setting.id).cloned();
        let busy = waiting.is_some();
        let id = setting.id.clone();
        match setting.kind {
            SettingKind::Toggle => {
                let on = waiting.as_ref().unwrap_or(&setting.value) == ON;
                let switch = Switch::new(name)
                    .checked(on)
                    .disabled(busy)
                    .accessibility_label(label)
                    .on_change(cx.listener(move |this, on: &bool, _, cx| {
                        this.change(&id, if *on { ON } else { OFF }.to_owned(), cx);
                    }));
                div().flex().justify_end().child(switch).into_any_element()
            }
            SettingKind::Action => {
                let button = Button::new(name)
                    .label(if busy {
                        Word::Wait.say(language).into()
                    } else {
                        label
                    })
                    .disabled(busy)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.change(&id, String::new(), cx);
                    }));
                div().flex().justify_end().child(button).into_any_element()
            }
            SettingKind::Secret => {
                let field = self.field(setting, window, cx);
                let Editor::Line(state) = &field.editor else {
                    unreachable!("a secret is typed in one line")
                };
                let input = Input::new(state).aria_label(label).disabled(busy);
                let remove = setting.id.clone();
                let stored = if setting.filled {
                    Word::Stored
                } else {
                    Word::NotStored
                };
                let word = if busy { Word::Wait } else { Word::Save };
                div()
                    .flex()
                    .flex_col()
                    .gap_2()
                    .child(stored.say(language))
                    .child(input)
                    .child(
                        div()
                            .flex()
                            .gap_2()
                            .child(
                                Button::new(SharedString::from(format!("save {id}")))
                                    .label(word.say(language))
                                    .disabled(busy)
                                    .on_click(
                                        cx.listener(move |this, _, _, cx| {
                                            this.save_secret(&id, cx)
                                        }),
                                    ),
                            )
                            .when(setting.filled, |row| {
                                row.child(
                                    Button::new(SharedString::from(format!("remove {remove}")))
                                        .ghost()
                                        .label(Word::Remove.say(language))
                                        .disabled(busy)
                                        .on_click(cx.listener(move |this, _, _, cx| {
                                            this.change(&remove, String::new(), cx);
                                        })),
                                )
                            }),
                    )
                    .into_any_element()
            }
            SettingKind::Folder => {
                let Editor::Line(state) = &self.field(setting, window, cx).editor else {
                    unreachable!("a folder is typed in one line")
                };
                let input = Input::new(state).aria_label(label.clone()).disabled(busy);
                let pick = Word::PickFolder.say(language);
                let button = Button::new(name)
                    .label(pick)
                    .accessibility_label(format!("{label}: {pick}"))
                    .disabled(busy)
                    .on_click(cx.listener(move |this, _, _, cx| {
                        this.pick_folder(id.clone(), cx);
                    }));
                let row = div().flex().gap_2();
                row.child(div().flex_1().min_w_0().child(input))
                    .child(button)
                    .into_any_element()
            }
            SettingKind::Squares => squares(name, label, &setting.value).into_any_element(),
            SettingKind::Swatches => {
                let chosen = waiting.unwrap_or_else(|| setting.value.clone());
                self.swatches(setting, &chosen, window, cx)
                    .into_any_element()
            }
            SettingKind::Choice if side_by_side(&setting.options) => {
                let chosen = waiting.unwrap_or_else(|| setting.value.clone());
                self.segments(setting, &chosen, window, cx)
                    .into_any_element()
            }
            SettingKind::Choice | SettingKind::Text | SettingKind::Long => {
                match &self.field(setting, window, cx).editor {
                    Editor::Line(state) => Input::new(state).aria_label(label).into_any_element(),
                    Editor::Long(state) => {
                        Textarea::new(state).aria_label(label).into_any_element()
                    }
                    Editor::List(state) => Select::new(state)
                        .accessibility_label(label)
                        .disabled(busy)
                        .into_any_element(),
                }
            }
        }
    }
}

impl Settings {
    /// One of several, with all of them in sight.
    fn choice(
        &self,
        setting: &Setting,
        option: &Choice,
        chosen: bool,
        window: &Window,
        cx: &mut Context<Self>,
    ) -> Stateful<Div> {
        let live = Colors::of(window).live;
        let (id, value) = (setting.id.clone(), option.value.clone());
        div()
            .id(SharedString::from(format!("{id} {value}")))
            .role(Role::RadioButton)
            .aria_label(format!("{}: {}", setting.label, option.label))
            .aria_toggled(chosen.into())
            .tab_index(0)
            .cursor_pointer()
            .border_1()
            .border_color(transparent_black())
            .focus_visible(move |style| style.border_color(live))
            .when(!chosen, |one| {
                one.on_click(cx.listener(move |this, _, _, cx| {
                    this.change(&id, value.clone(), cx);
                }))
            })
    }

    fn segments(
        &self,
        setting: &Setting,
        chosen: &str,
        window: &Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        let colors = Colors::of(window);
        div()
            .p(dp(3.0))
            .rounded(dp(9.0))
            .bg(colors.ink.opacity(0.07))
            .flex()
            .children(setting.options.iter().map(|option| {
                let on = option.value == chosen;
                self.choice(setting, option, on, window, cx)
                    .flex_1()
                    .py(dp(4.0))
                    .rounded(dp(7.0))
                    .flex()
                    .justify_center()
                    .whitespace_nowrap()
                    .text_size(dp(13.0))
                    .when(on, |one| one.bg(colors.live).text_color(colors.surface))
                    .when(!on, |one| one.hover(move |style| style.bg(colors.rule)))
                    .child(option.label.clone())
            }))
    }

    fn swatches(
        &self,
        setting: &Setting,
        chosen: &str,
        window: &Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        let colors = Colors::of(window);
        div()
            .flex()
            .justify_between()
            .children(setting.options.iter().map(|option| {
                let on = option.value == chosen;
                let color = look::swatch(&option.value, window).unwrap_or(colors.soft);
                let name = SharedString::from(option.label.clone());
                self.choice(setting, option, on, window, cx)
                    .tooltip(move |window, cx| Tooltip::new(name.clone()).build(window, cx))
                    .p(dp(3.0))
                    .rounded_full()
                    .when(on, |one| one.border_color(color))
                    .child(
                        div()
                            .size(dp(26.0))
                            .rounded_full()
                            .bg(color)
                            .text_color(colors.surface)
                            .flex()
                            .items_center()
                            .justify_center()
                            // A colour alone would not tell everyone.
                            .when(on, |dot| dot.child(Icon::empty().path("icons/check.svg"))),
                    )
            }))
    }
}

fn side_by_side(options: &[Choice]) -> bool {
    let letters: usize = options.iter().map(|one| one.label.chars().count()).sum();
    (2..=5).contains(&options.len()) && letters + options.len() * 2 <= SIDE_BY_SIDE
}

fn page_icon(id: &str) -> &'static str {
    match id {
        "general" => "icons/sliders-horizontal.svg",
        "assistant" => "icons/bot.svg",
        "models" => "icons/cpu.svg",
        "voice" => "icons/mic.svg",
        "control" => "icons/shield.svg",
        "schedules" => "icons/calendar-clock.svg",
        "memory" => "icons/brain.svg",
        "plugins" => "icons/puzzle.svg",
        "about" => "icons/info.svg",
        _ => "icons/settings.svg",
    }
}

/// A code for the camera of a phone. Always dark on white: many phones do not
/// read it the other way round.
fn squares(id: SharedString, label: String, value: &str) -> impl IntoElement + use<> {
    let rows: Vec<Vec<bool>> = value
        .lines()
        .map(|row| row.bytes().map(|one| one == b'1').collect())
        .collect();
    let picture = canvas(
        |_, _, _| (),
        move |bounds, _, window, _| {
            window.paint_quad(fill(bounds, white()));
            // Edges on whole pixels leave no light lines between the squares.
            let scale = window.scale_factor();
            let side = f32::from(bounds.size.width) / rows.len().max(1) as f32;
            let edge = |i: usize| dp((i as f32 * side * scale).round() / scale);
            for (y, row) in rows.iter().enumerate() {
                for x in (0..row.len()).filter(|x| row[*x]) {
                    let from = bounds.origin + point(edge(x), edge(y));
                    let to = bounds.origin + point(edge(x + 1), edge(y + 1));
                    window.paint_quad(fill(Bounds::from_corners(from, to), black()));
                }
            }
        },
    );
    div()
        .id(id)
        .role(Role::Image)
        .aria_label(label)
        .size(dp(CONTROL))
        .child(picture.size_full())
}

/// A row that is pressed, with its words on the left.
pub fn line(
    id: String,
    label: String,
    icon: Option<&'static str>,
    colors: &Colors,
) -> Stateful<Div> {
    pressed(id, label.clone(), icon, colors).child(div().min_w_0().child(label))
}

/// The same with its words only read out.
pub fn pressed(
    id: String,
    label: String,
    icon: Option<&'static str>,
    colors: &Colors,
) -> Stateful<Div> {
    let (live, rule) = (colors.live, colors.rule);
    div()
        .id(SharedString::from(id))
        .role(Role::Button)
        .aria_label(label.clone())
        .tab_index(0)
        .min_w_0()
        .px(dp(10.0))
        .py(dp(7.0))
        .rounded(dp(8.0))
        .border_1()
        .border_color(transparent_black())
        .focus_visible(move |style| style.border_color(live))
        .hover(move |style| style.bg(rule))
        .cursor_pointer()
        .flex()
        .items_center()
        .gap_2()
        .children(icon.map(|icon| Icon::empty().path(icon)))
}

pub fn small(colors: &Colors, text: &str) -> Div {
    div()
        .text_size(dp(13.0))
        .text_color(colors.soft)
        .child(text.to_owned())
}

impl Render for Settings {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        dress_frame(&mut self.is_glass, window);
        if std::mem::take(&mut self.regain) {
            self.focus.focus(window, cx);
        }
        let colors = Colors::of(window);
        let language = self.language;
        let query = self.query.read(cx).value().trim().to_lowercase();
        if self.translated.replace(language) != Some(language) {
            window.set_window_title(Word::Settings.say(language));
            self.query.update(cx, |query, cx| {
                query.set_placeholder(Word::Search.say(language), window, cx);
            });
            self.on_shelves.update(cx, |query, cx| {
                query.set_placeholder(Word::Search.say(language), window, cx);
            });
        }
        let dark = look::is_dark(window);
        if self.framed.replace(dark) != Some(dark) {
            platform::dark_frame(window, dark);
        }
        let width = window.viewport_size().width;
        let (narrow, single) = (width < dp(NARROW), width < dp(SINGLE));
        let title = match self.pages.get(self.page) {
            None => Word::Wait.say(language).to_owned(),
            Some(_) if !query.is_empty() => Word::Found.say(language).to_owned(),
            Some(page) => page.title.clone(),
        };
        let page = self.pages.get(self.page);
        let shelves = page.filter(|page| query.is_empty() && !page.shelves.is_empty());
        let shelves = shelves.cloned().map(|page| {
            let side = if narrow { 60.0 } else { SIDE };
            self.shelves_page(&page, width - dp(side), &colors, window, cx)
        });
        let shown = if shelves.is_some() {
            vec![]
        } else {
            self.shown(&query)
        };
        let nothing = (shown.is_empty() && !query.is_empty())
            .then(|| small(&colors, Word::NothingFound.say(language)));
        let groups: Vec<_> = shown
            .iter()
            .enumerate()
            .map(|(i, (page, group))| {
                // Folded ones stand together like the lines of a list.
                let near = i > 0 && group.folded && shown[i - 1].1.folded;
                let gap = if near { 2.0 } else { 30.0 };
                self.group(page, group, single, &colors, window, cx)
                    .mt(dp(gap))
            })
            .collect();
        div()
            .key_context("Settings")
            .track_focus(&self.focus)
            .on_action(cx.listener(Self::escape))
            .size_full()
            .flex()
            .bg(colors.card)
            .text_color(colors.ink)
            .text_size(dp(15.0))
            .child(self.side(&colors, !query.is_empty(), narrow, cx))
            .child(
                div()
                    .id("settings")
                    .flex_1()
                    .min_w_0()
                    .h_full()
                    .overflow_y_scroll()
                    .track_scroll(&self.scroll)
                    .p(dp(if single { 16.0 } else { 24.0 }))
                    .child(
                        div()
                            .max_w(dp(720.0))
                            .flex()
                            .flex_col()
                            .when(narrow, |all| all.child(div().pb_4().child(self.search())))
                            .when(shelves.is_none(), |all| {
                                all.child(
                                    div()
                                        .text_size(dp(22.0))
                                        .font_weight(FontWeight::SEMIBOLD)
                                        .child(title),
                                )
                            })
                            .children(shelves)
                            .children(nothing)
                            .children(groups),
                    ),
            )
    }
}
