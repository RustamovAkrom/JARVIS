//! Keeps the core running and connected, away from the window's thread.

use std::collections::HashMap;
use std::fs::File;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use jarvis_protocol::{
    Client, Command, CoreProcess, ErrorCode, Event, Events, Launch, Problem, Received,
};

use crate::update::News;

/// What the window learns.
#[derive(Debug, Clone, PartialEq)]
pub enum Update {
    Event(Event),
    /// The core did not do this.
    Refused(Command, Problem),
    Starting,
    Stopped(Reason),
    /// The person told JARVIS to go, and it went.
    Left,
    /// About a newer version of the program, from update.rs.
    Version(News),
    /// JARVIS was started once more: this window is the one to be seen.
    Called,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    /// There is no JARVIS beside this program.
    NotFound,
    /// No model or key has been chosen yet.
    NotSetUp,
    /// Another JARVIS uses this profile.
    AlreadyRunning,
    /// It keeps failing, or was closed.
    Failed,
}

enum Input {
    Command(Command),
    Received(Received),
    Lost,
    Quit,
}

#[derive(Clone)]
pub struct Link(Sender<Input>);

impl Link {
    pub fn send(&self, command: Command) {
        // The other end is only gone while the program closes.
        let _ = self.0.send(Input::Command(command));
    }

    /// Without a core: what is sent comes out of the returned function.
    #[cfg(test)]
    pub fn unconnected() -> (Link, impl Fn() -> Vec<Command>) {
        let (sender, inputs) = channel();
        let sent = move || {
            let commands = inputs.try_iter().filter_map(|input| match input {
                Input::Command(command) => Some(command),
                _ => None,
            });
            commands.collect()
        };
        (Link(sender), sent)
    }

    pub fn quit(&self) {
        let _ = self.0.send(Input::Quit);
    }
}

/// How often a core that fails at once is started again.
const ATTEMPTS: u32 = 3;
const START_PATIENCE: Duration = Duration::from_secs(60);
const STOP_PATIENCE: Duration = Duration::from_secs(10);
const RETRY_AFTER: Duration = Duration::from_millis(200);

/// Starts working at once. The thread ends after `quit`, when the core has.
pub fn start(updates: async_channel::Sender<Update>) -> (Link, JoinHandle<()>) {
    let (sender, inputs) = channel();
    let link = Link(sender.clone());
    let worker = thread::spawn(move || {
        let mut failures = 0;
        loop {
            let _ = updates.send_blocking(Update::Starting);
            let began = Instant::now();
            match serve(&updates, &sender, &inputs) {
                End::Quit => return,
                End::Left => {
                    let _ = updates.send_blocking(Update::Left);
                    return;
                }
                End::Stopped(Reason::Failed) => {
                    failures = if began.elapsed() > START_PATIENCE {
                        1
                    } else {
                        failures + 1
                    };
                    if failures < ATTEMPTS {
                        thread::sleep(Duration::from_secs(1));
                        continue;
                    }
                }
                End::Stopped(reason) => {
                    let _ = updates.send_blocking(Update::Stopped(reason));
                    if !wait_for_restart(&inputs) {
                        return;
                    }
                    failures = 0;
                    continue;
                }
            }
            let _ = updates.send_blocking(Update::Stopped(Reason::Failed));
            if !wait_for_restart(&inputs) {
                return;
            }
            failures = 0;
        }
    });
    (link, worker)
}

/// Any request of the person is a reason to try again. False means quit.
fn wait_for_restart(inputs: &Receiver<Input>) -> bool {
    loop {
        match inputs.recv() {
            Ok(Input::Command(_)) => return true,
            Ok(Input::Quit) | Err(_) => return false,
            Ok(_) => {}
        }
    }
}

enum End {
    Quit,
    Left,
    Stopped(Reason),
}

fn serve(
    updates: &async_channel::Sender<Update>,
    sender: &Sender<Input>,
    inputs: &Receiver<Input>,
) -> End {
    let Some(launch) = find_core() else {
        return End::Stopped(Reason::NotFound);
    };
    let Ok(mut core) = CoreProcess::start(launch) else {
        return End::Stopped(Reason::NotFound);
    };
    let (endpoint, secret) = (core.endpoint.clone(), core.secret.clone());
    let connected = Client::connect(&endpoint, &secret, START_PATIENCE, || {
        core.ended().is_none()
    });
    let Ok((mut client, events)) = connected else {
        return End::Stopped(why(&mut core));
    };
    let reader = forward(events, sender.clone());

    let mut sent = HashMap::new();
    let mut end = End::Stopped(Reason::Failed);
    while let Ok(input) = inputs.recv() {
        match input {
            Input::Command(command) => match client.send(&command) {
                Ok(id) => {
                    sent.insert(id, command);
                }
                Err(_) => {
                    // `Lost` follows; the request must not vanish with it.
                    let _ = sender.send(Input::Command(command));
                    thread::sleep(Duration::from_millis(20));
                }
            },
            Input::Received(Received::Event(event)) => {
                let _ = updates.send_blocking(Update::Event(event));
            }
            Input::Received(Received::Done(id)) => {
                sent.remove(&id);
            }
            Input::Received(Received::Failed(id, problem)) => {
                let Some(command) = sent.remove(&id) else {
                    continue;
                };
                if problem.code == ErrorCode::NotReady {
                    let again = sender.clone();
                    thread::spawn(move || {
                        thread::sleep(RETRY_AFTER);
                        let _ = again.send(Input::Command(command));
                    });
                } else {
                    let _ = updates.send_blocking(Update::Refused(command, problem));
                }
            }
            // From a newer core, or a mistake; it must be possible to find out.
            Input::Received(Received::Unknown(name)) => eprintln!("not understood: {name}"),
            Input::Lost => break,
            Input::Quit => {
                end = End::Quit;
                break;
            }
        }
    }
    let known = why_ended(&end, &mut core);
    core.stop(STOP_PATIENCE);
    let _ = reader.join();
    // The connection ends a moment before the program: only now is it known.
    if core.ended() == Some(LEFT) {
        return End::Left;
    }
    // The reader's last word belongs to this connection, not to the next one.
    let kept: Vec<_> = inputs.try_iter().collect();
    for input in kept {
        match input {
            Input::Command(command) => {
                let _ = sender.send(Input::Command(command));
            }
            Input::Quit => return End::Quit,
            Input::Received(_) | Input::Lost => {}
        }
    }
    known.map_or(end, End::Stopped)
}

fn why_ended(end: &End, core: &mut CoreProcess) -> Option<Reason> {
    match end {
        End::Quit | End::Left => None,
        End::Stopped(_) => Some(why(core)),
    }
}

/// The exit codes are those of jarvis_core/__main__.py.
const LEFT: i32 = 4;

fn why(core: &mut CoreProcess) -> Reason {
    match core.ended() {
        Some(2) => Reason::NotSetUp,
        Some(3) => Reason::AlreadyRunning,
        _ => Reason::Failed,
    }
}

fn forward(mut events: Events, sender: Sender<Input>) -> JoinHandle<()> {
    thread::spawn(move || {
        while let Ok(received) = events.next() {
            if sender.send(Input::Received(received)).is_err() {
                return;
            }
        }
        let _ = sender.send(Input::Lost);
    })
}

/// Whether the core of this copy starts and answers, for tools/build_release.py.
pub fn try_core() -> Result<(), String> {
    let launch = find_core().ok_or("there is no core")?;
    let mut core = CoreProcess::start(launch).map_err(|error| error.to_string())?;
    let (endpoint, secret) = (core.endpoint.clone(), core.secret.clone());
    // A computer that has just unpacked it may still be reading all of it.
    let patience = START_PATIENCE * 3;
    let connected = Client::connect(&endpoint, &secret, patience, || core.ended().is_none());
    let answer = match connected {
        Ok((_client, mut events)) => events.next().map_err(|error| format!("{error:?}")),
        Err(error) => Err(format!("{error:?}, ended: {:?}", core.ended())),
    };
    core.stop(STOP_PATIENCE);
    match answer? {
        Received::Event(Event::Snapshot { .. }) => Ok(()),
        other => Err(format!("unexpected: {other:?}")),
    }
}

/// The core of a release, beside this program.
pub fn packaged_core() -> Option<PathBuf> {
    let name = if cfg!(windows) {
        "jarvis-core.exe"
    } else {
        "jarvis-core"
    };
    let core = std::env::current_exe().ok()?.with_file_name(name);
    core.is_file().then_some(core)
}

/// Otherwise the project folder: around this program, or around the current folder.
fn find_core() -> Option<Launch> {
    let log = || std::env::var_os("JARVIS_CORE_LOG").and_then(|path| File::create(path).ok());
    if let Some(program) = packaged_core() {
        return Some(Launch {
            folder: program.parent()?.to_path_buf(),
            program,
            arguments: vec!["--connect".into()],
            log: log(),
        });
    }
    let program = std::env::current_exe().ok();
    let here = std::env::current_dir().ok();
    let folder = [program, here].into_iter().flatten().find_map(|start| {
        start
            .ancestors()
            .find(|folder| folder.join("jarvis_core/__main__.py").is_file())
            .map(Path::to_path_buf)
    })?;
    let python = std::env::var_os("JARVIS_PYTHON").map_or_else(
        || {
            folder.join(if cfg!(windows) {
                ".venv/Scripts/python.exe"
            } else {
                ".venv/bin/python"
            })
        },
        PathBuf::from,
    );
    Some(Launch {
        program: python,
        arguments: ["-m", "jarvis_core", "--connect"].map(str::to_owned).into(),
        folder,
        log: log(),
    })
}
