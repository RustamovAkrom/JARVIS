//! What the window knows. No drawing here, so it can be tested on its own.

use jarvis_protocol::{Command, Danger, Doing, ErrorCode, Event, Line, Role, Severity, State};

use crate::link::{Reason, Update};
use crate::orb::Look;
use crate::words::{self, Language, Word};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Core {
    Starting,
    Running(State),
    Stopped(Reason),
}

/// So much of the conversation is kept here; all of it is in the records.
const MOST_LINES: usize = 40;

/// What must be seen besides the conversation, in either look of the panel.
#[derive(Debug, Clone, PartialEq)]
pub enum Body {
    Problem(String),
    /// Fixed text, and what it is about.
    Told(Word, String),
}

/// An action that waits for the person.
#[derive(Debug, Clone, PartialEq)]
pub struct Question {
    id: String,
    nonce: String,
    pub title: String,
    pub detail: String,
    pub warning: Option<Word>,
    /// What may be allowed for longer, if anything.
    pub trust: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Answer {
    No,
    Once,
    UntilLock,
}

pub struct Talk {
    pub language: Language,
    pub muted: bool,
    pub body: Option<Body>,
    /// The conversation, the newest last.
    lines: Vec<Line>,
    /// How many lines there have been, so that each has a number of its own.
    pub told: usize,
    /// The last answer was only written, and nobody has seen it yet.
    pub unread: bool,
    /// The voice was heard since the person's last words.
    spoke: bool,
    /// The core's own remark while an answer is awaited.
    pub note: String,
    pub question: Option<Question>,
    /// What runs without a question now.
    pub trusted: Vec<String>,
    waiting: bool,
    /// Something was approved; how it went is told in a remark.
    approved: bool,
    core: Core,
    /// The kind of work, while a tool runs.
    pub doing: Doing,
    chat: String,
    /// There is no model yet; the core waits for the setup.
    new: bool,
}

impl Talk {
    pub fn new(language: Language) -> Talk {
        Talk {
            language,
            muted: false,
            body: None,
            lines: vec![],
            told: 0,
            unread: false,
            spoke: false,
            note: String::new(),
            question: None,
            trusted: vec![],
            waiting: false,
            approved: false,
            core: Core::Starting,
            doing: Doing::Nothing,
            chat: String::new(),
            new: false,
        }
    }

    pub fn learn(&mut self, update: Update) {
        match update {
            Update::Starting => self.core = Core::Starting,
            Update::Left => {}                        // the window closes
            Update::Version(_) | Update::Called => {} // see assistant.rs
            Update::Stopped(reason) => {
                self.doing = Doing::Nothing;
                self.core = Core::Stopped(reason);
                self.question = None;
                self.trusted.clear();
                self.answered(Body::Told(words::of_reason(reason), String::new()));
            }
            Update::Refused(command, problem) => {
                if problem.code == ErrorCode::Locked {
                    self.core = Core::Running(State::Locked);
                }
                // The words are still here, so nothing has to be typed again.
                if matches!(command, Command::Send { .. }) {
                    self.waiting = false;
                }
                self.body = Some(Body::Problem(problem.message));
            }
            Update::Event(event) => self.happen(event),
        }
    }

    fn happen(&mut self, event: Event) {
        match event {
            Event::Snapshot {
                language,
                state,
                muted,
                chat_id,
                configured,
                lines,
                ..
            } => {
                if matches!(self.core, Core::Stopped(_)) {
                    self.body = None;
                }
                self.language = Language::from_code(&language);
                self.core = Core::Running(state);
                self.doing = Doing::Nothing;
                self.muted = muted;
                self.chat = chat_id;
                self.turn_to(lines);
                if !configured {
                    self.body = Some(Body::Told(Word::NotSetUp, String::new()));
                } else if self.new {
                    self.body = None;
                }
                self.new = !configured;
                // The core withdrew what an earlier connection was asked and given.
                self.question = None;
                self.trusted.clear();
            }
            Event::StateChanged { state } => {
                let was = self.core;
                if matches!(was, Core::Running(State::Thinking | State::Speaking))
                    && state == State::Listening
                {
                    self.waiting = false;
                }
                if state == State::Speaking {
                    self.spoke = true;
                    self.unread = false;
                }
                self.core = Core::Running(state);
            }
            Event::MutedChanged { muted } => self.muted = muted,
            Event::ChatOpened { chat_id, lines, .. } => {
                self.chat = chat_id;
                self.clear();
                self.turn_to(lines);
            }
            Event::Said { chat_id, line } if chat_id == self.chat => {
                match line.role {
                    Role::You => {
                        self.clear();
                        self.waiting = true;
                        self.spoke = false;
                        self.unread = false;
                    }
                    Role::Assistant => {
                        // What was refused stays visible beside the model's
                        // own account.
                        if !matches!(self.body, Some(Body::Told(Word::NeedsApproval, _))) {
                            self.body = None;
                        }
                        self.waiting = false;
                        self.note.clear();
                        self.unread = !self.spoke;
                    }
                }
                self.keep(line);
            }
            Event::DoingChanged { doing } => self.doing = doing,
            // The face shows them, see assistant.rs.
            Event::Voice { .. } | Event::Felt { .. } => {}
            Event::Said { .. } | Event::Level { .. } | Event::Closing {} => {}
            Event::Notice { severity, text } => match severity {
                Severity::Error => self.answered(Body::Problem(text)),
                Severity::Warning => self.body = Some(Body::Problem(text)),
                // Remarks of the log, of interest only when nothing else comes.
                Severity::Info if self.waiting || self.approved => self.note = text,
                Severity::Info => {}
            },
            // It has a window of its own, see desk.rs.
            Event::Content { .. } => self.give_up(),
            Event::PanelShown { .. }
            | Event::PanelHidden { .. }
            | Event::LookChanged { .. }
            | Event::LessonShown { .. }
            | Event::LessonHidden {} => {}
            Event::SettingsShown { language, .. } => {
                self.language = Language::from_code(&language);
            }
            Event::RecordsShown { language, .. } => {
                self.language = Language::from_code(&language);
            }
            Event::SettingTold { .. }
            | Event::UpdatesWanted { .. }
            | Event::SettingsAsked {}
            | Event::RecordsAsked { .. }
            | Event::WindowsAsked { .. }
            | Event::StageShown { .. }
            | Event::ScreenDrawn { .. }
            | Event::RecordTold { .. } => {}
            Event::Question {
                id,
                nonce,
                title,
                detail,
                danger,
                trust,
            } => {
                let warning = match danger {
                    Danger::Destructive => Some(Word::CannotBeUndone),
                    Danger::Privileged => Some(Word::ChangesSystem),
                    Danger::Low | Danger::Medium | Danger::High => None,
                };
                self.question = Some(Question {
                    id,
                    nonce,
                    title,
                    detail,
                    warning,
                    trust,
                });
            }
            Event::Trusted { labels } => self.trusted = labels,
            // Answered here, it is gone already.
            Event::QuestionClosed { id } => {
                if let Some(asked) = self.question.take_if(|asked| asked.id == id) {
                    self.body = Some(Body::Told(Word::NoLongerAsks, asked.title));
                }
            }
            Event::Refused { title } => self.body = Some(Body::Told(Word::NeedsApproval, title)),
            // The windows beside the assistant show them.
            Event::SetupShown { .. }
            | Event::SetupChecked { .. }
            | Event::SetupTold { .. }
            | Event::SetupKept { .. } => {}
            Event::SetupNeeded {} => {
                self.answered(Body::Told(Word::KeyNeeded, String::new()));
            }
        }
    }

    fn answered(&mut self, body: Body) {
        self.body = Some(body);
        self.waiting = false;
        self.note.clear();
    }

    fn keep(&mut self, line: Line) {
        self.told += 1;
        self.lines.push(line);
        let over = self.lines.len().saturating_sub(MOST_LINES);
        self.lines.drain(..over);
    }

    fn turn_to(&mut self, lines: Vec<Line>) {
        self.lines.clear();
        self.unread = false;
        let over = lines.len().saturating_sub(MOST_LINES);
        lines
            .into_iter()
            .skip(over)
            .for_each(|line| self.keep(line));
    }

    /// The conversation, each line with its number. Nobody reads it while
    /// JARVIS is locked.
    pub fn lines(&self) -> impl Iterator<Item = (usize, &Line)> {
        let locked = self.core == Core::Running(State::Locked);
        let lines = if locked { &[][..] } else { &self.lines[..] };
        let first = self.told - self.lines.len();
        lines
            .iter()
            .enumerate()
            .map(move |(i, line)| (first + i, line))
    }

    /// The person's answer to the question on the screen.
    pub fn decide(&mut self, answer: Answer) -> Option<Command> {
        let Question { id, nonce, .. } = self.question.take()?;
        self.approved = answer != Answer::No;
        Some(if self.approved {
            let lasting = answer == Answer::UntilLock;
            Command::ApproveQuestion { id, nonce, lasting }
        } else {
            Command::CancelQuestion { id }
        })
    }

    pub fn clear(&mut self) {
        self.body = None;
        self.note.clear();
        self.waiting = false;
        self.approved = false;
    }

    /// Something has to be seen, whether the conversation is shown or not.
    pub fn has_body(&self) -> bool {
        self.question.is_some() || self.body.is_some() || self.remark().is_some()
    }

    /// The core's remark, where it says more than the state does: how an
    /// approved action went, or why nobody answers.
    pub fn remark(&self) -> Option<&str> {
        let answers = matches!(
            self.core,
            Core::Running(State::Listening | State::Thinking | State::Speaking)
        );
        let tells = self.approved || !answers;
        (tells && !self.note.is_empty()).then_some(self.note.as_str())
    }

    pub fn stopped(&self) -> bool {
        matches!(self.core, Core::Stopped(_))
    }

    /// What JARVIS does. Not every model reports that it is thinking, but a
    /// question without an answer means the same.
    fn doing(&self) -> Core {
        match self.core {
            Core::Running(State::Listening) if self.waiting => Core::Running(State::Thinking),
            core => core,
        }
    }

    /// Speaking or thinking, so there is something to interrupt.
    pub fn busy(&self) -> bool {
        matches!(
            self.doing(),
            Core::Running(State::Thinking | State::Speaking)
        )
    }

    /// The person no longer wants the answer.
    pub fn give_up(&mut self) {
        self.waiting = false;
        self.note.clear();
    }

    pub fn status(&self) -> Word {
        if self.question.is_some() {
            return Word::Asking;
        }
        match self.doing() {
            Core::Starting => Word::Starting,
            Core::Stopped(_) => Word::Stopped,
            Core::Running(State::Listening) if self.muted => Word::Muted,
            Core::Running(state) => words::of_state(state),
        }
    }

    /// The same, and what kind of work it is.
    pub fn tells(&self) -> Word {
        let status = self.status();
        match self.doing {
            _ if status != Word::Thinking => status,
            Doing::Nothing => Word::Thinking,
            Doing::Searching => Word::Searching,
            Doing::Reading => Word::Reading,
            Doing::Writing => Word::Writing,
            Doing::Remembering => Word::Remembering,
            Doing::Watching => Word::Watching,
            Doing::Working => Word::Working,
        }
    }

    pub fn look(&self) -> Look {
        match self.doing() {
            Core::Starting | Core::Stopped(_) => Look::Away,
            Core::Running(State::Listening) if self.muted => Look::Muted,
            Core::Running(state) => Look::Core(state),
        }
    }

    /// The microphone is listened to now, or JARVIS is speaking.
    pub fn hears(&self) -> bool {
        match self.core {
            Core::Running(State::Listening | State::Thinking) => !self.muted && !self.new,
            Core::Running(State::Speaking) => true,
            _ => false,
        }
    }

    /// No model or key has been chosen yet.
    pub fn needs_set_up(&self) -> bool {
        self.new && matches!(self.core, Core::Running(_))
    }

    /// What pressing the orb does now: always the next useful thing.
    pub fn press(&self) -> Option<(Word, Command)> {
        match self.doing() {
            Core::Starting | Core::Running(State::Locked) => None,
            Core::Stopped(_) => Some((Word::TryAgain, Command::Wake {})),
            Core::Running(State::Sleeping) => Some((Word::WakeUp, Command::Wake {})),
            Core::Running(State::Thinking | State::Speaking) => {
                Some((Word::Interrupt, Command::Interrupt {}))
            }
            Core::Running(State::Listening) => Some(self.microphone()),
        }
    }

    /// One click on the ball is for the microphone, also while JARVIS speaks.
    /// Where there is none to switch it does what the orb always does.
    pub fn press_ball(&self) -> Option<(Word, Command)> {
        match self.doing() {
            Core::Running(State::Listening | State::Thinking | State::Speaking) => {
                Some(self.microphone())
            }
            _ => self.press(),
        }
    }

    pub fn microphone(&self) -> (Word, Command) {
        let word = if self.muted { Word::Unmute } else { Word::Mute };
        (word, Command::SetMuted { muted: !self.muted })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn it_tells_the_kind_of_work_while_it_lasts() {
        let mut talk = Talk::new(Language::English);
        let learn = |talk: &mut Talk, event| talk.learn(Update::Event(event));
        let state = |state| Event::StateChanged { state };
        let doing = |doing| Event::DoingChanged { doing };
        learn(&mut talk, doing(Doing::Searching));
        learn(&mut talk, state(State::Thinking));
        assert_eq!(talk.tells(), Word::Searching);
        assert_eq!(talk.status(), Word::Thinking);
        learn(&mut talk, state(State::Speaking));
        assert_eq!(talk.tells(), Word::Speaking);
        learn(&mut talk, doing(Doing::Nothing));
        learn(&mut talk, state(State::Thinking));
        assert_eq!(talk.tells(), Word::Thinking);
    }
    use jarvis_protocol::Problem;

    fn running(state: State) -> Talk {
        let mut talk = Talk::new(Language::English);
        talk.learn(Update::Event(Event::Snapshot {
            name: "JARVIS".into(),
            language: "ru".into(),
            state,
            muted: false,
            configured: true,
            chat_id: "a".into(),
            lines: vec![],
            chats: vec![],
            look: crate::look::tests::plain(),
        }));
        talk
    }

    fn said(talk: &mut Talk, chat: &str, role: Role, text: &str) {
        talk.learn(Update::Event(Event::Said {
            chat_id: chat.into(),
            line: Line {
                role,
                text: text.into(),
            },
        }));
    }

    fn notice(talk: &mut Talk, severity: Severity, text: &str) {
        let text = text.into();
        talk.learn(Update::Event(Event::Notice { severity, text }));
    }

    #[test]
    fn a_question_and_its_answer() {
        let mut talk = running(State::Listening);
        assert_eq!(talk.language, Language::Russian);
        said(&mut talk, "a", Role::You, "сколько времени");
        assert_eq!(talk.status(), Word::Thinking);
        said(&mut talk, "a", Role::Assistant, "полдень");
        assert_eq!(talk.status(), Word::Listening);
        let lines: Vec<_> = talk.lines().map(|(n, line)| (n, &*line.text)).collect();
        assert_eq!(lines, [(0, "сколько времени"), (1, "полдень")]);
        assert!(!talk.has_body(), "an answer is no reason to grow");
    }

    #[test]
    fn an_answer_without_a_voice_is_marked() {
        let mut talk = running(State::Listening);
        let state = |state| Update::Event(Event::StateChanged { state });
        said(&mut talk, "a", Role::You, "hello");
        said(&mut talk, "a", Role::Assistant, "good evening");
        assert!(talk.unread);
        talk.learn(state(State::Speaking));
        assert!(!talk.unread, "it is being said");
        said(&mut talk, "a", Role::Assistant, "and welcome");
        assert!(!talk.unread);
    }

    #[test]
    fn the_newest_lines_are_kept_and_none_is_shown_when_locked() {
        let mut talk = running(State::Listening);
        for i in 0..MOST_LINES + 5 {
            said(&mut talk, "a", Role::You, &i.to_string());
        }
        assert_eq!(talk.lines().count(), MOST_LINES);
        assert!(talk.lines().all(|(n, line)| line.text == n.to_string()));
        let state = State::Locked;
        talk.learn(Update::Event(Event::StateChanged { state }));
        assert_eq!(talk.lines().count(), 0);
        talk.learn(Update::Event(Event::ChatOpened {
            chat_id: "b".into(),
            lines: vec![],
            chats: vec![],
        }));
        talk.learn(Update::Event(Event::StateChanged {
            state: State::Listening,
        }));
        assert_eq!(talk.lines().count(), 0);
    }

    #[test]
    fn another_conversation_does_not_appear_here() {
        let mut talk = running(State::Listening);
        said(&mut talk, "b", Role::Assistant, "from Telegram");
        assert_eq!(talk.lines().count(), 0);
    }

    #[test]
    fn a_failure_is_never_silent() {
        let mut talk = running(State::Listening);
        notice(&mut talk, Severity::Info, "3 plugins loaded");
        assert!(!talk.has_body());
        notice(&mut talk, Severity::Error, "no connection");
        assert_eq!(talk.body, Some(Body::Problem("no connection".into())));
    }

    #[test]
    fn a_remark_is_shown_when_no_answer_came() {
        let mut talk = running(State::Sleeping);
        said(&mut talk, "a", Role::You, "hello");
        notice(&mut talk, Severity::Info, "I'm asleep");
        assert_eq!(talk.remark(), Some("I'm asleep"));
    }

    #[test]
    fn a_refused_action_stays_visible_beside_the_answer() {
        let mut talk = running(State::Listening);
        let title = "Delete the file".to_owned();
        talk.learn(Update::Event(Event::Refused { title }));
        said(&mut talk, "a", Role::Assistant, "I could not do it.");
        let Some(Body::Told(Word::NeedsApproval, text)) = &talk.body else {
            panic!("{:?}", talk.body);
        };
        assert_eq!(text, "Delete the file");
        assert_eq!(talk.lines().count(), 1);
    }

    fn ask(talk: &mut Talk, id: &str, danger: Danger) {
        talk.learn(Update::Event(Event::Question {
            id: id.into(),
            nonce: format!("nonce of {id}"),
            title: "Delete the file?".into(),
            detail: "C:/a.txt".into(),
            danger,
            trust: String::new(),
        }));
    }

    #[test]
    fn an_answer_belongs_to_the_question_that_was_shown() {
        let mut talk = running(State::Listening);
        ask(&mut talk, "1", Danger::Destructive);
        assert_eq!(talk.status(), Word::Asking);
        let warning = talk.question.as_ref().unwrap().warning;
        assert_eq!(warning, Some(Word::CannotBeUndone));
        let (id, nonce) = ("1".to_owned(), "nonce of 1".to_owned());
        let lasting = false;
        let approval = Command::ApproveQuestion { id, nonce, lasting };
        assert_eq!(talk.decide(Answer::Once), Some(approval));
        assert_eq!(talk.decide(Answer::Once), None, "one press, one answer");
        notice(&mut talk, Severity::Info, "Confirmed");
        assert_eq!(talk.remark(), Some("Confirmed"));
        assert!(!talk.busy());
        ask(&mut talk, "2", Danger::High);
        let id = "2".to_owned();
        assert_eq!(
            talk.decide(Answer::No),
            Some(Command::CancelQuestion { id })
        );
    }

    #[test]
    fn a_question_that_ended_elsewhere_cannot_be_answered() {
        let mut talk = running(State::Listening);
        let closed = |id: &str| Update::Event(Event::QuestionClosed { id: id.into() });
        ask(&mut talk, "2", Danger::High);
        talk.learn(closed("1"));
        assert!(talk.question.is_some());
        talk.learn(closed("2"));
        assert_eq!(talk.decide(Answer::Once), None);
        assert!(matches!(
            &talk.body,
            Some(Body::Told(Word::NoLongerAsks, _))
        ));
        ask(&mut talk, "3", Danger::High);
        talk.learn(Update::Stopped(Reason::Failed));
        assert_eq!(talk.decide(Answer::Once), None);
    }

    #[test]
    fn the_orb_does_what_helps_now() {
        for (state, word) in [
            (State::Sleeping, Some(Word::WakeUp)),
            (State::Listening, Some(Word::Mute)),
            (State::Thinking, Some(Word::Interrupt)),
            (State::Speaking, Some(Word::Interrupt)),
            (State::Locked, None),
        ] {
            assert_eq!(running(state).press().map(|(word, _)| word), word);
        }
    }

    #[test]
    fn a_core_that_stops_says_why_and_can_be_tried_again() {
        let mut talk = running(State::Listening);
        talk.learn(Update::Stopped(Reason::AlreadyRunning));
        assert_eq!(talk.status(), Word::Stopped);
        assert_eq!(
            talk.body,
            Some(Body::Told(Word::AlreadyRunning, String::new()))
        );
        assert_eq!(talk.press().unwrap().0, Word::TryAgain);
    }

    #[test]
    fn a_command_that_was_refused_is_explained() {
        let mut talk = running(State::Listening);
        let problem = Problem {
            code: ErrorCode::Locked,
            message: "JARVIS is locked.".into(),
        };
        talk.learn(Update::Refused(Command::Interrupt {}, problem));
        assert_eq!(talk.status(), Word::Locked);
        assert!(matches!(&talk.body, Some(Body::Problem(_))));
    }
}
