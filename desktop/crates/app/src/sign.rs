//! The small signs around the orb: a sleeper's letters, a heart, a magnifying
//! glass. Each is a shape known by how far a place is from its line, so it is
//! sharp in every size.

use std::f32::consts::FRAC_PI_4;

use crate::glass::{Canvas, Color, mix};

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Mark {
    Z,
    Heart,
    Spark,
    /// A question mark, and an exclamation mark.
    Ask,
    Call,
    Drop,
    /// Around the orb; its size is the radius.
    Ring,
    Lens,
    Pen,
    Dot,
}

/// In radii of the orb: right and up from its middle.
#[derive(Debug, Clone, Copy)]
pub struct Sign {
    pub mark: Mark,
    pub at: [f32; 2],
    pub size: f32,
    /// How much of it is seen, from 0 to 1.
    pub seen: f32,
}

type Spot = [f32; 2];

/// How far a place is from the straight line between two others.
fn line([x, y]: Spot, a: Spot, b: Spot) -> f32 {
    let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
    let share = ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy).max(1e-6);
    let share = share.clamp(0.0, 1.0);
    (x - a[0] - dx * share).hypot(y - a[1] - dy * share)
}

fn heart([x, y]: Spot) -> f32 {
    let (x, y) = (x.abs(), y + 0.85);
    if x + y > 1.0 {
        return (x - 0.5).hypot(y - 1.0) - 0.5 * 2.0_f32.sqrt() * 0.72;
    }
    let along = (x + y).max(0.0) * 0.5;
    let corner = x.hypot(y - 0.02);
    corner.min((x - along).hypot(y - along)) * (x - y).signum()
}

impl Mark {
    /// Less than nothing is inside. The mark itself is as large as 1.
    fn away(self, at: Spot) -> f32 {
        let [x, y] = at;
        match self {
            Mark::Z => {
                let top = line(at, [-0.65, 0.8], [0.65, 0.8]);
                let cross = line(at, [0.65, 0.8], [-0.65, -0.8]);
                let low = line(at, [-0.65, -0.8], [0.65, -0.8]);
                top.min(cross).min(low) - 0.2
            }
            Mark::Heart => heart(at),
            // Four points, drawn in towards the middle.
            Mark::Spark => (x.abs().sqrt() + y.abs().sqrt() - 1.0) * 0.45,
            Mark::Ask => {
                let (dx, dy) = (x, y - 0.4);
                let round = (dx.hypot(dy) - 0.42).abs();
                // All of the ring but its lower left quarter.
                let open = dx < 0.0 && dy < 0.0;
                let ends = (x + 0.42).hypot(y - 0.4).min(x.hypot(y + 0.02));
                let hook = if open { ends } else { round };
                let stem = line(at, [0.0, -0.02], [0.0, -0.25]);
                let dot = x.hypot(y + 0.78) - 0.03;
                hook.min(stem).min(dot) - 0.15
            }
            Mark::Call => {
                let stem = line(at, [0.0, 0.75], [0.0, -0.2]) - 0.16;
                stem.min(x.hypot(y + 0.75) - 0.19)
            }
            Mark::Drop => {
                let ball = x.hypot(y + 0.3) - 0.6;
                let share = ((y + 0.3) / 1.3).clamp(0.0, 1.0);
                let point = x.abs() - 0.58 * (1.0 - share);
                if y > -0.3 {
                    ball.min(point.max(y - 1.0))
                } else {
                    ball
                }
            }
            Mark::Ring => (x.hypot(y) - 1.0).abs() - 0.018,
            Mark::Lens => {
                let glass = ((x + 0.2).hypot(y - 0.2) - 0.55).abs() - 0.13;
                glass.min(line(at, [0.25, -0.25], [0.8, -0.8]) - 0.17)
            }
            // It stands on its point, and leans to the right.
            Mark::Pen => {
                let (sin, cos) = FRAC_PI_4.sin_cos();
                let (along, across) = (x * cos + y * sin, y * cos - x * sin);
                let wide = (along * 0.9).clamp(0.0, 0.21);
                (across.abs() - wide).max(along - 1.2).max(-along)
            }
            Mark::Dot => x.hypot(y) - 1.0,
        }
    }

    fn color(self, accent: Color) -> Color {
        match self {
            Mark::Heart => [1.0, 0.42, 0.55],
            Mark::Drop => [0.62, 0.85, 1.0],
            Mark::Ring => mix(accent, [1.0; 3], 0.35),
            Mark::Spark => mix(accent, [1.0, 0.95, 0.8], 0.75),
            _ => mix(accent, [1.0; 3], 0.6),
        }
    }
}

impl Sign {
    /// `radius` is that of the orb in points of the picture.
    pub fn paint(&self, canvas: &mut Canvas, radius: f32, accent: Color) {
        let size = (self.size * radius).max(0.5);
        let middle = [
            canvas.width as f32 / 2.0 + self.at[0] * radius,
            canvas.height as f32 / 2.0 - self.at[1] * radius,
        ];
        let color = self.mark.color(accent);
        let seen = self.seen.clamp(0.0, 1.0);
        // A soft shadow, so that it is read on white as well.
        let shade = (radius * 0.07).max(1.0);
        let reach = size * 1.25 + shade;
        let range = |middle: f32, most: usize| {
            // The outermost points stay clear.
            let from = (middle - reach).floor().max(1.0) as usize;
            let to = ((middle + reach).ceil().max(0.0) as usize).min(most.saturating_sub(1));
            from..to
        };
        for row in range(middle[1], canvas.height) {
            for column in range(middle[0], canvas.width) {
                let x = (column as f32 + 0.5 - middle[0]) / size;
                let y = (middle[1] - row as f32 - 0.5) / size;
                let away = self.mark.away([x, y]) * size;
                let dark = (1.0 - away / shade).clamp(0.0, 1.0);
                if dark <= 0.0 {
                    continue;
                }
                canvas.lay(column, row, [0.05, 0.06, 0.12], dark * dark * 0.4 * seen);
                canvas.lay(column, row, color, (0.5 - away).clamp(0.0, 1.0) * seen);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_mark_has_an_inside_and_stays_near() {
        use Mark::*;
        for mark in [Z, Heart, Spark, Ask, Call, Drop, Lens, Pen, Dot] {
            let places = (0..40 * 40).map(|i| [(i % 40) as f32, (i / 40) as f32]);
            let places = places.map(|at| at.map(|part| part / 13.0 - 1.5));
            let inside: Vec<Spot> = places.filter(|&at| mark.away(at) < 0.0).collect();
            assert!(inside.len() > 20, "{mark:?} {}", inside.len());
            let near = |at: &Spot| at[0].abs() < 1.25 && at[1].abs() < 1.25;
            assert!(inside.iter().all(near), "{mark:?}");
        }
    }

    #[test]
    fn nothing_is_painted_outside_the_picture() {
        let mut canvas = Canvas::new(20, 20);
        for at in [[-3.0, 0.0], [1.3, 1.3], [0.0, -9.0]] {
            let sign = Sign {
                mark: Mark::Dot,
                at,
                size: 0.4,
                seen: 1.0,
            };
            sign.paint(&mut canvas, 8.0, [0.5; 3]);
        }
        assert!((0..20).all(|i| canvas.cover(i, 0) == 0 && canvas.cover(19, i) == 0));
    }
}
