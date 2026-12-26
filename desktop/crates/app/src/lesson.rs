//! The window of a lesson: a real picture with its source and the parts that the
//! words are about, or a drawing, then the words and the buttons, and questions
//! at the end. What comes next is decided in
//! the core, which waits for the voice.

use std::path::PathBuf;

use gpui_kit::base::input::InputEvent;
use gpui_kit::component::Disableable;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Command, LessonAct, Mark, Picture, Playing, QuizQuestion, Shape};

use crate::assistant::{Escape, LONGEST_MESSAGE};
use crate::desk::Desk;
use crate::drawing;
use crate::link::Link;
use crate::look::{Colors, dp};
use crate::platform::Hold;
use crate::style::{
    MoveWindow, Placed, Placement, SharedPlaces, card, edges, follow_theme, margin, pin, screen,
    tool,
};
use crate::words::{Language, Word};

actions!(lesson, [Back, On]);

const WIDTH: f32 = 1040.0;
const EDGE: f32 = 20.0;
/// On a large screen a lesson uses more of it.
const WIDEST: f32 = 1400.0;
/// The buttons still stand in one row.
const NARROWEST: f32 = 640.0;
/// Of the width.
const STAGE: f32 = 0.44;
const SIDE: f32 = 0.24;
/// Everything over and under the stage.
const AROUND: f32 = 340.0;
const ZOOMS: [f32; 5] = [1.0, 1.35, 1.8, 2.4, 3.2];
const COMMONS: &str = "https://commons.wikimedia.org/";

/// How large the parts are on the screen that the window is on.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Room {
    width: Pixels,
    stage: Pixels,
    side: Pixels,
}

impl Room {
    fn on(screen: Size<Pixels>, chosen: Option<Pixels>) -> Room {
        let usual = (screen.width * 0.62).max(dp(WIDTH)).min(dp(WIDEST));
        let wanted = chosen.map_or(usual, |width| width.max(dp(NARROWEST)));
        let width = wanted.min(screen.width - margin() * 2.0);
        let stage = (width * STAGE)
            .min(screen.height - dp(AROUND))
            .max(dp(160.0));
        Room {
            width,
            stage,
            side: width * SIDE,
        }
    }

    fn inner(&self) -> Pixels {
        self.width - dp(EDGE * 2.0)
    }

    /// What is looked at gets this, with or without notes beside it.
    fn sheet(&self, beside: bool) -> Size<Pixels> {
        let taken = if beside {
            self.side + dp(EDGE)
        } else {
            px(0.0)
        };
        size(self.inner() - taken, self.stage)
    }
}

/// How much larger something becomes that shall fill a place and keep its shape.
fn fit(what: (f32, f32), place: Size<Pixels>) -> f32 {
    (place.width / px(what.0.max(1.0))).min(place.height / px(what.1.max(1.0)))
}

/// The step that is on, as the core told it.
#[derive(Debug, Clone, PartialEq)]
pub struct Shown {
    pub title: String,
    pub playing: Playing,
    pub number: i64,
    pub count: i64,
    pub heading: String,
    pub text: String,
    pub shapes: Vec<Shape>,
    pub focus: Vec<String>,
    pub pictures: Vec<Picture>,
    pub searching: bool,
    pub points: Vec<String>,
    pub quiz: Vec<QuizQuestion>,
}

pub struct Lesson {
    shown: Shown,
    language: Language,
    link: Link,
    desk: WeakEntity<Desk>,
    input: Entity<InputState>,
    placement: Placement,
    focus: FocusHandle,
    scroll: ScrollHandle,
    zoom: usize,
    room: Room,
    /// Which of the pictures is on the stage.
    picked: usize,
    /// What the person chose, one for every question so far.
    answers: Vec<usize>,
    /// The answer is being shown, not yet the next question.
    told: bool,
    pub window: AnyWindowHandle,
    _subscriptions: Vec<Subscription>,
}

pub fn first_size() -> Size<Pixels> {
    size(dp(WIDTH) + margin() * 2.0, dp(640.0))
}

impl Lesson {
    pub fn new(
        shown: Shown,
        language: Language,
        link: Link,
        desk: WeakEntity<Desk>,
        places: SharedPlaces,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Lesson {
        follow_theme(window, cx);
        let input = cx.new(|cx| {
            let mut input = InputState::new(window, cx);
            input.set_placeholder(Word::AskAboutIt.say(language), window, cx);
            input
        });
        let subscriptions = vec![
            cx.subscribe_in(&input, window, |this, _, event, window, cx| {
                if matches!(event, InputEvent::PressEnter { .. }) {
                    this.ask(window, cx);
                }
            }),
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
        let this = cx.weak_entity();
        window.on_window_should_close(cx, move |_, cx| {
            let _ = this.update(cx, |this, cx| this.leave(cx));
            true
        });
        let mut placement = Placement::new("lesson", Hold::Corner, places);
        placement.come_out(window);
        Lesson {
            shown,
            language,
            link,
            desk,
            input,
            placement,
            focus: cx.focus_handle(),
            scroll: ScrollHandle::new(),
            zoom: 0,
            room: Room::on(screen(window, cx), None),
            picked: 0,
            answers: Vec::new(),
            told: false,
            window: window.window_handle(),
            _subscriptions: subscriptions,
        }
    }

    pub fn show(&mut self, shown: Shown, cx: &mut Context<Self>) {
        // Another step starts with all of it to be seen.
        if shown.number != self.shown.number || shown.title != self.shown.title {
            self.whole();
            self.picked = 0;
        }
        if shown.quiz.is_empty() {
            self.answers.clear();
            self.told = false;
        }
        self.shown = shown;
        cx.notify();
    }

    pub fn make_room(&self) {
        self.placement.leave();
    }

    pub fn settle(&mut self, cx: &mut Context<Self>) {
        self.placement.settle();
        cx.notify();
    }

    fn whole(&mut self) {
        self.zoom = 0;
        self.scroll.set_offset(Point::default());
    }

    fn act(&mut self, act: LessonAct) {
        self.link.send(Command::ControlLesson { act });
    }

    fn leave(&mut self, cx: &mut Context<Self>) {
        let _ = self.desk.update(cx, |desk, _| desk.lesson_closed());
    }

    pub fn close(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.leave(cx);
        self.go_back(window, cx);
    }

    pub fn go_back(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.placement.go_back(window, cx);
    }

    fn ask(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let text = self.input.read(cx).value().trim().to_owned();
        if text.is_empty() || text.chars().count() > LONGEST_MESSAGE {
            return;
        }
        self.link.send(Command::Send {
            text,
            chat_id: None,
        });
        self.input
            .update(cx, |input, cx| input.set_value("", window, cx));
    }

    fn status(&self) -> Option<Word> {
        match self.shown.playing {
            Playing::Preparing if self.ready() => Some(Word::ThinkingAgain),
            Playing::Preparing => Some(Word::LessonComing),
            Playing::Paused => Some(Word::LessonPaused),
            Playing::Finished => Some(Word::LessonOver),
            Playing::Playing => None,
        }
    }

    fn ready(&self) -> bool {
        self.shown.number > 0
    }
}

impl Lesson {
    fn header(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let mut under = Vec::new();
        if self.ready() {
            under.push(format!("{} / {}", self.shown.number, self.shown.count));
        }
        under.extend(self.status().map(|word| word.say(self.language).to_owned()));
        div()
            .id("header")
            .flex()
            .items_start()
            .pl(dp(EDGE))
            .pr(dp(10.0))
            .pt(dp(10.0))
            .moves_window()
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .pt(dp(4.0))
                    .child(
                        div()
                            .font_weight(FontWeight::SEMIBOLD)
                            .truncate()
                            .child(self.shown.title.clone()),
                    )
                    .child(
                        div()
                            .id("status")
                            .role(Role::Status)
                            .text_size(dp(13.0))
                            .text_color(colors.soft)
                            .child(under.join("  ·  ")),
                    ),
            )
            .child(pin(self.placement.above(), self.language, cx))
            .child(
                tool("close", "icons/close.svg", Word::Close.say(self.language))
                    .on_click(cx.listener(|this, _, window, cx| this.close(window, cx))),
            )
    }

    fn picture(&self) -> Option<&Picture> {
        let pictures = &self.shown.pictures;
        pictures.get(self.picked).or(pictures.first())
    }

    fn beside(&self) -> bool {
        !self.shown.points.is_empty() || self.shown.pictures.len() > 1
    }

    /// The part that can be made larger, and moved with the wheel then.
    fn stage(&self, colors: &Colors) -> impl IntoElement + use<> {
        let sheet = self.room.sheet(self.beside());
        let zoom = ZOOMS[self.zoom];
        let (wide, content) = if let Some(picture) = self.picture() {
            let own = (picture.width as f32, picture.height as f32);
            let scale = fit(own, sheet) * zoom;
            let at = size(px(own.0 * scale), px(own.1 * scale));
            let content = painting(picture, &self.shown.focus, at, colors);
            (at.width, content.into_any_element())
        } else if !self.shown.shapes.is_empty() {
            let scale = fit((drawing::WIDTH, drawing::HEIGHT), sheet) * zoom;
            let content = drawing::view(&self.shown.shapes, &self.shown.focus, scale, colors);
            (px(drawing::WIDTH * scale), content.into_any_element())
        } else {
            let word = self.shown.searching.then_some(Word::LookingForPicture);
            let content = div()
                .h(sheet.height)
                .flex()
                .items_center()
                .text_color(colors.soft)
                .children(word.map(|word| word.say(self.language)));
            (sheet.width, content.into_any_element())
        };
        div()
            .id("stage")
            .flex_1()
            .min_w_0()
            .h(sheet.height)
            .rounded(dp(12.0))
            .overflow_scroll()
            .track_scroll(&self.scroll)
            .child(
                div()
                    .flex()
                    .min_w_full()
                    .min_h_full()
                    .w(wide)
                    .justify_center()
                    .items_center()
                    .child(content),
            )
    }

    /// The step in a few words, and other pictures of the same.
    fn side(&self, colors: &Colors, cx: &mut Context<Self>) -> Option<impl IntoElement + use<>> {
        if !self.beside() {
            return None;
        }
        let points = self.shown.points.iter().map(|point| {
            div()
                .flex()
                .gap(dp(10.0))
                .child(
                    div()
                        .flex_shrink_0()
                        .mt(dp(7.0))
                        .size(dp(7.0))
                        .rounded_full()
                        .bg(colors.live),
                )
                .child(div().min_w_0().child(point.clone()))
        });
        let pictures = &self.shown.pictures;
        let several = pictures.len() > 1;
        let others = pictures.iter().enumerate().filter(|_| several);
        let others = others.map(|(at, picture)| {
            let chosen = at == self.picked;
            div()
                .id(("picture", at))
                .role(Role::Button)
                .aria_label(format!(
                    "{}: {}",
                    Word::OtherPicture.say(self.language),
                    picture.title
                ))
                .flex_1()
                .min_w_0()
                .h(dp(58.0))
                .rounded(dp(8.0))
                .overflow_hidden()
                .border(dp(2.0))
                .border_color(if chosen { colors.live } else { colors.rule })
                .cursor_pointer()
                .on_click(cx.listener(move |this, _, _, cx| {
                    this.picked = at;
                    this.whole();
                    cx.notify();
                }))
                .child(
                    img(PathBuf::from(&picture.path))
                        .size_full()
                        .object_fit(ObjectFit::Cover),
                )
        });
        Some(
            div()
                .w(self.room.side)
                .h(self.room.stage)
                .flex_shrink_0()
                .flex()
                .flex_col()
                .justify_between()
                .gap(dp(12.0))
                .child(
                    div()
                        .id("points")
                        .flex_1()
                        .min_h_0()
                        .overflow_y_scroll()
                        .flex()
                        .flex_col()
                        .gap(dp(12.0))
                        .text_size(dp(16.0))
                        .children(points),
                )
                .child(div().flex().gap(dp(8.0)).children(others)),
        )
    }

    /// Whose picture it is. It is always beside the picture.
    fn credit(&self, picture: &Picture, colors: &Colors) -> impl IntoElement + use<> {
        let link = picture.link.clone();
        let page = tool(
            "page",
            "icons/external-link.svg",
            Word::PicturePage.say(self.language),
        );
        let from = Word::FoundPicture.say(self.language);
        let whose = format!("{} · {}", picture.author, picture.license);
        div()
            .flex()
            .items_center()
            .gap_1()
            .text_size(dp(12.0))
            .text_color(colors.soft)
            .child(
                div()
                    .min_w_0()
                    .child(div().truncate().child(format!("{from}: {}", picture.title)))
                    .child(div().truncate().child(whose)),
            )
            .when(link.starts_with(COMMONS), |row| {
                row.child(page.on_click(move |_, _, cx| cx.open_url(&link)))
            })
    }

    /// Under the stage: where it comes from, and its size.
    fn caption(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let whose = if let Some(picture) = self.picture() {
            self.credit(picture, colors).into_any_element()
        } else if !self.shown.shapes.is_empty() {
            div()
                .text_size(dp(12.0))
                .text_color(colors.soft)
                .child(Word::OwnDrawing.say(self.language))
                .into_any_element()
        } else {
            div().into_any_element()
        };
        let say = |word: Word| word.say(self.language);
        div()
            .flex()
            .items_center()
            .gap_1()
            .h(dp(34.0))
            .child(div().flex_1().min_w_0().child(whose))
            .child(
                tool("smaller", "icons/minus.svg", say(Word::ZoomOut))
                    .disabled(self.zoom == 0)
                    .on_click(cx.listener(|this, _, _, cx| this.size(-1, cx))),
            )
            .child(
                tool("larger", "icons/plus.svg", say(Word::ZoomIn))
                    .disabled(self.zoom + 1 == ZOOMS.len())
                    .on_click(cx.listener(|this, _, _, cx| this.size(1, cx))),
            )
    }

    fn size(&mut self, by: isize, cx: &mut Context<Self>) {
        let before = ZOOMS[self.zoom];
        self.zoom = self.zoom.saturating_add_signed(by).min(ZOOMS.len() - 1);
        // What was in the middle stays there.
        let grown = ZOOMS[self.zoom] / before;
        let half = self.scroll.bounds().size.map(|length| length / 2.0);
        let was = self.scroll.offset();
        let keep = |was: Pixels, half: Pixels| ((was - half) * grown + half).min(px(0.0));
        let now = point(keep(was.x, half.width), keep(was.y, half.height));
        self.scroll.set_offset(now);
        cx.notify();
    }
}

/// The picture, with a frame and a name around the parts that are meant.
fn painting(
    picture: &Picture,
    focus: &[String],
    at: Size<Pixels>,
    colors: &Colors,
) -> impl IntoElement + use<> {
    let meant = picture.marks.iter().filter(|one| focus.contains(&one.name));
    let marks: Vec<_> = meant.map(|one| mark(one, at, colors)).collect();
    div()
        .relative()
        .flex_shrink_0()
        .w(at.width)
        .h(at.height)
        .child(
            img(PathBuf::from(&picture.path))
                .size_full()
                .rounded(dp(10.0))
                .object_fit(ObjectFit::Contain),
        )
        .children(marks)
}

fn mark(mark: &Mark, at: Size<Pixels>, colors: &Colors) -> impl IntoElement + use<> {
    let place = |of: i64, whole: Pixels| whole * (of as f32 / 1000.0);
    let (left, top) = (place(mark.left, at.width), place(mark.top, at.height));
    let (right, bottom) = (place(mark.right, at.width), place(mark.bottom, at.height));
    let high = dp(26.0);
    // Its name stands above it, or below where the picture ends.
    let above = top >= high;
    // On the side that has more room, so that the name is never cut.
    let from_left = left < at.width - right;
    let name = div()
        .absolute()
        .map(|name| match above {
            true => name.bottom(at.height - top + dp(3.0)),
            false => name.top((bottom + dp(3.0)).min(at.height - high)),
        })
        .map(|name| match from_left {
            true => name.left(left),
            false => name.right(at.width - right),
        })
        .px(dp(8.0))
        .py(dp(2.0))
        .rounded(dp(7.0))
        .bg(colors.live)
        .text_color(colors.surface)
        .text_size(dp(13.0))
        .font_weight(FontWeight::SEMIBOLD)
        .whitespace_nowrap()
        .child(mark.name.clone());
    let frame = div()
        .absolute()
        .left(left)
        .top(top)
        .w(right - left)
        .h(bottom - top)
        .rounded(dp(8.0))
        .border(dp(2.5))
        .border_color(colors.live);
    div()
        .absolute()
        .top_0()
        .left_0()
        .size_full()
        .child(frame)
        .child(name)
}

impl Lesson {
    /// The steps in a row; each can be chosen.
    fn steps(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let word = Word::GoToStep.say(self.language);
        div()
            .flex()
            .gap(dp(4.0))
            .children((1..=self.shown.count).map(|number| {
                let color = match number.cmp(&self.shown.number) {
                    std::cmp::Ordering::Less => colors.live.opacity(0.45),
                    std::cmp::Ordering::Equal => colors.live,
                    std::cmp::Ordering::Greater => colors.ink.opacity(0.14),
                };
                div()
                    .id(("step", number as usize))
                    .role(Role::Button)
                    .aria_label(format!("{word} {number}"))
                    .flex_1()
                    .py(dp(6.0))
                    .cursor_pointer()
                    .on_click(cx.listener(move |this, _, _, _| {
                        this.link.send(Command::GoToStep { number });
                    }))
                    .child(div().h(dp(4.0)).rounded_full().bg(color))
            }))
    }

    /// The questions at the end, one at a time. Nothing of it leaves the window.
    fn quiz(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let say = |word: Word| word.say(self.language);
        let quiz = &self.shown.quiz;
        let at = self.answers.len() - usize::from(self.told);
        let all = div()
            .id("quiz")
            .min_h(self.room.stage)
            .flex()
            .flex_col()
            .justify_center()
            .gap(dp(12.0))
            .px(self.room.width * 0.1);
        let Some(question) = quiz.get(at) else {
            let right = quiz.iter().zip(&self.answers);
            let right = right.filter(|(one, chosen)| one.right == **chosen as i64);
            let score = format!("{}: {} / {}", say(Word::Score), right.count(), quiz.len());
            return all.items_center().text_size(dp(24.0)).child(score);
        };
        let chosen = self.answers.get(at).copied();
        let options = question.options.iter().enumerate().map(|(place, text)| {
            let right = self.told && question.right == place as i64;
            let wrong = chosen == Some(place) && !right;
            let color = match (right, wrong) {
                (true, _) => colors.live,
                (_, true) => colors.bad,
                _ => colors.rule,
            };
            let icon = match (right, wrong) {
                (true, _) => Some("icons/check.svg"),
                (_, true) => Some("icons/close.svg"),
                _ => None,
            };
            div()
                .id(("option", place))
                .role(Role::Button)
                .aria_label(text.clone())
                .flex()
                .items_center()
                .gap(dp(10.0))
                .px(dp(16.0))
                .py(dp(11.0))
                .rounded(dp(12.0))
                .border(dp(1.5))
                .border_color(color)
                .when(right || wrong, |row| row.bg(color.opacity(0.12)))
                .when(!self.told, |row| {
                    row.cursor_pointer()
                        .hover(|row| row.bg(colors.ink.opacity(0.06)))
                        .on_click(cx.listener(move |this, _, _, cx| {
                            this.answers.push(place);
                            this.told = true;
                            cx.notify();
                        }))
                })
                .child(div().flex_1().min_w_0().child(text.clone()))
                .children(icon.map(|icon| svg().path(icon).size(dp(18.0)).text_color(color)))
        });
        let number = format!(
            "{}  ·  {} / {}",
            say(Word::CheckYourself),
            at + 1,
            quiz.len()
        );
        let after = self.told.then(|| {
            let good = chosen == Some(question.right as usize);
            let verdict = say(if good {
                Word::RightAnswer
            } else {
                Word::NotThis
            });
            div()
                .flex()
                .items_center()
                .gap(dp(16.0))
                .child(
                    div()
                        .id("why")
                        .role(Role::Status)
                        .flex_1()
                        .min_w_0()
                        .child(format!("{verdict}. {}", question.why)),
                )
                .child(
                    Button::new("next-question")
                        .primary()
                        .label(say(if at + 1 == quiz.len() {
                            Word::Score
                        } else {
                            Word::NextQuestion
                        }))
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.told = false;
                            cx.notify();
                        })),
                )
        });
        all.child(div().text_color(colors.soft).child(number))
            .child(
                div()
                    .text_size(dp(20.0))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(question.text.clone()),
            )
            .children(options)
            .children(after)
    }

    fn buttons(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let (ready, say) = (self.ready(), |word: Word| word.say(self.language));
        let (icon, word, act) = match self.shown.playing {
            Playing::Playing => ("icons/pause.svg", Word::Pause, LessonAct::Pause),
            Playing::Finished => ("icons/play.svg", Word::FromStart, LessonAct::Resume),
            _ => ("icons/play.svg", Word::Continue, LessonAct::Resume),
        };
        let button = |id, icon, word, act, usable: bool, cx: &mut Context<Self>| {
            tool(id, icon, say(word))
                .disabled(!usable)
                .on_click(cx.listener(move |this, _, _, _| this.act(act)))
        };
        let first = self.shown.number <= 1;
        let over = self.shown.playing == Playing::Finished;
        div()
            .flex()
            .items_center()
            .gap_1()
            .child(button(
                "previous",
                "icons/skip-back.svg",
                Word::StepBack,
                LessonAct::Previous,
                ready && !first,
                cx,
            ))
            .child(button("play", icon, word, act, ready, cx))
            .child(button(
                "next",
                "icons/skip-forward.svg",
                Word::StepOn,
                LessonAct::Next,
                ready && !over,
                cx,
            ))
            .child(button(
                "repeat",
                "icons/rotate-ccw.svg",
                Word::Repeat,
                LessonAct::Repeat,
                ready,
                cx,
            ))
            .children(
                [
                    ("simpler", Word::Simpler, LessonAct::Simpler),
                    ("deeper", Word::Deeper, LessonAct::Deeper),
                ]
                .map(|(id, word, act)| {
                    Button::new(id)
                        .ghost()
                        .label(say(word))
                        .disabled(!ready || self.shown.playing == Playing::Preparing)
                        .on_click(cx.listener(move |this, _, _, _| this.act(act)))
                }),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .ml(dp(10.0))
                    .px(dp(12.0))
                    .py(dp(3.0))
                    .rounded(dp(12.0))
                    .bg(colors.ink.opacity(0.05))
                    .child(
                        Input::new(&self.input)
                            .appearance(false)
                            .px_0()
                            .aria_label(say(Word::AskAboutIt)),
                    ),
            )
    }
}

impl Placed for Lesson {
    fn placement(&mut self) -> &mut Placement {
        &mut self.placement
    }
}

impl Render for Lesson {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let chosen = self.placement.chosen().map(|(width, _)| width);
        self.room = Room::on(screen(window, cx), chosen);
        let width = self.room.width;
        let shown = &self.shown;
        let words = div()
            .id("words")
            .role(Role::Group)
            .aria_label(format!("{}\n{}", shown.heading, shown.text))
            .h(dp(112.0))
            .overflow_y_scroll()
            .child(
                div()
                    .text_size(dp(18.0))
                    .font_weight(FontWeight::SEMIBOLD)
                    .child(shown.heading.clone()),
            )
            .child(div().mt(dp(4.0)).child(shown.text.clone()));
        let card = card(&colors)
            .relative()
            .w(width)
            .child(self.header(&colors, cx))
            .when(self.ready(), |card| {
                let inside = div()
                    .px(dp(EDGE))
                    .pt(dp(10.0))
                    .pb(dp(16.0))
                    .flex()
                    .flex_col()
                    .gap(dp(8.0));
                let inside = if self.shown.quiz.is_empty() {
                    inside
                        .child(
                            div()
                                .flex()
                                .gap(dp(EDGE))
                                .child(self.stage(&colors))
                                .children(self.side(&colors, cx)),
                        )
                        .child(self.caption(&colors, cx))
                        .child(self.steps(&colors, cx))
                        .child(words)
                } else {
                    inside
                        .child(self.quiz(&colors, cx))
                        .child(self.steps(&colors, cx))
                };
                card.child(inside.child(self.buttons(&colors, cx)))
            })
            .when(!self.ready(), |card| card.pb(dp(16.0)))
            .child(edges(false, &colors, cx));
        div()
            .key_context("Lesson")
            .track_focus(&self.focus)
            .on_action(cx.listener(|this, _: &Escape, window, cx| this.close(window, cx)))
            .on_action(cx.listener(|this, _: &Back, _, _| this.act(LessonAct::Previous)))
            .on_action(cx.listener(|this, _: &On, _, _| this.act(LessonAct::Next)))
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

#[cfg(test)]
mod tests {
    use super::*;
    use core::prelude::v1::test;

    #[test]
    fn a_lesson_fits_every_screen() {
        // Small and large ones, also when the system enlarges everything.
        for (width, height) in [
            (960.0, 500.0),
            (1024.0, 728.0),
            (1280.0, 680.0),
            (1536.0, 816.0),
            (1920.0, 1040.0),
            (3840.0, 2100.0),
        ] {
            let room = Room::on(size(px(width), px(height)), None);
            assert!(room.width + margin() * 2.0 <= px(width), "{width}");
            assert!(room.stage + dp(AROUND) <= px(height), "{height}");
            for beside in [true, false] {
                let sheet = room.sheet(beside);
                assert!(
                    sheet.width > room.inner() * 0.6,
                    "the picture is the main thing"
                );
                for what in [(1400.0, 300.0), (300.0, 1400.0), (0.0, 0.0)] {
                    let scale = fit(what, sheet);
                    assert!(px(what.0 * scale) <= sheet.width + px(0.1));
                    assert!(px(what.1 * scale) <= sheet.height + px(0.1));
                }
            }
        }
        let on = |width| Room::on(size(px(width), px(2000.0)), None).width;
        assert!(on(2560.0) > on(1536.0));
    }
}
