//! What every window of JARVIS has in common: colours, the way it floats above
//! others, and keeping it where the person put it.

use std::cell::{Cell, RefCell};
use std::rc::Rc;
use std::time::{Duration, Instant};

use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::{Icon, Theme, ThemeMode};
use gpui_kit::prelude::*;
use gpui_kit::*;

use crate::arrange::Area;
use crate::drop::{self, Way};
use crate::look::{self, Colors, dp};
use crate::places::{Places, Spot};
use crate::platform::{self, Hold, Wish};
use crate::words::{Language, Word};
use jarvis_protocol::Corners;

/// Room for the shadow around a card. Glass fills its window, and the system
/// draws the shadow.
const MARGIN: f32 = 14.0;

/// Around the orb, which is never glass.
pub fn bare_margin() -> Pixels {
    dp(MARGIN)
}

pub fn margin() -> Pixels {
    if look::now().glass() {
        px(0.0)
    } else {
        dp(MARGIN)
    }
}

/// The card that nearly everything of a floating window is on.
pub fn card(colors: &Colors) -> Div {
    let glass = look::now().glass();
    div()
        .rounded(look::now().corner())
        .bg(colors.card)
        .border_1()
        .border_color(colors.edge)
        .when(!glass, |card| card.shadow_lg())
}
/// Paints again together with the screen, but not more than about sixty times a
/// second, however fast the screen is.
pub fn next_picture<V: 'static>(
    last: Instant,
    window: &mut Window,
    cx: &Context<V>,
    then: impl FnOnce(&mut V) + 'static,
) {
    cx.on_next_frame(window, move |view, window, cx| {
        if last.elapsed() < Duration::from_millis(13) {
            return next_picture(last, window, cx, then);
        }
        then(view);
        cx.notify();
    });
}

/// Something new in a window comes softly from above. The window has its size at
/// once, so nothing is laid out anew meanwhile.
pub fn come(name: &'static str, still: bool, what: impl IntoElement) -> AnyElement {
    let what = div().relative().child(what);
    if still {
        return what.into_any_element();
    }
    let come = Animation::new(Duration::from_millis(220)).with_easing(ease_out_quint());
    what.with_animation(name, come, |it, t| it.opacity(t).top(dp((t - 1.0) * 10.0)))
        .into_any_element()
}

/// So near to the upper edge the assistant takes hold of it.
const NEAR: f32 = 28.0;
/// A window that is being pulled has many places; only the last one counts.
pub const AT_REST: Duration = Duration::from_millis(400);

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
        theme.link = colors.live;
        theme.link_hover = colors.live.opacity(0.8);
        theme.muted = colors.rule;
        theme.table_head_foreground = colors.soft;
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

/// An ordinary window with a title bar, of glass or not. The system itself
/// makes it solid while another one is in use.
pub fn dress_frame(is_glass: &mut Option<bool>, window: &mut Window) {
    let glass = look::now().glass();
    if is_glass.replace(glass) == Some(glass) {
        return;
    }
    window.set_background_appearance(if glass {
        WindowBackgroundAppearance::Blurred
    } else {
        WindowBackgroundAppearance::Opaque
    });
}

/// The visible part of the screen that the window is on.
pub fn screen(window: &Window, cx: &App) -> Size<Pixels> {
    let display = window.display(cx).or_else(|| cx.primary_display());
    display.map_or(size(px(1280.0), px(720.0)), |one| one.visible_bounds().size)
}

/// Not wider than the screen, with the room for the shadow.
pub fn width_on(screen: Size<Pixels>, wanted: f32) -> Pixels {
    dp(wanted).min(screen.width - margin() * 2.0)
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

/// Smaller than this a window cannot be read.
const LEAST: (f32, f32) = (260.0, 140.0);

/// The card is being pulled larger or smaller by an edge.
struct Pull {
    from: Point<Pixels>,
    card: Size<Pixels>,
    most: Size<Pixels>,
    edges: Sides,
}

/// Which of the two lengths an edge changes.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Sides {
    pub wide: bool,
    pub high: bool,
}

/// Fits a window to its content or to the size that the person gave it, keeps
/// it where the person put it, and otherwise clear of the other windows.
pub struct Placement {
    name: String,
    hold: Hold,
    places: SharedPlaces,
    number: u32,
    /// Where it belongs. Near an edge it may have to stand elsewhere for a
    /// while, and must come back afterwards.
    home: Option<Spot>,
    /// Moved by the person since it was opened: it stays there, whatever it covers.
    by_person: bool,
    /// Where it was put by this program, the newest last; any other place is
    /// the person's. More than one, because the system tells of it later.
    settled: Vec<Spot>,
    size: Size<Pixels>,
    /// The width and height of the card that the person chose, in the units of
    /// `dp`. Without a height it follows the content.
    chosen: Option<(f32, Option<f32>)>,
    above: bool,
    fresh: bool,
    /// Not to be seen until the drop from the orb has become this window.
    veiled: bool,
    leaving: bool,
    bare: bool,
    /// It hangs from the upper edge of the screen.
    docked: bool,
    /// What the system was told last.
    dress: Option<(bool, Corners)>,
    pull: Option<Pull>,
    saving: Option<Task<()>>,
}

impl Placement {
    pub fn new(name: &str, hold: Hold, places: SharedPlaces) -> Placement {
        let (number, home, size, above) = {
            let mut known = places.borrow_mut();
            let above = known.pinned(name).unwrap_or(hold == Hold::Top);
            (known.enter(), known.spot(name), known.size(name), above)
        };
        Placement {
            name: name.to_owned(),
            hold,
            places,
            number,
            home,
            by_person: false,
            settled: vec![],
            size: Size::default(),
            chosen: size.map(|(width, height)| {
                let height = (height > 0).then_some(height as f32);
                (width as f32, height)
            }),
            above,
            fresh: true,
            veiled: false,
            leaving: false,
            bare: false,
            docked: hold == Hold::Top && home.is_none(),
            dress: None,
            pull: None,
            saving: None,
        }
    }

    /// Where it opens when the person has not put it anywhere yet.
    pub fn begin_at(&mut self, spot: Spot) {
        if self.home.is_none() {
            self.home = Some(spot);
            self.by_person = true;
        }
    }

    /// Above everything until it is closed. It is not remembered.
    pub fn stay_above(&mut self) {
        self.above = true;
    }

    /// Once, at this place, above everything. Nothing of it is remembered.
    pub fn beside(spot: Spot, places: SharedPlaces) -> Placement {
        let mut placement = Placement::new("copied", Hold::Corner, places);
        placement.home = Some(spot);
        placement.by_person = true;
        placement.above = true;
        placement
    }

    /// To be called before the window is painted for the first time: it will
    /// come out of the orb, if that can be seen.
    pub fn come_out(&mut self, window: &Window) {
        self.veiled = self.places.borrow().orb().is_some();
        if self.veiled {
            platform::veil(window, true);
        }
    }

    /// Back into the orb. Without one the window is simply gone.
    pub fn go_back(&mut self, window: &mut Window, cx: &mut App) {
        if std::mem::replace(&mut self.leaving, true) {
            return;
        }
        let area = platform::edges(window).filter(|_| !self.veiled);
        match area.and_then(|area| self.way(area, window)) {
            Some(way) => {
                let window = window.window_handle();
                let gone = move |cx: &mut App| {
                    let _ = window.update(cx, |_, window, _| window.remove_window());
                };
                drop::fall(way, false, gone, cx);
            }
            None => window.remove_window(),
        }
    }

    /// Between the orb and the card of a window with these edges.
    fn way(&self, edges: Area, window: &Window) -> Option<Way> {
        let orb = self.places.borrow().orb()?;
        Some(self.way_to(orb, edges, window))
    }

    fn way_to(&self, orb: ([f32; 2], f32), edges: Area, window: &Window) -> Way {
        let scale = window.scale_factor();
        let colors = Colors::of(window);
        let around = (f32::from(margin()) * scale).round() as i32;
        Way {
            orb,
            card: edges.wider(-around),
            round: f32::from(look::now().corner()) * scale,
            accent: colors.live,
            surface: colors.surface,
        }
    }

    /// From the screen into an orb that is not ours, or back out of it. False
    /// where windows cannot be hidden.
    pub fn fly(&self, orb: ([f32; 2], f32), away: bool, window: &Window, cx: &mut App) -> bool {
        let Some(edges) = platform::edges(window) else {
            return false;
        };
        let way = self.way_to(orb, edges, window);
        let move_it = platform::away(window, away);
        let handle = window.window_handle();
        if !away {
            platform::veil(window, true);
        }
        cx.defer(move |cx| {
            if away {
                drop::fall(way, false, move |_| move_it(), cx);
            } else {
                move_it();
                let seen = move |cx: &mut App| {
                    let _ = handle.update(cx, |_, window, _| platform::veil(window, false));
                };
                drop::fall(way, true, seen, cx);
            }
        });
        true
    }

    /// The size of the card that the person chose.
    pub fn chosen(&self) -> Option<(Pixels, Option<Pixels>)> {
        self.chosen
            .map(|(width, height)| (dp(width), height.map(dp)))
    }

    #[cfg(test)]
    pub fn height(&self) -> Pixels {
        self.size.height - margin() * 2.0
    }

    pub fn number(&self) -> u32 {
        self.number
    }

    pub fn above(&self) -> bool {
        self.above
    }

    /// Glass, or see-through around a card. The round orb is never glass.
    fn dress(&mut self, window: &mut Window, cx: &App) {
        let look = look::now();
        let dress = (look.glass() && !self.bare, look.corners());
        if self.dress != Some(dress) {
            self.dress = Some(dress);
            window.set_background_appearance(if dress.0 {
                WindowBackgroundAppearance::Blurred
            } else {
                WindowBackgroundAppearance::Transparent
            });
            self.keep_glass(window, cx);
        }
    }

    /// The system told the window that it is in use, or no longer.
    pub fn keep_glass(&self, window: &Window, cx: &App) {
        if let Some((on, corners)) = self.dress {
            let shape = platform::glass(window, on, corners);
            cx.spawn(async move |_| shape()).detach();
        }
    }

    pub fn docked(&self) -> bool {
        self.docked
    }

    /// The person let go of it: near the upper edge it takes hold there. True
    /// when it has to be placed anew. Not while it is being pulled, for then
    /// the hand and this program would both move it.
    pub fn let_go(&mut self, window: &Window) -> bool {
        let before = self.docked;
        self.see_edge(window);
        let snaps = self.docked && self.settled.last() != self.home.as_ref();
        if snaps {
            self.size = Size::default();
            self.places.borrow_mut().put_spot(&self.name, self.home);
        }
        snaps || before != self.docked
    }

    fn see_edge(&mut self, window: &Window) {
        if self.hold == Hold::Top
            && let (Some((_, y)), Some(screen)) = (&mut self.home, platform::whole_screen(window))
        {
            let near = (NEAR * window.scale_factor()) as i32;
            self.docked = *y < screen.top + near;
            if self.docked {
                *y = screen.top;
            }
        }
    }

    /// What is shown now has no card, and the desktop is seen around it.
    pub fn bare(&mut self, bare: bool) {
        self.bare = bare;
    }

    pub fn fit(&mut self, wanted: Size<Pixels>, window: &mut Window, cx: &mut App) {
        self.dress(window, cx);
        if wanted == self.size {
            return;
        }
        self.size = wanted;
        let clear = self.hold == Hold::Corner && !self.by_person;
        if !clear && self.home.is_none() {
            self.home = platform::edges(window).map(|edges| self.hold.of(&edges));
        }
        if self.fresh {
            self.see_edge(window);
        }
        let wish = Wish {
            hold: self.hold,
            home: self.home,
            // Around a card that is not glass there is room for its shadow.
            gap: if look::now().glass() {
                dp(12.0)
            } else {
                px(0.0)
            },
            clear_of: clear.then(|| self.places.borrow().others(self.number)),
        };
        let (area, move_it) = platform::resize(window, wanted, wish);
        if let Some(area) = area {
            let spot = self.hold.of(&area);
            self.places.borrow_mut().stands(self.number, area);
            if clear {
                self.home = Some(spot);
            }
            if self.settled.len() > 8 {
                self.settled.remove(0);
            }
            self.settled.push(spot);
        }
        let raise = std::mem::take(&mut self.fresh).then(|| platform::raise(window, self.above));
        let veiled = std::mem::take(&mut self.veiled);
        let way = area
            .filter(|_| veiled)
            .and_then(|area| self.way(area, window));
        let handle = window.window_handle();
        cx.spawn(async move |cx| {
            move_it();
            if let Some(raise) = raise {
                raise();
            }
            let seen = move |cx: &mut App| {
                let _ = handle.update(cx, |_, window, _| platform::veil(window, false));
            };
            cx.update(|cx| match way {
                Some(way) => drop::fall(way, true, seen, cx),
                None if veiled => seen(cx),
                None => {}
            });
        })
        .detach();
    }

    /// The window is somewhere, perhaps somewhere new. True when the person
    /// put it there.
    pub fn moved(&mut self, window: &Window, cx: &mut App) -> bool {
        let Some(area) = platform::edges(window) else {
            return false;
        };
        let spot = self.hold.of(&area);
        if self.settled.is_empty() || self.settled.contains(&spot) {
            return false;
        }
        self.places.borrow_mut().stands(self.number, area);
        self.settled = vec![spot];
        self.home = Some(spot);
        self.by_person = true;
        let (name, places) = (self.name.clone(), self.places.clone());
        self.saving = Some(cx.spawn(async move |cx| {
            cx.background_executor().timer(AT_REST).await;
            places.borrow_mut().put_spot(&name, Some(spot));
        }));
        true
    }

    /// Forget where it was put; the next `fit` finds a free place and brings
    /// it to the front. The others that move too should `leave` first.
    pub fn settle(&mut self) {
        self.saving = None;
        self.places.borrow_mut().put_spot(&self.name, None);
        self.home = None;
        self.by_person = false;
        self.settled.clear();
        self.size = Size::default();
        self.fresh = true;
    }

    pub fn leave(&self) {
        self.places.borrow_mut().gone(self.number);
    }

    /// In front of the others again, where it stands.
    pub fn raise(&self, window: &Window, cx: &App) {
        let raise = platform::raise(window, self.above);
        cx.spawn(async move |_| raise()).detach();
    }

    pub fn turn_pin(&mut self, window: &Window, cx: &App) {
        self.above = !self.above;
        self.places.borrow_mut().pin(&self.name, self.above);
        self.raise(window, cx);
    }

    fn begin(&mut self, from: Point<Pixels>, edges: Sides, window: &Window, cx: &App) {
        let around = size(margin() * 2.0, margin() * 2.0);
        self.pull = Some(Pull {
            from,
            card: self.size - around,
            most: platform::space(window).unwrap_or_else(|| screen(window, cx)) - around,
            edges,
        });
        // It must not jump away while it is being held.
        self.by_person = true;
    }

    /// The pointer went on. False when nothing is being pulled.
    fn pull(&mut self, to: Point<Pixels>) -> bool {
        let Some(pull) = &self.pull else {
            return false;
        };
        let within = |length: Pixels, least: f32, most: Pixels| {
            let length = length.min(most).max(dp(least));
            f32::from(length) / look::scale()
        };
        let by = to - pull.from;
        let before = self.chosen.and_then(|(_, height)| height);
        let width = if pull.edges.wide { by.x } else { px(0.0) };
        self.chosen = Some((
            within(pull.card.width + width, LEAST.0, pull.most.width),
            if pull.edges.high {
                Some(within(pull.card.height + by.y, LEAST.1, pull.most.height))
            } else {
                before
            },
        ));
        true
    }

    fn end(&mut self) {
        if self.pull.take().is_some() {
            self.keep_size();
        }
    }

    /// Fits the content again.
    fn natural(&mut self) {
        self.pull = None;
        self.chosen = None;
        self.keep_size();
    }

    fn keep_size(&self) {
        let whole = |length: f32| length.round() as i32;
        let size = self
            .chosen
            .map(|(width, height)| (whole(width), height.map_or(0, whole)));
        self.places.borrow_mut().put_size(&self.name, size);
    }
}

impl Drop for Placement {
    fn drop(&mut self) {
        if let Ok(mut places) = self.places.try_borrow_mut() {
            places.gone(self.number);
        }
    }
}

/// A window with a card whose size the person can change.
pub trait Placed: Render {
    fn placement(&mut self) -> &mut Placement;
}

/// The right edge, the lower edge if the height can be chosen, and the corner
/// between them, over a card that is `relative`. Pressed twice, the card fits
/// its content again.
pub fn edges<V: Placed>(tall: bool, colors: &Colors, cx: &Context<V>) -> impl IntoElement + use<V> {
    let grip = |id: &'static str, wide: bool, high: bool| {
        let edges = Sides { wide, high };
        div().id(id).absolute().occlude().on_mouse_down(
            MouseButton::Left,
            cx.listener(move |this, event: &MouseDownEvent, window, cx| {
                cx.stop_propagation();
                let placement = this.placement();
                if event.click_count > 1 {
                    placement.natural();
                } else {
                    placement.begin(event.position, edges, window, cx);
                }
                cx.notify();
            }),
        )
    };
    let line = |right: f32, bottom: f32| {
        div()
            .absolute()
            .size(dp(3.0))
            .rounded_full()
            .right(dp(right))
            .bottom(dp(bottom))
            .bg(colors.soft)
    };
    let this = cx.weak_entity();
    div()
        .absolute()
        .inset_0()
        // The pointer may be ahead of the edge, even outside the window.
        .child(
            canvas(
                |_, _, _| {},
                move |_, _, window, _| {
                    let moving = this.clone();
                    window.on_mouse_event(move |event: &MouseMoveEvent, phase, _, cx| {
                        if phase == DispatchPhase::Bubble {
                            let _ = moving.update(cx, |this, cx| {
                                if event.pressed_button != Some(MouseButton::Left) {
                                    this.placement().end();
                                } else if this.placement().pull(event.position) {
                                    cx.notify();
                                }
                            });
                        }
                    });
                    window.on_mouse_event(move |_: &MouseUpEvent, phase, _, cx| {
                        if phase == DispatchPhase::Bubble {
                            let _ = this.update(cx, |this, _| this.placement().end());
                        }
                    });
                },
            )
            .size_0(),
        )
        .child(
            grip("right edge", true, false)
                .top(dp(48.0))
                .bottom(dp(20.0))
                .right_0()
                .w(dp(7.0))
                .cursor_ew_resize(),
        )
        .when(tall, |all| {
            all.child(
                grip("lower edge", false, true)
                    .left(dp(20.0))
                    .right(dp(20.0))
                    .bottom_0()
                    .h(dp(7.0))
                    .cursor_ns_resize(),
            )
        })
        .child(
            grip("corner", true, tall)
                .right_0()
                .bottom_0()
                .size(dp(20.0))
                .map(|corner| {
                    if tall {
                        corner.cursor_nwse_resize()
                    } else {
                        corner.cursor_ew_resize()
                    }
                })
                .child(line(6.0, 6.0))
                .child(line(11.0, 6.0))
                .child(line(6.0, 11.0)),
        )
}

/// Keeps the window above all others, or lets others cover it.
pub fn pin<V: Placed>(above: bool, language: Language, cx: &Context<V>) -> Button {
    let (icon, word) = if above {
        ("icons/pin-off.svg", Word::Unpin)
    } else {
        ("icons/pin.svg", Word::Pin)
    };
    tool("pin", icon, word.say(language)).on_click(cx.listener(|this, _, window, cx| {
        this.placement().turn_pin(window, cx);
        cx.notify();
    }))
}
