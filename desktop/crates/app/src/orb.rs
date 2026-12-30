//! The orb: a drop of glass that listens, thinks and speaks with its whole body,
//! and looks at the person with two small lights.
//!
//! It is painted anew only while it moves. At rest it is a still picture.

use std::f32::consts::FRAC_PI_2;
use std::sync::Arc;
use std::time::Duration;

use gpui_kit::{Hsla, RenderImage, Rgba};
use jarvis_protocol::{Doing, Mood, State};

use crate::glass::{Canvas, Color, between, film, mix, seen};
use crate::sign::{Mark, Sign};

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
/// So much further than its radius the surface may go, or it would be cut off.
const MOST: f32 = 0.24;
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
    /// The outer ends of the lids hang down.
    sad: f32,
    /// One eye is larger than the other.
    curious: f32,
    /// The head leans to the side, in radians.
    lean: f32,
}

/// Awake, and nothing happens.
const CALM: Pose = Pose {
    ear: 0.0,
    mind: 0.0,
    talk: 0.0,
    light: 1.0,
    tint: 1.0,
    open: 1.0,
    happy: 0.0,
    wide: 1.0,
    blush: 0.0,
    sad: 0.0,
    curious: 0.0,
    lean: 0.0,
};

impl Pose {
    fn parts(self) -> [f32; 12] {
        [
            self.ear,
            self.mind,
            self.talk,
            self.light,
            self.tint,
            self.open,
            self.happy,
            self.wide,
            self.blush,
            self.sad,
            self.curious,
            self.lean,
        ]
    }

    fn of(parts: [f32; 12]) -> Pose {
        let [
            ear,
            mind,
            talk,
            light,
            tint,
            open,
            happy,
            wide,
            blush,
            sad,
            curious,
            lean,
        ] = parts;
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
            sad,
            curious,
            lean,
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
        match self {
            Look::Core(State::Listening) => Pose {
                ear: 1.0,
                wide: 1.04,
                ..CALM
            },
            Look::Core(State::Thinking) => Pose {
                mind: 1.0,
                open: 0.72,
                ..CALM
            },
            Look::Core(State::Speaking) => Pose {
                talk: 1.0,
                happy: 0.12,
                blush: 0.25,
                ..CALM
            },
            Look::Core(State::Sleeping) => Pose {
                light: 0.8,
                tint: 0.85,
                open: 0.0,
                blush: 0.25,
                lean: 0.13,
                ..CALM
            },
            Look::Core(State::Locked) => Pose {
                light: 0.85,
                tint: 0.85,
                open: 0.0,
                blush: 0.2,
                ..CALM
            },
            Look::Muted => Pose {
                light: 0.7,
                tint: 0.15,
                open: 0.5,
                ..CALM
            },
            Look::Away => Pose {
                light: 0.5,
                tint: 0.0,
                open: 0.0,
                ..CALM
            },
        }
    }

    /// It never rests, also in silence.
    fn is_busy(self) -> bool {
        matches!(
            self,
            Look::Core(State::Thinking | State::Speaking | State::Sleeping)
        )
    }

    fn is_awake(self) -> bool {
        matches!(
            self,
            Look::Core(State::Listening | State::Thinking | State::Speaking)
        )
    }
}

/// So long a mood is on the face.
fn lasts(mood: Mood) -> f32 {
    match mood {
        Mood::Nod | Mood::Shake => 0.95,
        Mood::Greeting | Mood::Surprised => 1.9,
        Mood::Happy | Mood::Laughing | Mood::Curious => 2.4,
        Mood::Loving | Mood::Sad => 2.9,
    }
}

/// Coming to himself, and falling asleep.
const WAKING: f32 = 1.5;
const DOZING: f32 = 2.6;
/// Breathing is slow, so a sleeper is painted only so often.
const ASLEEP: Duration = Duration::from_millis(66);

/// What happens at these moments, and everything between them.
fn along(way: &[(f32, f32)], at: f32) -> f32 {
    let mut before = way[0];
    for &next in way {
        if at < next.0 {
            return before.1 + (next.1 - before.1) * between(before.0, next.0, at);
        }
        before = next;
    }
    before.1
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
    waking: f32,
    dozing: f32,
    /// What it feels, and since when.
    mood: Option<(Mood, f32)>,
    doing: Doing,
    /// It is soft: how much taller than round it is, and how fast that changes.
    stretch: f32,
    swing: f32,
    /// Nothing may move.
    still: bool,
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
            waking: 0.0,
            dozing: 0.0,
            mood: None,
            doing: Doing::Nothing,
            stretch: 0.0,
            swing: 0.0,
            still: false,
        }
    }

    pub fn show(&mut self, look: Look) {
        let before = std::mem::replace(&mut self.look, look);
        let asleep = |look| matches!(look, Look::Core(State::Sleeping | State::Locked));
        if !self.still && asleep(before) && look.is_awake() {
            (self.waking, self.dozing) = (WAKING, 0.0);
            self.swing = 1.5;
        } else if !self.still && before.is_awake() && look == Look::Core(State::Sleeping) {
            (self.waking, self.dozing) = (0.0, DOZING);
        }
        if !look.is_awake() {
            self.mood = None;
        }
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
        self.swing = -1.4;
    }

    /// A small jump of the whole body.
    pub fn hop(&mut self) {
        if !self.still {
            self.swing = 1.1;
        }
    }

    pub fn feel(&mut self, mood: Mood) {
        if self.still || !self.look.is_awake() {
            return;
        }
        // The nod after a piece of work does not end a laugh.
        let small = matches!(mood, Mood::Nod | Mood::Shake);
        if small && self.mood.is_some() {
            return;
        }
        if matches!(mood, Mood::Surprised | Mood::Greeting) {
            self.swing = 1.2;
        }
        self.mood = Some((mood, 0.0));
    }

    /// What kind of work he does while he thinks.
    pub fn work(&mut self, doing: Doing) {
        self.doing = doing;
    }

    fn works(&self) -> Doing {
        if self.look == Look::Core(State::Thinking) {
            self.doing
        } else {
            Doing::Nothing
        }
    }

    /// How long the next picture may wait. None is as soon as the screen can.
    pub fn pace(&self) -> Option<Duration> {
        let asleep = self.look == Look::Core(State::Sleeping);
        (asleep && !self.changes()).then_some(ASLEEP)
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
        } else if self.waking > 0.0 {
            // One eye looks first, they close again, and then he is all there.
            let at = WAKING - self.waking;
            let open = [(0.05, 0.0), (0.3, 0.5), (0.5, 0.15), (0.75, 1.1)];
            goal.open = along(&open, at);
            goal.wide = along(&[(0.5, 1.0), (0.75, 1.2), (1.1, 1.2), (1.5, 1.04)], at);
            goal.curious = along(&[(0.0, 1.0), (0.45, 1.0), (0.6, 0.0)], at);
            goal.light = along(&[(0.2, 0.9), (0.6, 1.35), (1.4, 1.0)], at);
        } else if self.dozing > 0.0 {
            // The lids are heavy, and win.
            let at = DOZING - self.dozing;
            let open = [
                (0.0, 0.9),
                (0.5, 0.35),
                (0.8, 0.7),
                (1.3, 0.22),
                (1.6, 0.42),
                (2.2, 0.0),
            ];
            goal.open = along(&open, at);
            goal.lean = along(&[(0.6, 0.0), (2.2, 0.13)], at);
        } else if let Some((mood, _)) = self.mood {
            goal.open = 1.0;
            match mood {
                Mood::Happy => (goal.happy, goal.wide, goal.blush) = (1.0, 1.05, 0.7),
                Mood::Laughing => (goal.happy, goal.wide, goal.blush) = (1.0, 1.1, 0.9),
                Mood::Loving => (goal.happy, goal.blush, goal.lean) = (0.9, 1.0, -0.12),
                Mood::Sad => {
                    (goal.open, goal.sad, goal.light, goal.lean) = (0.85, 1.0, 0.8, 0.08);
                }
                Mood::Surprised => goal.wide = 1.24,
                Mood::Curious => (goal.curious, goal.lean, goal.wide) = (1.0, 0.2, 1.08),
                Mood::Greeting => (goal.wide, goal.blush) = (1.08, 0.5),
                Mood::Nod => (goal.happy, goal.blush) = (0.15, 0.4),
                Mood::Shake => goal.sad = 0.5,
            }
        } else {
            match self.works() {
                Doing::Searching => goal.open = 0.95,
                Doing::Reading => goal.open = 0.8,
                Doing::Writing => goal.open = 0.7,
                Doing::Remembering => (goal.open, goal.lean) = (0.9, -0.12),
                Doing::Watching => (goal.open, goal.wide) = (1.0, 1.12),
                Doing::Nothing | Doing::Working => {}
            }
        }
        goal
    }

    /// Who thinks looks up, and from side to side; who works, at the work.
    fn wanted(&self) -> [f32; 2] {
        let t = self.time;
        if self.pleased > 0.0 {
            return self.aim;
        }
        if self.waking > 0.0 {
            let at = WAKING - self.waking;
            let side = along(&[(0.8, 0.0), (0.95, -0.6), (1.15, 0.6), (1.35, 0.0)], at);
            return [side, along(&[(0.0, -0.5), (0.7, 0.2), (1.2, 0.0)], at)];
        }
        if self.look == Look::Core(State::Sleeping) {
            return [0.15, -0.45];
        }
        if let Some((mood, at)) = self.mood {
            let end = between(lasts(mood), lasts(mood) - 0.35, at);
            match mood {
                Mood::Nod => return [self.aim[0], (at * 13.0).sin() * -0.95 * end],
                Mood::Shake => return [(at * 14.0).sin() * 0.95 * end, 0.0],
                Mood::Sad => return [self.aim[0] * 0.3, -0.6],
                Mood::Laughing => return [self.aim[0], 0.35],
                _ => return self.aim,
            }
        }
        if self.look != Look::Core(State::Thinking) {
            return self.aim;
        }
        match self.works() {
            Doing::Searching => [(t * 2.3).sin() * 0.95, (t * 1.1).sin() * 0.4 - 0.1],
            // Along a line in jumps, and back to the next one.
            Doing::Reading => {
                let line = (t * 0.8).fract();
                [
                    (line * 5.0).floor() * 0.35 - 0.7,
                    -0.2 - (t * 0.8 / 3.0).fract() * 0.4,
                ]
            }
            Doing::Writing => [
                (t * 0.6).fract() * 1.1 - 0.5 + (t * 11.0).sin() * 0.12,
                -0.7 + (t * 9.0).sin() * 0.08,
            ],
            Doing::Remembering => [(t * 0.8).cos() * 0.6, 0.85],
            Doing::Watching => [(t * 1.2).sin() * 0.75, (t * 0.7).sin() * 0.3],
            Doing::Nothing | Doing::Working => [(t * 0.9).sin() * 0.55, 0.62],
        }
    }

    /// Moves on by `seconds`. With `still` it takes its new shape at once.
    pub fn advance(&mut self, seconds: f32, still: bool) {
        self.still = still;
        if still {
            (self.blink, self.pleased, self.surprised) = (0.0, 0.0, 0.0);
            (self.waking, self.dozing, self.mood) = (0.0, 0.0, None);
            (self.stretch, self.swing, self.time) = (0.0, 0.0, 0.0);
            (self.pose, self.shown_level) = (self.look.pose(), 0.0);
            (self.gaze, self.aim) = ([0.0; 2], [0.0; 2]);
            return;
        }
        for left in [
            &mut self.blink,
            &mut self.pleased,
            &mut self.surprised,
            &mut self.waking,
            &mut self.dozing,
        ] {
            *left = (*left - seconds).max(0.0);
        }
        self.mood = self
            .mood
            .map(|(mood, at)| (mood, at + seconds))
            .filter(|&(mood, at)| at < lasts(mood));
        let (goal, wanted) = (self.goal(), self.wanted());
        let turn = 1.0 - (-seconds * 13.0).exp();
        self.gaze = [0, 1].map(|i| self.gaze[i] + (wanted[i] - self.gaze[i]) * turn);
        // Waking is quick, for every part of it is short.
        let speed = if self.waking > 0.0 { 14.0 } else { 7.0 };
        self.pose = self.pose.near(goal, 1.0 - (-seconds * speed).exp());
        // Up with the voice at once, and softly down.
        let speed = if self.level > self.shown_level {
            16.0
        } else {
            7.0
        };
        self.shown_level += (self.level - self.shown_level) * (1.0 - (-seconds * speed).exp());
        // A voice that stopped sends no more levels, not a last zero.
        self.level *= (-seconds * 3.0).exp();
        // In small steps, or a slow picture would tear the spring.
        let steps = (seconds / 0.01).ceil().max(1.0);
        let step = seconds / steps;
        for _ in 0..steps as usize {
            self.swing += (-self.stretch * 260.0 - self.swing * 9.0) * step;
            self.stretch += self.swing * step;
        }
        self.time += seconds;
    }

    /// Something passes, so the pictures must come quickly.
    fn changes(&self) -> bool {
        let (now, goal) = (self.pose.parts(), self.goal().parts());
        let turned = [0, 1].map(|i| (self.gaze[i] - self.wanted()[i]).abs());
        self.blink + self.pleased + self.surprised + self.waking + self.dozing > 0.0
            || self.mood.is_some()
            || self.stretch.abs() + self.swing.abs() * 0.05 > 0.002
            || turned[0].max(turned[1]) > 0.012
            || self.level.max(self.shown_level) > SILENCE
            || now.iter().zip(goal).any(|(a, b)| (a - b).abs() > 0.004)
    }

    /// Whether another picture would look different.
    pub fn moves(&self) -> bool {
        if self.still {
            return self.pose != self.look.pose();
        }
        self.look.is_busy() || self.changes()
    }

    /// Taller than round, or less, and larger with every breath of a sleeper.
    fn body(&self, up: f32) -> f32 {
        let asleep = 1.0 - between(0.0, 0.3, self.pose.open);
        let sleeps = self.look == Look::Core(State::Sleeping) && !self.still;
        let breath = if sleeps { asleep } else { 0.0 } * (self.time * 1.9).sin();
        let laugh = match self.mood {
            Some((Mood::Laughing, at)) => {
                let end = between(2.4, 1.7, at) * between(0.0, 0.2, at);
                (at * 19.0).sin() * 0.05 * end
            }
            _ => 0.0,
        };
        let tall = (self.stretch + laugh).clamp(-0.12, 0.12) + breath * 0.02;
        breath * 0.02 + tall * (up * up * 1.6 - 0.55)
    }

    /// How far the surface is moved outwards at this place of the ball.
    fn bump(&self, [x, y, z]: [f32; 3]) -> f32 {
        let (pose, t, voice) = (self.pose, self.time, self.shown_level);
        let slow = (x * 2.1 + t * 0.7).sin()
            * (y * 2.4 - t * 0.5 + 1.0).sin()
            * (z * 1.9 + t * 0.4 + 0.6).sin();
        let mut out = slow * 0.07 + self.body(y);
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
        // The picture ends there.
        out.min(MOST)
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
        let bright = accent.map(f32::sqrt);
        for sign in self.signs() {
            sign.paint(&mut canvas, radius, bright);
        }
        canvas
    }
}

impl Orb {
    /// The small things around it.
    fn signs(&self) -> Vec<Sign> {
        let mut signs = vec![];
        if self.still {
            return signs;
        }
        let t = self.time;
        let mut sign = |mark, at, size, seen: f32| {
            if seen > 0.02 {
                signs.push(Sign {
                    mark,
                    at,
                    size,
                    seen,
                });
            }
        };
        if self.look == Look::Core(State::Sleeping) && self.dozing < 0.8 {
            // One after another they rise, grow and are gone.
            let deep = 1.0 - between(0.05, 0.3, self.pose.open);
            for one in 0..3 {
                let way = (t / 4.2 + one as f32 / 3.0).fract();
                let at = [
                    0.5 + way * 0.48 + (way * 7.0 + one as f32).sin() * 0.05,
                    0.55 + way * 0.5,
                ];
                let seen = between(0.0, 0.25, way) * between(1.0, 0.7, way) * deep;
                sign(Mark::Z, at, 0.09 + way * 0.08, seen);
            }
        }
        if self.waking > 0.0 {
            let at = WAKING - self.waking;
            let way = between(0.35, 1.0, at);
            let seen = between(0.3, 0.45, at) * (1.0 - way) * 0.9;
            sign(Mark::Ring, [0.0; 2], 1.03 + way * 0.17, seen);
        }
        if let Some((mood, at)) = self.mood {
            let seen = between(0.0, 0.2, at) * between(lasts(mood), lasts(mood) - 0.45, at);
            // It comes a little too large, and settles.
            let pop = along(&[(0.0, 0.3), (0.2, 1.25), (0.38, 1.0)], at);
            match mood {
                Mood::Happy | Mood::Greeting => {
                    for (i, place) in [[-0.93, 0.68], [0.96, 0.6], [0.78, 0.92]]
                        .into_iter()
                        .enumerate()
                    {
                        let glint = 0.5 + 0.5 * (at * 6.0 + i as f32 * 2.1).sin();
                        sign(Mark::Spark, place, 0.1 + 0.09 * glint, seen * glint);
                    }
                }
                Mood::Loving => {
                    for (i, side) in [1.0, -1.0, 1.0].into_iter().enumerate() {
                        let way = ((at - i as f32 * 0.5) / 1.5).clamp(0.0, 1.0);
                        let across = side * (0.72 + 0.12 * (way * 6.0).sin());
                        let seen = between(0.0, 0.15, way) * between(1.0, 0.6, way);
                        let size = 0.13 + 0.03 * (at * 9.0).sin();
                        sign(Mark::Heart, [across, 0.35 + way * 0.65], size, seen);
                    }
                }
                Mood::Curious => {
                    let sway = (at * 5.0).sin() * 0.03;
                    sign(Mark::Ask, [0.92 + sway, 0.82], 0.22 * pop, seen);
                }
                Mood::Surprised => sign(Mark::Call, [0.92, 0.82], 0.22 * pop, seen),
                Mood::Sad => {
                    let way = ((at - 0.5) / 1.6).clamp(0.0, 1.0);
                    let seen = between(0.0, 0.15, way) * between(1.0, 0.8, way);
                    let at = [0.5 + way * 0.1, -0.2 - way * way * 0.55];
                    sign(Mark::Drop, at, 0.1, seen);
                }
                Mood::Laughing | Mood::Nod | Mood::Shake => {}
            }
        }
        match self.works() {
            Doing::Searching => {
                let at = [0.62 + self.gaze[0] * 0.2, -0.72 + (t * 1.7).sin() * 0.06];
                sign(Mark::Lens, at, 0.24, self.pose.mind);
            }
            Doing::Writing => {
                let line = (t * 0.6).fract();
                let at = [0.3 + line * 0.35, -0.9 + (t * 16.0).sin() * 0.03];
                sign(Mark::Pen, at, 0.42, self.pose.mind);
            }
            Doing::Remembering => {
                for (i, (place, size)) in [
                    ([0.68, 0.72], 0.05),
                    ([0.83, 0.87], 0.075),
                    ([1.0, 1.02], 0.11),
                ]
                .into_iter()
                .enumerate()
                {
                    let glow = 0.55 + 0.45 * (t * 4.0 - i as f32 * 0.9).sin();
                    sign(Mark::Dot, place, size, glow * self.pose.mind);
                }
            }
            Doing::Nothing | Doing::Working | Doing::Reading | Doing::Watching => {}
        }
        signs
    }
}

/// One eye. All but `shut` in radii.
#[derive(Clone, Copy)]
struct Eye {
    wide: f32,
    /// Half of it up, as far as it is open.
    high: f32,
    /// 1 is a line: closed, or an arc of a smile.
    shut: f32,
    bend: f32,
}

/// The eyes, ready to be painted.
struct Face {
    /// The turn of the head to the side, up, and over: sine and cosine.
    side: (f32, f32),
    up: (f32, f32),
    lean: (f32, f32),
    /// The left one and the right one.
    eyes: [Eye; 2],
    tall: f32,
    sad: f32,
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
        // A greeting is a wink, and the head goes along.
        let (wink, wave) = match self.mood {
            Some((Mood::Greeting, at)) => (
                between(0.45, 0.6, at) * between(1.15, 0.95, at),
                (at * 6.5).sin() * 0.16 * between(1.9, 1.3, at),
            ),
            Some((Mood::Loving, at)) => (0.0, (at * 3.0).sin() * 0.08),
            _ => (0.0, 0.0),
        };
        let eyes = [-1.0, 1.0].map(|side: f32| {
            let wink = if side > 0.0 { wink } else { 0.0 };
            let open = pose.open * lid * (1.0 - wink) * (1.0 + 0.3 * pose.curious * side.min(0.0));
            let wide = pose.wide * (1.0 + 0.13 * pose.curious * side);
            let smile = between(0.2, 0.6, pose.happy).max(wink);
            Eye {
                wide: 0.14 * wide * (1.0 + 0.18 * (1.0 - open)),
                high: (0.26 * wide * open).max(0.018),
                shut: (1.0 - between(0.05, 0.3, open)).max(between(0.35, 0.75, pose.happy)),
                bend: (smile * 2.0 - 1.0) * 0.1,
            }
        });
        Face {
            side: (self.gaze[0] * 0.46).sin_cos(),
            up: (self.gaze[1] * 0.4).sin_cos(),
            lean: (pose.lean + wave).sin_cos(),
            eyes,
            tall: 0.26 * pose.wide,
            sad: pose.sad,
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
        let (sin, cos) = self.lean;
        let (x, y) = (x * cos - y * sin, y * cos + x * sin);
        let (sin, cos) = self.side;
        let (x, z) = (x * cos - z * sin, x * sin + z * cos);
        let (sin, cos) = self.up;
        let (y, z) = (y * cos - z * sin, y * sin + z * cos);
        if z <= 0.0 {
            return color;
        }
        let point = self.point / z.max(0.3);
        let cover = |away: f32| (0.5 - away / point).clamp(0.0, 1.0);
        for (side, eye) in [-1.0_f32, 1.0].into_iter().zip(self.eyes) {
            if self.blush > 0.01 {
                let far = ((x - side * 0.5) / 0.17).powi(2) + ((y + 0.33) / 0.1).powi(2);
                color = mix(color, [1.0, 0.5, 0.58], (-far).exp() * self.blush);
            }
            let (dx, dy) = (x - side * 0.34, y);
            let away = ((dx / eye.wide).hypot(dy / eye.high) - 1.0) * eye.wide.min(eye.high);
            if eye.shut < 1.0 {
                let glow = (-away.max(0.0) * 11.0).exp() * 0.22 * (1.0 - eye.shut);
                color = [0, 1, 2].map(|i| color[i] + self.glow[i] * glow);
                let warm = self.glow.map(|part| part * 0.45 + 0.6);
                let inside = mix(MILK, warm, between(0.3, -1.2, dy / self.tall) * 0.55);
                // The lid of a sad eye hangs lower on the outer side.
                let out = 0.5 + 0.5 * side * dx / eye.wide;
                let lid = dy - eye.high * (1.0 - 0.95 * self.sad * out);
                let seen = cover(away.max(if self.sad > 0.01 { lid } else { away }));
                color = mix(color, inside, seen * (1.0 - eye.shut));
            }
            if eye.shut > 0.0 {
                let arc = 1.0 - (dx / 0.17).powi(2);
                let off = dy - eye.bend * arc + eye.bend * 0.4;
                let line = (off.abs() * 0.72 - 0.024).max(dx.abs() - 0.165);
                color = mix(color, MILK, cover(line) * eye.shut);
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
            assert_eq!(orb.moves(), look.is_busy(), "{look:?}");
            let slow = look == Look::Core(State::Sleeping);
            assert_eq!(orb.pace().is_some(), slow, "{look:?}");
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
        assert!(!orb.changes(), "closed eyes do not blink");
        orb.please();
        after(&mut orb, 1.0);
        assert!(orb.pose.happy > 0.9 && orb.is_awake());
        after(&mut orb, 3.0);
        assert!(!orb.changes() && !orb.is_awake());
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

    const MOODS: [Mood; 9] = [
        Mood::Happy,
        Mood::Laughing,
        Mood::Loving,
        Mood::Sad,
        Mood::Surprised,
        Mood::Curious,
        Mood::Greeting,
        Mood::Nod,
        Mood::Shake,
    ];
    const WORKS: [Doing; 7] = [
        Doing::Nothing,
        Doing::Searching,
        Doing::Reading,
        Doing::Writing,
        Doing::Remembering,
        Doing::Watching,
        Doing::Working,
    ];

    #[test]
    fn it_wakes_with_its_eyes_and_falls_asleep_slowly() {
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Sleeping));
        after(&mut orb, 3.0);
        assert!(orb.pose.open < 0.01);
        orb.show(Look::Core(State::Listening));
        assert!(orb.pace().is_none(), "nobody waits for it to wake");
        after(&mut orb, 1.0);
        assert!(orb.pose.open > 0.9 && orb.pose.wide > 1.1);
        after(&mut orb, 2.0);
        assert!(!orb.moves());
        orb.show(Look::Core(State::Sleeping));
        after(&mut orb, 0.8);
        assert!(orb.pose.open > 0.2, "the lids still fight");
        after(&mut orb, 2.5);
        assert!(orb.pose.open < 0.02 && orb.pace().is_some());
    }

    #[test]
    fn a_mood_passes_and_a_sleeper_has_none() {
        for mood in MOODS {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Listening));
            after(&mut orb, 3.0);
            let calm = orb.pose;
            orb.feel(mood);
            after(&mut orb, 0.4);
            assert!(orb.pose != calm, "{mood:?}");
            after(&mut orb, 5.0);
            assert!(!orb.moves(), "{mood:?}");
            orb.show(Look::Core(State::Sleeping));
            orb.feel(mood);
            assert!(orb.mood.is_none());
        }
    }

    #[test]
    fn every_mood_and_work_stays_inside_the_picture() {
        let check = |orb: &mut Orb, what: &str| {
            for _ in 0..70 {
                orb.hear(1.0);
                orb.advance(0.04, false);
                let picture = orb.paint(60, gpui_kit::hsla(0.5, 0.8, 0.6, 1.0));
                for i in 0..60 {
                    let edge = [(i, 0), (i, 59), (0, i), (59, i)];
                    assert!(
                        edge.iter().all(|&(x, y)| picture.cover(x, y) == 0),
                        "{what}"
                    );
                }
            }
        };
        for mood in MOODS {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Speaking));
            orb.feel(mood);
            check(&mut orb, &format!("{mood:?}"));
        }
        for doing in WORKS {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Thinking));
            orb.work(doing);
            check(&mut orb, &format!("{doing:?}"));
        }
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Sleeping));
        check(&mut orb, "asleep");
        orb.show(Look::Core(State::Listening));
        check(&mut orb, "waking");
    }

    #[test]
    fn with_reduced_motion_nobody_moves() {
        let mut orb = Orb::new();
        for look in EVERY {
            orb.show(look);
            orb.advance(0.0, true);
            orb.feel(Mood::Happy);
            orb.hop();
            assert!(!orb.moves() && orb.signs().is_empty(), "{look:?}");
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
        let save = |orb: &Orb, name: String| {
            let raw = orb.paint(128, accent).finish();
            std::fs::write(
                std::path::Path::new(&folder).join(name),
                raw.as_bytes(0).unwrap(),
            )
            .unwrap();
        };
        let film = |orb: &mut Orb, name: &str| {
            for step in 0..10 {
                after(orb, 0.2);
                save(orb, format!("{name}-{step}.raw"));
            }
        };
        for (i, mood) in MOODS.into_iter().enumerate() {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Listening));
            after(&mut orb, 2.0);
            orb.feel(mood);
            film(&mut orb, &format!("a{i}{mood:?}"));
        }
        for (i, doing) in WORKS.into_iter().enumerate() {
            let mut orb = Orb::new();
            orb.show(Look::Core(State::Thinking));
            orb.work(doing);
            film(&mut orb, &format!("b{i}{doing:?}"));
        }
        let mut orb = Orb::new();
        orb.show(Look::Core(State::Listening));
        after(&mut orb, 2.0);
        orb.show(Look::Core(State::Sleeping));
        film(&mut orb, "c0dozing");
        after(&mut orb, 1.0);
        film(&mut orb, "c1asleep");
        orb.show(Look::Core(State::Listening));
        film(&mut orb, "c2waking");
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
