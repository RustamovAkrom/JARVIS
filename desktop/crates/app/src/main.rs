//! The new JARVIS window. The Python core does the work; this shows it.

// A console window beside the assistant would be in the way.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod assistant;
mod link;
mod orb;
mod platform;
mod talk;
mod words;

use assistant::{Assistant, Escape};
use gpui_kit::*;

// The icons the components need do not include these.
gpui_kit::assets::icon_assets!(MoreIcons, [MicOff, OctagonX, ShieldCheck]);

struct Icons;

impl AssetSource for Icons {
    fn load(&self, path: &str) -> Result<Option<std::borrow::Cow<'static, [u8]>>> {
        match MoreIcons.load(path)? {
            None => gpui_kit::assets::Assets.load(path),
            found => Ok(found),
        }
    }

    fn list(&self, path: &str) -> Result<Vec<SharedString>> {
        gpui_kit::assets::Assets.list(path)
    }
}

#[cfg(test)]
#[core::prelude::v1::test]
fn every_icon_exists() {
    for name in [
        "mic",
        "mic-off",
        "octagon-x",
        "shield-check",
        "chevron-down",
        "close",
    ] {
        let found = Icons.load(&format!("icons/{name}.svg")).unwrap();
        assert!(found.is_some(), "{name}");
    }
}

fn main() {
    gpui_kit::application().with_assets(Icons).run(|cx| {
        gpui_kit::init(cx);
        // Closing the window comes first, the core's farewell after it.
        cx.set_quit_mode(QuitMode::Explicit);
        cx.bind_keys([KeyBinding::new("escape", Escape, Some("Assistant"))]);
        let (link, updates, worker) = link::start();
        let stop = link.clone();
        let quit = move |cx: &mut App| {
            stop.quit();
            // The window is gone at once; the core may need a moment.
            cx.spawn(async move |cx| {
                cx.background_executor()
                    .spawn(async move { worker.join() })
                    .await
                    .ok();
                cx.update(|cx| cx.quit());
            })
            .detach();
        };
        let opened = cx.open_window(options(cx), |window, cx| {
            let view = cx.new(|cx| Assistant::new(link, updates, quit, window, cx));
            let closing = view.downgrade();
            window.on_window_should_close(cx, move |window, cx| {
                let _ = closing.update(cx, |view, cx| view.quit(window, cx));
                true
            });
            // Only the card is painted; around it the desktop shows through.
            cx.new(|cx| base::Root::new(view, window, cx).bg(transparent_black()))
        });
        opened.detach_and_log_err(cx);
    });
}

/// At the bottom in the middle, above other windows, without taking the focus.
fn options(cx: &App) -> WindowOptions {
    let size = assistant::first_size();
    let bounds = cx.primary_display().map(|display| {
        let screen = display.visible_bounds();
        let left = screen.center().x - size.width / 2.0;
        Bounds::new(point(left, screen.bottom() - size.height), size)
    });
    WindowOptions {
        window_bounds: bounds.map(WindowBounds::Windowed),
        titlebar: None,
        focus: false,
        kind: WindowKind::PopUp,
        is_resizable: false,
        is_minimizable: false,
        window_background: WindowBackgroundAppearance::Transparent,
        inactive_frame_interval: None,
        app_id: Some("jarvis-desktop".to_owned()),
        ..Default::default()
    }
}
