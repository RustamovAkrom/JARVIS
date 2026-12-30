//! The voice in the line to type in. What the person says runs from the right
//! towards the orb, what JARVIS says runs out of the orb, in the rhythm in
//! which it is heard: every bar is one moment of the sound.

use std::collections::VecDeque;

use gpui_kit::prelude::*;
use gpui_kit::*;

use crate::glass::between;
use crate::look::dp;

/// A bar is so long a moment.
const MOMENT: f32 = 0.055;
const BARS: usize = 72;
/// The distance between bars, how wide one is, and the highest.
const APART: f32 = 4.0;
const WIDE: f32 = 2.4;
const HIGH: f32 = 20.0;
/// Louder than the room by this much is a voice.
const VOICE: f32 = 0.05;
/// Between two sentences the wave stays; then the words of the line are back.
const PAUSE: f32 = 1.1;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Whose {
    Person,
    Jarvis,
}

#[derive(Debug, Clone)]
pub struct Wave {
    whose: Whose,
    /// The newest first.
    past: VecDeque<f32>,
    /// Of the bar that is being made.
    part: f32,
    level: f32,
    shown_level: f32,
    /// How loud the room is when nobody speaks.
    room: f32,
    quiet: f32,
    shown: f32,
}

impl Wave {
    pub fn new() -> Wave {
        Wave {
            whose: Whose::Person,
            past: VecDeque::from(vec![0.0; BARS]),
            part: 0.0,
            level: 0.0,
            shown_level: 0.0,
            room: 0.0,
            quiet: PAUSE,
            shown: 0.0,
        }
    }

    pub fn hear(&mut self, whose: Whose, level: f32) {
        let level = level.clamp(0.0, 1.0);
        let mut over = level;
        if whose == Whose::Person {
            // A fan is not a voice. The room is what is left between the words.
            self.room = self.room.min(level) + (level - self.room).max(0.0) * 0.012;
            over = ((level - self.room * 1.3) / (1.0 - self.room).max(0.2)).max(0.0);
        }
        if over > VOICE {
            if self.whose != whose {
                self.whose = whose;
                self.past.iter_mut().for_each(|bar| *bar = 0.0);
            }
            self.quiet = 0.0;
        }
        if self.whose == whose {
            self.level = over;
        }
    }

    /// The line belongs to something else now.
    pub fn end(&mut self) {
        self.level = 0.0;
        self.quiet = PAUSE;
    }

    pub fn advance(&mut self, seconds: f32) {
        self.quiet += seconds;
        let speed = if self.level > self.shown_level {
            34.0
        } else {
            13.0
        };
        self.shown_level += (self.level - self.shown_level) * (1.0 - (-seconds * speed).exp());
        self.level *= (-seconds * 5.0).exp();
        let (goal, speed) = if self.quiet < PAUSE {
            (1.0, 11.0)
        } else {
            (0.0, 6.0)
        };
        self.shown += (goal - self.shown) * (1.0 - (-seconds * speed).exp());
        self.part += seconds / MOMENT;
        while self.part >= 1.0 {
            self.part -= 1.0;
            // Quiet speech is seen too, for a loud one is only a little higher.
            self.past.push_front(self.shown_level.powf(0.65));
            self.past.truncate(BARS);
        }
        if !self.moves() {
            self.shown = 0.0;
            self.past.iter_mut().for_each(|bar| *bar = 0.0);
        }
    }

    pub fn moves(&self) -> bool {
        self.quiet < PAUSE || self.shown > 0.01
    }

    /// How much of it is seen, from 0 to 1.
    pub fn shown(&self) -> f32 {
        self.shown
    }

    /// How loud the person is now, for the picture of the microphone.
    pub fn person(&self) -> f32 {
        match self.whose {
            Whose::Person => self.shown_level.powf(0.65) * self.shown,
            Whose::Jarvis => 0.0,
        }
    }

    /// Over all of its parent. Clicks go through it.
    pub fn picture(&self, color: Hsla) -> impl IntoElement + use<> {
        let wave = self.clone();
        let paint = move |bounds: Bounds<Pixels>, (), window: &mut Window, _: &mut App| {
            let (apart, wide) = (dp(APART), dp(WIDE));
            let all = bounds.size.width / apart;
            for (i, bar) in wave.past.iter().enumerate() {
                let place = i as f32 + wave.part;
                if place + 1.0 > all {
                    break;
                }
                // It appears at one end and is lost at the other.
                let seen = between(0.0, 1.5, place) * between(all - 1.0, all * 0.55, place);
                let high = dp(WIDE + (HIGH - WIDE) * bar).min(bounds.size.height);
                let along = apart * place;
                let left = match wave.whose {
                    Whose::Person => bounds.right() - along - wide,
                    Whose::Jarvis => bounds.left() + along,
                };
                let corner = point(left, bounds.center().y - high / 2.0);
                let shape = Bounds::new(corner, size(wide, high));
                let glow = 0.4 + 0.6 * bar;
                let color = color.opacity(seen * glow * wave.shown);
                window.paint_quad(fill(shape, color).corner_radii(wide / 2.0));
            }
        };
        canvas(|_, _, _| (), paint).absolute().inset_0().size_full()
    }
}

#[cfg(test)]
mod tests {
    use super::{Wave, Whose};

    fn heard(wave: &mut Wave, level: f32, seconds: f32) {
        for _ in 0..(seconds / 0.064) as usize {
            wave.hear(Whose::Person, level);
            for _ in 0..4 {
                wave.advance(0.016);
            }
        }
    }

    #[test]
    fn a_voice_is_seen_in_its_rhythm_and_then_gone() {
        let mut wave = Wave::new();
        assert!(!wave.moves());
        for _ in 0..3 {
            heard(&mut wave, 0.5, 0.35);
            heard(&mut wave, 0.0, 0.35);
        }
        assert!(wave.shown() > 0.9);
        let bars: Vec<f32> = wave.past.iter().take(40).copied().collect();
        let tops = bars
            .windows(3)
            .filter(|w| w[1] > 0.4 && w[1] >= w[0] && w[1] > w[2]);
        assert!((2..=4).contains(&tops.count()), "{bars:?}");
        heard(&mut wave, 0.0, 3.0);
        assert!(!wave.moves() && wave.shown() == 0.0);
    }

    #[test]
    fn a_noisy_room_is_not_a_voice() {
        let mut wave = Wave::new();
        heard(&mut wave, 0.12, 20.0);
        assert!(!wave.moves());
        heard(&mut wave, 0.5, 0.3);
        assert!(wave.moves() && wave.person() > 0.3);
    }

    #[test]
    fn his_voice_takes_the_place_of_the_other() {
        let mut wave = Wave::new();
        heard(&mut wave, 0.6, 1.0);
        wave.hear(Whose::Jarvis, 0.5);
        assert!(wave.past.iter().all(|bar| *bar == 0.0) && wave.person() == 0.0);
        wave.hear(Whose::Person, 0.0); // the microphone goes on beside it
        assert_eq!(wave.level, 0.5);
        wave.end();
        for _ in 0..100 {
            wave.advance(0.016);
        }
        assert!(!wave.moves());
    }
}
