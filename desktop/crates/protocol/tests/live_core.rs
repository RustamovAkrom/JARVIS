//! Talks to the real Python core. Started by tests/test_rust_client.py, which
//! prepares a profile and a model that answers without a network.

use std::time::Duration;

use jarvis_protocol::{Client, Command, CoreProcess, ErrorCode, Event, Launch, Received, Role};

#[test]
#[ignore = "needs the Python core, see tests/test_rust_client.py"]
fn a_conversation_with_the_real_core() {
    let setting = |name: &str| std::env::var(name).expect(name);
    let mut core = CoreProcess::start(Launch {
        program: setting("JARVIS_TEST_PYTHON").into(),
        arguments: serde_json::from_str(&setting("JARVIS_TEST_ARGUMENTS")).unwrap(),
        folder: setting("JARVIS_TEST_FOLDER").into(),
        log: Some(std::fs::File::create(setting("JARVIS_TEST_LOG")).unwrap()),
    })
    .unwrap();
    let (endpoint, secret) = (core.endpoint.clone(), core.secret.clone());
    let patience = Duration::from_secs(60);

    let (mut client, mut events) =
        Client::connect(&endpoint, &secret, patience, || core.ended().is_none()).unwrap();
    let Received::Event(Event::Snapshot { configured, .. }) = events.next().unwrap() else {
        panic!("the state comes first");
    };
    assert!(configured);

    let wrong = Client::connect(&endpoint, &"0".repeat(64), patience, || false);
    assert!(wrong.is_err(), "a wrong secret is refused");

    let number = loop {
        let number = client
            .send(&Command::Send {
                text: "доброе утро".into(),
                chat_id: None,
            })
            .unwrap();
        // Not ready in the first moment; everything accepted must be answered.
        let accepted = loop {
            match events.next().unwrap() {
                Received::Done(id) if id == number => break true,
                Received::Failed(id, problem) if id == number => {
                    assert_eq!(problem.code, ErrorCode::NotReady);
                    break false;
                }
                _ => {}
            }
        };
        if accepted {
            break number;
        }
        std::thread::sleep(Duration::from_millis(20));
    };
    assert!(number > 1, "the greeting was number one");
    loop {
        if let Received::Event(Event::Said { line, .. }) = events.next().unwrap()
            && line.role == Role::Assistant
        {
            assert!(line.text.contains("доброе утро"), "{}", line.text);
            break;
        }
    }

    // While one thread waits for the core, another must be able to send.
    let reader = std::thread::spawn(move || {
        while let Ok(received) = events.next() {
            if received == Received::Event(Event::Closing {}) {
                return true;
            }
        }
        false
    });
    std::thread::sleep(Duration::from_millis(300));
    client.send(&Command::Interrupt {}).unwrap();
    assert!(
        core.stop(Duration::from_secs(20)),
        "the core ends by itself"
    );
    assert_eq!(core.ended(), Some(0));
    assert!(reader.join().unwrap(), "the core says goodbye");
}
