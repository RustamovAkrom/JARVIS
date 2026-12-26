//! Moves what belongs to the person out of the folder of the program.
//!
//! The installer owns `%LOCALAPPDATA%\JARVIS`: installing again and uninstalling
//! delete all of it. Older versions kept keys, chats and memory there.

use std::path::{Path, PathBuf};
use std::{fs, io};

/// Of the installer, everything else in that folder is the person's.
fn is_program(name: &str) -> bool {
    let name = name.to_ascii_lowercase();
    let known = ["current", "packages", "sq.version", ".portable"].contains(&name.as_str());
    known || name.ends_with(".exe") || name.ends_with(".log") || name.starts_with("velopack")
}

/// Moves all of it or nothing. What is in `to` already stays as it is; an older
/// thing with the same name goes to a folder beside it, never away.
fn move_out(from: &Path, to: &Path) -> io::Result<usize> {
    let mut names = Vec::new();
    for entry in fs::read_dir(from)? {
        let name = entry?.file_name();
        if !is_program(&name.to_string_lossy()) {
            names.push(name);
        }
    }
    if names.is_empty() {
        return Ok(0);
    }
    fs::create_dir_all(to)?;
    let mut spare = (1..).map(|number| to.join(format!("previous-{number}")));
    let spare = spare.find(|folder| !folder.exists()).expect("endless");
    let mut moved: Vec<(PathBuf, PathBuf)> = Vec::new();
    for name in names {
        let mut place = to.join(&name);
        let mut done = Ok(());
        if place.exists() {
            done = fs::create_dir_all(&spare);
            place = spare.join(&name);
        }
        let source = from.join(&name);
        if let Err(error) = done.and_then(|()| fs::rename(&source, &place)) {
            for (source, place) in moved.iter().rev() {
                let _ = fs::rename(place, source);
            }
            // Only if nothing else is there.
            let _ = fs::remove_dir(&spare);
            let _ = fs::remove_dir(to);
            return Err(error);
        }
        moved.push((source, place));
    }
    Ok(moved.len())
}

/// Beside the folder of the program, for example `JARVIS-data`.
fn data_of(root: &Path) -> Option<PathBuf> {
    // Only an ordinary installation: any other folder may hold anything.
    let name = root.file_name()?.to_str()?;
    (name == "JARVIS").then(|| root.with_file_name("JARVIS-data"))
}

/// The folder that holds `current`, when this program was installed.
pub fn root() -> Option<PathBuf> {
    let program = std::env::current_exe().ok()?;
    let current = program.parent()?;
    let root = current.parent()?;
    let installed = current.file_name()? == "current" && root.join("Update.exe").is_file();
    installed.then(|| root.to_path_buf())
}

/// Called while nothing else of JARVIS runs: by the installer, by an update and
/// at the start.
pub fn settle(root: &Path) {
    let Some(data) = data_of(root) else {
        return;
    };
    // Installing over an older version puts that aside under such a name for a
    // moment, and deletes it as soon as this returns.
    let aside = root.parent().and_then(|folder| fs::read_dir(folder).ok());
    let aside = aside.into_iter().flatten().flatten().filter(|entry| {
        let name = entry.file_name().to_string_lossy().into_owned();
        let ending = name.strip_prefix("JARVIS.").unwrap_or_default();
        ending.len() == 16 && ending.chars().all(|one| one.is_ascii_alphanumeric())
    });
    let mut places = vec![root.to_path_buf()];
    places.extend(aside.map(|entry| entry.path()).filter(|path| path.is_dir()));
    for from in places {
        if let Err(error) = move_out(&from, &data) {
            // They stay where they were, and are read there; next time again.
            eprintln!("the data was not moved: {error}");
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let folder = std::env::temp_dir().join(format!("jarvis-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        fs::create_dir_all(&folder).unwrap();
        folder
    }

    fn put(file: PathBuf, text: &str) {
        fs::create_dir_all(file.parent().unwrap()).unwrap();
        fs::write(file, text).unwrap();
    }

    #[test]
    fn the_data_leaves_the_folder_of_the_program() {
        let local = folder("home");
        let root = local.join("JARVIS");
        put(root.join("Update.exe"), "");
        put(root.join("current/JARVIS.exe"), "");
        put(root.join("config/api_keys.json"), "mine");
        put(root.join("window-places.txt"), "1 2 assistant");
        // The installer has just put an older copy aside.
        let aside = local.join("JARVIS.a1B2c3D4e5F6g7H8");
        put(aside.join("config/api_keys.json"), "older");
        put(aside.join("memory/long_term.json"), "remembered");
        put(aside.join("current/JARVIS.exe"), "");
        // Not ours.
        put(local.join("JARVIS.settings/config/a"), "other");
        settle(&root);
        let data = local.join("JARVIS-data");
        let read = |name: &str| fs::read_to_string(data.join(name)).unwrap();
        assert_eq!(read("config/api_keys.json"), "mine");
        assert_eq!(read("previous-1/config/api_keys.json"), "older");
        assert_eq!(read("memory/long_term.json"), "remembered");
        assert_eq!(read("window-places.txt"), "1 2 assistant");
        assert!(root.join("current/JARVIS.exe").exists() && root.join("Update.exe").exists());
        assert!(!root.join("config").exists());
        assert!(local.join("JARVIS.settings/config/a").exists());
        settle(&root); // nothing more to do
        assert!(!data.join("previous-2").exists());
        fs::remove_dir_all(local).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn what_cannot_be_moved_stays_whole() {
        use std::os::windows::fs::OpenOptionsExt;
        let local = folder("whole");
        let root = local.join("JARVIS");
        for name in ["a", "config", "memory"] {
            put(root.join(name).join("x"), name);
        }
        let mut open = fs::OpenOptions::new();
        let held = open.read(true).share_mode(1).open(root.join("memory/x"));
        let held = held.unwrap();
        settle(&root);
        for name in ["a", "config", "memory"] {
            assert!(root.join(name).join("x").exists(), "{name}");
        }
        assert!(!local.join("JARVIS-data").exists());
        drop(held);
        settle(&root);
        assert!(local.join("JARVIS-data/memory/x").exists());
        fs::remove_dir_all(local).unwrap();
    }
}
