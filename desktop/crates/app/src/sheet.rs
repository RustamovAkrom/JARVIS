//! One window beside the assistant, with a live panel or a text in it.

use gpui_kit::component::button::Button;
use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Curve, Meter, PanelLevel, Row};

use crate::assistant::Escape;
use crate::desk::{Content, Desk, Name};
use crate::look::{Colors, dp};
use crate::platform::Hold;
use crate::prose::prose;
use crate::style::{
    MoveWindow, Placed, Placement, SharedPlaces, card, edges, follow_theme, margin, pin, screen,
    tool, width_on,
};
use crate::words::{Language, Word};

const WIDTH: f32 = 380.0;
const LONGEST: f32 = 680.0;
/// The header and the margins around what is scrolled.
const AROUND: f32 = 96.0;
const CURVE_HEIGHT: f32 = 44.0;

/// Before the first layout has been measured.
pub fn first_size() -> Size<Pixels> {
    size(dp(WIDTH) + margin() * 2.0, dp(240.0))
}

pub struct Sheet {
    name: Name,
    content: Content,
    language: Language,
    desk: WeakEntity<Desk>,
    placement: Placement,
    focus: FocusHandle,
    pub window: Option<AnyWindowHandle>,
    _subscriptions: Vec<Subscription>,
}

impl Sheet {
    pub fn new(
        name: Name,
        content: Content,
        language: Language,
        desk: WeakEntity<Desk>,
        places: SharedPlaces,
        cx: &mut Context<Self>,
    ) -> Sheet {
        let place = match &name {
            Name::Panel(key) => format!("panel {key}"),
            // Texts come with changing keys; they share one place.
            Name::Text(_) => "text".to_owned(),
        };
        Sheet {
            name,
            content,
            language,
            desk,
            placement: Placement::new(&place, Hold::Corner, places),
            focus: cx.focus_handle(),
            window: None,
            _subscriptions: vec![],
        }
    }

    /// The window for it exists now.
    pub fn enter(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.window = Some(window.window_handle());
        follow_theme(window, cx);
        self.placement.come_out(window);
        self._subscriptions = vec![
            cx.observe_window_appearance(window, |_, window, cx| {
                follow_theme(window, cx);
                cx.notify();
            }),
            cx.observe_window_activation(window, |this, window, cx| {
                this.placement.keep_glass(window, cx);
            }),
            cx.observe_window_bounds(window, |this, window, cx| {
                this.placement.moved(window, cx);
            }),
        ];
        let this = cx.weak_entity();
        window.on_window_should_close(cx, move |_, cx| {
            let _ = this.update(cx, |this, cx| this.leave(cx));
            true
        });
    }

    pub fn show(&mut self, content: Content, language: Language, cx: &mut Context<Self>) {
        if self.content != content || self.language != language {
            (self.content, self.language) = (content, language);
            cx.notify();
        }
    }

    /// To a free place, in front. All of them `leave` before the first one moves.
    pub fn settle(&mut self, cx: &mut Context<Self>) {
        self.placement.settle();
        cx.notify();
    }

    pub fn pinned(&self) -> bool {
        self.placement.above()
    }

    /// Out of the way of the others, until it settles.
    pub fn make_room(&self) {
        self.placement.leave();
    }

    pub fn raise(&self, cx: &mut Context<Self>) {
        let this = cx.weak_entity();
        let window = self.window;
        cx.defer(move |cx| {
            if let Some(window) = window {
                let _ = window.update(cx, |_, window, cx| {
                    this.update(cx, |this, cx| this.placement.raise(window, cx))
                });
            }
        });
    }

    fn leave(&mut self, cx: &mut Context<Self>) {
        let name = self.name.clone();
        let _ = self.desk.update(cx, |desk, cx| desk.closed(&name, cx));
    }

    pub fn close(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.leave(cx);
        self.go_back(window, cx);
    }

    pub fn go_back(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        self.placement.go_back(window, cx);
    }

    fn title(&self) -> &str {
        match &self.content {
            Content::Panel { title, .. } | Content::Text { title, .. } => title,
        }
    }

    /// Everything that is on it, to be read out.
    fn spoken(&self) -> String {
        let mut lines = vec![self.title().to_owned()];
        match &self.content {
            Content::Text { text, .. } => lines.push(text.clone()),
            Content::Panel {
                subtitle,
                meters,
                curves,
                rows,
                ..
            } => {
                lines.push(subtitle.clone());
                for meter in meters {
                    let near = state_word(meter).map_or("", |word| word.say(self.language));
                    lines.push(format!("{} {} {near}", meter.label, meter.text));
                }
                lines.extend(
                    curves
                        .iter()
                        .map(|one| format!("{} {}", one.label, one.text)),
                );
                lines.extend(
                    rows.iter()
                        .map(|row| format!("{} {} {}", row.label, row.text, row.note)),
                );
            }
        }
        lines.join("\n")
    }

    fn header(&self, colors: &Colors, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let copy = match &self.content {
            Content::Text { text, .. } => {
                let text = text.clone();
                Some(copy_button(self.language).on_click(move |_, _, cx| {
                    cx.write_to_clipboard(ClipboardItem::new_string(text.clone()));
                }))
            }
            Content::Panel { .. } => None,
        };
        let subtitle = match &self.content {
            Content::Panel { subtitle, .. } if !subtitle.is_empty() => Some(subtitle.clone()),
            _ => None,
        };
        div()
            .id("header")
            .flex()
            .items_start()
            .gap_1()
            .pl(dp(20.0))
            .pr(dp(10.0))
            .pt(dp(10.0))
            .moves_window()
            .child(
                div()
                    .flex_1()
                    .min_w_0()
                    .pt(dp(4.0))
                    .child(
                        div()
                            .font_weight(FontWeight::SEMIBOLD)
                            .line_clamp(2)
                            .child(self.title().to_owned()),
                    )
                    .children(subtitle.map(|text| small(colors, text))),
            )
            .children(copy)
            .child(pin(self.placement.above(), self.language, cx))
            .child(
                tool("close", "icons/close.svg", Word::Close.say(self.language))
                    .on_click(cx.listener(|this, _, window, cx| this.close(window, cx))),
            )
    }

    fn body(&self, colors: &Colors) -> Vec<AnyElement> {
        match &self.content {
            Content::Text { text, .. } => {
                vec![
                    div()
                        .id("text")
                        .w_full()
                        .stays_put()
                        .child(prose("prose", text))
                        .into_any_element(),
                ]
            }
            Content::Panel {
                meters,
                curves,
                rows,
                source,
                ..
            } => {
                let mut parts = Vec::new();
                parts.extend(
                    meters
                        .iter()
                        .map(|meter| meter_view(meter, colors, self.language).into_any_element()),
                );
                parts.extend(
                    curves
                        .iter()
                        .map(|curve| curve_view(curve, colors).into_any_element()),
                );
                if !rows.is_empty() {
                    let rows = rows.iter().map(|row| row_view(row, colors));
                    parts.push(
                        div()
                            .flex()
                            .flex_col()
                            .gap(dp(5.0))
                            .children(rows)
                            .into_any_element(),
                    );
                }
                if !source.is_empty() {
                    parts.push(
                        small(colors, source.clone())
                            .text_size(dp(12.0))
                            .into_any_element(),
                    );
                }
                parts
            }
        }
    }
}

fn copy_button(language: Language) -> Button {
    tool("copy", "icons/copy.svg", Word::Copy.say(language))
}

fn small(colors: &Colors, text: String) -> Div {
    div()
        .text_size(dp(13.0))
        .text_color(colors.soft)
        .child(text)
}

/// A colour alone would not tell everyone.
fn state_word(meter: &Meter) -> Option<Word> {
    match meter.level {
        PanelLevel::Normal => None,
        PanelLevel::Warning => Some(Word::Attention),
        PanelLevel::Critical => Some(Word::Critical),
    }
}

/// A name on the left, its value on the right. A long name is cut, not the
/// value.
fn named(label: String, note: Option<Div>, value: String) -> Div {
    let label = div().min_w_0().truncate().child(label);
    let middle = match note {
        Some(note) => vec![
            label.max_w(dp(190.0)).flex_shrink_0(),
            div().flex_1().min_w_0().truncate().child(note),
        ],
        None => vec![label.flex_1()],
    };
    div()
        .flex()
        .items_baseline()
        .gap_2()
        .children(middle)
        .child(div().flex_shrink_0().child(value))
}

fn meter_view(meter: &Meter, colors: &Colors, language: Language) -> impl IntoElement + use<> {
    let color = match meter.level {
        PanelLevel::Normal => colors.live,
        PanelLevel::Warning => colors.warn,
        PanelLevel::Critical => colors.bad,
    };
    let note = state_word(meter).map(|word| small(colors, word.say(language).to_owned()));
    let share = (meter.value / 100.0).clamp(0.0, 1.0) as f32;
    div()
        .flex()
        .flex_col()
        .gap(dp(4.0))
        .child(named(meter.label.clone(), note, meter.text.clone()))
        .child(
            div()
                .h(dp(6.0))
                .w_full()
                .rounded_full()
                .bg(colors.rule)
                .child(div().h_full().w(relative(share)).rounded_full().bg(color)),
        )
}

fn curve_view(curve: &Curve, colors: &Colors) -> impl IntoElement + use<> {
    let (line, floor) = (colors.live, colors.rule);
    let heights = heights(curve);
    div()
        .flex()
        .flex_col()
        .gap(dp(4.0))
        .child(named(curve.label.clone(), None, curve.text.clone()))
        .child(
            canvas(
                |_, _, _| {},
                move |bounds, (), window, _| paint_curve(&heights, bounds, line, floor, window),
            )
            .h(dp(CURVE_HEIGHT))
            .w_full(),
        )
}

/// From 0 at the bottom to 1 at the top.
fn heights(curve: &Curve) -> Vec<f32> {
    let range = curve.high - curve.low;
    let place = |value: &f64| {
        if range > 0.0 {
            ((value - curve.low) / range).clamp(0.0, 1.0) as f32
        } else {
            0.0
        }
    };
    curve.points.iter().map(place).collect()
}

fn paint_curve(
    heights: &[f32],
    bounds: Bounds<Pixels>,
    line: Hsla,
    floor: Hsla,
    window: &mut Window,
) {
    let base = Bounds::new(
        point(bounds.left(), bounds.bottom() - dp(1.0)),
        size(bounds.size.width, dp(1.0)),
    );
    window.paint_quad(fill(base, floor));
    if heights.len() < 2 {
        return;
    }
    // The line is two pixels wide and must not be cut off at the edges.
    let room = bounds.size.height - dp(3.0);
    let step = bounds.size.width / (heights.len() - 1) as f32;
    let place = |(i, height): (usize, &f32)| {
        point(
            bounds.left() + step * i as f32,
            bounds.bottom() - dp(1.5) - room * *height,
        )
    };
    let mut points = heights.iter().enumerate().map(place);
    let first = points.next().expect("there are two");
    let mut area = PathBuilder::fill();
    let mut path = PathBuilder::stroke(dp(2.0));
    area.move_to(point(bounds.left(), bounds.bottom()));
    area.line_to(first);
    path.move_to(first);
    for next in points {
        area.line_to(next);
        path.line_to(next);
    }
    area.line_to(point(bounds.right(), bounds.bottom()));
    area.close();
    if let Ok(area) = area.build() {
        window.paint_path(area, line.opacity(0.12));
    }
    if let Ok(path) = path.build() {
        window.paint_path(path, line);
    }
}

fn row_view(row: &Row, colors: &Colors) -> impl IntoElement + use<> {
    let note = (!row.note.is_empty()).then(|| small(colors, row.note.clone()));
    named(row.label.clone(), note, row.text.clone()).text_size(dp(14.0))
}

impl Placed for Sheet {
    fn placement(&mut self) -> &mut Placement {
        &mut self.placement
    }
}

impl Render for Sheet {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let colors = Colors::of(window);
        let this = cx.weak_entity();
        let screen = screen(window, cx);
        let chosen = self.placement.chosen();
        let most = screen - size(margin() * 2.0, margin() * 2.0);
        let width = chosen.map_or(width_on(screen, WIDTH), |(width, _)| width.min(most.width));
        let height = chosen.and_then(|(_, height)| height.map(|one| one.min(most.height)));
        let longest = dp(LONGEST).min(screen.height - dp(AROUND)).max(dp(80.0));
        let card = card(&colors)
            .relative()
            .flex()
            .flex_col()
            .w(width)
            .when_some(height, |card, height| card.h(height))
            .child(self.header(&colors, cx))
            .child(
                div()
                    .id("content")
                    .role(Role::Group)
                    .aria_label(self.spoken())
                    .px(dp(20.0))
                    .pt(dp(10.0))
                    .pb(dp(16.0))
                    .flex()
                    .flex_col()
                    .gap(dp(12.0))
                    .map(|content| match height {
                        Some(_) => content.flex_1().min_h_0(),
                        None => content.max_h(longest),
                    })
                    .overflow_y_scroll()
                    .children(self.body(&colors)),
            )
            .child(edges(true, &colors, cx));
        div()
            .key_context("Sheet")
            .track_focus(&self.focus)
            .on_action(cx.listener(|this, _: &Escape, window, cx| this.close(window, cx)))
            .size_full()
            .flex()
            .flex_col()
            .items_center()
            .pt(margin())
            .text_size(dp(15.0))
            .text_color(colors.ink)
            .on_children_prepainted(move |cards, window, cx| {
                if let Some(&card) = cards.first() {
                    let room = margin() * 2.0;
                    let wanted = size(width + room, (card.size.height + room).ceil());
                    let _ = this.update(cx, |this, cx| this.placement.fit(wanted, window, cx));
                }
            })
            .child(card.flex_shrink_0())
    }
}
