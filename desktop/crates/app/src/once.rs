//! Starting JARVIS again brings the window forward that is there already.

#[cfg(windows)]
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
#[cfg(windows)]
use std::thread::JoinHandle;

/// Held by the window that is there. Dropped as soon as it begins to close, so
/// that a new start is not sent to it.
pub struct Only {
    #[cfg(windows)]
    waiting: Option<(isize, Arc<AtomicBool>, JoinHandle<()>)>,
}

/// None when another window of this profile was there, and has been called.
/// `called` runs, on a thread of its own, whenever somebody starts another.
#[cfg(not(windows))]
pub fn claim(_: impl Fn() + Send + 'static) -> Option<Only> {
    Some(Only {})
}

#[cfg(windows)]
pub fn claim(called: impl Fn() + Send + 'static) -> Option<Only> {
    claim_as(&name(), called)
}

#[cfg(windows)]
fn name() -> String {
    use std::hash::{DefaultHasher, Hash, Hasher};
    let mut hash = DefaultHasher::new();
    crate::places::folder().hash(&mut hash);
    format!("Local\\JARVIS-window-{:016x}", hash.finish())
}

#[cfg(windows)]
fn claim_as(name: &str, called: impl Fn() + Send + 'static) -> Option<Only> {
    use std::ptr::null;
    use windows_sys::Win32::Foundation::{
        CloseHandle, ERROR_ALREADY_EXISTS, GetLastError, WAIT_OBJECT_0,
    };
    use windows_sys::Win32::System::Threading::{
        CreateEventW, INFINITE, SetEvent, WaitForSingleObject,
    };
    let name: Vec<u16> = name.encode_utf16().chain([0]).collect();
    // SAFETY: the name ends with a zero and outlives the call.
    let (event, there) = unsafe {
        let event = CreateEventW(null(), 0, 0, name.as_ptr());
        (event, GetLastError() == ERROR_ALREADY_EXISTS)
    };
    if event.is_null() {
        // Better two windows than none.
        return Some(Only { waiting: None });
    }
    if there {
        // SAFETY: the handle was opened above and is not used afterwards.
        unsafe {
            SetEvent(event);
            CloseHandle(event);
        }
        return None;
    }
    let event = event as isize;
    let over = Arc::new(AtomicBool::new(false));
    let ending = over.clone();
    let thread = std::thread::spawn(move || {
        // SAFETY: only this thread closes the handle, after the last wait.
        while unsafe { WaitForSingleObject(event as _, INFINITE) } == WAIT_OBJECT_0
            && !ending.load(Ordering::Acquire)
        {
            called();
        }
        unsafe { CloseHandle(event as _) };
    });
    Some(Only {
        waiting: Some((event, over, thread)),
    })
}

#[cfg(windows)]
impl Drop for Only {
    fn drop(&mut self) {
        if let Some((event, over, thread)) = self.waiting.take() {
            over.store(true, Ordering::Release);
            // SAFETY: the thread closes it only after it was woken by this.
            unsafe { windows_sys::Win32::System::Threading::SetEvent(event as _) };
            let _ = thread.join();
        }
    }
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;
    use std::sync::mpsc::channel;
    use std::time::Duration;

    #[test]
    fn a_second_start_calls_the_first() {
        let name = format!("Local\\JARVIS-test-{}", std::process::id());
        let (call, calls) = channel();
        let first = claim_as(&name, move || call.send(()).unwrap()).unwrap();
        assert!(claim_as(&name, || {}).is_none());
        calls.recv_timeout(Duration::from_secs(5)).unwrap();
        drop(first);
        assert!(calls.recv().is_err(), "closing is not a call");
        assert!(claim_as(&name, || {}).is_some());
    }
}
