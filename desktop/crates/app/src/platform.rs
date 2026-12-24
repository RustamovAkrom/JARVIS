//! What each system does differently. Windows for now; elsewhere the window
//! grows downwards, and motion is not reduced.

use gpui_kit::{App, Pixels, Size, Window};

use crate::places::Spot;

/// The part of a window that stays where it is when its size changes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hold {
    /// The middle of the lower edge.
    Bottom,
    /// The upper left corner.
    Corner,
}

/// Where the held part of the window is. Unknown outside Windows.
pub fn spot(window: &Window, hold: Hold) -> Option<Spot> {
    #[cfg(windows)]
    return windows::spot(windows::handle(window)?, hold);
    #[cfg(not(windows))]
    {
        let _ = (window, hold);
        None
    }
}

/// Changes the size of the window with the held part at `home`, or where it is,
/// without taking the focus. It moves in from an edge rather than leaving the
/// screen, so the place it gets is returned too. The change happens when the
/// returned function is called, which must not be while the window is in use:
/// Windows answers at once by calling into it.
pub fn resize(
    window: &mut Window,
    size: Size<Pixels>,
    hold: Hold,
    home: Option<Spot>,
) -> (Option<Spot>, impl FnOnce() + 'static) {
    #[cfg(windows)]
    {
        let scale = window.scale_factor();
        let pixels = |length: Pixels| (f32::from(length) * scale).ceil() as i32;
        let (width, height) = (pixels(size.width), pixels(size.height));
        let handle = windows::handle(window);
        let place = handle.and_then(|handle| windows::fit(handle, width, height, hold, home));
        let move_it = move || {
            if let (Some(handle), Some(place)) = (handle, place) {
                windows::put(handle, place);
            }
        };
        (place.map(|place| windows::held(&place, hold)), move_it)
    }
    #[cfg(not(windows))]
    {
        let _ = (hold, home);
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

    use super::Hold;
    use crate::places::Spot;
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use windows_sys::Win32::Foundation::{HWND, POINT, RECT};
    use windows_sys::Win32::Graphics::Dwm::{
        DWMWA_BORDER_COLOR, DWMWA_USE_IMMERSIVE_DARK_MODE, DwmSetWindowAttribute,
    };
    use windows_sys::Win32::Graphics::Gdi::{
        GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint,
    };
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::ReleaseCapture;
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GWL_STYLE, GetClientRect, GetWindowLongPtrW, GetWindowRect, HTCAPTION, PostMessageW,
        SC_MOVE, SPI_GETCLIENTAREAANIMATION, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOZORDER,
        SetWindowLongPtrW, SetWindowPos, SystemParametersInfoW, WM_SYSCOMMAND, WS_CAPTION,
    };

    pub fn handle(window: &gpui_kit::Window) -> Option<isize> {
        match HasWindowHandle::window_handle(window).ok()?.as_raw() {
            RawWindowHandle::Win32(handle) => Some(handle.hwnd.get()),
            _ => None,
        }
    }

    /// The held part of a window with these edges.
    pub fn held(edges: &RECT, hold: Hold) -> Spot {
        match hold {
            Hold::Bottom => ((edges.left + edges.right) / 2, edges.bottom),
            Hold::Corner => (edges.left, edges.top),
        }
    }

    pub fn spot(handle: isize, hold: Hold) -> Option<Spot> {
        let mut now = RECT::default();
        // SAFETY: a closed window makes the call fail; `now` outlives it.
        let known = unsafe { GetWindowRect(handle as HWND, &mut now) } != 0;
        known.then(|| held(&now, hold))
    }

    /// The edges of the window with this much inside, on the screen nearest to
    /// its place.
    pub fn fit(
        handle: isize,
        width: i32,
        height: i32,
        hold: Hold,
        home: Option<Spot>,
    ) -> Option<RECT> {
        let handle = handle as HWND;
        let (mut now, mut inside) = (RECT::default(), RECT::default());
        let mut screen = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: the handle is a window of this thread; a closed one makes the
        // calls fail, which is checked. The structures outlive the calls.
        unsafe {
            if GetWindowRect(handle, &mut now) == 0 || GetClientRect(handle, &mut inside) == 0 {
                return None;
            }
            let (x, y) = home.unwrap_or_else(|| held(&now, hold));
            let nearest = MonitorFromPoint(POINT { x, y }, MONITOR_DEFAULTTONEAREST);
            if GetMonitorInfoW(nearest, &mut screen) == 0 {
                return None;
            }
            // The system keeps an invisible frame around the picture.
            let width = width + (now.right - now.left) - inside.right;
            let height = height + (now.bottom - now.top) - inside.bottom;
            Some(within(&screen.rcWork, width, height, hold, (x, y)))
        }
    }

    pub fn within(area: &RECT, width: i32, height: i32, hold: Hold, (x, y): Spot) -> RECT {
        let (left, top) = match hold {
            Hold::Bottom => (x - width / 2, y - height),
            Hold::Corner => (x, y),
        };
        let left = left.min(area.right - width).max(area.left);
        let top = top.min(area.bottom - height).max(area.top);
        RECT {
            left,
            top,
            right: left + width,
            bottom: top + height,
        }
    }

    /// The system draws no line around it.
    static NO_COLOR: u32 = 0xFFFF_FFFE;

    pub fn put(handle: isize, edges: RECT) {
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

    #[cfg(test)]
    mod tests {
        use super::*;

        #[test]
        fn a_window_stays_on_the_screen() {
            let area = RECT {
                left: -1000,
                top: 0,
                right: 0,
                bottom: 800,
            };
            let put = |hold, spot| {
                let edges = within(&area, 200, 100, hold, spot);
                (edges.left, edges.top, held(&edges, hold))
            };
            assert_eq!(put(Hold::Bottom, (-500, 800)), (-600, 700, (-500, 800)));
            assert_eq!(put(Hold::Corner, (-500, 30)), (-500, 30, (-500, 30)));
            // A screen that is gone, or an edge.
            assert_eq!(put(Hold::Bottom, (3000, 20)), (-200, 0, (-100, 100)));
            assert_eq!(put(Hold::Corner, (-3000, 5000)), (-1000, 700, (-1000, 700)));
        }
    }
}
