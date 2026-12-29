//! The new JARVIS window. The Python core does the work; this shows it.

// A console window beside the assistant would be in the way.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

// Places of windows are known on Windows only, for now.
#[cfg_attr(not(windows), allow(dead_code))]
mod arrange;
mod assistant;
mod book;
mod copied;
mod desk;
mod drawing;
mod drop;
mod first;
mod glass;
mod home;
mod intro;
mod lesson;
mod link;
mod look;
mod marks;
mod once;
mod orb;
mod places;
mod platform;
mod prose;
mod settings;
mod sheet;
mod shelves;
mod sign;
mod sound;
mod style;
mod talk;
mod tour;
mod tray;
mod update;
mod wave;
mod words;

use assistant::{Assistant, Escape};
use gpui_kit::*;
use places::Places;
use std::cell::RefCell;
use std::rc::Rc;
use velopack::VelopackApp;

// The icons the components need do not include these. Lessons may use any of
// ICONS in core/lessons/model.py.
gpui_kit::assets::icon_assets!(
    MoreIcons,
    [
        Activity,
        ArrowDown,
        ArrowLeft,
        ArrowUp,
        Atom,
        Battery,
        Bell,
        Bone,
        Book,
        Bot,
        Brain,
        Bug,
        Building,
        Cake,
        Calendar,
        CalendarClock,
        Camera,
        Car,
        ChartLine,
        Check,
        CircleQuestionMark,
        Clock,
        Cloud,
        Code,
        Cog,
        Coins,
        Copy,
        Cpu,
        Database,
        Dna,
        Download,
        Droplet,
        Ear,
        Egg,
        Ellipsis,
        ExternalLink,
        Eye,
        EyeOff,
        Factory,
        File,
        FileText,
        Fish,
        Flame,
        FlaskConical,
        Folder,
        Fuel,
        Gamepad2,
        Gauge,
        GitBranch,
        Globe,
        Hand,
        HardDrive,
        Heart,
        House,
        Info,
        Key,
        Languages,
        Layers,
        LayoutGrid,
        Leaf,
        Lightbulb,
        Link,
        ListChecks,
        ListCollapse,
        Lock,
        Magnet,
        Mail,
        MapPin,
        MessageSquare,
        MessageSquareDot,
        MessagesSquare,
        MicOff,
        Microscope,
        Minus,
        Monitor,
        Moon,
        Mountain,
        MousePointerClick,
        Music,
        Network,
        NotebookPen,
        OctagonX,
        PanelTop,
        Paperclip,
        Pause,
        PenLine,
        Phone,
        PhoneIncoming,
        Pill,
        Pin,
        PinOff,
        Plane,
        Play,
        Plug,
        Plus,
        Printer,
        Puzzle,
        Radar,
        Radio,
        Recycle,
        Reply,
        Rocket,
        RotateCcw,
        Search,
        Send,
        Server,
        Settings,
        Shield,
        ShieldCheck,
        Ship,
        ShoppingCart,
        SkipBack,
        SkipForward,
        SlidersHorizontal,
        Snowflake,
        Sparkles,
        SpellCheck,
        Sprout,
        Sun,
        Table,
        Tag,
        Terminal,
        Thermometer,
        Timer,
        User,
        Users,
        Utensils,
        Video,
        Wifi,
        Wind,
        Wrench,
        Zap
    ]
);

struct Icons;

impl AssetSource for Icons {
    fn load(&self, path: &str) -> Result<Option<std::borrow::Cow<'static, [u8]>>> {
        match MoreIcons.load(path)? {
            None => gpui_kit::assets::Assets.load(path),
            found => Ok(found),
        }
    }

    fn list(&self, path: &str) -> Result<Vec<SharedString>> {
        gpui_kit::assets::Assets.list(path)
    }
}

/// Also those that nobody added to the list below: a button without its icon
/// cannot be seen.
#[cfg(test)]
#[core::prelude::v1::test]
fn every_icon_in_the_source_exists() {
    let source = concat!(env!("CARGO_MANIFEST_DIR"), "/src");
    let mut seen = 0;
    for file in std::fs::read_dir(source).unwrap() {
        let text = std::fs::read_to_string(file.unwrap().path()).unwrap();
        for rest in text.split("\"icons/").skip(1) {
            let Some((name, _)) = rest.split_once(".svg\"") else {
                continue;
            };
            if name.len() < 40 && !name.contains(['{', '"']) {
                let path = format!("icons/{name}.svg");
                assert!(Icons.load(&path).unwrap().is_some(), "{path}");
                seen += 1;
            }
        }
    }
    assert!(seen > 20, "{seen}");
}

#[cfg(test)]
#[core::prelude::v1::test]
fn every_icon_exists() {
    for name in [
        "mic",
        "activity",
        "bell",
        "list-checks",
        "messages-square",
        "mic-off",
        "octagon-x",
        "arrow-up",
        "pen-line",
        "settings",
        "chevron-right",
        "shield-check",
        "chevron-down",
        "chevron-up",
        "close",
        "copy",
        "arrow-left",
        "bot",
        "brain",
        "calendar-clock",
        "check",
        "cpu",
        "link",
        "github",
        "paperclip",
        "puzzle",
        "shield",
        "sliders-horizontal",
        "external-link",
        "layout-grid",
        "minus",
        "pin",
        "pin-off",
        "pause",
        "play",
        "plus",
        "rotate-ccw",
        "skip-back",
        "skip-forward",
        "spell-check",
        "list-collapse",
        "languages",
        "lightbulb",
        "reply",
        "arrow-down",
        "arrow-up",
        "atom",
        "battery",
        "bone",
        "book",
        "bug",
        "building",
        "camera",
        "car",
        "clock",
        "cloud",
        "cog",
        "coins",
        "database",
        "dna",
        "droplet",
        "ear",
        "egg",
        "eye",
        "eye-off",
        "monitor",
        "factory",
        "file",
        "fish",
        "flame",
        "flask-conical",
        "folder",
        "fuel",
        "gauge",
        "globe",
        "hand",
        "heart",
        "house",
        "key",
        "leaf",
        "lock",
        "magnet",
        "mail",
        "map-pin",
        "microscope",
        "moon",
        "mountain",
        "music",
        "pill",
        "plane",
        "plug",
        "radio",
        "recycle",
        "rocket",
        "search",
        "server",
        "ship",
        "snowflake",
        "sprout",
        "sun",
        "thermometer",
        "user",
        "users",
        "utensils",
        "wifi",
        "wind",
        "wrench",
        "zap",
    ] {
        let found = Icons.load(&format!("icons/{name}.svg")).unwrap();
        assert!(found.is_some(), "{name}");
    }
}

/// What has to be done before there is a window. None when that was all.
fn begin(updates: async_channel::Sender<link::Update>) -> Option<once::Only> {
    let arguments: Vec<_> = std::env::args_os().skip(1).collect();
    // The installer calls this program for a moment, and says why.
    let by_installer = arguments
        .first()
        .is_some_and(|first| first.to_string_lossy().starts_with("--veloapp-"));
    if !by_installer && arguments.first().is_some_and(|first| first == "--try-core") {
        let tried = link::try_core();
        if let (Err(problem), Some(file)) = (&tried, arguments.get(1)) {
            let _ = std::fs::write(file, problem);
        }
        std::process::exit(i32::from(tried.is_err()));
    }
    // `jarvis clap start`, the double clap at sign-in, a reminder: all of them
    // called this name when the core still had it.
    if !by_installer
        && !arguments.is_empty()
        && let Some(core) = link::packaged_core()
    {
        let started = std::process::Command::new(core).args(&arguments).spawn();
        std::process::exit(i32::from(started.is_err()));
    }
    let only = (!by_installer).then(|| {
        once::claim(move || {
            let _ = updates.send_blocking(link::Update::Called);
        })
    });
    if let Some(None) = only {
        return None;
    }
    // Puts a version in place that was fetched before, and starts it.
    let mut program = VelopackApp::build();
    #[cfg(windows)]
    {
        let settle = |_| {
            if let Some(root) = home::root() {
                home::settle(&root);
            }
        };
        program = program
            .on_after_install_fast_callback(settle)
            .on_after_update_fast_callback(settle);
    }
    program.run();
    if let Some(root) = home::root() {
        home::settle(&root);
    }
    only.flatten()
}

fn main() {
    let (tell, updates) = async_channel::unbounded();
    let Some(only) = begin(tell.clone()) else {
        return;
    };
    gpui_kit::application().with_assets(Icons).run(move |cx| {
        gpui_kit::init(cx);
        look::load();
        // Closing the window comes first, the core's farewell after it.
        cx.set_quit_mode(QuitMode::Explicit);
        cx.bind_keys([
            KeyBinding::new("escape", Escape, Some("Assistant")),
            KeyBinding::new("escape", Escape, Some("Sheet")),
            KeyBinding::new("escape", Escape, Some("Settings")),
            KeyBinding::new("escape", Escape, Some("Book")),
            KeyBinding::new("escape", Escape, Some("Lesson")),
            KeyBinding::new("left", lesson::Back, Some("Lesson")),
            KeyBinding::new("right", lesson::On, Some("Lesson")),
            KeyBinding::new("escape", Escape, Some("Tour")),
            KeyBinding::new("escape", Escape, Some("First")),
            KeyBinding::new("left", tour::Back, Some("Tour")),
            KeyBinding::new("right", tour::On, Some("Tour")),
        ]);
        let places = Rc::new(RefCell::new(Places::load()));
        let updater = update::start(tell.clone());
        let (link, worker) = link::start(tell);
        let stop = link.clone();
        let mut only = Some(only);
        let quit = move |cx: &mut App| {
            // From now on a new start opens a new window.
            only.take();
            stop.quit();
            // The window is gone at once; the core may need a moment.
            cx.spawn(async move |cx| {
                cx.background_executor()
                    .spawn(async move { worker.join() })
                    .await
                    .ok();
                cx.update(|cx| cx.quit());
            })
            .detach();
        };
        let opened = cx.open_window(options(cx), |window, cx| {
            let view =
                cx.new(|cx| Assistant::new(link, updates, updater, places, quit, window, cx));
            view.update(cx, |view, cx| view.watch_copies(cx));
            view.update(cx, |view, cx| view.open_eyes(cx));
            view.update(cx, |view, cx| view.live_beside_the_clock(window, cx));
            view.update(cx, |view, cx| view.welcome(window, cx));
            let closing = view.downgrade();
            window.on_window_should_close(cx, move |window, cx| {
                let _ = closing.update(cx, |view, cx| view.quit(window, cx));
                true
            });
            // Only the card is painted; around it the desktop shows through.
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        opened.detach_and_log_err(cx);
    });
}

/// At the top in the middle, above other windows, without taking the focus.
fn options(cx: &App) -> WindowOptions {
    let size = assistant::first_size();
    let bounds = cx.primary_display().map(|display| {
        let screen = display.visible_bounds();
        let left = screen.center().x - size.width / 2.0;
        Bounds::new(point(left, screen.top()), size)
    });
    style::floating(bounds)
}
