//! The private endpoint: a named pipe on Windows, a Unix socket elsewhere.

#[cfg(windows)]
pub use windows::{Stream, connect};

#[cfg(unix)]
pub use unix::{Stream, connect};

#[cfg(windows)]
mod windows {
    use std::fs::{File, OpenOptions};
    use std::io::{self, Read, Write};
    use std::os::windows::fs::OpenOptionsExt;
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use std::ptr::{null, null_mut};
    use std::sync::Arc;

    use windows_sys::Win32::Foundation::{ERROR_BROKEN_PIPE, ERROR_IO_PENDING, GetLastError};
    use windows_sys::Win32::Storage::FileSystem::{
        FILE_FLAG_OVERLAPPED, ReadFile, SECURITY_IDENTIFICATION, WriteFile,
    };
    use windows_sys::Win32::System::IO::{GetOverlappedResult, OVERLAPPED};
    use windows_sys::Win32::System::Threading::CreateEventW;

    // Overlapped, because on an ordinary handle a write waits for the read that
    // another thread has started, and that one waits for the core to speak.
    #[derive(Clone)]
    pub struct Stream(Arc<File>);

    pub fn connect(name: &str) -> io::Result<Stream> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .custom_flags(FILE_FLAG_OVERLAPPED)
            // The server may learn who we are but not act as us.
            .security_qos_flags(SECURITY_IDENTIFICATION)
            .open(format!(r"\\.\pipe\{name}"))?;
        Ok(Stream(Arc::new(file)))
    }

    impl Stream {
        /// Starts one operation and waits for it. `start` gets the structure
        /// that must stay in place until then, which it does: we do not return.
        fn transfer(&self, start: impl FnOnce(*mut OVERLAPPED) -> i32) -> io::Result<usize> {
            // SAFETY: creates an unnamed event; the result is checked.
            let event = unsafe { CreateEventW(null(), 1, 0, null()) };
            if event.is_null() {
                return Err(io::Error::last_os_error());
            }
            // SAFETY: a new handle nobody else owns.
            let _event = unsafe { OwnedHandle::from_raw_handle(event) };
            let mut state = OVERLAPPED {
                hEvent: event,
                ..Default::default()
            };
            // SAFETY: only reads the error of the call right before it.
            if start(&mut state) == 0 && unsafe { GetLastError() } != ERROR_IO_PENDING {
                return Err(io::Error::last_os_error());
            }
            let mut moved = 0;
            // SAFETY: the handle and `state` belong to the operation started above.
            let done =
                unsafe { GetOverlappedResult(self.0.as_raw_handle(), &state, &mut moved, 1) };
            if done == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(moved as usize)
        }
    }

    impl Read for Stream {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            let size = buffer.len().min(64 * 1024) as u32;
            let handle = self.0.as_raw_handle();
            // SAFETY: `buffer` outlives the operation, `transfer` waits for it.
            let read = self.transfer(|state| unsafe {
                ReadFile(handle, buffer.as_mut_ptr(), size, null_mut(), state)
            });
            match read {
                Err(error) if error.raw_os_error() == Some(ERROR_BROKEN_PIPE as i32) => Ok(0),
                other => other,
            }
        }
    }

    impl Write for Stream {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            let size = buffer.len().min(64 * 1024) as u32;
            let handle = self.0.as_raw_handle();
            // SAFETY: as in `read`.
            self.transfer(|state| unsafe {
                WriteFile(handle, buffer.as_ptr(), size, null_mut(), state)
            })
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
}

#[cfg(unix)]
mod unix {
    use std::io::{self, Read, Write};
    use std::os::unix::net::UnixStream;
    use std::path::PathBuf;
    use std::sync::Arc;

    #[derive(Clone)]
    pub struct Stream(Arc<UnixStream>);

    /// The same place as `_path` in core/system/endpoint.py.
    pub fn connect(name: &str) -> io::Result<Stream> {
        let base = std::env::var_os("XDG_RUNTIME_DIR")
            .filter(|value| !value.is_empty())
            .map_or_else(std::env::temp_dir, PathBuf::from);
        // SAFETY: getuid cannot fail and has no conditions.
        let folder = base.join(format!("jarvis-{}", unsafe { libc::getuid() }));
        let name: String = name.chars().take(40).collect();
        let stream = UnixStream::connect(folder.join(format!("{name}.sock")))?;
        Ok(Stream(Arc::new(stream)))
    }

    impl Read for Stream {
        fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
            (&*self.0).read(buffer)
        }
    }

    impl Write for Stream {
        fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
            (&*self.0).write(buffer)
        }

        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
}
