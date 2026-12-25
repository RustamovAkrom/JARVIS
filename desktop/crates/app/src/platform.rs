//! What each system does differently. Windows for now; elsewhere the window
//! grows downwards, and motion is not reduced.

use gpui_kit::{App, Pixels, Size, Window};
use jarvis_protocol::Corners;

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
#[cfg_attr(not(windows), allow(dead_code))]
pub struct Wish {
    pub hold: Hold,
    /// Of the held part. None is where it is now.
    pub home: Option<Spot>,
    /// Look for a free place among these when `home` is taken or unknown.
    pub clear_of: Option<Vec<Area>>,
    /// Between windows, and to the edge of the screen, when looking for one.
    pub gap: Pixels,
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
        let place =
            handle.and_then(|handle| windows::fit(handle, width, height, pixels(wish.gap), wish));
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

/// Whether the system can blur what lies behind a window, and tones it so that
/// a text over it can be read. Older Windows only blurs.
pub fn has_glass() -> bool {
    #[cfg(windows)]
    return windows::build() >= 22621;
    #[cfg(not(windows))]
    cfg!(target_os = "macos")
}

/// The corners and the edge of a window that is glass, or is not any more. To
/// be called like that of `resize`.
pub fn glass(window: &Window, on: bool, corners: Corners) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    let handle = windows::handle(window);
    #[cfg(not(windows))]
    let _ = (window, on, corners);
    move || {
        #[cfg(windows)]
        if let Some(handle) = handle {
            windows::glass(handle, on, corners);
        }
    }
}

/// Takes the window from the screen, or brings it back without the focus. The
/// returned function does it; call it when nothing is being drawn.
pub fn away(window: &Window, away: bool) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    let handle = windows::handle(window);
    #[cfg(not(windows))]
    let _ = (window, away);
    move || {
        #[cfg(windows)]
        if let Some(handle) = handle {
            windows::away(handle, away);
        }
    }
}

/// Not to be seen, though it stands there and paints. Only on Windows, which is
/// where windows know their place.
pub fn veil(window: &Window, on: bool) {
    #[cfg(windows)]
    if let Some(handle) = windows::handle(window) {
        windows::veil(handle, on);
    }
    #[cfg(not(windows))]
    let _ = (window, on);
}

/// A window that is only a picture over others: every click goes through it.
/// To be called like that of `resize`.
pub fn overlay(window: &Window, edges: Area) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    let handle = windows::handle(window);
    #[cfg(not(windows))]
    let _ = (window, edges);
    move || {
        #[cfg(windows)]
        if let Some(handle) = handle {
            windows::overlay(handle, edges);
        }
    }
}

/// The whole screen that the window is on, also under the taskbar.
pub fn whole_screen(window: &Window) -> Option<Area> {
    #[cfg(windows)]
    return windows::whole_screen(windows::handle(window)?);
    #[cfg(not(windows))]
    {
        let _ = window;
        None
    }
}

/// Puts a window over everything at this place; it takes the clicks. To be
/// called like that of `resize`.
pub fn cover(window: &Window, edges: Area) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    let handle = windows::handle(window);
    #[cfg(not(windows))]
    let _ = (window, edges);
    move || {
        #[cfg(windows)]
        if let Some(handle) = handle {
            windows::put(handle, edges);
            windows::raise(handle, true);
        }
    }
}

/// The language that the person uses the system in, such as `ru`. The core
/// knows better, but only after a moment.
pub fn language() -> String {
    #[cfg(windows)]
    return windows::language();
    #[cfg(not(windows))]
    std::env::var("LANG").unwrap_or_default()
}

/// Changes whenever something is copied, in any program. None where this
/// cannot be watched.
pub fn copies() -> Option<u32> {
    #[cfg(windows)]
    return Some(windows::copies());
    #[cfg(not(windows))]
    None
}

/// Whether what was copied is nobody's business: a password manager marked it,
/// this program copied it, or a film, a game or a presentation fills the screen.
pub fn copied_quietly() -> bool {
    #[cfg(windows)]
    return windows::copied_quietly();
    #[cfg(not(windows))]
    true
}

/// Where the pointer is, in pixels of the screen.
pub fn pointer() -> Option<Spot> {
    #[cfg(windows)]
    return windows::pointer();
    #[cfg(not(windows))]
    None
}

/// The person went on with something else: pasted, pressed Escape, or pressed
/// the mouse. Only these keys are looked at, and only when this is called.
pub fn went_on() -> bool {
    #[cfg(windows)]
    return windows::went_on();
    #[cfg(not(windows))]
    false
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
    use std::sync::OnceLock;

    use super::{Hold, Wish};
    use crate::arrange::{Area, is_free, room};
    use crate::places::Spot;
    use jarvis_protocol::Corners;
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use windows_sys::Win32::Foundation::{HWND, POINT, RECT};
    use windows_sys::Win32::Globalization::GetUserDefaultUILanguage;
    use windows_sys::Win32::Graphics::Dwm::{
        DWMWA_BORDER_COLOR, DWMWA_CLOAK, DWMWA_USE_IMMERSIVE_DARK_MODE,
        DWMWA_WINDOW_CORNER_PREFERENCE, DwmSetWindowAttribute,
    };
    use windows_sys::Win32::Graphics::Gdi::{
        GetMonitorInfoW, HMONITOR, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint,
        MonitorFromWindow,
    };
    use windows_sys::Win32::System::DataExchange::{
        GetClipboardOwner, GetClipboardSequenceNumber, IsClipboardFormatAvailable,
        RegisterClipboardFormatW,
    };
    use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
        GetAsyncKeyState, ReleaseCapture, VK_CONTROL, VK_ESCAPE, VK_LBUTTON, VK_RBUTTON, VK_V,
    };
    use windows_sys::Win32::UI::Shell::{
        QUNS_BUSY, QUNS_PRESENTATION_MODE, QUNS_RUNNING_D3D_FULL_SCREEN,
        SHQueryUserNotificationState,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GWL_EXSTYLE, GWL_STYLE, GetCursorPos, GetWindowLongPtrW, GetWindowRect,
        GetWindowThreadProcessId, HTCAPTION, HWND_NOTOPMOST, HWND_TOPMOST, PostMessageW, SC_MOVE,
        SPI_GETCLIENTAREAANIMATION, SW_HIDE, SW_SHOWNOACTIVATE, SWP_FRAMECHANGED, SWP_NOACTIVATE,
        SWP_NOMOVE, SWP_NOSIZE, SWP_NOZORDER, SetWindowLongPtrW, SetWindowPos, ShowWindow,
        SystemParametersInfoW, WM_NCACTIVATE, WM_SYSCOMMAND, WS_CAPTION, WS_EX_LAYERED,
        WS_EX_TRANSPARENT, WS_EX_WINDOWEDGE, WS_POPUP,
    };

    pub fn copies() -> u32 {
        // SAFETY: it takes nothing and only reads a number.
        unsafe { GetClipboardSequenceNumber() }
    }

    pub fn copied_quietly() -> bool {
        /// Set by password managers and by the system for what must not be kept.
        const MARKS: [&str; 3] = [
            "ExcludeClipboardContentFromMonitorProcessing",
            "Clipboard Viewer Ignore",
            "CanIncludeInClipboardHistory",
        ];
        let marked = MARKS.iter().any(|name| {
            let name: Vec<u16> = name.encode_utf16().chain([0]).collect();
            // SAFETY: the name ends with a zero and outlives the call.
            unsafe { IsClipboardFormatAvailable(RegisterClipboardFormatW(name.as_ptr())) != 0 }
        });
        let mut process = 0;
        let mut state = 0;
        // SAFETY: both numbers outlive the calls; no owner is no window.
        unsafe {
            GetWindowThreadProcessId(GetClipboardOwner(), &mut process);
            SHQueryUserNotificationState(&mut state);
        }
        let filled = [
            QUNS_BUSY,
            QUNS_RUNNING_D3D_FULL_SCREEN,
            QUNS_PRESENTATION_MODE,
        ];
        marked || process == std::process::id() || filled.contains(&state)
    }

    pub fn pointer() -> Option<Spot> {
        let mut at = POINT::default();
        // SAFETY: `at` outlives the call.
        let known = unsafe { GetCursorPos(&mut at) } != 0;
        known.then_some((at.x, at.y))
    }

    pub fn went_on() -> bool {
        // SAFETY: any key may be asked about.
        let down = |key: u16| unsafe { GetAsyncKeyState(i32::from(key)) } < 0;
        let pasted = down(VK_V) && down(VK_CONTROL);
        pasted || down(VK_ESCAPE) || down(VK_LBUTTON) || down(VK_RBUTTON)
    }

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

    pub fn language() -> String {
        // SAFETY: it takes nothing and only reads a number.
        let id = unsafe { GetUserDefaultUILanguage() };
        // The lower ten bits are the language, the rest is the country.
        match id & 0x3ff {
            0x19 => "ru",
            0x43 => "uz",
            _ => "en",
        }
        .to_owned()
    }

    pub fn whole_screen(handle: isize) -> Option<Area> {
        // SAFETY: any handle is allowed; the nearest screen is the answer.
        let monitor = unsafe { MonitorFromWindow(handle as HWND, MONITOR_DEFAULTTONEAREST) };
        about(monitor).map(|screen| area(&screen.rcMonitor))
    }

    /// Without the taskbar.
    fn work_area(monitor: HMONITOR) -> Option<Area> {
        about(monitor).map(|screen| area(&screen.rcWork))
    }

    fn about(monitor: HMONITOR) -> Option<MONITORINFO> {
        let mut screen = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: a monitor that is gone makes the call fail; `screen` outlives it.
        let known = unsafe { GetMonitorInfoW(monitor, &mut screen) } != 0;
        known.then_some(screen)
    }

    /// The screen that the window is on.
    pub fn screen(handle: isize) -> Option<Area> {
        // SAFETY: any handle is allowed; the nearest screen is the answer.
        work_area(unsafe { MonitorFromWindow(handle as HWND, MONITOR_DEFAULTTONEAREST) })
    }

    /// The edges of the window with this much inside, on the screen nearest to
    /// its place.
    pub fn fit(handle: isize, width: i32, height: i32, gap: i32, wish: Wish) -> Option<Area> {
        let now = edges(handle)?;
        let (x, y) = wish.home.unwrap_or_else(|| wish.hold.of(&now));
        // SAFETY: any point is allowed; the nearest screen is the answer.
        let screen =
            work_area(unsafe { MonitorFromPoint(POINT { x, y }, MONITOR_DEFAULTTONEAREST) })?;
        // `put` takes the frame away, so the window is as large as its inside.
        let left = match wish.hold {
            Hold::Bottom => (x - width / 2, y - height),
            Hold::Corner => (x, y),
        };
        let place = Area::sized(left, (width, height)).inside(&screen);
        Some(match wish.clear_of {
            Some(others) if wish.home.is_none() || !is_free(&place, &others) => {
                let others: Vec<_> = others.into_iter().map(|one| one.wider(gap)).collect();
                let spot = room(&screen.wider(-gap), (width, height), &others);
                Area::sized(spot, (width, height))
            }
            _ => place,
        })
    }

    pub fn away(handle: isize, away: bool) {
        let how = if away { SW_HIDE } else { SW_SHOWNOACTIVATE };
        // SAFETY: a window that was closed meanwhile makes the call fail.
        unsafe { ShowWindow(handle as HWND, how) };
    }

    pub fn veil(handle: isize, on: bool) {
        let on = i32::from(on);
        // SAFETY: `on` is one number that outlives the call; a closed window
        // makes the call fail.
        unsafe {
            DwmSetWindowAttribute(
                handle as HWND,
                DWMWA_CLOAK as u32,
                (&raw const on).cast(),
                size_of::<i32>() as u32,
            );
        }
    }

    pub fn overlay(handle: isize, edges: Area) {
        // SAFETY: a window that was closed meanwhile makes the calls fail.
        unsafe {
            let more = GetWindowLongPtrW(handle as HWND, GWL_EXSTYLE);
            let through = (WS_EX_TRANSPARENT | WS_EX_LAYERED) as isize;
            SetWindowLongPtrW(handle as HWND, GWL_EXSTYLE, more | through);
        }
        put(handle, edges);
        raise(handle, true);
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
            // A frame would be a thin line in the empty margin around the card,
            // and a rim of glass around a card of glass.
            let style = GetWindowLongPtrW(handle as HWND, GWL_STYLE);
            SetWindowLongPtrW(
                handle as HWND,
                GWL_STYLE,
                (style & !(WS_CAPTION as isize)) | WS_POPUP as isize,
            );
            let more = GetWindowLongPtrW(handle as HWND, GWL_EXSTYLE);
            let more = more & !(WS_EX_WINDOWEDGE as isize);
            SetWindowLongPtrW(handle as HWND, GWL_EXSTYLE, more);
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

    /// The number of this Windows, asked once. The usual call answers with the
    /// version that the program says it was made for.
    pub fn build() -> u32 {
        #[repr(C)]
        struct Version {
            size: u32,
            major: u32,
            minor: u32,
            build: u32,
            platform: u32,
            pack: [u16; 128],
        }
        #[link(name = "ntdll")]
        unsafe extern "system" {
            fn RtlGetVersion(version: *mut Version) -> i32;
        }
        static BUILD: OnceLock<u32> = OnceLock::new();
        *BUILD.get_or_init(|| {
            let mut version = Version {
                size: size_of::<Version>() as u32,
                major: 0,
                minor: 0,
                build: 0,
                platform: 0,
                pack: [0; 128],
            };
            // SAFETY: the structure is OSVERSIONINFOW, and its size is given.
            unsafe { RtlGetVersion(&mut version) };
            version.build
        })
    }

    pub fn glass(handle: isize, on: bool, corners: Corners) {
        let shape: i32 = match (on, corners) {
            (false, _) => 0, // as the system likes
            (true, Corners::Square) => 1,
            (true, Corners::Round) => 2,
            (true, Corners::Soft) => 3,
        };
        // SAFETY: `shape` is one number that outlives the call; a closed window
        // makes the calls fail.
        unsafe {
            DwmSetWindowAttribute(
                handle as HWND,
                DWMWA_WINDOW_CORNER_PREFERENCE as u32,
                (&raw const shape).cast(),
                size_of::<i32>() as u32,
            );
            if on {
                // The system makes glass solid in a window that is not in use,
                // and ours never take the focus.
                PostMessageW(handle as HWND, WM_NCACTIVATE, 1, 0);
            }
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
