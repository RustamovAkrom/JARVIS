//! Paints the drawing of a lesson step. The core has placed every shape on a
//! sheet of 1000 by 600; here it only gets its size and its colours.

use gpui_kit::prelude::*;
use gpui_kit::*;
use jarvis_protocol::{Shape, ShapeKind, Tone};

use crate::look::{self, Colors};

pub const WIDTH: f32 = 1000.0;
pub const HEIGHT: f32 = 600.0;
const NAME: f32 = 25.0;
const NOTE: f32 = 19.5;
/// What the step is not about steps back.
const ASIDE: f32 = 0.62;

struct Ink {
    fill: Hsla,
    line: Hsla,
    thick: f32,
}

pub fn view(shapes: &[Shape], focus: &[String], scale: f32, colors: &Colors) -> Div {
    let fade = if look::now().sharp() { 0.8 } else { ASIDE };
    div()
        .relative()
        .flex_shrink_0()
        .w(px(WIDTH * scale))
        .h(px(HEIGHT * scale))
        .children(shapes.iter().map(|shape| {
            let meant = focus.contains(&shape.id);
            let part = part(shape, meant, scale, colors);
            // Rings and arrows are faint already.
            let aside = !focus.is_empty() && !meant && shape.tone != Tone::Faint;
            part.opacity(if aside { fade } else { 1.0 })
        }))
}

fn ink(shape: &Shape, meant: bool, colors: &Colors) -> Ink {
    let color = match shape.tone {
        Tone::Plain => colors.soft,
        Tone::Accent => colors.live,
        Tone::Warm => colors.warn,
        Tone::Cool => rgb(0x5b8def).into(),
        Tone::Faint => colors.soft.opacity(0.55),
    };
    if meant {
        return Ink {
            fill: colors.live.opacity(0.2),
            line: colors.live,
            thick: 3.0,
        };
    }
    let fill = match shape.tone {
        Tone::Plain => 0.1,
        // Rings lie inside each other; their fills would add up.
        Tone::Faint if shape.kind == ShapeKind::Ellipse => 0.0,
        Tone::Faint => 0.06,
        _ => 0.2,
    };
    Ink {
        fill: color.opacity(fill),
        line: color,
        thick: 1.5,
    }
}

fn part(shape: &Shape, meant: bool, scale: f32, colors: &Colors) -> Div {
    let ink = ink(shape, meant, colors);
    let whole = div().absolute().top_0().left_0().size_full();
    let at: Vec<Point<Pixels>> = shape
        .points
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| point(px(pair[0] as f32 * scale), px(pair[1] as f32 * scale)))
        .collect();
    let (Some(&first), Some(&last)) = (at.first(), at.last()) else {
        return whole;
    };
    let words = words(shape, meant, scale, colors);
    let corners = || {
        div()
            .absolute()
            .left(first.x)
            .top(first.y)
            .w(last.x - first.x)
            .h(last.y - first.y)
    };
    match shape.kind {
        ShapeKind::Box => corners()
            .rounded(px(14.0 * scale))
            .bg(ink.fill)
            .border(px(ink.thick))
            .border_color(ink.line)
            .child(words),
        ShapeKind::Pill => corners()
            .rounded_full()
            .bg(ink.fill)
            .border(px(ink.thick))
            .border_color(ink.line)
            .child(words),
        ShapeKind::Text => corners().child(words),
        ShapeKind::Ellipse => corners()
            .child(painted(move |bounds, window| {
                paint(&oval(bounds), &ink, true, window);
            }))
            .child(words),
        ShapeKind::Polygon | ShapeKind::Line | ShapeKind::Arrow => {
            let kind = shape.kind;
            let middle = at.iter().fold(Point::default(), |sum, one| sum + *one);
            let middle = middle.map(|sum| sum / at.len() as f32);
            let room = size(px(200.0 * scale), px(70.0 * scale));
            let label = (!shape.text.is_empty()).then(|| {
                div()
                    .absolute()
                    .left(middle.x - room.width / 2.0)
                    .top(middle.y - room.height / 2.0)
                    .w(room.width)
                    .h(room.height)
                    .child(words)
            });
            whole
                .child(painted(move |bounds, window| {
                    let at: Vec<_> = at.iter().map(|one| *one + bounds.origin).collect();
                    if kind == ShapeKind::Arrow {
                        arrow(at[0], at[at.len() - 1], &ink, scale, window);
                    } else {
                        paint(&at, &ink, kind == ShapeKind::Polygon, window);
                    }
                }))
                .children(label)
        }
    }
}

fn painted(paint: impl FnOnce(Bounds<Pixels>, &mut Window) + 'static) -> impl IntoElement {
    canvas(
        |_, _, _| {},
        move |bounds, (), window, _| paint(bounds, window),
    )
    .absolute()
    .top_0()
    .left_0()
    .size_full()
}

/// Icon, name and note in the middle; the icon stands beside them where there is
/// more width than height.
fn words(shape: &Shape, meant: bool, scale: f32, colors: &Colors) -> Div {
    let line = |text: &str, height: f32| {
        div()
            .max_w_full()
            .text_center()
            .text_size(px(height * scale))
            .line_height(relative(1.15))
            .child(text.to_owned())
    };
    let name = line(&shape.text, NAME)
        .text_color(colors.ink)
        .font_weight(FontWeight::MEDIUM)
        .line_clamp(3);
    let note = (!shape.note.is_empty()).then(|| {
        line(&shape.note, NOTE)
            .text_color(colors.soft)
            .line_clamp(3)
    });
    let length = |at: usize| (shape.points[at + 2] - shape.points[at]) as f32;
    let (wide, high) = match shape.kind {
        ShapeKind::Polygon | ShapeKind::Line | ShapeKind::Arrow => (200.0, 70.0),
        _ => (length(0), length(1)),
    };
    let beside = high < 130.0;
    // Not where the name would have no room left.
    let icon = (!shape.icon.is_empty() && wide > 120.0).then(|| {
        svg()
            .flex_shrink_0()
            .path(format!("icons/{}.svg", shape.icon))
            .size(px(if beside { 34.0 } else { 44.0 } * scale))
            .text_color(ink(shape, meant, colors).line)
    });
    div()
        .size_full()
        .flex()
        .when(!beside, |all| all.flex_col())
        .items_center()
        .justify_center()
        .gap(px(if beside { 12.0 } else { 6.0 } * scale))
        .px(px(10.0 * scale))
        .overflow_hidden()
        .children(icon)
        .child(
            div()
                .min_w_0()
                .max_w_full()
                .flex()
                .flex_col()
                .items_center()
                .gap(px(4.0 * scale))
                .child(name)
                .children(note),
        )
}

fn oval(bounds: Bounds<Pixels>) -> Vec<Point<Pixels>> {
    let centre = bounds.center();
    (0..72)
        .map(|step| {
            let (sin, cos) = (step as f32 / 72.0 * std::f32::consts::TAU).sin_cos();
            point(
                centre.x + bounds.size.width / 2.0 * cos,
                centre.y + bounds.size.height / 2.0 * sin,
            )
        })
        .collect()
}

fn paint(at: &[Point<Pixels>], ink: &Ink, closed: bool, window: &mut Window) {
    if closed {
        let mut area = PathBuilder::fill();
        area.add_polygon(at, true);
        if let Ok(area) = area.build() {
            window.paint_path(area, ink.fill);
        }
    }
    let mut line = PathBuilder::stroke(px(ink.thick));
    line.add_polygon(at, closed);
    if let Ok(line) = line.build() {
        window.paint_path(line, ink.line);
    }
}

fn arrow(from: Point<Pixels>, to: Point<Pixels>, ink: &Ink, scale: f32, window: &mut Window) {
    let way = to - from;
    let length = way.magnitude() as f32;
    if length < 1.0 {
        return;
    }
    let head = (17.0 * scale).min(length);
    let (x, y) = (f32::from(way.x) / length, f32::from(way.y) / length);
    let neck = point(to.x - px(x * head), to.y - px(y * head));
    paint(&[from, neck], ink, false, window);
    let side = point(px(-y * head * 0.5), px(x * head * 0.5));
    let mut tip = PathBuilder::fill();
    tip.add_polygon(&[to, neck + side, neck - side], true);
    if let Ok(tip) = tip.build() {
        window.paint_path(tip, ink.line);
    }
}
