//! What each system does differently. Windows for now; elsewhere the window
//! grows downwards, and motion is not reduced.

use gpui_kit::{App, Pixels, Size, Window};

use crate::arrange::Area;
use crate::places::Spot;

/// The part of a window that stays where it is when its size changes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hold {
    /// The middle of the lower edge.
    Bottom,
    /// The upper left corner.
    Corner,
}

impl Hold {
    /// The held part of a window with these edges.
    pub fn of(self, edges: &Area) -> Spot {
        match self {
            Hold::Bottom => ((edges.left + edges.right) / 2, edges.bottom),
            Hold::Corner => (edges.left, edges.top),
        }
    }
}

/// Where a window should stand when its size changes.
pub struct Wish {
    pub hold: Hold,
    /// Of the held part. None is where it is now.
    pub home: Option<Spot>,
    /// Look for a free place among these when `home` is taken or unknown.
    pub clear_of: Option<Vec<Area>>,
}

/// The edges of the window. Unknown outside Windows.
pub fn edges(window: &Window) -> Option<Area> {
    #[cfg(windows)]
    return windows::edges(windows::handle(window)?);
    #[cfg(not(windows))]
    {
        let _ = window;
        None
    }
}

/// From the upper left corner of the window to the end of its screen.
pub fn space(window: &Window) -> Option<Size<Pixels>> {
    #[cfg(windows)]
    {
        let handle = windows::handle(window)?;
        let (now, screen) = (windows::edges(handle)?, windows::screen(handle)?);
        let length = |pixels: i32| gpui_kit::px(pixels as f32 / window.scale_factor());
        Some(gpui_kit::size(
            length(screen.right - now.left),
            length(screen.bottom - now.top),
        ))
    }
    #[cfg(not(windows))]
    {
        let _ = window;
        None
    }
}

/// Above all other windows, or an ordinary one. Either way it comes to the
/// front now, without taking the focus. To be called like that of `resize`.
pub fn raise(window: &Window, above: bool) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    let handle = windows::handle(window);
    #[cfg(not(windows))]
    let _ = (window, above);
    move || {
        #[cfg(windows)]
        if let Some(handle) = handle {
            windows::raise(handle, above);
        }
    }
}

/// Changes the size of the window and puts it where it wishes to stand,
/// without taking the focus. It moves in from an edge rather than leaving the
/// screen, so the place it gets is returned too. The change happens when the
/// returned function is called, which must not be while the window is in use:
/// Windows answers at once by calling into it.
pub fn resize(
    window: &mut Window,
    size: Size<Pixels>,
    wish: Wish,
) -> (Option<Area>, impl FnOnce() + 'static) {
    #[cfg(windows)]
    {
        let scale = window.scale_factor();
        let pixels = |length: Pixels| (f32::from(length) * scale).ceil() as i32;
        let (width, height) = (pixels(size.width), pixels(size.height));
        let handle = windows::handle(window);
        let place = handle.and_then(|handle| windows::fit(handle, width, height, wish));
        let move_it = move || {
            if let (Some(handle), Some(place)) = (handle, place) {
                windows::put(handle, place);
            }
        };
        (place, move_it)
    }
    #[cfg(not(windows))]
    {
        let _ = wish;
        window.resize(size);
        (None, || {})
    }
}

/// The window follows the pointer until the button is let go. The toolkit can
/// do this everywhere but on Windows, where its call does nothing. The system
/// answers by calling into the window, so it is asked a moment later.
pub fn drag(window: &Window, cx: &App) {
    #[cfg(windows)]
    if let Some(handle) = windows::handle(window) {
        cx.spawn(async move |_| windows::drag(handle)).detach();
    }
    #[cfg(not(windows))]
    {
        let _ = cx;
        window.start_window_move();
    }
}

/// The title bar of an ordinary window, which the system draws.
pub fn dark_frame(window: &Window, dark: bool) {
    #[cfg(windows)]
    if let Some(handle) = windows::handle(window) {
        windows::dark_frame(handle, dark);
    }
    #[cfg(not(windows))]
    let _ = (window, dark);
}

/// The person asked the system for less movement.
pub fn wants_stillness() -> bool {
    #[cfg(windows)]
    return !windows::animates();
    #[cfg(not(windows))]
    false
}

#[cfg(windows)]
mod windows {
    use std::ptr::null_mut;

    use super::{Hold, Wish};
    use crate::arrange::{Area, is_free, room};
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use windows_sys::Win32::Foundation::{HWND, POINT, RECT};
    use windows_sys::Win32::Graphics::Dwm::{
        DWMWA_BORDER_COLOR, DWMWA_USE_IMMERSIVE_DARK_MODE, DwmSetWindowAttribute,
    };
    use windows_sys::Win32::Graphics::Gdi::{
        GetMonitorInfoW, HMONITOR, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint,
        MonitorFromWindow,
    };
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::ReleaseCapture;
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GWL_STYLE, GetClientRect, GetWindowLongPtrW, GetWindowRect, HTCAPTION, HWND_NOTOPMOST,
        HWND_TOPMOST, PostMessageW, SC_MOVE, SPI_GETCLIENTAREAANIMATION, SWP_FRAMECHANGED,
        SWP_NOACTIVATE, SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SetWindowLongPtrW, SetWindowPos,
        SystemParametersInfoW, WM_SYSCOMMAND, WS_CAPTION,
    };

    pub fn handle(window: &gpui_kit::Window) -> Option<isize> {
        match HasWindowHandle::window_handle(window).ok()?.as_raw() {
            RawWindowHandle::Win32(handle) => Some(handle.hwnd.get()),
            _ => None,
        }
    }

    fn area(edges: &RECT) -> Area {
        Area {
            left: edges.left,
            top: edges.top,
            right: edges.right,
            bottom: edges.bottom,
        }
    }

    pub fn edges(handle: isize) -> Option<Area> {
        let mut now = RECT::default();
        // SAFETY: a closed window makes the call fail; `now` outlives it.
        let known = unsafe { GetWindowRect(handle as HWND, &mut now) } != 0;
        known.then(|| area(&now))
    }

    /// Without the taskbar.
    fn work_area(monitor: HMONITOR) -> Option<Area> {
        let mut screen = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: a monitor that is gone makes the call fail; `screen` outlives it.
        let known = unsafe { GetMonitorInfoW(monitor, &mut screen) } != 0;
        known.then(|| area(&screen.rcWork))
    }

    /// The screen that the window is on.
    pub fn screen(handle: isize) -> Option<Area> {
        // SAFETY: any handle is allowed; the nearest screen is the answer.
        work_area(unsafe { MonitorFromWindow(handle as HWND, MONITOR_DEFAULTTONEAREST) })
    }

    /// The edges of the window with this much inside, on the screen nearest to
    /// its place.
    pub fn fit(handle: isize, width: i32, height: i32, wish: Wish) -> Option<Area> {
        let now = edges(handle)?;
        let mut inside = RECT::default();
        // SAFETY: a closed window makes the call fail; `inside` outlives it.
        if unsafe { GetClientRect(handle as HWND, &mut inside) } == 0 {
            return None;
        }
        let (x, y) = wish.home.unwrap_or_else(|| wish.hold.of(&now));
        // SAFETY: any point is allowed; the nearest screen is the answer.
        let screen =
            work_area(unsafe { MonitorFromPoint(POINT { x, y }, MONITOR_DEFAULTTONEAREST) })?;
        // The system keeps an invisible frame around the picture.
        let width = width + (now.right - now.left) - inside.right;
        let height = height + (now.bottom - now.top) - inside.bottom;
        let left = match wish.hold {
            Hold::Bottom => (x - width / 2, y - height),
            Hold::Corner => (x, y),
        };
        let place = Area::sized(left, (width, height)).inside(&screen);
        Some(match wish.clear_of {
            Some(others) if wish.home.is_none() || !is_free(&place, &others) => {
                Area::sized(room(&screen, (width, height), &others), (width, height))
            }
            _ => place,
        })
    }

    pub fn raise(handle: isize, above: bool) {
        // SAFETY: a window that was closed meanwhile makes the calls fail.
        unsafe {
            let order = |place| {
                let only_order = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE;
                SetWindowPos(handle as HWND, place, 0, 0, 0, 0, only_order);
            };
            // Also for an ordinary window: this is what brings it to the front.
            order(HWND_TOPMOST);
            if !above {
                order(HWND_NOTOPMOST);
            }
        }
    }

    /// The system draws no line around it.
    static NO_COLOR: u32 = 0xFFFF_FFFE;

    pub fn put(handle: isize, edges: Area) {
        // SAFETY: a window that was closed meanwhile makes the calls fail, and
        // the colour outlives the call. Older systems do not know it.
        unsafe {
            // A frame would be a thin line in the empty margin around the card.
            let style = GetWindowLongPtrW(handle as HWND, GWL_STYLE);
            SetWindowLongPtrW(handle as HWND, GWL_STYLE, style & !(WS_CAPTION as isize));
            DwmSetWindowAttribute(
                handle as HWND,
                DWMWA_BORDER_COLOR as u32,
                (&raw const NO_COLOR).cast(),
                size_of::<u32>() as u32,
            );
            SetWindowPos(
                handle as HWND,
                null_mut(),
                edges.left,
                edges.top,
                edges.right - edges.left,
                edges.bottom - edges.top,
                SWP_NOACTIVATE | SWP_NOZORDER | SWP_FRAMECHANGED,
            );
        }
    }

    pub fn dark_frame(handle: isize, dark: bool) {
        let dark = i32::from(dark);
        // SAFETY: `dark` is one BOOL that outlives the call. Systems that do
        // not know it answer with an error.
        unsafe {
            DwmSetWindowAttribute(
                handle as HWND,
                DWMWA_USE_IMMERSIVE_DARK_MODE as u32,
                (&raw const dark).cast(),
                size_of::<i32>() as u32,
            );
        }
    }

    /// As if the window was taken by its title bar.
    pub fn drag(handle: isize) {
        // SAFETY: a window that was closed meanwhile makes the calls fail.
        unsafe {
            ReleaseCapture();
            let by_title = (SC_MOVE | HTCAPTION) as usize;
            PostMessageW(handle as HWND, WM_SYSCOMMAND, by_title, 0);
        }
    }

    pub fn animates() -> bool {
        let mut on: i32 = 1;
        // SAFETY: this query writes one BOOL.
        unsafe {
            SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, (&raw mut on).cast(), 0);
        }
        on != 0
    }
}
