//! Newer versions: looks for them, fetches them and puts them in place.
//!
//! The window does it, not the core: it is the program that is replaced, and a
//! core that does not start must not keep its own repair away. The core only
//! says what the person wants, see `UpdatesWanted` in core/ipc/messages.py.

use std::fs;
use std::path::Path;
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::thread;
use std::time::{Duration, Instant};

use jarvis_protocol::Updates;
use velopack::sources::{FileSource, GithubSource, HttpSource, UpdateSource};
use velopack::{UpdateCheck, UpdateInfo, UpdateManager};

use crate::link::Update;

pub const PROJECT: &str = "https://github.com/RustamovAkrom/JARVIS";
/// Given while building only, to try an update without publishing one.
const TRIAL: Option<&str> = option_env!("JARVIS_UPDATE_FOLDER");

/// JARVIS has just started: other things matter more.
const FIRST_LOOK: Duration = Duration::from_secs(if TRIAL.is_some() { 5 } else { 60 });
const LOOK_AGAIN: Duration = Duration::from_secs(4 * 60 * 60);
/// "Later" is not "never".
const TELL_AGAIN: Duration = Duration::from_secs(24 * 60 * 60);

/// What the window says about it.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum News {
    /// Asked by the person.
    Looking,
    Latest,
    Failed,
    /// It is there and may be fetched.
    Found(String),
    /// Percent of it that has arrived, after the person asked for it.
    Coming(String, i16),
    /// Fetched. It is put in place by a restart, or at the next start.
    Ready(String),
    /// The updater waits for this program to end.
    Leave,
    /// This is the first start of it.
    Done(String),
}

pub enum Wish {
    Wanted(Updates),
    /// The person asked whether there is something newer.
    Look,
    /// The core does not run, perhaps because of what a newer version repairs.
    Rescue,
    /// Fetch it if need be, and restart with it.
    Install,
}

#[derive(Clone)]
pub struct Updater(Sender<Wish>);

impl Updater {
    pub fn wish(&self, wish: Wish) {
        let _ = self.0.send(wish);
    }

    #[cfg(test)]
    pub fn unconnected() -> (Updater, Receiver<Wish>) {
        let (sender, wishes) = channel();
        (Updater(sender), wishes)
    }
}

/// None for a copy that was not installed: there is nothing to replace.
pub fn start(tell: async_channel::Sender<Update>) -> Option<Updater> {
    let ask = |source: Box<dyn UpdateSource>| UpdateManager::new_boxed(source, None, None).ok();
    let (manager, latest) = match TRIAL {
        Some(folder) => (ask(Box::new(FileSource::new(folder)))?, None),
        None => (
            ask(Box::new(GithubSource::new(PROJECT, None, false)))?,
            ask(Box::new(latest_files())),
        ),
    };
    let version = manager.get_current_version_as_string();
    if let Some(folder) = crate::places::folder()
        && is_new(&folder.join("window-version.txt"), &version)
    {
        let _ = tell.send_blocking(Update::Version(News::Done(version)));
    }
    let store = Installed { manager, latest };
    let (sender, wishes) = channel();
    thread::spawn(move || {
        let tell = move |news| {
            let _ = tell.send_blocking(Update::Version(news));
        };
        Work::new(store, tell).run(&wishes);
    });
    Some(Updater(sender))
}

/// Whether another version was here before this one. From now on it is this.
fn is_new(note: &Path, version: &str) -> bool {
    let before = fs::read_to_string(note).ok();
    if before.as_deref().map(str::trim) == Some(version) {
        return false;
    }
    if let Some(folder) = note.parent() {
        let _ = fs::create_dir_all(folder);
    }
    // Without a note it would be told at every start.
    fs::write(note, version).is_ok() && before.is_some()
}

/// Where versions come from and go to; another one in tests.
trait Store {
    type Found;
    /// The newer version, if there is one.
    fn look(&self) -> Result<Option<(String, Self::Found)>, String>;
    fn fetch(&self, found: &Self::Found, percent: &mut dyn FnMut(i16)) -> Result<(), String>;
    /// Has it put in place as soon as this program has ended, and starts it.
    fn install(&self, found: &Self::Found) -> Result<(), String>;
}

/// The files of the latest release, without asking GitHub what there is.
fn latest_files() -> HttpSource {
    HttpSource::new(format!("{PROJECT}/releases/latest/download"))
}

struct Installed {
    /// Knows the last ten releases, so that several small steps can be taken.
    manager: UpdateManager,
    /// GitHub answers 60 questions an hour for one address, which a whole
    /// provider may share. Plain files have no such limit.
    latest: Option<UpdateManager>,
}

impl Installed {
    fn either<R>(
        &self,
        what: impl Fn(&UpdateManager) -> Result<R, velopack::Error>,
    ) -> Result<R, String> {
        let first = match what(&self.manager) {
            Ok(done) => return Ok(done),
            Err(error) => error.to_string(),
        };
        let Some(latest) = &self.latest else {
            return Err(first);
        };
        eprintln!("trying the latest release only: {first}");
        what(latest).map_err(|error| error.to_string())
    }
}

impl Store for Installed {
    type Found = Box<UpdateInfo>;

    fn look(&self) -> Result<Option<(String, Self::Found)>, String> {
        match self.either(UpdateManager::check_for_updates)? {
            UpdateCheck::UpdateAvailable(found) => {
                Ok(Some((found.TargetFullRelease.Version.clone(), found)))
            }
            UpdateCheck::NoUpdateAvailable | UpdateCheck::RemoteIsEmpty => Ok(None),
        }
    }

    fn fetch(&self, found: &Self::Found, percent: &mut dyn FnMut(i16)) -> Result<(), String> {
        let (sender, arriving) = channel();
        thread::scope(|scope| {
            let fetching = scope.spawn(move || {
                self.either(|from| from.download_updates(found, Some(sender.clone())))
            });
            for value in arriving {
                percent(value);
            }
            fetching.join().map_err(|_| "stopped".to_owned())?
        })
    }

    fn install(&self, found: &Self::Found) -> Result<(), String> {
        let nothing: [&str; 0] = [];
        let begun = self
            .manager
            .wait_exit_then_apply_updates(found.as_ref(), false, true, nothing);
        begun.map_err(|e| e.to_string())
    }
}

struct Work<S: Store, T: Fn(News)> {
    store: S,
    tell: T,
    wanted: Option<Updates>,
    found: Option<(String, S::Found)>,
    fetched: bool,
    told: Option<(News, Instant)>,
}

impl<S: Store, T: Fn(News)> Work<S, T> {
    fn new(store: S, tell: T) -> Self {
        Work {
            store,
            tell,
            wanted: None,
            found: None,
            fetched: false,
            told: None,
        }
    }

    fn run(mut self, wishes: &Receiver<Wish>) {
        let mut next = Instant::now() + FIRST_LOOK;
        loop {
            let left = next.saturating_duration_since(Instant::now());
            match wishes.recv_timeout(left) {
                Ok(wish) => self.grant(wish),
                Err(RecvTimeoutError::Timeout) => {
                    self.look_by_itself();
                    next = Instant::now() + LOOK_AGAIN;
                }
                Err(RecvTimeoutError::Disconnected) => return,
            }
        }
    }

    fn grant(&mut self, wish: Wish) {
        match wish {
            Wish::Wanted(wanted) => {
                // Changed by the person: what it means shows at once.
                if self.wanted.replace(wanted).is_some_and(|was| was != wanted) {
                    self.look_by_itself();
                }
            }
            Wish::Look => {
                (self.tell)(News::Looking);
                self.told = None;
                match self.look() {
                    Err(()) => (self.tell)(News::Failed),
                    Ok(false) => (self.tell)(News::Latest),
                    Ok(true) => self.offer(true),
                }
            }
            Wish::Rescue => {
                if self.look() == Ok(true) {
                    self.offer(false);
                }
            }
            Wish::Install => {
                if self.found.is_none() && self.look() != Ok(true) {
                    return (self.tell)(News::Failed);
                }
                if !self.fetch(true) {
                    return (self.tell)(News::Failed);
                }
                let begun = self.found.as_ref().map(|(_, it)| self.store.install(it));
                match begun {
                    Some(Ok(())) => (self.tell)(News::Leave),
                    other => {
                        eprintln!("update: {other:?}");
                        (self.tell)(News::Failed);
                    }
                }
            }
        }
    }

    /// Nobody asked, so a failure is not worth a word: there is a next time.
    fn look_by_itself(&mut self) {
        if matches!(self.wanted, None | Some(Updates::Off)) {
            return;
        }
        if self.look() == Ok(true) && (self.wanted != Some(Updates::Install) || self.fetch(false)) {
            self.offer(false);
        }
    }

    fn look(&mut self) -> Result<bool, ()> {
        let found = self.store.look().map_err(|error| {
            eprintln!("looking for updates: {error}");
        })?;
        let version = |found: &Option<(String, S::Found)>| found.as_ref().map(|it| it.0.clone());
        if version(&found) != version(&self.found) {
            self.fetched = false;
        }
        self.found = found;
        Ok(self.found.is_some())
    }

    fn fetch(&mut self, show: bool) -> bool {
        let Some((version, found)) = &self.found else {
            return false;
        };
        if self.fetched {
            return true;
        }
        let mut last = -1;
        let mut percent = |value: i16| {
            if show && value > last {
                last = value;
                (self.tell)(News::Coming(version.clone(), value));
            }
        };
        percent(0);
        let done = self.store.fetch(found, &mut percent);
        if let Err(error) = &done {
            eprintln!("fetching {version}: {error}");
        }
        self.fetched = done.is_ok();
        self.fetched
    }

    /// Once for every version and day, unless the person asked.
    fn offer(&mut self, asked: bool) {
        let Some((version, _)) = &self.found else {
            return;
        };
        let news = if self.fetched {
            News::Ready(version.clone())
        } else {
            News::Found(version.clone())
        };
        let known = self
            .told
            .as_ref()
            .is_some_and(|(told, when)| *told == news && when.elapsed() < TELL_AGAIN);
        if asked || !known {
            self.told = Some((news.clone(), Instant::now()));
            (self.tell)(news);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::{Cell, RefCell};

    #[derive(Default)]
    struct Shelf {
        newest: RefCell<Option<&'static str>>,
        offline: Cell<bool>,
        fetched: Cell<u32>,
        installed: Cell<u32>,
    }

    impl Store for &Shelf {
        type Found = ();

        fn look(&self) -> Result<Option<(String, ())>, String> {
            if self.offline.get() {
                return Err("no network".into());
            }
            Ok(self.newest.borrow().map(|version| (version.into(), ())))
        }

        fn fetch(&self, _: &(), percent: &mut dyn FnMut(i16)) -> Result<(), String> {
            if self.offline.get() {
                return Err("no network".into());
            }
            self.fetched.set(self.fetched.get() + 1);
            percent(50);
            Ok(())
        }

        fn install(&self, _: &()) -> Result<(), String> {
            self.installed.set(self.installed.get() + 1);
            Ok(())
        }
    }

    /// The way around a spent limit, with GitHub itself.
    #[test]
    #[ignore = "needs the network"]
    fn the_latest_release_is_found_without_the_limited_service() {
        let root = std::env::temp_dir().join(format!("jarvis-look-{}", std::process::id()));
        let current = root.join("current");
        fs::create_dir_all(&current).unwrap();
        fs::create_dir_all(root.join("packages")).unwrap();
        fs::write(root.join("Update.exe"), "").unwrap();
        let manifest = current.join("sq.version");
        let about = "<id>JARVIS</id><version>1.0.0</version><channel>stable</channel>\
            <mainExe>JARVIS.exe</mainExe>";
        let about = format!("<package><metadata>{about}</metadata></package>");
        fs::write(&manifest, about).unwrap();
        let here = || velopack::locator::VelopackLocatorConfig {
            RootAppDir: root.clone(),
            UpdateExePath: root.join("Update.exe"),
            PackagesDir: root.join("packages"),
            ManifestPath: manifest.clone(),
            CurrentBinaryDir: current.clone(),
            IsPortable: false,
        };
        let nowhere = HttpSource::new("http://127.0.0.1:9");
        let store = Installed {
            manager: UpdateManager::new(nowhere, None, Some(here())).unwrap(),
            latest: UpdateManager::new(latest_files(), None, Some(here())).ok(),
        };
        let (version, _) = store.look().unwrap().expect("a newer one");
        println!("found {version}");
        assert_ne!(version, "1.0.0");
        fs::remove_dir_all(root).unwrap();
    }

    fn two(version: &str) -> String {
        version.to_owned()
    }

    #[test]
    fn a_new_version_is_told_once() {
        let note = std::env::temp_dir().join(format!("jarvis-version-{}", std::process::id()));
        let _ = fs::remove_file(&note);
        assert!(!is_new(&note, "2.0.0"), "the first one is not an update");
        assert!(!is_new(&note, "2.0.0"));
        assert!(is_new(&note, "2.0.1"));
        assert!(!is_new(&note, "2.0.1"));
        fs::remove_file(&note).unwrap();
    }

    #[test]
    fn it_fetches_by_itself_and_tells_once() {
        let (shelf, said) = (Shelf::default(), RefCell::new(vec![]));
        let mut work = Work::new(&shelf, |news| said.borrow_mut().push(news));
        shelf.newest.replace(Some("2.0.1"));
        work.look_by_itself();
        assert_eq!(said.take(), [], "nobody said yet what is wanted");
        work.grant(Wish::Wanted(Updates::Install));
        shelf.offline.set(true);
        work.look_by_itself();
        assert_eq!(said.take(), [], "a failure that nobody asked about");
        shelf.offline.set(false);
        work.look_by_itself();
        work.look_by_itself();
        assert_eq!(said.take(), [News::Ready(two("2.0.1"))]);
        assert_eq!(shelf.fetched.get(), 1);
        shelf.newest.replace(Some("2.0.2"));
        work.look_by_itself();
        assert_eq!(said.take(), [News::Ready(two("2.0.2"))]);
        work.grant(Wish::Install);
        assert_eq!(said.take(), [News::Leave]);
        assert_eq!((shelf.fetched.get(), shelf.installed.get()), (2, 1));
    }

    #[test]
    fn it_only_tells_or_keeps_quiet_when_that_is_wanted() {
        let (shelf, said) = (Shelf::default(), RefCell::new(vec![]));
        let mut work = Work::new(&shelf, |news| said.borrow_mut().push(news));
        shelf.newest.replace(Some("2.0.1"));
        work.grant(Wish::Wanted(Updates::Off));
        work.look_by_itself();
        assert_eq!(said.take(), []);
        work.grant(Wish::Wanted(Updates::Tell));
        assert_eq!(said.take(), [News::Found(two("2.0.1"))]);
        assert_eq!(shelf.fetched.get(), 0);
        work.grant(Wish::Install);
        let coming = |percent| News::Coming(two("2.0.1"), percent);
        assert_eq!(said.take(), [coming(0), coming(50), News::Leave]);
    }

    #[test]
    fn whoever_asks_gets_an_answer() {
        let (shelf, said) = (Shelf::default(), RefCell::new(vec![]));
        let mut work = Work::new(&shelf, |news| said.borrow_mut().push(news));
        work.grant(Wish::Look);
        assert_eq!(said.take(), [News::Looking, News::Latest]);
        shelf.offline.set(true);
        work.grant(Wish::Look);
        assert_eq!(said.take(), [News::Looking, News::Failed]);
        work.grant(Wish::Install);
        assert_eq!(said.take(), [News::Failed]);
        shelf.offline.set(false);
        shelf.newest.replace(Some("2.0.1"));
        // The core does not start: offered, but not done unasked.
        work.grant(Wish::Rescue);
        assert_eq!(said.take(), [News::Found(two("2.0.1"))]);
        assert_eq!(shelf.fetched.get(), 0);
    }
}
