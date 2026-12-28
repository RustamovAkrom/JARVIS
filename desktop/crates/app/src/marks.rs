//! What JARVIS writes and draws over all windows: words, frames, rings, lines
//! and arrows. The layer is as large as the screen, lets every click through
//! and goes away by itself.

use std::time::{Duration, Instant};

use gpui_kit::*;
use jarvis_protocol::{MarkColor, MarkKind, MarkSize, ScreenMark};

use crate::arrange::Area;
use crate::platform;
use crate::style::{floating, next_picture};

/// So long he draws one of them, in seconds.
const DRAWS: f32 = 0.55;
/// Between what is pointed at and the line around it.
const AIR: f32 = 7.0;
const ARROW: f32 = 130.0;
const NOTE: f32 = 420.0;

pub struct Marks {
    marks: Vec<(ScreenMark, Instant)>,
    still: bool,
    ended: bool,
    _until: Task<()>,
}

impl Marks {
    /// Whether it was taken away or its time is over.
    pub fn ended(&self) -> bool {
        self.ended
    }

    pub fn show(&mut self, marks: Vec<ScreenMark>, seconds: u64, cx: &mut Context<Self>) {
        let now = Instant::now();
        let known = std::mem::take(&mut self.marks);
        // What is there already is not drawn once more.
        let since = |mark: &ScreenMark| {
            let same = known.iter().find(|(one, _)| one == mark);
            same.map_or(now, |(_, began)| *began)
        };
        self.marks = marks
            .into_iter()
            .map(|mark| {
                let began = since(&mark);
                (mark, began)
            })
            .collect();
        self._until = cx.spawn(async move |this, cx| {
            cx.background_executor()
                .timer(Duration::from_secs(seconds))
                .await;
            let _ = this.update(cx, |this, cx| this.end(cx));
        });
        cx.notify();
    }

    pub fn end(&mut self, cx: &mut Context<Self>) {
        self.ended = true;
        cx.notify();
    }
}

/// Opens the layer over this screen.
pub fn open(area: Area, cx: &mut App) -> Entity<Marks> {
    let view = cx.new(|_| Marks {
        marks: Vec::new(),
        still: platform::wants_stillness(),
        ended: false,
        _until: Task::ready(()),
    });
    let shown = view.clone();
    // Exactly as large as the screen, the system would take it for a film or a
    // game: the taskbar would go behind it and notices would be held back.
    let area = Area {
        bottom: area.bottom - 1,
        ..area
    };
    cx.open_window(floating(None), move |window, cx| {
        let place = platform::overlay(window, area);
        cx.spawn(async move |_| place()).detach();
        shown
    })
    .detach_and_log_err(cx);
    view
}

fn color(color: MarkColor) -> Hsla {
    rgb(match color {
        MarkColor::Red => 0xff3b3b,
        MarkColor::Orange => 0xff9a2e,
        MarkColor::Yellow => 0xffe14a,
        MarkColor::Green => 0x3ddc6f,
        MarkColor::Blue => 0x3aa8ff,
        MarkColor::White => 0xffffff,
    })
    .into()
}

/// The height of the letters, and how thick a line is.
fn sizes(mark: &ScreenMark) -> (f32, f32) {
    let (words, line) = match mark.size {
        MarkSize::Small => (28.0, 3.0),
        MarkSize::Normal => (48.0, 5.0),
        MarkSize::Large => (96.0, 8.0),
    };
    if mark.kind == MarkKind::Text {
        (words, line)
    } else {
        (words * 0.45 + 6.0, line)
    }
}

/// Left, top, right and bottom, in units of the window.
type Edges = [f32; 4];

fn edges(mark: &ScreenMark, scale: f32) -> Edges {
    [mark.left, mark.top, mark.right, mark.bottom].map(|edge| edge as f32 / scale)
}

/// The line that is drawn, from its beginning to its end.
fn line(
    kind: MarkKind,
    [left, top, right, bottom]: Edges,
    (wide, high): (f32, f32),
) -> Vec<[f32; 2]> {
    let (x, y) = ((left + right) / 2.0, (top + bottom) / 2.0);
    match kind {
        MarkKind::Text => vec![],
        MarkKind::Underline => vec![[left, bottom + 4.0], [right, bottom + 4.0]],
        MarkKind::Circle => {
            // An ellipse through the corners would be far too large for a line
            // of words; this one passes close to them.
            let across = (right - left) / 2.0 * 1.12 + AIR * 1.5;
            let down = (bottom - top) / 2.0 * 1.3 + AIR * 1.5;
            (0..=72)
                .map(|step| {
                    let turn = (step as f32 / 72.0 - 0.3) * std::f32::consts::TAU;
                    [x + across * turn.cos(), y + down * turn.sin()]
                })
                .collect()
        }
        MarkKind::Outline => {
            let [l, t, r, b] = [left - AIR, top - AIR, right + AIR, bottom + AIR];
            let round = 10.0_f32.min((r - l) / 2.0).min((b - t) / 2.0);
            let mut all = vec![[l + round, t]];
            for (cx, cy, from) in [
                (r - round, t + round, -0.25),
                (r - round, b - round, 0.0),
                (l + round, b - round, 0.25),
                (l + round, t + round, 0.5),
            ] {
                all.extend((0..=6).map(|step| {
                    let turn = (from + step as f32 / 24.0) * std::f32::consts::TAU;
                    [cx + round * turn.cos(), cy + round * turn.sin()]
                }));
            }
            all
        }
        MarkKind::Arrow => {
            // From the side where there is more room, a little from above.
            let from_left = x > wide / 2.0;
            let from_above = y > high / 2.0;
            let tip_x = if from_left { left - AIR } else { right + AIR };
            let way = if from_left { -1.0 } else { 1.0 };
            let up = if from_above { -1.0 } else { 1.0 };
            vec![[tip_x + way * ARROW, y + up * ARROW * 0.45], [tip_x, y]]
        }
    }
}

/// The first part of a line, for one that is being drawn.
fn part(line: &[[f32; 2]], done: f32) -> Vec<[f32; 2]> {
    let long = |a: [f32; 2], b: [f32; 2]| (b[0] - a[0]).hypot(b[1] - a[1]);
    let whole: f32 = line.windows(2).map(|two| long(two[0], two[1])).sum();
    let mut left = whole * done;
    let mut all: Vec<_> = line.first().copied().into_iter().collect();
    for two in line.windows(2) {
        let step = long(two[0], two[1]);
        if step > left {
            let share = left / step;
            all.push([0, 1].map(|i| two[0][i] + (two[1][i] - two[0][i]) * share));
            break;
        }
        left -= step;
        all.push(two[1]);
    }
    all
}

/// Where the note beside it stands: its left edge and its upper or lower one.
fn note(
    mark: &ScreenMark,
    line: &[[f32; 2]],
    around: Edges,
    (wide, high): (f32, f32),
) -> (f32, f32, bool) {
    let (words, _) = sizes(mark);
    let room = words * 1.5 + 12.0;
    let (x, y, above) = if mark.kind == MarkKind::Arrow {
        let [x, y] = line[0];
        (x, y, y < line[1][1])
    } else {
        let lowest = line.iter().fold(around[3], |low, at| low.max(at[1]));
        let highest = line.iter().fold(around[1], |high, at| high.min(at[1]));
        let above = lowest + room > high;
        let y = if above { highest } else { lowest };
        ((around[0] + around[2]) / 2.0, y, above)
    };
    let left = (x - NOTE / 2.0).clamp(0.0, (wide - NOTE).max(0.0));
    (left, y, above)
}

fn paint(
    line: &[[f32; 2]],
    thick: f32,
    tip: bool,
    ink: Hsla,
    corner: Point<Pixels>,
    window: &mut Window,
) {
    let at = |[x, y]: [f32; 2]| point(px(x), px(y)) + corner;
    let (Some(&first), Some(&last)) = (line.first(), line.last()) else {
        return;
    };
    let mut path = PathBuilder::stroke(px(thick));
    path.move_to(at(first));
    for &next in &line[1..] {
        path.line_to(at(next));
    }
    if let Ok(path) = path.build() {
        window.paint_path(path, ink);
    }
    let (x, y) = (last[0] - first[0], last[1] - first[1]);
    let long = x.hypot(y);
    if !tip || long < 1.0 {
        return;
    }
    let (x, y) = (x / long, y / long);
    let head = 14.0 + thick * 2.0;
    let mut path = PathBuilder::fill();
    path.move_to(at([last[0] + x * thick, last[1] + y * thick]));
    for side in [1.0, -1.0] {
        path.line_to(at([
            last[0] - x * head - y * head * 0.6 * side,
            last[1] - y * head + x * head * 0.6 * side,
        ]));
    }
    path.close();
    if let Ok(path) = path.build() {
        window.paint_path(path, ink);
    }
}

/// Words with a dark edge, so that they can be read on anything.
fn words(text: String, high: f32, ink: Hsla) -> Div {
    let edge = (high / 22.0).max(1.5);
    let copy = |x: f32, y: f32, color: Hsla| {
        div()
            .w_full()
            .left(px(x))
            .top(px(y))
            .text_color(color)
            .child(text.clone())
    };
    let dark = black().opacity(0.75);
    let around = [
        (-1.0, 0.0),
        (1.0, 0.0),
        (0.0, -1.0),
        (0.0, 1.0),
        (-0.7, -0.7),
        (0.7, -0.7),
        (-0.7, 0.7),
        (0.7, 0.7),
    ];
    div()
        .relative()
        .w_full()
        .text_center()
        .text_size(px(high))
        .line_height(px(high * 1.25))
        .font_weight(FontWeight::BOLD)
        .children(around.map(|(x, y)| copy(x * edge, y * edge, dark).absolute()))
        .child(copy(0.0, 0.0, ink).relative())
}

fn view(mark: &ScreenMark, done: f32, scale: f32, screen: (f32, f32)) -> Div {
    let ink = color(mark.color);
    let (high, thick) = sizes(mark);
    let around = edges(mark, scale);
    let [left, top, right, bottom] = around;
    let whole = div().absolute().top_0().left_0().size_full();
    if mark.kind == MarkKind::Text {
        let letters = mark.text.chars().count();
        let written = (letters as f32 * done).ceil() as usize;
        // Smaller, when it would not fit into its room.
        let room = (right - left) * (bottom - top);
        let fits = (room / (letters.max(1) as f32 * 0.8)).sqrt();
        let high = high.min(fits).max(16.0);
        return whole.child(
            div()
                .absolute()
                .left(px(left))
                .top(px(top))
                .w(px(right - left))
                .h(px(bottom - top))
                .flex()
                .items_center()
                .child(words(mark.text.chars().take(written).collect(), high, ink)),
        );
    }
    let line = line(mark.kind, around, screen);
    let (drawn, tip) = (part(&line, done), mark.kind == MarkKind::Arrow);
    let whole = whole.child(
        canvas(
            |_, _, _| {},
            move |bounds, (), window, _| {
                let dark = black().opacity(0.45);
                paint(&drawn, thick + 3.0, tip, dark, bounds.origin, window);
                paint(&drawn, thick, tip, ink, bounds.origin, window);
            },
        )
        .size_full(),
    );
    if mark.text.is_empty() || done < 1.0 {
        return whole;
    }
    let (left, y, above) = note(mark, &line, around, screen);
    let place = div().absolute().left(px(left)).w(px(NOTE.min(screen.0)));
    let place = if above {
        place.bottom(px(screen.1 - y + 6.0))
    } else {
        place.top(px(y + 6.0))
    };
    whole.child(place.child(words(mark.text.clone(), high, ink)))
}

impl Render for Marks {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        if self.ended {
            window.remove_window();
            return div();
        }
        let now = Instant::now();
        let still = self.still;
        let done = |began: Instant| {
            if still {
                return 1.0;
            }
            let part = ((now - began).as_secs_f32() / DRAWS).min(1.0);
            1.0 - (1.0 - part).powi(2)
        };
        if self.marks.iter().any(|(_, began)| done(*began) < 1.0) {
            next_picture(now, window, cx, |_| {});
        }
        let scale = window.scale_factor();
        let size = window.viewport_size();
        let screen = (f32::from(size.width), f32::from(size.height));
        div().size_full().relative().children(
            self.marks
                .iter()
                .map(|(mark, began)| view(mark, done(*began), scale, screen)),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use core::prelude::v1::test;

    const SCREEN: (f32, f32) = (1500.0, 900.0);

    fn mark(kind: MarkKind, [left, top, right, bottom]: [i64; 4]) -> ScreenMark {
        ScreenMark {
            kind,
            text: "here".into(),
            left,
            top,
            right,
            bottom,
            color: MarkColor::Red,
            size: MarkSize::Normal,
        }
    }

    #[test]
    fn a_line_goes_around_and_not_through_what_is_meant() {
        let button = [600.0, 300.0, 700.0, 330.0];
        for kind in [MarkKind::Outline, MarkKind::Circle] {
            let line = line(kind, button, SCREEN);
            assert!(line.iter().all(|&[x, y]| {
                !(x > button[0] && x < button[2] && y > button[1] && y < button[3])
            }));
            let end = line[line.len() - 1];
            assert!(
                (end[0] - line[0][0]).hypot(end[1] - line[0][1]) < 1.0,
                "closed"
            );
        }
    }

    #[test]
    fn an_arrow_begins_on_the_screen_and_ends_at_what_is_meant() {
        for (left, top) in [(0.0, 0.0), (1460.0, 0.0), (0.0, 870.0), (1460.0, 870.0)] {
            let button = [left, top, left + 40.0, top + 30.0];
            let line = line(MarkKind::Arrow, button, SCREEN);
            let [x, y] = line[0];
            assert!(x > 0.0 && x < SCREEN.0 && y > 0.0 && y < SCREEN.1);
            assert!((line[1][1] - (top + 15.0)).abs() < 0.1);
        }
    }

    #[test]
    fn it_is_drawn_from_the_beginning_to_the_end() {
        let line = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]];
        assert_eq!(
            part(&line, 0.75),
            vec![[0.0, 0.0], [10.0, 0.0], [10.0, 5.0]]
        );
        assert_eq!(part(&line, 1.0), line.to_vec());
        assert!(part(&[], 0.5).is_empty());
    }

    #[test]
    fn a_note_stays_on_the_screen() {
        let low = mark(MarkKind::Outline, [1400, 860, 1490, 890]);
        let around = edges(&low, 1.0);
        let line = line(low.kind, around, SCREEN);
        let (left, y, above) = note(&low, &line, around, SCREEN);
        assert!(above && y < 860.0 && left + NOTE <= SCREEN.0);
    }
}
