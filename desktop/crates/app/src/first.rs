//! The first start, step by step: which model, on which computer, what is agreed
//! to, in which language, and what JARVIS may do. The same window is used later
//! to choose another model.
//!
//! What there is to choose, and every word about a model, comes from the core.

use std::collections::BTreeSet;
use std::sync::Arc;
use std::time::{Duration, Instant};

use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::input::{Input, InputEvent, InputState};
use gpui_kit::component::{Disableable, Icon};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{
    Access, Choice, Command, KeyUse, SetupControl, SetupModel, SetupRight, SetupSkills, SetupTerm,
    State, Trial,
};

use crate::assistant::Escape;
use crate::desk::Desk;
use crate::link::Link;
use crate::look::{Colors, dp};
use crate::orb::{Look, Orb};
use crate::platform::{self, Hold};
use crate::sound::{self, Sound};
use crate::style::{
    self, MoveWindow, Placed, Placement, SharedPlaces, card, follow_theme, margin, screen, tool,
    width_on,
};
use crate::words::{Language, Word};

const WIDTH: f32 = 640.0;
const AROUND: f32 = 310.0;
const LONGEST: f32 = 600.0;
const ORB: f32 = 104.0;
const TURN: Duration = Duration::from_millis(260);
/// Long enough to be read, and to see the smile.
const READY: Duration = Duration::from_millis(2600);
/// How often, and how long in all, it looks whether JARVIS has started.
const LOOK: Duration = Duration::from_millis(200);
const PATIENCE: u32 = 100;
/// So many models of the internet are shown at once.
const FEW: usize = 5;

pub fn first_size() -> Size<Pixels> {
    size(dp(WIDTH) + margin() * 2.0, dp(520.0))
}

/// Everything there is to choose, as the core told it.
#[derive(Debug, Clone, PartialEq)]
pub struct Offer {
    pub only_model: bool,
    pub language: String,
    pub languages: Vec<Choice>,
    pub country: String,
    pub system: String,
    pub systems: Vec<Choice>,
    pub models: Vec<SetupModel>,
    pub terms: Vec<SetupTerm>,
    pub agree: String,
    pub controls: Vec<SetupControl>,
    pub microphones: Vec<Choice>,
    pub microphone: String,
    pub voices: Vec<Choice>,
    pub voice: String,
    pub skills: Vec<SetupSkills>,
}

/// How the model answered.
#[derive(Debug, Clone, PartialEq)]
pub struct Answer {
    pub ok: bool,
    pub text: String,
    pub models: Vec<String>,
    pub name: String,
    pub warning: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Step {
    Model,
    Key,
    System,
    Terms,
    Language,
    Ears,
    Voice,
    Rights,
    Skills,
    Done,
}

const WHOLE: [Step; 9] = [
    Step::Model,
    Step::Key,
    Step::System,
    Step::Terms,
    Step::Language,
    Step::Ears,
    Step::Voice,
    Step::Rights,
    Step::Skills,
];

pub struct First {
    offer: Offer,
    step: Step,
    model: Option<usize>,
    more: bool,
    system: String,
    control: String,
    microphone: String,
    voice: String,
    /// The names of those that are ticked.
    skills: BTreeSet<String>,
    /// What is being tried now, and how the last trial went.
    trying: Option<(Trial, String)>,
    tried: Option<(Trial, bool, String)>,
    /// How loud the microphone is.
    loud: f32,
    agreed: bool,
    consent: bool,
    /// What the chosen control wants to be ticked.
    confirmed: bool,
    key: Entity<InputState>,
    address: Entity<InputState>,
    name: Entity<InputState>,
    country: Entity<InputState>,
    checking: bool,
    answer: Option<Answer>,
    /// What was sent to be checked; a change makes the answer worthless.
    checked: [String; 3],
    saving: bool,
    problem: String,
    copied: bool,
    /// The key can be read on the screen.
    seen: bool,
    link: Link,
    desk: WeakEntity<Desk>,
    orb: Orb,
    drawn: Instant,
    painted: Option<(Arc<RenderImage>, usize, Hsla)>,
    /// The next picture is on its way.
    painting: bool,
    _leaving: Option<Task<()>>,
    still: bool,
    placement: Placement,
    focus: FocusHandle,
    scroll: ScrollHandle,
    pub window: AnyWindowHandle,
    _subscriptions: Vec<Subscription>,
}

impl First {
    pub fn new(
        offer: Offer,
        link: Link,
        desk: WeakEntity<Desk>,
        places: SharedPlaces,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> First {
        follow_theme(window, cx);
        let mut placement = Placement::new("setup", Hold::Corner, places);
        if let Some(whole) = platform::whole_screen(window) {
            let wide = f32::from(first_size().width) * window.scale_factor();
            let left = (whole.left + whole.right - wide as i32) / 2;
            let top = whole.top + (whole.bottom - whole.top) / 9;
            placement.begin_at((left, top));
        }
        placement.come_out(window);
        let mut line = |masked: bool, text: &str, hint: &'static str| {
            let text = text.to_owned();
            cx.new(|cx| {
                InputState::new(window, cx)
                    .masked(masked)
                    .placeholder(hint)
                    .default_value(text)
            })
        };
        let language = Language::from_code(&offer.language);
        let key = line(true, "", "");
        let address = line(false, "", "");
        let name = line(false, "", Word::SetupModelHint.say(language));
        let country = line(false, &offer.country, "UZ");
        let mut subscriptions = vec![
            cx.observe_window_appearance(window, |_, window, cx| {
                follow_theme(window, cx);
                cx.notify();
            }),
            cx.observe_window_activation(window, |this, window, cx| {
                this.placement.keep_glass(window, cx);
            }),
            cx.observe_window_bounds(window, |this, window, cx| {
                this.placement.moved(window, cx);
            }),
        ];
        for one in [&key, &address, &name] {
            subscriptions.push(
                cx.subscribe(one, |this, _, event: &InputEvent, cx| match event {
                    InputEvent::PressEnter { .. } => this.check(cx),
                    InputEvent::Change => this.typed(cx),
                    _ => {}
                }),
            );
        }
        let focus = cx.focus_handle();
        focus.focus(window, cx);
        let this = cx.weak_entity();
        window.on_window_should_close(cx, move |_, cx| {
            let _ = this.update(cx, |this, cx| this.leave(cx));
            true
        });
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Listening));
        First {
            system: offer.system.clone(),
            control: offer
                .controls
                .first()
                .map_or(String::new(), |c| c.value.clone()),
            microphone: offer.microphone.clone(),
            voice: offer.voice.clone(),
            skills: ticked(&offer),
            trying: None,
            tried: None,
            loud: 0.0,
            offer,
            step: Step::Model,
            model: None,
            more: false,
            agreed: false,
            consent: false,
            confirmed: false,
            key,
            address,
            name,
            country,
            checking: false,
            answer: None,
            checked: Default::default(),
            saving: false,
            problem: String::new(),
            copied: false,
            seen: false,
            link,
            desk,
            orb,
            drawn: Instant::now(),
            painted: None,
            painting: false,
            _leaving: None,
            still: platform::wants_stillness(),
            placement,
            focus,
            scroll: ScrollHandle::new(),
            window: window.window_handle(),
            _subscriptions: subscriptions,
        }
    }

    fn language(&self) -> Language {
        Language::from_code(&self.offer.language)
    }

    fn say(&self, word: Word) -> &'static str {
        word.say(self.language())
    }

    /// Only before there is a conversation: later the microphone would hear it.
    fn sound(&self, sound: Sound) {
        if !self.offer.only_model {
            sound::play(sound);
        }
    }

    fn chosen(&self) -> Option<&SetupModel> {
        self.offer.models.get(self.model?)
    }

    fn control(&self) -> Option<&SetupControl> {
        let mut all = self.offer.controls.iter();
        all.find(|one| one.value == self.control)
    }

    /// What was ticked counts for one choice only.
    pub fn allow(&mut self, control: &str, cx: &mut Context<Self>) {
        if self.control != control {
            control.clone_into(&mut self.control);
            self.confirmed = false;
            self.orb.blink();
            self.sound(Sound::Step(self.number()));
            cx.notify();
        }
    }

    #[cfg(test)]
    pub fn confirm(&mut self) {
        self.confirmed = true;
    }

    /// The same in another language, or once more. What was typed stays.
    pub fn show(&mut self, offer: Offer, window: &mut Window, cx: &mut Context<Self>) {
        // What can be chosen may have been found out only now.
        if self.offer.skills.is_empty() {
            self.skills = ticked(&offer);
        }
        self.offer = offer;
        self.tried = None;
        let hint = self.say(Word::SetupModelHint);
        self.name
            .update(cx, |field, cx| field.set_placeholder(hint, window, cx));
        // It was said in the other language.
        self.answer = self.answer.take().filter(|one| one.ok);
        self.problem.clear();
        cx.notify();
    }

    pub fn told(&mut self, answer: Answer, cx: &mut Context<Self>) {
        self.checking = false;
        if self.step != Step::Key {
            return;
        }
        if answer.ok {
            self.orb.please();
            self.sound(Sound::Good);
        } else {
            self.orb.surprise();
            self.sound(Sound::Wrong);
        }
        self.answer = Some(answer);
        self.scroll.scroll_to_bottom();
        cx.notify();
    }

    pub fn kept(&mut self, ok: bool, text: String, cx: &mut Context<Self>) {
        self.saving = false;
        self.checking = false;
        self.problem = text;
        if ok {
            self.step = Step::Done;
            self.orb.please();
            self.sound(Sound::Ready);
            let window = self.window;
            self._leaving = Some(cx.spawn(async move |this, cx| {
                cx.background_executor().timer(READY).await;
                // So that what comes next follows at once, and not after a gap.
                for _ in 0..PATIENCE {
                    let starting = |this: &mut First, cx: &mut Context<First>| {
                        let desk = this.desk.read_with(cx, |desk, _| desk.is_starting());
                        desk.unwrap_or(false)
                    };
                    if !this.update(cx, starting).unwrap_or(false) {
                        break;
                    }
                    cx.background_executor().timer(LOOK).await;
                }
                let _ = window.update(cx, |_, window, cx| {
                    let _ = this.update(cx, |this, cx| this.close(window, cx));
                });
            }));
        } else {
            self.orb.surprise();
            self.sound(Sound::Wrong);
        }
        cx.notify();
    }

    /// How the microphone or the voice was.
    pub fn heard(&mut self, what: Trial, ok: bool, text: String, cx: &mut Context<Self>) {
        self.trying = None;
        self.loud = 0.0;
        self.orb.hear(0.0);
        if what == Trial::Microphone {
            if ok {
                self.orb.please();
            } else {
                self.orb.surprise();
            }
        }
        self.tried = Some((what, ok, text));
        cx.notify();
    }

    /// The core tells how loud it is while the microphone is tried.
    pub fn level(&mut self, value: f32, cx: &mut Context<Self>) {
        // Falls slowly, so that a word can be seen.
        self.loud = value.max(self.loud * 0.8);
        self.orb.hear(value);
        cx.notify();
    }

    pub fn try_it(&mut self, what: Trial, name: String, cx: &mut Context<Self>) {
        if self.trying.is_some() {
            return;
        }
        self.trying = Some((what, name.clone()));
        self.tried = None;
        self.link.send(match what {
            Trial::Microphone => Command::TryMicrophone { name },
            Trial::Voice => Command::HearVoice { voice: name },
        });
        cx.notify();
    }

    /// The core went away or refused: nobody will answer any more.
    pub fn failed(&mut self, text: String, cx: &mut Context<Self>) {
        self.checking = false;
        self.saving = false;
        self.trying = None;
        self.problem = text;
        cx.notify();
    }

    pub fn raise(&self, window: &Window, cx: &App) {
        self.placement.raise(window, cx);
        window.activate_window();
    }

    fn leave(&mut self, cx: &mut Context<Self>) {
        let _ = self.desk.update(cx, |desk, cx| desk.first_closed(cx));
    }

    pub fn close(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.leave(cx);
        self.go_back(window, cx);
    }

    pub fn go_back(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.placement.go_back(window, cx);
    }

    // ── steps ────────────────────────────────────────────────────────────────

    fn steps(&self) -> Vec<Step> {
        if self.offer.only_model {
            return WHOLE[..2].to_vec();
        }
        // Other models speak with a voice of this computer.
        let other = self.chosen().is_some_and(|one| one.id != "gemini");
        let here = |step: &Step| !(other && *step == Step::Voice);
        WHOLE.into_iter().filter(here).collect()
    }

    fn number(&self) -> usize {
        let steps = self.steps();
        steps
            .iter()
            .position(|one| *one == self.step)
            .unwrap_or(steps.len())
    }

    fn go(&mut self, step: Step, window: &mut Window, cx: &mut Context<Self>) {
        if step == self.step {
            return;
        }
        self.step = step;
        self.problem.clear();
        self.tried = None;
        self.scroll.set_offset(point(px(0.0), px(0.0)));
        self.orb.blink();
        self.sound(Sound::Step(self.number()));
        let field = match self.chosen() {
            Some(model) if step == Step::Key => {
                if !model.address.is_empty() {
                    Some(&self.address)
                } else if model.key != KeyUse::None {
                    Some(&self.key)
                } else {
                    None
                }
            }
            _ => None,
        };
        match field {
            Some(field) => field.update(cx, |field, cx| field.focus(window, cx)),
            None => self.focus.focus(window, cx),
        }
        cx.notify();
    }

    pub fn choose(&mut self, model: usize, window: &mut Window, cx: &mut Context<Self>) {
        if self.checking {
            return;
        }
        if self.model != Some(model) {
            self.model = Some(model);
            self.answer = None;
            self.copied = false;
            self.consent = false;
            let address = self.offer.models[model].address.clone();
            for (field, text) in [
                (&self.key, String::new()),
                (&self.address, address),
                (&self.name, String::new()),
            ] {
                field.update(cx, |field, cx| field.set_value(text, window, cx));
            }
        }
        self.go(Step::Key, window, cx);
    }

    #[cfg(test)]
    pub fn step(&self) -> Step {
        self.step
    }

    #[cfg(test)]
    pub fn agree(&mut self, agreed: bool, consent: bool) {
        (self.agreed, self.consent) = (agreed, consent);
    }

    fn written(&self, cx: &App) -> [String; 3] {
        [&self.key, &self.address, &self.name].map(|one| one.read(cx).value().trim().to_owned())
    }

    /// Whether the answer is about what stands in the fields now.
    fn answered(&self, cx: &App) -> bool {
        self.answer.as_ref().is_some_and(|one| one.ok) && self.written(cx) == self.checked
    }

    fn typed(&mut self, cx: &mut Context<Self>) {
        if !self.checking && self.written(cx) != self.checked {
            self.answer = None;
        }
        self.problem.clear();
        cx.notify();
    }

    pub fn check(&mut self, cx: &mut Context<Self>) {
        if self.checking || self.step != Step::Key {
            return;
        }
        let Some(model) = self.chosen().map(|one| one.id.clone()) else {
            return;
        };
        self.checked = self.written(cx);
        let [key, address, name] = self.checked.clone();
        self.checking = true;
        self.answer = None;
        self.problem.clear();
        self.link.send(Command::CheckModel {
            model,
            key,
            address,
            name,
        });
        cx.notify();
    }

    fn paste(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let text = cx.read_from_clipboard().and_then(|one| one.text());
        if let Some(text) = text.filter(|text| !text.trim().is_empty()) {
            let text = text.trim().to_owned();
            self.key
                .update(cx, |field, cx| field.set_value(text, window, cx));
            // An address of one's own may still be missing.
            if self.chosen().is_some_and(|one| one.address.is_empty()) {
                self.check(cx);
            }
        }
    }

    /// Whether this step has all it needs.
    fn complete(&self, cx: &App) -> bool {
        match self.step {
            Step::Model => self.model.is_some(),
            Step::Key => self.answered(cx),
            Step::Terms => {
                let asked = self.chosen().is_some_and(|one| !one.consent.is_empty());
                self.agreed && (self.consent || !asked)
            }
            Step::Language => {
                let country = self.country.read(cx).value();
                let country = country.trim();
                country.is_empty()
                    || country.len() == 2 && country.chars().all(|c| c.is_ascii_alphabetic())
            }
            Step::System | Step::Ears | Step::Voice | Step::Skills => true,
            Step::Rights => {
                self.confirmed || self.control().is_none_or(|one| one.confirm.is_empty())
            }
            Step::Done => false,
        }
    }

    pub fn on(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if !self.complete(cx) || self.saving {
            return;
        }
        match self.steps().get(self.number() + 1) {
            Some(next) => self.go(*next, window, cx),
            None => self.finish(cx),
        }
    }

    fn back(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.saving || self.checking {
            return;
        }
        if let Some(before) = self.number().checked_sub(1) {
            self.go(self.steps()[before], window, cx);
        }
    }

    fn finish(&mut self, cx: &mut Context<Self>) {
        let (Some(model), Some(answer)) = (self.chosen(), &self.answer) else {
            return;
        };
        let [key, address, _] = self.checked.clone();
        let country = self.country.read(cx).value().trim().to_uppercase();
        let command = Command::FinishSetup {
            model: model.id.clone(),
            key,
            address,
            name: answer.name.clone(),
            language: self.offer.language.clone(),
            country,
            system: self.system.clone(),
            control: self.control.clone(),
            agreed: self.agreed,
            consent: self.consent,
            confirmed: self.confirmed,
            microphone: self.microphone.clone(),
            voice: if self.steps().contains(&Step::Voice) {
                self.voice.clone()
            } else {
                String::new()
            },
            skills: Some(self.skills.iter().cloned().collect()),
        };
        self.saving = true;
        self.problem.clear();
        self.link.send(command);
        cx.notify();
    }

    fn speak(&mut self, language: &str, cx: &mut Context<Self>) {
        if self.offer.language != language {
            self.sound(Sound::Step(self.number()));
            self.link.send(Command::OpenSetup {
                language: language.to_owned(),
            });
            cx.notify();
        }
    }
}

fn ticked(offer: &Offer) -> BTreeSet<String> {
    let all = offer.skills.iter().flat_map(|group| &group.skills);
    all.filter(|one| one.on).map(|one| one.id.clone()).collect()
}

// ── how it looks ─────────────────────────────────────────────────────────────

/// A thing that can be chosen: a mark, a title, and what it is.
struct Choosable {
    id: (&'static str, usize),
    icon: &'static str,
    title: String,
    note: String,
    badge: Option<Word>,
    on: bool,
}

type Press = Box<dyn Fn(&mut First, &mut Window, &mut Context<First>)>;

impl First {
    fn option(
        &self,
        one: Choosable,
        press: Press,
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> Stateful<Div> {
        let (live, rule) = (colors.live, colors.rule);
        let mark = if one.on { "icons/check.svg" } else { one.icon };
        let badge = one.badge.map(|word| {
            div()
                .flex_shrink_0()
                .px(dp(8.0))
                .py(dp(1.0))
                .rounded_full()
                .bg(live.opacity(0.16))
                .text_size(dp(12.0))
                .child(self.say(word))
        });
        div()
            .id(one.id)
            .role(Role::Button)
            .aria_label(format!("{}. {}", one.title, one.note))
            .tab_index(0)
            .cursor_pointer()
            .flex()
            .items_center()
            .gap(dp(12.0))
            .px(dp(14.0))
            .py(dp(10.0))
            .rounded(dp(12.0))
            .border_1()
            .border_color(if one.on { live } else { rule })
            .when(one.on, |it| it.bg(live.opacity(0.1)))
            .hover(move |style| style.border_color(live).bg(live.opacity(0.08)))
            .focus_visible(move |style| style.border_color(live))
            .on_click(cx.listener(move |this, _, window, cx| press(this, window, cx)))
            .child(
                div()
                    .flex_shrink_0()
                    .size(dp(34.0))
                    .rounded_full()
                    .bg(live.opacity(0.14))
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(Icon::empty().path(mark).size(dp(17.0)).text_color(live)),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .child(
                        div()
                            .flex()
                            .items_center()
                            .gap(dp(8.0))
                            .font_weight(FontWeight::MEDIUM)
                            .child(div().min_w_0().child(one.title))
                            .children(badge),
                    )
                    .when(!one.note.is_empty(), |it| {
                        it.child(
                            div()
                                .text_size(dp(13.0))
                                .text_color(colors.soft)
                                .child(one.note),
                        )
                    }),
            )
    }

    fn small(&self, text: impl Into<SharedString>, colors: &Colors) -> Div {
        div()
            .w_full()
            .text_size(dp(13.0))
            .text_color(colors.soft)
            .child(text.into())
    }

    fn models(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let card = |this: &Self, i: usize, one: &SetupModel, cx: &mut Context<Self>| {
            let badge = match i {
                _ if one.found => Some(Word::SetupFound),
                0 => Some(Word::SetupAdvised),
                _ => None,
            };
            let what = Choosable {
                id: ("model", i),
                icon: if one.local {
                    "icons/cpu.svg"
                } else {
                    "icons/cloud.svg"
                },
                title: one.name.clone(),
                note: one.note.clone(),
                badge,
                on: this.model == Some(i),
            };
            let press: Press = Box::new(move |this, window, cx| this.choose(i, window, cx));
            div()
                .w_1_2()
                .p(dp(4.0))
                .child(this.option(what, press, colors, cx).size_full())
        };
        let group = |all: Vec<Div>| {
            div()
                .flex()
                .flex_wrap()
                .m(dp(-4.0))
                .children(all)
                .into_any_element()
        };
        let known = || self.offer.models.iter().enumerate();
        let far: Vec<_> = known().filter(|(_, one)| !one.local).collect();
        let shown = if self.more { far.len() } else { FEW };
        let mut far_cards: Vec<_> = far
            .iter()
            .take(shown)
            .map(|(i, one)| card(self, *i, one, cx))
            .collect();
        if far.len() > shown {
            let what = Choosable {
                id: ("more", 0),
                icon: "icons/plus.svg",
                title: self.say(Word::SetupMore).to_owned(),
                note: far[shown..]
                    .iter()
                    .map(|(_, one)| one.name.as_str())
                    .collect::<Vec<_>>()
                    .join(", "),
                badge: None,
                on: false,
            };
            let press: Press = Box::new(|this, _, cx| {
                this.more = true;
                cx.notify();
            });
            let more = self.option(what, press, colors, cx).size_full();
            far_cards.push(div().w_1_2().p(dp(4.0)).child(more));
        }
        let near: Vec<_> = known().filter(|(_, one)| one.local).collect();
        let near_cards = near
            .iter()
            .map(|(i, one)| card(self, *i, one, cx))
            .collect();
        vec![
            self.small(self.say(Word::SetupOnline), colors)
                .into_any_element(),
            group(far_cards),
            self.small(self.say(Word::SetupHere), colors)
                .into_any_element(),
            group(near_cards),
        ]
    }

    fn field(
        &self,
        label: Word,
        input: &Entity<InputState>,
        beside: Vec<AnyElement>,
        colors: &Colors,
    ) -> AnyElement {
        let label = self.say(label);
        div()
            .flex()
            .flex_col()
            .gap(dp(4.0))
            .child(self.small(label, colors))
            .child(
                div()
                    .flex()
                    .gap_2()
                    .child(
                        div().flex_1().min_w_0().child(
                            Input::new(input)
                                .aria_label(label)
                                .disabled(self.checking || self.saving),
                        ),
                    )
                    .children(beside),
            )
            .into_any_element()
    }

    fn way(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let Some(model) = self.chosen() else {
            return vec![];
        };
        let steps = model.steps.iter().enumerate().map(|(i, text)| {
            div()
                .flex()
                .gap(dp(10.0))
                .child(
                    div()
                        .flex_shrink_0()
                        .size(dp(22.0))
                        .rounded_full()
                        .bg(colors.live.opacity(0.16))
                        .flex()
                        .items_center()
                        .justify_center()
                        .text_size(dp(12.0))
                        .child((i + 1).to_string()),
                )
                .child(div().flex_1().min_w_0().child(text.clone()))
        });
        let steps = div().flex().flex_col().gap(dp(8.0)).children(steps);
        let mut parts = vec![steps.into_any_element()];
        let mut help = vec![];
        if !model.link.is_empty() {
            let link = model.link.clone();
            help.push(
                Button::new("link")
                    .icon(Icon::empty().path("icons/external-link.svg"))
                    .label(model.link_name.clone())
                    .on_click(move |_, _, cx| cx.open_url(&link))
                    .into_any_element(),
            );
        }
        if !model.copy_text.is_empty() {
            let text = model.copy_text.clone();
            let word = if self.copied {
                Word::SetupCopied
            } else {
                Word::SetupCopy
            };
            help.push(
                Button::new("copy")
                    .icon(Icon::empty().path("icons/copy.svg"))
                    .label(self.say(word))
                    .on_click(cx.listener(move |this, _, _, cx| {
                        cx.write_to_clipboard(ClipboardItem::new_string(text.clone()));
                        this.copied = true;
                        cx.notify();
                    }))
                    .into_any_element(),
            );
        }
        if !help.is_empty() {
            let row = div().flex().flex_wrap().gap_2().children(help);
            parts.push(row.into_any_element());
        }
        if !model.address.is_empty() {
            parts.push(self.field(Word::SetupAddress, &self.address, vec![], colors));
        }
        if model.key != KeyUse::None {
            let seen = self.seen;
            let show = tool(
                "show",
                if seen {
                    "icons/eye-off.svg"
                } else {
                    "icons/eye.svg"
                },
                self.say(Word::SetupShow),
            )
            .on_click(cx.listener(move |this, _, window, cx| {
                this.seen = !seen;
                this.key
                    .update(cx, |field, cx| field.set_masked(seen, window, cx));
                cx.notify();
            }));
            let paste = Button::new("paste")
                .label(self.say(Word::SetupPaste))
                .disabled(self.checking || self.saving)
                .on_click(cx.listener(|this, _, window, cx| this.paste(window, cx)));
            let beside = vec![show.into_any_element(), paste.into_any_element()];
            let label = if model.key == KeyUse::Needed {
                Word::SetupKey
            } else {
                Word::SetupKeyMaybe
            };
            parts.push(self.field(label, &self.key, beside, colors));
            parts.push(
                self.small(self.say(Word::SetupKeyHint), colors)
                    .into_any_element(),
            );
        }
        // Gemini has no list: it is a conversation, not one model among many.
        let several = self.answer.as_ref().is_some_and(|one| one.models.len() > 1);
        if several || !model.address.is_empty() {
            parts.push(self.field(Word::SetupModel, &self.name, vec![], colors));
        }
        if let Some(answer) = self.answer.as_ref().filter(|one| one.models.len() > 1) {
            parts.push(self.others(answer, colors, cx));
        }
        if self.checking {
            let word = if model.local {
                Word::SetupCheckingLocal
            } else {
                Word::SetupChecking
            };
            parts.push(self.small(self.say(word), colors).into_any_element());
        }
        if let Some(answer) = &self.answer {
            let (icon, color) = if answer.ok {
                ("icons/check.svg", colors.live)
            } else {
                ("icons/octagon-x.svg", colors.bad)
            };
            parts.push(told(icon, color, answer.text.clone()));
            if !answer.warning.is_empty() {
                parts.push(told(
                    "icons/shield.svg",
                    colors.warn,
                    answer.warning.clone(),
                ));
            }
        }
        parts
    }

    /// Other models of the same service; pressing one tries it.
    fn others(&self, answer: &Answer, colors: &Colors, cx: &mut Context<Self>) -> AnyElement {
        const MOST: usize = 12;
        let typed = self.name.read(cx).value().to_lowercase();
        let fits = |one: &&String| typed.is_empty() || one.to_lowercase().contains(&typed);
        let mut found: Vec<_> = answer.models.iter().filter(fits).collect();
        if found.len() <= 1 {
            found = answer.models.iter().collect();
        }
        let (live, rule) = (colors.live, colors.rule);
        let chips = found.into_iter().take(MOST).enumerate().map(|(i, name)| {
            let on = *name == answer.name;
            let name = name.clone();
            div()
                .id(("other", i))
                .role(Role::Button)
                .aria_label(name.clone())
                .tab_index(0)
                .cursor_pointer()
                .px(dp(10.0))
                .py(dp(3.0))
                .rounded_full()
                .border_1()
                .border_color(if on { live } else { rule })
                .when(on, |it| it.bg(live.opacity(0.12)))
                .hover(move |style| style.border_color(live))
                .focus_visible(move |style| style.border_color(live))
                .text_size(dp(13.0))
                .child(name.clone())
                .on_click(cx.listener(move |this, _, window, cx| {
                    let text = name.clone();
                    this.name
                        .update(cx, |field, cx| field.set_value(text, window, cx));
                    this.check(cx);
                }))
        });
        let chips: Vec<_> = chips.collect();
        div()
            .flex()
            .flex_wrap()
            .gap(dp(6.0))
            .children(chips)
            .into_any_element()
    }
}

fn told(icon: &'static str, color: Hsla, text: String) -> AnyElement {
    div()
        .flex()
        .gap(dp(10.0))
        .px(dp(12.0))
        .py(dp(8.0))
        .rounded(dp(10.0))
        .bg(color.opacity(0.12))
        .child(
            Icon::empty()
                .path(icon)
                .size(dp(17.0))
                .mt(dp(3.0))
                .flex_shrink_0()
                .text_color(color),
        )
        .child(div().flex_1().min_w_0().child(text))
        .into_any_element()
}

impl First {
    fn systems(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.systems.iter().enumerate().map(|(i, one)| {
            let what = Choosable {
                id: ("system", i),
                icon: "icons/monitor.svg",
                title: one.label.clone(),
                note: String::new(),
                badge: (one.value == self.offer.system).then_some(Word::SetupDetected),
                on: one.value == self.system,
            };
            let value = one.value.clone();
            let press: Press = Box::new(move |this, _, cx| {
                this.system.clone_from(&value);
                cx.notify();
            });
            self.option(what, press, colors, cx).into_any_element()
        });
        all.collect()
    }

    fn check_box(
        &self,
        id: &'static str,
        on: bool,
        text: &str,
        press: fn(&mut First),
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let (live, soft) = (colors.live, colors.soft);
        div()
            .id(id)
            .role(Role::CheckBox)
            .aria_label(text.to_owned())
            .aria_toggled(if on { Toggled::True } else { Toggled::False })
            .tab_index(0)
            .cursor_pointer()
            .flex()
            .gap(dp(10.0))
            .px(dp(6.0))
            .py(dp(4.0))
            .rounded(dp(8.0))
            .hover(move |style| style.bg(live.opacity(0.08)))
            .focus_visible(move |style| style.bg(live.opacity(0.12)))
            .on_click(cx.listener(move |this, _, _, cx| {
                press(this);
                this.sound(Sound::Step(this.number()));
                if this.complete(cx) {
                    this.orb.please();
                }
                cx.notify();
            }))
            .child(
                div()
                    .flex_shrink_0()
                    .mt(dp(2.0))
                    .size(dp(20.0))
                    .rounded(dp(6.0))
                    .border_1()
                    .border_color(if on { live } else { soft })
                    .when(on, |it| it.bg(live.opacity(0.2)))
                    .flex()
                    .items_center()
                    .justify_center()
                    .when(on, |it| {
                        let check = Icon::empty().path("icons/check.svg");
                        it.child(check.size(dp(14.0)).text_color(live))
                    }),
            )
            .child(div().flex_1().min_w_0().child(text.to_owned()))
            .into_any_element()
    }

    fn terms(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.terms.iter().map(|one| {
            div()
                .flex()
                .flex_col()
                .gap(dp(2.0))
                .child(
                    div()
                        .font_weight(FontWeight::MEDIUM)
                        .child(one.title.clone()),
                )
                .child(self.small(one.text.clone(), colors))
        });
        let text = div()
            .id("terms")
            .max_h(dp(270.0))
            .overflow_y_scroll()
            .px(dp(14.0))
            .py(dp(10.0))
            .rounded(dp(12.0))
            .border_1()
            .border_color(colors.rule)
            .flex()
            .flex_col()
            .gap(dp(10.0))
            .children(all);
        let mut parts = vec![text.into_any_element()];
        let agree = |this: &mut First| this.agreed = !this.agreed;
        let text = &self.offer.agree;
        parts.push(self.check_box("agree", self.agreed, text, agree, colors, cx));
        if let Some(model) = self.chosen().filter(|one| !one.consent.is_empty()) {
            let agree = |this: &mut First| this.consent = !this.consent;
            let text = &model.consent;
            parts.push(self.check_box("consent", self.consent, text, agree, colors, cx));
        }
        parts
    }

    fn languages(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.languages.iter().enumerate().map(|(i, one)| {
            let what = Choosable {
                id: ("language", i),
                icon: "icons/languages.svg",
                title: one.label.clone(),
                note: Word::Hello.say(Language::from_code(&one.value)).to_owned(),
                badge: None,
                on: one.value == self.offer.language,
            };
            let value = one.value.clone();
            let press: Press = Box::new(move |this, _, cx| this.speak(&value, cx));
            self.option(what, press, colors, cx).into_any_element()
        });
        let mut parts: Vec<_> = all.collect();
        parts.push(self.field(Word::SetupCountry, &self.country, vec![], colors));
        let hint = self.small(self.say(Word::SetupCountryHint), colors);
        parts.push(hint.into_any_element());
        parts
    }

    /// Which one, and whether it hears.
    fn ears(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.microphones.iter().enumerate().map(|(i, one)| {
            let what = Choosable {
                id: ("microphone", i),
                icon: "icons/mic.svg",
                title: one.label.clone(),
                note: String::new(),
                badge: None,
                on: one.value == self.microphone,
            };
            let value = one.value.clone();
            let press: Press = Box::new(move |this, _, cx| {
                if this.trying.is_none() {
                    this.microphone.clone_from(&value);
                    this.tried = None;
                    cx.notify();
                }
            });
            self.option(what, press, colors, cx).into_any_element()
        });
        let mut parts: Vec<_> = all.collect();
        let trying = self.trying.is_some();
        let word = if trying {
            Word::SetupSpeakNow
        } else {
            Word::SetupTryMicrophone
        };
        let test = Button::new("test")
            .icon(Icon::empty().path("icons/mic.svg"))
            .label(self.say(word))
            .disabled(trying || self.saving)
            .on_click(cx.listener(|this, _, _, cx| {
                this.try_it(Trial::Microphone, this.microphone.clone(), cx);
            }));
        let meter = div()
            .flex_1()
            .h(dp(8.0))
            .rounded_full()
            .bg(colors.rule)
            .child(
                div()
                    .h_full()
                    .w(relative(self.loud.clamp(0.0, 1.0)))
                    .rounded_full()
                    .bg(colors.live),
            );
        let row = div().flex().items_center().gap(dp(12.0));
        parts.push(row.child(test).child(meter).into_any_element());
        parts.extend(self.trial(Trial::Microphone, colors));
        let hint = self.small(self.say(Word::SetupEarsHint), colors);
        parts.push(hint.into_any_element());
        parts
    }

    /// How the last trial went. What a voice said needs no words.
    fn trial(&self, what: Trial, colors: &Colors) -> Option<AnyElement> {
        let (_, ok, text) = self.tried.as_ref().filter(|(one, ..)| *one == what)?;
        let (icon, color) = if *ok {
            ("icons/check.svg", colors.live)
        } else {
            ("icons/octagon-x.svg", colors.warn)
        };
        Some(told(icon, color, text.clone()))
    }

    fn voices(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.voices.iter().enumerate().map(|(i, one)| {
            let what = Choosable {
                id: ("voice", i),
                icon: "icons/music.svg",
                title: one.value.clone(),
                note: one.label.clone(),
                badge: None,
                on: one.value == self.voice,
            };
            let value = one.value.clone();
            let press: Press = Box::new(move |this, _, cx| {
                this.voice.clone_from(&value);
                cx.notify();
            });
            let name = one.value.clone();
            let sounds = (self.trying.as_ref()).is_some_and(|(_, one)| *one == name);
            let hear = Button::new(("hear", i))
                .icon(Icon::empty().path(if sounds {
                    "icons/activity.svg"
                } else {
                    "icons/play.svg"
                }))
                .accessibility_label(format!("{} {name}", self.say(Word::SetupHear)))
                .tooltip(self.say(Word::SetupHear))
                .disabled(self.trying.is_some() || self.saving)
                .on_click(cx.listener(move |this, _, _, cx| {
                    this.voice.clone_from(&name);
                    this.try_it(Trial::Voice, name.clone(), cx);
                }));
            div()
                .flex()
                .items_center()
                .gap(dp(10.0))
                .child(self.option(what, press, colors, cx).flex_1())
                .child(hear)
                .into_any_element()
        });
        let mut parts: Vec<_> = all.collect();
        parts.extend(self.trial(Trial::Voice, colors));
        let hint = self.small(self.say(Word::SetupVoiceHint), colors);
        parts.push(hint.into_any_element());
        parts
    }

    fn skills(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let mut parts = vec![];
        for (i, group) in self.offer.skills.iter().enumerate() {
            let title = div()
                .when(i > 0, |it| it.mt(dp(8.0)))
                .child(
                    div()
                        .font_weight(FontWeight::SEMIBOLD)
                        .when(i == 0, |it| it.text_color(colors.live))
                        .child(group.title.clone()),
                )
                .child(self.small(group.text.clone(), colors));
            parts.push(title.into_any_element());
            for (k, one) in group.skills.iter().enumerate() {
                let what = Choosable {
                    id: ("skill", i * 100 + k),
                    icon: "icons/plus.svg",
                    title: one.title.clone(),
                    note: one.text.clone(),
                    badge: None,
                    on: self.skills.contains(&one.id),
                };
                let id = one.id.clone();
                let press: Press = Box::new(move |this, _, cx| {
                    if !this.skills.remove(&id) {
                        this.skills.insert(id.clone());
                    }
                    cx.notify();
                });
                let row = self.option(what, press, colors, cx);
                parts.push(row.into_any_element());
            }
        }
        let hint = self.small(self.say(Word::SetupSkillsHint), colors);
        parts.push(hint.into_any_element());
        parts
    }

    /// Three ways side by side, and under them what the chosen one means.
    fn rights(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let all = self.offer.controls.iter().enumerate();
        let all: Vec<_> = all
            .map(|(i, one)| self.way_to_work(i, one, colors, cx).into_any_element())
            .collect();
        let mut parts = vec![div().flex().gap(dp(10.0)).children(all).into_any_element()];
        let Some(control) = self.control() else {
            return parts;
        };
        parts.push(div().child(control.help.clone()).into_any_element());
        let rows = control.rights.iter().enumerate();
        let rows: Vec<_> = rows
            .map(|(i, one)| {
                self.right(one, colors)
                    .when(i > 0, |row| row.border_t_1().border_color(colors.rule))
            })
            .collect();
        parts.push(
            div()
                .flex()
                .flex_col()
                .px(dp(14.0))
                .rounded(dp(12.0))
                .border_1()
                .border_color(colors.rule)
                .children(rows)
                .into_any_element(),
        );
        if !control.confirm.is_empty() {
            let press = |this: &mut First| this.confirmed = !this.confirmed;
            let text = &control.confirm;
            parts.push(self.check_box("confirm", self.confirmed, text, press, colors, cx));
        }
        parts
    }

    fn way_to_work(
        &self,
        number: usize,
        one: &SetupControl,
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> Stateful<Div> {
        let on = one.value == self.control;
        let color = if one.confirm.is_empty() {
            colors.live
        } else {
            colors.warn
        };
        let icon = match one.value.as_str() {
            "ask" => "icons/shield-check.svg",
            "on" => "icons/rocket.svg",
            _ => "icons/lock.svg",
        };
        let value = one.value.clone();
        div()
            .id(("control", number))
            .role(Role::Button)
            .aria_label(format!("{}. {}", one.label, one.help))
            .aria_toggled(if on { Toggled::True } else { Toggled::False })
            .tab_index(0)
            .cursor_pointer()
            .flex_1()
            .min_w_0()
            .flex()
            .flex_col()
            .items_center()
            .text_center()
            .gap(dp(4.0))
            .px(dp(8.0))
            .py(dp(12.0))
            .rounded(dp(12.0))
            .border_1()
            .border_color(if on { color } else { colors.rule })
            .when(on, |it| it.bg(color.opacity(0.12)))
            .hover(move |style| style.border_color(color).bg(color.opacity(0.08)))
            .focus_visible(move |style| style.border_color(color))
            .on_click(cx.listener(move |this, _, _, cx| this.allow(&value, cx)))
            .child(Icon::empty().path(icon).size(dp(22.0)).text_color(color))
            .child(
                div()
                    .font_weight(FontWeight::MEDIUM)
                    .child(one.label.clone()),
            )
            .when(number == 0, |it| {
                let word = self.say(Word::SetupAdvised);
                it.child(div().text_size(dp(12.0)).text_color(color).child(word))
            })
    }

    fn right(&self, one: &SetupRight, colors: &Colors) -> Div {
        let (icon, color, word) = match one.access {
            Access::Yes => ("icons/check.svg", colors.live, Word::RightYes),
            Access::Asks => ("icons/hand.svg", colors.warn, Word::RightAsks),
            Access::No => ("icons/minus.svg", colors.soft, Word::RightNo),
        };
        let what = format!("icons/{}.svg", one.icon);
        div()
            .flex()
            .items_center()
            .gap(dp(12.0))
            .py(dp(7.0))
            .child(
                Icon::empty()
                    .path(what)
                    .size(dp(18.0))
                    .flex_shrink_0()
                    .text_color(colors.soft),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .child(div().text_size(dp(14.0)).child(one.title.clone()))
                    .child(
                        div()
                            .text_size(dp(12.0))
                            .text_color(colors.soft)
                            .child(one.text.clone()),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_shrink_0()
                    .items_center()
                    .gap(dp(5.0))
                    .px(dp(9.0))
                    .py(dp(2.0))
                    .rounded_full()
                    .bg(color.opacity(0.14))
                    .text_size(dp(12.0))
                    .child(Icon::empty().path(icon).size(dp(13.0)).text_color(color))
                    .child(self.say(word)),
            )
    }

    /// The orb lives here too, and looks at the pointer.
    fn face(&mut self, colors: &Colors, window: &mut Window, cx: &mut Context<Self>) -> Div {
        let now = Instant::now();
        let passed = (now - self.drawn).as_secs_f32().min(0.05);
        self.drawn = now;
        self.orb.show(Look::Core(if self.checking || self.saving {
            State::Thinking
        } else {
            State::Listening
        }));
        let mouse = window.mouse_position();
        let middle = [
            window.viewport_size().width / 2.0,
            margin() + dp(14.0) + dp(ORB / 2.0),
        ];
        let radius = f32::from(dp(ORB / 2.0));
        self.orb.look_at([
            f32::from(mouse.x - middle[0]) / radius,
            f32::from(middle[1] - mouse.y) / radius,
        ]);
        let before = self.orb.moves();
        self.orb.advance(passed, self.still);
        if self.orb.moves() && !std::mem::replace(&mut self.painting, true) {
            style::next_picture(now, window, cx, |this| this.painting = false);
        }
        let points = (f32::from(dp(ORB)) * window.scale_factor()).round() as usize;
        let known = self.painted.as_ref();
        if before || known.is_none_or(|(_, side, shade)| (*side, *shade) != (points, colors.live)) {
            let picture = self.orb.picture(points, colors.live);
            if let Some((old, ..)) = self.painted.replace((picture, points, colors.live)) {
                let _ = window.drop_image(old);
            }
        }
        let picture = self.painted.as_ref().map(|(picture, ..)| picture.clone());
        div()
            .size(dp(ORB))
            .flex_shrink_0()
            .children(picture.map(|picture| img(picture).size_full()))
    }

    fn titles(&self) -> (String, &'static str) {
        let (title, text) = match self.step {
            Step::Model if self.offer.only_model => (Word::SetupOther, Word::SetupHelloText),
            Step::Model => (Word::SetupHello, Word::SetupHelloText),
            Step::Key => {
                let name = self.chosen().map_or(String::new(), |one| one.name.clone());
                return (name, self.say(Word::SetupKeyText));
            }
            Step::System => (Word::SetupSystem, Word::SetupSystemText),
            Step::Terms => (Word::SetupTerms, Word::SetupTermsText),
            Step::Language => (Word::SetupLanguage, Word::SetupLanguageText),
            Step::Ears => (Word::SetupEars, Word::SetupEarsText),
            Step::Voice => (Word::SetupVoice, Word::SetupVoiceText),
            Step::Rights => (Word::SetupRights, Word::SetupRightsText),
            Step::Skills => (Word::SetupSkills, Word::SetupSkillsText),
            Step::Done if self.offer.only_model => (Word::SetupDone, Word::SetupDoneModel),
            Step::Done => (Word::SetupDone, Word::SetupDoneText),
        };
        (self.say(title).to_owned(), self.say(text))
    }

    fn header(
        &mut self,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        let face = self.face(colors, window, cx);
        let (title, text) = self.titles();
        let live = colors.live;
        // The terms are to be read before the step with the language.
        let tongues = self.offer.languages.iter().enumerate().map(|(i, one)| {
            let on = one.value == self.offer.language;
            let value = one.value.clone();
            div()
                .id(("tongue", i))
                .role(Role::Button)
                .aria_label(one.label.clone())
                .tab_index(0)
                .cursor_pointer()
                .px(dp(8.0))
                .py(dp(2.0))
                .rounded_full()
                .text_size(dp(12.0))
                .when(on, |it| it.bg(live.opacity(0.18)))
                .hover(move |style| style.bg(live.opacity(0.1)))
                .focus_visible(move |style| style.bg(live.opacity(0.1)))
                .child(one.value.to_uppercase())
                .on_click(cx.listener(move |this, _, _, cx| this.speak(&value, cx)))
        });
        let tongues: Vec<_> = tongues.collect();
        div()
            .id("header")
            .relative()
            .flex()
            .flex_col()
            .items_center()
            .gap(dp(4.0))
            .px(dp(20.0))
            .pt(dp(14.0))
            .pb(dp(8.0))
            .moves_window()
            .child(face)
            .child(
                div()
                    .w_full()
                    .text_center()
                    .child(
                        div()
                            .text_size(dp(22.0))
                            .font_weight(FontWeight::SEMIBOLD)
                            .child(title),
                    )
                    .child(div().text_color(colors.soft).child(text)),
            )
            .child(
                div()
                    .absolute()
                    .top(dp(12.0))
                    .right(dp(10.0))
                    .flex()
                    .items_center()
                    .h(dp(28.0))
                    .children(tongues)
                    .child(
                        tool("close", "icons/close.svg", self.say(Word::Close))
                            .on_click(cx.listener(|this, _, window, cx| this.close(window, cx))),
                    ),
            )
    }

    fn footer(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let (at, steps) = (self.number(), self.steps());
        let (live, rule) = (colors.live, colors.rule);
        let dots = (0..steps.len()).map(|i| {
            div()
                .h(dp(6.0))
                .w(dp(if i == at { 26.0 } else { 12.0 }))
                .rounded_full()
                .bg(if i <= at { live } else { rule })
        });
        let last = at + 1 == steps.len();
        let tries = self.step == Step::Key && !self.complete(cx);
        let word = match self.step {
            Step::Key if self.checking => Word::SetupChecking,
            Step::Key if tries => Word::SetupCheck,
            _ if self.saving => Word::SetupSaving,
            Step::Key if last => Word::SetupUse,
            _ if last => Word::SetupStart,
            _ => Word::TourOn,
        };
        let idle = !self.checking && !self.saving;
        div()
            .flex()
            .items_center()
            .gap_2()
            .px(dp(20.0))
            .pt(dp(8.0))
            .pb(dp(16.0))
            .child(
                div()
                    .flex()
                    .flex_1()
                    .gap(dp(5.0))
                    .children(dots.collect::<Vec<_>>()),
            )
            .when(at > 0 && self.step != Step::Done, |all| {
                all.child(
                    Button::new("back")
                        .ghost()
                        .label(self.say(Word::TourBack))
                        .disabled(!idle)
                        .on_click(cx.listener(|this, _, window, cx| this.back(window, cx))),
                )
            })
            .when(!matches!(self.step, Step::Done | Step::Model), |all| {
                all.child(
                    Button::new("on")
                        .primary()
                        .label(self.say(word))
                        .disabled(!idle || !tries && !self.complete(cx))
                        .on_click(cx.listener(move |this, _, window, cx| {
                            if this.step == Step::Key && !this.complete(cx) {
                                this.check(cx);
                            } else {
                                this.on(window, cx);
                            }
                        })),
                )
            })
    }
}

impl Placed for First {
    fn placement(&mut self) -> &mut Placement {
        &mut self.placement
    }
}

impl Render for First {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let screen = screen(window, cx);
        let width = width_on(screen, WIDTH);
        let longest = dp(LONGEST).min(screen.height - dp(AROUND)).max(dp(120.0));
        let mut body = match self.step {
            Step::Model => self.models(&colors, cx),
            Step::Key => self.way(&colors, cx),
            Step::System => self.systems(&colors, cx),
            Step::Terms => self.terms(&colors, cx),
            Step::Language => self.languages(&colors, cx),
            Step::Ears => self.ears(&colors, cx),
            Step::Voice => self.voices(&colors, cx),
            Step::Rights => self.rights(&colors, cx),
            Step::Skills => self.skills(&colors, cx),
            Step::Done => vec![],
        };
        if !self.problem.is_empty() {
            let text = self.problem.clone();
            body.push(told("icons/octagon-x.svg", colors.bad, text));
        }
        let body = div()
            .id("setup")
            .px(dp(20.0))
            .pt(dp(14.0))
            .pb(dp(16.0))
            .flex()
            .flex_col()
            .gap(dp(10.0))
            .max_h(longest)
            .overflow_y_scroll()
            .track_scroll(&self.scroll)
            .children(body);
        // Each step comes in softly from the right.
        let body = if self.still {
            body.into_any_element()
        } else {
            let come = Animation::new(TURN).with_easing(ease_out_quint());
            let key = ElementId::from(("step", self.step as usize));
            div()
                .child(body)
                .with_animation(key, come, |it, t| it.opacity(t).pl(dp((1.0 - t) * 26.0)))
                .into_any_element()
        };
        let card = card(&colors)
            .relative()
            .flex()
            .flex_col()
            .w(width)
            .child(self.header(&colors, window, cx))
            .child(body)
            .child(self.footer(&colors, cx));
        div()
            .key_context("First")
            .track_focus(&self.focus)
            .on_action(cx.listener(|this, _: &Escape, window, cx| this.close(window, cx)))
            // The eyes follow.
            .on_mouse_move(cx.listener(|_, _, _, cx| cx.notify()))
            .size_full()
            .flex()
            .flex_col()
            .items_center()
            .pt(margin())
            .text_size(dp(15.0))
            .text_color(colors.ink)
            .on_children_prepainted(move |cards, window, cx| {
                if let Some(&card) = cards.first() {
                    let room = margin() * 2.0;
                    let wanted = size(width + room, (card.size.height + room).ceil());
                    let _ = this.update(cx, |this, cx| this.placement.fit(wanted, window, cx));
                }
            })
            .child(card.flex_shrink_0())
    }
}
