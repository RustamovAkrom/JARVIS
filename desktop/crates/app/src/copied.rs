//! Small buttons at the pointer for a text that was just copied. The text is
//! looked at here only; it goes to the core when one of them is pressed.

use std::hash::{DefaultHasher, Hash, Hasher};
use std::time::{Duration, Instant};

use gpui_kit::component::Icon;
use gpui_kit::component::button::{Button, ButtonVariants};
use gpui_kit::prelude::*;
use gpui_kit::{
    AnyWindowHandle, App, Bounds, Context, ElementId, Entity, FontWeight, IntoElement, Pixels,
    Render, SharedString, Size, Subscription, Task, WeakEntity, Window, base, div, point, size,
    transparent_black,
};
use jarvis_protocol::{Command, CopiedAct, Event, State};

use crate::link::{Link, Update};
use crate::look::{Colors, dp};
use crate::places::Spot;
use crate::platform;
use crate::style::{Placement, SharedPlaces, card, floating, follow_theme, margin, tool};
use crate::words::{Language, Word};

/// Long enough for a copy to be finished, short enough not to be late.
const LOOK: Duration = Duration::from_millis(250);
/// While the buttons are there, so that they go at once when they are not wanted.
const LOOK_CLOSER: Duration = Duration::from_millis(60);
const STAYS: Duration = Duration::from_secs(6);
/// After the pointer has left it.
const STAYS_AFTER: Duration = Duration::from_secs(2);
/// A click that was on its way to something else.
const TOO_SOON: Duration = Duration::from_millis(350);
const LONGEST: usize = 20_000;
const FIRST: (f32, f32) = (520.0, 90.0);
/// From the pointer, so that it covers nothing that is being pointed at.
const BESIDE: (i32, i32) = (14, 20);

/// Knows when to say nothing.
#[derive(Default)]
struct Manners {
    unused: u8,
    rests_until: Option<Instant>,
    last: Option<(u64, Instant)>,
}

impl Manners {
    const PATIENCE: u8 = 3;
    const REST: Duration = Duration::from_secs(600);
    /// Programs that keep a history of copies write the same text again.
    const ECHO: Duration = Duration::from_secs(5);

    fn allow(&mut self, text: &str, now: Instant) -> bool {
        let mut hasher = DefaultHasher::new();
        text.hash(&mut hasher);
        let print = hasher.finish();
        let echo = self
            .last
            .is_some_and(|(last, at)| last == print && now - at < Self::ECHO);
        self.last = Some((print, now));
        let rests = self.rests_until.is_some_and(|until| now < until);
        !echo && !rests && worth(text)
    }

    fn passed(&mut self, now: Instant) {
        self.unused += 1;
        if self.unused >= Self::PATIENCE {
            self.unused = 0;
            self.rests_until = Some(now + Self::REST);
        }
    }
}

/// A phrase, not a word, a number, an address, a path or a password.
fn worth(text: &str) -> bool {
    let one_line = !text.trim().contains('\n');
    let place = text.contains("://") || text.get(1..3) == Some(":\\");
    if one_line && place && text.split_whitespace().count() < 5 {
        return false;
    }
    let words = text
        .split_whitespace()
        .filter(|word| word.chars().filter(|c| c.is_alphabetic()).count() > 1);
    let (letters, all) = text
        .chars()
        .filter(|c| !c.is_whitespace())
        .fold((0, 0), |(letters, all), c| {
            (letters + usize::from(c.is_alphabetic()), all + 1)
        });
    words.take(2).count() == 2 && letters * 2 > all && all <= LONGEST && {
        text.chars().take(LONGEST + 1).count() <= LONGEST
    }
}

/// Watches what is copied and offers help with it.
pub struct Copied {
    link: Link,
    places: SharedPlaces,
    language: Language,
    /// Chosen in the settings, and the core is there and not locked.
    wanted: bool,
    ready: bool,
    seen: Option<u32>,
    /// Something was copied; the next look will take it.
    fresh: bool,
    manners: Manners,
    offer: Option<Entity<Offer>>,
    _opening: Option<Task<()>>,
}

impl Copied {
    pub fn new(link: Link, places: SharedPlaces) -> Copied {
        Copied {
            link,
            places,
            language: Language::English,
            wanted: false,
            ready: false,
            seen: None,
            fresh: false,
            manners: Manners::default(),
            offer: None,
            _opening: None,
        }
    }

    pub fn learn(&mut self, update: &Update, cx: &mut Context<Self>) {
        match update {
            Update::Event(Event::Snapshot {
                look,
                state,
                language,
                configured,
                ..
            }) => {
                self.language = Language::from_code(language);
                self.wanted = look.offers;
                // The key of a model is copied during the setup.
                self.ready = *configured && *state != State::Locked;
            }
            Update::Event(Event::LookChanged { look }) => self.wanted = look.offers,
            Update::Event(Event::SettingsShown { language, .. }) => {
                self.language = Language::from_code(language);
            }
            Update::Event(Event::StateChanged { state }) => self.ready = *state != State::Locked,
            Update::Starting | Update::Stopped(_) | Update::Left => self.ready = false,
            _ => {}
        }
        if !self.ready {
            self.end(cx);
        }
    }

    /// Begins to look, until this is dropped.
    pub fn watch(&self, cx: &mut Context<Self>) {
        cx.spawn(async move |this, cx| {
            loop {
                let Ok(open) = this.read_with(cx, |this, _| this.offer.is_some()) else {
                    break;
                };
                let wait = if open { LOOK_CLOSER } else { LOOK };
                cx.background_executor().timer(wait).await;
                if this.update(cx, |this, cx| this.look(cx)).is_err() {
                    break;
                }
            }
        })
        .detach();
    }

    fn look(&mut self, cx: &mut Context<Self>) {
        let now = platform::copies();
        if self.seen != now {
            // What was there before the start is not news.
            self.fresh = self.seen.is_some();
            self.seen = now;
        } else if std::mem::take(&mut self.fresh)
            && self.wanted
            && self.ready
            && !platform::copied_quietly()
        {
            let text = cx.read_from_clipboard().and_then(|item| item.text());
            if let (Some(text), Some(at)) = (text, platform::pointer()) {
                self.take(text, at, cx);
            }
        }
        if let Some(offer) = &self.offer
            && offer.update(cx, |offer, cx| offer.is_over(cx))
        {
            self.pass(cx);
        }
    }

    pub fn take(&mut self, text: String, at: Spot, cx: &mut Context<Self>) {
        if !self.manners.allow(text.trim(), Instant::now()) {
            return;
        }
        self.end(cx);
        let (language, places) = (self.language, self.places.clone());
        let at = (at.0 + BESIDE.0, at.1 + BESIDE.1);
        let owner = cx.weak_entity();
        let offer = cx.new(|_| Offer {
            text: text.trim().to_owned(),
            language,
            owner,
            placement: Placement::beside(at, places),
            since: Instant::now(),
            left: Instant::now(),
            told: false,
            window: None,
            _subscriptions: vec![],
        });
        let root = offer.clone();
        let options = floating(first_bounds(cx));
        let opened = cx.open_window(options, move |window, cx| {
            root.update(cx, |offer, cx| offer.enter(window, cx));
            cx.new(|cx| base::Root::new(root, window, cx).bg(transparent_black()))
        });
        self.offer = Some(offer);
        self._opening = Some(cx.spawn(async move |_, _| {
            if let Err(error) = opened.await {
                eprintln!("the quick actions could not be opened: {error}");
            }
        }));
    }

    fn press(&mut self, act: CopiedAct, text: String, cx: &mut Context<Self>) {
        self.manners.unused = 0;
        self.link.send(Command::WorkOnCopied { act, text });
        self.end(cx);
    }

    fn never_again(&mut self) {
        self.wanted = false;
        self.link.send(Command::ChangeSetting {
            id: "offers".into(),
            value: "off".into(),
        });
    }

    /// It was there and nobody needed it.
    fn pass(&mut self, cx: &mut Context<Self>) {
        self.manners.passed(Instant::now());
        self.end(cx);
    }

    pub fn end(&mut self, cx: &mut Context<Self>) {
        self._opening = None;
        if let Some(offer) = self.offer.take() {
            // Not now: the button that was pressed is in it.
            cx.defer(move |cx| {
                if let Some(window) = offer.read(cx).window {
                    let _ = window.update(cx, |_, window, _| window.remove_window());
                }
            });
        }
    }

    #[cfg(test)]
    pub fn offer(&self) -> Option<Entity<Offer>> {
        self.offer.clone()
    }
}

fn first_bounds(cx: &App) -> Option<Bounds<Pixels>> {
    let screen = cx.primary_display()?.visible_bounds();
    let wanted: Size<Pixels> = size(dp(FIRST.0), dp(FIRST.1));
    let corner = point(screen.right() - wanted.width, screen.top());
    Some(Bounds::new(corner, wanted))
}

pub struct Offer {
    text: String,
    language: Language,
    owner: WeakEntity<Copied>,
    placement: Placement,
    pub since: Instant,
    /// When the pointer was last on it.
    left: Instant,
    /// Switched off for good; it says how to have it back.
    told: bool,
    window: Option<AnyWindowHandle>,
    _subscriptions: Vec<Subscription>,
}

impl Offer {
    fn enter(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.window = Some(window.window_handle());
        follow_theme(window, cx);
        self._subscriptions = vec![cx.observe_window_activation(window, |this, window, cx| {
            this.placement.keep_glass(window, cx);
        })];
    }

    /// Nobody is pointing at it, and it was there long enough or the person
    /// went on with something else.
    fn is_over(&mut self, cx: &mut Context<Self>) -> bool {
        let now = Instant::now();
        let area = self.window.and_then(|window| {
            let area = window.update(cx, |_, window, _| platform::edges(window));
            area.ok().flatten()
        });
        let on_it = platform::pointer().zip(area).is_some_and(|((x, y), area)| {
            (area.left..area.right).contains(&x) && (area.top..area.bottom).contains(&y)
        });
        if on_it {
            self.left = now;
            return false;
        }
        let rested = now - self.since > STAYS && now - self.left > STAYS_AFTER;
        rested || (platform::went_on() && now - self.since > TOO_SOON)
    }

    pub fn press(&mut self, act: CopiedAct, cx: &mut Context<Self>) {
        if self.since.elapsed() < TOO_SOON {
            return;
        }
        let text = self.text.clone();
        let _ = self
            .owner
            .update(cx, |owner, cx| owner.press(act, text, cx));
    }

    pub fn never_again(&mut self, cx: &mut Context<Self>) {
        let _ = self.owner.update(cx, |owner, _| owner.never_again());
        self.told = true;
        self.since = Instant::now();
        cx.notify();
    }

    fn buttons(&self, colors: &Colors, cx: &mut Context<Self>) -> Vec<gpui_kit::AnyElement> {
        let language = self.language;
        let act = |name: &'static str, icon: &'static str, word: Word, act: CopiedAct| {
            Button::new(name)
                .ghost()
                .icon(Icon::empty().path(icon))
                .label(word.say(language))
                .on_click(cx.listener(move |this, _, _, cx| this.press(act, cx)))
        };
        let acts = div().flex().items_center().children([
            act("fix", "icons/spell-check.svg", Word::Fix, CopiedAct::Fix),
            act(
                "shorten",
                "icons/list-collapse.svg",
                Word::Shorten,
                CopiedAct::Shorten,
            ),
            act(
                "translate",
                "icons/languages.svg",
                Word::Translate,
                CopiedAct::Translate,
            ),
            act(
                "explain",
                "icons/lightbulb.svg",
                Word::Explain,
                CopiedAct::Explain,
            ),
            act("reply", "icons/reply.svg", Word::Reply, CopiedAct::Reply),
        ]);
        let below = div()
            .flex()
            .items_center()
            .justify_between()
            .gap_2()
            .pl(dp(12.0))
            .text_size(dp(12.0))
            .text_color(colors.soft)
            .child(
                div()
                    // Not wider than the buttons above it.
                    .w(dp(210.0))
                    .truncate()
                    .child(SharedString::from(first_words(&self.text))),
            )
            .child(
                Button::new(ElementId::from("never"))
                    .ghost()
                    .label(Word::NeverOffer.say(language))
                    .on_click(cx.listener(|this, _, _, cx| this.never_again(cx))),
            )
            .child(
                tool("close", "icons/close.svg", Word::Close.say(language)).on_click(cx.listener(
                    |this, _, _, cx| {
                        let _ = this.owner.update(cx, |owner, cx| owner.pass(cx));
                    },
                )),
            );
        vec![acts.into_any_element(), below.into_any_element()]
    }
}

/// Enough to see which text is meant.
fn first_words(text: &str) -> String {
    let mut start: String = text.chars().take(120).collect();
    start = start.split_whitespace().collect::<Vec<_>>().join(" ");
    start
}

impl Render for Offer {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let language = self.language;
        let inside = if self.told {
            let note = div()
                .max_w(dp(420.0))
                .p(dp(10.0))
                .child(
                    div()
                        .font_weight(FontWeight::SEMIBOLD)
                        .child(Word::OfferedNoMore.say(language)),
                )
                .child(
                    div()
                        .text_size(dp(13.0))
                        .text_color(colors.soft)
                        .child(Word::OfferAgain.say(language)),
                );
            vec![note.into_any_element()]
        } else {
            self.buttons(&colors, cx)
        };
        div()
            .size_full()
            .flex()
            .items_start()
            .pt(margin())
            .pl(margin())
            .text_size(dp(14.0))
            .text_color(colors.ink)
            .on_children_prepainted(move |cards, window, cx| {
                if let Some(&card) = cards.first() {
                    let room = margin() * 2.0;
                    let wanted = card.size + size(room, room);
                    let wanted = size(wanted.width.ceil(), wanted.height.ceil());
                    let _ = this.update(cx, |this, cx| this.placement.fit(wanted, window, cx));
                }
            })
            .child(
                card(&colors)
                    .flex_shrink_0()
                    .flex()
                    .flex_col()
                    .p(dp(6.0))
                    .children(inside),
            )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_phrase_is_worth_it() {
        for yes in ["Привет, как дела?", "please check this", "Salom do‘stim"] {
            assert!(worth(yes), "{yes}");
        }
        let long = "two words ".repeat(3000);
        for no in [
            "",
            "word",
            "https://example.org/a b",
            "C:\\Program Files\\x",
            "+998 90 123 45 67",
            "hunter2!Zq",
            "a = b + 1",
            &long,
        ] {
            assert!(!worth(no), "{no}");
        }
    }

    #[test]
    fn it_rests_when_nobody_needs_it() {
        let (mut manners, start) = (Manners::default(), Instant::now());
        let after = |seconds| start + Duration::from_secs(seconds);
        assert!(manners.allow("one two", start));
        assert!(!manners.allow("one two", after(1)), "an echo");
        assert!(manners.allow("one two", after(20)), "copied again");
        for _ in 0..3 {
            manners.passed(after(30));
        }
        assert!(!manners.allow("three four", after(31)));
        assert!(!manners.allow("five six", after(629)));
        assert!(manners.allow("seven eight", after(631)));
    }
}
