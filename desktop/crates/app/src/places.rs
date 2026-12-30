//! Where the person put the windows, how large, and whether above others.
//! Nothing of what is in them.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::{env, fs, io};

use crate::arrange::Area;

/// Screen pixels: the middle of the upper edge of the assistant, the upper
/// left corner of every other window.
pub type Spot = (i32, i32);

/// The name of the assistant's own place. "assistant" was the middle of its
/// lower edge in versions before 2.1.
pub const ASSISTANT: &str = "panel";

/// One small file: a pair of numbers and a name in every line.
#[derive(Debug, Default)]
struct Notes {
    file: Option<PathBuf>,
    pairs: BTreeMap<String, (i32, i32)>,
}

impl Notes {
    /// A file that is missing or damaged is the same as none.
    fn load(file: Option<PathBuf>) -> Notes {
        let text = file.as_ref().and_then(|file| fs::read_to_string(file).ok());
        let pairs = text
            .iter()
            .flat_map(|text| text.lines())
            .filter_map(|line| {
                let mut parts = line.splitn(3, ' ');
                let x = parts.next()?.parse().ok()?;
                let y = parts.next()?.parse().ok()?;
                Some((parts.next()?.to_owned(), (x, y)))
            });
        Notes {
            pairs: pairs.collect(),
            file,
        }
    }

    fn put(&mut self, name: &str, pair: Option<(i32, i32)>) {
        if name.is_empty() || name.contains(['\n', '\r']) {
            return;
        }
        let before = match pair {
            Some(pair) => self.pairs.insert(name.to_owned(), pair),
            None => self.pairs.remove(name),
        };
        if before == pair {
            return;
        }
        // Not worth interrupting anyone for: the window merely opens elsewhere.
        if let Err(error) = self.save() {
            eprintln!("window places: {error}");
        }
    }

    fn save(&self) -> io::Result<()> {
        let Some(file) = &self.file else {
            return Ok(());
        };
        if let Some(folder) = file.parent() {
            fs::create_dir_all(folder)?;
        }
        let lines = self
            .pairs
            .iter()
            .map(|(name, (x, y))| format!("{x} {y} {name}\n"));
        fs::write(file, lines.collect::<String>())
    }
}

#[derive(Debug, Default)]
pub struct Places {
    spots: Notes,
    /// Of the card, in the units of `look::dp`; height 0 follows the content.
    sizes: Notes,
    /// 1 0 for a window that stays above others, 0 0 for one that does not.
    pins: Notes,
    /// The windows that are on the screen now.
    standing: BTreeMap<u32, Area>,
    last: u32,
    orb: Option<(u32, [f32; 2], f32)>,
}

impl Places {
    pub fn load() -> Places {
        Places::of(folder())
    }

    pub fn of(folder: Option<PathBuf>) -> Places {
        let notes = |name| Notes::load(folder.as_ref().map(|folder| folder.join(name)));
        Places {
            spots: notes("window-places.txt"),
            sizes: notes("window-sizes.txt"),
            pins: notes("window-pins.txt"),
            ..Default::default()
        }
    }

    pub fn spot(&self, name: &str) -> Option<Spot> {
        self.spots.pairs.get(name).copied()
    }

    pub fn put_spot(&mut self, name: &str, spot: Option<Spot>) {
        self.spots.put(name, spot);
    }

    pub fn size(&self, name: &str) -> Option<(i32, i32)> {
        let size = self.sizes.pairs.get(name).copied();
        size.filter(|(width, height)| *width > 0 && *height >= 0)
    }

    pub fn put_size(&mut self, name: &str, size: Option<(i32, i32)>) {
        self.sizes.put(name, size);
    }

    pub fn pinned(&self, name: &str) -> Option<bool> {
        self.pins.pairs.get(name).map(|(on, _)| *on != 0)
    }

    pub fn pin(&mut self, name: &str, on: bool) {
        self.pins.put(name, Some((i32::from(on), 0)));
    }

    /// True once for ever: what is explained once is not explained again.
    pub fn first_time(&mut self, what: &str) -> bool {
        let name = format!("told {what}");
        let first = self.pinned(&name).is_none();
        self.pin(&name, true);
        first
    }

    pub fn was_told(&self, what: &str) -> bool {
        self.pinned(&format!("told {what}")).is_some()
    }

    /// The orb is seen in this window: its middle, counted from the upper left
    /// corner, and its radius, all in pixels of the screen. None when nothing
    /// should come out of it.
    pub fn put_orb(&mut self, orb: Option<(u32, [f32; 2], f32)>) {
        self.orb = orb;
    }

    /// Where the orb is on the screen now, and its radius.
    pub fn orb(&self) -> Option<([f32; 2], f32)> {
        let (number, [x, y], radius) = self.orb?;
        let area = self.standing.get(&number)?;
        Some(([area.left as f32 + x, area.top as f32 + y], radius))
    }

    /// A number for a window that will stand on the screen.
    pub fn enter(&mut self) -> u32 {
        self.last += 1;
        self.last
    }

    pub fn stands(&mut self, number: u32, area: Area) {
        self.standing.insert(number, area);
    }

    pub fn gone(&mut self, number: u32) {
        self.standing.remove(&number);
    }

    pub fn others(&self, number: u32) -> Vec<Area> {
        let others = self.standing.iter().filter(|(one, _)| **one != number);
        others.map(|(_, area)| *area).collect()
    }
}

/// A chosen profile keeps its own places, so that a test never moves a
/// person's windows. Otherwise the folder of core/runtime_paths.py.
pub fn folder() -> Option<PathBuf> {
    let set = |name| {
        env::var_os(name)
            .filter(|value| !value.is_empty())
            .map(PathBuf::from)
    };
    if let Some(profile) = set("JARVIS_PROFILE_DIR") {
        return Some(profile);
    }
    let data = if cfg!(windows) {
        set("LOCALAPPDATA")
    } else if cfg!(target_os = "macos") {
        set("HOME").map(|home| home.join("Library/Application Support"))
    } else {
        set("XDG_DATA_HOME").or_else(|| set("HOME").map(|home| home.join(".local/share")))
    };
    let data = data?;
    let old = data.join("JARVIS");
    // See home.rs: there it is not safe, but some may still be in it.
    let new = data.join("JARVIS-data");
    let kept = ["window-places.txt", "window-pins.txt"];
    let still_there = !new.is_dir() && kept.iter().any(|name| old.join(name).is_file());
    Some(if cfg!(windows) && !still_there {
        new
    } else {
        old
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_window_knows_the_others() {
        let mut places = Places::default();
        let (one, two) = (places.enter(), places.enter());
        places.stands(one, Area::sized((0, 0), (5, 5)));
        places.stands(two, Area::sized((9, 0), (5, 5)));
        assert_eq!(places.others(one), [Area::sized((9, 0), (5, 5))]);
        places.gone(two);
        assert_eq!(places.others(one), []);
    }

    #[test]
    fn places_are_kept_and_a_damaged_file_does_no_harm() {
        let folder = env::temp_dir().join(format!("jarvis-places-{}", std::process::id()));
        let file = folder.join("window-places.txt");
        let mut places = Places::of(Some(folder.clone()));
        assert_eq!(places.spot(ASSISTANT), None);
        places.put_spot(ASSISTANT, Some((-1200, 40)));
        places.put_spot("weather in town", Some((3, 4)));
        places.put_spot("two\nlines", Some((5, 6)));
        places.put_size("text", Some((500, 300)));
        places.put_size("lesson", Some((900, 0)));
        places.pin("text", true);
        let mut again = Places::of(Some(folder.clone()));
        assert_eq!(again.spot(ASSISTANT), Some((-1200, 40)));
        assert_eq!(again.spot("weather in town"), Some((3, 4)));
        assert_eq!(again.spots.pairs.len(), 2);
        assert_eq!(
            (again.size("text"), again.size("lesson")),
            (Some((500, 300)), Some((900, 0)))
        );
        assert_eq!(
            (again.pinned("text"), again.pinned("x")),
            (Some(true), None)
        );
        again.put_spot(ASSISTANT, None);
        assert_eq!(Places::of(Some(folder.clone())).spots.pairs.len(), 1);
        fs::write(&file, "x 1 a\n\n7 8 good\n9").unwrap();
        let damaged = Places::of(Some(folder.clone()));
        assert_eq!(damaged.spots.pairs.len(), 1);
        assert_eq!(damaged.spot("good"), Some((7, 8)));
        fs::remove_dir_all(folder).unwrap();
    }
}
