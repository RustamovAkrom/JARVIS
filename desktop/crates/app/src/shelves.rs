//! A page of the settings with shelves: cards under tabs, and one card opened.
//! Which shelves there are and what stands on them comes from the core.

use gpui_kit::component::Icon;
use gpui_kit::component::button::Button;
use gpui_kit::component::input::Input;
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{GroupMark, SettingGroup, SettingPage};

use crate::look::{Colors, dp};
use crate::settings::{Settings, small};
use crate::words::Word;

/// What is only shown when something is to be added.
const ADD: &str = "add";

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum Only {
    #[default]
    All,
    /// Switched on or connected.
    On,
    /// The rest: off, not connected, broken.
    Off,
}

/// What of the page is in sight.
#[derive(Debug, Default)]
pub struct View {
    /// "" for every shelf.
    pub shelf: String,
    pub only: Only,
    /// The title of the card that is opened.
    pub opened: Option<String>,
}

/// The cards in sight, and what follows below them.
pub fn cards<'a>(
    page: &'a SettingPage,
    view: &View,
    query: &str,
) -> (Vec<&'a SettingGroup>, Vec<&'a SettingGroup>) {
    let adding = view.shelf == ADD;
    let has = |text: &str| text.to_lowercase().contains(query);
    let seen = |one: &&SettingGroup| {
        let here = if adding {
            one.shelf == ADD
        } else {
            one.shelf != ADD && (view.shelf.is_empty() || one.shelf == view.shelf)
        };
        let fits = adding
            || match view.only {
                Only::All => true,
                Only::On => one.mark == GroupMark::On,
                Only::Off => one.mark != GroupMark::On,
            };
        !one.shelf.is_empty() && here && fits && (has(&one.title) || has(&one.note))
    };
    let rest = page.groups.iter().filter(|one| one.shelf.is_empty());
    let rest = if adding || !query.is_empty() {
        vec![]
    } else {
        rest.collect()
    };
    (page.groups.iter().filter(seen).collect(), rest)
}

impl Settings {
    fn look_at(&mut self, change: impl FnOnce(&mut View), cx: &mut Context<Self>) {
        change(&mut self.shelves);
        self.regain = true;
        self.scroll_up();
        cx.notify();
    }

    /// Back from a card or from what can be added. False when there is nothing
    /// to go back from.
    pub fn step_back(&mut self, cx: &mut Context<Self>) -> bool {
        let deep = self.shelves.opened.is_some() || self.shelves.shelf == ADD;
        if deep {
            self.look_at(
                |view| {
                    if view.opened.take().is_none() {
                        view.shelf.clear();
                    }
                },
                cx,
            );
        }
        deep
    }

    /// A round tab. `id` is also what a test or a screen reader finds it by.
    fn tab(
        &self,
        id: String,
        label: String,
        chosen: bool,
        colors: &Colors,
        change: impl Fn(&mut View) + 'static,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let (live, rule) = (colors.live, colors.rule);
        div()
            .id(SharedString::from(id))
            .role(Role::Tab)
            .aria_label(label.clone())
            .aria_selected(chosen)
            .tab_index(0)
            .cursor_pointer()
            .px(dp(12.0))
            .py(dp(5.0))
            .rounded_full()
            .border_1()
            .border_color(transparent_black())
            .focus_visible(move |style| style.border_color(live))
            .text_size(dp(13.0))
            .when(chosen, |one| one.bg(live.opacity(0.14)).text_color(live))
            .when(!chosen, |one| {
                one.text_color(colors.soft)
                    .hover(move |style| style.bg(rule))
            })
            .on_click(cx.listener(move |this, _, _, cx| this.look_at(&change, cx)))
            .child(label)
            .into_any_element()
    }

    fn picture(group: &SettingGroup, side: f32, colors: &Colors) -> Div {
        let first = group.title.chars().next().unwrap_or(' ');
        // Always the same colour for the same name.
        let turn = group.title.bytes().fold(7_u32, |sum, one| {
            sum.wrapping_mul(31).wrapping_add(u32::from(one))
        });
        let color = if group.icon.is_empty() {
            hsla((turn % 360) as f32 / 360.0, 0.55, 0.5, 1.0)
        } else {
            colors.live
        };
        div()
            .size(dp(side))
            .flex_shrink_0()
            .rounded(dp(side * 0.28))
            .bg(color.opacity(0.16))
            .text_color(color)
            .flex()
            .items_center()
            .justify_center()
            .map(|tile| {
                if group.icon.is_empty() {
                    tile.font_weight(FontWeight::SEMIBOLD)
                        .text_size(dp(side * 0.45))
                        .child(first.to_uppercase().to_string())
                } else {
                    let path = format!("icons/{}.svg", group.icon);
                    tile.child(Icon::empty().path(path))
                }
            })
    }

    /// In words and with a dot, for a colour alone does not tell everyone.
    fn state(&self, group: &SettingGroup, colors: &Colors) -> Option<Div> {
        let color = match group.mark {
            GroupMark::On => colors.live,
            GroupMark::Problem => colors.bad,
            GroupMark::Off | GroupMark::None => colors.soft,
        };
        let word = match group.mark {
            GroupMark::On => Word::IsOn,
            _ => Word::IsOff,
        };
        let text = if !group.state.is_empty() {
            group.state.clone()
        } else if group.mark == GroupMark::None {
            return None;
        } else {
            word.say(self.language()).to_owned()
        };
        Some(
            div()
                .flex()
                .items_center()
                .gap(dp(5.0))
                .text_size(dp(12.0))
                .text_color(color)
                .child(div().size(dp(6.0)).rounded_full().bg(color))
                .child(text),
        )
    }

    fn card(
        &self,
        group: &SettingGroup,
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        let (live, rule) = (colors.live, colors.rule);
        let title = group.title.clone();
        let about = div()
            .text_size(dp(12.5))
            .text_color(colors.soft)
            .line_clamp(2)
            .text_ellipsis()
            .child(group.note.clone());
        div()
            .id(SharedString::from(format!("card {title}")))
            .role(Role::Button)
            .aria_label(format!("{title}. {}. {}", group.state, group.note))
            .tab_index(0)
            .cursor_pointer()
            .min_w_0()
            .p(dp(12.0))
            .rounded(dp(12.0))
            .border_1()
            .border_color(rule)
            .focus_visible(move |style| style.border_color(live))
            .hover(move |style| style.bg(rule.opacity(0.5)))
            .on_click(cx.listener(move |this, _, _, cx| {
                let title = title.clone();
                this.look_at(|view| view.opened = Some(title), cx);
            }))
            .flex()
            .gap(dp(11.0))
            .child(Self::picture(group, 36.0, colors))
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .flex()
                    .flex_col()
                    .gap(dp(3.0))
                    .child(
                        div()
                            .font_weight(FontWeight::MEDIUM)
                            .text_size(dp(14.0))
                            .child(group.title.clone()),
                    )
                    .child(about)
                    .children(self.state(group, colors)),
            )
    }

    fn opened_card(
        &mut self,
        group: &SettingGroup,
        single: bool,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Div {
        let steps = group.steps.iter().enumerate().map(|(i, step)| {
            let number = div()
                .w(dp(20.0))
                .flex_shrink_0()
                .text_color(colors.live)
                .child(format!("{}.", i + 1));
            let many = group.steps.len() > 1;
            div()
                .flex()
                .text_size(dp(13.5))
                .when(many, |row| row.child(number))
                .child(div().flex_1().min_w_0().child(step.clone()))
        });
        let steps = (!group.steps.is_empty()).then(|| {
            div()
                .p(dp(14.0))
                .rounded(dp(12.0))
                .bg(colors.live.opacity(0.07))
                .flex()
                .flex_col()
                .gap(dp(8.0))
                .children(steps)
        });
        let mut plain = group.clone();
        (plain.folded, plain.headed) = (false, false);
        (plain.title, plain.note) = (String::new(), String::new());
        let settings = self.group("", &plain, single, colors, window, cx);
        let words = div()
            .flex_1()
            .min_w_0()
            .flex()
            .flex_col()
            .gap(dp(4.0))
            .child(
                div()
                    .text_size(dp(20.0))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(group.title.clone()),
            )
            .child(small(colors, &group.note))
            .children(self.state(group, colors));
        div()
            .flex()
            .flex_col()
            .gap(dp(18.0))
            .child(
                div()
                    .flex()
                    .gap(dp(14.0))
                    .child(Self::picture(group, 48.0, colors))
                    .child(words),
            )
            .children(steps)
            .child(settings)
    }

    pub fn shelves_page(
        &mut self,
        page: &SettingPage,
        width: Pixels,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Div {
        let language = self.language();
        let single = width < dp(crate::settings::SINGLE);
        let back = |this: &Self, cx: &mut Context<Self>| {
            let _ = this;
            Button::new("back")
                .icon(Icon::empty().path("icons/arrow-left.svg"))
                .label(Word::Back.say(language))
                .on_click(cx.listener(|this, _, _, cx| {
                    this.step_back(cx);
                }))
        };
        let all = div().flex().flex_col().gap(dp(16.0));
        let title = self.shelves.opened.clone();
        // Connected or removed, the card may be gone by now.
        let opened = title.and_then(|title| page.groups.iter().find(|one| one.title == title));
        if let Some(group) = opened.cloned() {
            let back = div().flex().child(back(self, cx));
            let card = self.opened_card(&group, single, colors, window, cx);
            return all.child(back).child(card);
        }
        self.shelves.opened = None;
        let adding = self.shelves.shelf == ADD;
        let query = self.query_text(cx);
        let (cards, rest) = cards(page, &self.shelves, &query);
        let (cards, rest): (Vec<_>, Vec<_>) = (
            cards.into_iter().cloned().collect(),
            rest.into_iter().cloned().collect(),
        );
        let heading = if adding {
            Word::Add.say(language).to_owned()
        } else {
            page.title.clone()
        };
        let button = if adding {
            back(self, cx)
        } else {
            Button::new("add")
                .icon(Icon::empty().path("icons/plus.svg"))
                .label(Word::Add.say(language))
                .on_click(cx.listener(|this, _, _, cx| {
                    this.look_at(|view| view.shelf = ADD.to_owned(), cx);
                }))
        };
        let head = div()
            .flex()
            .items_center()
            .justify_between()
            .child(
                div()
                    .text_size(dp(22.0))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(heading),
            )
            .child(button);
        let tabs = (!adding).then(|| {
            let every = [(String::new(), Word::All.say(language).to_owned())];
            let named = page.shelves.iter();
            let named = named.map(|one| (one.value.clone(), one.label.clone()));
            let shelves: Vec<_> = every
                .into_iter()
                .chain(named)
                .map(|(value, label)| {
                    let chosen = self.shelves.shelf == value;
                    let id = format!("shelf {value}");
                    let to = move |view: &mut View| view.shelf.clone_from(&value);
                    self.tab(id, label, chosen, colors, to, cx)
                })
                .collect();
            let only = [
                (Only::On, Word::OnlyOn, "only on"),
                (Only::Off, Word::OnlyOff, "only off"),
            ]
            .map(|(only, word, id)| {
                let chosen = self.shelves.only == only;
                // Pressed again it shows everything.
                let to = if chosen { Only::All } else { only };
                let label = word.say(language).to_owned();
                self.tab(
                    id.to_owned(),
                    label,
                    chosen,
                    colors,
                    move |view| view.only = to,
                    cx,
                )
            });
            div()
                .flex()
                .flex_wrap()
                .items_center()
                .gap(dp(4.0))
                .children(shelves)
                .child(div().w(dp(1.0)).h(dp(16.0)).mx(dp(6.0)).bg(colors.rule))
                .children(only)
        });
        let search = (!adding).then(|| {
            Input::new(self.shelf_search())
                .aria_label(Word::Search.say(language))
                .prefix(Icon::empty().path("icons/search.svg"))
                .cleanable(true)
        });
        let nothing = cards
            .is_empty()
            .then(|| small(colors, Word::NothingFound.say(language)));
        let columns = if single { 1 } else { 2 };
        let cards: Vec<_> = cards
            .iter()
            .map(|one| self.card(one, colors, cx).into_any_element())
            .collect();
        let rest: Vec<_> = rest
            .iter()
            .map(|one| self.group("", one, single, colors, window, cx).pt(dp(14.0)))
            .collect();
        all.child(head)
            .children(search)
            .children(tabs)
            .children(nothing)
            .child(
                div()
                    .grid()
                    .grid_cols(columns)
                    .gap(dp(10.0))
                    .children(cards),
            )
            .children(rest)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use core::prelude::v1::test;

    fn card(title: &str, shelf: &str, mark: GroupMark) -> SettingGroup {
        SettingGroup {
            title: title.into(),
            note: format!("About {title}."),
            folded: false,
            headed: false,
            settings: vec![],
            shelf: shelf.into(),
            state: String::new(),
            mark,
            icon: String::new(),
            steps: vec![],
        }
    }

    fn seen(view: &View, query: &str) -> (Vec<String>, usize) {
        let page = SettingPage {
            id: "plugins".into(),
            title: "Plugins".into(),
            groups: vec![
                card("Notion", "apps", GroupMark::Off),
                card("Gmail", "apps", GroupMark::On),
                card("Compare", "skills", GroupMark::On),
                card("Write a skill", ADD, GroupMark::None),
                card("Rules", "", GroupMark::None),
            ],
            shelves: vec![],
        };
        let (cards, rest) = cards(&page, view, query);
        let titles = cards.iter().map(|one| one.title.clone()).collect();
        (titles, rest.len())
    }

    #[test]
    fn a_shelf_a_filter_and_a_word_narrow_the_cards() {
        let mut view = View::default();
        assert_eq!(
            seen(&view, ""),
            (["Notion", "Gmail", "Compare"].map(String::from).into(), 1)
        );
        view.shelf = "apps".into();
        view.only = Only::On;
        assert_eq!(seen(&view, "").0, ["Gmail"]);
        view.only = Only::Off;
        assert_eq!(seen(&view, "").0, ["Notion"]);
        view = View::default();
        assert_eq!(seen(&view, "about comp"), (vec!["Compare".into()], 0));
    }

    #[test]
    fn what_can_be_added_is_apart_and_never_filtered() {
        let view = View {
            shelf: ADD.into(),
            only: Only::On,
            opened: None,
        };
        assert_eq!(seen(&view, ""), (vec!["Write a skill".into()], 0));
    }
}
