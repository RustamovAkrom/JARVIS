//! The interface's side of the connection to the JARVIS core.
//!
//! The core is Python and does everything; this crate only carries messages.
//! The other side, and the description of the format, is `core/ipc`.

mod client;
mod core_process;
#[rustfmt::skip]
mod generated;
mod transport;

pub use client::{Client, Events, Received};
pub use core_process::{CoreProcess, Launch};
pub use generated::*;
