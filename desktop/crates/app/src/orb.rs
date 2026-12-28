//! The orb: a drop of glass that listens, thinks and speaks with its whole body,
//! and looks at the person with two small lights.
//!
//! It is painted anew only while it moves. At rest it is a still picture.

use std::f32::consts::FRAC_PI_2;
use std::sync::Arc;

use gpui_kit::{Hsla, RenderImage, Rgba};
use jarvis_protocol::State;

use crate::glass::{Canvas, Color, between, film, mix, seen};

/// Quieter than this is silence, and the orb rests.
const SILENCE: f32 = 0.02;
/// Of the picture, when nothing moves the surface.
pub const RADIUS: f32 = 0.39;
/// The surface is smooth, so its shape is worked out at this many places only.
const GRID: usize = 40;
/// Enough for a small one, whose picture is painted sixty times a second.
const SMALL_GRID: usize = 24;
/// The largest that it may become, in radii.
const REACH: f32 = 1.3;
/// What an eye is made of.
const MILK: Color = [0.97, 0.96, 1.0];
/// Closing and opening again.
const BLINK: f32 = 0.2;
/// Being pressed pleases it for this long, being carried surprises it.
const PLEASED: f32 = 1.6;
const SURPRISED: f32 = 0.35;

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
    /// How far the eyes are open.
    open: f32,
    /// Smiling eyes are two arcs.
    happy: f32,
    /// Large eyes are surprised.
    wide: f32,
    blush: f32,
}

impl Pose {
    fn parts(self) -> [f32; 9] {
        [
            self.ear, self.mind, self.talk, self.light, self.tint, self.open, self.happy,
            self.wide, self.blush,
        ]
    }

    fn of([ear, mind, talk, light, tint, open, happy, wide, blush]: [f32; 9]) -> Pose {
        Pose {
            ear,
            mind,
            talk,
            light,
            tint,
            open,
            happy,
            wide,
            blush,
        }
    }

    fn near(self, goal: Pose, part: f32) -> Pose {
        let (from, to) = (self.parts(), goal.parts());
        Pose::of(std::array::from_fn(|i| from[i] + (to[i] - from[i]) * part))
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
        Pose::of(match self {
            Look::Core(State::Listening) => [1.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.0, 1.04, 0.0],
            Look::Core(State::Thinking) => [0.0, 1.0, 0.0, 1.0, 1.0, 0.72, 0.0, 1.0, 0.0],
            Look::Core(State::Speaking) => [0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 0.12, 1.0, 0.25],
            Look::Core(State::Sleeping | State::Locked) => {
                [0.0, 0.0, 0.0, 0.85, 0.85, 0.0, 0.0, 1.0, 0.2]
            }
            Look::Muted => [0.0, 0.0, 0.0, 0.7, 0.15, 0.5, 0.0, 1.0, 0.0],
            Look::Away => [0.0, 0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0, 0.0],
        })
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
    /// Where it looks: right and up, from -1 to 1. And where it wants to.
    gaze: [f32; 2],
    aim: [f32; 2],
    /// How long these go on.
    blink: f32,
    pleased: f32,
    surprised: f32,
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
            gaze: [0.0; 2],
            aim: [0.0; 2],
            blink: 0.0,
            pleased: 0.0,
            surprised: 0.0,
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

    /// Something is this far to the right and up from its middle, in its radii.
    pub fn look_at(&mut self, [x, y]: [f32; 2]) {
        let far = x.hypot(y);
        let turn = (1.0 - (-far / 2.3).exp()) / far.max(0.001);
        self.aim = [x * turn, y * turn];
    }

    /// Whether its eyes are open, so that they can follow something or blink.
    pub fn is_awake(&self) -> bool {
        self.goal().open > 0.3
    }

    pub fn blink(&mut self) {
        if self.is_awake() {
            self.blink = BLINK;
        }
    }

    pub fn please(&mut self) {
        self.pleased = PLEASED;
    }

    pub fn surprise(&mut self) {
        self.surprised = SURPRISED;
    }

    fn goal(&self) -> Pose {
        let mut goal = self.look.pose();
        if self.surprised > 0.0 {
            (goal.open, goal.wide) = (1.0, 1.22);
        } else if self.pleased > 0.0 {
            (goal.open, goal.happy, goal.wide, goal.blush) = (1.0, 1.0, 1.05, 1.0);
        }
        goal
    }

    /// Who thinks looks up, and from side to side.
    fn wanted(&self) -> [f32; 2] {
        if self.look == Look::Core(State::Thinking) && self.pleased <= 0.0 {
            [(self.time * 0.9).sin() * 0.55, 0.62]
        } else {
            self.aim
        }
    }

    /// Moves on by `seconds`. With `still` it takes its new shape at once.
    pub fn advance(&mut self, seconds: f32, still: bool) {
        if still {
            (self.blink, self.pleased, self.surprised) = (0.0, 0.0, 0.0);
            (self.pose, self.shown_level) = (self.look.pose(), 0.0);
            (self.gaze, self.aim) = ([0.0; 2], [0.0; 2]);
            return;
        }
        for left in [&mut self.blink, &mut self.pleased, &mut self.surprised] {
            *left = (*left - seconds).max(0.0);
        }
        let (goal, wanted) = (self.goal(), self.wanted());
        let turn = 1.0 - (-seconds * 13.0).exp();
        self.gaze = [0, 1].map(|i| self.gaze[i] + (wanted[i] - self.gaze[i]) * turn);
        let part = 1.0 - (-seconds * 7.0).exp();
        self.pose = self.pose.near(goal, part);
        self.shown_level += (self.level - self.shown_level) * part;
        // A voice that stopped sends no more levels, not a last zero.
        self.level *= (-seconds * 3.0).exp();
        self.time += seconds;
    }

    /// Whether another picture would look different.
    pub fn moves(&self) -> bool {
        let (now, goal) = (self.pose.parts(), self.goal().parts());
        let turned = [0, 1].map(|i| (self.gaze[i] - self.wanted()[i]).abs());
        self.look.is_busy()
            || self.blink + self.pleased + self.surprised > 0.0
            || turned[0].max(turned[1]) > 0.012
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
        let fine = (side * 3 / 10).clamp(SMALL_GRID, GRID);
        let node = |i: usize| i as f32 / (fine - 1) as f32 * 2.0 - 1.0;
        let grid: Vec<Skin> = (0..fine * fine)
            .map(|i| self.skin(node(i % fine), node(i / fine)))
            .collect();
        let mut canvas = Canvas::new(side, side);
        let radius = side as f32 * RADIUS;
        let (pose, drift) = (self.pose, self.time * 0.03);
        let face = self.face(accent, radius);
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
                let edge = 1.0 + blend(&grid, fine, u / far, v / far)[0];
                let cover = ((edge - far) * radius + 0.5).clamp(0.0, 1.0);
                if cover == 0.0 {
                    continue;
                }
                let out = (far / edge).min(1.0);
                let along = out.asin() / FRAC_PI_2 / far;
                let skin = blend(&grid, fine, u * along, v * along);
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
                    inside + shine[i] * (rim * 2.6 + 0.12) * pose.light
                });
                let ball = [u * out / far, v * out / far, deep];
                let color = face.over(ball, seen(light));
                // The lamp shines on the eyes too, for they are behind the glass.
                let color = std::array::from_fn(|i| {
                    let lamp = [0.25, 0.28, 0.29][i] * lamp + [0.35, 0.3, 0.25][i] * strip;
                    color[i] + lamp * pose.light * (1.0 - color[i] * 0.6)
                });
                canvas.put_seen(column, row, color, cover);
            }
        }
        canvas
    }
}

/// The eyes, ready to be painted.
struct Face {
    /// The turn of the head to the side and up: sine and cosine.
    side: (f32, f32),
    up: (f32, f32),
    /// Half of an eye across, and half of it up as far as it is open.
    eye: [f32; 2],
    tall: f32,
    /// 1 is a line: closed, or an arc of a smile.
    shut: f32,
    bend: f32,
    blush: f32,
    glow: Color,
    /// Of a point, in radii.
    point: f32,
}

impl Orb {
    fn face(&self, accent: Color, radius: f32) -> Face {
        let pose = self.pose;
        let lid = if self.blink > 0.0 {
            (self.blink / BLINK * 2.0 - 1.0).abs()
        } else {
            1.0
        };
        let open = pose.open * lid;
        Face {
            side: (self.gaze[0] * 0.46).sin_cos(),
            up: (self.gaze[1] * 0.4).sin_cos(),
            eye: [
                0.14 * pose.wide * (1.0 + 0.18 * (1.0 - open)),
                (0.26 * pose.wide * open).max(0.018),
            ],
            tall: 0.26 * pose.wide,
            shut: (1.0 - between(0.05, 0.3, open)).max(between(0.35, 0.75, pose.happy)),
            bend: (between(0.2, 0.6, pose.happy) * 2.0 - 1.0) * 0.1,
            blush: pose.blush * 0.75,
            // `accent` was made darker for the light inside.
            glow: accent.map(f32::sqrt),
            point: 1.6 / radius,
        }
    }
}

impl Face {
    /// What is seen at this place of the ball, over `color`.
    fn over(&self, [x, y, z]: [f32; 3], mut color: Color) -> Color {
        let (sin, cos) = self.side;
        let (x, z) = (x * cos - z * sin, x * sin + z * cos);
        let (sin, cos) = self.up;
        let (y, z) = (y * cos - z * sin, y * sin + z * cos);
        if z <= 0.0 {
            return color;
        }
        let point = self.point / z.max(0.3);
        let cover = |away: f32| (0.5 - away / point).clamp(0.0, 1.0);
        for side in [-1.0_f32, 1.0] {
            if self.blush > 0.01 {
                let far = ((x - side * 0.5) / 0.17).powi(2) + ((y + 0.33) / 0.1).powi(2);
                color = mix(color, [1.0, 0.5, 0.58], (-far).exp() * self.blush);
            }
            let (dx, dy) = (x - side * 0.34, y);
            let [wide, high] = self.eye;
            let away = ((dx / wide).hypot(dy / high) - 1.0) * wide.min(high);
            if self.shut < 1.0 {
                let glow = (-away.max(0.0) * 11.0).exp() * 0.22 * (1.0 - self.shut);
                color = [0, 1, 2].map(|i| color[i] + self.glow[i] * glow);
                let warm = self.glow.map(|part| part * 0.45 + 0.6);
                let eye = mix(MILK, warm, between(0.3, -1.2, dy / self.tall) * 0.55);
                color = mix(color, eye, cover(away) * (1.0 - self.shut));
            }
            if self.shut > 0.0 {
                let arc = 1.0 - (dx / 0.17).powi(2);
                let off = dy - self.bend * arc + self.bend * 0.4;
                let line = (off.abs() * 0.72 - 0.024).max(dx.abs() - 0.165);
                color = mix(color, MILK, cover(line) * self.shut);
            }
        }
        color
    }
}

fn blend(grid: &[Skin], fine: usize, u: f32, v: f32) -> Skin {
    let place = |x: f32| ((x + 1.0) / 2.0 * (fine - 1) as f32).clamp(0.0, fine as f32 - 1.01);
    let (x, y) = (place(u), place(v));
    let (left, low) = (x as usize, y as usize);
    let (right_share, up_share) = (x - left as f32, y - low as f32);
    let at = |column: usize, row: usize| &grid[row * fine + column];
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
    fn it_looks_at_something_and_then_rests() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Listening));
        after(&mut orb, 3.0);
        orb.look_at([-30.0, 0.0]);
        assert!(orb.moves());
        after(&mut orb, 2.0);
        assert!(!orb.moves());
        assert!(orb.gaze[0] < -0.9 && orb.gaze[1] == 0.0);
        // The nearer, the less it has to turn.
        orb.look_at([0.0, 0.3]);
        after(&mut orb, 2.0);
        assert!((0.0..0.2).contains(&orb.gaze[1]));
    }

    #[test]
    fn the_light_of_the_eyes_follows_the_gaze() {
        let accent = gpui_kit::hsla(0.7, 0.8, 0.6, 1.0);
        let middle = |aim| {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Listening));
            orb.look_at(aim);
            after(&mut orb, 3.0);
            let picture = orb.paint(120, accent);
            let bright = (0..120 * 120)
                .map(|i| (i % 120, i / 120))
                .filter(|&(x, y)| picture.seen(x, y).iter().all(|&part| part > 200));
            let (mut count, mut sum) = (0, 0);
            for (x, _) in bright {
                (count, sum) = (count + 1, sum + x);
            }
            assert!(count > 100, "{count}");
            sum as f32 / count as f32
        };
        let (left, ahead, right) = (middle([-9.0, 0.0]), middle([0.0; 2]), middle([9.0, 0.0]));
        assert!(
            left + 8.0 < ahead && ahead + 8.0 < right,
            "{left} {ahead} {right}"
        );
    }

    #[test]
    fn it_blinks_only_awake_and_is_pleased_for_a_while() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Sleeping));
        after(&mut orb, 3.0);
        orb.blink();
        assert!(!orb.moves(), "closed eyes do not blink");
        orb.please();
        after(&mut orb, 1.0);
        assert!(orb.pose.happy > 0.9 && orb.is_awake());
        after(&mut orb, 3.0);
        assert!(!orb.moves() && !orb.is_awake());
        orb.show(Look::Core(State::Listening));
        after(&mut orb, 3.0);
        orb.blink();
        assert!(orb.moves());
        after(&mut orb, 0.3);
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
        orb.please();
        orb.look_at([5.0, 5.0]);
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
        for side in [80, 100, 140, 190, 340] {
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
