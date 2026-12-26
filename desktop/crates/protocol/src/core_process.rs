//! Starts the Python core and ends it together with the interface.

use std::fs::File;
use std::io::{self, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::time::{Duration, Instant};

pub struct Launch {
    /// Program and arguments, for example `python -m jarvis_core --connect`.
    pub program: PathBuf,
    pub arguments: Vec<String>,
    pub folder: PathBuf,
    /// Receives what the core prints. The core keeps its own log besides.
    pub log: Option<File>,
}

pub struct CoreProcess {
    child: Child,
    // The core ends when this closes, also when the interface crashes.
    stdin: Option<ChildStdin>,
    pub endpoint: String,
    pub secret: String,
}

impl CoreProcess {
    pub fn start(launch: Launch) -> io::Result<CoreProcess> {
        let endpoint = format!("jarvis-{}", random_hex::<8>()?);
        let secret = random_hex::<32>()?;
        let (out, err) = match launch.log {
            Some(file) => (file.try_clone()?.into(), file.into()),
            None => (Stdio::null(), Stdio::null()),
        };
        let mut command = Command::new(&launch.program);
        command
            .args(&launch.arguments)
            .current_dir(&launch.folder)
            .env("PYTHONUNBUFFERED", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .stdin(Stdio::piped())
            .stdout(out)
            .stderr(err);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            command.creation_flags(CREATE_NO_WINDOW);
        }
        let mut child = command.spawn()?;
        let mut stdin = child.stdin.take().expect("stdin was asked for");
        // On stdin and not as an argument: arguments are visible to others.
        // The number lets the core recognise our window as its own.
        let pid = std::process::id();
        writeln!(
            stdin,
            r#"{{"endpoint":"{endpoint}","secret":"{secret}","pid":{pid}}}"#
        )?;
        stdin.flush()?;
        Ok(CoreProcess {
            child,
            stdin: Some(stdin),
            endpoint,
            secret,
        })
    }

    /// The exit code once it ended.
    pub fn ended(&mut self) -> Option<i32> {
        let status = self.child.try_wait().ok()??;
        Some(status.code().unwrap_or(-1))
    }

    /// Lets the core finish, then insists. True when it ended by itself.
    pub fn stop(&mut self, patience: Duration) -> bool {
        self.stdin = None;
        let until = Instant::now() + patience;
        while Instant::now() < until {
            if self.ended().is_some() {
                return true;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
        false
    }
}

fn random_hex<const BYTES: usize>() -> io::Result<String> {
    let mut bytes = [0u8; BYTES];
    getrandom::fill(&mut bytes).map_err(|error| io::Error::other(error.to_string()))?;
    Ok(bytes.iter().map(|byte| format!("{byte:02x}")).collect())
}
