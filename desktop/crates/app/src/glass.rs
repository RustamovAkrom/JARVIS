//! Coloured glass, painted point by point: the toolkit has no way to run a
//! program of ours on the graphics card, only to show a picture. So the shapes
//! are kept cheap, and what is all alike is not worked out point by point.

use std::f32::consts::TAU;
use std::sync::{Arc, OnceLock};

use gpui_kit::RenderImage;
use image::{Frame, RgbaImage};

pub type Color = [f32; 3];

const WAVE_STEPS: usize = 1024;
const LIGHT_STEPS: usize = 512;
const BRIGHTEST: f32 = 4.0;

struct Tables {
    /// One turn of the colours that a thin film shows.
    film: Vec<Color>,
    /// From light to a number for the screen, soft at the bright end.
    screen: Vec<u8>,
}

fn tables() -> &'static Tables {
    static TABLES: OnceLock<Tables> = OnceLock::new();
    TABLES.get_or_init(|| Tables {
        film: (0..WAVE_STEPS)
            .map(|i| {
                let turn = i as f32 / WAVE_STEPS as f32;
                [0.52, 0.38, 0.2].map(|shift| {
                    let one = 0.5 + 0.5 * (TAU * (turn + shift)).cos();
                    one * one
                })
            })
            .collect(),
        screen: (0..LIGHT_STEPS)
            .map(|i| {
                let light = i as f32 / LIGHT_STEPS as f32 * BRIGHTEST;
                (255.0 * (1.0 - (-1.35 * light).exp())).round() as u8
            })
            .collect(),
    })
}

/// The colour of a film at this place of its turn.
pub fn film(turn: f32) -> Color {
    let turn = turn - turn.floor();
    tables().film[((turn * WAVE_STEPS as f32) as usize).min(WAVE_STEPS - 1)]
}

pub fn between(from: f32, to: f32, x: f32) -> f32 {
    let x = ((x - from) / (to - from)).clamp(0.0, 1.0);
    x * x * (3.0 - 2.0 * x)
}

pub fn mix(from: Color, to: Color, share: f32) -> Color {
    [0, 1, 2].map(|i| from[i] + (to[i] - from[i]) * share)
}

fn tone(light: f32) -> u8 {
    let step = light.max(0.0) * (LIGHT_STEPS as f32 / BRIGHTEST);
    tables().screen[(step as usize).min(LIGHT_STEPS - 1)]
}

/// What the screen shows of this light, from 0 to 1.
pub fn seen(light: Color) -> Color {
    light.map(|part| f32::from(tone(part)) / 255.0)
}

/// A picture in the making. Everything is clear at first.
pub struct Canvas {
    pub width: usize,
    pub height: usize,
    points: Vec<u8>,
}

impl Canvas {
    pub fn new(width: usize, height: usize) -> Canvas {
        let points = vec![0; width * height * 4];
        Canvas {
            width,
            height,
            points,
        }
    }

    pub fn put(&mut self, x: usize, y: usize, light: Color, cover: f32) {
        self.keep(x, y, light.map(tone), cover);
    }

    /// The colour as it is on the screen, from 0 to 1.
    pub fn put_seen(&mut self, x: usize, y: usize, color: Color, cover: f32) {
        self.keep(x, y, color.map(|part| (part * 255.0) as u8), cover);
    }

    /// Lays a colour of the screen over what is there already.
    pub fn lay(&mut self, x: usize, y: usize, color: Color, cover: f32) {
        let at = (y * self.width + x) * 4;
        let below = f32::from(self.points[at + 3]) / 255.0;
        let all = cover + below * (1.0 - cover);
        if all <= 0.001 {
            return;
        }
        let was = [2, 1, 0].map(|i| f32::from(self.points[at + i]) / 255.0);
        self.put_seen(x, y, mix(was, color, cover / all), all);
    }

    fn keep(&mut self, x: usize, y: usize, [red, green, blue]: [u8; 3], cover: f32) {
        let at = (y * self.width + x) * 4;
        // The toolkit wants blue first.
        let cover = (cover.clamp(0.0, 1.0) * 255.0).round() as u8;
        self.points[at..at + 4].copy_from_slice(&[blue, green, red, cover]);
    }

    #[cfg(test)]
    pub fn seen(&self, x: usize, y: usize) -> [u8; 3] {
        let at = (y * self.width + x) * 4;
        [2, 1, 0].map(|i| self.points[at + i])
    }

    #[cfg(test)]
    pub fn cover(&self, x: usize, y: usize) -> u8 {
        self.points[(y * self.width + x) * 4 + 3]
    }

    pub fn finish(self) -> Arc<RenderImage> {
        let picture = RgbaImage::from_raw(self.width as u32, self.height as u32, self.points)
            .expect("there are four numbers for every point");
        Arc::new(RenderImage::new(vec![Frame::new(picture)]))
    }
}
