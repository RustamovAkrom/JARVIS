//! The orb: a sphere of joined points with a shape for every state.
//!
//! It is redrawn only while it moves. At rest it is a still picture.

use std::f32::consts::PI;

use gpui_kit::{Bounds, Hsla, PathBuilder, Pixels, Window, fill, point, px, size};
use jarvis_protocol::State;

const POINTS: usize = 46;
/// Quieter than this is silence, and the orb rests.
const SILENCE: f32 = 0.02;

/// How the orb looks. Between two states it passes through everything between.
#[derive(Debug, Clone, Copy, PartialEq)]
struct Pose {
    /// Turning speed.
    spin: f32,
    /// Change of size.
    swell: f32,
    /// How far a voice moves the surface.
    wave: f32,
    /// 0 is a sphere, 1 a flat ring.
    ring: f32,
    light: f32,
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
        let (spin, swell, wave, ring, light) = match self {
            Look::Core(State::Listening) => (0.0, 0.03, 0.3, 0.0, 1.0),
            Look::Core(State::Thinking) => (1.0, -0.14, 0.0, 0.35, 0.9),
            Look::Core(State::Speaking) => (0.3, 0.06, 0.22, 0.0, 1.0),
            Look::Core(State::Sleeping | State::Locked) | Look::Muted => (0.0, 0.0, 0.0, 0.0, 0.6),
            Look::Away => (0.0, -0.12, 0.0, 0.0, 0.35),
        };
        Pose {
            spin,
            swell,
            wave,
            ring,
            light,
        }
    }
}

#[derive(Debug, Clone)]
pub struct Orb {
    points: Vec<[f32; 3]>,
    edges: Vec<(usize, usize)>,
    look: Look,
    pose: Pose,
    turn: f32,
    time: f32,
    level: f32,
    shown_level: f32,
}

impl Orb {
    pub fn new() -> Orb {
        let golden = PI * (3.0 - 5.0_f32.sqrt());
        let points: Vec<[f32; 3]> = (0..POINTS)
            .map(|i| {
                let y = 1.0 - 2.0 * (i as f32 + 0.5) / POINTS as f32;
                let around = (1.0 - y * y).sqrt();
                let angle = golden * i as f32;
                [angle.cos() * around, y, angle.sin() * around]
            })
            .collect();
        // Joins every point to its nearest neighbours.
        let near = 18.0 / POINTS as f32;
        let mut edges = Vec::new();
        for i in 0..POINTS {
            for j in i + 1..POINTS {
                let apart: f32 = (0..3).map(|k| (points[i][k] - points[j][k]).powi(2)).sum();
                if apart < near {
                    edges.push((i, j));
                }
            }
        }
        Orb {
            points,
            edges,
            look: Look::Away,
            pose: Look::Away.pose(),
            turn: 0.5,
            time: 0.0,
            level: 0.0,
            shown_level: 0.0,
        }
    }

    pub fn show(&mut self, look: Look) {
        self.look = look;
        if look.pose().wave == 0.0 {
            self.level = 0.0;
        }
    }

    pub fn hear(&mut self, level: f32) {
        if self.look.pose().wave > 0.0 {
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
        let near = |from: f32, to: f32| from + (to - from) * part;
        self.pose = Pose {
            spin: near(self.pose.spin, goal.spin),
            swell: near(self.pose.swell, goal.swell),
            wave: near(self.pose.wave, goal.wave),
            ring: near(self.pose.ring, goal.ring),
            light: near(self.pose.light, goal.light),
        };
        self.shown_level = near(self.shown_level, self.level);
        // A voice that stopped sends no more levels, not a last zero.
        self.level *= (-seconds * 3.0).exp();
        self.time += seconds;
        self.turn += seconds * self.pose.spin;
    }

    /// Whether another picture would look different.
    pub fn moves(&self) -> bool {
        let goal = self.look.pose();
        let far = [
            self.pose.spin - goal.spin,
            self.pose.swell - goal.swell,
            self.pose.wave - goal.wave,
            self.pose.ring - goal.ring,
            self.pose.light - goal.light,
        ];
        goal.spin > 0.0
            || self.level.max(self.shown_level) > SILENCE
            || far.iter().any(|d| d.abs() > 0.004)
    }

    /// Places on a unit picture around zero, with the depth from -1 to 1.
    fn places(&self) -> Vec<[f32; 3]> {
        let pose = self.pose;
        let (sin_turn, cos_turn) = self.turn.sin_cos();
        let (sin_tilt, cos_tilt) = (0.42 + pose.ring * 0.72).sin_cos();
        let (wave, t) = (pose.wave * self.shown_level, self.time);
        self.points
            .iter()
            .map(|&[x, y, z]| {
                let out = 1.0 + pose.ring * (1.12 / x.hypot(z).max(0.01) - 1.0);
                let (x, y, z) = (x * out, y * (1.0 - pose.ring * 0.88), z * out);
                let ripple = (t * 4.2 + y * 3.4).sin() + (x * 3.0 - t * 3.1 + z).sin();
                let k = 1.0 + wave * ripple * 0.5;
                let (across, deep) = (
                    (x * cos_turn + z * sin_turn) * k,
                    (z * cos_turn - x * sin_turn) * k,
                );
                let (down, depth) = (
                    y * k * cos_tilt - deep * sin_tilt,
                    y * k * sin_tilt + deep * cos_tilt,
                );
                let nearer = 3.4 / (3.4 - depth);
                [across * nearer, down * nearer, depth]
            })
            .collect()
    }

    pub fn paint(&self, bounds: Bounds<Pixels>, color: Hsla, window: &mut Window) {
        let width = f32::from(bounds.size.width);
        let radius = width * 0.335 * (1.0 + self.pose.swell);
        let middle = bounds.center();
        let places = self.places();
        let at = |i: usize| {
            point(
                middle.x + px(places[i][0] * radius),
                middle.y + px(places[i][1] * radius),
            )
        };
        let fine = (width / 190.0).max(0.6);
        let paler = 1.0 - self.pose.ring * 0.65;
        for (from, to, alpha) in [(-9.0, -0.1, 0.13), (-0.1, 0.5, 0.32), (0.5, 9.0, 0.62)] {
            let mut lines = PathBuilder::stroke(px(fine * 0.9));
            let mut any = false;
            for &(i, j) in &self.edges {
                let depth = (places[i][2] + places[j][2]) / 2.0;
                if depth >= from && depth < to {
                    lines.move_to(at(i));
                    lines.line_to(at(j));
                    any = true;
                }
            }
            if any && let Ok(path) = lines.build() {
                window.paint_path(path, color.opacity(alpha * self.pose.light * paler));
            }
        }
        for (i, place) in places.iter().enumerate() {
            let depth = ((place[2] + 1.1) / 2.2).clamp(0.0, 1.0);
            let dot = px(fine * (0.9 + 1.6 * depth));
            let corner = at(i) - point(dot, dot);
            let square = Bounds::new(corner, size(dot * 2.0, dot * 2.0));
            let shade = color.opacity((0.22 + 0.78 * depth) * self.pose.light);
            window.paint_quad(fill(square, shade).corner_radii(dot));
        }
    }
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
        let quiet = orb.places();
        orb.hear(0.8);
        after(&mut orb, 0.2);
        assert!(orb.moves());
        assert_ne!(orb.places(), quiet);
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
                let radius = 0.335 * (1.0 + orb.pose.swell);
                for [x, y, _] in orb.places() {
                    let far = x.abs().max(y.abs()) * radius;
                    assert!(far < 0.5, "{look:?} reaches {far}");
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
}
