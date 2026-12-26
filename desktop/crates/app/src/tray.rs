//! The picture beside the clock, while the windows of JARVIS are away or not.
//! It always tells whether JARVIS listens, and from there he can be called back,
//! silenced, stopped and closed. Windows for now; elsewhere there is none, and
//! then closing the window ends the program as before.

/// What was chosen there.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[cfg_attr(not(windows), allow(dead_code))]
pub enum Choice {
    /// A press on the picture itself.
    Turn,
    Show,
    Microphone,
    StopAll,
    Settings,
    Tour,
    Quit,
}

/// The colour of the picture.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Light {
    /// He hears, thinks or speaks.
    On,
    /// Asleep, or the microphone is off.
    Off,
    /// Needs the person.
    Needed,
}

#[derive(Debug, Clone, PartialEq, Eq)]
#[cfg_attr(not(windows), allow(dead_code))]
pub struct Shown {
    pub light: Light,
    pub tip: String,
    pub menu: Vec<(Choice, String)>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Order {
    Show(Shown),
    /// A short notice of the system beside the picture.
    Tell(String),
    End,
}

pub struct Tray(Box<dyn Fn(Order)>);

impl Tray {
    pub fn give(&self, order: Order) {
        (self.0)(order);
    }

    #[cfg(test)]
    pub fn that(takes: impl Fn(Order) + 'static) -> Tray {
        Tray(Box::new(takes))
    }
}

impl Drop for Tray {
    fn drop(&mut self) {
        self.give(Order::End);
    }
}

/// None where the system has no such place, or does not give it.
pub fn start(first: Shown, chosen: async_channel::Sender<Choice>) -> Option<Tray> {
    #[cfg(windows)]
    return windows::start(first, chosen).map(|give| Tray(Box::new(give)));
    #[cfg(not(windows))]
    {
        let _ = (first, chosen);
        None
    }
}

/// A ring with a point in it, blue green red alpha for each pixel, rows from
/// the top. Told apart by shape as well as by colour.
#[cfg_attr(not(windows), allow(dead_code))]
fn picture(side: usize, light: Light) -> Vec<u8> {
    let (color, inner) = match light {
        Light::On => ([0xE6, 0xD2, 0x3C], 0.42),
        Light::Off => ([0xA0, 0xA0, 0xA0], 0.0),
        Light::Needed => ([0x2E, 0xA8, 0xFF], 0.62),
    };
    let half = side as f32 / 2.0;
    // How much of a pixel lies within this distance from the middle.
    let within = |radius: f32, far: f32| (radius * half - far + 0.5).clamp(0.0, 1.0);
    let mut pixels = Vec::with_capacity(side * side * 4);
    for y in 0..side {
        for x in 0..side {
            let from_middle = |at: usize| at as f32 + 0.5 - half;
            let far = from_middle(x).hypot(from_middle(y));
            let ring = within(0.96, far) - within(0.76, far);
            let part = if inner > 0.0 { within(inner, far) } else { 0.0 };
            let [blue, green, red] = color;
            pixels.extend([blue, green, red, (ring.max(part) * 255.0) as u8]);
        }
    }
    pixels
}

#[cfg(windows)]
mod windows {
    use std::ptr::{null, null_mut};
    use std::sync::{Mutex, OnceLock, PoisonError, mpsc};
    use std::thread;

    use super::{Choice, Order, Shown, picture};
    use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, WPARAM};
    use windows_sys::Win32::UI::Shell::{
        NIF_ICON, NIF_INFO, NIF_MESSAGE, NIF_SHOWTIP, NIF_TIP, NIIF_NOSOUND,
        NIIF_RESPECT_QUIET_TIME, NIM_ADD, NIM_DELETE, NIM_MODIFY, NIM_SETVERSION, NIN_SELECT,
        NOTIFYICON_VERSION_4, NOTIFYICONDATAW, Shell_NotifyIconW,
    };
    use windows_sys::Win32::UI::WindowsAndMessaging::{
        AppendMenuW, CreateIcon, CreatePopupMenu, CreateWindowExW, DefWindowProcW, DestroyIcon,
        DestroyMenu, DestroyWindow, DispatchMessageW, GetCursorPos, GetMessageW, GetSystemMetrics,
        MF_SEPARATOR, MF_STRING, MSG, PostMessageW, PostQuitMessage, RegisterClassW,
        RegisterWindowMessageW, SM_CXSMICON, SetForegroundWindow, TPM_NONOTIFY, TPM_RETURNCMD,
        TPM_RIGHTBUTTON, TrackPopupMenu, WM_APP, WM_CONTEXTMENU, WM_DESTROY, WM_NULL, WNDCLASSW,
    };

    /// From the picture, and from the rest of the program.
    const PRESSED: u32 = WM_APP + 1;
    const ORDERED: u32 = WM_APP + 2;
    /// A press of Enter or the space bar on it.
    const BY_KEY: u32 = NIN_SELECT + 1;

    struct Desk {
        chosen: async_channel::Sender<Choice>,
        orders: Mutex<Vec<Order>>,
        shown: Mutex<Shown>,
        /// Sent by the taskbar when it starts anew: it has forgotten everyone.
        anew: u32,
    }

    /// The system calls `answer` without anything of ours. One for a program.
    static DESK: OnceLock<Desk> = OnceLock::new();

    fn wide(text: &str) -> Vec<u16> {
        text.encode_utf16().chain([0]).collect()
    }

    /// As much as there is room for, never half a character, zero at the end.
    fn copy(text: &str, to: &mut [u16]) {
        let mut at = 0;
        for letter in text.chars() {
            if at + letter.len_utf16() >= to.len() {
                break;
            }
            at += letter.encode_utf16(&mut to[at..]).len();
        }
        to[at] = 0;
    }

    fn about(window: HWND) -> NOTIFYICONDATAW {
        NOTIFYICONDATAW {
            cbSize: size_of::<NOTIFYICONDATAW>() as u32,
            hWnd: window,
            uID: 1,
            ..Default::default()
        }
    }

    /// Puts it there or changes it.
    fn draw(window: HWND, shown: &Shown, how: u32) -> bool {
        // SAFETY: the picture has as many pixels as is said; the system copies it
        // before the icon is destroyed. All structures outlive the calls.
        unsafe {
            let side = GetSystemMetrics(SM_CXSMICON).clamp(16, 128) as usize;
            let (mask, colors) = (vec![0u8; side * side], picture(side, shown.light));
            let length = side as i32;
            let icon = CreateIcon(
                null_mut(),
                length,
                length,
                1,
                32,
                mask.as_ptr(),
                colors.as_ptr(),
            );
            let mut data = about(window);
            data.uFlags = NIF_ICON | NIF_MESSAGE | NIF_TIP | NIF_SHOWTIP;
            data.uCallbackMessage = PRESSED;
            data.hIcon = icon;
            copy(&shown.tip, &mut data.szTip);
            let done = Shell_NotifyIconW(how, &data) != 0;
            if done && how == NIM_ADD {
                data.Anonymous.uVersion = NOTIFYICON_VERSION_4;
                Shell_NotifyIconW(NIM_SETVERSION, &data);
            }
            DestroyIcon(icon);
            done
        }
    }

    fn tell(window: HWND, text: &str) {
        let mut data = about(window);
        data.uFlags = NIF_INFO;
        data.dwInfoFlags = NIIF_NOSOUND | NIIF_RESPECT_QUIET_TIME;
        copy("JARVIS", &mut data.szInfoTitle);
        copy(text, &mut data.szInfo);
        // SAFETY: `data` outlives the call.
        unsafe { Shell_NotifyIconW(NIM_MODIFY, &data) };
    }

    fn menu(window: HWND, desk: &Desk) {
        // Not held while the menu is open: the state may change meanwhile.
        let rows = lock(&desk.shown).menu.clone();
        let mut at = POINT::default();
        // SAFETY: texts and structures outlive the calls; the menu is destroyed.
        let picked = unsafe {
            let menu = CreatePopupMenu();
            for (number, (choice, text)) in rows.iter().enumerate() {
                if *choice == Choice::Quit {
                    AppendMenuW(menu, MF_SEPARATOR, 0, null());
                }
                AppendMenuW(menu, MF_STRING, number + 1, wide(text).as_ptr());
            }
            GetCursorPos(&mut at);
            // Without these two the menu stays when one presses beside it.
            SetForegroundWindow(window);
            let flags = TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON;
            let picked = TrackPopupMenu(menu, flags, at.x, at.y, 0, window, null());
            PostMessageW(window, WM_NULL, 0, 0);
            DestroyMenu(menu);
            picked as usize
        };
        if let Some((choice, _)) = picked.checked_sub(1).and_then(|number| rows.get(number)) {
            let _ = desk.chosen.try_send(*choice);
        }
    }

    fn lock<T>(what: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
        what.lock().unwrap_or_else(PoisonError::into_inner)
    }

    unsafe extern "system" fn answer(
        window: HWND,
        message: u32,
        first: WPARAM,
        second: LPARAM,
    ) -> LRESULT {
        let Some(desk) = DESK.get() else {
            // SAFETY: passed on as it came.
            return unsafe { DefWindowProcW(window, message, first, second) };
        };
        match message {
            PRESSED => match second as u32 & 0xFFFF {
                NIN_SELECT | BY_KEY => {
                    let _ = desk.chosen.try_send(Choice::Turn);
                }
                WM_CONTEXTMENU => menu(window, desk),
                _ => {}
            },
            ORDERED => {
                let orders = std::mem::take(&mut *lock(&desk.orders));
                for order in orders {
                    match order {
                        Order::Show(shown) => {
                            draw(window, &shown, NIM_MODIFY);
                            *lock(&desk.shown) = shown;
                        }
                        Order::Tell(text) => tell(window, &text),
                        // SAFETY: our own window, on its own thread.
                        Order::End => unsafe {
                            DestroyWindow(window);
                        },
                    }
                }
            }
            // SAFETY: `about` outlives the call.
            WM_DESTROY => unsafe {
                Shell_NotifyIconW(NIM_DELETE, &about(window));
                PostQuitMessage(0);
            },
            _ if message == desk.anew => {
                draw(window, &lock(&desk.shown), NIM_ADD);
            }
            // SAFETY: passed on as it came.
            _ => return unsafe { DefWindowProcW(window, message, first, second) },
        }
        0
    }

    pub fn start(
        first: Shown,
        chosen: async_channel::Sender<Choice>,
    ) -> Option<impl Fn(Order) + 'static> {
        let (ready, started) = mpsc::channel();
        thread::spawn(move || {
            let name = wide("JarvisTray");
            // SAFETY: the name and the class outlive the calls. The window is
            // never shown; it only receives messages, on this thread.
            unsafe {
                let anew = RegisterWindowMessageW(wide("TaskbarCreated").as_ptr());
                let desk = Desk {
                    chosen,
                    orders: Mutex::default(),
                    shown: Mutex::new(first.clone()),
                    anew,
                };
                if DESK.set(desk).is_err() {
                    return;
                }
                let class = WNDCLASSW {
                    lpfnWndProc: Some(answer),
                    lpszClassName: name.as_ptr(),
                    ..Default::default()
                };
                RegisterClassW(&class);
                let window = CreateWindowExW(
                    0,
                    name.as_ptr(),
                    name.as_ptr(),
                    0,
                    0,
                    0,
                    0,
                    0,
                    null_mut(),
                    null_mut(),
                    null_mut(),
                    null(),
                );
                if window.is_null() || !draw(window, &first, NIM_ADD) {
                    return;
                }
                let _ = ready.send(window as isize);
                let mut message = MSG::default();
                while GetMessageW(&mut message, null_mut(), 0, 0) > 0 {
                    DispatchMessageW(&message);
                }
            }
        });
        // Nothing comes when it could not be put there.
        let window = started.recv().ok()?;
        Some(move |order| {
            if let Some(desk) = DESK.get() {
                lock(&desk.orders).push(order);
                // SAFETY: a window that is gone makes the call fail.
                unsafe { PostMessageW(window as HWND, ORDERED, 0, 0) };
            }
        })
    }

    #[cfg(test)]
    mod tests {
        #[test]
        fn a_long_text_is_cut_between_characters() {
            let mut room = [7u16; 4];
            super::copy("ab🙂c", &mut room);
            assert_eq!(room[..3], [97, 98, 0]);
            super::copy("JARVIS", &mut room);
            assert_eq!(room, [74, 65, 82, 0]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_state_has_a_shape_of_its_own() {
        let middle = |light| {
            let pixels = picture(16, light);
            assert_eq!(pixels.len(), 16 * 16 * 4);
            // Nothing in the corner, the ring at the edge.
            assert_eq!(pixels[3], 0);
            assert!(pixels[(8 * 16 + 1) * 4 + 3] > 0);
            pixels.chunks(4).filter(|pixel| pixel[3] > 200).count()
        };
        let (on, off) = (middle(Light::On), middle(Light::Off));
        assert!(off < on && on < middle(Light::Needed));
    }
}
