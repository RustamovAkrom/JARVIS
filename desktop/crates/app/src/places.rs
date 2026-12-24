//! Where the person put the windows. Only positions, nothing of the person's.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::{env, fs, io};

/// Screen pixels: the middle of the lower edge of the assistant, the upper
/// left corner of every other window.
pub type Spot = (i32, i32);

/// The name of the assistant's own place.
pub const ASSISTANT: &str = "assistant";

#[derive(Debug, Default)]
pub struct Places {
    file: Option<PathBuf>,
    spots: BTreeMap<String, Spot>,
}

impl Places {
    pub fn load() -> Places {
        Places::of(folder().map(|folder| folder.join("window-places.txt")))
    }

    /// A file that is missing or damaged is the same as no places.
    pub fn of(file: Option<PathBuf>) -> Places {
        let text = file.as_ref().and_then(|file| fs::read_to_string(file).ok());
        let spots = text
            .iter()
            .flat_map(|text| text.lines())
            .filter_map(|line| {
                let mut parts = line.splitn(3, ' ');
                let x = parts.next()?.parse().ok()?;
                let y = parts.next()?.parse().ok()?;
                Some((parts.next()?.to_owned(), (x, y)))
            });
        Places {
            spots: spots.collect(),
            file,
        }
    }

    pub fn get(&self, name: &str) -> Option<Spot> {
        self.spots.get(name).copied()
    }

    pub fn put(&mut self, name: &str, spot: Spot) {
        if name.is_empty() || name.contains(['\n', '\r']) {
            return;
        }
        if self.spots.insert(name.to_owned(), spot) == Some(spot) {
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
            .spots
            .iter()
            .map(|(name, (x, y))| format!("{x} {y} {name}\n"));
        fs::write(file, lines.collect::<String>())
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
    data.map(|data| data.join("JARVIS"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn places_are_kept_and_a_damaged_file_does_no_harm() {
        let folder = env::temp_dir().join(format!("jarvis-places-{}", std::process::id()));
        let file = folder.join("places.txt");
        let mut places = Places::of(Some(file.clone()));
        assert_eq!(places.get(ASSISTANT), None);
        places.put(ASSISTANT, (-1200, 40));
        places.put("weather in town", (3, 4));
        places.put("two\nlines", (5, 6));
        let again = Places::of(Some(file.clone()));
        assert_eq!(again.get(ASSISTANT), Some((-1200, 40)));
        assert_eq!(again.get("weather in town"), Some((3, 4)));
        assert_eq!(again.spots.len(), 2);
        fs::write(&file, "x 1 a\n\n7 8 good\n9").unwrap();
        let damaged = Places::of(Some(file));
        assert_eq!(damaged.spots.len(), 1);
        assert_eq!(damaged.get("good"), Some((7, 8)));
        fs::remove_dir_all(folder).unwrap();
    }
}
