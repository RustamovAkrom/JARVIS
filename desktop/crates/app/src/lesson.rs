//! The window of a lesson: the drawing, a real picture with its source, the
//! words that are being spoken, and the buttons. What comes next is decided in
//! the core, which waits for the voice.

use std::path::PathBuf;

use gpui_kit::base::input::InputEvent;
use gpui_kit::component::Disableable;
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Command, LessonAct, Picture, Playing, Shape};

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
const STAGE: f32 = 0.392;
const SIDE: f32 = 0.279;
/// Everything over and under the stage.
const AROUND: f32 = 330.0;
/// Under a picture beside the drawing.
const CREDIT: f32 = 64.0;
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

    /// How large the drawing is, with or without a picture beside it.
    fn drawing(&self, beside: bool) -> f32 {
        let taken = if beside {
            self.side + dp(EDGE)
        } else {
            px(0.0)
        };
        (self.stage / px(drawing::HEIGHT)).min((self.inner() - taken) / px(drawing::WIDTH))
    }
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
    pub picture: Option<Picture>,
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
    /// Only the picture, on the whole stage.
    large: bool,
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
        Lesson {
            shown,
            language,
            link,
            desk,
            input,
            placement: Placement::new("lesson", Hold::Corner, places),
            focus: cx.focus_handle(),
            scroll: ScrollHandle::new(),
            zoom: 0,
            room: Room::on(screen(window, cx), None),
            large: false,
            window: window.window_handle(),
            _subscriptions: subscriptions,
        }
    }

    pub fn show(&mut self, shown: Shown, cx: &mut Context<Self>) {
        // Another step starts with all of it to be seen.
        if shown.number != self.shown.number || shown.title != self.shown.title {
            self.whole();
            self.large = false;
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
        window.remove_window();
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

    /// The part that can be made larger, and moved with the wheel then.
    fn stage(&self, colors: &Colors) -> impl IntoElement + use<> {
        let zoom = ZOOMS[self.zoom];
        let content = match &self.shown.picture {
            Some(picture) if self.large || self.shown.shapes.is_empty() => {
                painting(picture, self.room.inner() * zoom, self.room.stage * zoom)
                    .into_any_element()
            }
            _ => {
                let scale = self.room.drawing(self.shown.picture.is_some()) * zoom;
                drawing::view(&self.shown.shapes, &self.shown.focus, scale, colors)
                    .into_any_element()
            }
        };
        div()
            .id("stage")
            .flex_1()
            .min_w_0()
            .h(self.room.stage)
            .overflow_scroll()
            .track_scroll(&self.scroll)
            .child(
                div()
                    .flex()
                    .min_w_full()
                    .w(content_width(self, zoom))
                    .justify_center()
                    .child(content),
            )
    }

    fn side(&self, colors: &Colors, cx: &mut Context<Self>) -> Option<impl IntoElement + use<>> {
        let picture = self.shown.picture.as_ref()?;
        if self.large || self.shown.shapes.is_empty() {
            return None;
        }
        Some(
            div()
                .w(self.room.side)
                .flex_shrink_0()
                .flex()
                .flex_col()
                .justify_center()
                .gap(dp(8.0))
                .child(
                    div()
                        .id("picture")
                        .h(self.room.stage - dp(CREDIT))
                        .flex_shrink_0()
                        .role(Role::Button)
                        .aria_label(Word::PictureLarger.say(self.language))
                        .cursor_pointer()
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.large = true;
                            this.whole();
                            cx.notify();
                        }))
                        .child(painting(
                            picture,
                            self.room.side,
                            self.room.stage - dp(CREDIT),
                        )),
                )
                .child(self.credit(picture, colors)),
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
        let own = !self.shown.shapes.is_empty() && !self.large;
        let whose = match &self.shown.picture {
            Some(picture) if !own => self.credit(picture, colors).into_any_element(),
            _ if own => div()
                .text_size(dp(12.0))
                .text_color(colors.soft)
                .child(Word::OwnDrawing.say(self.language))
                .into_any_element(),
            _ => div().into_any_element(),
        };
        let say = |word: Word| word.say(self.language);
        div()
            .flex()
            .items_center()
            .gap_1()
            .h(dp(34.0))
            .child(div().flex_1().min_w_0().child(whose))
            .when(self.large && !self.shown.shapes.is_empty(), |row| {
                row.child(
                    tool("back", "icons/arrow-left.svg", say(Word::BackToDrawing)).on_click(
                        cx.listener(|this, _, _, cx| {
                            this.large = false;
                            this.whole();
                            cx.notify();
                        }),
                    ),
                )
            })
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

fn content_width(lesson: &Lesson, zoom: f32) -> Pixels {
    let picture = lesson.large || lesson.shown.shapes.is_empty();
    if picture {
        lesson.room.inner() * zoom
    } else {
        let beside = lesson.shown.picture.is_some();
        px(lesson.room.drawing(beside) * drawing::WIDTH * zoom)
    }
}

fn painting(picture: &Picture, width: Pixels, height: Pixels) -> impl IntoElement + use<> {
    img(PathBuf::from(&picture.path))
        .w(width)
        .h(height)
        // Or its own proportions would make it taller than this.
        .max_h(height)
        .flex_shrink_0()
        .object_fit(ObjectFit::Contain)
}

impl Lesson {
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
                card.child(
                    div()
                        .px(dp(EDGE))
                        .pt(dp(10.0))
                        .pb(dp(16.0))
                        .flex()
                        .flex_col()
                        .gap(dp(8.0))
                        .child(
                            div()
                                .flex()
                                .gap(dp(EDGE))
                                .child(self.stage(&colors))
                                .children(self.side(&colors, cx)),
                        )
                        .child(self.caption(&colors, cx))
                        .child(words)
                        .child(self.buttons(&colors, cx)),
                )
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
                let taken = if beside {
                    room.side + dp(EDGE)
                } else {
                    px(0.0)
                };
                let drawn = px(room.drawing(beside) * drawing::WIDTH);
                assert!(drawn + taken <= room.inner() + px(0.1), "{width}");
            }
        }
        let on = |width| Room::on(size(px(width), px(2000.0)), None).width;
        assert!(on(2560.0) > on(1536.0));
    }
}
