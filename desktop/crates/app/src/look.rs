//! How the person wants the windows to look: theme, accent, size. The core
//! stores it; a copy here lets the first window open in the right look before
//! the core has answered.

use std::cell::Cell;
use std::path::PathBuf;
use std::{fs, io};

use gpui_kit::{Hsla, Pixels, Window, WindowAppearance, px, rgb};
use jarvis_protocol::{Accent, Corners, Look as Told, Surface, Theme, Tint};

use crate::{places, platform};

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Look {
    theme: Theme,
    accent: Accent,
    scale: f32,
    /// Into the orb when it has not been used for a while.
    pub folds: bool,
    surface: Surface,
    /// Of the glass, 1 is solid.
    density: f32,
    corners: Corners,
    tint: Tint,
}

impl Look {
    /// Nothing may be hard to see.
    pub fn sharp(&self) -> bool {
        self.theme == Theme::Contrast
    }

    /// What lies behind a window shows through it, blurred by the system.
    pub fn glass(&self) -> bool {
        self.surface == Surface::Glass && !self.sharp() && platform::has_glass()
    }

    /// Of a card. The system cuts the corners of glass and knows three sizes.
    pub fn corner(&self) -> Pixels {
        match (self.glass(), self.corners) {
            (_, Corners::Square) => px(0.0),
            (true, Corners::Round) => px(8.0),
            (true, Corners::Soft) => px(4.0),
            (false, Corners::Round) => dp(18.0),
            (false, Corners::Soft) => dp(9.0),
        }
    }

    pub fn corners(&self) -> Corners {
        self.corners
    }
}

const FIRST: Look = Look {
    theme: Theme::System,
    accent: Accent::Cyan,
    scale: 1.0,
    folds: false,
    surface: Surface::Glass,
    density: 0.72,
    corners: Corners::Round,
    tint: Tint::Neutral,
};

const SURFACES: [(&str, Surface); 2] = [("glass", Surface::Glass), ("solid", Surface::Solid)];
const CORNERS: [(&str, Corners); 3] = [
    ("round", Corners::Round),
    ("soft", Corners::Soft),
    ("square", Corners::Square),
];
const TINTS: [(&str, Tint); 4] = [
    ("neutral", Tint::Neutral),
    ("accent", Tint::Accent),
    ("warm", Tint::Warm),
    ("cool", Tint::Cool),
];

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
    /// What a card is filled with: the surface, or glass of its colour.
    pub card: Hsla,
    /// The line around a card.
    pub edge: Hsla,
    pub ink: Hsla,
    pub soft: Hsla,
    pub rule: Hsla,
    pub live: Hsla,
    pub warn: Hsla,
    pub bad: Hsla,
}

fn mix(base: Hsla, other: Hsla, share: f32) -> Hsla {
    base.blend(other.opacity(share))
}

/// A little of one colour in another.
fn mixed(base: u32, other: u32, share: f32) -> u32 {
    let part = |shift: u32| {
        let (base, other) = (
            (base >> shift & 0xff) as f32,
            (other >> shift & 0xff) as f32,
        );
        ((base + (other - base) * share).round() as u32) << shift
    };
    part(16) | part(8) | part(0)
}

fn palette(theme: Theme, dark: bool, accent: Accent, tint: Tint) -> [u32; 7] {
    let mut colors = plain(theme, dark, accent);
    if theme != Theme::Contrast {
        let color = match tint {
            Tint::Neutral => return colors,
            Tint::Accent => colors[4],
            Tint::Warm => 0xd98a3a,
            Tint::Cool => 0x3a7ad9,
        };
        let share = if dark { 0.07 } else { 0.03 };
        colors[0] = mixed(colors[0], color, share);
        colors[3] = mixed(colors[3], color, share * 2.0);
    }
    colors
}

fn plain(theme: Theme, dark: bool, accent: Accent) -> [u32; 7] {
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
        let [surface, ink, soft, rule, live, warn, bad]: [Hsla; 7] =
            palette(look.theme, is_dark(window), look.accent, look.tint).map(|hex| rgb(hex).into());
        let glass = look.glass();
        // The light glass of the system lets more of a dark window through.
        let filled = if is_dark(window) {
            look.density
        } else {
            look.density + (1.0 - look.density) * 0.35
        };
        // What shines through takes some contrast away.
        let soft = if glass { mix(soft, ink, 0.4) } else { soft };
        Colors {
            surface,
            card: surface.opacity(if glass { filled } else { 1.0 }),
            edge: if glass { ink.opacity(0.16) } else { rule },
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
        surface: told.surface,
        density: told.density.clamp(30, 100) as f32 / 100.0,
        corners: told.corners,
        tint: told.tint,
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
    let surface = SURFACES.iter().find(|one| one.1 == look.surface);
    let corners = CORNERS.iter().find(|one| one.1 == look.corners);
    let tint = TINTS.iter().find(|one| one.1 == look.tint);
    format!(
        "{} {} {} {} {} {} {} {}\n",
        theme.map_or("system", |one| one.0),
        accent.map_or("cyan", |one| one.0),
        (look.scale * 100.0).round() as i64,
        look.folds,
        surface.map_or("glass", |one| one.0),
        (look.density * 100.0).round() as i64,
        corners.map_or("round", |one| one.0),
        tint.map_or("neutral", |one| one.0),
    )
}

/// Nothing at all when any part of it is damaged.
fn read(text: &str) -> Option<Look> {
    let mut parts = text.split_whitespace();
    let (theme, accent) = (parts.next()?, parts.next()?);
    let mut look = Look {
        theme: THEMES.iter().find(|one| one.0 == theme)?.1,
        accent: ACCENTS.iter().find(|one| one.0 == accent)?.1,
        scale: size(parts.next()?.parse().ok()?),
        folds: parts.next()?.parse().ok()?,
        ..FIRST
    };
    // An older file ends here.
    let Some(surface) = parts.next() else {
        return Some(look);
    };
    look.surface = SURFACES.iter().find(|one| one.0 == surface)?.1;
    look.density = (parts.next()?.parse::<i64>().ok()?).clamp(30, 100) as f32 / 100.0;
    let (corners, tint) = (parts.next()?, parts.next()?);
    look.corners = CORNERS.iter().find(|one| one.0 == corners)?.1;
    look.tint = TINTS.iter().find(|one| one.0 == tint)?.1;
    Some(look)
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
            surface: Surface::Solid,
            density: 60,
            corners: Corners::Round,
            tint: Tint::Neutral,
            offers: true,
            sounds: true,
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
                    for (shade, tint) in TINTS {
                        let [surface, texts @ ..] = palette(theme, dark, accent, tint);
                        for (i, text) in texts.into_iter().enumerate() {
                            // The third is only a dividing line.
                            let enough = if i == 2 { 1.2 } else { 4.5 };
                            let has = contrast(text, surface);
                            assert!(has >= enough, "{name} {dark} {color} {shade} {i}: {has}");
                        }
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
                    surface: Surface::Solid,
                    density: 0.4,
                    corners: Corners::Soft,
                    tint: Tint::Warm,
                };
                assert_eq!(read(&write(&look)), Some(look));
            }
        }
        for bad in ["", "dark", "dark mauve 100 true", "dark pink big true"] {
            assert_eq!(read(bad), None);
        }
        // As a version without glass wrote it.
        assert!(read("dark pink 100 true").is_some());
        let huge = read("dark pink 90000 false").unwrap();
        assert_eq!(huge.scale, 2.0);
    }
}
