//! A window that comes out of the orb: a drop of glass leaves it, grows into
//! the window, and the window takes its place. Closed, it goes the other way.
//!
//! The drop has a window of its own over both, which lets every click through.
//! It is only a picture of what happens: whenever it cannot be shown, windows
//! simply appear.

use std::sync::Arc;
use std::time::{Duration, Instant};

use gpui_kit::prelude::*;
use gpui_kit::*;

use crate::arrange::Area;
use crate::glass::{Canvas, between, film, mix};
use crate::platform;
use crate::style::floating;

pub const OPENING: f32 = 0.5;
const CLOSING: f32 = 0.4;
/// The real window appears this much before the end.
const HANDOVER: f32 = 0.08;
const FRAME: Duration = Duration::from_millis(12);
/// Room around both for the light at the edge, in points of the screen.
const AROUND: i32 = 24;
/// More points than this are not worked out; the picture is made larger instead.
const MOST_POINTS: f32 = 420_000.0;
/// What is all alike is found in squares of this many points.
const SQUARE: usize = 16;

/// Two shapes that melt into each other. In points of the picture.
#[derive(Clone, Copy)]
struct Shape {
    ball: ([f32; 2], f32),
    card: ([f32; 2], [f32; 2], f32),
    melt: f32,
}

impl Shape {
    /// How far this place is from the edge; less than nothing is inside. And
    /// which way out is.
    fn at(&self, x: f32, y: f32) -> (f32, [f32; 2]) {
        let ([bx, by], radius) = self.ball;
        let (dx, dy) = (x - bx, y - by);
        let long = dx.hypot(dy).max(0.001);
        let (ball, ball_out) = (long - radius, [dx / long, dy / long]);
        let ([cx, cy], [half_x, half_y], round) = self.card;
        let (dx, dy) = (x - cx, y - cy);
        let (qx, qy) = (dx.abs() - half_x + round, dy.abs() - half_y + round);
        let (card, card_out) = if qx > 0.0 && qy > 0.0 {
            let long = qx.hypot(qy).max(0.001);
            (
                long - round,
                [qx / long * dx.signum(), qy / long * dy.signum()],
            )
        } else if qx > qy {
            (qx - round, [dx.signum(), 0.0])
        } else {
            (qy - round, [0.0, dy.signum()])
        };
        let share = (0.5 + 0.5 * (card - ball) / self.melt).clamp(0.0, 1.0);
        let away = card + (ball - card) * share - self.melt * share * (1.0 - share);
        let out = [0, 1].map(|i| card_out[i] + (ball_out[i] - card_out[i]) * share);
        (away, out)
    }
}

/// From the orb to the window. All in points of the screen.
#[derive(Clone, Copy)]
pub struct Way {
    /// The middle of the orb and its radius.
    pub orb: ([f32; 2], f32),
    pub card: Area,
    pub round: f32,
    pub accent: Hsla,
    pub surface: Hsla,
}

impl Way {
    fn whole(&self) -> Area {
        let ([x, y], r) = self.orb;
        Area {
            left: self.card.left.min((x - r) as i32) - AROUND,
            top: self.card.top.min((y - r) as i32) - AROUND,
            right: self.card.right.max((x + r) as i32) + AROUND,
            bottom: self.card.bottom.max((y + r) as i32) + AROUND,
        }
    }

    /// `done` goes from 0, still in the orb, to 1, the whole window.
    fn shape(&self, done: f32, scale: f32) -> Shape {
        let whole = self.whole();
        let place = |[x, y]: [f32; 2]| {
            [
                (x - whole.left as f32) * scale,
                (y - whole.top as f32) * scale,
            ]
        };
        let (from, radius) = self.orb;
        let to = [
            (self.card.left + self.card.right) as f32 / 2.0,
            (self.card.top + self.card.bottom) as f32 / 2.0,
        ];
        let half = [
            (self.card.right - self.card.left) as f32 / 2.0,
            (self.card.bottom - self.card.top) as f32 / 2.0,
        ];
        let path = between(0.0, 0.85, done);
        // It leaves as a small drop and only then takes its size.
        let size = done * done * (3.0 - 2.0 * done);
        let size = size.powf(1.6);
        let drop = radius * 0.55;
        let half = half.map(|half| (drop + (half - drop) * size) * scale);
        let whole_round = half[0].min(half[1]);
        let last_round = (self.round * scale).min(whole_round);
        let round = whole_round + (last_round - whole_round) * between(0.25, 0.9, done);
        let middle = [0, 1].map(|i| from[i] + (to[i] - from[i]) * path);
        let left = radius * 0.9 * (1.0 - between(0.45, 0.6, done));
        Shape {
            // A point less, so that nothing of it is left at the end.
            ball: (place(from), left * scale - 1.0),
            card: (place(middle), half, round),
            melt: (radius * 1.1 * (1.0 - between(0.2, 0.7, done)) * scale).max(0.5),
        }
    }

    fn paint(&self, done: f32, scale: f32) -> Canvas {
        let whole = self.whole();
        let side = |from: i32, to: i32| ((to - from) as f32 * scale).ceil() as usize;
        let mut canvas = Canvas::new(side(whole.left, whole.right), side(whole.top, whole.bottom));
        let shape = self.shape(done, scale);
        let part = |color: Hsla| {
            let color = Rgba::from(color);
            [color.r, color.g, color.b]
        };
        let accent = part(self.accent).map(|part| part * part);
        // What the screen makes of light, the other way round.
        let surface = part(self.surface).map(|part| -(1.0 - part.min(0.98)).ln() / 1.35);
        let window = between(0.35, 0.95, done);
        // The orb itself is in its own window; the drop comes out of it.
        let hidden = 1.0 - between(0.45, 0.6, done);
        let (orb, orb_radius) = (self.shape(0.0, scale).ball.0, self.orb.1 * scale);
        let inside = mix([0, 1, 2].map(|i| 0.02 + accent[i] * 0.22), surface, window);
        let solid = 0.9 + 0.1 * window;
        // The coloured edge gets thin when the drop becomes a window.
        let rim = (self.orb.1 * scale * (0.42 - 0.34 * window)).max(1.2);
        let light = 2.6 - 1.4 * window;
        let reach = rim * 5.0;
        let half = SQUARE as f32 / 2.0;
        for top in (0..canvas.height).step_by(SQUARE) {
            for left in (0..canvas.width).step_by(SQUARE) {
                let (away, _) = shape.at(left as f32 + half, top as f32 + half);
                // The corner of a square is this far from its middle.
                let far = half * 1.5;
                if away > far + 1.0 {
                    continue;
                }
                let plain = away < -reach - far && hidden == 0.0;
                for y in top..(top + SQUARE).min(canvas.height) {
                    for x in left..(left + SQUARE).min(canvas.width) {
                        if plain {
                            canvas.put(x, y, inside, solid);
                            continue;
                        }
                        let (away, out) = shape.at(x as f32 + 0.5, y as f32 + 0.5);
                        let mut cover = (0.5 - away).clamp(0.0, 1.0);
                        if hidden > 0.0 {
                            let from = (x as f32 + 0.5 - orb[0]).hypot(y as f32 + 0.5 - orb[1]);
                            let outside = between(orb_radius * 0.86, orb_radius * 1.02, from);
                            cover *= 1.0 - hidden * (1.0 - outside);
                        }
                        if cover == 0.0 {
                            continue;
                        }
                        let edge = 1.0 / (1.0 + (-away).max(0.0) / rim).powi(3);
                        let along = x as f32 / canvas.width as f32 * 0.4;
                        let shine = film(edge * 0.75 - out[1] * 0.3 + out[0] * 0.2 + along);
                        let color = [0, 1, 2].map(|i| inside[i] + shine[i] * edge * light);
                        canvas.put(x, y, color, cover * (solid + (1.0 - solid) * edge));
                    }
                }
            }
        }
        canvas
    }
}

/// What the drop does at the end.
type Then = Box<dyn FnOnce(&mut App)>;

struct Drop {
    way: Way,
    opens: bool,
    began: Option<Instant>,
    picture: Option<Arc<RenderImage>>,
    then: Option<Then>,
    _next: Option<Task<()>>,
}

impl Drop {
    fn finish(&mut self, cx: &mut App) {
        if let Some(then) = self.then.take() {
            cx.defer(then);
        }
    }
}

impl Render for Drop {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let began = *self.began.get_or_insert_with(Instant::now);
        let long = if self.opens { OPENING } else { CLOSING };
        let passed = began.elapsed().as_secs_f32();
        // Closed, the window goes as soon as its picture covers it.
        let covered = !self.opens && passed >= HANDOVER;
        if covered || passed >= long - HANDOVER {
            self.finish(cx);
        }
        // An opened window needs a moment to be painted under the picture.
        if passed >= long {
            window.remove_window();
        } else {
            self._next = Some(cx.spawn(async move |this, cx| {
                cx.background_executor().timer(FRAME).await;
                let _ = this.update(cx, |_, cx| cx.notify());
            }));
        }
        let part = if self.opens {
            passed / long
        } else {
            // It covers the window first, and only then moves.
            (passed - HANDOVER).max(0.0) / (long - HANDOVER)
        }
        .min(1.0);
        let done = if self.opens { part } else { 1.0 - part };
        let whole = self.way.whole();
        let points = (whole.right - whole.left) as f32 * (whole.bottom - whole.top) as f32;
        let scale = (MOST_POINTS / points).sqrt().min(1.0);
        let picture = self.way.paint(done, scale).finish();
        if let Some(old) = self.picture.replace(picture.clone()) {
            let _ = window.drop_image(old);
        }
        let fade = if self.opens {
            (long - passed) / HANDOVER
        } else {
            passed / HANDOVER
        };
        img(picture).size_full().opacity(fade.clamp(0.0, 1.0))
    }
}

/// Shows the way and then does `then`, which is always done, once.
pub fn fall(way: Way, opens: bool, then: impl FnOnce(&mut App) + 'static, cx: &mut App) {
    let view = cx.new(|_| Drop {
        way,
        opens,
        began: None,
        picture: None,
        then: Some(Box::new(then)),
        _next: None,
    });
    let shown = view.clone();
    let opened = cx.open_window(floating(None), move |window, cx| {
        let place = platform::overlay(window, way.whole());
        cx.spawn(async move |_| place()).detach();
        shown
    });
    cx.spawn(async move |cx| {
        if opened.await.is_err() {
            view.update(cx, |drop, cx| drop.finish(cx));
        }
    })
    .detach();
}

#[cfg(test)]
mod tests {
    use super::{Area, Hsla, Instant, MOST_POINTS, Way};

    const WAY: Way = Way {
        orb: ([200.0, 700.0], 50.0),
        card: Area {
            left: 700,
            top: 100,
            right: 1180,
            bottom: 620,
        },
        round: 12.0,
        accent: Hsla {
            h: 0.52,
            s: 0.8,
            l: 0.58,
            a: 1.0,
        },
        surface: Hsla {
            h: 0.1,
            s: 0.02,
            l: 0.1,
            a: 1.0,
        },
    };

    /// The edges of everything that can be seen, in points of the screen.
    fn seen(done: f32) -> Area {
        let (picture, whole) = (WAY.paint(done, 0.5), WAY.whole());
        let mut area = Area {
            left: i32::MAX,
            top: i32::MAX,
            right: 0,
            bottom: 0,
        };
        for y in 0..picture.height {
            for x in 0..picture.width {
                if picture.cover(x, y) > 127 {
                    let (x, y) = (x as i32 * 2 + whole.left, y as i32 * 2 + whole.top);
                    area.left = area.left.min(x);
                    area.top = area.top.min(y);
                    area.right = area.right.max(x + 2);
                    area.bottom = area.bottom.max(y + 2);
                }
            }
        }
        area
    }

    #[test]
    fn it_leaves_the_orb_and_ends_as_the_window() {
        // At first there is nothing but the orb, then something beside it.
        assert!(seen(0.0).right <= 255);
        let next = seen(0.25);
        assert!(
            next.left >= 145 && next.right > 255 && next.right < 400,
            "{next:?}"
        );
        let last = seen(1.0);
        for (is, wanted) in [
            (last.left, WAY.card.left),
            (last.top, WAY.card.top),
            (last.right, WAY.card.right),
            (last.bottom, WAY.card.bottom),
        ] {
            assert!((is - wanted).abs() <= 3, "{last:?}");
        }
    }

    #[test]
    fn squares_that_are_all_alike_are_really_so() {
        // Painted square by square, no part may be missing or have a seam.
        let picture = WAY.paint(1.0, 0.5);
        let whole = WAY.whole();
        let row = ((360 - whole.top) / 2) as usize;
        let from = ((WAY.card.left + 6 - whole.left) / 2) as usize;
        let to = ((WAY.card.right - 6 - whole.left) / 2) as usize;
        assert!((from..to).all(|x| picture.cover(x, row) > 240));
    }

    /// `cargo test --release -- --include-ignored --nocapture cost`
    #[test]
    #[ignore = "a measurement, and pictures to look at"]
    fn cost() {
        let whole = WAY.whole();
        let points = (whole.right - whole.left) as f32 * (whole.bottom - whole.top) as f32;
        let scale = (MOST_POINTS / points).sqrt().min(1.0);
        for i in 0..8 {
            let done = i as f32 / 7.0;
            let start = Instant::now();
            let picture = WAY.paint(done, scale);
            println!("{done:.2}: {:?} each", start.elapsed());
            if let Some(folder) = std::env::var_os("ORB_PICTURES") {
                let (width, height) = (picture.width, picture.height);
                let name = format!("drop{i}_{width}_{height}.raw");
                let raw = picture.finish();
                std::fs::write(
                    std::path::Path::new(&folder).join(name),
                    raw.as_bytes(0).unwrap(),
                )
                .unwrap();
            }
        }
    }
}
