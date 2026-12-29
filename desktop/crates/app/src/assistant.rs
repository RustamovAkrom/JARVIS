//! The compact assistant: the orb with one line to type in, above other windows.

use std::collections::VecDeque;
use std::path::PathBuf;
use std::sync::Arc;
use std::time::{Duration, Instant};

use gpui_kit::base::input::InputEvent;
use gpui_kit::component::Disableable;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::component::{Icon, Sizable};
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Command, Event, Role as Speaker, State};

use crate::copied::Copied;
use crate::desk::{Asked, Desk};
use crate::intro;
use crate::link::{Link, Update};
use crate::look::{self, Colors, dp};
use crate::orb::{self, Look, Orb};
use crate::places::{ASSISTANT, Spot};
use crate::platform::{self, Hold};
use crate::prose::prose;
use crate::sound::{self, Sound};
use crate::style::{
    self, MoveWindow, Placement, SharedPlaces, bare_margin, card, follow_theme, margin, screen,
    tool, width_on,
};
use crate::talk::{Answer, Body, Talk};
use crate::tray::{self, Choice, Light, Order, Shown, Tray};
use crate::update::{self, News, Updater, Wish};
use crate::wave::{Wave, Whose};
use crate::words::{Language, Word};

actions!(assistant, [Escape]);

const WIDTH: f32 = 440.0;
const FOLDED_WIDTH: f32 = 150.0;
const HUNG_WIDTH: f32 = 60.0;
/// The orb in the bar, and alone on the desktop.
const ORB: f32 = 64.0;
const BALL: f32 = 72.0;
/// Alone at the upper edge it takes less room, for something may be under it.
const HUNG_BALL: f32 = 46.0;
/// Before the first layout has been measured.
const FIRST_HEIGHT: f32 = 70.0;
/// So long a click on the ball waits for a second one.
const SECOND_CLICK: Duration = Duration::from_millis(260);
const LONGEST_BODY: f32 = 360.0;
/// The line to type in, the buttons under a text and the margins.
const AROUND_BODY: f32 = 220.0;
/// A failure or a refusal: more of it can be scrolled to.
const LONGEST_NEWS: f32 = 96.0;
/// The conversation, and what is left of it beside a question.
const LONGEST_CHAT: f32 = 380.0;
const CHAT_BESIDE: f32 = 110.0;
/// The orb at the head of the conversation.
const CHAT_ORB: f32 = 48.0;
/// Its name among the pins of the windows.
const CHAT: &str = "panel shows the chat";
/// Both are long enough to read something elsewhere and come back.
const UNUSED: Duration = Duration::from_secs(30);
const UNUSED_WITH_TEXT: Duration = Duration::from_secs(120);
/// Smooth for an orb of this size, and a fraction of the work of drawing it as
/// often as the screen can show.
/// A click that was meant for something else must not approve an action that
/// appeared under the pointer.
const TOO_SOON: Duration = Duration::from_millis(700);
/// Text sent with a message may not be longer than the core accepts.
pub const LONGEST_MESSAGE: usize = 100_000;

pub fn first_size() -> Size<Pixels> {
    size(
        dp(WIDTH) + margin() * 2.0,
        dp(FIRST_HEIGHT) + margin() * 2.0,
    )
}

/// Ten seconds of his voice are never made ready ahead.
const MOST_SOUNDS: usize = 500;

/// As many files as the core takes at once.
const MOST_FILES: usize = 20;

type Quit = Box<dyn FnOnce(&mut App)>;

/// How often the pointer is looked for: while it moves, while it rests, and
/// while the eyes are closed or cannot be seen.
const FOLLOWING: Duration = Duration::from_millis(45);
const WAITING: Duration = Duration::from_millis(150);
const NOT_LOOKING: Duration = Duration::from_millis(600);
/// Nobody is there to be looked at when the pointer has rested for so long.
const LEFT_ALONE: Duration = Duration::from_secs(25);

/// What the eyes of the orb look at, and when they blink next.
struct Eyes {
    pointer: Option<Spot>,
    moved: Instant,
    blink: Instant,
    /// The next blink belongs to the one before.
    twice: bool,
}

impl Eyes {
    fn new() -> Eyes {
        let now = Instant::now();
        Eyes {
            pointer: None,
            moved: now,
            blink: now,
            twice: false,
        }
    }

    /// True when it is time to blink. The next time is two to six seconds away.
    fn blinks(&mut self, now: Instant) -> bool {
        if now < self.blink {
            return false;
        }
        // Nobody can tell that this is not quite by chance.
        let chance = std::time::UNIX_EPOCH.elapsed();
        let chance = chance.map_or(0, |since| since.subsec_micros() % 4000);
        // Now and then twice in a row.
        let next = if chance.is_multiple_of(7) && !self.twice {
            320
        } else {
            2000 + u64::from(chance)
        };
        self.twice = next < 2000;
        self.blink = now + Duration::from_millis(next);
        true
    }
}

pub struct Assistant {
    link: Link,
    pub talk: Talk,
    orb: Orb,
    /// The voice in the line, and what of his own is still to be heard.
    wave: Wave,
    voice: VecDeque<(Instant, f32)>,
    /// The picture of the orb, its side and its colour.
    painted: Option<(Arc<RenderImage>, usize, Hsla)>,
    input: Entity<InputState>,
    /// What the empty line says now.
    hinted: Option<(Word, Language)>,
    pub folded: bool,
    /// The conversation is in sight. Otherwise the panel is only the orb, the
    /// line and the buttons, whatever is said.
    pub chat: bool,
    lines: ScrollHandle,
    /// The less used buttons are in sight, with their names.
    more: bool,
    /// One click on the ball, which waits for a second one.
    clicked: Option<Task<()>>,
    /// Takes back what one click did, if a slow second one follows.
    undo: Option<(Instant, Command)>,
    drawn: Option<Instant>,
    /// The next picture is on its way.
    painting: bool,
    eyes: Eyes,
    /// Folds the window when nobody has used it for a while.
    unused: Option<Task<()>>,
    /// Since when the question can be seen.
    asked: Option<Instant>,
    still: bool,
    scroll: ScrollHandle,
    placement: Placement,
    /// Waits until the person has let go of the window.
    landing: Option<Task<()>>,
    desk: Entity<Desk>,
    copied: Entity<Copied>,
    quit: Option<Quit>,
    places: SharedPlaces,
    tray: Option<Tray>,
    /// What stands beside the clock now.
    beside: Option<Shown>,
    /// Not on the screen; only the picture beside the clock is.
    away: bool,
    /// The orb on something that fills the screen, while there is such a thing.
    stage: Option<([f32; 2], f32)>,
    /// The window went into that orb and will come back out of it.
    on_stage: bool,
    /// None in a copy that was not installed.
    updater: Option<Updater>,
    /// What there is to say about a newer version, until it was read.
    version: Option<News>,
    _subscriptions: Vec<Subscription>,
}

/// Does it in the window of the assistant. Not `update_in`: that asks which
/// window showed the assistant last, and after the greeting, which shows it too
/// and is gone then, the answer is none.
fn in_window<R>(
    this: &WeakEntity<Assistant>,
    cx: &mut AsyncWindowContext,
    act: impl FnOnce(&mut Assistant, &mut Window, &mut Context<Assistant>) -> R,
) -> Result<R> {
    cx.update(|window, cx| this.update(cx, |this, cx| act(this, window, cx)))?
}

impl Assistant {
    pub fn new(
        link: Link,
        updates: async_channel::Receiver<Update>,
        updater: Option<Updater>,
        places: SharedPlaces,
        quit: impl FnOnce(&mut App) + 'static,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Self {
        let input = cx.new(|cx| InputState::new(window, cx));
        let subscriptions = vec![
            cx.subscribe_in(&input, window, |this, _, event, window, cx| {
                if matches!(event, InputEvent::PressEnter { .. }) {
                    this.submit(window, cx);
                }
                this.used(window, cx);
                cx.notify(); // the button to send
            }),
            cx.observe_window_appearance(window, |_, window, cx| {
                follow_theme(window, cx);
                cx.notify();
            }),
            cx.observe_window_activation(window, |this, window, cx| {
                this.placement.keep_glass(window, cx);
            }),
            cx.observe_window_bounds(window, |this, window, cx| {
                if this.placement.moved(window, cx) {
                    if !this.still {
                        this.orb.surprise();
                    }
                    this.landing = Some(cx.spawn_in(window, async move |this, cx| {
                        cx.background_executor().timer(style::AT_REST).await;
                        let _ = in_window(&this, cx, |this, window, cx| {
                            if this.placement.let_go(window) {
                                cx.notify();
                            }
                        });
                    }));
                    cx.notify();
                }
            }),
        ];
        follow_theme(window, cx);
        cx.spawn_in(window, async move |this, cx| {
            while let Ok(update) = updates.recv().await {
                let known = in_window(&this, cx, |this, window, cx| this.learn(update, window, cx));
                if known.is_err() {
                    break;
                }
            }
        })
        .detach();
        let desk = cx.new(|_| Desk::new(link.clone(), places.clone()));
        let copied = cx.new(|_| Copied::new(link.clone(), places.clone()));
        // The button to arrange the windows is there while there are any.
        cx.observe(&desk, |_, _, cx| cx.notify()).detach();
        cx.subscribe_in(&desk, window, |this, _, asked, window, cx| match asked {
            Asked::Write(text) => this.write(text, window, cx),
            Asked::Introduce => this.introduce(window, cx),
        })
        .detach();
        let language = Language::from_code(&platform::language());
        desk.update(cx, |desk, _| desk.speak(language));
        let chat = places.borrow().pinned(CHAT).unwrap_or(false);
        let mut this = Assistant {
            talk: Talk::new(language),
            orb: Orb::new(),
            wave: Wave::new(),
            voice: VecDeque::new(),
            painted: None,
            input,
            hinted: None,
            folded: false,
            chat,
            lines: ScrollHandle::new(),
            more: false,
            clicked: None,
            undo: None,
            drawn: None,
            painting: false,
            eyes: Eyes::new(),
            unused: None,
            asked: None,
            still: platform::wants_stillness(),
            scroll: ScrollHandle::new(),
            placement: Placement::new(ASSISTANT, Hold::Top, places.clone()),
            landing: None,
            desk,
            copied,
            quit: Some(Box::new(quit)),
            places,
            tray: None,
            beside: None,
            away: false,
            stage: None,
            on_stage: false,
            updater,
            version: None,
            link,
            _subscriptions: subscriptions,
        };
        this.hint(window, cx);
        this
    }

    /// Not in tests: it looks at the real clipboard.
    pub fn watch_copies(&self, cx: &mut Context<Self>) {
        self.copied.update(cx, |copied, cx| copied.watch(cx));
    }

    /// Not in tests: it looks at the real pointer.
    pub fn open_eyes(&self, cx: &mut Context<Self>) {
        cx.spawn(async move |this, cx| {
            let mut wait = WAITING;
            loop {
                cx.background_executor().timer(wait).await;
                let next = this.update(cx, |this, cx| {
                    this.look_at(platform::pointer(), Instant::now(), cx)
                });
                match next {
                    Ok(next) => wait = next,
                    Err(_) => break,
                }
            }
        })
        .detach();
    }

    /// Turns the eyes to the pointer, and says when to look again.
    fn look_at(&mut self, pointer: Option<Spot>, now: Instant, cx: &mut Context<Self>) -> Duration {
        let orb = self.places.borrow().orb();
        let (Some(pointer), Some(([x, y], radius))) = (pointer, orb) else {
            return NOT_LOOKING;
        };
        if self.still || self.away || !self.orb.is_awake() {
            return NOT_LOOKING;
        }
        let rested = !self.orb.moves();
        if self.eyes.pointer.replace(pointer) != Some(pointer) {
            self.eyes.moved = now;
        }
        self.orb.look_at([
            (pointer.0 as f32 - x) / radius,
            (y - pointer.1 as f32) / radius,
        ]);
        let resting = now - self.eyes.moved;
        if resting < LEFT_ALONE && self.eyes.blinks(now) {
            self.orb.blink();
        }
        // While it moves, the next picture is already on its way.
        if rested && self.orb.moves() {
            cx.notify();
        }
        if resting < NOT_LOOKING {
            FOLLOWING
        } else {
            WAITING
        }
    }

    /// Greets a person who is here for the first time.
    pub fn welcome(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.places.borrow_mut().first_time("welcome") {
            self.introduce(window, cx);
        }
    }

    /// The greeting, and after it the window that tells what JARVIS can do.
    fn introduce(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let screen = platform::whole_screen(window);
        let (Some(screen), false) = (screen, self.still) else {
            self.desk.update(cx, |desk, cx| desk.after_greeting(cx));
            return;
        };
        self.desk.update(cx, |desk, _| desk.wait_for_greeting());
        // It must not be taken for something that was said.
        let heard = !self.talk.hears();
        if heard {
            sound::prepare(Sound::Greeting);
        }
        self.go(false, window, cx);
        // The orb comes to its place in the greeting, and is seen only then.
        platform::veil(window, true);
        let accent = Colors::of(window).live;
        cx.spawn_in(window, async move |this, cx| {
            // Where that is, is known once the window has been painted.
            for _ in 0..40 {
                let known = this.read_with(cx, |this, _| this.places.borrow().orb().is_some());
                if known.unwrap_or(true) {
                    break;
                }
                cx.background_executor()
                    .timer(Duration::from_millis(66))
                    .await;
            }
            let _ = in_window(&this, cx, |this, window, cx| {
                let (view, handle) = (cx.weak_entity(), window.window_handle());
                let then = move |cx: &mut App| {
                    let _ = handle.update(cx, |_, window, cx| {
                        platform::veil(window, false);
                        view.update(cx, |this, cx| {
                            this.desk.update(cx, |desk, cx| desk.after_greeting(cx));
                        })
                    });
                };
                let Some(home) = this.places.borrow().orb() else {
                    return cx.defer(then);
                };
                let view = cx.weak_entity();
                let language = Box::new(move |cx: &App| {
                    let known = view.read_with(cx, |this, _| this.talk.language);
                    known.unwrap_or(Language::English)
                });
                let plan = intro::Plan {
                    screen,
                    home,
                    accent,
                    heard,
                    language,
                };
                intro::play(plan, then, cx);
            });
        })
        .detach();
    }

    /// Into the line, for the person to change and send.
    fn write(&mut self, text: &str, window: &mut Window, cx: &mut Context<Self>) {
        self.folded = false;
        window.activate_window();
        self.input.update(cx, |input, cx| {
            input.set_value(text.to_owned(), window, cx);
            input.focus(window, cx);
        });
        self.used(window, cx);
        cx.notify();
    }

    /// Not in tests: it puts a real picture beside the clock.
    pub fn live_beside_the_clock(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let (sender, chosen) = async_channel::unbounded();
        let shown = self.shown_beside();
        self.tray = tray::start(shown.clone(), sender);
        self.beside = Some(shown);
        cx.spawn_in(window, async move |this, cx| {
            while let Ok(choice) = chosen.recv().await {
                let known = in_window(&this, cx, |this, window, cx| {
                    this.choose(choice, window, cx)
                });
                if known.is_err() {
                    break;
                }
            }
        })
        .detach();
    }

    fn shown_beside(&self) -> Shown {
        let (language, status) = (self.talk.language, self.talk.status());
        let light = match status {
            Word::Asking | Word::Stopped => Light::Needed,
            Word::Listening | Word::Thinking | Word::Speaking => Light::On,
            _ => Light::Off,
        };
        let turn = if self.away { Word::ShowMe } else { Word::Hide };
        let menu = [
            (Choice::Show, turn),
            (Choice::Microphone, self.talk.microphone().0),
            (Choice::StopAll, Word::StopAll),
            (Choice::Settings, Word::Settings),
            (Choice::Tour, Word::Tour),
            (Choice::Quit, Word::Quit),
        ];
        Shown {
            light,
            tip: format!("JARVIS: {}", status.say(language)),
            menu: menu
                .map(|(choice, word)| (choice, word.say(language).to_owned()))
                .into(),
        }
    }

    /// Only what changed goes there.
    fn tell_beside(&mut self) {
        let shown = self.shown_beside();
        if let Some(tray) = &self.tray
            && self.beside.as_ref() != Some(&shown)
        {
            tray.give(Order::Show(shown.clone()));
            self.beside = Some(shown);
        }
    }

    fn choose(&mut self, choice: Choice, window: &mut Window, cx: &mut Context<Self>) {
        match choice {
            Choice::Turn | Choice::Show => self.go(!self.away, window, cx),
            Choice::Microphone => self.command(self.talk.microphone().1),
            Choice::StopAll => self.command(Command::StopEverything {}),
            Choice::Settings => self.desk.update(cx, |desk, cx| desk.open_settings(cx)),
            Choice::Tour => self.desk.update(cx, |desk, cx| desk.open_tour(cx)),
            Choice::Quit => return self.quit(window, cx),
        }
        cx.notify();
    }

    /// Off the screen, or back. JARVIS works on in either case.
    fn go(&mut self, away: bool, window: &mut Window, cx: &mut Context<Self>) {
        if self.away == away || (away && self.tray.is_none()) {
            return;
        }
        self.away = away;
        self.on_stage = false;
        if away {
            self.places.borrow_mut().put_orb(None);
        }
        let move_it = platform::away(window, away);
        cx.defer(move |_| move_it());
        if away {
            window.blur(cx);
            if let Some(tray) = &self.tray
                && self.places.borrow_mut().first_time("tray")
            {
                let told = Word::AwayTold.say(self.talk.language);
                tray.give(Order::Tell(told.to_owned()));
            }
        } else {
            self.folded = false;
            self.used(window, cx);
        }
        self.tell_beside();
        cx.notify();
    }

    /// Something fills the screen, or no longer does.
    fn stage(&mut self, orb: Option<([f32; 2], f32)>, window: &mut Window, cx: &mut Context<Self>) {
        let before = std::mem::replace(&mut self.stage, orb);
        match (orb, before) {
            (Some(_), _) => self.go_on_stage(window, cx),
            (None, Some(orb)) if self.on_stage => {
                self.on_stage = false;
                self.away = false;
                self.placement.fly(orb, false, window, cx);
                self.used(window, cx);
                self.tell_beside();
                cx.notify();
            }
            _ => {}
        }
    }

    /// Into the orb on what fills the screen, unless something must be answered.
    fn go_on_stage(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some(orb) = self.stage else { return };
        if self.away || self.talk.question.is_some() || self.talk.stopped() {
            return;
        }
        if !self.placement.fly(orb, true, window, cx) {
            return self.fold(window, cx);
        }
        self.away = true;
        self.on_stage = true;
        self.places.borrow_mut().put_orb(None);
        window.blur(cx);
        self.tell_beside();
        cx.notify();
    }

    /// The cross of the window: away while there is a way back, else the end.
    fn leave(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.tray.is_some() {
            self.go(true, window, cx);
        } else {
            self.quit(window, cx);
        }
    }

    /// The empty line says what JARVIS is doing; while he listens, what to do.
    fn hint(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let word = match self.talk.tells() {
            Word::Listening => Word::Placeholder,
            word => word,
        };
        if self.hinted == Some((word, self.talk.language)) {
            return;
        }
        self.hinted = Some((word, self.talk.language));
        let placeholder = word.say(self.talk.language);
        self.input.update(cx, |input, cx| {
            input.set_placeholder(placeholder, window, cx);
        });
    }

    fn learn(&mut self, update: Update, window: &mut Window, cx: &mut Context<Self>) {
        if update == Update::Left {
            return self.quit(window, cx);
        }
        match &update {
            Update::Called => {
                self.folded = false;
                self.go(false, window, cx);
                self.placement.raise(window, cx);
                self.used(window, cx);
                return cx.notify();
            }
            Update::Version(News::Leave) => return self.quit(window, cx),
            Update::Version(news) => return self.tell_version(news.clone(), window, cx),
            Update::Event(Event::UpdatesWanted { wanted, now }) => {
                self.wish(Wish::Wanted(*wanted));
                if *now {
                    self.wish(Wish::Look);
                }
                return;
            }
            Update::Stopped(_) => self.wish(Wish::Rescue),
            _ => {}
        }
        let speaks = Look::Core(State::Speaking);
        if let Update::Event(Event::Level { value }) = update {
            self.desk.update(cx, |desk, cx| desk.learn(&update, cx));
            if self.still || !self.talk.hears() || self.talk.look() == speaks {
                return;
            }
            let rested = !self.moves();
            self.orb.hear(value as f32);
            self.wave.hear(Whose::Person, value as f32);
            // While it moves, the next picture is already on its way.
            if rested && self.moves() {
                cx.notify();
            }
            return;
        }
        if let Update::Event(Event::Voice { levels, step, wait }) = &update {
            let first = Instant::now() + Duration::from_millis(*wait as u64);
            let step = Duration::from_millis(*step as u64);
            let sounds = levels.iter().zip(0..);
            self.voice
                .extend(sounds.map(|(level, i)| (first + step * i, *level as f32)));
            let over = self.voice.len().saturating_sub(MOST_SOUNDS);
            self.voice.drain(..over);
            return;
        }
        if let Update::Event(Event::Felt { mood }) = &update {
            self.orb.feel(*mood);
            return cx.notify();
        }
        if let Update::Event(Event::WindowsAsked {
            act: jarvis_protocol::WindowsAct::Show,
        }) = update
        {
            return self.go(false, window, cx);
        }
        if let Update::Event(Event::StageShown { open, x, y, radius }) = update {
            let orb = open.then_some(([x as f32, y as f32], radius as f32));
            return self.stage(orb, window, cx);
        }
        if let Update::Event(Event::LookChanged { look } | Event::Snapshot { look, .. }) = &update {
            sound::allow(look.sounds);
            if look::learn(look) {
                follow_theme(window, cx);
            }
        }
        self.desk.update(cx, |desk, cx| desk.learn(&update, cx));
        self.copied
            .update(cx, |copied, cx| copied.learn(&update, cx));
        if let Update::Refused(Command::Send { text, .. }, _) = &update {
            let text = text.clone();
            self.input.update(cx, |input, cx| {
                if input.value().is_empty() {
                    input.set_value(text, window, cx);
                }
            });
        }
        let shown = (self.talk.body.clone(), self.talk.question.clone());
        let told = self.talk.told;
        self.talk.learn(update);
        if self.chat {
            self.talk.unread = false;
            if self.talk.told != told {
                self.lines.scroll_to_bottom();
                self.folded = false;
            }
        }
        if self.talk.question != shown.1 {
            self.asked = None;
        }
        if (&self.talk.body, &self.talk.question) != (&shown.0, &shown.1) {
            self.scroll.set_offset(point(px(0.0), px(0.0)));
            // A question or a failure must be seen.
            if self.talk.body.is_some() || self.talk.question.is_some() {
                self.folded = false;
            }
        }
        self.hint(window, cx);
        // Answered: back to where it was.
        if shown.1.is_some() && self.talk.question.is_none() {
            self.go_on_stage(window, cx);
        }
        // A question must be answered, a failure seen.
        if self.talk.question.is_some() || self.talk.stopped() {
            self.go(false, window, cx);
        }
        self.tell_beside();
        let look = self.talk.look();
        self.orb.show(look);
        self.orb.work(self.talk.doing);
        if look != speaks {
            self.voice.clear(); // stopped, so the rest is not heard
        }
        if !matches!(look, Look::Core(State::Listening | State::Speaking)) {
            self.wave.end();
        }
        self.used(window, cx);
        cx.notify();
    }

    fn moves(&self) -> bool {
        self.orb.moves() || self.wave.moves()
    }

    /// His voice as loud as it is heard at this moment.
    fn follow_voice(&mut self, now: Instant) {
        let mut heard = None;
        while let Some((_, level)) = self.voice.pop_front_if(|(at, _)| *at <= now) {
            heard = Some(level);
        }
        if let Some(level) = heard
            && self.talk.look() == Look::Core(State::Speaking)
        {
            self.orb.hear(level);
            self.wave.hear(Whose::Jarvis, level);
        }
    }

    fn wish(&self, wish: Wish) {
        if let Some(updater) = &self.updater {
            updater.wish(wish);
        }
    }

    /// Never comes out for it: what the person does now is more important.
    fn tell_version(&mut self, news: News, window: &mut Window, cx: &mut Context<Self>) {
        let first = self.version.as_ref().map(std::mem::discriminant);
        if first != Some(std::mem::discriminant(&news)) {
            self.folded = false;
            if self.away
                && let (Some(tray), News::Ready(_) | News::Found(_)) = (&self.tray, &news)
            {
                tray.give(Order::Tell(told_of(&news, self.talk.language)));
            }
        }
        self.version = Some(news);
        self.used(window, cx);
        cx.notify();
    }

    fn version_line(&self, colors: &Colors, cx: &mut Context<Self>) -> Option<impl IntoElement> {
        let news = self.version.as_ref()?;
        let language = self.talk.language;
        let close = |word: Word| {
            Button::new("version later")
                .ghost()
                .label(word.say(language))
                .on_click(cx.listener(|this, _, _, cx| {
                    this.version = None;
                    cx.notify();
                }))
        };
        let install = |word: Word| {
            Button::new("version now")
                .primary()
                .label(word.say(language))
                .on_click(cx.listener(|this, _, _, _| this.wish(Wish::Install)))
        };
        let mut buttons = Vec::new();
        match news {
            News::Found(_) => {
                buttons.push(close(Word::VersionLater));
                buttons.push(install(Word::VersionInstall));
            }
            News::Ready(_) => {
                buttons.push(close(Word::VersionLater));
                buttons.push(install(Word::VersionRestart));
            }
            News::Done(version) => {
                let page = format!("{}/releases/tag/v{version}", update::PROJECT);
                let read = Button::new("version news").ghost();
                let read = read.label(Word::VersionNews.say(language));
                buttons.push(read.on_click(move |_, _, cx| cx.open_url(&page)));
                buttons.push(close(Word::VersionGood));
            }
            News::Latest | News::Failed => buttons.push(close(Word::VersionGood)),
            News::Looking | News::Coming(..) | News::Leave => {}
        }
        let told = told_of(news, language);
        let share = match news {
            News::Coming(_, percent) => Some(f32::from(*percent).clamp(0.0, 100.0) / 100.0),
            _ => None,
        };
        Some(
            div()
                .id("version")
                .role(Role::Status)
                .aria_label(told.clone())
                .mx(dp(12.0))
                .mb(dp(12.0))
                .px(dp(12.0))
                .py(dp(9.0))
                .rounded(dp(12.0))
                .bg(colors.live.opacity(0.10))
                .flex()
                .flex_col()
                .gap(dp(8.0))
                .text_size(dp(13.0))
                .child(told)
                .children(share.map(|share| {
                    let track = div().h(dp(4.0)).w_full().rounded_full().bg(colors.rule);
                    track.child(
                        div()
                            .h_full()
                            .w(relative(share))
                            .rounded_full()
                            .bg(colors.live),
                    )
                }))
                .when(!buttons.is_empty(), |line| {
                    line.child(div().flex().justify_end().gap_2().children(buttons))
                }),
        )
    }

    /// Starts the wait anew after which the window folds by itself.
    fn used(&mut self, window: &Window, cx: &mut Context<Self>) {
        self.unused = None;
        if !look::now().folds || self.folded {
            return;
        }
        let wait = if self.chat || self.talk.has_body() {
            UNUSED_WITH_TEXT
        } else {
            UNUSED
        };
        self.unused = Some(cx.spawn_in(window, async move |this, cx| {
            cx.background_executor().timer(wait).await;
            let _ = in_window(&this, cx, |this, window, cx| {
                // Never away from a question, a failure or half a sentence.
                let needed = this.talk.question.is_some()
                    || this.talk.busy()
                    || this.talk.stopped()
                    || matches!(this.version, Some(News::Looking | News::Coming(..)))
                    || !this.input.read(cx).value().is_empty();
                if needed {
                    this.used(window, cx);
                } else {
                    this.fold(window, cx);
                }
            });
        }));
    }

    fn submit(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let text = self.input.read(cx).value().trim().to_owned();
        if text.is_empty() || text.chars().count() > LONGEST_MESSAGE {
            return;
        }
        self.link.send(Command::Send {
            text,
            chat_id: None,
        });
        self.orb.hop();
        self.input
            .update(cx, |input, cx| input.set_value("", window, cx));
    }

    /// Files from the button or dropped on the window or the ball. What was
    /// typed meanwhile belongs to them.
    fn give(&mut self, paths: &[PathBuf], window: &mut Window, cx: &mut Context<Self>) {
        let paths = paths.iter().filter_map(|path| path.to_str());
        let paths: Vec<String> = paths.take(MOST_FILES).map(str::to_owned).collect();
        if paths.is_empty() {
            return;
        }
        let text = self.input.read(cx).value().trim().to_owned();
        self.link.send(Command::GiveFiles { paths, text });
        self.input
            .update(cx, |input, cx| input.set_value("", window, cx));
        self.folded = false;
        if !self.still {
            self.orb.please();
        }
        self.used(window, cx);
        cx.notify();
    }

    fn pick_files(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let answer = cx.prompt_for_paths(PathPromptOptions {
            files: true,
            directories: false,
            multiple: true,
            prompt: None,
        });
        cx.spawn_in(window, async move |this, cx| {
            // Nothing when the person closes the dialog without choosing.
            if let Ok(Ok(Some(paths))) = answer.await {
                let _ = in_window(&this, cx, |this, window, cx| this.give(&paths, window, cx));
            }
        })
        .detach();
    }

    fn command(&mut self, command: Command) {
        if matches!(command, Command::Interrupt {} | Command::StopEverything {}) {
            self.talk.give_up();
            self.orb.show(self.talk.look());
        }
        self.link.send(command);
    }

    /// The ball: one click is for the microphone, two open the window. The
    /// keyboard has no second click, so there one press opens it.
    fn press_ball(&mut self, event: &ClickEvent, window: &mut Window, cx: &mut Context<Self>) {
        if event.is_keyboard() || event.click_count() > 1 {
            self.clicked = None;
            // The system lets a second click come later than we wait for it.
            if let Some((since, command)) = self.undo.take()
                && !event.is_keyboard()
                && since.elapsed() < Duration::from_secs(1)
            {
                self.link.send(command);
            }
            self.folded = false;
            self.used(window, cx);
            cx.notify();
            return;
        }
        self.clicked = Some(cx.spawn(async move |this, cx| {
            cx.background_executor().timer(SECOND_CLICK).await;
            let _ = this.update(cx, |this, cx| {
                this.clicked = None;
                let Some((_, command)) = this.talk.press_ball() else {
                    return;
                };
                if let Command::SetMuted { muted } = command {
                    let back = Command::SetMuted { muted: !muted };
                    this.undo = Some((Instant::now(), back));
                }
                this.link.send(command);
                if !this.still {
                    this.orb.please();
                }
                cx.notify();
            });
        }));
    }

    fn press_orb(&mut self, window: &Window, cx: &mut Context<Self>) {
        if let Some((_, command)) = self.talk.press() {
            self.command(command);
        }
        if !self.still {
            self.orb.please();
        }
        self.used(window, cx);
        cx.notify();
    }

    fn decide(&mut self, answer: Answer, cx: &mut Context<Self>) {
        let seen = self.asked.is_some_and(|since| since.elapsed() >= TOO_SOON);
        if answer != Answer::No && !seen {
            return;
        }
        if let Some(command) = self.talk.decide(answer) {
            self.command(command);
        }
        cx.notify();
    }

    fn escape(&mut self, _: &Escape, window: &mut Window, cx: &mut Context<Self>) {
        if self.talk.question.is_some() && !self.folded {
            self.decide(Answer::No, cx);
        } else if self.talk.busy() {
            self.command(Command::Interrupt {});
        } else if self.talk.has_body() && !self.talk.stopped() {
            self.talk.clear();
        } else {
            self.fold(window, cx);
        }
        cx.notify();
    }

    pub fn quit(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if let Some(quit) = self.quit.take() {
            self.places.borrow_mut().put_orb(None);
            self.desk.update(cx, |desk, cx| desk.close_all(cx));
            self.copied.update(cx, |copied, cx| copied.end(cx));
            self.tray = None;
            window.remove_window();
            cx.defer(quit);
        }
    }

    /// The orb keeps its own shadow, whatever the windows are made of.
    fn around(&self) -> Pixels {
        if self.folded { bare_margin() } else { margin() }
    }

    /// Between the edge of the window and the card: nothing when it hangs from
    /// the edge of the screen.
    fn above(&self) -> Pixels {
        if self.placement.docked() {
            px(0.0)
        } else {
            self.around()
        }
    }

    /// Fits the window to what is in it.
    fn fit(&mut self, card: Bounds<Pixels>, window: &mut Window, cx: &mut Context<Self>) {
        let around = self.around();
        let width = self.width(screen(window, cx));
        let high = card.size.height + around + self.above();
        let wanted = size(width + around * 2.0, high.ceil());
        self.placement.bare(self.folded);
        self.placement.fit(wanted, window, cx);
    }

    fn fold(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.folded = true;
        self.more = false;
        // Otherwise the text cursor would go on blinking out of sight.
        window.blur(cx);
        cx.notify();
    }

    /// Between the conversation and only the orb with its line.
    fn turn_chat(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.chat = !self.chat;
        self.places.borrow_mut().pin(CHAT, self.chat);
        if self.chat {
            self.talk.unread = false;
            self.lines.scroll_to_bottom();
        }
        self.used(window, cx);
        cx.notify();
    }

    fn width(&self, screen: Size<Pixels>) -> Pixels {
        let folded = if self.placement.docked() {
            HUNG_WIDTH
        } else {
            FOLDED_WIDTH
        };
        width_on(screen, if self.folded { folded } else { WIDTH })
    }

    fn orb_view(
        &mut self,
        side: f32,
        color: Hsla,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        let now = Instant::now();
        // After a rest the time in between did not pass for the orb.
        let passed = self
            .drawn
            .map_or(0.0, |before| (now - before).as_secs_f32().min(0.1));
        self.follow_voice(now);
        let before = self.orb.moves();
        self.orb.advance(passed, self.still);
        self.wave.advance(passed);
        self.drawn = self.moves().then_some(now);
        // Off the screen nobody sees it; coming back draws it again.
        if self.moves() && !self.away && !std::mem::replace(&mut self.painting, true) {
            match self.orb.pace().filter(|_| !self.wave.moves()) {
                None => style::next_picture(now, window, cx, |this| this.painting = false),
                Some(wait) => cx
                    .spawn(async move |this, cx| {
                        cx.background_executor().timer(wait).await;
                        let _ = this.update(cx, |this, cx| {
                            this.painting = false;
                            cx.notify();
                        });
                    })
                    .detach(),
            }
        }
        let points = (f32::from(dp(side)) * window.scale_factor()).round() as usize;
        let known = self.painted.as_ref();
        if before || known.is_none_or(|(_, side, shade)| (*side, *shade) != (points, color)) {
            let picture = self.orb.picture(points, color);
            if let Some((old, ..)) = self.painted.replace((picture, points, color)) {
                let _ = window.drop_image(old);
            }
        }
        let picture = self.painted.as_ref().map(|(picture, ..)| picture.clone());
        div()
            .size(dp(side))
            .relative()
            .child(self.orb_place())
            .children(picture.map(|picture| img(picture).size_full()))
    }

    /// Tells the other windows where the orb is, for they come out of it.
    fn orb_place(&self) -> impl IntoElement + use<> {
        let (places, number) = (self.places.clone(), self.placement.number());
        let seen = !self.still && !self.away;
        let told = move |bounds: Bounds<Pixels>, window: &mut Window, _: &mut App| {
            let pixels = |length: Pixels| f32::from(length) * window.scale_factor();
            let middle = bounds.center();
            let radius = pixels(bounds.size.width) * orb::RADIUS;
            let place = (number, [pixels(middle.x), pixels(middle.y)], radius);
            places.borrow_mut().put_orb(seen.then_some(place));
        };
        canvas(told, |_, (), _, _| {}).absolute().size_full()
    }

    fn orb_button(
        &mut self,
        side: f32,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        let language = self.talk.language;
        let folded = self.folded;
        let status = self.talk.status().say(language);
        let does = if folded {
            Some(Word::BallClicks)
        } else {
            self.talk.press().map(|(word, _)| word)
        };
        let label = match does {
            Some(word) => format!("JARVIS, {status}. {}", word.say(language)),
            None => format!("JARVIS, {status}"),
        };
        let live = colors.live;
        div()
            .id("orb")
            .role(Role::Button)
            .aria_label(label)
            .tab_index(0)
            .rounded_full()
            .cursor_pointer()
            .border_2()
            .border_color(transparent_black())
            .focus_visible(move |style| style.border_color(live))
            .on_click(cx.listener(|this, event: &ClickEvent, window, cx| {
                if this.folded {
                    this.press_ball(event, window, cx);
                } else {
                    this.press_orb(window, cx);
                }
            }))
            .child(self.orb_view(side, colors.live, window, cx))
    }

    /// The line to type in, with what belongs to a message.
    fn field(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let language = self.talk.language;
        let written = !self.input.read(cx).value().trim().is_empty();
        let input = Input::new(&self.input)
            .appearance(false)
            .small()
            .px_0()
            .aria_label(Word::Placeholder.say(language));
        let (live, soft, rule) = (colors.live, colors.soft, colors.rule);
        // What is being typed is never covered.
        let empty = self.input.read(cx).value().is_empty();
        let wave = if empty { self.wave.shown() } else { 0.0 };
        let rule = rule.blend(live.opacity(self.wave.person() * 0.6));
        div()
            .id("status")
            .role(Role::Status)
            .aria_label(self.talk.status().say(language))
            .stays_put()
            .flex_1()
            .min_w_0()
            .flex()
            .items_center()
            .gap(dp(2.0))
            .pl(dp(12.0))
            .pr(dp(4.0))
            .py(dp(4.0))
            .rounded_full()
            .border_1()
            .border_color(rule)
            .bg(live.opacity(0.06))
            .child(
                div()
                    .relative()
                    .flex_1()
                    .min_w_0()
                    .child(div().opacity(1.0 - wave).child(input))
                    .when(wave > 0.0, |line| line.child(self.wave.picture(live))),
            )
            .child(
                tool("give", "icons/paperclip.svg", Word::GiveFile.say(language))
                    .small()
                    .rounded_full()
                    .on_click(cx.listener(|this, _, window, cx| this.pick_files(window, cx))),
            )
            .child(
                tool("send", "icons/arrow-up.svg", Word::SendIt.say(language))
                    .small()
                    .rounded_full()
                    .disabled(!written)
                    .text_color(if written { live } else { soft })
                    .on_click(cx.listener(|this, _, window, cx| {
                        this.submit(window, cx);
                        this.used(window, cx);
                        cx.notify();
                    })),
            )
    }

    /// What is needed at any moment. The rest is one press away, with its name.
    fn tools(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let language = self.talk.language;
        let (word, command) = self.talk.microphone();
        let microphone = if self.talk.muted {
            "icons/mic-off.svg"
        } else {
            "icons/mic.svg"
        };
        let (icon, turn) = match (self.chat, self.talk.unread) {
            (true, _) => ("icons/panel-top.svg", Word::ToAgent),
            (false, true) => ("icons/message-square-dot.svg", Word::ToChatNew),
            (false, false) => ("icons/message-square.svg", Word::ToChat),
        };
        let live = colors.live;
        div()
            .flex()
            .flex_shrink_0()
            .items_center()
            .child(
                // It glows as loud as it hears.
                div()
                    .rounded_full()
                    .bg(live.opacity(self.wave.person() * 0.45))
                    .child(
                        tool("microphone", microphone, word.say(language))
                            .small()
                            .rounded_full()
                            .on_click(
                                cx.listener(move |this, _, _, _| this.link.send(command.clone())),
                            ),
                    ),
            )
            .when(!self.talk.trusted.is_empty(), |bar| {
                let told = Word::AskAgain.say(language);
                let label = format!("{told} {}", self.talk.trusted.join(", "));
                bar.child(
                    tool("trusted", "icons/shield-check.svg", label)
                        .small()
                        .on_click(
                            cx.listener(|this, _, _, _| this.link.send(Command::EndTrust {})),
                        ),
                )
            })
            .child(
                tool("stop", "icons/octagon-x.svg", Word::StopAll.say(language))
                    .small()
                    .on_click(cx.listener(|this, _, _, cx| {
                        this.command(Command::StopEverything {});
                        cx.notify();
                    })),
            )
            .child(
                tool("chat", icon, turn.say(language))
                    .small()
                    .when(self.talk.unread, |button| button.text_color(live))
                    .on_click(cx.listener(|this, _, window, cx| this.turn_chat(window, cx))),
            )
            .child(
                tool("more", "icons/ellipsis.svg", Word::More.say(language))
                    .small()
                    .on_click(cx.listener(|this, _, window, cx| {
                        this.more = !this.more;
                        this.used(window, cx);
                        cx.notify();
                    })),
            )
            .child(
                tool("fold", "icons/chevron-up.svg", Word::Fold.say(language))
                    .small()
                    .on_click(cx.listener(|this, _, window, cx| this.fold(window, cx))),
            )
    }

    /// One row: the orb, the line and the buttons.
    fn bar(
        &mut self,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        div()
            .flex()
            .items_center()
            .gap(dp(4.0))
            .pl(dp(4.0))
            .pr(dp(8.0))
            .child(
                div()
                    .flex_shrink_0()
                    .child(self.orb_button(ORB, colors, window, cx)),
            )
            .child(self.field(colors, cx))
            .child(self.tools(colors, cx))
    }

    /// Over the conversation: the orb, what it does, and the buttons.
    fn head(
        &mut self,
        colors: &Colors,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) -> impl IntoElement {
        let status = self.talk.tells().say(self.talk.language);
        div()
            .flex()
            .items_center()
            .gap(dp(6.0))
            .pl(dp(6.0))
            .pr(dp(8.0))
            .py(dp(2.0))
            .border_b_1()
            .border_color(colors.rule)
            .child(
                div()
                    .flex_shrink_0()
                    .child(self.orb_button(CHAT_ORB, colors, window, cx)),
            )
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .truncate()
                    .text_size(dp(13.0))
                    .text_color(colors.soft)
                    .child(status),
            )
            .child(self.tools(colors, cx))
    }

    /// As high as what was said, up to `longest`; then it is scrolled.
    fn conversation(&self, colors: &Colors, longest: Pixels) -> impl IntoElement + use<> {
        let mut lines: Vec<AnyElement> = Vec::new();
        for (number, line) in self.talk.lines() {
            lines.push(match line.role {
                Speaker::You => div()
                    .w_full()
                    .flex()
                    .justify_end()
                    .child(
                        div()
                            .max_w(relative(0.85))
                            .px(dp(11.0))
                            .py(dp(6.0))
                            .rounded(dp(14.0))
                            .bg(colors.live.opacity(0.16))
                            .stays_put()
                            .child(line.text.clone()),
                    )
                    .into_any_element(),
                Speaker::Assistant => div()
                    .w_full()
                    .stays_put()
                    .child(prose(("line", number), &line.text))
                    .into_any_element(),
            });
        }
        if lines.is_empty() {
            let word = if self.talk.status() == Word::Locked {
                Word::Locked
            } else {
                Word::ChatEmpty
            };
            let empty = div().py(dp(10.0)).text_color(colors.soft);
            let empty = empty.flex().justify_center();
            let told = empty.child(word.say(self.talk.language));
            lines.push(told.into_any_element());
        }
        div()
            .id("conversation")
            .role(Role::Log)
            .px(dp(14.0))
            .py(dp(10.0))
            .flex()
            .flex_col()
            .gap(dp(10.0))
            .max_h(longest)
            .overflow_y_scroll()
            .track_scroll(&self.lines)
            .children(lines)
    }

    /// What opens windows of its own, and the way out.
    fn others(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let language = self.talk.language;
        let (leaves, told) = if self.tray.is_some() {
            (Word::AwayShort, Word::Away)
        } else {
            (Word::Quit, Word::Quit)
        };
        let named = |id: &'static str, icon: &'static str, word: Word| {
            Button::new(id)
                .ghost()
                .small()
                .icon(Icon::empty().path(icon))
                .label(word.say(language))
        };
        div()
            .flex()
            .flex_wrap()
            .gap(dp(2.0))
            .px(dp(8.0))
            .py(dp(5.0))
            .border_t_1()
            .border_color(colors.rule)
            .child(
                named("book", "icons/list-checks.svg", Word::Book).on_click(cx.listener(
                    |this, _, _, cx| {
                        this.desk.update(cx, |desk, cx| desk.open_book(None, cx));
                    },
                )),
            )
            .child(
                named("plugins", "icons/puzzle.svg", Word::Plugins).on_click(cx.listener(
                    |this, _, _, cx| {
                        let desk = &this.desk;
                        desk.update(cx, |desk, cx| desk.open_settings_at("plugins", cx));
                    },
                )),
            )
            .child(
                named("settings", "icons/settings.svg", Word::Settings).on_click(cx.listener(
                    |this, _, _, cx| {
                        this.desk.update(cx, |desk, cx| desk.open_settings(cx));
                    },
                )),
            )
            .when(self.desk.read(cx).has_windows(), |all| {
                all.child(
                    named("arrange", "icons/layout-grid.svg", Word::ArrangeShort)
                        .tooltip(Word::Arrange.say(language))
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.desk.update(cx, |desk, cx| desk.arrange(cx));
                        })),
                )
            })
            .child(
                named("quit", "icons/close.svg", leaves)
                    .tooltip(told.say(language))
                    .on_click(cx.listener(|this, _, window, cx| this.leave(window, cx))),
            )
    }

    /// The whole question, and the two answers. Enter in the input answers
    /// nothing: only a button does.
    fn question(
        &mut self,
        colors: &Colors,
        longest: Pixels,
        cx: &mut Context<Self>,
    ) -> Option<impl IntoElement + use<>> {
        let question = self.talk.question.clone()?;
        self.asked.get_or_insert_with(Instant::now);
        let language = self.talk.language;
        let warning = question.warning.map(|word| word.say(language));
        let read = [&question.title, &question.detail]
            .into_iter()
            .map(String::as_str)
            .chain(warning)
            .collect::<Vec<_>>()
            .join("\n");
        let longer = (!question.trust.is_empty()).then(|| {
            let covers = format!("{} {}", Word::WouldCover.say(language), question.trust);
            div()
                .flex()
                .flex_col()
                .items_start()
                .gap_1()
                .child(
                    Button::new("longer")
                        .label(Word::AllowLonger.say(language))
                        .on_click(cx.listener(|this, _, _, cx| {
                            this.decide(Answer::UntilLock, cx);
                        })),
                )
                .child(
                    div()
                        .text_size(dp(13.0))
                        .text_color(colors.soft)
                        .child(covers),
                )
        });
        let answers = div()
            .flex()
            .gap_2()
            .child(
                Button::new("deny")
                    .label(Word::Deny.say(language))
                    .on_click(cx.listener(|this, _, _, cx| this.decide(Answer::No, cx))),
            )
            .child(
                Button::new("allow")
                    .map(|button| match warning {
                        Some(_) => button.danger(),
                        None => button.primary(),
                    })
                    .label(Word::Allow.say(language))
                    .on_click(cx.listener(|this, _, _, cx| this.decide(Answer::Once, cx))),
            );
        Some(
            div()
                .px(dp(14.0))
                .pb(dp(12.0))
                .flex()
                .flex_col()
                .gap(dp(10.0))
                .child(
                    div()
                        .id("question")
                        .role(Role::Alert)
                        .aria_label(read)
                        .flex()
                        .flex_col()
                        .gap_2()
                        .max_h(longest)
                        .overflow_y_scroll()
                        .track_scroll(&self.scroll)
                        .child(
                            div()
                                .w_full()
                                .font_weight(FontWeight::SEMIBOLD)
                                .child(question.title),
                        )
                        .when(!question.detail.is_empty(), |all| {
                            all.child(div().w_full().child(question.detail))
                        }),
                )
                .children(warning.map(|text| {
                    div()
                        .w_full()
                        .text_size(dp(13.0))
                        .text_color(colors.bad)
                        .child(text)
                }))
                .child(answers)
                .children(longer),
        )
    }

    fn body(&self, colors: &Colors, longest: Pixels, cx: &mut Context<Self>) -> impl IntoElement {
        let language = self.talk.language;
        let text = |text: String| div().w_full().child(text);
        let small = |words: &str| {
            text(words.to_owned())
                .text_size(dp(13.0))
                .text_color(colors.soft)
        };
        let mut read = Vec::new();
        let content = match &self.talk.body {
            None => vec![],
            Some(Body::Problem(problem)) => {
                read.push(problem.clone());
                vec![text(problem.clone()).text_color(colors.bad)]
            }
            Some(Body::Told(word, about)) => {
                let told = word.say(language).to_owned();
                read.extend([told.clone(), about.clone()]);
                let mut all = vec![text(told).font_weight(FontWeight::MEDIUM)];
                if !about.is_empty() {
                    all.push(text(about.clone()));
                }
                all
            }
        };
        let again = self.talk.stopped().then(|| {
            Button::new("again")
                .label(Word::TryAgain.say(language))
                .on_click(cx.listener(|this, _, _, _| this.link.send(Command::Wake {})))
        });
        let set_up = self.talk.needs_set_up().then(|| {
            Button::new("set up")
                .primary()
                .label(Word::SetupContinue.say(language))
                .on_click(cx.listener(|this, _, _, cx| {
                    this.desk.update(cx, |desk, cx| desk.set_up(cx));
                }))
        });
        let hide = (self.talk.body.is_some() && !self.talk.stopped()).then(|| {
            Button::new("hide")
                .ghost()
                .label(Word::Hide.say(language))
                .on_click(cx.listener(|this, _, _, cx| {
                    this.talk.clear();
                    cx.notify();
                }))
        });
        div()
            .px(dp(14.0))
            .pb(dp(12.0))
            .flex()
            .flex_col()
            .gap(dp(10.0))
            .when(!content.is_empty(), |body| {
                body.child(
                    div()
                        .id("answer")
                        .role(Role::Status)
                        .aria_label(read.join("\n"))
                        .flex()
                        .flex_col()
                        .gap_2()
                        .max_h(longest)
                        .overflow_y_scroll()
                        .track_scroll(&self.scroll)
                        .children(content),
                )
            })
            .children(self.talk.remark().map(|remark| small(remark).line_clamp(3)))
            .when(again.is_some() || hide.is_some(), |body| {
                let buttons = div().flex().gap_2();
                body.child(buttons.children(set_up).children(again).children(hide))
            })
    }
}

fn told_of(news: &News, language: Language) -> String {
    let (word, version) = match news {
        News::Looking => (Word::VersionLooking, ""),
        News::Latest => (Word::VersionLatest, ""),
        News::Failed => (Word::VersionFailed, ""),
        News::Found(version) => (Word::VersionFound, version.as_str()),
        News::Coming(version, _) => (Word::VersionComing, version.as_str()),
        News::Ready(version) => (Word::VersionReady, version.as_str()),
        News::Done(version) => (Word::VersionDone, version.as_str()),
        News::Leave => (Word::VersionComing, ""),
    };
    word.say(language).replace("{}", version)
}

impl Render for Assistant {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let screen = screen(window, cx);
        let longest = dp(LONGEST_BODY)
            .min(screen.height - dp(AROUND_BODY))
            .max(dp(80.0));
        let docked = self.placement.docked();
        let card = if self.folded && docked {
            div()
                .pt(dp(3.0))
                .child(self.orb_button(HUNG_BALL, &colors, window, cx))
        } else if self.folded {
            div()
                .flex()
                .flex_col()
                .items_center()
                .gap(dp(3.0))
                .child(
                    div()
                        .rounded_full()
                        .child(self.orb_button(BALL, &colors, window, cx)),
                )
                .child(
                    div()
                        .px(dp(8.0))
                        .py(dp(1.0))
                        .rounded_full()
                        .bg(colors.surface)
                        .border_1()
                        .border_color(colors.rule)
                        .text_size(dp(11.0))
                        .whitespace_nowrap()
                        .child(self.talk.tells().say(self.talk.language)),
                )
        } else {
            let bar = if self.chat {
                self.head(&colors, window, cx).into_any_element()
            } else {
                self.bar(&colors, window, cx).into_any_element()
            };
            let bar = style::come("opens", self.still, bar);
            let conversation = self.chat.then(|| {
                let most = if self.talk.question.is_some() {
                    dp(CHAT_BESIDE)
                } else {
                    let room = screen.height - dp(AROUND_BODY);
                    dp(LONGEST_CHAT).min(room).max(dp(80.0))
                };
                self.conversation(&colors, most)
            });
            let field = self.chat.then(|| {
                let field = self.field(&colors, cx);
                div().flex().px(dp(8.0)).pb(dp(8.0)).child(field)
            });
            let longest = if self.chat {
                (longest - dp(CHAT_BESIDE)).max(dp(80.0))
            } else {
                longest
            };
            let body = match self.question(&colors, longest, cx) {
                Some(question) => Some(style::come("asks", self.still, question)),
                None if self.talk.has_body() => {
                    let body = self.body(&colors, longest.min(dp(LONGEST_NEWS)), cx);
                    Some(style::come("says", self.still, body))
                }
                None => None,
            };
            card(&colors)
                .w(self.width(screen))
                .when(docked, |card| card.border_t_0())
                .child(bar)
                .when(self.more, |card| {
                    card.child(style::come("more", self.still, self.others(&colors, cx)))
                })
                .children(self.version_line(&colors, cx))
                .children(conversation)
                .children(body)
                .children(field)
        };
        div()
            .key_context("Assistant")
            .on_action(cx.listener(Self::escape))
            .size_full()
            .flex()
            .flex_col()
            .items_center()
            .pt(self.above())
            .text_size(dp(14.0))
            .text_color(colors.ink)
            .on_children_prepainted(move |cards, window, cx| {
                if let Some(&card) = cards.first() {
                    let _ = this.update(cx, |this, cx| this.fit(card, window, cx));
                }
            })
            .child(
                card.flex_shrink_0()
                    .moves_window()
                    .rounded(look::now().corner())
                    .when(docked && !self.folded, |card| card.rounded_t_none())
                    .drag_over::<ExternalPaths>(move |style, _, _, _| {
                        style.bg(colors.live.opacity(0.25))
                    })
                    .on_drop(cx.listener(|this, files: &ExternalPaths, window, cx| {
                        this.give(files.paths(), window, cx);
                    }))
                    .on_mouse_move(cx.listener(|this, _, window, cx| this.used(window, cx))),
            )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    // `gpui_kit::*` has a `test` of its own, which expands to this one.
    use crate::desk::Name;
    use crate::first::Step;
    use crate::style::Placed as _;
    use core::prelude::v1::test;
    use jarvis_protocol::{Accent, CopiedAct, Look, Theme, Trial, Updates, WindowsAct};
    use jarvis_protocol::{ErrorCode, LessonAct, Line, Playing, Problem, Role as Speaker, State};

    struct Bench<'a, S> {
        view: Entity<Assistant>,
        tell: async_channel::Sender<Update>,
        sent: S,
        wishes: std::sync::mpsc::Receiver<Wish>,
        cx: &'a mut VisualTestContext,
    }

    fn open(cx: &mut TestAppContext) -> Bench<'_, impl Fn() -> Vec<Command>> {
        cx.update(|cx| {
            gpui_kit::init(cx);
            cx.bind_keys([
                KeyBinding::new("escape", Escape, Some("Assistant")),
                KeyBinding::new("escape", Escape, Some("First")),
                KeyBinding::new("right", crate::tour::On, Some("Tour")),
            ]);
        });
        let (link, sent) = Link::unconnected();
        let (tell, updates) = async_channel::unbounded();
        let (mut view, mut wished) = (None, None);
        let (_, cx) = cx.add_window_view(|window, cx| {
            let assistant = cx.new(|cx| {
                let (updater, wishes) = Updater::unconnected();
                wished = Some(wishes);
                let places = SharedPlaces::default();
                Assistant::new(link, updates, Some(updater), places, |_| {}, window, cx)
            });
            view = Some(assistant.clone());
            gpui_kit::base::Root::new(assistant, window, cx)
        });
        let mut bench = Bench {
            view: view.unwrap(),
            tell,
            sent,
            wishes: wished.unwrap(),
            cx,
        };
        bench.tell(Event::Snapshot {
            name: "JARVIS".into(),
            language: "en".into(),
            state: State::Listening,
            muted: false,
            configured: true,
            chat_id: "a".into(),
            lines: vec![],
            chats: vec![],
            look: crate::look::tests::plain(),
        });
        bench
    }

    impl<S: Fn() -> Vec<Command>> Bench<'_, S> {
        fn tell(&mut self, event: Event) {
            self.learn(Update::Event(event));
        }

        fn learn(&mut self, update: Update) {
            self.tell.try_send(update).unwrap();
            self.cx.run_until_parked();
        }

        fn write(&mut self, text: &str) {
            let input = self.view.read_with(self.cx, |view, _| view.input.clone());
            self.cx
                .update(|window, cx| input.update(cx, |input, cx| input.focus(window, cx)));
            self.cx.simulate_input(text);
        }

        fn written(&mut self) -> String {
            self.view
                .read_with(self.cx, |view, cx| view.input.read(cx).value().to_string())
        }
    }

    #[gpui_kit::test]
    fn away_it_works_on_and_comes_back_for_a_question(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let orders = std::rc::Rc::new(std::cell::RefCell::new(vec![]));
        let taken = orders.clone();
        let view = bench.view.clone();
        view.update_in(bench.cx, |view, window, cx| {
            // Without a picture beside the clock there would be no way back.
            view.go(true, window, cx);
            assert!(!view.away);
            view.tray = Some(Tray::that(move |order| taken.borrow_mut().push(order)));
            view.leave(window, cx);
            assert!(view.away);
        });
        let told = |orders: &[Order]| {
            let told = orders.iter().filter(|one| matches!(one, Order::Tell(_)));
            told.count()
        };
        assert_eq!(told(&orders.borrow()), 1);
        bench.tell(Event::StateChanged {
            state: State::Speaking,
        });
        assert!(view.read_with(bench.cx, |view, _| view.away));
        assert!(orders.borrow().iter().any(|order| matches!(
            order,
            Order::Show(shown) if shown.tip == "JARVIS: Speaking" && shown.light == Light::On
        )));
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Show,
        });
        assert!(!view.read_with(bench.cx, |view, _| view.away));
        view.update_in(bench.cx, |view, window, cx| view.go(true, window, cx));
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert!(!view.read_with(bench.cx, |view, _| view.away));
        view.update_in(bench.cx, |view, window, cx| {
            view.choose(tray::Choice::Turn, window, cx);
            assert!(view.away);
            view.choose(tray::Choice::StopAll, window, cx);
            view.choose(tray::Choice::Quit, window, cx);
        });
        assert_eq!(told(&orders.borrow()), 1);
        assert_eq!(orders.borrow().last(), Some(&Order::End));
        assert_eq!((bench.sent)(), [Command::StopEverything {}]);
    }

    fn send(text: &str) -> Command {
        Command::Send {
            text: text.into(),
            chat_id: None,
        }
    }

    #[gpui_kit::test]
    fn enter_sends_what_was_typed(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.write("  привет  ");
        bench.cx.simulate_keystrokes("enter");
        assert_eq!((bench.sent)(), [send("привет")]);
        assert_eq!(bench.written(), "");
        bench.cx.simulate_keystrokes("enter");
        assert_eq!((bench.sent)(), []);
    }

    #[gpui_kit::test]
    fn the_empty_line_says_what_he_is_doing(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let mut says = |state| {
            bench.tell(Event::StateChanged { state });
            bench
                .view
                .read_with(bench.cx, |view, _| view.hinted.unwrap().0)
        };
        assert!(says(State::Speaking) == Word::Speaking);
        assert!(says(State::Listening) == Word::Placeholder);
        assert!(says(State::Thinking) == Word::Thinking);
    }

    #[gpui_kit::test]
    fn a_message_that_was_refused_comes_back(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let problem = Problem {
            code: ErrorCode::Locked,
            message: "JARVIS is locked.".into(),
        };
        bench.learn(Update::Refused(send("hello"), problem));
        assert_eq!(bench.written(), "hello");
    }

    #[gpui_kit::test]
    fn escape_stops_then_clears_then_folds(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.tell(Event::Refused {
            title: "Delete the file".into(),
        });
        bench.tell(Event::StateChanged {
            state: State::Speaking,
        });
        bench.write("");
        bench.cx.simulate_keystrokes("escape");
        assert_eq!((bench.sent)(), [Command::Interrupt {}]);
        bench.tell(Event::StateChanged {
            state: State::Listening,
        });
        let shown = |bench: &mut Bench<_>| {
            let look = |view: &Assistant, _: &App| (view.talk.has_body(), view.folded);
            bench.view.read_with(bench.cx, look)
        };
        assert_eq!(shown(&mut bench), (true, false));
        bench.cx.simulate_keystrokes("escape");
        assert_eq!(shown(&mut bench), (false, false));
        bench.cx.simulate_keystrokes("escape");
        assert_eq!(shown(&mut bench), (false, true));
        assert_eq!((bench.sent)(), []);
    }

    #[gpui_kit::test]
    fn a_long_answer_is_only_in_the_chat(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let high = |bench: &mut Bench<_>| {
            bench.cx.run_until_parked();
            let view = &bench.view;
            view.read_with(bench.cx, |view, _| view.placement.height())
        };
        let alone = high(&mut bench);
        let say = |role, bench: &mut Bench<_>| {
            let text = "a long answer that goes on and on. ".repeat(60);
            bench.tell(Event::Said {
                chat_id: "a".into(),
                line: Line { role, text },
            });
        };
        say(Speaker::You, &mut bench);
        say(Speaker::Assistant, &mut bench);
        assert_eq!(high(&mut bench), alone, "the panel does not grow");
        let turn = |bench: &mut Bench<_>| {
            let view = bench.view.clone();
            view.update_in(bench.cx, |view, window, cx| {
                view.turn_chat(window, cx);
                (view.chat, view.talk.unread)
            })
        };
        assert!(bench.view.read_with(bench.cx, |view, _| view.talk.unread));
        assert_eq!(turn(&mut bench), (true, false));
        let chat = high(&mut bench);
        assert!(chat > alone);
        for _ in 0..5 {
            say(Speaker::Assistant, &mut bench);
        }
        assert_eq!(high(&mut bench), chat, "what is longer is scrolled");
        bench.view.read_with(bench.cx, |view, _| {
            assert_eq!(view.places.borrow().pinned(CHAT), Some(true));
        });
        assert_eq!(turn(&mut bench), (false, false));
        assert_eq!(high(&mut bench), alone);
        // Not even the ball opens for an answer, but it does for a question.
        let view = bench.view.clone();
        view.update_in(bench.cx, |view, window, cx| view.fold(window, cx));
        say(Speaker::Assistant, &mut bench);
        assert!(bench.view.read_with(bench.cx, |view, _| view.folded));
        bench.tell(question());
        assert!(!bench.view.read_with(bench.cx, |view, _| view.folded));
    }

    #[gpui_kit::test]
    fn one_click_on_the_ball_is_for_the_microphone_and_two_open(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.tell(Event::StateChanged {
            state: State::Listening,
        });
        (bench.sent)();
        let click = |bench: &mut Bench<_>, count: usize| {
            let event = ClickEvent::Mouse(MouseClickEvent {
                down: MouseDownEvent {
                    click_count: count,
                    ..Default::default()
                },
                up: MouseUpEvent {
                    click_count: count,
                    ..Default::default()
                },
            });
            bench.view.update_in(bench.cx, |view, window, cx| {
                view.folded = true;
                view.press_ball(&event, window, cx);
            });
        };
        let wait = |bench: &mut Bench<_>| {
            bench.cx.executor().advance_clock(SECOND_CLICK * 2);
            bench.cx.run_until_parked();
        };
        let folded = |bench: &mut Bench<_>| bench.view.read_with(bench.cx, |view, _| view.folded);
        click(&mut bench, 1);
        assert_eq!((bench.sent)(), [], "it may still become a double click");
        wait(&mut bench);
        assert_eq!((bench.sent)(), [Command::SetMuted { muted: true }]);
        assert!(folded(&mut bench));
        // A slow second click takes back what the first one did.
        click(&mut bench, 2);
        assert_eq!((bench.sent)(), [Command::SetMuted { muted: false }]);
        assert!(!folded(&mut bench));
        click(&mut bench, 1);
        click(&mut bench, 2);
        wait(&mut bench);
        assert_eq!((bench.sent)(), []);
        assert!(!folded(&mut bench));
    }

    #[gpui_kit::test]
    fn a_file_goes_to_the_core_with_what_was_typed(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.write("shorten it");
        (bench.sent)();
        bench.view.update_in(bench.cx, |view, window, cx| {
            view.folded = true;
            view.give(&[], window, cx);
            view.give(&["C:/a.pdf".into()], window, cx);
            assert!(!view.folded);
        });
        let given = Command::GiveFiles {
            paths: vec!["C:/a.pdf".into()],
            text: "shorten it".into(),
        };
        assert_eq!((bench.sent)(), [given]);
        assert_eq!(bench.written(), "");
    }

    #[gpui_kit::test]
    fn where_windows_cannot_hide_the_stage_folds_it(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let stage = |open| Event::StageShown {
            open,
            x: 960,
            y: 52,
            radius: 27,
        };
        bench.tell(stage(true));
        let shown = |view: &Assistant, _: &App| (view.away, view.folded, view.stage.is_some());
        assert_eq!(bench.view.read_with(bench.cx, shown), (false, true, true));
        bench.tell(stage(false));
        assert_eq!(bench.view.read_with(bench.cx, shown), (false, true, false));
    }

    #[gpui_kit::test]
    fn a_failure_unfolds_the_window(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench
            .view
            .update_in(bench.cx, |view, window, cx| view.fold(window, cx));
        bench.tell(Event::Refused {
            title: "Delete the file".into(),
        });
        assert!(!bench.view.read_with(bench.cx, |view, _| view.folded));
    }

    fn question() -> Event {
        Event::Question {
            id: "1".into(),
            nonce: "n".into(),
            title: "Delete the file?".into(),
            detail: "C:/a.txt".into(),
            danger: jarvis_protocol::Danger::Destructive,
            trust: String::new(),
        }
    }

    #[gpui_kit::test]
    fn only_the_button_approves_and_not_at_once(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench
            .view
            .update_in(bench.cx, |view, window, cx| view.fold(window, cx));
        bench.write("");
        bench.tell(question());
        assert!(!bench.view.read_with(bench.cx, |view, _| view.folded));
        bench.cx.simulate_keystrokes("enter space");
        let allow = |bench: &mut Bench<_>| {
            bench
                .view
                .update(bench.cx, |view, cx| view.decide(Answer::Once, cx));
        };
        allow(&mut bench);
        assert_eq!((bench.sent)(), []);
        bench.view.update(bench.cx, |view, _| {
            view.asked = Instant::now().checked_sub(TOO_SOON);
        });
        allow(&mut bench);
        allow(&mut bench);
        let (id, nonce, lasting) = ("1".to_owned(), "n".to_owned(), false);
        assert_eq!(
            (bench.sent)(),
            [Command::ApproveQuestion { id, nonce, lasting }]
        );
    }

    #[gpui_kit::test]
    fn allowing_longer_is_a_separate_answer(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let mut asked = question();
        if let Event::Question { trust, .. } = &mut asked {
            *trust = "messages to Anna".into();
        }
        bench.tell(asked);
        bench.view.update(bench.cx, |view, cx| {
            view.asked = Instant::now().checked_sub(TOO_SOON);
            view.decide(Answer::UntilLock, cx);
        });
        let (id, nonce, lasting) = ("1".to_owned(), "n".to_owned(), true);
        assert_eq!(
            (bench.sent)(),
            [Command::ApproveQuestion { id, nonce, lasting }]
        );
        let labels = vec!["messages to Anna".to_owned()];
        bench.tell(Event::Trusted { labels });
        let trusted = |bench: &mut Bench<_>| {
            let count = |view: &Assistant, _: &App| view.talk.trusted.len();
            bench.view.read_with(bench.cx, count)
        };
        assert_eq!(trusted(&mut bench), 1);
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert_eq!(trusted(&mut bench), 0);
    }

    #[gpui_kit::test]
    fn a_newer_version_is_offered_quietly(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let (wanted, now) = (Updates::Install, true);
        bench.tell(Event::UpdatesWanted { wanted, now });
        assert!(matches!(
            bench.wishes.try_recv(),
            Ok(Wish::Wanted(Updates::Install))
        ));
        assert!(matches!(bench.wishes.try_recv(), Ok(Wish::Look)));
        let ready = News::Ready("2.0.1".into());
        bench.learn(Update::Version(ready.clone()));
        let shown = bench
            .view
            .read_with(bench.cx, |view, _| view.version.clone());
        assert_eq!(shown, Some(ready));
        // A conversation goes on beside it.
        bench.write("hello");
        bench.cx.simulate_keystrokes("enter");
        assert_eq!((bench.sent)(), [send("hello")]);
        assert!(bench.wishes.try_recv().is_err(), "nobody pressed anything");
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert!(matches!(bench.wishes.try_recv(), Ok(Wish::Rescue)));
    }

    #[gpui_kit::test]
    fn told_to_go_it_closes_with_the_core(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert_eq!(bench.cx.windows().len(), 1, "a failure stays to be read");
        bench.learn(Update::Left);
        assert_eq!(bench.cx.windows().len(), 0);
    }

    #[gpui_kit::test]
    fn escape_refuses_the_question_first(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.write("");
        bench.tell(question());
        bench.tell(Event::StateChanged {
            state: State::Speaking,
        });
        bench.cx.simulate_keystrokes("escape escape");
        let id = "1".to_owned();
        assert_eq!(
            (bench.sent)(),
            [Command::CancelQuestion { id }, Command::Interrupt {}]
        );
    }

    #[gpui_kit::test]
    fn each_voice_is_seen_only_while_it_is_the_one_that_counts(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench
            .view
            .update(bench.cx, |view, _| (view.still, view.away) = (false, true));
        let state = |state| Event::StateChanged { state };
        let heard = |bench: &mut Bench<_>| {
            bench.view.update(bench.cx, |view, _| {
                view.follow_voice(Instant::now() + Duration::from_secs(1));
                view.wave.advance(0.05);
                let seen = view.wave.shown() > 0.0;
                view.wave = Wave::new();
                seen
            })
        };
        bench.tell(state(State::Listening));
        bench.tell(Event::Level { value: 0.6 });
        assert!(heard(&mut bench));
        bench.tell(state(State::Speaking));
        bench.tell(Event::Level { value: 0.6 });
        assert!(!heard(&mut bench), "that is himself in the microphone");
        let voice = || Event::Voice {
            levels: vec![0.4, 0.6],
            step: 20,
            wait: 100,
        };
        bench.tell(voice());
        assert!(heard(&mut bench));
        bench.tell(voice());
        bench.tell(state(State::Listening));
        assert!(
            !heard(&mut bench),
            "he was stopped, so the rest is not heard"
        );
        bench.tell(Event::MutedChanged { muted: true });
        bench.tell(Event::Level { value: 0.6 });
        assert!(!heard(&mut bench));
    }

    #[gpui_kit::test]
    fn at_rest_nothing_is_drawn(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.view.update(bench.cx, |view, cx| {
            view.still = true;
            cx.notify();
        });
        bench.cx.run_until_parked();
        assert!(!bench.view.read_with(bench.cx, |view, _| view.orb.moves()));
        bench.tell(Event::Level { value: 0.001 });
        assert!(!bench.view.read_with(bench.cx, |view, _| view.orb.moves()));
    }

    #[gpui_kit::test]
    fn the_tour_teaches_by_doing(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Tour,
        });
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Tour,
        });
        assert_eq!(bench.cx.windows().len(), 2, "there is one of it");
        assert!(bench.desk(|desk| desk.has_windows()));
        let tour = bench.desk(|desk| desk.tour()).unwrap();
        let window = tour.read_with(bench.cx, |tour, _| tour.window);
        let mut inside = VisualTestContext::from_window(window, bench.cx);
        // Every page can be drawn; going on stops at the last one.
        let mut said = 0;
        for _ in 0..10 {
            inside.run_until_parked();
            tour.update(&mut inside, |tour, cx| {
                for i in 0..4 {
                    tour.press(i, cx);
                }
            });
            inside.run_until_parked();
            for command in (bench.sent)() {
                match command {
                    Command::Send { .. } => said += 1,
                    Command::OpenSettings {} => {}
                    other => panic!("{other:?}"),
                }
            }
            inside.simulate_keystrokes("right");
        }
        assert!(said >= 10, "{said}");
        // Two examples of the first and two of the second part were pressed.
        bench.view.read_with(bench.cx, |view, _| {
            let places = view.places.borrow();
            let done = [0, 1, 2, 3].map(|i| places.was_told(&format!("step {i}")));
            assert_eq!(done, [true, true, false, false]);
        });
        assert!(!bench.written().is_empty(), "left for the person to send");
        // Without the core there is nobody to try it with.
        bench.learn(Update::Stopped(crate::link::Reason::NotSetUp));
        (bench.sent)();
        tour.update(bench.cx, |tour, cx| tour.press(0, cx));
        assert_eq!((bench.sent)(), []);
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Close,
        });
        assert!(bench.desk(|desk| desk.tour()).is_none());
    }

    /// Another window that shows something of the assistant, as the greeting does.
    struct Guest(Entity<Assistant>);

    impl Render for Guest {
        fn render(&mut self, _: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
            let language = self.0.read(cx).talk.language;
            self.0.update(cx, |_, _| ());
            div().child(Word::Hello.say(language))
        }
    }

    #[gpui_kit::test]
    fn it_still_hears_the_core_when_another_window_is_gone(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let view = bench.view.clone();
        let guest = bench.cx.cx.add_window(|_, _| Guest(view));
        bench.cx.run_until_parked();
        let _ = guest.update(&mut bench.cx.cx, |_, window, _| window.remove_window());
        bench.cx.run_until_parked();
        bench.tell(new_here(false));
        (bench.sent)();
        bench.tell(offer("en"));
        assert!(bench.desk(|desk| desk.first()).is_some());
    }

    fn offer(language: &str) -> Event {
        let choice = |value: &str| jarvis_protocol::Choice {
            value: value.into(),
            label: value.to_uppercase(),
        };
        let model = |id: &str, local: bool, key| jarvis_protocol::SetupModel {
            id: id.into(),
            name: id.to_uppercase(),
            note: String::new(),
            local,
            found: local,
            key,
            link: String::new(),
            link_name: String::new(),
            address: String::new(),
            steps: vec!["one".into(), "two".into()],
            copy_text: String::new(),
            consent: if local { "" } else { "it is sent there" }.into(),
        };
        use jarvis_protocol::KeyUse;
        Event::SetupShown {
            only_model: false,
            language: language.into(),
            languages: ["en", "ru", "uz"].map(choice).into(),
            country: "UZ".into(),
            system: "windows".into(),
            systems: ["windows", "mac"].map(choice).into(),
            models: vec![
                model("cloud", false, KeyUse::Needed),
                model("near", true, KeyUse::None),
            ],
            terms: vec![jarvis_protocol::SetupTerm {
                title: "Terms".into(),
                text: "Be good".into(),
            }],
            agree: "I agree".into(),
            controls: ["ask", "on", "off"]
                .map(|value| jarvis_protocol::SetupControl {
                    value: value.into(),
                    label: value.into(),
                    help: String::new(),
                    rights: vec![jarvis_protocol::SetupRight {
                        icon: "eye".into(),
                        title: "Look".into(),
                        text: String::new(),
                        access: jarvis_protocol::Access::Yes,
                    }],
                    confirm: if value == "on" { "I know" } else { "" }.into(),
                })
                .into(),
            microphones: ["", "Headset"].map(choice).into(),
            microphone: String::new(),
            voices: ["Charon", "Puck"].map(choice).into(),
            voice: "Charon".into(),
            skills: vec![jarvis_protocol::SetupSkills {
                title: "Good".into(),
                text: String::new(),
                skills: [("quiz", true), ("holo_desk", false)]
                    .map(|(id, on)| jarvis_protocol::SetupSkill {
                        id: id.into(),
                        title: id.into(),
                        text: String::new(),
                        icon: "puzzle".into(),
                        on,
                    })
                    .into(),
            }],
        }
    }

    fn new_here(configured: bool) -> Event {
        let mut told = crate::look::tests::plain();
        told.sounds = true;
        Event::Snapshot {
            name: "JARVIS".into(),
            language: "en".into(),
            state: State::Sleeping,
            muted: false,
            configured,
            chat_id: "a".into(),
            lines: vec![],
            chats: vec![],
            look: told,
        }
    }

    #[gpui_kit::test]
    fn the_first_start_leads_to_a_model_that_answers(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        (bench.sent)();
        bench.tell(new_here(false));
        assert!(matches!(&(bench.sent)()[..], [Command::OpenSetup { .. }]));
        bench.tell(offer("en"));
        let first = bench.desk(|desk| desk.first()).expect("a window");
        let window = first.read_with(bench.cx, |first, _| first.window);
        let mut inside = VisualTestContext::from_window(window, bench.cx);
        let on = |inside: &mut VisualTestContext| {
            first.update_in(inside, |first, window, cx| first.on(window, cx));
            inside.run_until_parked();
        };
        on(&mut inside); // nothing is chosen yet
        first.update_in(&mut inside, |first, window, cx| first.choose(0, window, cx));
        inside.run_until_parked();
        // The field for the key is ready to be typed in; Enter checks it.
        inside.simulate_input("k-123");
        inside.simulate_keystrokes("enter");
        let sent = (bench.sent)();
        let [Command::CheckModel { model, key, .. }] = &sent[..] else {
            panic!("{} commands", sent.len());
        };
        assert_eq!((model.as_str(), key.as_str()), ("cloud", "k-123"));
        // Refused: there is no way on.
        let checked = |ok: bool| Event::SetupChecked {
            ok,
            text: "so".into(),
            models: vec!["m-1".into(), "m-2".into()],
            name: "m-1".into(),
            warning: String::new(),
        };
        bench.tell(checked(false));
        on(&mut inside);
        assert_eq!(
            first.read_with(bench.cx, |first, _| first.step()),
            Step::Key
        );
        first.update(bench.cx, |first, cx| first.check(cx));
        bench.tell(checked(true));
        (bench.sent)();
        // Another language keeps what was typed and chosen.
        bench.tell(offer("ru"));
        for step in [Step::System, Step::Terms] {
            on(&mut inside);
            assert_eq!(first.read_with(bench.cx, |first, _| first.step()), step);
        }
        on(&mut inside); // not without the agreement
        assert_eq!(
            first.read_with(bench.cx, |first, _| first.step()),
            Step::Terms
        );
        first.update(bench.cx, |first, _| first.agree(true, false));
        on(&mut inside); // nor without the consent
        assert_eq!(
            first.read_with(bench.cx, |first, _| first.step()),
            Step::Terms
        );
        first.update(bench.cx, |first, _| first.agree(true, true));
        for step in [Step::Language, Step::Ears] {
            on(&mut inside);
            assert_eq!(first.read_with(bench.cx, |first, _| first.step()), step);
        }
        // It hears, and is chosen; a refusal lets another trial begin.
        let tries = |inside: &mut VisualTestContext, what, name: &str| {
            let name = name.to_owned();
            first.update_in(inside, |first, _, cx| first.try_it(what, name, cx));
        };
        tries(&mut inside, Trial::Microphone, "Headset");
        tries(&mut inside, Trial::Microphone, "Headset");
        let asked = Command::TryMicrophone {
            name: "Headset".into(),
        };
        assert_eq!((bench.sent)(), [asked], "one at a time");
        bench.tell(Event::Level { value: 0.7 });
        bench.tell(Event::SetupTold {
            what: Trial::Microphone,
            ok: true,
            text: "good".into(),
        });
        tries(&mut inside, Trial::Voice, "Puck");
        assert_eq!((bench.sent)().len(), 1);
        // This model speaks with a voice of the computer: no step for that.
        on(&mut inside);
        assert_eq!(
            first.read_with(bench.cx, |first, _| first.step()),
            Step::Rights
        );
        // Everything is allowed only to who has ticked that they know it.
        first.update(bench.cx, |first, cx| first.allow("on", cx));
        on(&mut inside);
        assert_eq!((bench.sent)(), []);
        first.update(bench.cx, |first, cx| {
            first.confirm();
            first.allow("ask", cx);
            first.allow("on", cx);
        });
        on(&mut inside);
        assert_eq!((bench.sent)(), [], "ticked for another choice");
        first.update(bench.cx, |first, _| first.confirm());
        on(&mut inside);
        assert_eq!(
            first.read_with(bench.cx, |first, _| first.step()),
            Step::Skills
        );
        on(&mut inside);
        let expected = Command::FinishSetup {
            model: "cloud".into(),
            key: "k-123".into(),
            address: String::new(),
            name: "m-1".into(),
            language: "ru".into(),
            country: "UZ".into(),
            system: "windows".into(),
            control: "on".into(),
            agreed: true,
            consent: true,
            confirmed: true,
            microphone: String::new(),
            voice: String::new(),
            skills: Some(vec!["quiz".into()]),
        };
        assert_eq!((bench.sent)(), [expected]);
        bench.tell(Event::SetupKept {
            ok: true,
            text: String::new(),
        });
        // It stays until JARVIS has started, however long that takes.
        bench.cx.executor().advance_clock(Duration::from_secs(9));
        bench.cx.run_until_parked();
        assert!(bench.desk(|desk| desk.first()).is_some());
        bench.tell(new_here(true));
        assert!(
            bench.desk(|desk| desk.tour()).is_none(),
            "one after another"
        );
        bench.cx.executor().advance_clock(Duration::from_secs(4));
        bench.cx.run_until_parked();
        assert!(bench.desk(|desk| desk.first()).is_none());
        assert!(bench.desk(|desk| desk.tour()).is_some(), "what it can do");
    }

    #[gpui_kit::test]
    fn a_setup_that_was_closed_can_be_continued(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.tell(new_here(false));
        bench.tell(offer("en"));
        let first = bench.desk(|desk| desk.first()).unwrap();
        let window = first.read_with(bench.cx, |first, _| first.window);
        let mut inside = VisualTestContext::from_window(window, bench.cx);
        inside.simulate_keystrokes("escape");
        bench.cx.run_until_parked();
        assert!(bench.desk(|desk| desk.first()).is_none());
        assert!(
            bench
                .view
                .read_with(bench.cx, |view, _| view.talk.needs_set_up())
        );
        (bench.sent)();
        let desk = bench.view.read_with(bench.cx, |view, _| view.desk.clone());
        desk.update(bench.cx, |desk, cx| desk.set_up(cx));
        assert!(matches!(&(bench.sent)()[..], [Command::OpenSetup { .. }]));
    }

    #[gpui_kit::test]
    fn the_eyes_follow_the_pointer_and_rest_with_it(cx: &mut TestAppContext) {
        let bench = open(cx);
        bench.view.update(bench.cx, |view, cx| {
            let number = view.placement.number();
            let area = crate::arrange::Area::sized((0, 0), (600, 100));
            view.places.borrow_mut().stands(number, area);
            view.places
                .borrow_mut()
                .put_orb(Some((number, [50.0, 50.0], 25.0)));
            view.still = false;
            let settle = |view: &mut Assistant| {
                for _ in 0..200 {
                    view.orb.advance(0.02, false);
                }
                assert!(!view.orb.moves());
            };
            let now = Instant::now();
            view.eyes.blink = now + LEFT_ALONE * 2;
            settle(view);
            assert_eq!(view.look_at(Some((900, 50)), now, cx), FOLLOWING);
            assert!(view.orb.moves());
            settle(view);
            // It rests, so nothing is drawn, and it is looked for less often.
            let later = now + Duration::from_secs(1);
            assert_eq!(view.look_at(Some((900, 50)), later, cx), WAITING);
            assert!(!view.orb.moves());
            view.eyes.blink = later;
            view.look_at(Some((900, 50)), later, cx);
            assert!(view.orb.moves(), "it blinks");
            settle(view);
            // Nobody is there any more.
            view.look_at(Some((900, 50)), now + LEFT_ALONE * 2, cx);
            assert!(!view.orb.moves());
            view.away = true;
            assert_eq!(view.look_at(Some((1, 1)), later, cx), NOT_LOOKING);
            assert!(!view.orb.moves());
        });
    }

    fn step(number: i64, title: &str) -> Event {
        let shape = |id: &str, kind, points: &[f64]| jarvis_protocol::Shape {
            id: id.into(),
            kind,
            points: points.to_vec(),
            text: id.into(),
            note: String::new(),
            tone: jarvis_protocol::Tone::Plain,
            icon: String::new(),
        };
        use jarvis_protocol::ShapeKind as Kind;
        Event::LessonShown {
            title: "Engine".into(),
            playing: if number == 0 {
                Playing::Preparing
            } else {
                Playing::Playing
            },
            number,
            count: 3,
            heading: title.into(),
            text: "The piston moves.".into(),
            shapes: vec![
                shape("a", Kind::Box, &[10.0, 10.0, 200.0, 100.0]),
                shape("b", Kind::Ellipse, &[300.0, 10.0, 400.0, 100.0]),
                shape("c", Kind::Polygon, &[0.0, 0.0, 50.0, 0.0, 50.0, 50.0]),
                shape("d", Kind::Arrow, &[0.0, 0.0, 0.0, 0.0]),
                // Too few numbers draw nothing.
                shape("e", Kind::Line, &[1.0]),
            ],
            focus: vec!["b".into()],
            pictures: vec![],
            searching: false,
            points: vec!["Up and down".into()],
            quiz: vec![],
        }
    }

    #[gpui_kit::test]
    fn a_lesson_has_one_window_with_buttons(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let windows = |bench: &mut Bench<'_, _>| {
            bench.cx.run_until_parked();
            bench.cx.windows().len()
        };
        bench.tell(step(0, ""));
        bench.tell(step(1, "One"));
        assert_eq!(windows(&mut bench), 2);
        let desk = bench.view.read_with(bench.cx, |view, _| view.desk.clone());
        let lesson = desk.read_with(bench.cx, |desk, _| desk.lesson()).unwrap();
        let window = lesson.read_with(bench.cx, |lesson, _| lesson.window);
        let mut inside = VisualTestContext::from_window(window, bench.cx);
        inside.run_until_parked();
        inside.simulate_keystrokes("right");
        window
            .update(&mut inside, |_, window, cx| {
                lesson.update(cx, |lesson, cx| lesson.close(window, cx));
            })
            .unwrap();
        assert_eq!(windows(&mut bench), 1);
        // One more was on its way when the person closed it.
        bench.tell(step(2, "Two"));
        assert_eq!(windows(&mut bench), 1);
        assert!((bench.sent)().contains(&Command::ControlLesson {
            act: LessonAct::Close
        }));
        bench.tell(Event::LessonHidden {});
        bench.tell(step(1, "Another"));
        assert_eq!(windows(&mut bench), 2);
        bench.tell(Event::StateChanged {
            state: State::Locked,
        });
        assert_eq!(windows(&mut bench), 1);
    }

    fn panel(key: &str, title: &str) -> Event {
        Event::PanelShown {
            key: key.into(),
            title: title.into(),
            subtitle: String::new(),
            meters: vec![jarvis_protocol::Meter {
                label: "CPU".into(),
                value: 95.0,
                text: "95%".into(),
                level: jarvis_protocol::PanelLevel::Critical,
            }],
            curves: vec![jarvis_protocol::Curve {
                label: "Load".into(),
                text: String::new(),
                points: vec![1.0, 5.0, 3.0],
                low: 0.0,
                high: 5.0,
            }],
            rows: vec![],
            source: String::new(),
        }
    }

    impl<S: Fn() -> Vec<Command>> Bench<'_, S> {
        fn names(&mut self) -> Vec<Name> {
            self.cx.run_until_parked();
            let desk = self.view.read_with(self.cx, |view, _| view.desk.clone());
            // As many windows as it knows of, and the assistant's own.
            let names = desk.read_with(self.cx, |desk, _| desk.names());
            assert_eq!(self.cx.windows().len(), names.len() + 1);
            names
        }

        fn desk<R>(&mut self, read: impl FnOnce(&Desk) -> R) -> R {
            let desk = self.view.read_with(self.cx, |view, _| view.desk.clone());
            desk.read_with(self.cx, |desk, _| read(desk))
        }

        fn close_by_hand(&mut self, name: &Name) {
            let desk = self.view.read_with(self.cx, |view, _| view.desk.clone());
            let sheet = desk.read_with(self.cx, |desk, _| desk.sheet(name));
            let window = sheet.read_with(self.cx, |sheet, _| sheet.window).unwrap();
            self.cx.update(|_, cx| {
                window
                    .update(cx, |_, window, cx| {
                        sheet.update(cx, |sheet, cx| sheet.close(window, cx));
                    })
                    .unwrap();
            });
        }
    }

    #[gpui_kit::test]
    fn panels_and_texts_have_windows_of_their_own(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let content = |text: &str| Event::Content {
            key: String::new(),
            title: "Recipe".into(),
            text: text.into(),
        };
        let (weather, system) = (Name::Panel("weather".into()), Name::Panel("system".into()));
        let text = Name::Text(String::new());
        bench.tell(panel("system", "Computer"));
        bench.tell(panel("system", "Computer again"));
        bench.tell(panel("weather", "Tashkent"));
        bench.tell(content("one"));
        bench.tell(content("two"));
        assert_eq!(bench.names(), [system.clone(), weather, text.clone()]);
        assert!(
            !bench
                .view
                .read_with(bench.cx, |view, _| view.talk.has_body())
        );
        bench.tell(Event::PanelHidden {
            key: "weather".into(),
        });
        assert_eq!(bench.names(), [system, text.clone()]);
        // Without the core nothing is live, but a text can still be read.
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert_eq!(bench.names(), std::slice::from_ref(&text));
        bench.close_by_hand(&text);
        assert_eq!(bench.names(), []);
        assert_eq!((bench.sent)(), []);
    }

    #[gpui_kit::test]
    fn a_text_can_be_pulled_larger_and_fits_its_content_again(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let text = Name::Text("t".into());
        bench.tell(Event::Content {
            key: "t".into(),
            title: "News".into(),
            text: "One line".into(),
        });
        let sheet = bench.desk(|desk| desk.sheet(&text));
        let window = sheet.read_with(bench.cx, |sheet, _| sheet.window.unwrap());
        let chosen =
            |bench: &mut Bench<_>| sheet.update(bench.cx, |sheet, _| sheet.placement().chosen());
        assert_eq!(chosen(&mut bench), None);
        let mut inside = VisualTestContext::from_window(window, bench.cx);
        inside.run_until_parked();
        let edge = size(px(380.0 + 14.0), px(14.0));
        let height = sheet.update(&mut inside, |sheet, _| sheet.placement().height());
        let corner = point(edge.width - px(3.0), height + edge.height - px(3.0));
        inside.simulate_mouse_down(corner, MouseButton::Left, Modifiers::default());
        let to = corner + point(px(100.0), px(160.0));
        inside.simulate_mouse_move(to, MouseButton::Left, Modifiers::default());
        inside.simulate_mouse_up(to, MouseButton::Left, Modifiers::default());
        let now = sheet.update(&mut inside, |sheet, _| sheet.placement().chosen());
        assert_eq!(now, Some((px(480.0), Some(height + px(160.0)))));
        // Let go, the pointer no longer changes anything.
        inside.simulate_mouse_move(corner, None, Modifiers::default());
        let now = sheet.update(&mut inside, |sheet, _| sheet.placement().chosen());
        assert_eq!(now.unwrap().0, px(480.0));
    }

    #[gpui_kit::test]
    fn a_copied_text_is_worked_on_when_asked(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let copied = bench
            .view
            .read_with(bench.cx, |view, _| view.copied.clone());
        let offer = |bench: &mut Bench<'_, _>, text: &str| {
            copied.update(bench.cx, |copied, cx| {
                copied.take(text.into(), (50, 50), cx)
            });
            bench.cx.run_until_parked();
            copied.read_with(bench.cx, |copied, _| copied.offer())
        };
        let shown = offer(&mut bench, " helo wrld ").expect("the buttons");
        // A busy computer may have needed that long to get here.
        shown.update(bench.cx, |offer, cx| {
            offer.since = std::time::Instant::now();
            offer.press(CopiedAct::Fix, cx);
        });
        assert_eq!((bench.sent)(), [], "too soon to be meant");
        std::thread::sleep(Duration::from_millis(400));
        shown.update(bench.cx, |offer, cx| offer.press(CopiedAct::Fix, cx));
        let text = "helo wrld".to_owned();
        let act = CopiedAct::Fix;
        assert_eq!((bench.sent)(), [Command::WorkOnCopied { act, text }]);
        assert!(copied.read_with(bench.cx, |copied, _| copied.offer().is_none()));

        let shown = offer(&mut bench, "three more words").expect("again");
        shown.update(bench.cx, |offer, cx| offer.never_again(cx));
        let (id, value) = ("offers".to_owned(), "off".to_owned());
        assert_eq!((bench.sent)(), [Command::ChangeSetting { id, value }]);
        bench.tell(Event::StateChanged {
            state: State::Locked,
        });
        assert!(copied.read_with(bench.cx, |copied, _| copied.offer().is_none()));
    }

    #[gpui_kit::test]
    fn the_oldest_text_makes_room(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        for key in "abcdefgh".chars() {
            bench.tell(Event::Content {
                key: key.into(),
                title: "News".into(),
                text: "One line".into(),
            });
        }
        let left: Vec<_> = "cdefgh".chars().map(|key| Name::Text(key.into())).collect();
        assert_eq!(bench.names(), left);
    }

    #[gpui_kit::test]
    fn the_windows_are_arranged_and_closed_by_request(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        assert!(!bench.desk(|desk| desk.has_windows()));
        bench.tell(panel("system", "Computer"));
        bench.tell(Event::Content {
            key: "t".into(),
            title: "News".into(),
            text: "One line".into(),
        });
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Arrange,
        });
        assert_eq!(bench.names().len(), 2);
        assert_eq!((bench.sent)(), []);
        bench.tell(Event::WindowsAsked {
            act: WindowsAct::Close,
        });
        assert_eq!(bench.names(), []);
        let key = "system".to_owned();
        assert_eq!((bench.sent)(), [Command::ClosePanel { key }]);
        assert_eq!(bench.cx.windows().len(), 1);
    }

    #[gpui_kit::test]
    fn a_closed_panel_stays_closed_until_it_is_asked_for(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let system = Name::Panel("system".into());
        bench.tell(panel("system", "Computer"));
        assert_eq!(bench.names(), std::slice::from_ref(&system));
        bench.close_by_hand(&system);
        let key = "system".to_owned();
        assert_eq!((bench.sent)(), [Command::ClosePanel { key: key.clone() }]);
        // It was on its way already.
        bench.tell(panel("system", "Computer"));
        assert_eq!(bench.names(), []);
        bench.tell(Event::PanelHidden { key });
        bench.tell(panel("system", "Computer"));
        assert_eq!(bench.names(), [system]);
    }

    use crate::book::Book;
    use jarvis_protocol::{Record, RecordButton, RecordMark, RecordPage, RecordPart};

    fn record_button(act: &str, confirm: &str, takes: &str) -> RecordButton {
        RecordButton {
            act: act.into(),
            label: act.into(),
            confirm: confirm.into(),
            takes: takes.into(),
            when: takes.into(),
        }
    }

    fn record(id: &str, mark: RecordMark) -> Record {
        Record {
            id: id.into(),
            title: format!("The {id}"),
            note: "Yesterday".into(),
            mark,
            buttons: vec![record_button("delete", "Really?", "")],
            opens: true,
        }
    }

    fn records(page: RecordPage, records: Vec<Record>, opened: Option<Record>) -> Event {
        let part = |_: &Record| RecordPart {
            label: "You".into(),
            text: "Hello".into(),
        };
        Event::RecordsShown {
            language: "ru".into(),
            page,
            records,
            buttons: vec![record_button("add", "", "What?")],
            parts: opened.iter().map(part).collect(),
            opened: opened.into_iter().collect(),
        }
    }

    impl<S: Fn() -> Vec<Command>> Bench<'_, S> {
        fn book(&mut self) -> Option<Entity<Book>> {
            self.cx.run_until_parked();
            let desk = self.view.read_with(self.cx, |view, _| view.desk.clone());
            desk.read_with(self.cx, |desk, _| desk.book())
        }

        fn in_book<R>(
            &mut self,
            act: impl FnOnce(&mut Book, &mut Window, &mut Context<Book>) -> R,
        ) -> R {
            let view = self.book().unwrap();
            let window = view.read_with(self.cx, |view, _| view.window);
            let done = self.cx.update(|_, cx| {
                window
                    .update(cx, |_, window, cx| {
                        view.update(cx, |view, cx| act(view, window, cx))
                    })
                    .unwrap()
            });
            self.cx.run_until_parked();
            done
        }
    }

    fn open_records(page: RecordPage, id: &str) -> Command {
        let id = id.to_owned();
        Command::OpenRecords { page, id }
    }

    fn act(page: RecordPage, id: &str, act: &str, text: &str, when: &str) -> Command {
        let [id, act, text, when] = [id, act, text, when].map(str::to_owned);
        Command::ActOnRecord {
            page,
            id,
            act,
            text,
            when,
        }
    }

    #[gpui_kit::test]
    fn the_lists_have_one_window_that_closes_when_locked(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let (tasks, chats) = (RecordPage::Tasks, RecordPage::Chats);
        bench.tell(Event::RecordsAsked { page: tasks });
        assert_eq!((bench.sent)(), [open_records(tasks, "")]);
        bench.tell(Event::RecordsAsked { page: chats });
        assert_eq!((bench.sent)(), [open_records(chats, "")]);
        // The answer for the page before is not drawn on this one.
        bench.tell(records(tasks, vec![record("a", RecordMark::Done)], None));
        assert!(bench.in_book(|view, _, _| view.found("")).is_empty());
        assert_eq!(bench.cx.windows().len(), 2);
        bench.tell(Event::StateChanged {
            state: State::Locked,
        });
        assert!(bench.book().is_none());
        assert_eq!(bench.cx.windows().len(), 1);
    }

    #[gpui_kit::test]
    fn deleting_is_asked_first_and_the_list_comes_back(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let page = RecordPage::Chats;
        bench.tell(Event::RecordsAsked { page });
        let one = record("a", RecordMark::None);
        bench.tell(records(page, vec![one.clone()], None));
        bench.in_book(|view, _, cx| view.read(Some("a".into()), cx));
        assert_eq!(
            (bench.sent)(),
            [open_records(page, ""), open_records(page, "a")]
        );
        // The list of before is still on its way: it must not close the chat.
        bench.tell(records(page, vec![one.clone()], None));
        bench.tell(records(page, vec![one.clone()], Some(one.clone())));
        assert!(bench.in_book(|view, _, _| view.is_reading()));
        bench.in_book(|view, window, cx| view.press("a", &one.buttons[0], window, cx));
        assert_eq!((bench.sent)(), []);
        bench.in_book(|view, _, cx| {
            view.confirm(cx);
            view.confirm(cx);
        });
        assert_eq!((bench.sent)(), [act(page, "a", "delete", "", "")]);
        bench.tell(records(page, vec![], None));
        let (ok, text) = (true, String::new());
        bench.tell(Event::RecordTold { ok, text });
        assert!(!bench.in_book(|view, _, _| view.is_reading()));
    }

    #[gpui_kit::test]
    fn what_was_typed_stays_until_it_is_taken(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let page = RecordPage::Reminders;
        bench.tell(Event::RecordsAsked { page });
        bench.tell(records(page, vec![], None));
        (bench.sent)();
        let add = record_button("add", "", "What?");
        bench.in_book(|view, window, cx| {
            view.press("", &add, window, cx);
            view.write("tea", "soon", window, cx);
            view.confirm(cx);
        });
        assert_eq!((bench.sent)(), [act(page, "", "add", "tea", "soon")]);
        let (ok, text) = (false, "unclear".to_owned());
        bench.tell(Event::RecordTold { ok, text });
        bench.in_book(|view, _, cx| view.confirm(cx));
        assert_eq!((bench.sent)(), [act(page, "", "add", "tea", "soon")]);
        let (ok, text) = (true, String::new());
        bench.tell(Event::RecordTold { ok, text });
        bench.in_book(|view, _, cx| view.confirm(cx));
        assert_eq!((bench.sent)(), []);
    }

    #[gpui_kit::test]
    fn activity_can_be_searched_and_shows_only_problems(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let page = RecordPage::Activity;
        bench.tell(Event::RecordsAsked { page });
        let rows = [
            ("web", RecordMark::Done),
            ("key", RecordMark::Failed),
            ("disk", RecordMark::Warning),
        ];
        let rows = rows.map(|(id, mark)| record(id, mark)).to_vec();
        bench.tell(records(page, rows, None));
        bench.in_book(|view, _, _| {
            assert_eq!(view.found("").len(), 3);
            assert_eq!(view.found("yesterday").len(), 3);
            assert_eq!(view.found("the web").len(), 1);
            view.only_problems = true;
            assert_eq!(view.found("").len(), 2);
            assert!(view.found("web").is_empty());
        });
    }

    use crate::settings::Settings;
    use jarvis_protocol::{Choice, Setting, SettingGroup, SettingKind, SettingPage};

    fn setting(id: &str, kind: SettingKind, value: &str) -> Setting {
        Setting {
            id: id.into(),
            kind,
            label: format!("The {id}"),
            help: String::new(),
            value: value.into(),
            options: vec![],
            filled: false,
            confirm: String::new(),
            confirm_value: String::new(),
        }
    }

    fn shown(settings: Vec<Setting>) -> Event {
        let group = |title: &str, folded, settings| SettingGroup {
            title: title.into(),
            note: String::new(),
            folded,
            headed: folded,
            settings,
            shelf: String::new(),
            state: String::new(),
            mark: jarvis_protocol::GroupMark::None,
            icon: String::new(),
            steps: vec![],
        };
        let lamp = vec![setting("lamp", SettingKind::Toggle, "on")];
        let page = |id: &str, group| SettingPage {
            id: id.into(),
            title: id.into(),
            groups: vec![group],
            shelves: vec![],
        };
        Event::SettingsShown {
            language: "ru".into(),
            pages: vec![
                page("general", group("Basics", false, settings)),
                page("plugins", group("Lamp", true, lamp)),
            ],
        }
    }

    impl<S: Fn() -> Vec<Command>> Bench<'_, S> {
        fn settings(&mut self) -> Option<Entity<Settings>> {
            self.cx.run_until_parked();
            let desk = self.view.read_with(self.cx, |view, _| view.desk.clone());
            desk.read_with(self.cx, |desk, _| desk.settings())
        }

        fn open_settings(&mut self, settings: Vec<Setting>) -> Entity<Settings> {
            self.tell(Event::SettingsAsked {});
            assert_eq!((self.sent)(), [Command::OpenSettings {}]);
            self.tell(shown(settings));
            self.settings().unwrap()
        }

        fn in_settings<R>(
            &mut self,
            act: impl FnOnce(&mut Settings, &mut Window, &mut Context<Settings>) -> R,
        ) -> R {
            let view = self.settings().unwrap();
            let window = view.read_with(self.cx, |view, _| view.window).unwrap();
            let done = self.cx.update(|_, cx| {
                window
                    .update(cx, |_, window, cx| {
                        view.update(cx, |view, cx| act(view, window, cx))
                    })
                    .unwrap()
            });
            self.cx.run_until_parked();
            done
        }

        fn told(&mut self, id: &str, ok: bool) {
            let (id, text) = (id.to_owned(), String::new());
            self.tell(Event::SettingTold { id, ok, text });
        }
    }

    fn changed(id: &str, value: &str) -> Vec<Command> {
        let (id, value) = (id.to_owned(), value.to_owned());
        vec![Command::ChangeSetting { id, value }]
    }

    #[gpui_kit::test]
    fn settings_open_once_and_close_when_locked(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.open_settings(vec![]);
        bench.tell(Event::SettingsAsked {});
        bench.cx.run_until_parked();
        assert_eq!(bench.cx.windows().len(), 2);
        assert_eq!((bench.sent)(), []);
        let language = |view: &Assistant, _: &App| view.talk.language;
        let now = bench.view.read_with(bench.cx, language);
        assert_eq!(now, Language::Russian);
        bench.tell(Event::StateChanged {
            state: State::Locked,
        });
        assert!(bench.settings().is_none());
        assert_eq!(bench.cx.windows().len(), 1);
    }

    #[gpui_kit::test]
    fn a_text_is_stored_once_and_not_lost_by_closing(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let name = |value| vec![setting("name", SettingKind::Text, value)];
        bench.open_settings(name("Jarvis"));
        bench.in_settings(|view, window, cx| {
            view.write("name", "Friday", window, cx);
            view.store("name", false, cx);
            view.store("name", false, cx);
        });
        assert_eq!((bench.sent)(), changed("name", "Friday"));
        // Refused: leaving the field again does not repeat it, Enter does.
        bench.told("name", false);
        bench.in_settings(|view, _, cx| view.store("name", false, cx));
        assert_eq!((bench.sent)(), []);
        bench.in_settings(|view, _, cx| view.store("name", true, cx));
        assert_eq!((bench.sent)(), changed("name", "Friday"));
        // What is typed meanwhile stays when the answer comes.
        bench.in_settings(|view, window, cx| view.write("name", "Edith", window, cx));
        bench.tell(shown(name("Friday")));
        bench.told("name", true);
        assert_eq!(
            bench.in_settings(|view, _, cx| view.written("name", cx)),
            "Edith"
        );
        bench.in_settings(|view, window, cx| {
            view.leave(cx);
            window.remove_window();
        });
        assert_eq!((bench.sent)(), changed("name", "Edith"));
        assert!(bench.settings().is_none());
    }

    #[gpui_kit::test]
    fn a_risky_choice_is_asked_first(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let mut computer = setting("computer", SettingKind::Choice, "ask");
        for value in ["ask", "on"] {
            let (value, label) = (value.to_owned(), format!("The long name of {value}"));
            computer.options.push(Choice { value, label });
        }
        computer.confirm = "Really?".into();
        computer.confirm_value = "on".into();
        bench.open_settings(vec![computer]);
        bench.in_settings(|view, _, cx| view.change("computer", "on".into(), cx));
        assert_eq!((bench.sent)(), []);
        bench.in_settings(|view, _, cx| view.give_up(cx));
        bench.in_settings(|view, _, cx| view.confirm(cx));
        assert_eq!((bench.sent)(), []);
        assert_eq!(
            bench.in_settings(|view, _, cx| view.written("computer", cx)),
            "ask"
        );
        bench.in_settings(|view, _, cx| {
            view.change("computer", "on".into(), cx);
            view.confirm(cx);
        });
        assert_eq!((bench.sent)(), changed("computer", "on"));
    }

    #[gpui_kit::test]
    fn a_key_is_sent_only_on_purpose_and_then_forgotten(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let mut key = setting("key", SettingKind::Secret, "");
        key.filled = true;
        bench.open_settings(vec![key]);
        bench.in_settings(|view, window, cx| {
            view.write("key", "half", window, cx);
        });
        assert_eq!((bench.sent)(), []);
        bench.in_settings(|view, _, cx| view.save_secret("key", cx));
        assert_eq!((bench.sent)(), changed("key", "half"));
        bench.told("key", true);
        assert_eq!(bench.in_settings(|view, _, cx| view.written("key", cx)), "");
        // Removing it is asked first.
        bench.in_settings(|view, _, cx| view.change("key", String::new(), cx));
        assert_eq!((bench.sent)(), []);
        bench.in_settings(|view, _, cx| view.confirm(cx));
        assert_eq!((bench.sent)(), changed("key", ""));
        bench.told("key", true);
        bench.in_settings(|view, window, cx| {
            view.write("key", "half", window, cx);
            view.leave(cx);
        });
        assert_eq!((bench.sent)(), []);
    }

    #[gpui_kit::test]
    fn a_folder_is_typed_and_a_code_is_only_looked_at(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.open_settings(vec![
            setting("folder", SettingKind::Folder, ""),
            setting("code", SettingKind::Squares, "101\n010\n111"),
        ]);
        bench.in_settings(|view, window, cx| {
            view.write("folder", "C:/work", window, cx);
            view.leave(cx);
        });
        assert_eq!((bench.sent)(), changed("folder", "C:/work"));
    }

    #[gpui_kit::test]
    fn search_finds_folded_settings_of_other_pages(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        bench.open_settings(vec![setting("name", SettingKind::Text, "")]);
        bench.in_settings(|view, _, _| {
            let found = view.shown("lamp");
            assert_eq!(found.len(), 1);
            assert_eq!((found[0].0.as_str(), found[0].1.folded), ("plugins", false));
            assert!(view.shown("nothing like it").is_empty());
        });
    }

    fn look(accent: Accent, scale: i64, folds: bool) -> Event {
        let theme = Theme::Light;
        Event::LookChanged {
            look: Look {
                theme,
                accent,
                scale,
                folds,
                ..crate::look::tests::plain()
            },
        }
    }

    #[gpui_kit::test]
    fn a_new_look_is_shown_at_once(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let seen = |bench: &mut Bench<_>| {
            bench.cx.update(|window, cx| {
                use gpui_kit::component::ActiveTheme;
                let live = Colors::of(window).live;
                assert_eq!(cx.theme().ring, live);
                (live, window.rem_size())
            })
        };
        bench.tell(look(Accent::Cyan, 100, false));
        let (cyan, plain) = seen(&mut bench);
        bench.tell(look(Accent::Pink, 150, false));
        let (pink, large) = seen(&mut bench);
        assert_ne!(cyan, pink);
        assert_eq!(large, plain * 1.5);
        let width = |view: &Assistant, _: &App| view.width(size(px(5000.0), px(3000.0)));
        assert_eq!(bench.view.read_with(bench.cx, width), px(WIDTH * 1.5));
        // Never wider than the screen.
        let width = |view: &Assistant, _: &App| view.width(size(px(640.0), px(480.0)));
        assert!(bench.view.read_with(bench.cx, width) < px(640.0));
    }

    #[gpui_kit::test]
    fn it_folds_when_it_is_not_used_but_not_away_from_the_person(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let wait = |bench: &mut Bench<_>, seconds| {
            let clock = bench.cx.executor();
            clock.advance_clock(Duration::from_secs(seconds));
            bench.cx.run_until_parked();
            bench.view.read_with(bench.cx, |view, _| view.folded)
        };
        assert!(!wait(&mut bench, 600), "only when it is wanted");
        bench.tell(look(Accent::Cyan, 100, true));
        assert!(!wait(&mut bench, 29));
        bench.write("half a sen");
        assert!(!wait(&mut bench, 600));
        bench.cx.simulate_keystrokes("enter");
        assert!(!wait(&mut bench, 29));
        assert!(wait(&mut bench, 2));
        bench.tell(question());
        assert!(!wait(&mut bench, 600), "a question waits for its answer");
        bench.tell(Event::QuestionClosed { id: "1".into() });
        bench.learn(Update::Stopped(crate::link::Reason::Failed));
        assert!(!wait(&mut bench, 600), "a failure must be seen");
    }

    #[gpui_kit::test]
    fn choices_in_sight_are_drawn_in_every_width(cx: &mut TestAppContext) {
        let mut bench = open(cx);
        let option = |value: &str| Choice {
            value: value.into(),
            label: value.into(),
        };
        let mut accent = setting("accent", SettingKind::Swatches, "blue");
        // A colour from a newer core has no picture here, but does no harm.
        accent.options = ["blue", "pink", "ultraviolet"].map(option).to_vec();
        let mut scale = setting("scale", SettingKind::Choice, "100");
        scale.options = ["90", "100"].map(option).to_vec();
        bench.open_settings(vec![accent, scale]);
        let view = bench.settings().unwrap();
        let window = view.read_with(bench.cx, |view, _| view.window).unwrap();
        for width in [1200.0, 700.0, 480.0] {
            bench
                .cx
                .simulate_window_resize(window, size(px(width), px(500.0)));
            bench.cx.run_until_parked();
        }
        bench.in_settings(|view, _, cx| view.change("accent", "pink".into(), cx));
        assert_eq!((bench.sent)(), changed("accent", "pink"));
    }
}
