//! What JARVIS sounds like: glass, struck softly. Everything is computed here, so
//! there is no recording of anybody.
//!
//! There is one short melody. The steps of the setup play it note by note, the
//! greeting is made of it, and it is heard whole when all is done.

use std::cell::Cell;
use std::f32::consts::TAU;
use std::sync::OnceLock;

use crate::glass::between;
use crate::intro::when;

const RATE: usize = 44_100;
/// The loudest moment. The sounds stand beside the work, never above it, and
/// what is heard at every step is the softest.
fn loudest(sound: Sound) -> f32 {
    match sound {
        Sound::Step(_) => 0.12,
        Sound::Wrong | Sound::Landing => 0.17,
        Sound::Good => 0.2,
        Sound::Ready | Sound::Greeting => 0.26,
    }
}
/// The melody: D, A, D, F sharp, A, and up to E.
const MELODY: [f32; 6] = [587.33, 880.0, 1174.66, 1479.98, 1760.0, 1318.51];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Sound {
    /// The next note, for the step with this number.
    Step(usize),
    Good,
    Wrong,
    Ready,
    /// All of the first minute, to its pictures.
    Greeting,
    /// The orb is back at its place.
    Landing,
}

const COUNT: usize = MELODY.len() + 5;

thread_local! {
    static ON: Cell<bool> = const { Cell::new(true) };
}

/// The person decides in the settings.
pub fn allow(on: bool) {
    if !on && ON.get() {
        stop();
    }
    ON.set(on);
}

pub fn play(sound: Sound) {
    // A test must not be heard.
    if ON.get() && !cfg!(test) {
        std::thread::spawn(move || start(file(sound)));
    }
}

/// Computes it now, so that it begins at once later.
pub fn prepare(sound: Sound) {
    if ON.get() && !cfg!(test) {
        std::thread::spawn(move || file(sound));
    }
}

fn file(sound: Sound) -> &'static [u8] {
    static FILES: [OnceLock<Vec<u8>>; COUNT] = [const { OnceLock::new() }; COUNT];
    let place = match sound {
        Sound::Step(number) => number % MELODY.len(),
        Sound::Good => MELODY.len(),
        Sound::Wrong => MELODY.len() + 1,
        Sound::Ready => MELODY.len() + 2,
        Sound::Greeting => MELODY.len() + 3,
        Sound::Landing => MELODY.len() + 4,
    };
    FILES[place].get_or_init(|| wave(&Score::of(sound).finish(loudest(sound))))
}

/// Left and right.
type Pair = [f32; 2];

struct Score {
    both: Vec<Pair>,
}

/// The same disorder every time.
struct Noise(u32);

impl Noise {
    fn next(&mut self) -> f32 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 17;
        self.0 ^= self.0 << 5;
        self.0 as f32 / u32::MAX as f32 * 2.0 - 1.0
    }
}

impl Score {
    fn new(seconds: f32) -> Score {
        Score {
            both: vec![[0.0; 2]; (seconds * RATE as f32) as usize],
        }
    }

    fn of(sound: Sound) -> Score {
        match sound {
            Sound::Step(number) => {
                let mut score = Score::new(0.9);
                score.glass(0.0, MELODY[number % MELODY.len()], 0.5, 0.0);
                score
            }
            Sound::Good => {
                let mut score = Score::new(1.4);
                score.glass(0.0, MELODY[1], 0.5, -0.2);
                score.glass(0.11, MELODY[3], 0.6, 0.2);
                score
            }
            // Lower and falling, and as soft as the others.
            Sound::Wrong => {
                let mut score = Score::new(1.1);
                score.glass(0.0, 440.0, 0.5, 0.0);
                score.glass(0.15, 349.23, 0.5, 0.0);
                score
            }
            Sound::Ready => {
                let mut score = Score::new(3.2);
                score.melody(0.0, 0.13, 0.6);
                for note in [293.66, 440.0, 587.33] {
                    score.breath(0.5, 2.6, note, 0.1);
                }
                score
            }
            Sound::Greeting => Score::greeting(),
            Sound::Landing => {
                let mut score = Score::new(1.2);
                score.glass(0.0, MELODY[0], 0.5, 0.0);
                score.glass(0.09, MELODY[1], 0.45, 0.0);
                score
            }
        }
    }

    fn greeting() -> Score {
        let mut score = Score::new(when::END + 1.4);
        // The dark comes, and light gathers in it.
        score.breath(0.1, when::WAKES + 1.2, 146.83, 0.22);
        score.breath(0.5, when::WAKES + 0.8, 220.0, 0.16);
        score.wind(when::DARK, when::WAKES, [500.0, 2600.0], 0.16);
        for i in 0..14 {
            let part = i as f32 / 14.0;
            let at = when::DARK + (when::BORN + 0.7 - when::DARK) * part;
            let note = MELODY[(i * 5 + 2) % 5] * 2.0;
            score.glass(
                at,
                note,
                0.05 + part * 0.07,
                ((i * 7) % 5) as f32 / 2.5 - 0.8,
            );
        }
        // It wakes up, looks to the left and to the right, and sees somebody.
        score.glass(when::WAKES, MELODY[0], 0.6, 0.0);
        score.glass(when::LEFT, MELODY[1], 0.35, -0.8);
        score.glass(when::RIGHT, MELODY[1], 0.35, 0.8);
        score.glass(when::SEES, MELODY[2], 0.4, 0.0);
        // It smiles: the whole melody, with confetti.
        score.melody(when::SMILES, 0.12, 0.6);
        for note in [293.66, 440.0, 587.33, 739.99] {
            score.breath(when::SMILES + 0.2, 3.4, note, 0.08);
        }
        for i in 0..16 {
            let at = when::SMILES + 0.5 + i as f32 * 0.075;
            let note = MELODY[(i * 3) % 5] * 2.0;
            score.glass(
                at,
                note,
                0.05 * (1.0 - i as f32 / 20.0),
                ((i * 3) % 7) as f32 / 3.5 - 0.9,
            );
        }
        // Home.
        score.wind(when::FLIES, when::LANDS + 0.25, [2400.0, 400.0], 0.3);
        score.glass(when::LANDS, MELODY[0], 0.45, 0.0);
        score.glass(when::LANDS + 0.09, MELODY[1], 0.4, 0.0);
        score
    }

    fn melody(&mut self, at: f32, apart: f32, loud: f32) {
        for (i, note) in MELODY[..5].iter().enumerate() {
            let side = (i as f32 - 2.0) * 0.25;
            let loud = loud * (0.8 + i as f32 * 0.05);
            self.glass(at + i as f32 * apart, *note, loud, side);
        }
    }

    fn add(&mut self, at: usize, value: f32, side: f32) {
        if let Some([left, right]) = self.both.get_mut(at) {
            // The ear hears both; the nearer one more.
            *left += value * (0.5 - side * 0.35);
            *right += value * (0.5 + side * 0.35);
        }
    }

    /// A struck glass: few tones that do not quite fit, the high ones gone first.
    fn glass(&mut self, at: f32, note: f32, loud: f32, side: f32) {
        const TONES: [(f32, f32, f32); 4] = [
            (1.0, 1.0, 0.42),
            (2.0, 0.22, 0.26),
            (2.76, 0.2, 0.16),
            (5.4, 0.08, 0.06),
        ];
        let begin = (at * RATE as f32) as usize;
        for (times, share, lasts) in TONES {
            // Higher glasses ring for a shorter time.
            let lasts = lasts * (900.0 / note).clamp(0.45, 1.5);
            let mut turn = 0.0f32;
            for i in 0..(lasts * 7.0 * RATE as f32) as usize {
                let time = i as f32 / RATE as f32;
                // It falls in like a drop: a little too low at first.
                let bend = 1.0 - 0.06 * (-time * 90.0).exp();
                turn = (turn + note * times * bend / RATE as f32).fract();
                let rise = (time / 0.004).min(1.0);
                let value = (turn * TAU).sin() * share * rise * (-time / lasts).exp();
                self.add(begin + i, value * loud, side);
            }
        }
    }

    /// A soft tone that comes and goes.
    fn breath(&mut self, at: f32, lasts: f32, note: f32, loud: f32) {
        let (begin, count) = ((at * RATE as f32) as usize, (lasts * RATE as f32) as usize);
        for i in 0..count {
            let (time, done) = (i as f32 / RATE as f32, i as f32 / count as f32);
            let there = between(0.0, 0.45, done) * (1.0 - between(0.55, 1.0, done));
            for (near, side) in [(0.9985, -0.7), (1.0015, 0.7)] {
                let value = (time * note * near * TAU).sin();
                self.add(begin + i, value * there * loud, side);
            }
        }
    }

    /// Air: disorder of which only a band is left, moving from one tone to another.
    fn wind(&mut self, from: f32, to: f32, [first, last]: Pair, loud: f32) {
        let begin = (from * RATE as f32) as usize;
        let count = ((to - from) * RATE as f32) as usize;
        for (side, seed) in [(-0.9, 0x9e37_79b9), (0.9, 0x7f4a_7c15)] {
            let mut noise = Noise(seed);
            let (mut low, mut band) = (0.0f32, 0.0f32);
            for i in 0..count {
                let done = i as f32 / count as f32;
                let tone = first * (last / first).powf(done);
                let f = 2.0 * (std::f32::consts::PI * tone / RATE as f32).sin();
                low += f * band;
                let high = noise.next() - low - 0.7 * band;
                band += f * high;
                let there = between(0.0, 0.6, done) * (1.0 - between(0.7, 1.0, done));
                self.add(begin + i, band * there * loud, side);
            }
        }
    }

    /// A room around it, an end without a click, and always the same loudness.
    fn finish(mut self, loudest: f32) -> Vec<Pair> {
        let dry = self.both.clone();
        for side in 0..2 {
            for (i, delay) in [1557, 1617, 1491, 1422].into_iter().enumerate() {
                let delay = delay + side * 23 + i;
                let mut line = vec![0.0f32; delay];
                let mut dull = 0.0;
                for (n, one) in dry.iter().enumerate() {
                    let back = line[n % delay];
                    dull += (back - dull) * 0.55;
                    line[n % delay] = one[side] + dull * 0.8;
                    self.both[n][side] += back * 0.07;
                }
            }
        }
        let tail = RATE / 5;
        for (i, one) in self.both.iter_mut().rev().take(tail).enumerate() {
            let left = i as f32 / tail as f32;
            one.iter_mut().for_each(|value| *value *= left);
        }
        let most = self
            .both
            .iter()
            .flatten()
            .fold(0.0f32, |most, v| most.max(v.abs()));
        let scale = if most > 0.0 { loudest / most } else { 0.0 };
        for one in &mut self.both {
            one.iter_mut().for_each(|value| *value *= scale);
        }
        self.both
    }
}

/// As a file in the memory, which is what the system plays.
fn wave(both: &[Pair]) -> Vec<u8> {
    let length = (both.len() * 4) as u32;
    let mut out = Vec::with_capacity(44 + length as usize);
    out.extend(b"RIFF");
    out.extend((36 + length).to_le_bytes());
    out.extend(b"WAVEfmt ");
    out.extend(16u32.to_le_bytes());
    out.extend(1u16.to_le_bytes());
    out.extend(2u16.to_le_bytes());
    out.extend((RATE as u32).to_le_bytes());
    out.extend((RATE as u32 * 4).to_le_bytes());
    out.extend(4u16.to_le_bytes());
    out.extend(16u16.to_le_bytes());
    out.extend(b"data");
    out.extend(length.to_le_bytes());
    for value in both.iter().flatten() {
        out.extend(((value.clamp(-1.0, 1.0) * 32767.0) as i16).to_le_bytes());
    }
    out
}

#[cfg(windows)]
fn start(file: &'static [u8]) {
    use windows_sys::Win32::Media::Audio::{PlaySoundW, SND_ASYNC, SND_MEMORY, SND_NODEFAULT};
    // SAFETY: with SND_MEMORY it is the address of a whole file in the memory,
    // and this one is never given back, so it is there as long as it is played.
    unsafe {
        PlaySoundW(
            file.as_ptr().cast(),
            std::ptr::null_mut(),
            SND_MEMORY | SND_ASYNC | SND_NODEFAULT,
        );
    }
}

/// The other systems have no player without one more library; they stay silent.
#[cfg(not(windows))]
fn start(_file: &'static [u8]) {}

pub fn stop() {
    #[cfg(windows)]
    if !cfg!(test) {
        use windows_sys::Win32::Media::Audio::PlaySoundW;
        // SAFETY: no sound at all is the documented way to end the current one.
        unsafe {
            PlaySoundW(std::ptr::null(), std::ptr::null_mut(), 0);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn all() -> Vec<Sound> {
        let steps = (0..MELODY.len()).map(Sound::Step);
        steps
            .chain([
                Sound::Good,
                Sound::Wrong,
                Sound::Ready,
                Sound::Greeting,
                Sound::Landing,
            ])
            .collect()
    }

    #[test]
    fn every_sound_is_soft_and_has_no_click() {
        for sound in all() {
            let both = Score::of(sound).finish(loudest(sound));
            let most = both.iter().flatten().fold(0.0f32, |m, v| m.max(v.abs()));
            assert!((most - loudest(sound)).abs() < 0.001, "{sound:?}: {most}");
            let edge = |at: usize| both[at][0].abs().max(both[at][1].abs());
            assert!(edge(0) < 0.01 && edge(both.len() - 1) < 0.001, "{sound:?}");
            let jump = both
                .windows(2)
                .fold(0.0f32, |m, two| m.max((two[1][0] - two[0][0]).abs()));
            assert!(jump < 0.12, "{sound:?} clicks: {jump}");
            let short = both.len() < RATE * 7 / 2 || sound == Sound::Greeting;
            assert!(short, "{sound:?}");
        }
    }

    #[test]
    fn the_greeting_looks_to_both_sides() {
        let both = Score::of(Sound::Greeting).finish(0.26);
        let heard = |from: f32, side: usize| -> f32 {
            let begin = (from * RATE as f32) as usize;
            both[begin..begin + RATE / 8]
                .iter()
                .map(|one| one[side].abs())
                .sum()
        };
        assert!(heard(when::LEFT, 0) > heard(when::LEFT, 1) * 1.3);
        assert!(heard(when::RIGHT, 1) > heard(when::RIGHT, 0) * 1.1);
    }

    #[test]
    fn the_file_is_what_the_system_expects() {
        let file = wave(&[[0.0, 1.0], [-1.0, 0.0]]);
        assert_eq!(&file[..4], b"RIFF");
        assert_eq!(file.len(), 44 + 8);
        assert_eq!(&file[44..], [0, 0, 255, 127, 1, 128, 0, 0]);
    }

    /// To listen to them: JARVIS_SOUNDS=folder cargo test -- --ignored sounds
    #[test]
    #[ignore = "writes files"]
    fn write_the_sounds() {
        let folder = std::path::PathBuf::from(std::env::var_os("JARVIS_SOUNDS").unwrap());
        for sound in all() {
            let start = std::time::Instant::now();
            let file = wave(&Score::of(sound).finish(loudest(sound)));
            println!("{sound:?}: {:?}", start.elapsed());
            let name = format!("{sound:?}.wav").replace(['(', ')'], "");
            std::fs::write(folder.join(name), file).unwrap();
        }
    }
}
