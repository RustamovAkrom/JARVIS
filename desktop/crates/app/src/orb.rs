//! The orb: a drop of glass that listens, thinks and speaks with its whole body.
//!
//! It is painted anew only while it moves. At rest it is a still picture.

use std::f32::consts::FRAC_PI_2;
use std::sync::Arc;

use gpui_kit::{Hsla, RenderImage, Rgba};
use jarvis_protocol::State;

use crate::glass::{Canvas, between, film, mix};

/// Quieter than this is silence, and the orb rests.
const SILENCE: f32 = 0.02;
/// Of the picture, when nothing moves the surface.
pub const RADIUS: f32 = 0.39;
/// The surface is smooth, so its shape is worked out at this many places only.
const GRID: usize = 40;
/// The largest that it may become, in radii.
const REACH: f32 = 1.3;

/// How the orb looks. Between two states it passes through everything between.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Pose {
    /// Ripples from a voice that is heard.
    ear: f32,
    /// A whirl.
    mind: f32,
    /// Swinging with the own voice.
    talk: f32,
    light: f32,
    /// How much colour the film has.
    tint: f32,
}

impl Pose {
    fn parts(self) -> [f32; 5] {
        [self.ear, self.mind, self.talk, self.light, self.tint]
    }

    fn near(self, goal: Pose, part: f32) -> Pose {
        let (from, to) = (self.parts(), goal.parts());
        let [ear, mind, talk, light, tint] =
            std::array::from_fn(|i| from[i] + (to[i] - from[i]) * part);
        Pose {
            ear,
            mind,
            talk,
            light,
            tint,
        }
    }
}

/// What the orb shows.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Look {
    Core(State),
    /// Listening is switched off.
    Muted,
    /// There is no core.
    Away,
}

impl Look {
    fn pose(self) -> Pose {
        let (ear, mind, talk, light, tint) = match self {
            Look::Core(State::Listening) => (1.0, 0.0, 0.0, 1.0, 1.0),
            Look::Core(State::Thinking) => (0.0, 1.0, 0.0, 1.0, 1.0),
            Look::Core(State::Speaking) => (0.0, 0.0, 1.0, 1.0, 1.0),
            Look::Core(State::Sleeping | State::Locked) => (0.0, 0.0, 0.0, 0.85, 0.85),
            Look::Muted => (0.0, 0.0, 0.0, 0.7, 0.15),
            Look::Away => (0.0, 0.0, 0.0, 0.5, 0.0),
        };
        Pose {
            ear,
            mind,
            talk,
            light,
            tint,
        }
    }

    /// It never rests, also in silence.
    fn is_busy(self) -> bool {
        matches!(self, Look::Core(State::Thinking | State::Speaking))
    }
}

#[derive(Debug, Clone)]
pub struct Orb {
    look: Look,
    pose: Pose,
    time: f32,
    level: f32,
    shown_level: f32,
}

/// The surface at one place: how far out it is, and which way it leans.
type Skin = [f32; 4];

impl Orb {
    pub fn new() -> Orb {
        Orb {
            look: Look::Away,
            pose: Look::Away.pose(),
            time: 0.0,
            level: 0.0,
            shown_level: 0.0,
        }
    }

    pub fn show(&mut self, look: Look) {
        self.look = look;
        if !self.hears() {
            self.level = 0.0;
        }
    }

    fn hears(&self) -> bool {
        let goal = self.look.pose();
        goal.ear + goal.talk > 0.0
    }

    pub fn hear(&mut self, level: f32) {
        if self.hears() {
            self.level = level.clamp(0.0, 1.0);
        }
    }

    /// Moves on by `seconds`. With `still` it takes its new shape at once.
    pub fn advance(&mut self, seconds: f32, still: bool) {
        let goal = self.look.pose();
        if still {
            (self.pose, self.shown_level) = (goal, 0.0);
            return;
        }
        let part = 1.0 - (-seconds * 7.0).exp();
        self.pose = self.pose.near(goal, part);
        self.shown_level += (self.level - self.shown_level) * part;
        // A voice that stopped sends no more levels, not a last zero.
        self.level *= (-seconds * 3.0).exp();
        self.time += seconds;
    }

    /// Whether another picture would look different.
    pub fn moves(&self) -> bool {
        let (now, goal) = (self.pose.parts(), self.look.pose().parts());
        self.look.is_busy()
            || self.level.max(self.shown_level) > SILENCE
            || now.iter().zip(goal).any(|(a, b)| (a - b).abs() > 0.004)
    }

    /// How far the surface is moved outwards at this place of the ball.
    fn bump(&self, [x, y, z]: [f32; 3]) -> f32 {
        let (pose, t, voice) = (self.pose, self.time, self.shown_level);
        let slow = (x * 2.1 + t * 0.7).sin()
            * (y * 2.4 - t * 0.5 + 1.0).sin()
            * (z * 1.9 + t * 0.4 + 0.6).sin();
        let mut out = slow * 0.07;
        if pose.ear > 0.01 {
            let facing = between(-0.4, 1.0, z);
            out += pose.ear * voice * 0.07 * facing * (z * 9.0 - t * 7.0).sin();
        }
        if pose.mind > 0.01 {
            let (sin, cos) = (z * 2.2 + t * 1.6).sin_cos();
            let (u, v) = (x * cos + y * sin, y * cos - x * sin);
            let whirl = (u * 3.4 + 0.8).sin() * (v * 3.1).cos() + 0.4 * (u * 5.3 - v * 4.1).sin();
            out += pose.mind * 0.06 * whirl;
        }
        if pose.talk > 0.01 {
            let swing = 0.5 * (y * 5.0 - t * 5.0 + (x * 2.0 + t).sin()).sin()
                + 0.6 * (x * 3.3 + t * 3.1).sin() * (z * 3.0 + t * 2.3).sin();
            out += pose.talk * (0.025 + 0.13 * voice) * swing;
        }
        out
    }

    /// At this place of the grid. The grid is laid on the ball like a cloth, so
    /// that it is as fine at the edge as in the middle; 1 is the edge.
    fn skin(&self, across: f32, up: f32) -> Skin {
        let far = across.hypot(up).max(0.0001);
        let (sin, cos) = (far.min(1.0) * FRAC_PI_2).sin_cos();
        let place = [across / far * sin, up / far * sin, cos];
        const STEP: f32 = 0.02;
        let here = self.bump(place);
        let lean: [f32; 3] = std::array::from_fn(|i| {
            let mut next = place;
            next[i] += STEP;
            (self.bump(next) - here) / STEP
        });
        let out: f32 = (0..3).map(|i| lean[i] * place[i]).sum();
        [
            here,
            lean[0] - out * place[0],
            lean[1] - out * place[1],
            lean[2] - out * place[2],
        ]
    }

    /// The picture of it, `side` pixels wide and high.
    pub fn picture(&self, side: usize, accent: Hsla) -> Arc<RenderImage> {
        self.paint(side, accent).finish()
    }

    fn paint(&self, side: usize, accent: Hsla) -> Canvas {
        let accent = Rgba::from(accent);
        let accent = [accent.r, accent.g, accent.b].map(|part| part * part);
        let node = |i: usize| i as f32 / (GRID - 1) as f32 * 2.0 - 1.0;
        let grid: Vec<Skin> = (0..GRID * GRID)
            .map(|i| self.skin(node(i % GRID), node(i / GRID)))
            .collect();
        let mut canvas = Canvas::new(side, side);
        let radius = side as f32 * RADIUS;
        let (pose, drift) = (self.pose, self.time * 0.03);
        for row in 0..side {
            let v = (side as f32 / 2.0 - row as f32 - 0.5) / radius;
            for column in 0..side {
                let u = (column as f32 + 0.5 - side as f32 / 2.0) / radius;
                let far = u.hypot(v);
                if far > REACH - 0.02 {
                    continue;
                }
                // The outline first, then the place between the middle and it.
                let far = far.max(0.0001);
                let edge = 1.0 + blend(&grid, u / far, v / far)[0];
                let cover = ((edge - far) * radius + 0.5).clamp(0.0, 1.0);
                if cover == 0.0 {
                    continue;
                }
                let out = (far / edge).min(1.0);
                let along = out.asin() / FRAC_PI_2 / far;
                let skin = blend(&grid, u * along, v * along);
                let deep = (1.0 - out * out).sqrt();
                let mut n = [
                    u / edge - skin[1],
                    v / edge - skin[2],
                    (deep - skin[3]).max(0.0),
                ];
                let long = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt().max(0.001);
                n = n.map(|part| part / long);
                let rim = (1.0 - n[2]) * (1.0 - n[2]).sqrt();
                // Where a look straight ahead goes from here.
                let (away_x, away_y) = (2.0 * n[2] * n[0], 2.0 * n[2] * n[1]);
                let lamp = between(0.5, 0.8, away_y)
                    * between(-0.75, -0.1, away_x)
                    * between(0.75, 0.1, away_x);
                let strip = between(0.1, 0.0, (away_x - 0.78).abs()) * between(-0.7, 0.4, away_y);
                let shine = film(rim * 0.9 + n[1] * 0.28 + n[0] * 0.18 + drift);
                let gray = (shine[0] + shine[1] + shine[2]) / 3.0;
                let shine = mix([gray; 3], shine, pose.tint);
                let low = (-n[1]).max(0.0).powi(3) * 0.7;
                let light = std::array::from_fn(|i| {
                    let inside =
                        [0.018, 0.022, 0.05][i] + accent[i] * (0.07 + low * 1.3) * pose.tint;
                    let film = shine[i] * (rim * 2.6 + 0.12) * pose.light;
                    let lamp = [0.62, 0.7, 0.72][i] * lamp + [0.35, 0.3, 0.25][i] * strip;
                    inside + film + lamp * pose.light
                });
                canvas.put(column, row, light, cover);
            }
        }
        canvas
    }
}

fn blend(grid: &[Skin], u: f32, v: f32) -> Skin {
    let place = |x: f32| ((x + 1.0) / 2.0 * (GRID - 1) as f32).clamp(0.0, GRID as f32 - 1.01);
    let (x, y) = (place(u), place(v));
    let (left, low) = (x as usize, y as usize);
    let (right_share, up_share) = (x - left as f32, y - low as f32);
    let at = |column: usize, row: usize| &grid[row * GRID + column];
    let (a, b) = (at(left, low), at(left + 1, low));
    let (c, d) = (at(left, low + 1), at(left + 1, low + 1));
    std::array::from_fn(|i| {
        let below = a[i] + (b[i] - a[i]) * right_share;
        let above = c[i] + (d[i] - c[i]) * right_share;
        below + (above - below) * up_share
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const EVERY: [Look; 7] = [
        Look::Core(State::Sleeping),
        Look::Core(State::Listening),
        Look::Core(State::Thinking),
        Look::Core(State::Speaking),
        Look::Core(State::Locked),
        Look::Muted,
        Look::Away,
    ];

    fn after(orb: &mut Orb, seconds: f32) {
        for _ in 0..(seconds * 60.0) as usize {
            orb.advance(1.0 / 60.0, false);
        }
    }

    #[test]
    fn it_rests_unless_something_happens() {
        for look in EVERY {
            let mut orb = Orb::new();
            orb.show(look);
            after(&mut orb, 3.0);
            let busy = matches!(look, Look::Core(State::Thinking | State::Speaking));
            assert_eq!(orb.moves(), busy, "{look:?}");
        }
    }

    #[test]
    fn a_voice_moves_it_and_silence_lets_it_rest() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Listening));
        after(&mut orb, 3.0);
        let quiet = orb.bump([0.3, 0.2, 0.9]);
        orb.hear(0.8);
        after(&mut orb, 0.2);
        assert!(orb.moves());
        assert_ne!(orb.bump([0.3, 0.2, 0.9]), quiet);
        after(&mut orb, 4.0);
        assert!(!orb.moves());
    }

    #[test]
    fn a_muted_orb_does_not_react_to_sound() {
        let mut orb = Orb::new();
        orb.show(Look::Muted);
        after(&mut orb, 3.0);
        orb.hear(1.0);
        assert!(!orb.moves());
    }

    #[test]
    fn it_stays_inside_its_frame() {
        for look in EVERY {
            let mut orb = Orb::new();
            orb.show(look);
            for _ in 0..600 {
                orb.hear(1.0);
                orb.advance(1.0 / 60.0, false);
            }
            for _ in 0..40 {
                orb.hear(1.0);
                orb.advance(0.05, false);
                let picture = orb.paint(60, gpui_kit::hsla(0.5, 0.8, 0.6, 1.0));
                assert!(picture.cover(30, 30) == 255);
                for i in 0..60 {
                    let edge = [(i, 0), (i, 59), (0, i), (59, i)];
                    assert!(
                        edge.iter().all(|&(x, y)| picture.cover(x, y) == 0),
                        "{look:?}"
                    );
                }
            }
        }
    }

    #[test]
    fn with_reduced_motion_it_changes_at_once() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Listening));
        orb.advance(0.0, true);
        assert!(!orb.moves());
    }

    /// `cargo test --release -- --ignored --nocapture cost`
    #[test]
    #[ignore = "a measurement, and pictures to look at"]
    fn cost() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Speaking));
        let accent = gpui_kit::hsla(0.52, 0.8, 0.58, 1.0);
        for side in [75, 95, 120, 190] {
            let start = std::time::Instant::now();
            for _ in 0..200 {
                orb.hear(0.7);
                orb.advance(0.033, false);
                std::hint::black_box(orb.paint(side, accent));
            }
            println!("{side}: {:?} each", start.elapsed() / 200);
        }
        let Some(folder) = std::env::var_os("ORB_PICTURES") else {
            return;
        };
        for (i, look) in EVERY.into_iter().enumerate() {
            let mut orb = Orb::new();
            orb.show(look);
            for _ in 0..70 {
                orb.hear(0.7);
                orb.advance(0.033, false);
            }
            let raw = orb.paint(240, accent).finish();
            let file = std::path::Path::new(&folder).join(format!("orb{i}.raw"));
            std::fs::write(file, raw.as_bytes(0).unwrap()).unwrap();
        }
    }
}
