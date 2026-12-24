//! What every window of JARVIS has in common: colours, the way it floats above
//! others, and keeping it where the person put it.

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use std::time::Duration;

use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::{Icon, Theme, ThemeMode};
use gpui_kit::prelude::*;
use gpui_kit::*;

use crate::look::{self, Colors, dp};
use crate::places::{Places, Spot};
use crate::platform::{self, Hold};

/// Room for the shadow around a card.
pub const MARGIN: f32 = 14.0;
/// A window that is being pulled has many places; only the last one counts.
const AT_REST: Duration = Duration::from_millis(400);

/// Gives the components the colours and the size of the chosen look.
pub fn follow_theme(window: &mut Window, cx: &mut App) {
    let mode = if look::is_dark(window) {
        ThemeMode::Dark
    } else {
        ThemeMode::Light
    };
    let colors = Colors::of(window);
    platform::dark_frame(window, mode.is_dark());
    Theme::change(mode, Some(window), cx);
    Theme::update(cx, |theme| {
        theme.font_size = dp(16.0);
        theme.background = colors.surface;
        theme.foreground = colors.ink;
        theme.border = colors.rule;
        theme.muted_foreground = colors.soft;
        theme.popover = colors.surface;
        theme.popover_foreground = colors.ink;
        theme.primary = colors.live;
        theme.primary_hover = colors.live.opacity(0.88);
        theme.primary_active = colors.live.opacity(0.76);
        theme.primary_foreground = colors.surface;
        theme.button_primary = theme.primary;
        theme.button_primary_hover = theme.primary_hover;
        theme.button_primary_active = theme.primary_active;
        theme.button_primary_foreground = theme.primary_foreground;
        // Buttons that are only a picture stay quiet until they are pointed at.
        theme.secondary_foreground = colors.soft;
        theme.accent = colors.rule;
        theme.accent_foreground = colors.ink;
        theme.ring = colors.live;
        theme.caret = colors.live;
        theme.selection = colors.live.opacity(0.3);
    });
}

/// The visible part of the screen that the window is on.
pub fn screen(window: &Window, cx: &App) -> Size<Pixels> {
    let display = window.display(cx).or_else(|| cx.primary_display());
    display.map_or(size(px(1280.0), px(720.0)), |one| one.visible_bounds().size)
}

/// Not wider than the screen, with the room for the shadow.
pub fn width_on(screen: Size<Pixels>, wanted: f32) -> Pixels {
    dp(wanted).min(screen.width - dp(MARGIN * 2.0))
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
