//! The first minute: the screen goes dark, sparks gather into the orb, it wakes
//! up, looks around, sees the person, smiles, and flies to its place.
//!
//! It is shown once, on the person's own screen, and a press or any key ends it.
//! Whatever happens to it, `then` is done.

use std::f32::consts::TAU;
use std::sync::Arc;
use std::time::{Duration, Instant};

use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::State;

use crate::arrange::Area;
use crate::glass::{Canvas, between, film};
use crate::look::dp;
use crate::orb::{self, Look, Orb};
use crate::platform;
use crate::sound::{self, Sound};
use crate::style::floating;
use crate::words::{Language, Word};

const FRAME: Duration = Duration::from_millis(14);
/// When it happens, in seconds. The sound follows the same clock.
pub mod when {
    pub const DARK: f32 = 0.7;
    pub const BORN: f32 = 1.9;
    pub const WAKES: f32 = 3.0;
    pub const LEFT: f32 = 3.5;
    pub const RIGHT: f32 = 4.05;
    pub const SEES: f32 = 4.6;
    pub const SMILES: f32 = 5.0;
    pub const SPEAKS: f32 = 4.9;
    pub const FLIES: f32 = 8.0;
    pub const LANDS: f32 = 8.9;
    pub const END: f32 = 9.1;
}
use when::*;

const SPARKS: usize = 90;
/// The tail of a spark is a line in this many pieces, thinner towards the end.
const TAIL: usize = 5;
const PIECE: usize = 3;
const CONFETTI: usize = 34;
/// Larger pictures of the orb take too long to paint; they are stretched.
const MOST_POINTS: f32 = 300.0;
const NIGHT: Hsla = Hsla {
    h: 0.7,
    s: 0.45,
    l: 0.045,
    a: 1.0,
};

/// Always the same for the same numbers, and yet without any order.
fn chance(one: usize, other: usize) -> f32 {
    let wild = (one as f32 * 12.9898 + other as f32 * 78.233).sin() * 43758.547;
    wild - wild.floor()
}

/// A colour of the glass, bright enough for a spark.
fn bright(turn: f32, opacity: f32) -> Hsla {
    let [red, green, blue] = film(turn).map(|part| 0.45 + part * 0.55);
    Hsla::from(Rgba {
        r: red,
        g: green,
        b: blue,
        a: opacity.clamp(0.0, 1.0),
    })
}

/// Place, radius or width, and colour.
enum Light {
    Dot([f32; 2], f32, Hsla),
    Line([[f32; 2]; PIECE + 1], f32, Hsla),
}

/// Light that gets weaker outwards, to be stretched to any size.
fn halo(color: Hsla) -> Arc<RenderImage> {
    const SIDE: usize = 256;
    let color = Rgba::from(color);
    let mut canvas = Canvas::new(SIDE, SIDE);
    let half = SIDE as f32 / 2.0;
    for y in 0..SIDE {
        for x in 0..SIDE {
            let far = (x as f32 + 0.5 - half).hypot(y as f32 + 0.5 - half) / half;
            let left = (1.0 - far).max(0.0);
            // A little disorder hides the steps between two shades.
            let cover = left * left * 0.42 + (chance(x, y) - 0.5) / 255.0 * left.signum();
            if left > 0.0 {
                canvas.put_seen(x, y, [color.r, color.g, color.b], cover);
            }
        }
    }
    canvas.finish()
}

/// Where the orb is and how large, in points of the window.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Ball {
    at: [f32; 2],
    radius: f32,
}

/// The way of the orb on a screen of this size.
#[derive(Debug, Clone, Copy)]
struct Stage {
    size: [f32; 2],
    home: Ball,
}

impl Stage {
    fn middle(&self) -> Ball {
        let [wide, high] = self.size;
        Ball {
            at: [wide / 2.0, high * 0.42],
            radius: (high.min(wide) * 0.15).clamp(70.0, 190.0),
        }
    }

    fn ball(&self, time: f32) -> Ball {
        let mut ball = self.middle();
        // It grows a little too far and comes back.
        let grown = ((time - BORN) / 0.9).clamp(0.0, 1.0);
        let back = 1.0 - grown;
        ball.radius *= 1.0 - back * back * (1.0 - 2.7 * grown);
        ball.at[1] -= (time * 1.7).sin() * ball.radius * 0.035;
        // Pleased, it hops.
        let hop = (time - SMILES) / 0.9;
        if (0.0..1.0).contains(&hop) {
            let up = (hop * TAU).sin().abs() * (1.0 - hop);
            ball.at[1] -= up * ball.radius * 0.35;
        }
        let way = between(FLIES, LANDS, time);
        if way > 0.0 {
            let from = ball.at;
            let to = self.home.at;
            // In a bow: first up and to the side, then down.
            let side = [from[0] + (to[0] - from[0]) * 0.75, from[1] - ball.radius];
            ball.at = [0, 1].map(|i| {
                let first = from[i] + (side[i] - from[i]) * way;
                let second = side[i] + (to[i] - side[i]) * way;
                first + (second - first) * way
            });
            ball.radius += (self.home.radius - ball.radius) * way;
        }
        ball
    }

    /// How dark it is around the orb.
    fn night(time: f32) -> f32 {
        between(0.0, DARK, time) * (1.0 - between(FLIES, LANDS, time)) * 0.88
    }

    /// The sparks and their tails.
    fn sparks(&self, time: f32) -> Vec<Light> {
        let mut all = Vec::new();
        let middle = self.middle();
        let far = self.size[0].hypot(self.size[1]) / 2.0;
        for i in 0..SPARKS {
            let begins = 0.15 + chance(i, 1) * 0.9;
            let takes = 1.0 + chance(i, 2) * 0.6;
            let turn = chance(i, 3) * TAU;
            let away = far * (0.6 + chance(i, 4) * 0.5);
            let size = 1.2 + chance(i, 5) * 2.2;
            let part = (time - begins) / takes;
            // The tail arrives a moment after the head.
            if !(0.0..1.2).contains(&part) {
                continue;
            }
            // Slowly at first, and round the middle rather than straight.
            let place = |part: f32| {
                let left = 1.0 - part.powf(2.4);
                let angle = turn + part * part * 2.8;
                [
                    middle.at[0] + angle.cos() * away * left,
                    middle.at[1] + angle.sin() * away * left,
                ]
            };
            let seen = between(0.0, 0.2, part);
            let turn = chance(i, 6);
            for k in 0..TAIL {
                let fresh = 1.0 - k as f32 / TAIL as f32;
                let line: [_; PIECE + 1] = std::array::from_fn(|j| {
                    let late = (k * PIECE + j) as f32 * 0.012;
                    place((part - late).clamp(0.0, 1.0))
                });
                if line[0] != line[PIECE] {
                    let color = bright(turn, seen * fresh * fresh * 0.6);
                    all.push(Light::Line(line, size * (0.3 + 0.9 * fresh), color));
                }
            }
            if part < 1.0 {
                all.push(Light::Dot(place(part), size, bright(turn, seen)));
            }
        }
        let smile = (time - SMILES) / 1.2;
        if (0.0..1.0).contains(&smile) {
            for i in 0..CONFETTI {
                let angle = (i as f32 + chance(i, 7)) / CONFETTI as f32 * TAU;
                let far = 1.0 + (1.0 - (1.0 - smile).powi(3)) * (0.7 + chance(i, 8) * 1.3);
                let at = [
                    middle.at[0] + angle.cos() * middle.radius * far,
                    middle.at[1] + (angle.sin() * far + smile * smile * 0.6) * middle.radius,
                ];
                let size = 1.5 + chance(i, 9) * 2.5;
                all.push(Light::Dot(at, size, bright(chance(i, 10), 1.0 - smile)));
            }
        }
        // What it loses on its way home.
        for i in 0..28 {
            let lost = FLIES + (LANDS - FLIES) * i as f32 / 28.0;
            let age = (time - lost) / 0.5;
            if (0.0..1.0).contains(&age) {
                let ball = self.ball(lost);
                let at = [
                    ball.at[0] + (chance(i, 11) - 0.5) * ball.radius,
                    ball.at[1] + (chance(i, 12) - 0.5) * ball.radius + age * 14.0,
                ];
                let color = bright(chance(i, 13), 1.0 - age);
                all.push(Light::Dot(at, 2.6 * (1.0 - age), color));
            }
        }
        all
    }
}

/// What it needs to know. Areas and places are in pixels of the screen.
pub struct Plan {
    pub screen: Area,
    /// Where the orb lives: its middle and its radius.
    pub home: ([f32; 2], f32),
    pub accent: Hsla,
    /// Nobody is speaking who could be disturbed.
    pub heard: bool,
    /// The core may tell the language only while it is shown.
    pub language: Box<dyn Fn(&App) -> Language>,
}

type Then = Box<dyn FnOnce(&mut App)>;

struct Intro {
    plan: Plan,
    orb: Orb,
    began: Option<Instant>,
    /// Skipped, in seconds.
    ahead: f32,
    before: f32,
    picture: Option<Arc<RenderImage>>,
    halo: Arc<RenderImage>,
    focus: FocusHandle,
    then: Option<Then>,
    _next: Option<Task<()>>,
}

impl Intro {
    fn time(&self) -> f32 {
        let passed = self
            .began
            .map_or(0.0, |began| began.elapsed().as_secs_f32());
        passed + self.ahead
    }

    /// Straight home from here.
    fn skip(&mut self, cx: &mut Context<Self>) {
        let time = self.time();
        if time < FLIES {
            self.ahead += FLIES - time;
            if self.plan.heard {
                sound::stop();
                sound::play(Sound::Landing);
            }
            cx.notify();
        }
    }

    fn finish(&mut self, cx: &mut App) {
        if let Some(then) = self.then.take() {
            cx.defer(then);
        }
    }

    /// Lets the orb live through the time since the last picture.
    fn act(&mut self, time: f32, ball: Ball, scale: f32) {
        let passed = |when: f32| self.before < when && time >= when;
        let (wakes, blinks, smiles) = (
            passed(WAKES),
            passed(WAKES + 0.35) || passed(SMILES + 2.2),
            passed(SMILES),
        );
        self.orb.show(Look::Core(if time < WAKES {
            State::Sleeping
        } else {
            State::Listening
        }));
        if wakes {
            self.orb.surprise();
        }
        if blinks {
            self.orb.blink();
        }
        if smiles {
            self.orb.please();
        }
        self.orb.look_at(match time {
            time if time < LEFT => [0.0; 2],
            time if time < RIGHT => [-6.0, 0.6],
            time if time < SEES => [6.0, 0.6],
            _ => platform::pointer().map_or([0.0; 2], |(x, y)| {
                let left = self.plan.screen.left as f32 + ball.at[0] * scale;
                let top = self.plan.screen.top as f32 + ball.at[1] * scale;
                let radius = ball.radius * scale;
                [(x as f32 - left) / radius, (top - y as f32) / radius]
            }),
        });
        self.orb
            .advance((time - self.before).clamp(0.0, 0.1), false);
        self.before = time;
    }

    fn words(&self, time: f32, top: f32, cx: &App) -> impl IntoElement + use<> {
        let language = (self.plan.language)(cx);
        let gone = 1.0 - between(FLIES - 0.25, FLIES + 0.1, time);
        let line = |word: Word, begins: f32, size: f32, weight| {
            let there = between(begins, begins + 0.6, time);
            div()
                .mt(dp((1.0 - there) * 14.0))
                .opacity(there * gone)
                .text_size(dp(size))
                .font_weight(weight)
                .child(word.say(language))
        };
        div()
            .absolute()
            .left_0()
            .right_0()
            .top(px(top))
            .px(dp(24.0))
            .flex()
            .flex_col()
            .items_center()
            .text_center()
            .gap(dp(8.0))
            .text_color(white())
            .child(line(Word::Hello, SPEAKS, 34.0, FontWeight::SEMIBOLD))
            .child(line(
                Word::HelloNext,
                SPEAKS + 0.8,
                18.0,
                FontWeight::NORMAL,
            ))
    }
}

fn paint_light(light: Light, corner: Point<Pixels>, window: &mut Window) {
    let place = |[x, y]: [f32; 2]| point(px(x), px(y)) + corner;
    match light {
        Light::Dot(at, radius, color) => {
            // The spark, and its light around it.
            for (radius, color) in [(radius * 3.2, color.opacity(0.16)), (radius, color)] {
                let from = place([at[0] - radius, at[1] - radius]);
                let circle = Bounds::new(from, size(px(radius * 2.0), px(radius * 2.0)));
                window.paint_quad(fill(circle, color).corner_radii(px(radius)));
            }
        }
        Light::Line(line, width, color) => {
            let mut path = PathBuilder::stroke(px(width));
            path.move_to(place(line[0]));
            for at in &line[1..] {
                path.line_to(place(*at));
            }
            if let Ok(path) = path.build() {
                window.paint_path(path, color);
            }
        }
    }
}

impl Render for Intro {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if self.began.is_none() {
            self.began = Some(Instant::now());
            if self.plan.heard {
                sound::play(Sound::Greeting);
            }
        }
        let (time, scale) = (self.time(), window.scale_factor());
        if time >= LANDS {
            self.finish(cx);
        }
        if time >= END {
            window.remove_window();
        } else {
            self._next = Some(cx.spawn(async move |this, cx| {
                cx.background_executor().timer(FRAME).await;
                let _ = this.update(cx, |_, cx| cx.notify());
            }));
        }
        let screen = self.plan.screen;
        let ([x, y], radius) = self.plan.home;
        let stage = Stage {
            size: [screen.right - screen.left, screen.bottom - screen.top]
                .map(|side| side as f32 / scale),
            home: Ball {
                at: [x - screen.left as f32, y - screen.top as f32].map(|part| part / scale),
                radius: radius / scale,
            },
        };
        let ball = stage.ball(time);
        self.act(time, ball, scale);
        let side = ball.radius.max(0.0) / orb::RADIUS;
        if time >= BORN {
            let points = (side * scale).clamp(8.0, MOST_POINTS) as usize;
            let picture = self.orb.picture(points, self.plan.accent);
            if let Some(old) = self.picture.replace(picture) {
                let _ = window.drop_image(old);
            }
        }
        // The real orb is under it in the end.
        let left = 1.0 - between(LANDS, END, time);
        let night = Stage::night(time);
        let middle = stage.middle();
        let sparks = stage.sparks(time);
        let ring = ((time - BORN) / 0.8).clamp(0.0, 1.0);
        let glow = between(BORN, WAKES, time) * (1.0 - between(FLIES, LANDS, time));
        let accent = self.plan.accent;
        let light = canvas(
            |_, _, _| {},
            move |bounds, (), window, _| {
                if ring > 0.0 && ring < 1.0 {
                    let radius = middle.radius * (0.3 + (1.0 - (1.0 - ring).powi(3)) * 3.2);
                    let from = point(px(middle.at[0] - radius), px(middle.at[1] - radius));
                    let circle = Bounds::new(
                        from + bounds.origin,
                        size(px(radius * 2.0), px(radius * 2.0)),
                    );
                    window.paint_quad(quad(
                        circle,
                        px(radius),
                        transparent_black(),
                        px(1.0 + 5.0 * (1.0 - ring)),
                        accent.opacity((1.0 - ring) * 0.8),
                        BorderStyle::Solid,
                    ));
                }
                for spark in sparks {
                    paint_light(spark, bounds.origin, window);
                }
            },
        )
        .absolute()
        .size_full();
        let hint = between(1.2, 2.0, time) * (1.0 - between(FLIES - 0.4, FLIES, time)) * 0.55;
        let language = (self.plan.language)(cx);
        div()
            .id("intro")
            .key_context("Intro")
            .track_focus(&self.focus)
            .on_key_down(cx.listener(|this, _, _, cx| this.skip(cx)))
            .on_any_mouse_down(cx.listener(|this, _, _, cx| this.skip(cx)))
            .relative()
            .size_full()
            .bg(NIGHT.opacity(night))
            .child(
                img(self.halo.clone())
                    .absolute()
                    .left(px(middle.at[0] - middle.radius * 4.0))
                    .top(px(middle.at[1] - middle.radius * 4.0))
                    .size(px(middle.radius * 8.0))
                    .opacity(glow),
            )
            .child(light)
            .children(self.picture.clone().filter(|_| side > 1.0).map(|picture| {
                img(picture)
                    .absolute()
                    .left(px(ball.at[0] - side / 2.0))
                    .top(px(ball.at[1] - side / 2.0))
                    .size(px(side))
                    .opacity(left)
            }))
            .child(self.words(time, middle.at[1] + middle.radius * 1.55, cx))
            .child(
                div()
                    .absolute()
                    .left_0()
                    .right_0()
                    .bottom(dp(72.0))
                    .text_center()
                    .text_size(dp(14.0))
                    .text_color(white().opacity(hint))
                    .child(Word::SkipIntro.say(language)),
            )
    }
}

/// Shows it and then does `then`, which is always done, once.
pub fn play(plan: Plan, then: impl FnOnce(&mut App) + 'static, cx: &mut App) {
    let screen = plan.screen;
    let halo = halo(plan.accent);
    let view = cx.new(|cx| Intro {
        plan,
        orb: Orb::new(),
        began: None,
        ahead: 0.0,
        before: 0.0,
        picture: None,
        halo,
        focus: cx.focus_handle(),
        then: Some(Box::new(then)),
        _next: None,
    });
    let shown = view.clone();
    let opened = cx.open_window(floating(None), move |window, cx| {
        let place = platform::cover(window, screen);
        let handle = window.window_handle();
        cx.spawn(async move |cx| {
            place();
            // For the keys; the mouse works anyway.
            let _ = handle.update(cx, |_, window, _| window.activate_window());
        })
        .detach();
        shown.update(cx, |intro, cx| intro.focus.focus(window, cx));
        shown
    });
    cx.spawn(async move |cx| {
        if opened.await.is_err() {
            view.update(cx, |intro, cx| intro.finish(cx));
        }
    })
    .detach();
}

#[cfg(test)]
mod tests {
    use super::when::*;
    use super::{Ball, Stage};

    const STAGE: Stage = Stage {
        size: [1536.0, 864.0],
        home: Ball {
            at: [1400.0, 780.0],
            radius: 25.0,
        },
    };

    #[test]
    fn the_orb_grows_in_the_middle_and_ends_at_home() {
        assert!(STAGE.ball(0.0).radius.abs() < 0.01);
        assert!(STAGE.ball(BORN).radius.abs() < 0.01);
        let whole = STAGE.ball(SPEAKS);
        assert!((whole.at[0] - 768.0).abs() < 1.0 && whole.radius > 100.0);
        let last = STAGE.ball(LANDS);
        assert!((last.at[0] - 1400.0).abs() < 0.5 && (last.at[1] - 780.0).abs() < 0.5);
        assert!((last.radius - 25.0).abs() < 0.5);
    }

    #[test]
    fn nothing_jumps_and_nothing_is_left() {
        let mut before = STAGE.ball(0.0);
        let mut time = 0.0;
        while time < LANDS {
            time += 0.01;
            let now = STAGE.ball(time);
            let step = (now.at[0] - before.at[0]).hypot(now.at[1] - before.at[1]);
            assert!(step < 25.0 && now.radius >= 0.0, "{time}: {now:?}");
            before = now;
        }
        assert_eq!(Stage::night(0.0), 0.0);
        assert!(Stage::night(FLIES) > 0.8);
        assert_eq!(Stage::night(LANDS), 0.0);
        assert!(STAGE.sparks(0.0).is_empty());
        assert!(!STAGE.sparks(1.2).is_empty());
        assert!(STAGE.sparks(LANDS + 0.6).is_empty());
    }
}
