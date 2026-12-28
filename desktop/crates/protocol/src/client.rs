//! One connection: greeting, commands out, events in.

use std::io::{self, Read, Write};
use std::time::{Duration, Instant};

use serde::Deserialize;
use serde_json::{Value, json};

use crate::transport::{Stream, connect};
use crate::{Command, Event, MAJOR, MINOR, Problem};

const MAX_FRAME: usize = 4 * 1024 * 1024;

#[derive(Deserialize)]
struct Envelope {
    kind: String,
    #[serde(rename = "type")]
    name: String,
    id: i64,
    payload: Value,
}

/// What the core sent.
#[derive(Debug, Clone, PartialEq)]
// Each is passed on once and never kept in a list.
#[allow(clippy::large_enum_variant)]
pub enum Received {
    Event(Event),
    /// The command with this number was carried out.
    Done(i64),
    /// The command with this number was not.
    Failed(i64, Problem),
    /// From a newer core. Safe to ignore.
    Unknown(String),
}

/// Sends commands. Reading happens through the separate half, so neither waits
/// for the other.
pub struct Client {
    stream: Stream,
    last_id: i64,
}

impl Client {
    /// Waits until the core opens the endpoint, for at most `patience`.
    /// `alive` is asked meanwhile, so a core that ended is noticed at once.
    pub fn connect(
        endpoint: &str,
        secret: &str,
        patience: Duration,
        mut alive: impl FnMut() -> bool,
    ) -> io::Result<(Client, Events)> {
        let until = Instant::now() + patience;
        let stream = loop {
            match connect(endpoint) {
                Ok(stream) => break stream,
                Err(error) if Instant::now() >= until || !alive() => return Err(error),
                Err(_) => std::thread::sleep(Duration::from_millis(50)),
            }
        };
        let mut events = Events {
            stream: stream.clone(),
        };
        let mut client = Client { stream, last_id: 0 };
        client.send(&Command::Hello {
            major: MAJOR,
            minor: MINOR,
            secret: secret.to_owned(),
            client: "jarvis-desktop".to_owned(),
        })?;
        match events.next()? {
            Received::Done(_) => Ok((client, events)),
            Received::Failed(_, problem) => Err(io::Error::other(problem.message)),
            _ => Err(broken("the core did not greet back")),
        }
    }

    /// Returns the number the answer will carry.
    pub fn send(&mut self, command: &Command) -> io::Result<i64> {
        self.last_id += 1;
        write_frame(&mut self.stream, &encode(command, self.last_id)?)?;
        Ok(self.last_id)
    }
}

/// Receives. `next` waits, so give it a thread of its own.
pub struct Events {
    stream: Stream,
}

impl Events {
    #[allow(clippy::should_implement_trait)] // an error is not the end of a list
    pub fn next(&mut self) -> io::Result<Received> {
        decode(&read_frame(&mut self.stream)?)
    }
}

fn encode(command: &Command, id: i64) -> io::Result<Vec<u8>> {
    let mut body = serde_json::to_value(command)?;
    body["kind"] = json!("command");
    body["id"] = json!(id);
    Ok(serde_json::to_vec(&body)?)
}

fn decode(frame: &[u8]) -> io::Result<Received> {
    let envelope: Envelope = serde_json::from_slice(frame)?;
    Ok(match envelope.kind.as_str() {
        "ok" => Received::Done(envelope.id),
        "error" => Received::Failed(envelope.id, serde_json::from_value(envelope.payload)?),
        "event" => {
            let event = json!({"type": envelope.name, "payload": envelope.payload});
            match serde_json::from_value(event) {
                Ok(event) => Received::Event(event),
                Err(_) => Received::Unknown(envelope.name),
            }
        }
        _ => Received::Unknown(envelope.name),
    })
}

fn broken(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

fn write_frame(stream: &mut impl Write, body: &[u8]) -> io::Result<()> {
    if body.len() > MAX_FRAME {
        return Err(broken("the message is too large"));
    }
    let mut frame = (body.len() as u32).to_le_bytes().to_vec();
    frame.extend_from_slice(body);
    stream.write_all(&frame)
}

fn read_frame(stream: &mut impl Read) -> io::Result<Vec<u8>> {
    let mut size = [0; 4];
    stream.read_exact(&mut size)?;
    let size = u32::from_le_bytes(size) as usize;
    if size > MAX_FRAME {
        return Err(broken("the message is too large"));
    }
    let mut body = vec![0; size];
    stream.read_exact(&mut body)?;
    Ok(body)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn examples(group: &str) -> Vec<Value> {
        let all: Value = serde_json::from_str(include_str!("../tests/examples.json")).unwrap();
        all[group].as_array().unwrap().clone()
    }

    #[test]
    fn every_event_of_the_core_is_understood() {
        for mut example in examples("events") {
            example["kind"] = json!("event");
            example["id"] = json!(0);
            example["seq"] = json!(1);
            let frame = serde_json::to_vec(&example).unwrap();
            let Received::Event(event) = decode(&frame).unwrap() else {
                panic!("not understood: {example}");
            };
            let again = serde_json::to_value(event).unwrap();
            assert_eq!(again["payload"], example["payload"]);
        }
    }

    #[test]
    fn every_command_is_written_the_way_the_core_reads_it() {
        for example in examples("commands") {
            let command: Command = serde_json::from_value(example.clone()).unwrap();
            let sent: Value = serde_json::from_slice(&encode(&command, 7).unwrap()).unwrap();
            assert_eq!(sent["type"], example["type"]);
            assert_eq!(sent["payload"], example["payload"]);
            assert_eq!((&sent["kind"], &sent["id"]), (&json!("command"), &json!(7)));
        }
    }

    #[test]
    fn something_newer_is_not_an_error() {
        let frame = br#"{"kind":"event","type":"later","id":0,"seq":1,"payload":{}}"#;
        assert_eq!(
            decode(frame).unwrap(),
            Received::Unknown("later".to_owned())
        );
    }

    #[test]
    fn an_oversized_frame_is_refused_before_it_is_read() {
        let mut frame: &[u8] = &(MAX_FRAME as u32 + 1).to_le_bytes();
        assert_eq!(
            read_frame(&mut frame).unwrap_err().kind(),
            io::ErrorKind::InvalidData
        );
    }
}
