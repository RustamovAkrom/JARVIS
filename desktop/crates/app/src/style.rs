//! What every window of JARVIS has in common: colours, the way it floats above
//! others, and keeping it where the person put it.

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use std::time::Duration;

use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::{Icon, Theme, ThemeMode};
use gpui_kit::prelude::*;
use gpui_kit::*;

use crate::places::{Places, Spot};
use crate::platform::{self, Hold};

/// Room for the shadow around a card.
pub const MARGIN: f32 = 14.0;
/// A window that is being pulled has many places; only the last one counts.
const AT_REST: Duration = Duration::from_millis(400);

/// Neutral surfaces and one colour, which means JARVIS. From the prototype.
pub struct Colors {
    pub surface: Hsla,
    pub ink: Hsla,
    pub soft: Hsla,
    pub rule: Hsla,
    pub live: Hsla,
    pub warn: Hsla,
    pub bad: Hsla,
}

impl Colors {
    pub fn of(window: &Window) -> Colors {
        let [surface, ink, soft, rule, live, warn, bad] = if is_dark(window) {
            [
                0x1b1b1a, 0xefefec, 0xa5a5a0, 0x333331, 0x3fd0ec, 0xf0b429, 0xff8a80,
            ]
        } else {
            [
                0xffffff, 0x1a1a19, 0x5d5d59, 0xe2e2df, 0x006d85, 0xa86200, 0xb3261e,
            ]
        }
        .map(|hex| rgb(hex).into());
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
    matches!(
        window.appearance(),
        WindowAppearance::Dark | WindowAppearance::VibrantDark
    )
}

pub fn follow_theme(window: &mut Window, cx: &mut App) {
    let mode = if is_dark(window) {
        ThemeMode::Dark
    } else {
        ThemeMode::Light
    };
    Theme::change(mode, Some(window), cx);
}

/// A hand is never quite still: a shorter way is a press, not a pull.
const PULL: f32 = 4.0;

thread_local! {
    /// Where the button went down, if a pull from there moves the window.
    static HELD: Cell<Option<Point<Pixels>>> = const { Cell::new(None) };
}

/// Lets an element move the window when it is pulled, while what is inside it
/// can still be pressed.
pub trait MoveWindow: InteractiveElement + Sized {
    fn moves_window(self) -> Self {
        self.capture_any_mouse_down(|event, _, _| {
            HELD.set((event.button == MouseButton::Left).then_some(event.position));
        })
        .on_mouse_move(|event, window, cx| {
            if event.pressed_button != Some(MouseButton::Left) {
                HELD.set(None);
            } else if let Some(from) = HELD.get()
                && (event.position - from).magnitude() >= f64::from(PULL)
            {
                HELD.set(None);
                platform::drag(window, cx);
            }
        })
    }

    /// For a part where pulling means something else, such as marking text.
    fn stays_put(self) -> Self {
        self.capture_any_mouse_down(|_, _, _| HELD.set(None))
    }
}

impl<E: InteractiveElement> MoveWindow for E {}

/// Above other windows, without taking the focus. Only the card is painted;
/// around it the desktop shows through.
pub fn floating(bounds: Option<Bounds<Pixels>>) -> WindowOptions {
    WindowOptions {
        window_bounds: bounds.map(WindowBounds::Windowed),
        titlebar: None,
        focus: false,
        kind: WindowKind::PopUp,
        is_resizable: false,
        is_minimizable: false,
        window_background: WindowBackgroundAppearance::Transparent,
        inactive_frame_interval: None,
        app_id: Some("jarvis-desktop".to_owned()),
        ..Default::default()
    }
}

/// A button that is only a picture; its label is read out and shown on hover.
pub fn tool(id: &'static str, icon: &'static str, label: impl Into<SharedString>) -> Button {
    let label = label.into();
    Button::new(id)
        .ghost()
        .icon(Icon::empty().path(icon))
        .accessibility_label(label.clone())
        .tooltip(label)
}

pub type SharedPlaces = Rc<RefCell<Places>>;

/// Fits a window to its content and keeps it where the person put it.
pub struct Placement {
    name: String,
    hold: Hold,
    places: SharedPlaces,
    /// Where it belongs. Near an edge it may have to stand elsewhere for a
    /// while, and must come back afterwards.
    home: Option<Spot>,
    /// Where it was put by this program; any other place is the person's.
    settled: Option<Spot>,
    size: Size<Pixels>,
    saving: Option<Task<()>>,
}

impl Placement {
    pub fn new(name: &str, hold: Hold, places: SharedPlaces) -> Placement {
        let home = places.borrow().get(name);
        Placement {
            name: name.to_owned(),
            hold,
            places,
            home,
            settled: None,
            size: Size::default(),
            saving: None,
        }
    }

    pub fn fit(&mut self, wanted: Size<Pixels>, window: &mut Window, cx: &mut App) {
        if wanted == self.size {
            return;
        }
        self.size = wanted;
        self.home = self.home.or_else(|| platform::spot(window, self.hold));
        let (settled, move_it) = platform::resize(window, wanted, self.hold, self.home);
        self.settled = settled;
        cx.spawn(async move |_| move_it()).detach();
    }

    /// The window is somewhere, perhaps somewhere new.
    pub fn moved(&mut self, window: &Window, cx: &mut App) {
        let now = platform::spot(window, self.hold);
        let Some(spot) = now.filter(|_| self.settled.is_some() && now != self.settled) else {
            return;
        };
        (self.home, self.settled) = (now, now);
        let (name, places) = (self.name.clone(), self.places.clone());
        self.saving = Some(cx.spawn(async move |cx| {
            cx.background_executor().timer(AT_REST).await;
            places.borrow_mut().put(&name, spot);
        }));
    }
}
