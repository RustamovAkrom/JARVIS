//! What JARVIS can do and how to ask for it: a few pages with examples that can
//! be pressed. It opens by itself once, and later whenever it is asked for.

use std::collections::BTreeSet;
use std::sync::Arc;
use std::time::Duration;

use gpui_kit::component::Icon;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::State;

use crate::assistant::Escape;
use crate::desk::Desk;
use crate::drop::OPENING;
use crate::look::{Colors, dp};
use crate::orb::{Look, Orb};
use crate::platform::{self, Hold};
use crate::style::{
    MoveWindow, Placed, Placement, SharedPlaces, card, edges, follow_theme, margin, pin, screen,
    tool, width_on,
};
use crate::words::{Language, Word};

actions!(tour, [Back, On]);

const WIDTH: f32 = 460.0;
const AROUND: f32 = 190.0;
const LONGEST: f32 = 560.0;
const SMALL_ORB: f32 = 72.0;
/// The parts of a page come one after another, in seconds.
const COME: f32 = 0.36;
const AFTER: f32 = 0.07;

pub fn first_size() -> Size<Pixels> {
    size(dp(WIDTH) + margin() * 2.0, dp(420.0))
}

/// What pressing an example does.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Act {
    /// It is said to JARVIS, who does it.
    Say,
    /// It is written into the line, for the person to change and send.
    Write,
    Settings,
    /// The page of the settings where a phone is connected.
    Phone,
    Plugins,
}

struct Page {
    icon: &'static str,
    title: Word,
    text: Word,
    tip: Option<Word>,
    examples: &'static [(Word, Act)],
}

/// Only what really exists may be promised here. The tools behind a page stand
/// after "needs:", and tests/test_docs_and_tour.py looks each of them up.
const PAGES: [Page; 9] = [
    // The examples belong to `STEPS`, two to each.
    // needs: open_app, window_control, computer_settings, routines, reminder, screen_process
    Page {
        icon: "icons/rocket.svg",
        title: Word::StepsTitle,
        text: Word::StepsText,
        tip: Some(Word::StepsTip),
        examples: &[
            (Word::StepsWindow, Act::Say),
            (Word::TourQuieter, Act::Say),
            (Word::StepsHome, Act::Say),
            (Word::TourRemind, Act::Say),
            (Word::TourOnScreen, Act::Say),
            (Word::StepsTable, Act::Say),
            (Word::StepsPhone, Act::Phone),
            (Word::StepsTelegram, Act::Plugins),
        ],
    },
    // needs:
    Page {
        icon: "icons/mic.svg",
        title: Word::TourTalk,
        text: Word::TourTalkText,
        tip: Some(Word::TourTalkTip),
        examples: &[(Word::TourTalkTry, Act::Say)],
    },
    // needs: open_app, computer_settings, screen_process, screen_agent
    Page {
        icon: "icons/cpu.svg",
        title: Word::TourComputer,
        text: Word::TourComputerText,
        tip: None,
        examples: &[
            (Word::TourOpenApp, Act::Say),
            (Word::TourQuieter, Act::Say),
            (Word::TourOnScreen, Act::Say),
            (Word::TourDarkTheme, Act::Write),
        ],
    },
    // needs: live_panels, disk_map, planet_watch, arrange_my_windows
    Page {
        icon: "icons/gauge.svg",
        title: Word::TourPanels,
        text: Word::TourPanelsText,
        tip: Some(Word::TourPanelsTip),
        examples: &[
            (Word::TourSystem, Act::Say),
            (Word::TourWeather, Act::Say),
            (Word::TourDisk, Act::Say),
            (Word::TourPlanet, Act::Say),
        ],
    },
    // needs: explain_visually, quiz
    Page {
        icon: "icons/lightbulb.svg",
        title: Word::TourLessons,
        text: Word::TourLessonsText,
        tip: Some(Word::TourLessonsTip),
        examples: &[(Word::TourEngine, Act::Say), (Word::TourQuiz, Act::Say)],
    },
    // needs: reminder, routines, background_tasks
    Page {
        icon: "icons/bell.svg",
        title: Word::TourTasks,
        text: Word::TourTasksText,
        tip: Some(Word::TourTasksTip),
        examples: &[
            (Word::TourRemind, Act::Say),
            (Word::TourMorning, Act::Write),
            (Word::TourResearch, Act::Say),
        ],
    },
    // needs: send_message, file_processor
    Page {
        icon: "icons/messages-square.svg",
        title: Word::TourPeople,
        text: Word::TourPeopleText,
        tip: Some(Word::TourPeopleTip),
        examples: &[
            (Word::TourMessage, Act::Write),
            (Word::TourSendFile, Act::Write),
        ],
    },
    // needs:
    Page {
        icon: "icons/copy.svg",
        title: Word::TourCopied,
        text: Word::TourCopiedText,
        tip: Some(Word::TourCopiedTip),
        examples: &[],
    },
    // needs: show_jarvis_settings, arrange_my_windows
    Page {
        icon: "icons/shield-check.svg",
        title: Word::TourSafe,
        text: Word::TourSafeText,
        tip: Some(Word::TourSafeTip),
        examples: &[(Word::TourSettings, Act::Settings)],
    },
];

/// The first page: what there is to begin with, and whether it was tried.
const STEPS: [(&str, Word, Word); 4] = [
    (
        "icons/monitor.svg",
        Word::TourComputer,
        Word::StepsComputerText,
    ),
    ("icons/sun.svg", Word::StepsDay, Word::StepsDayText),
    ("icons/eye.svg", Word::StepsSees, Word::StepsSeesText),
    ("icons/phone.svg", Word::StepsReach, Word::StepsReachText),
];

/// Remembered under this name once an example of it was pressed.
fn step_name(step: usize) -> String {
    format!("step {step}")
}

/// The faces of the orb, each with what it means.
const FACES: [(Look, Word); 4] = [
    (Look::Core(State::Listening), Word::Listening),
    (Look::Core(State::Thinking), Word::Thinking),
    (Look::Core(State::Speaking), Word::Speaking),
    (Look::Core(State::Sleeping), Word::Sleeping),
];

pub struct Tour {
    page: usize,
    /// Opened by itself after the first start.
    first: bool,
    /// Another page was shown already.
    turned: bool,
    still: bool,
    language: Language,
    /// The core is there, so that examples can be tried.
    ready: bool,
    /// Page and example.
    tried: BTreeSet<(usize, usize)>,
    places: SharedPlaces,
    /// Painted once for this size and colour.
    faces: Option<(Vec<Arc<RenderImage>>, usize, Hsla)>,
    desk: WeakEntity<Desk>,
    placement: Placement,
    focus: FocusHandle,
    scroll: ScrollHandle,
    pub window: AnyWindowHandle,
    _subscriptions: Vec<Subscription>,
}

impl Tour {
    pub fn new(
        first: bool,
        language: Language,
        ready: bool,
        desk: WeakEntity<Desk>,
        places: SharedPlaces,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Tour {
        follow_theme(window, cx);
        let mut placement = Placement::new("tour", Hold::Corner, places.clone());
        if let Some(whole) = platform::whole_screen(window) {
            let wide = f32::from(first_size().width) * window.scale_factor();
            let left = (whole.left + whole.right - wide as i32) / 2;
            placement.begin_at((left, whole.top + (whole.bottom - whole.top) / 6));
        }
        if first {
            placement.stay_above();
        }
        placement.come_out(window);
        let subscriptions = vec![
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
        let focus = cx.focus_handle();
        focus.focus(window, cx);
        let this = cx.weak_entity();
        window.on_window_should_close(cx, move |_, cx| {
            let _ = this.update(cx, |this, cx| this.leave(cx));
            true
        });
        Tour {
            page: 0,
            first,
            turned: false,
            still: platform::wants_stillness(),
            language,
            ready,
            tried: BTreeSet::new(),
            places,
            faces: None,
            desk,
            placement,
            focus,
            scroll: ScrollHandle::new(),
            window: window.window_handle(),
            _subscriptions: subscriptions,
        }
    }

    pub fn learn(&mut self, language: Language, ready: bool, cx: &mut Context<Self>) {
        if (self.language, self.ready) != (language, ready) {
            (self.language, self.ready) = (language, ready);
            cx.notify();
        }
    }

    /// To a free place, in front. All of them `make_room` before.
    pub fn settle(&mut self, cx: &mut Context<Self>) {
        self.placement.settle();
        cx.notify();
    }

    pub fn make_room(&self) {
        self.placement.leave();
    }

    pub fn raise(&self, window: &Window, cx: &App) {
        self.placement.raise(window, cx);
    }

    fn leave(&mut self, cx: &mut Context<Self>) {
        let _ = self.desk.update(cx, |desk, cx| desk.tour_closed(cx));
    }

    pub fn close(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.leave(cx);
        self.go_back(window, cx);
    }

    pub fn go_back(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.placement.go_back(window, cx);
    }

    fn turn(&mut self, page: usize, cx: &mut Context<Self>) {
        let page = page.min(PAGES.len() - 1);
        if page != self.page {
            self.page = page;
            self.turned = true;
            self.scroll.set_offset(point(px(0.0), px(0.0)));
            cx.notify();
        }
    }

    pub fn press(&mut self, example: usize, cx: &mut Context<Self>) {
        let Some(&(word, act)) = PAGES[self.page].examples.get(example) else {
            return;
        };
        if !self.ready {
            return;
        }
        let text = word.say(self.language).to_owned();
        self.tried.insert((self.page, example));
        if self.page == 0 {
            self.places.borrow_mut().first_time(&step_name(example / 2));
        }
        let _ = self
            .desk
            .update(cx, |desk, cx| desk.try_example(act, text, cx));
        cx.notify();
    }

    fn faces(&mut self, colors: &Colors, window: &mut Window) -> Vec<Arc<RenderImage>> {
        let points = (f32::from(dp(SMALL_ORB)) * window.scale_factor()).round() as usize;
        let known = self.faces.as_ref();
        if known.is_none_or(|(_, side, color)| (*side, *color) != (points, colors.live)) {
            let paint = |(look, _)| {
                let mut orb = Orb::new();
                orb.show(look);
                // Long enough to take its shape, and to move it.
                for _ in 0..40 {
                    orb.hear(0.5);
                    orb.advance(0.05, false);
                }
                orb.picture(points, colors.live)
            };
            let faces = FACES.map(paint).to_vec();
            if let Some((old, ..)) = self.faces.replace((faces, points, colors.live)) {
                for picture in old {
                    let _ = window.drop_image(picture);
                }
            }
        }
        self.faces
            .as_ref()
            .map(|one| one.0.clone())
            .unwrap_or_default()
    }

    fn header(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let language = self.language;
        let count = format!("{} / {}", self.page + 1, PAGES.len());
        div()
            .id("header")
            .flex()
            .items_center()
            .gap_1()
            .pl(dp(20.0))
            .pr(dp(10.0))
            .pt(dp(10.0))
            .moves_window()
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .text_size(dp(13.0))
                    .text_color(colors.soft)
                    .child(format!("{}  {count}", Word::Tour.say(language))),
            )
            .child(pin(self.placement.above(), language, cx))
            .child(
                tool("close", "icons/close.svg", Word::Close.say(language))
                    .on_click(cx.listener(|this, _, window, cx| this.close(window, cx))),
            )
    }

    fn example(
        &self,
        number: usize,
        (word, act): (Word, Act),
        colors: &Colors,
        cx: &mut Context<Self>,
    ) -> impl IntoElement + use<> {
        let tried = self.tried.contains(&(self.page, number));
        let icon = match act {
            _ if tried => "icons/check.svg",
            Act::Say => "icons/play.svg",
            Act::Write => "icons/pen-line.svg",
            Act::Settings => "icons/settings.svg",
            Act::Phone => "icons/phone.svg",
            Act::Plugins => "icons/send.svg",
        };
        let (live, rule, ready) = (colors.live, colors.rule, self.ready);
        let text = word.say(self.language);
        div()
            .id(("example", number))
            .role(Role::Button)
            .aria_label(text)
            .tab_index(0)
            .flex()
            .items_center()
            .gap(dp(10.0))
            .px(dp(12.0))
            .py(dp(8.0))
            .rounded(dp(10.0))
            .border_1()
            .border_color(if tried { live.opacity(0.6) } else { rule })
            .when(ready, |one| {
                one.cursor_pointer()
                    .hover(move |style| style.border_color(live).bg(live.opacity(0.08)))
                    .focus_visible(move |style| style.border_color(live))
                    .on_click(cx.listener(move |this, _, _, cx| this.press(number, cx)))
            })
            .when(!ready, |one| one.opacity(0.5))
            .child(Icon::empty().path(icon).size(dp(16.0)).text_color(live))
            .child(div().flex_1().min_w_0().child(text))
    }

    fn done(&self, step: usize) -> bool {
        self.places.borrow().was_told(&step_name(step))
    }

    /// What to begin with: four cards, each done once one of its two examples
    /// was tried.
    fn steps(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<AnyElement> {
        let (language, good) = (self.language, colors.live);
        let all = STEPS.iter().enumerate().map(|(i, (icon, title, text))| {
            let done = self.done(i);
            let head = div()
                .flex()
                .items_center()
                .gap(dp(10.0))
                .child(Icon::empty().path(*icon).size(dp(20.0)).text_color(good))
                .child(
                    div()
                        .flex_1()
                        .min_w_0()
                        .font_weight(FontWeight::SEMIBOLD)
                        .child(title.say(language)),
                )
                .when(done, |head| {
                    head.child(
                        div()
                            .flex()
                            .items_center()
                            .gap(dp(4.0))
                            .text_size(dp(13.0))
                            .text_color(good)
                            .child(Icon::empty().path("icons/check.svg").size(dp(14.0)))
                            .child(Word::StepsDone.say(language)),
                    )
                });
            let two = [i * 2, i * 2 + 1].map(|k| {
                let one = PAGES[0].examples[k];
                self.example(k, one, colors, cx).into_any_element()
            });
            div()
                .flex()
                .flex_col()
                .gap(dp(8.0))
                .p(dp(12.0))
                .rounded(dp(14.0))
                .border_1()
                .border_color(if done { good } else { colors.rule })
                .child(head)
                .child(
                    div()
                        .text_size(dp(13.0))
                        .text_color(colors.soft)
                        .child(text.say(language)),
                )
                .children(two)
                .into_any_element()
        });
        all.collect()
    }

    fn body(
        &mut self,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Vec<AnyElement> {
        let (page, language) = (&PAGES[self.page], self.language);
        let small = |text: &'static str| {
            div()
                .w_full()
                .text_size(dp(13.0))
                .text_color(colors.soft)
                .child(text)
        };
        let title = div()
            .flex()
            .items_center()
            .gap(dp(12.0))
            .child(
                div()
                    .flex_shrink_0()
                    .size(dp(40.0))
                    .rounded_full()
                    .bg(colors.live.opacity(0.14))
                    .flex()
                    .items_center()
                    .justify_center()
                    .child(
                        Icon::empty()
                            .path(page.icon)
                            .size(dp(20.0))
                            .text_color(colors.live),
                    ),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .text_size(dp(20.0))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(page.title.say(language)),
            )
            .when(self.page == 0, |title| {
                let done = (0..STEPS.len()).filter(|i| self.done(*i)).count();
                title.child(
                    div()
                        .text_color(colors.soft)
                        .child(format!("{done} / {}", STEPS.len())),
                )
            });
        let mut parts = vec![
            title.into_any_element(),
            div()
                .w_full()
                .child(page.text.say(language))
                .into_any_element(),
        ];
        if self.first && self.page == 0 {
            parts.insert(0, small(Word::TourWelcome.say(language)).into_any_element());
        }
        if self.page == 0 {
            if !self.ready {
                let told = Word::TourNotReady.say(language);
                parts.push(small(told).into_any_element());
            }
            parts.extend(self.steps(colors, cx));
        }
        if self.page == 1 {
            let faces = self.faces(colors, window);
            let faces = faces.into_iter().zip(FACES).map(|(picture, (_, word))| {
                div()
                    .flex_1()
                    .flex()
                    .flex_col()
                    .items_center()
                    .gap(dp(2.0))
                    .child(img(picture).size(dp(SMALL_ORB)))
                    .child(
                        div()
                            .text_size(dp(13.0))
                            .text_color(colors.soft)
                            .child(word.say(language)),
                    )
            });
            parts.push(div().flex().w_full().children(faces).into_any_element());
        }
        if self.page > 0 && !page.examples.is_empty() {
            let told = if self.ready {
                Word::TourTry
            } else {
                Word::TourNotReady
            };
            if page.examples[0].1 != Act::Settings {
                parts.push(small(told.say(language)).into_any_element());
            }
            let all = page.examples.iter().enumerate();
            let all: Vec<_> = all
                .map(|(i, one)| self.example(i, *one, colors, cx).into_any_element())
                .collect();
            let list = div().flex().flex_col().gap(dp(8.0)).children(all);
            parts.push(list.into_any_element());
        }
        parts.extend(
            page.tip
                .map(|tip| small(tip.say(language)).into_any_element()),
        );
        parts
    }

    /// One after another, from below. The room they take does not change, so the
    /// window keeps its size meanwhile.
    fn come(&self, parts: Vec<AnyElement>) -> Vec<AnyElement> {
        if self.still {
            return parts;
        }
        // The first page waits until the drop has become the window.
        let begin = if self.turned { 0.0 } else { OPENING };
        let one = |(i, part): (usize, AnyElement)| {
            let wait = begin + i as f32 * AFTER;
            let whole = wait + COME;
            let key = ElementId::from(("part", self.page * 16 + i));
            div()
                .w_full()
                .relative()
                .child(part)
                .with_animation(
                    key,
                    Animation::new(Duration::from_secs_f32(whole)),
                    move |it, t| {
                        let t = ((t * whole - wait) / COME).clamp(0.0, 1.0);
                        let t = 1.0 - (1.0 - t).powi(3);
                        it.opacity(t).top(dp((1.0 - t) * 14.0))
                    },
                )
                .into_any_element()
        };
        parts.into_iter().enumerate().map(one).collect()
    }

    fn footer(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let (language, page) = (self.language, self.page);
        let last = page + 1 == PAGES.len();
        let (live, rule) = (colors.live, colors.rule);
        let dots = PAGES.iter().enumerate().map(|(i, one)| {
            div()
                .id(("page", i))
                .role(Role::Button)
                .aria_label(one.title.say(language))
                .cursor_pointer()
                .py(dp(8.0))
                .px(dp(3.0))
                .on_click(cx.listener(move |this, _, _, cx| this.turn(i, cx)))
                .child(
                    div()
                        .h(dp(7.0))
                        .w(dp(if i == page { 20.0 } else { 7.0 }))
                        .rounded_full()
                        .bg(if i <= page { live } else { rule }),
                )
        });
        let on = if last { Word::TourDone } else { Word::TourOn };
        div()
            .flex()
            .items_center()
            .gap_2()
            .px(dp(20.0))
            .pb(dp(16.0))
            .child(div().flex().flex_1().children(dots.collect::<Vec<_>>()))
            .when(last, |all| {
                all.child(
                    Button::new("again")
                        .ghost()
                        .label(Word::IntroAgain.say(language))
                        .on_click(cx.listener(|this, _, window, cx| {
                            let _ = this.desk.update(cx, |desk, cx| desk.introduce(cx));
                            this.close(window, cx);
                        })),
                )
            })
            .when(page == 0 && self.first, |all| {
                all.child(
                    Button::new("later")
                        .ghost()
                        .label(Word::TourLater.say(language))
                        .on_click(cx.listener(|this, _, window, cx| this.close(window, cx))),
                )
            })
            .when(page > 0 && !last, |all| {
                all.child(
                    Button::new("back")
                        .ghost()
                        .label(Word::TourBack.say(language))
                        .on_click(cx.listener(|this, _, _, cx| this.back(cx))),
                )
            })
            .child(
                Button::new("on")
                    .primary()
                    .label(on.say(language))
                    .on_click(cx.listener(|this, _, window, cx| this.on(window, cx))),
            )
    }

    pub fn turn_on(&mut self, cx: &mut Context<Self>) {
        self.turn(self.page + 1, cx);
    }

    fn back(&mut self, cx: &mut Context<Self>) {
        self.turn(self.page.saturating_sub(1), cx);
    }

    fn on(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.page + 1 == PAGES.len() {
            self.close(window, cx);
        } else {
            self.turn(self.page + 1, cx);
        }
    }
}

impl Placed for Tour {
    fn placement(&mut self) -> &mut Placement {
        &mut self.placement
    }
}

impl Render for Tour {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let screen = screen(window, cx);
        let most = screen.width - margin() * 2.0;
        let chosen = self.placement.chosen();
        let width = chosen.map_or(width_on(screen, WIDTH), |(width, _)| width.min(most));
        let longest = dp(LONGEST).min(screen.height - dp(AROUND)).max(dp(80.0));
        let body = self.body(&colors, window, cx);
        let body = self.come(body);
        let card = card(&colors)
            .relative()
            .flex()
            .flex_col()
            .w(width)
            .child(self.header(&colors, cx))
            .child(
                div()
                    .id("tour")
                    .px(dp(20.0))
                    .pt(dp(10.0))
                    .pb(dp(14.0))
                    .flex()
                    .flex_col()
                    .gap(dp(12.0))
                    .max_h(longest)
                    .overflow_y_scroll()
                    .track_scroll(&self.scroll)
                    .children(body),
            )
            .child(self.footer(&colors, cx))
            .child(edges(false, &colors, cx));
        div()
            .key_context("Tour")
            .track_focus(&self.focus)
            .on_action(cx.listener(|this, _: &Escape, window, cx| this.close(window, cx)))
            .on_action(cx.listener(|this, _: &Back, _, cx| this.back(cx)))
            // The last page is only closed on purpose.
            .on_action(cx.listener(|this, _: &On, _, cx| this.turn_on(cx)))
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
