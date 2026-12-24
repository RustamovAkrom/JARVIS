//! What each system does differently. Windows for now; elsewhere the window
//! grows downwards, and motion is not reduced.

use gpui_kit::{Pixels, Size, Window};

/// Changes the size of the window so that the middle of its lower edge stays
/// where it is, without taking the focus. The change happens after the
/// returned function is called, which must not be while the window is in use:
/// Windows answers at once by calling into it.
pub fn resize_upwards(window: &mut Window, size: Size<Pixels>) -> impl FnOnce() + 'static {
    #[cfg(windows)]
    {
        let scale = window.scale_factor();
        let handle = windows::handle(window);
        let pixels = |length: Pixels| (f32::from(length) * scale).ceil() as i32;
        let (width, height) = (pixels(size.width), pixels(size.height));
        move || {
            if let Some(handle) = handle {
                windows::resize_upwards(handle, width, height);
            }
        }
    }
    #[cfg(not(windows))]
    {
        window.resize(size);
        || {}
    }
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

    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use windows_sys::Win32::Foundation::{HWND, RECT};
    use windows_sys::Win32::Graphics::Gdi::{
        GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromWindow,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        GetClientRect, GetWindowRect, SPI_GETCLIENTAREAANIMATION, SWP_NOACTIVATE, SWP_NOZORDER,
        SetWindowPos, SystemParametersInfoW,
    };

    pub fn handle(window: &gpui_kit::Window) -> Option<isize> {
        match HasWindowHandle::window_handle(window).ok()?.as_raw() {
            RawWindowHandle::Win32(handle) => Some(handle.hwnd.get()),
            _ => None,
        }
    }

    pub fn resize_upwards(handle: isize, width: i32, height: i32) {
        let handle = handle as HWND;
        let (mut now, mut inside) = (RECT::default(), RECT::default());
        let mut screen = MONITORINFO {
            cbSize: size_of::<MONITORINFO>() as u32,
            ..Default::default()
        };
        // SAFETY: the handle is a window of this thread; a closed one makes the
        // calls fail, which is checked. The structures outlive the calls.
        unsafe {
            if GetWindowRect(handle, &mut now) == 0
                || GetClientRect(handle, &mut inside) == 0
                || GetMonitorInfoW(
                    MonitorFromWindow(handle, MONITOR_DEFAULTTONEAREST),
                    &mut screen,
                ) == 0
            {
                return;
            }
            // The system keeps an invisible frame around the picture.
            let width = width + (now.right - now.left) - inside.right;
            let height = height + (now.bottom - now.top) - inside.bottom;
            let area = screen.rcWork;
            // Near an edge it moves in rather than leaving the screen.
            let left = ((now.left + now.right - width) / 2)
                .min(area.right - width)
                .max(area.left);
            let top = (now.bottom - height)
                .min(area.bottom - height)
                .max(area.top);
            SetWindowPos(
                handle,
                null_mut(),
                left,
                top,
                width,
                height,
                SWP_NOACTIVATE | SWP_NOZORDER,
            );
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
