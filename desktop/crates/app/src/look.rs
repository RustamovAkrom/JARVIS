//! How the person wants the windows to look: theme, accent, size. The core
//! stores it; a copy here lets the first window open in the right look before
//! the core has answered.

use std::cell::Cell;
use std::path::PathBuf;
use std::{fs, io};

use gpui_kit::{Hsla, Pixels, Window, WindowAppearance, px, rgb};
use jarvis_protocol::{Accent, Look as Told, Theme};

use crate::places;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Look {
    theme: Theme,
    accent: Accent,
    scale: f32,
    /// Into the orb when it has not been used for a while.
    pub folds: bool,
}

impl Look {
    /// Nothing may be hard to see.
    pub fn sharp(&self) -> bool {
        self.theme == Theme::Contrast
    }
}

const FIRST: Look = Look {
    theme: Theme::System,
    accent: Accent::Cyan,
    scale: 1.0,
    folds: false,
};

const THEMES: [(&str, Theme); 4] = [
    ("system", Theme::System),
    ("light", Theme::Light),
    ("dark", Theme::Dark),
    ("contrast", Theme::Contrast),
];

/// Each with its colour on a dark and on a light surface.
const ACCENTS: [(&str, Accent, u32, u32); 6] = [
    ("cyan", Accent::Cyan, 0x3fd0ec, 0x006d85),
    ("blue", Accent::Blue, 0x7db2ff, 0x1f5fbf),
    ("violet", Accent::Violet, 0xb9a2ff, 0x6b45c6),
    ("green", Accent::Green, 0x5fd38d, 0x1a7340),
    ("orange", Accent::Orange, 0xffab5e, 0x9a4f00),
    ("pink", Accent::Pink, 0xff96bd, 0xad2a62),
];

thread_local! {
    static LOOK: Cell<Look> = const { Cell::new(FIRST) };
}

/// Neutral surfaces and one colour, which means JARVIS. From the prototype.
#[derive(Debug, Clone, Copy)]
pub struct Colors {
    pub surface: Hsla,
    pub ink: Hsla,
    pub soft: Hsla,
    pub rule: Hsla,
    pub live: Hsla,
    pub warn: Hsla,
    pub bad: Hsla,
}

fn palette(theme: Theme, dark: bool, accent: Accent) -> [u32; 7] {
    let (_, _, on_dark, on_light) = ACCENTS
        .into_iter()
        .find(|one| one.1 == accent)
        .expect("every accent has its colours");
    match (theme, dark) {
        (Theme::Contrast, _) => [
            0x000000, 0xffffff, 0xd8d8d8, 0x8a8a8a, on_dark, 0xffc83d, 0xff9a91,
        ],
        (_, true) => [
            0x1b1b1a, 0xefefec, 0xa5a5a0, 0x333331, on_dark, 0xf0b429, 0xff8a80,
        ],
        (_, false) => [
            0xffffff, 0x1a1a19, 0x5d5d59, 0xe2e2df, on_light, 0xa86200, 0xb3261e,
        ],
    }
}

impl Colors {
    pub fn of(window: &Window) -> Colors {
        let look = LOOK.get();
        let [surface, ink, soft, rule, live, warn, bad] =
            palette(look.theme, is_dark(window), look.accent).map(|hex| rgb(hex).into());
        Colors {
            surface,
            ink,
            soft,
            rule,
            live,
            warn,
            bad,
        }
    }
}

pub fn is_dark(window: &Window) -> bool {
    match LOOK.get().theme {
        Theme::Dark | Theme::Contrast => true,
        Theme::Light => false,
        Theme::System => matches!(
            window.appearance(),
            WindowAppearance::Dark | WindowAppearance::VibrantDark
        ),
    }
}

/// The colour of an accent by its name.
pub fn swatch(name: &str, window: &Window) -> Option<Hsla> {
    let (_, _, dark, light) = ACCENTS.into_iter().find(|one| one.0 == name)?;
    Some(rgb(if is_dark(window) { dark } else { light }).into())
}

pub fn now() -> Look {
    LOOK.get()
}

pub fn scale() -> f32 {
    LOOK.get().scale
}

/// A length in the size that the person chose. Every size of a window goes
/// through here; the scaling of the screen comes on top by itself.
pub fn dp(length: f32) -> Pixels {
    px(length * scale())
}

/// Takes over what the core told. False when it was so already.
pub fn learn(told: &Told) -> bool {
    let look = Look {
        theme: told.theme,
        accent: told.accent,
        scale: size(told.scale),
        folds: told.folds,
    };
    let new = LOOK.replace(look) != look;
    if new && let Err(error) = keep(&look) {
        // Not worth interrupting anyone for: the core tells it again.
        eprintln!("window look: {error}");
    }
    new
}

fn size(percent: i64) -> f32 {
    percent.clamp(80, 200) as f32 / 100.0
}

fn file() -> Option<PathBuf> {
    // A test must not change the look of the person's windows.
    if cfg!(test) {
        return None;
    }
    places::folder().map(|folder| folder.join("window-look.txt"))
}

/// Before the first window opens.
pub fn load() {
    let text = file().and_then(|file| fs::read_to_string(file).ok());
    if let Some(look) = text.and_then(|text| read(&text)) {
        LOOK.set(look);
    }
}

fn keep(look: &Look) -> io::Result<()> {
    let Some(file) = file() else { return Ok(()) };
    if let Some(folder) = file.parent() {
        fs::create_dir_all(folder)?;
    }
    fs::write(file, write(look))
}

fn write(look: &Look) -> String {
    let theme = THEMES.iter().find(|one| one.1 == look.theme);
    let accent = ACCENTS.iter().find(|one| one.1 == look.accent);
    format!(
        "{} {} {} {}\n",
        theme.map_or("system", |one| one.0),
        accent.map_or("cyan", |one| one.0),
        (look.scale * 100.0).round() as i64,
        look.folds
    )
}

/// Nothing at all when any part of it is damaged.
fn read(text: &str) -> Option<Look> {
    let mut parts = text.split_whitespace();
    let (theme, accent) = (parts.next()?, parts.next()?);
    Some(Look {
        theme: THEMES.iter().find(|one| one.0 == theme)?.1,
        accent: ACCENTS.iter().find(|one| one.0 == accent)?.1,
        scale: size(parts.next()?.parse().ok()?),
        folds: parts.next()?.parse().ok()?,
    })
}

#[cfg(test)]
pub mod tests {
    use super::*;

    pub fn plain() -> Told {
        Told {
            theme: Theme::System,
            accent: Accent::Cyan,
            scale: 100,
            folds: false,
        }
    }

    fn light(hex: u32) -> f32 {
        let part = |shift: u32| {
            let value = (hex >> shift & 0xff) as f32 / 255.0;
            if value <= 0.04045 {
                value / 12.92
            } else {
                ((value + 0.055) / 1.055).powf(2.4)
            }
        };
        0.2126 * part(16) + 0.7152 * part(8) + 0.0722 * part(0)
    }

    fn contrast(one: u32, other: u32) -> f32 {
        let (one, other) = (light(one), light(other));
        (one.max(other) + 0.05) / (one.min(other) + 0.05)
    }

    #[test]
    fn every_text_can_be_read_in_every_look() {
        for (name, theme) in THEMES {
            for (color, accent, ..) in ACCENTS {
                for dark in [true, false] {
                    let [surface, texts @ ..] = palette(theme, dark, accent);
                    for (i, text) in texts.into_iter().enumerate() {
                        // The third is only a dividing line.
                        let enough = if i == 2 { 1.2 } else { 4.5 };
                        let has = contrast(text, surface);
                        assert!(has >= enough, "{name} {dark} {color} {i}: {has}");
                    }
                }
            }
        }
    }

    #[test]
    fn a_look_is_kept_and_a_damaged_one_is_ignored() {
        for (_, theme) in THEMES {
            for (_, accent, ..) in ACCENTS {
                let look = Look {
                    theme,
                    accent,
                    scale: 1.15,
                    folds: true,
                };
                assert_eq!(read(&write(&look)), Some(look));
            }
        }
        for bad in ["", "dark", "dark mauve 100 true", "dark pink big true"] {
            assert_eq!(read(bad), None);
        }
        let huge = read("dark pink 90000 false").unwrap();
        assert_eq!(huge.scale, 2.0);
    }
}
